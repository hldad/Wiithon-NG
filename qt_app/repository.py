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
from qt_app.tasks import CommandError, run_command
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

# A Wii disc starts with the six-byte IDGAME and repeats it in the disc header
# at 0x00; the magic word lives at 0x18 of that header.  wbfs_file checks the
# same value before extracting, so an image without it is not a Wii disc.
WII_MAGIC = 0x5D1C9EA3
_WII_HEADER_SIZE = 0x20
_WBFS_HEADER_SIZE = 12
_WDF_MAGIC = b'WII\x01DISC'
_WDF_ID_OFFSET = 0x38


class RepositoryError(RuntimeError):
    '''A write operation was rejected or failed.

    Carries a message suitable for showing to the user; callers should not
    inspect the bundled tool output directly.
    '''


class RepositoryCancelled(RepositoryError):
    '''A write operation was cancelled before its helper finished.

    The helper has been terminated and reaped and the database transaction has
    been rolled back, so no library row is left half updated.  The partition
    itself is not transactional: the helper may have applied part of the
    change before it stopped.  Callers must refresh the library
    (`sync_library`) and treat the affected game/partition as unknown until
    they do.
    '''

    cancelled = True


@dataclass(frozen=True)
class ImageProbe:
    '''What a format probe could read from an image.

    Probes never raise: an unreadable or malformed image is reported through
    `errors`, while `warnings` covers values that could not be read without
    invalidating the image (the WDF game ID, for instance).
    '''
    idgame: str = ''
    errors: tuple = ()
    warnings: tuple = ()


@dataclass(frozen=True)
class ImageCheck:
    '''Reusable result of validating an image before it is added.

    `duplicate`/`duplicate_kind` keep the reason structured for the UI, and
    `errors` always carries the full message list (duplicates included) so a
    caller can show it verbatim or raise `RepositoryError`.
    '''
    image_path: str
    format: str = ''
    idgame: str = ''
    size_bytes: int = 0
    errors: tuple = ()
    warnings: tuple = ()
    duplicate: bool = False
    duplicate_kind: str = ''
    duplicate_detail: str = ''

    @property
    def ok(self):
        return not self.errors

    @property
    def message(self):
        return '\n'.join(self.errors)


@dataclass(frozen=True)
class ExtractTarget:
    '''Predicted destination of an extraction plus its validation errors.'''
    path: str
    format: str
    predictable: bool = True
    existing: bool = False
    overwrite: bool = False
    filesystem: str = ''
    free_bytes: int = -1
    required_bytes: int = 0
    errors: tuple = ()
    warnings: tuple = ()

    @property
    def ok(self):
        return not self.errors

    @property
    def message(self):
        return '\n'.join(self.errors)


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


def _run_checked(command, timeout=600, cwd=None, cancel=None):
    '''Run a write command, raising RepositoryError with its output on failure.

    The helper runs through `tasks.run_command`, which polls the child instead
    of blocking, so a set *cancel* event is noticed and the child is terminated
    and reaped.  Cancellation raises `RepositoryCancelled`; the database
    transaction is rolled back by `_session`, but the partition may already
    hold a partial change (the bundled tools are not transactional), so the
    caller must refresh the library afterwards.
    '''
    if cancel is not None and cancel.is_set():
        raise RepositoryCancelled(
            '%s was cancelled before it started' % command)
    try:
        resultado = run_command(command, timeout=timeout, cwd=cwd,
                                cancel=cancel, shell=True)
    except CommandError as error:
        raise RepositoryError('Could not run %s: %s' % (command, error))\
            from error
    except subprocess.TimeoutExpired:
        raise RepositoryError(
            'Could not run %s: timed out after %s seconds'
            % (command, timeout))
    lineas = [linea.strip() for linea in resultado.lines if linea.strip()]
    if resultado.cancelled:
        raise RepositoryCancelled(
            '%s was cancelled; the partition may hold a partial change'
            % command)
    if resultado.returncode != 0:
        detalle = '\n'.join(lineas[-3:]) or 'exit code %d' % resultado.returncode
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


# ------------------------------------------------------------------ image probes
#
# ISO and WBFS keep the Wii disc header at a known offset, so both the IDGAME
# and the 0x5D1C9EA3 magic word can be checked before handing the file to the
# bundled tools.  WDF stores the header inside its first data chunk, so only
# its own magic and a best-effort ID read are validated.  `IMAGE_PROBES` is the
# extension point: a new container format only needs a function returning an
# `ImageProbe` registered under its extension.

def _read_at(path, offset, size):
    with open(path, 'rb') as fichero:
        fichero.seek(offset)
        return fichero.read(size)


def _probe_idgame(cabecera):
    codigo = cabecera[:6].decode('ascii', 'replace')
    if _IDGAME_RE.match(codigo):
        return codigo, ''
    return '', 'Invalid game ID %r in the image header' % codigo


def _magic_error(nombre, magic):
    return '%s is not a Wii image (bad magic 0x%08X)' % (nombre, magic)


def _probe_iso(path):
    nombre = os.path.basename(path)
    try:
        cabecera = _read_at(path, 0, _WII_HEADER_SIZE)
    except OSError as error:
        return ImageProbe(errors=('Could not read %s: %s' % (nombre, error),))
    if len(cabecera) < _WII_HEADER_SIZE:
        return ImageProbe(errors=('%s is too small to be a Wii ISO' % nombre,))
    idgame, error = _probe_idgame(cabecera)
    magic = int.from_bytes(cabecera[0x18:0x1C], 'big')
    if magic != WII_MAGIC:
        return ImageProbe(idgame=idgame,
                          errors=(_magic_error(nombre, magic),))
    return ImageProbe(idgame=idgame, errors=(error,) if error else ())


def _probe_wbfs(path):
    nombre = os.path.basename(path)
    try:
        cabecera = _read_at(path, 0, _WBFS_HEADER_SIZE)
    except OSError as error:
        return ImageProbe(errors=('Could not read %s: %s' % (nombre, error),))
    if len(cabecera) < _WBFS_HEADER_SIZE or cabecera[:4] != b'WBFS':
        return ImageProbe(
            errors=('%s is not a WBFS image (bad magic)' % nombre,))
    # hd_sec_sz_s holds log2 of the header sector size; disc_info follows the
    # WBFS header (0x200 for files written by the bundled wbfs_file).
    try:
        disco = _read_at(path, 1 << cabecera[8], _WII_HEADER_SIZE)
    except OSError as error:
        return ImageProbe(errors=('Could not read %s: %s' % (nombre, error),))
    if len(disco) < _WII_HEADER_SIZE:
        return ImageProbe(errors=('%s is too small to be a WBFS image' % nombre,))
    idgame, error = _probe_idgame(disco)
    magic = int.from_bytes(disco[0x18:0x1C], 'big')
    if magic != WII_MAGIC:
        return ImageProbe(idgame=idgame,
                          errors=(_magic_error(nombre, magic),))
    return ImageProbe(idgame=idgame, errors=(error,) if error else ())


def _probe_wdf(path):
    nombre = os.path.basename(path)
    try:
        cabecera = _read_at(path, 0, _WDF_ID_OFFSET + 6)
    except OSError as error:
        return ImageProbe(errors=('Could not read %s: %s' % (nombre, error),))
    if cabecera[:len(_WDF_MAGIC)] != _WDF_MAGIC:
        return ImageProbe(
            errors=('%s is not a WDF image (bad magic)' % nombre,))
    codigo = cabecera[_WDF_ID_OFFSET:_WDF_ID_OFFSET + 6]\
        .decode('ascii', 'replace')
    if _IDGAME_RE.match(codigo):
        return ImageProbe(idgame=codigo)
    return ImageProbe(
        warnings=('Could not read the game ID from %s' % nombre,))


IMAGE_PROBES = {
    'iso': _probe_iso,
    'wbfs': _probe_wbfs,
    'wdf': _probe_wdf,
}


def probe_image(path):
    '''Inspect an image with the probe registered for its extension.

    Returns an `ImageProbe`; the file is never modified.  Unknown extensions
    and unreadable files come back as errors instead of exceptions.
    '''
    formato = detect_format(path)
    if formato is None:
        return ImageProbe(errors=('Unsupported image format: %s' % path,))
    return IMAGE_PROBES[formato](os.path.abspath(path))


def _file_identity(path):
    try:
        info = os.stat(path)
    except OSError:
        return None
    return (info.st_dev, info.st_ino)


def _same_image_file(left, right):
    '''True when both paths point at the same file (real path or inode).'''
    if not left or not right:
        return False
    if os.path.realpath(left) == os.path.realpath(right):
        return True
    identidad = _file_identity(left)
    return identidad is not None and identidad == _file_identity(right)


def check_add_image(device, image_path, seen_paths=None):
    '''Validate an image before adding it to *device*.

    Extends the extension check with the two expensive mistakes the UI must
    catch first: a game that already exists in the target partition (same
    IDGAME) and a file that was already queued in the same batch (same real
    path or inode, matched against `seen_paths`).  Passing an empty *device*
    skips the library checks, which lets a caller validate a file before a
    partition is selected.

    Returns an `ImageCheck`; all problems are reported in `errors` so the
    caller can show them or raise `RepositoryError`.
    '''
    ruta = os.path.abspath(image_path or '')
    formato = detect_format(ruta)
    if formato is None:
        return ImageCheck(ruta, errors=(
            'Unsupported image format: %s' % image_path,))
    if not os.path.isfile(ruta):
        return ImageCheck(ruta, format=formato, errors=(
            'Image not found: %s' % image_path,))

    try:
        tamano = os.path.getsize(ruta)
    except OSError:
        tamano = 0

    sonda = probe_image(ruta)
    errores = list(sonda.errors)
    duplicado = False
    motivo = ''
    detalle = ''

    for otro in seen_paths or ():
        if _same_image_file(ruta, str(otro)):
            duplicado = True
            motivo = 'file'
            detalle = 'The file %s is already queued in this batch' % ruta
            errores.append(detalle)
            break

    if device and not duplicado:
        with _session() as session:
            try:
                particion = _require_partition(session, device)
            except RepositoryError as error:
                errores.append(str(error))
            else:
                if sonda.idgame:
                    existente = session.query(Juego).filter(
                        Juego.idParticion == particion.idParticion,
                        Juego.idgame == sonda.idgame).first()
                    if existente is not None:
                        duplicado = True
                        motivo = 'idgame'
                        detalle = 'Game %s is already in %s' % (
                            sonda.idgame, device)
                        errores.append(detalle)

    return ImageCheck(
        image_path=ruta,
        format=formato,
        idgame=sonda.idgame,
        size_bytes=tamano,
        errors=tuple(errores),
        warnings=sonda.warnings,
        duplicate=duplicado,
        duplicate_kind=motivo,
        duplicate_detail=detalle,
    )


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


# ------------------------------------------------------------ extract targets
#
# Filename rules are reproduced from the bundled tools so the caller learns the
# destination before the extraction starts:
#
#   ISO   wiithon_wrapper  header title with ' ', '/' and ':' -> '_' + '.iso'
#   WBFS  wbfs_file -l X   f0 ID.wbfs | f1 ID_TITLE.wbfs | f2 TITLE [ID].wbfs
#                          d0 ID/ID.wbfs | d1 ID_TITLE/ID.wbfs
#                          d2 TITLE [ID]/ID.wbfs (also the tool default)
#   WDF   wwt -oW          normalized title + ' [ID].wdf'
#
# wbfs_file sanitizes the header title (invalid path characters and control
# bytes become '_') and wwt collapses separators while normalizing the name, so
# both rules are reproduced here instead of guessing with the raw DB title.

_WBFS_LAYOUTS = ('f0', 'f1', 'f2', 'd0', 'd1', 'd2')
_WBFS_INVALID_TITLE = frozenset('/\\:|<>?*"\'')
_WWT_SAFE_PUNCTUATION = frozenset("_+-=%'\"$&,.!()[]{}<>")
_FAT_FILESYSTEMS = frozenset(('vfat', 'msdos', 'fat'))
_FAT_MAX_FILE_BYTES = 4 * 1024 ** 3 - 1
_ISO_REQUIRED_BYTES = 4693504 * 1024


def _wrapper_iso_title(title):
    '''Reproduce wiithon_wrapper's ISO name (space, '/', ':' become '_').'''
    return (title or '').replace(' ', '_').replace('/', '_').replace(':', '_')


def _wbfs_file_title(title):
    '''Reproduce wbfs_file get_id_title() for the 64-byte header title.'''
    texto = title or ''
    inicio = 0
    while inicio < 64 and inicio < len(texto) and texto[inicio] == ' ':
        inicio += 1
    texto = texto[inicio:inicio + 64].rstrip(' ')
    return ''.join(
        '_' if caracter in _WBFS_INVALID_TITLE or ord(caracter) < 0x20
        else caracter for caracter in texto)


def _wwt_file_title(title):
    '''Reproduce wwt NormalizeFileName() for printable ASCII titles.'''
    salida = []
    espacio_pendiente = True
    for caracter in title or '':
        if caracter == ':':
            if not espacio_pendiente:
                salida.append(' ')
            salida.extend(('-', ' '))
            espacio_pendiente = True
        elif (caracter.isascii() and caracter.isalnum()) \
                or caracter in _WWT_SAFE_PUNCTUATION:
            salida.append(caracter)
            espacio_pendiente = False
        elif not espacio_pendiente:
            salida.append(' ')
            espacio_pendiente = True
    resultado = ''.join(salida)
    return resultado[:-1] if resultado.endswith(' ') else resultado


def wbfs_output_layout(wbfs_format=DEFAULT_WBFS_OUTPUT):
    '''Return the wbfs_file layout code (f0..d2) selected by *wbfs_format*.

    Accepts the `FORMATO_WBFS_SALIDA` preference (`-l f1` by default) plus the
    `-b`/`-d` aliases.  Raising here is the "cannot predict the file name"
    path: an unknown layout is reported before any file is written.
    '''
    tokens = shlex.split(wbfs_format or '')
    layout = 'd2'  # wbfs_file's built-in default when no -l/-b/-d is given
    indice = 0
    while indice < len(tokens):
        token = tokens[indice]
        if token == '-l':
            if indice + 1 >= len(tokens):
                raise RepositoryError(
                    'Cannot predict the WBFS file name: -l needs a layout')
            layout = tokens[indice + 1]
            indice += 2
            continue
        if token.startswith('-l') and len(token) > 2:
            layout = token[2:]
        elif token == '-b':
            layout = 'f0'
        elif token == '-d':
            layout = 'd1'
        indice += 1
    if layout not in _WBFS_LAYOUTS:
        raise RepositoryError(
            'Cannot predict the WBFS file name: unsupported output layout %r '
            '(expected one of %s)' % (layout, ', '.join(_WBFS_LAYOUTS)))
    return layout


def extract_relative_path(game, formato='iso', wbfs_format=DEFAULT_WBFS_OUTPUT):
    '''Return the path the bundled tool writes, relative to the destination.'''
    if formato == 'iso':
        if not (game.title or '').strip():
            raise RepositoryError(
                'Cannot predict the ISO file name: the game has no title')
        return '%s.iso' % _wrapper_iso_title(game.title)
    if formato == 'wdf':
        return '%s [%s].wdf' % (_wwt_file_title(game.title), game.idgame)
    if formato == 'wbfs':
        layout = wbfs_output_layout(wbfs_format)
        idgame = game.idgame
        titulo = _wbfs_file_title(game.title)
        if layout == 'f0':
            return '%s.wbfs' % idgame
        if layout == 'f1':
            return '%s_%s.wbfs' % (idgame, titulo)
        if layout == 'f2':
            return '%s [%s].wbfs' % (titulo, idgame)
        carpeta = {
            'd0': idgame,
            'd1': '%s_%s' % (idgame, titulo),
            'd2': '%s [%s]' % (titulo, idgame),
        }[layout]
        return os.path.join(carpeta, '%s.wbfs' % idgame)
    raise RepositoryError('Unsupported extract format: %s' % formato)


def extracted_path(game, destination, formato='iso',
                   wbfs_format=DEFAULT_WBFS_OUTPUT):
    '''Name the file the bundled tool writes for *game* (no existence check).'''
    return os.path.join(
        os.path.abspath(destination or '.'),
        extract_relative_path(game, formato, wbfs_format))


def _filesystem_of(path):
    '''Filesystem type of *path*, from the longest matching mount point.'''
    ruta = os.path.abspath(path)
    resultado = ''
    punto_mas_largo = ''
    for _device, punto, sistema in _mount_table():
        limpio = punto.rstrip('/') or '/'
        if ruta == punto or ruta.startswith(limpio + '/'):
            if len(punto) > len(punto_mas_largo):
                punto_mas_largo = punto
                resultado = sistema
    return resultado


def _free_bytes(path):
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return -1


def extract_target(game, destination, formato='iso',
                   wbfs_format=DEFAULT_WBFS_OUTPUT, overwrite=False):
    '''Validate one extraction without writing anything.

    Returns an `ExtractTarget` with the predicted path and every problem found:
    an unsupported/unpredictable name, a missing or read-only folder, an
    existing file (unless *overwrite*), the FAT 4 GiB per-file limit and the
    free-space check.  `path` is empty when the name cannot be predicted.
    '''
    if formato not in ('iso', 'wbfs', 'wdf'):
        return ExtractTarget('', formato, predictable=False,
                             overwrite=overwrite,
                             errors=('Unsupported extract format: %s' % formato,))

    destino = os.path.abspath(destination or '.')
    try:
        salida = extracted_path(game, destino, formato, wbfs_format)
    except RepositoryError as error:
        return ExtractTarget('', formato, predictable=False,
                             overwrite=overwrite, errors=(str(error),))

    if not os.path.isdir(destino):
        return ExtractTarget(
            salida, formato, overwrite=overwrite,
            errors=('Destination folder does not exist: %s' % destination,))

    errores = []
    avisos = []
    sistema = _filesystem_of(destino)
    libre = _free_bytes(destino)
    existente = os.path.exists(salida)

    if not os.access(destino, os.W_OK):
        errores.append('Destination folder is not writable: %s' % destino)
    if existente and not overwrite:
        errores.append('%s already exists' % salida)
    if existente and os.path.isdir(salida):
        errores.append('%s is a directory, not an extractable file' % salida)

    if formato == 'iso':
        requerido = _ISO_REQUIRED_BYTES
    else:
        requerido = int((game.size_gb or 0) * 1024 ** 3)
        if requerido <= 0:
            avisos.append(
                'The size of %s is unknown; free space was not verified'
                % (game.idgame or game.title))

    if requerido > 0 and sistema in _FAT_FILESYSTEMS \
            and requerido > _FAT_MAX_FILE_BYTES:
        errores.append(
            '%s cannot store a %s file larger than 4 GiB; use NTFS/ext4 or '
            'extract the game as WBFS/WDF' % (sistema, formato.upper()))
    if requerido > 0 and libre >= 0 and libre < requerido:
        errores.append(
            'Not enough free space to extract the %s: %.2f GiB required, '
            '%.2f GiB available'
            % (formato.upper(), requerido / 1024 ** 3, libre / 1024 ** 3))

    return ExtractTarget(
        path=salida,
        format=formato,
        existing=existente,
        overwrite=overwrite,
        filesystem=sistema,
        free_bytes=libre,
        required_bytes=requerido,
        errors=tuple(errores),
        warnings=tuple(avisos),
    )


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

def rename_title(game, title, cancel_event=None):
    '''Rename the title stored on the partition and in the database.

    *cancel_event* is an optional ``threading.Event``; setting it stops the
    helper and raises `RepositoryCancelled`.  The database transaction is
    rolled back, but the partition may keep a partial change, so the caller
    must refresh the library.
    '''
    titulo = _validate_title(title)
    with _write_lock, _session() as session:
        juego = _require_game(session, game)
        _run_checked(_cmd(config.WBFS_APP, '-p', juego.particion.device,
                          'rename', juego.idgame, titulo), timeout=300,
                     cancel=cancel_event)
        juego.title = titulo
        session.flush()
        return _game_info(juego)


def rename_idgame(game, new_idgame, cancel_event=None):
    '''Rename the IDGAME on the partition and in the database.

    *cancel_event* stops the helper and raises `RepositoryCancelled`; the
    database is rolled back, but the partition may keep a partial change, so
    the caller must refresh the library.
    '''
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
                          'rename_idgame', juego.idgame, codigo), timeout=300,
                     cancel=cancel_event)
        juego.idgame = codigo
        session.flush()
        return _game_info(juego)


def delete_game(game, cancel_event=None):
    '''Delete a game from the partition and remove its database row.

    *cancel_event* stops the helper and raises `RepositoryCancelled`; the
    database is rolled back, but the partition may keep a partial change, so
    the caller must refresh the library.
    '''
    with _write_lock, _session() as session:
        juego = _require_game(session, game)
        particion = juego.particion
        _run_checked(_cmd(config.WBFS_APP, '-p', particion.device,
                          'rm', juego.idgame), timeout=300,
                     cancel=cancel_event)
        session.delete(juego)
        session.flush()
        _refresh_partition_usage(session, particion)


def add_game(device, image_path):
    '''Add an ISO/WBFS/WDF image to *device*.

    The image goes through `check_add_image()` first, so unsupported formats,
    non-Wii images, duplicate IDGAMEs and already-queued files are rejected
    before the bundled tool runs.  Returns the stored GameInfo, or None when
    the IDGAME of the new image could not be read (WDF without a readable ID).
    '''
    if not device:
        raise RepositoryError('A target partition is required')
    comprobacion = check_add_image(device, image_path)
    if not comprobacion.ok:
        raise RepositoryError(comprobacion.message)

    ruta = comprobacion.image_path
    formato = comprobacion.format
    idgame = comprobacion.idgame or None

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


def _extraction_outputs(destination, parent, extension):
    '''Files with *extension* in *parent* (and one level below *destination*).

    Used to recover the real output name when the header title differs from
    the stored title; the scan stays bounded (no recursive walk of the whole
    destination tree).
    '''
    encontrados = set()
    try:
        encontrados.update(
            os.path.join(parent, nombre)
            for nombre in os.listdir(parent)
            if nombre.lower().endswith(extension))
    except OSError:
        pass
    if parent != destination:
        try:
            for entrada in os.scandir(destination):
                if not entrada.is_dir():
                    continue
                try:
                    encontrados.update(
                        os.path.join(entrada.path, nombre)
                        for nombre in os.listdir(entrada.path)
                        if nombre.lower().endswith(extension))
                except OSError:
                    continue
        except OSError:
            pass
    return encontrados


def extract_game(game, destination, formato='iso',
                 wbfs_format=DEFAULT_WBFS_OUTPUT, overwrite=False):
    '''Extract a game as ISO/WBFS/WDF; returns the created file path.

    The destination is validated with `extract_target()` first.  For WBFS/WDF
    the tool names the file from the on-disc title, which may differ from the
    stored one; when the predicted path is missing and exactly one new file
    with the right extension appeared, that file is returned instead.  No new
    file (or several candidates) is reported as a `RepositoryError`.
    '''
    destino = os.path.abspath(destination or '.')
    objetivo = extract_target(game, destino, formato, wbfs_format,
                              overwrite=overwrite)
    if not objetivo.ok:
        raise RepositoryError(objetivo.message)

    salida = objetivo.path
    if objetivo.existing:
        try:
            os.remove(salida)
        except OSError as error:
            raise RepositoryError('Could not remove %s: %s' % (salida, error))

    padre = os.path.dirname(salida)
    extension = os.path.splitext(salida)[1].lower()
    antes = _extraction_outputs(destino, padre, extension)

    if formato == 'iso':
        comando = _cmd(config.WBFS_APP, '-p', game.device, 'extract',
                       game.idgame)
    elif formato == 'wbfs':
        comando = _cmd(config.WBFS_FILE, game.device, 'extract_wbfs',
                       game.idgame, '.', *shlex.split(wbfs_format))
    else:
        comando = _cmd(config.WWT, 'EXTRACT', '-qP', '-p', game.device,
                       '-oW', game.idgame)

    with _write_lock:
        _run_checked(comando, timeout=3600, cwd=destino)
        if not os.path.exists(salida):
            creados = sorted(_extraction_outputs(destino, padre, extension)
                             - antes)
            if len(creados) == 1:
                salida = creados[0]
            elif not creados:
                raise RepositoryError(
                    'Extraction finished but %s was not created' % salida)
            else:
                raise RepositoryError(
                    'Extraction finished but the output file is ambiguous: %s'
                    % ', '.join(creados))
    return salida


def format_partition(partition, cancel_event=None):
    '''Format a FAT32 partition as WBFS and drop its stored games.

    *cancel_event* stops the helper and raises `RepositoryCancelled`; the
    database is rolled back, but the partition may keep a partial format, so
    the caller must refresh the library (and must not assume the partition is
    still FAT32).
    '''
    if partition.kind != 'fat32':
        raise RepositoryError('Only FAT32 partitions can be formatted as WBFS')
    with _write_lock, _session() as session:
        particion = _require_partition(session, partition.device)
        _run_checked(_cmd(config.WBFS_APP, '-p', particion.device, 'formatear'),
                     timeout=1800, cancel=cancel_event)
        session.query(Juego).filter(
            Juego.idParticion == particion.idParticion).delete()
        particion.tipo = 'wbfs'
        _refresh_partition_usage(session, particion)
        session.flush()
        return _partition_info(session, particion)

