#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Data access layer for the PySide6 front-end.

Only the GTK-free business modules are imported, so this module can be used
without PyGObject installed. Every public function opens its own SQLAlchemy
session (sessions are not shared between the UI and worker threads) and
returns plain dataclasses, keeping ORM objects out of the Qt layer.
'''

import os
import re
import shlex
import shutil
import subprocess
import threading
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy.orm import sessionmaker

import config
import util
from wiitdb_schema import (
    Juego, JuegoDescripcion, JuegoWIITDB, Particion, Preferencia,
)

_engine = util.getBDD()
_Session = sessionmaker(bind=_engine, expire_on_commit=False)

# One hardware writer at a time. A rename/delete/add/extract/format call holds
# the lock while it runs the bundled tool and commits its transaction, so a
# background sync_library() cannot interleave rows for the same partition.
_write_lock = threading.RLock()

DEFAULT_WBFS_OUTPUT = '-l f1'
_IDGAME_RE = re.compile(r'^[A-Z0-9]{6}$')

# Mount roots where removable media shows up, and the filesystems that are
# allowed to carry a `wbfs` folder outside those roots.
_MEDIA_ROOTS = ('/run/media/', '/media/', '/mnt/')
_WBFS_DIR_FILESYSTEMS = frozenset(
    ('vfat', 'msdos', 'fat', 'exfat', 'ntfs', 'ntfs3', 'fuseblk'))
_WBFS_FILENAME_ID = re.compile(r'\[([A-Za-z0-9]{6})\]')
_WBFS_FILENAME_START = re.compile(r'^([A-Za-z0-9]{6})(?![A-Za-z0-9])')

COVER_DIRS = (
    config.HOME_WIITHON_CARATULAS_3D,
    config.HOME_WIITHON_CARATULAS,
    config.HOME_WIITHON_CARATULAS_TOTAL,
)


class RepositoryError(RuntimeError):
    '''A write operation was rejected or failed.

    Carries a message suitable for showing to the user; callers should not
    inspect the bundled tool output directly.
    '''



@dataclass(frozen=True)
class PartitionInfo:
    device: str
    kind: str
    used_gb: float
    free_gb: float
    total_gb: float
    vendor: str
    games: int = 0
    # Set for FAT-style mounts whose games live in `<mount>/wbfs`; those are
    # listed by scanning the folder, not through the WBFS wrapper.
    library_path: str = ''

    @property
    def title(self):
        return self.vendor.strip() or self.device

    @property
    def usage(self):
        return 0.0 if self.total_gb <= 0 else self.used_gb / self.total_gb


@dataclass(frozen=True)
class GameInfo:
    idgame: str
    title: str
    size_gb: float
    device: str
    cover_path: str = ''


@dataclass(frozen=True)
class GameDetails:
    game: GameInfo
    region: str = ''
    developer: str = ''
    publisher: str = ''
    release: str = ''
    genres: str = ''
    players: str = ''
    synopsis: str = ''

    @property
    def has_metadata(self):
        '''True when a WIITDB entry with usable fields was found.'''
        return any((self.region, self.developer, self.publisher,
                    self.release, self.genres, self.players, self.synopsis))


@contextmanager
def _session():
    session = _Session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _run(command, timeout=60, cwd=None, env=None):
    '''Run an argument list (no shell), returning (returncode, output lines).

    Detection and listing must not go through a shell: device paths, mount
    points and helper locations may contain spaces, quotes or non-ASCII text.
    '''
    try:
        proceso = subprocess.run(command, shell=False, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, timeout=timeout,
                                 cwd=cwd, env=env, universal_newlines=True,
                                 errors='replace')
    except (OSError, subprocess.SubprocessError):
        return 1, []
    lineas = [linea.strip() for linea in proceso.stdout.splitlines() if linea.strip()]
    return proceso.returncode, lineas


def _run_checked(command, timeout=600, cwd=None):
    '''Run a write command, raising RepositoryError with its output on failure.'''
    try:
        proceso = subprocess.run(command, shell=True, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, timeout=timeout,
                                 cwd=cwd, universal_newlines=True,
                                 errors='replace')
    except (OSError, subprocess.SubprocessError) as error:
        raise RepositoryError('Could not run %s: %s' % (command, error))
    lineas = [linea.strip() for linea in proceso.stdout.splitlines() if linea.strip()]
    if proceso.returncode != 0:
        detalle = '\n'.join(lineas[-3:]) or 'exit code %d' % proceso.returncode
        raise RepositoryError('%s\n%s' % (command, detalle))
    return lineas


def _cmd(*partes):
    '''Quote every command part (paths/titles may contain spaces or quotes).'''
    return ' '.join(shlex.quote(str(parte)) for parte in partes)



def _to_gb(valor):
    texto = util.decode(str(valor)).replace(',', '.').replace('G', '').strip()
    try:
        return float(texto)
    except ValueError:
        return 0.0


def _cachos(linea):
    return [cacho.strip() for cacho in linea.split(config.SEPARADOR)]


def _cover_path(idgame):
    for carpeta in COVER_DIRS:
        ruta = os.path.join(carpeta, '%s.png' % idgame)
        if os.path.exists(ruta):
            return ruta
    return ''


def _game_info(juego):
    return GameInfo(
        idgame=juego.idgame or '',
        title=juego.title or '',
        size_gb=juego.size or 0.0,
        device=juego.particion.device if juego.particion else '',
        cover_path=_cover_path(juego.idgame),
    )


def _partition_info(session, particion):
    return PartitionInfo(
        device=particion.device,
        kind=particion.tipo or '',
        used_gb=particion.usado or 0.0,
        free_gb=particion.libre or 0.0,
        total_gb=particion.total or 0.0,
        vendor=particion.fabricante or '',
        games=session.query(Juego).filter(
            Juego.idParticion == particion.idParticion).count(),
    )


def _require_partition(session, device):
    particion = session.query(Particion).filter(Particion.device == device).first()
    if particion is None:
        raise RepositoryError('Partition %s is not in the library' % device)
    return particion


def _require_game(session, game):
    consulta = session.query(Juego).join(Particion)\
        .filter(Particion.device == game.device)
    juego = consulta.filter(Juego.idgame == game.idgame).first()
    if juego is None:
        raise RepositoryError(
            'Game %s is not in the library of %s' % (game.idgame, game.device))
    return juego


def _validate_title(title):
    titulo = '' if title is None else str(title)
    if not titulo.strip():
        raise RepositoryError('The game title cannot be empty')
    if len(titulo) >= config.TITULO_LONGITUD_MAX:
        raise RepositoryError(
            'The game title is too long (max %d characters)'
            % (config.TITULO_LONGITUD_MAX - 1))
    if util.tieneCaracteresRaros(titulo, util.BLACK_LIST2):
        raise RepositoryError(
            'The game title contains unsupported characters: %s'
            % util.BLACK_LIST2)
    return titulo


def _validate_idgame(idgame):
    codigo = '' if idgame is None else str(idgame).strip().upper()
    if not _IDGAME_RE.match(codigo):
        raise RepositoryError('The IDGAME must be 6 letters or digits')
    return codigo


def detect_format(path):
    '''Return 'iso', 'wbfs', 'wdf' or None (same rule as the old core).'''
    if not path:
        return None
    extension = util.getExtension(str(path))
    return extension if extension in ('iso', 'wbfs', 'wdf') else None


def _reload_partition_games(session, particion, library_path=''):
    '''Replace the stored game list of one partition with the hardware one.

    `library_path` points at a `<mount>/wbfs` folder; those partitions keep
    their games as `.wbfs` files and are listed by scanning the folder.  All
    other partitions are listed by the WBFS wrapper.
    '''
    if library_path:
        juegos = _scan_wbfs_dir(library_path)
    else:
        codigo, lineas = _run([config.WBFS_APP, '-p', particion.device, 'ls'])
        if codigo != 0:
            return False
        juegos = []
        for linea in lineas:
            try:
                juegos.append(Juego(_cachos(linea)))
            except (util.SintaxisInvalida, ValueError):
                continue
    session.query(Juego).filter(
        Juego.idParticion == particion.idParticion).delete()
    for juego in juegos:
        juego.particion = particion
        session.add(juego)
    session.flush()
    return True


def _refresh_partition_usage(session, particion):
    '''Best-effort refresh of used/free/total GB after a write.'''
    codigo, lineas = _run([config.WBFS_APP, '-p', particion.device, 'df'],
                          timeout=20)
    if codigo != 0 or not lineas:
        return
    valores = _cachos(''.join(lineas))
    if len(valores) == 3:
        particion.usado = _to_gb(valores[0])
        particion.libre = _to_gb(valores[1])
        particion.total = _to_gb(valores[2])


def extracted_path(game, destination, formato='iso'):
    '''Name the file the bundled tool writes for *game* (no existence check).'''
    if formato == 'iso':
        nombre = '%s.iso' % game.title.replace(' ', '_').replace('/', '_').replace(':', '_')
    elif formato == 'wbfs':
        nombre = '%s.wbfs' % game.idgame
    elif formato == 'wdf':
        nombre = '%s [%s].wdf' % (game.title, game.idgame)
    else:
        raise RepositoryError('Unsupported extract format: %s' % formato)
    return os.path.join(destination, nombre)


def _unescape_mount(campo):
    '''Decode the octal escapes /proc/mounts uses for spaces and friends.'''
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m.group(1), 8)), campo)


def _mount_table(path='/proc/mounts'):
    '''Return (device, mount point, filesystem type) for every mount.'''
    entradas = []
    try:
        with open(path, encoding='utf-8', errors='replace') as fichero:
            for linea in fichero:
                campos = linea.split()
                if len(campos) >= 3:
                    entradas.append((_unescape_mount(campos[0]),
                                     _unescape_mount(campos[1]),
                                     campos[2].lower()))
    except OSError:
        pass
    return entradas


def _wbfs_folder(mount_point):
    '''Return `<mount>/wbfs` when it holds at least one `.wbfs` file.'''
    carpeta = os.path.join(mount_point, 'wbfs')
    if not os.path.isdir(carpeta):
        return ''
    for _, _, ficheros in os.walk(carpeta):
        if any(nombre.lower().endswith('.wbfs') for nombre in ficheros):
            return carpeta
    return ''


def _round_gb(cantidad):
    return round(float(cantidad) / (1024 ** 3), 2)


def detect_wbfs_folders(mounts=None):
    '''Find mounted FAT-style drives that keep games in a `wbfs` folder.

    The bundled wrapper only understands partitions formatted as WBFS; a drive
    that stores one `.wbfs` file per game under `<mount>/wbfs` is invisible to
    it.  Those drives are found from the mount table instead, so paths with
    spaces, quotes or non-ASCII names are never handed to a shell.
    '''
    detectadas = []
    for device, punto, sistema in (mounts if mounts is not None else _mount_table()):
        if not device.startswith('/dev/') or punto == '/':
            continue
        if sistema not in _WBFS_DIR_FILESYSTEMS and not punto.startswith(_MEDIA_ROOTS):
            continue
        carpeta = _wbfs_folder(punto)
        if not carpeta:
            continue
        try:
            uso = shutil.disk_usage(punto)
        except OSError:
            continue
        detectadas.append(PartitionInfo(
            device=device,
            kind='fat32',
            used_gb=_round_gb(uso.used),
            free_gb=_round_gb(uso.free),
            total_gb=_round_gb(uso.total),
            vendor=os.path.basename(punto.rstrip('/')),
            library_path=carpeta,
        ))
    return detectadas


def _wbfs_idgame(fichero, carpeta):
    for candidato in (fichero, carpeta):
        coincidencia = (_WBFS_FILENAME_ID.search(candidato)
                        or _WBFS_FILENAME_START.match(candidato))
        if coincidencia:
            return coincidencia.group(1).upper()
    return ''


def _wbfs_title(nombre, idgame):
    '''Game title taken from a loader folder/file name, without its ID.'''
    titulo = _WBFS_FILENAME_ID.sub('', nombre)
    if titulo == nombre and nombre.upper().startswith(idgame):
        titulo = nombre[len(idgame):]
    return titulo.replace('_', ' ').strip(' -') or nombre


def _scan_wbfs_dir(carpeta):
    '''Build one `Juego` per `.wbfs` file found under a `wbfs` folder.'''
    juegos = []
    vistos = set()
    for raiz, _, ficheros in os.walk(carpeta):
        en_raiz = os.path.basename(raiz) == 'wbfs'
        for fichero in sorted(ficheros):
            if not fichero.lower().endswith('.wbfs'):
                continue
            carpeta_juego = '' if en_raiz else os.path.basename(raiz)
            idgame = _wbfs_idgame(fichero, carpeta_juego)
            if not idgame or idgame in vistos:
                continue
            titulo = _wbfs_title(carpeta_juego or fichero[:-5], idgame)
            try:
                tamano = os.path.getsize(os.path.join(raiz, fichero))
            except OSError:
                tamano = 0
            vistos.add(idgame)
            juegos.append(Juego([idgame, titulo, '%.2f' % _round_gb(tamano)]))
    return juegos


def _partition_from_detector(linea):
    '''Parse one `dev;@;kind;@;used;@;free;@;total;@;vendor;@;` record.

    A detector that cannot run the wrapper still knows the partition exists but
    emits the three space fields empty; the record is kept with zero usage
    instead of being dropped as unparseable.
    '''
    cachos = _cachos(linea)
    if not cachos or not cachos[0].startswith('/dev/'):
        return None
    if len(cachos) == 5:
        return PartitionInfo(cachos[0], cachos[1] or 'wbfs',
                             0.0, 0.0, 0.0, cachos[3])
    if len(cachos) < 6:
        return None
    return PartitionInfo(
        device=cachos[0],
        kind=cachos[1] or 'wbfs',
        used_gb=_to_gb(cachos[2]),
        free_gb=_to_gb(cachos[3]),
        total_gb=_to_gb(cachos[4]),
        vendor=cachos[5],
    )


def detect_partitions():
    '''Ask the bundled detector and the mount table which partitions exist.'''
    entorno = dict(os.environ)
    # The detector must use the wrapper of this checkout/installation, not a
    # hard-coded /usr/share/wiithon path.
    entorno['WIITHON_WRAPPER'] = config.WBFS_APP
    _, lineas = _run([config.DETECTOR_WBFS], timeout=12, env=entorno)

    detectadas = []
    vistos = set()
    for linea in lineas:
        info = _partition_from_detector(linea)
        if info is None or info.device in vistos:
            continue
        vistos.add(info.device)
        detectadas.append(info)
    for info in detect_wbfs_folders():
        if info.device not in vistos:
            vistos.add(info.device)
            detectadas.append(info)
    return detectadas


def load_partitions():
    with _session() as session:
        particiones = session.query(Particion).order_by(Particion.device).all()
        return [_partition_info(session, particion) for particion in particiones]


def load_games(device=None):
    with _session() as session:
        consulta = session.query(Juego)
        if device:
            consulta = consulta.join(Particion).filter(Particion.device == device)
        return [_game_info(juego) for juego in consulta.order_by(Juego.title).all()]


def load_details(game):
    '''Combine database metadata and the matching WIITDB entry for one game.'''
    with _session() as session:
        info = session.query(JuegoWIITDB).filter(JuegoWIITDB.idgame == game.idgame).first()
        if info is None:
            return GameDetails(game=game)

        generos = ', '.join(g.nombre for g in info.genero) if info.genero else ''
        jugadores = ''
        if info.input_players:
            jugadores = '%d' % info.input_players
            if info.wifi_players:
                jugadores += ' (+%d online)' % info.wifi_players

        sinopsis = ''
        descripcion = session.query(JuegoDescripcion)\
            .filter_by(idJuegoWIITDB=info.idJuegoWIITDB).first()
        if descripcion is not None:
            sinopsis = descripcion.synopsis or ''

        return GameDetails(
            game=game,
            region=info.region or '',
            developer=info.developer or '',
            publisher=info.publisher or '',
            release=info.fecha_lanzamiento.strftime('%Y-%m-%d') if info.fecha_lanzamiento else '',
            genres=generos,
            players=jugadores,
            synopsis=sinopsis,
        )


def get_preference(name, default=''):
    '''Read a value from the shared `preferencias` table, `default` if unset.'''
    with _session() as session:
        preferencia = session.query(Preferencia)\
            .filter(Preferencia.campo == name).first()
        if preferencia is None or preferencia.valor is None:
            return default
        return preferencia.valor


def set_preference(name, value, kind='string'):
    '''Create or update one preference, keeping the legacy value types.'''
    texto = str(value)
    with _session() as session:
        preferencia = session.query(Preferencia)\
            .filter(Preferencia.campo == name).first()
        if preferencia is None:
            session.add(Preferencia(kind, name, texto))
        else:
            preferencia.tipo = kind
            preferencia.valor = texto


def sync_library():
    '''Refresh partitions and their game lists from the detected hardware.

    The database is only pruned when at least one partition was detected, so
    running on a machine without WBFS hardware never wipes an existing library.
    Returns (refreshed, partitions, games).
    '''
    detectadas = detect_partitions()
    if not detectadas:
        return False, load_partitions(), load_games()

    with _write_lock, _session() as session:
        dispositivos = {info.device for info in detectadas}

        for particion in session.query(Particion).all():
            if particion.device not in dispositivos:
                session.query(Juego).filter(Juego.idParticion == particion.idParticion).delete()
                session.delete(particion)

        for info in detectadas:
            particion = session.query(Particion).filter(Particion.device == info.device).first()
            if particion is None:
                particion = Particion([
                    info.device, info.kind or 'wbfs',
                    '%sG' % info.used_gb, '%sG' % info.free_gb,
                    '%sG' % info.total_gb, info.vendor, '',
                ])
                session.add(particion)
            else:
                particion.tipo = info.kind or 'wbfs'
                particion.usado = info.used_gb
                particion.libre = info.free_gb
                particion.total = info.total_gb
                particion.fabricante = info.vendor
            session.flush()

            _reload_partition_games(session, particion, info.library_path)

    return True, load_partitions(), load_games()


# --------------------------------------------------------------- write access
#
# These replace the write methods of core.WiithonCORE (which imports GTK). Each
# call takes the writer lock, runs the bundled tool and commits one transaction;
# failures raise RepositoryError and roll the database back.

def rename_title(game, title):
    '''Rename the title stored on the partition and in the database.'''
    titulo = _validate_title(title)
    with _write_lock, _session() as session:
        juego = _require_game(session, game)
        _run_checked(_cmd(config.WBFS_APP, '-p', juego.particion.device,
                          'rename', juego.idgame, titulo), timeout=300)
        juego.title = titulo
        session.flush()
        return _game_info(juego)


def rename_idgame(game, new_idgame):
    '''Rename the IDGAME on the partition and in the database.'''
    codigo = _validate_idgame(new_idgame)
    if codigo == game.idgame:
        return game
    with _write_lock, _session() as session:
        juego = _require_game(session, game)
        existente = session.query(Juego).filter(
            Juego.idParticion == juego.idParticion,
            Juego.idgame == codigo).first()
        if existente is not None:
            raise RepositoryError(
                'Game %s already exists in %s' % (codigo, game.device))
        _run_checked(_cmd(config.WBFS_APP, '-p', juego.particion.device,
                          'rename_idgame', juego.idgame, codigo), timeout=300)
        juego.idgame = codigo
        session.flush()
        return _game_info(juego)


def delete_game(game):
    '''Delete a game from the partition and remove its database row.'''
    with _write_lock, _session() as session:
        juego = _require_game(session, game)
        particion = juego.particion
        _run_checked(_cmd(config.WBFS_APP, '-p', particion.device,
                          'rm', juego.idgame), timeout=300)
        session.delete(juego)
        session.flush()
        _refresh_partition_usage(session, particion)


def add_game(device, image_path):
    '''Add an ISO/WBFS/WDF image to *device*.

    Returns the stored GameInfo, or None when the bundled tool does not expose
    the IDGAME of the new image (WBFS/WDF without hexdump support).
    '''
    ruta = os.path.abspath(image_path or '')
    formato = detect_format(ruta)
    if formato is None:
        raise RepositoryError('Unsupported image format: %s' % image_path)
    if not os.path.isfile(ruta):
        raise RepositoryError('Image not found: %s' % image_path)
    if not device:
        raise RepositoryError('A target partition is required')

    idgame = util.getMagicISO(ruta, formato)
    if formato == 'iso' and idgame is None:
        raise RepositoryError(
            '%s is not a Wii image' % os.path.basename(ruta))

    with _write_lock, _session() as session:
        particion = _require_partition(session, device)
        if idgame is not None:
            existente = session.query(Juego).filter(
                Juego.idParticion == particion.idParticion,
                Juego.idgame == idgame).first()
            if existente is not None:
                raise RepositoryError(
                    'Game %s is already in %s' % (idgame, device))

        if formato == 'iso':
            comando = _cmd(config.WBFS_APP, '-p', device, 'add', ruta)
        elif formato == 'wbfs':
            comando = _cmd(config.WBFS_FILE, '-f', device, 'add_wbfs', ruta)
        else:
            comando = _cmd(config.WWT, '-qP', 'ADD', '-p', device, ruta)
        _run_checked(comando, timeout=3600)

        if not _reload_partition_games(session, particion):
            raise RepositoryError(
                'Could not list the games of %s after adding' % device)
        _refresh_partition_usage(session, particion)

        if idgame is None:
            return None
        juego = session.query(Juego).filter(
            Juego.idParticion == particion.idParticion,
            Juego.idgame == idgame).first()
        if juego is None:
            raise RepositoryError(
                '%s was added to %s but could not be found afterwards'
                % (idgame, device))
        return _game_info(juego)


def extract_game(game, destination, formato='iso',
                 wbfs_format=DEFAULT_WBFS_OUTPUT, overwrite=False):
    '''Extract a game as ISO/WBFS/WDF; returns the created file path.'''
    if formato not in ('iso', 'wbfs', 'wdf'):
        raise RepositoryError('Unsupported extract format: %s' % formato)

    destino = os.path.abspath(destination or '.')
    if not os.path.isdir(destino):
        raise RepositoryError('Destination folder does not exist: %s' % destination)

    salida = extracted_path(game, destino, formato)
    if os.path.exists(salida):
        if not overwrite:
            raise RepositoryError('%s already exists' % salida)
        os.remove(salida)

    if formato == 'iso':
        if not util.space_for_dvd_iso_wii(destino):
            raise RepositoryError('Not enough free space to extract the ISO')
        comando = _cmd(config.WBFS_APP, '-p', game.device, 'extract', game.idgame)
    elif formato == 'wbfs':
        comando = _cmd(config.WBFS_FILE, game.device, 'extract_wbfs',
                       game.idgame, '.', *shlex.split(wbfs_format))
    else:
        comando = _cmd(config.WWT, 'EXTRACT', '-qP', '-p', game.device,
                       '-oW', game.idgame)

    with _write_lock:
        _run_checked(comando, timeout=3600, cwd=destino)
        if not os.path.exists(salida):
            raise RepositoryError(
                'Extraction finished but %s was not created' % salida)
    return salida


def format_partition(partition):
    '''Format a FAT32 partition as WBFS and drop its stored games.'''
    if partition.kind != 'fat32':
        raise RepositoryError('Only FAT32 partitions can be formatted as WBFS')
    with _write_lock, _session() as session:
        particion = _require_partition(session, partition.device)
        _run_checked(_cmd(config.WBFS_APP, '-p', particion.device, 'formatear'),
                     timeout=1800)
        session.query(Juego).filter(
            Juego.idParticion == particion.idParticion).delete()
        particion.tipo = 'wbfs'
        _refresh_partition_usage(session, particion)
        session.flush()
        return _partition_info(session, particion)

