#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Data access layer for the PySide6 front-end.

Only the GTK-free business modules are imported, so this module can be used
without PyGObject installed. Every public function opens its own SQLAlchemy
session (sessions are not shared between the UI and worker threads) and
returns plain dataclasses, keeping ORM objects out of the Qt layer.
'''

import errno
import logging
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy.orm import sessionmaker

from wiithon_ng.core import config, util
from wiithon_ng.services import archive, toolchain, wiitdb_import
from wiithon_ng.services.device import shared_locks
from wiithon_ng.services.progress import Progress, parse_progress
from wiithon_ng.services.tasks import (
    CommandError, Priority, clone_all_task as _clone_all_task,
    rar_add_task as _rar_add_task, run_command,
)
from wiithon_ng.services.toolchain import (
    ToolNotAvailable, Toolchain, parse_listing, parse_space,
)
from wiithon_ng.core import wiitdb_schema
from wiithon_ng.core.wiitdb_schema import (
    Juego, JuegoDescripcion, JuegoWIITDB, Particion, Preferencia,
)

_LOG = logging.getLogger(__name__)

# Configured by initialize(); importing the library never opens the default DB.
_engine = None
_Session = None
_initialization_lock = threading.RLock()


@dataclass(frozen=True)
class StorageInfo:
    """Effective storage locations after :func:`initialize`."""

    database_path: str
    database_url: str
    data_dir: str
    cache_dir: str
    state_dir: str
    runtime_dir: str
    schema_created: bool = False


def initialize(paths=None, database_path=None, create_schema=False,
               engine=None):
    """Configure database-backed services for this process.

    This is the single explicit initialization entry point.  It never deletes
    old database versions and never copies bundled covers.

    :param paths: optional profile root (``config``/``data``/``cache``/
        ``state``/``runtime`` children) or a mapping of those directory names.
        When omitted, the XDG paths resolved at import time are used.
    :param database_path: optional SQLite file path.  It overrides only the
        database location; no unrelated XDG directories are created.
    :param create_schema: create all ORM tables with ``checkfirst`` semantics.
        This is safe for an existing compatible schema but is not a migration.
    :param engine: optional pre-built SQLAlchemy engine for embedding/tests.
    :returns: :class:`StorageInfo` describing the active configuration.
    :raises TypeError: if *paths* has an unsupported type.
    :raises OSError: if a required parent directory cannot be created.
    """
    global _engine, _Session, COVER_DIRS

    with _initialization_lock:
        if engine is None and database_path is None and paths is None \
                and _engine is not None and not create_schema \
                and (_engine.url.database or '') == config.HOME_WIITHON_BDD_BDD:
            return StorageInfo(
                database_path=str(_engine.url.database or ''),
                database_url=str(_engine.url), data_dir=config.DATA_DIR,
                cache_dir=config.CACHE_DIR, state_dir=config.STATE_DIR,
                runtime_dir=config.RUNTIME_DIR, schema_created=False)
        schema_created = False
        old_paths = config.snapshot_paths()
        old_cover_dirs = COVER_DIRS
        candidate_engine = None
        published = False
        try:
            if paths is not None:
                config.configure_paths(paths)
                config.crear_directorios()
                if database_path is None:
                    database_path = config.HOME_WIITHON_BDD_BDD
            elif database_path is None and engine is None:
                # Application default: prepare the complete XDG profile, as
                # 0.11 did at startup, but only after this explicit call.
                config.crear_directorios()
                database_path = config.HOME_WIITHON_BDD_BDD
            elif database_path is not None:
                database_path = os.path.abspath(os.path.expanduser(
                    os.fspath(database_path)))
                parent = os.path.dirname(database_path)
                if parent:
                    os.makedirs(parent, exist_ok=True)

            if engine is None:
                candidate_engine = util.getBDD(database_path)
                new_engine = candidate_engine
            else:
                new_engine = engine
            if database_path is None:
                try:
                    database_path = new_engine.url.database or ''
                except AttributeError:
                    database_path = ''

            # Create/check the schema before publishing a new engine.  A
            # failed connect/DDL therefore leaves the old storage usable.
            if create_schema:
                wiitdb_schema.Base.metadata.create_all(new_engine)
                schema_created = True

            previous_engine = _engine
            if previous_engine is not None and previous_engine is not new_engine:
                try:
                    wiitdb_schema.remove_current_session()
                except Exception:
                    _LOG.debug('could not remove legacy scoped session',
                               exc_info=True)
            _engine = new_engine
            _Session = sessionmaker(bind=_engine, expire_on_commit=False)
            wiitdb_schema.configure_engine(_engine)
            wiitdb_import.reset_default_session_factory()
            published = True

            if previous_engine is not None and previous_engine is not new_engine:
                try:
                    previous_engine.dispose()
                except Exception:
                    _LOG.debug('could not dispose previous database engine',
                               exc_info=True)
        except Exception:
            config.restore_paths(old_paths)
            COVER_DIRS = old_cover_dirs
            if not published and candidate_engine is not None:
                candidate_engine.dispose()
            raise

        COVER_DIRS = (
            config.HOME_WIITHON_CARATULAS_3D,
            config.HOME_WIITHON_CARATULAS,
            config.HOME_WIITHON_CARATULAS_TOTAL,
        )
        return StorageInfo(
            database_path=str(database_path or ''),
            database_url=str(_engine.url),
            data_dir=config.DATA_DIR,
            cache_dir=config.CACHE_DIR,
            state_dir=config.STATE_DIR,
            runtime_dir=config.RUNTIME_DIR,
            schema_created=schema_created,
        )


def reset_storage():
    """Dispose and detach the process engine (primarily for tests).

    Does not delete any database file or user directory.  Database operations
    raise :class:`wiithon_ng.core.util.StorageNotInitialized` afterwards until
    :func:`initialize` is called again.
    """
    global _engine, _Session
    with _initialization_lock:
        previous = _engine
        _engine = None
        _Session = None
        wiitdb_schema.configure_engine(None)
        wiitdb_import.reset_default_session_factory()
        if previous is not None:
            previous.dispose()


def _require_session_factory():
    if _Session is None:
        raise util.StorageNotInitialized(
            'Wiithon-NG storage is not initialized; call '
            'wiithon_ng.api.initialize() or repository.initialize() first')
    return _Session

# Serialises the database transaction itself, never the external tool or the
# device.  Device access is serialised per partition through the registry the
# task queue also uses (`wiithon_ng.services.device.shared_locks`), so a
# queued ``wwt`` job and a direct FAT32 write cannot touch one device at the
# same time while different devices stay independent.
_write_lock = threading.RLock()


@contextmanager
def _device_lock(*devices, cancel_event=None):
    '''Hold the shared per-device locks of *devices* in a deterministic order.

    The queue and the repository use the same registry, so a write helper can
    never overlap a queued job on the same partition.  Locks are taken sorted
    (no deadlock with another repository call) and polled with a short timeout
    so a cancel request raised while waiting is honoured instead of hanging.
    '''
    ordered = sorted({device for device in devices if device})
    registry = shared_locks()
    taken = []
    try:
        for device in ordered:
            while not registry.try_acquire(device):
                _check_cancel(
                    cancel_event,
                    'The operation was cancelled while waiting for %s'
                    % device)
                time.sleep(0.1)
            taken.append(device)
        yield
    finally:
        for device in reversed(taken):
            registry.release(device)

DEFAULT_WBFS_OUTPUT = '-l f1'
_IDGAME_RE = re.compile(r'^[A-Z0-9]{6}$')

# Mount roots where removable media shows up, and the filesystems that are
# allowed to carry a `wbfs` folder outside those roots.
_MEDIA_ROOTS = ('/run/media/', '/media/', '/mnt/')
_WBFS_DIR_FILESYSTEMS = frozenset(
    ('vfat', 'msdos', 'fat', 'exfat', 'ntfs', 'ntfs3', 'fuseblk'))
# Filesystems a FAT32 drive can be mounted as (Linux reports FAT12/16/32 as
# `vfat`; `msdos`/`fat` cover older mounts).
_FAT32_FILESYSTEMS = frozenset(('vfat', 'msdos', 'fat', 'fat32'))
# Mount points that belong to the running system: they are never offered as a
# Wiithon-NG drive.  `/boot/efi` matters because the EFI partition is FAT32 and
# would otherwise look like an empty FAT32 drive.
_SYSTEM_MOUNTS = frozenset(
    ('/', '/boot', '/boot/efi', '/boot/firmware', '/efi'))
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
class Fat32AddTarget:
    '''Predicted `<wbfs>/<title> [IDGAME]/<IDGAME>.wbfs` path of a FAT32 add.

    `errors` always carries every problem found (including the duplicates
    reported by `ImageCheck`), and `directory` is the game folder the add will
    create.  `required_bytes` is a conservative free-space estimate: the
    scrubbed `.wbfs` is usually smaller than the source image.
    '''
    image_path: str
    format: str = ''
    device: str = ''
    idgame: str = ''
    title: str = ''
    mount_point: str = ''
    library_path: str = ''
    directory: str = ''
    path: str = ''
    size_bytes: int = 0
    required_bytes: int = 0
    free_bytes: int = -1
    duplicate: bool = False
    duplicate_kind: str = ''
    duplicate_detail: str = ''
    errors: tuple = ()
    warnings: tuple = ()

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
class CloneTarget:
    '''Validation of a 1:1 clone before anything is written.

    Both partitions must be WBFS: the bundled wrapper copies WBFS blocks, so it
    can neither read the FAT32 ``wbfs/`` folder layout nor create it on the
    target.  FAT32 targets must be formatted as WBFS first.
    '''
    source: str
    target: str
    idgame: str = ''
    title: str = ''
    source_kind: str = ''
    target_kind: str = ''
    required_bytes: int = 0
    free_bytes: int = -1
    existing: bool = False
    errors: tuple = ()
    warnings: tuple = ()

    @property
    def ok(self):
        return not self.errors

    @property
    def message(self):
        return '\n'.join(self.errors)


@dataclass(frozen=True)
class ConvertTarget:
    '''Predicted destination of an image conversion plus its problems.

    `path` is empty when the name cannot be predicted (unsupported pair or an
    unreadable disc header); the caller must then refuse the conversion.
    '''
    origin: str
    origin_format: str
    target_format: str
    path: str
    tool: str = ''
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
class ConvertResult:
    '''Created file of a conversion.'''
    origin: str
    path: str
    target_format: str
    size_bytes: int = 0
    warnings: tuple = ()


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
    # Where the partition is mounted (empty for an unmounted drive).  FAT32
    # targets, including empty ones, are reported with it so the UI can offer
    # them for formatting without a second mount-table lookup.
    mount_point: str = ''
    # True when `<mount>/wbfs` already holds a `.wbfs` game, i.e. the drive
    # already is a FAT32 game library and must not be mistaken for an empty
    # (formatable) drive.
    has_wbfs_library: bool = False

    @property
    def title(self):
        return self.vendor.strip() or self.device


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


@dataclass(frozen=True)
class CloneResult:
    '''Outcome of a clone plus the partition whose library went stale.'''
    game: GameInfo
    source_device: str
    target_device: str
    refresh_device: str
    warnings: tuple = ()


@dataclass(frozen=True)
class ArchiveAddResult:
    '''Outcome of unpacking one RAR/7z archive into a partition.

    `images` are the ISO/WBFS/WDF files found in the archive (recursively),
    `added` the games the existing add flow stored, `skipped` the images that
    were not added because the same game was already there, and `errors` the
    messages that blocked an image or the unpack itself.  `cancelled` is True
    when the caller stopped the job: whatever was added before that stays
    added, and the temporary folder has already been removed.
    '''
    archive: str
    tool: str = ''
    images: tuple = ()
    added: tuple = ()
    skipped: tuple = ()
    errors: tuple = ()
    cancelled: bool = False
    refresh_device: str = ''

    @property
    def ok(self):
        return not self.errors and not self.cancelled

    @property
    def message(self):
        return '\n'.join(self.errors)

    @property
    def error(self):
        '''Failure text for the task queue's handler protocol.'''
        return self.message


@dataclass(frozen=True)
class DirectoryScan:
    '''Images and RAR/7z archives found below one folder, recursively.'''
    root: str
    images: tuple = ()
    archives: tuple = ()
    errors: tuple = ()

    @property
    def ok(self):
        return not self.errors

    @property
    def message(self):
        return '\n'.join(self.errors)


@contextmanager
def _session():
    session = _require_session_factory()()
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


def _toolchain():
    '''Resolved paths of ``wwt``/``wit``/``wdf``/``bsdtar`` for this call.

    Resolution is cheap (environment, ``PATH`` and, for ``wwt``, the bundled
    build) and happens per operation so installing a tool does not need an
    application restart.
    '''
    return Toolchain.from_config()


def _require_tool(name, herramientas=None):
    '''Path of *name*, raising `RepositoryError` with the install hint.'''
    herramientas = herramientas if herramientas is not None else _toolchain()
    try:
        return herramientas.require(name)
    except ToolNotAvailable as error:
        raise RepositoryError(str(error)) from error


def _run_checked(argv, timeout=600, cwd=None, cancel=None,
                 on_progress=None):
    '''Run one write command, raising RepositoryError with its output.

    *argv* is an argument list (never a shell string): device paths, titles and
    mount points may contain spaces, quotes or non-ASCII text.  The command
    runs through `tasks.run_command`, which polls the child instead of blocking,
    so a set *cancel* event is noticed and the child is terminated and reaped.
    Cancellation raises `RepositoryCancelled`; the database transaction is
    rolled back by `_session`, but the partition may already hold a partial
    change (the system tools are not transactional), so the caller must refresh
    the library afterwards.  *on_progress* receives a
    `wiithon_ng.services.progress.Progress` for every output line that carries one.

    The wiimms tools exit with 1..3 for "files differ / job ignored / warning",
    which finish the job; anything above that is a real error and is reported
    with its meaning (see `wiithon_ng.services.toolchain.describe_exit`).
    '''
    argv = tuple(str(parte) for parte in argv)
    comando = ' '.join(argv)
    if cancel is not None and cancel.is_set():
        raise RepositoryCancelled(
            '%s was cancelled before it started' % comando)

    def _on_line(linea):
        if on_progress is None:
            return
        progreso = parse_progress(linea)
        if progreso is not None:
            on_progress(progreso)

    try:
        resultado = run_command(argv, timeout=timeout, cwd=cwd,
                                cancel=cancel, shell=False,
                                on_line=_on_line if on_progress else None)
    except CommandError as error:
        raise RepositoryError('Could not run %s: %s' % (comando, error))\
            from error
    except subprocess.TimeoutExpired:
        raise RepositoryError(
            'Could not run %s: timed out after %s seconds'
            % (comando, timeout))
    lineas = [linea.strip() for linea in resultado.lines if linea.strip()]
    if resultado.cancelled:
        raise RepositoryCancelled(
            '%s was cancelled; the partition may hold a partial change'
            % comando)
    if not toolchain.is_success(resultado.returncode):
        detalle = ('\n'.join(lineas[-3:])
                   or toolchain.describe_exit(resultado.returncode))
        raise RepositoryError('%s\n%s' % (comando, detalle))
    return lineas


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


def _partition_info(session, particion, mounts=None):
    '''Dataclass for one row, refreshing FAT32 mount/library status.

    The mount point and `has_wbfs_library` are not stored in the legacy
    `particion` table, so they are rebuilt from the mount table; WBFS
    partitions have no mount point at all.
    '''
    punto = ''
    biblioteca = False
    if (particion.tipo or '').lower() == 'fat32':
        punto = _mount_point_for(particion.device, mounts)
        biblioteca = bool(punto and _wbfs_folder(punto))
    return PartitionInfo(
        device=particion.device,
        kind=particion.tipo or '',
        used_gb=particion.usado or 0.0,
        free_gb=particion.libre or 0.0,
        total_gb=particion.total or 0.0,
        vendor=particion.fabricante or '',
        games=session.query(Juego).filter(
            Juego.idParticion == particion.idParticion).count(),
        mount_point=punto,
        has_wbfs_library=biblioteca,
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


def _list_partition_games(device, library_path=''):
    '''Read the game list of one partition without touching the database.

    `library_path` points at a ``<mount>/wbfs`` folder; those partitions keep
    their games as `.wbfs` files and are listed by scanning the folder.  All
    other partitions are listed by ``wwt -H -l ls`` and parsed with
    `wiithon_ng.services.toolchain.parse_listing`.  Returns ``None`` when the
    tool failed, so the caller keeps the stored rows instead of replacing them
    with a partial listing.
    '''
    if library_path:
        return _scan_wbfs_dir(library_path)

    herramienta = _toolchain().wwt
    codigo, lineas = _run(
        list(toolchain.list_command(herramienta, device)))
    if codigo != 0:
        return None
    juegos = []
    for listado in parse_listing(lineas):
        try:
            juegos.append(Juego(
                [listado.idgame, listado.title, listado.size_gb]))
        except (util.SintaxisInvalida, ValueError):
            continue
    return juegos


def _store_partition_games(session, particion, juegos):
    '''Replace the stored game rows of *particion* inside one transaction.'''
    session.query(Juego).filter(
        Juego.idParticion == particion.idParticion).delete()
    for juego in juegos:
        juego.particion = particion
        session.add(juego)
    session.flush()


def _partition_usage(device):
    '''Best-effort ``wwt df`` values of *device*, or ``None``.

    Kept outside the database transaction and outside ``_write_lock`` so the
    transaction never covers an external command.
    '''
    herramienta = _toolchain().wwt
    codigo, lineas = _run(
        list(toolchain.space_command(herramienta, device)), timeout=20)
    if codigo != 0 or not lineas:
        return None
    return parse_space(lineas)


def _apply_partition_usage(particion, espacio):
    if espacio is None:
        return
    particion.usado = espacio.used_gb
    particion.libre = espacio.free_gb
    particion.total = espacio.total_gb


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

# FAT32 `wbfs/` libraries keep one directory per game:
# `<mount>/wbfs/<title> [IDGAME]/<IDGAME>.wbfs`, which is wbfs_file's `-l d2`
# layout.  Characters FAT/exFAT reject in a name are replaced with a space, and
# `_` is replaced too because the folder scan (`_wbfs_title`) turns `_` back
# into a space: the stored title must survive a rescan unchanged.
_WBFS_LIBRARY_DIR = 'wbfs'
_FAT32_NAME_INVALID = frozenset('/\\:*?"<>|')
_FAT32_TITLE_MAX = 160
_FAT32_TEMP_PREFIX = '.wiithon-ng-add-'
# Chunked Python-side copy: one poll per MiB keeps cancellation responsive
# without throwing away the kernel copy (`copy_file_range`).  Filesystems or
# kernels that do not support it fall back to read/write.
_COPY_CHUNK = 1024 * 1024
_COPY_RANGE_FALLBACK = frozenset((
    errno.EXDEV, errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP, errno.ENOTSUP,
))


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


def _wbfs_layout_name(title, idgame, layout, extension='.wbfs'):
    '''Reproduce wbfs_file's `layout_fmt` + directory naming for one disc.

    Used both by extraction (``-l`` layout from `FORMATO_WBFS_SALIDA`) and by
    conversion (the tool's default ``d2`` layout when no ``-l`` is passed).
    '''
    titulo = _wbfs_file_title(title)
    if layout == 'f0':
        return '%s%s' % (idgame, extension)
    if layout == 'f1':
        return '%s_%s%s' % (idgame, titulo, extension)
    if layout == 'f2':
        return '%s [%s]%s' % (titulo, idgame, extension)
    carpeta = {
        'd0': idgame,
        'd1': '%s_%s' % (idgame, titulo),
        'd2': '%s [%s]' % (titulo, idgame),
    }[layout]
    return os.path.join(carpeta, '%s%s' % (idgame, extension))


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
        return _wbfs_layout_name(game.title, game.idgame,
                                 wbfs_output_layout(wbfs_format))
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

    if stored_partition_kind(game.device) == 'fat32' and formato == 'wdf':
        errores.append(
            'Extracting WDF from a FAT32 library is not supported; extract '
            'the game as ISO or WBFS')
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


def _raise_wbfs_scan_error(carpeta, error):
    '''Abort a library scan instead of treating missing entries as empty.'''
    ruta = getattr(error, 'filename', '') or carpeta
    raise RepositoryError(
        'Could not read the WBFS game directory %s: %s'
        % (ruta, error)) from error


def _walk_wbfs_dirs(carpeta, on_error):
    '''Yield ``(directory, sorted file names)`` without hiding metadata errors.

    `os.walk` intentionally skips both iteration errors and `is_dir()` errors
    (the latter never reach `onerror`).  A library replacement cannot accept
    that partial view, so inspect `DirEntry` objects explicitly and route every
    `OSError` through *on_error*.  Symlinked directories are not followed,
    matching the previous `os.walk` defaults.
    '''
    try:
        with os.scandir(carpeta) as entradas:
            nombres = sorted(entradas, key=lambda entrada: entrada.name)
        directorios = []
        ficheros = []
        for entrada in nombres:
            try:
                if entrada.is_symlink():
                    # os.walk(followlinks=False) lists a linked directory in
                    # dirnames but never descends into it.  Query the target
                    # through DirEntry so its metadata errors are not swallowed
                    # by os.path.isdir().
                    if entrada.is_dir(follow_symlinks=True):
                        continue
                    ficheros.append(entrada.name)
                elif entrada.is_dir(follow_symlinks=False):
                    directorios.append(entrada.path)
                else:
                    ficheros.append(entrada.name)
            except OSError as error:
                on_error(error)
        yield carpeta, ficheros
        for directorio in directorios:
            yield from _walk_wbfs_dirs(directorio, on_error)
    except OSError as error:
        on_error(error)


def _readable_mount(mount_point):
    '''True when this user may list *mount_point*.

    Detection must not fail because a FAT mount is readable by root only: the
    EFI system partition is mounted 0700 on most distributions, so every
    `<efi>/wbfs` probe raised `PermissionError` and the whole partition list
    was lost.  Such a mount cannot hold a library for this user, so it is
    skipped and logged.  Read errors on a readable mount still abort the scan,
    see `_wbfs_folder`.
    '''
    return os.access(mount_point, os.R_OK | os.X_OK)


def _wbfs_folder(mount_point, strict=False):
    '''Return `<mount>/wbfs` when it holds at least one `.wbfs` file.

    Detection uses *strict* so an unreadable library is reported rather than
    misclassified as an empty/non-FAT library.  Sidebar status rebuilds use the
    default best-effort mode, where a display-only probe must not fail the
    whole partition list.  A missing `wbfs/` is always "not a library"; other
    metadata/read errors are fatal only in strict mode.
    '''
    carpeta = os.path.join(mount_point, 'wbfs')

    def _on_error(error):
        if strict:
            if getattr(error, 'filename', '') in (carpeta, os.path.abspath(carpeta)) \
                    and error.errno in (errno.ENOENT, errno.ENOTDIR):
                # The optional `<mount>/wbfs` itself is absent (or a regular
                # file), which simply means this is not a game library.  The
                # same error below a game folder is a failed partial scan.
                return
            _raise_wbfs_scan_error(carpeta, error)

    for _raiz, ficheros in _walk_wbfs_dirs(carpeta, _on_error):
        if any(nombre.lower().endswith('.wbfs') for nombre in ficheros):
            return carpeta
    return ''


def _round_gb(cantidad):
    return round(float(cantidad) / (1024 ** 3), 2)


def _is_system_mount(mount_point):
    '''True for the root and boot mounts of the running system.'''
    limpio = (mount_point or '').rstrip('/') or '/'
    return limpio in _SYSTEM_MOUNTS or limpio.startswith('/boot/')


def _in_media_root(mount_point):
    '''True when *mount_point* is one of the removable-media locations.'''
    return bool(mount_point) and mount_point.startswith(_MEDIA_ROOTS)


def _mount_point_for(device, mounts=None):
    '''Best mount point to show for *device*, ``''`` when it is not mounted.'''
    puntos = [punto for dev, punto, _sistema
              in (mounts if mounts is not None else _mount_table())
              if dev == device and not _is_system_mount(punto)]
    for punto in puntos:
        if _in_media_root(punto):
            return punto
    return sorted(puntos, key=len)[0] if puntos else ''


def _disk_name(device):
    '''Block device backing *device*: `/dev/sdb1` and `/dev/nvme0n1p1`.'''
    nombre = os.path.basename(device.rstrip('/'))
    if re.match(r'^(sd|vd|hd)[a-z]+\d+$', nombre):
        return re.sub(r'\d+$', '', nombre)
    if re.match(r'^(nvme\d+n\d+|mmcblk\d+|loop\d+)p\d+$', nombre):
        return re.sub(r'p\d+$', '', nombre)
    return nombre


def _is_removable(device, sysfs='/sys/block'):
    '''Removable flag from sysfs: True, False, or None when it is unknown.

    None is returned for devices sysfs does not describe (tests, containers),
    which is why the mount point is used as the primary removable signal.
    '''
    if not device.startswith('/dev/'):
        return None
    try:
        with open(os.path.join(sysfs, _disk_name(device), 'removable')) as fichero:
            valor = fichero.read().strip()
    except OSError:
        return None
    if valor == '1':
        return True
    if valor == '0':
        return False
    return None


def _fat32_mount_point(device, mounts=None):
    '''Mount point to report for a FAT32 drive, or None to leave it out.

    Filtering rules, in order:

    * a device backing `/` or `/boot*` is never listed (the EFI partition is
      FAT32 and would otherwise look like an empty drive);
    * a mount under `/run/media`, `/media` or `/mnt` is a removable drive and
      is listed even when a USB-SATA bridge reports `removable=0`;
    * outside those roots only a device sysfs marks as removable is listed,
      so an internal disk mounted at `/data` is not offered for formatting;
    * an unmounted device is listed only when sysfs says it is removable
      (mount point ``''``; a real USB stick keeps its sysfs flag).
    '''
    puntos = [punto for dev, punto, _sistema
              in (mounts if mounts is not None else _mount_table())
              if dev == device]
    if any(_is_system_mount(punto) for punto in puntos):
        return None
    for punto in puntos:
        if _in_media_root(punto):
            return punto
    if _is_removable(device) is True:
        return sorted(puntos, key=len)[0] if puntos else ''
    return None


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
        if not _readable_mount(punto):
            _LOG.info('Skipping unreadable mount point %s', punto)
            continue
        carpeta = _wbfs_folder(punto, strict=True)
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
            mount_point=punto,
            has_wbfs_library=True,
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
    '''Build one `Juego` per `.wbfs` file found under a `wbfs` folder.

    A directory read error invalidates the whole scan: returning the games
    found before the error would look like a complete but partial listing and
    make the folder refresh delete valid database rows.
    '''
    juegos = []
    vistos = set()

    def _on_error(error):
        _raise_wbfs_scan_error(carpeta, error)

    for raiz, ficheros in _walk_wbfs_dirs(carpeta, _on_error):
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
            except OSError as error:
                _raise_wbfs_scan_error(raiz, error)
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


_FAT32_KINDS = frozenset(('fat', 'fat32', 'vfat', 'msdos'))


def _fat32_from_detector(linea):
    '''Parse one record of `wiithon_autodetectar_fat32.sh`, FAT kinds only.'''
    info = _partition_from_detector(linea)
    if info is None:
        return None
    if info.kind and info.kind.lower() not in _FAT32_KINDS:
        return None
    return PartitionInfo(
        device=info.device,
        kind='fat32',
        used_gb=info.used_gb,
        free_gb=info.free_gb,
        total_gb=info.total_gb,
        vendor=info.vendor,
    )


def detect_fat32_partitions(mounts=None):
    '''List removable FAT32 partitions, empty ones included.

    `detect_wbfs_folders` only reports FAT drives that already keep games in
    `<mount>/wbfs`; an empty FAT32 drive is the normal target of
    `format_partition` and has to be listed too.  Two sources are merged:

    * `wiithon_autodetectar_fat32.sh`, which knows the devices (and the udev
      vendor name) but not where they are mounted;
    * the mount table, which maps device to mount point and filesystem and is
      also the fallback when the script or `blkid`/`file`/`df` are missing: a
      detector that fails must never be read as "no FAT32 partitions".

    `has_wbfs_library` is True when `<mount>/wbfs` already holds a `.wbfs`
    game, and `library_path` then points at that folder, exactly as in
    `detect_wbfs_folders`; callers merge both lists by device, so a drive with
    a library is never listed twice.  Mounted drives are measured with
    `shutil.disk_usage`, unmounted ones keep the detector values (zeros when
    `df` could not read them).
    '''
    tabla = mounts if mounts is not None else _mount_table()

    detector = {}
    for linea in _run([config.DETECTOR_WBFS_FAT32], timeout=12)[1]:
        info = _fat32_from_detector(linea)
        if info is not None and info.device not in detector:
            detector[info.device] = info

    montados = set()
    for device, _punto, sistema in tabla:
        if device.startswith('/dev/') and sistema in _FAT32_FILESYSTEMS:
            montados.add(device)

    detectadas = []
    for device in list(detector) + sorted(montados - set(detector)):
        punto = _fat32_mount_point(device, tabla)
        if punto is None:
            continue
        info = detector.get(device)
        usado, libre, total = ((info.used_gb, info.free_gb, info.total_gb)
                               if info is not None else (0.0, 0.0, 0.0))
        if punto:
            try:
                uso = shutil.disk_usage(punto)
            except OSError:
                pass
            else:
                usado = _round_gb(uso.used)
                libre = _round_gb(uso.free)
                total = _round_gb(uso.total)
        carpeta = ''
        if punto and _readable_mount(punto):
            carpeta = _wbfs_folder(punto, strict=True)
        elif punto:
            _LOG.info('Skipping unreadable mount point %s', punto)
        detectadas.append(PartitionInfo(
            device=device,
            kind='fat32',
            used_gb=usado,
            free_gb=libre,
            total_gb=total,
            vendor=(info.vendor if info is not None else '')
                   or (os.path.basename(punto.rstrip('/')) if punto else ''),
            library_path=carpeta,
            mount_point=punto,
            has_wbfs_library=bool(carpeta),
        ))
    return detectadas


def detect_partitions():
    '''Ask the detector script and the mount table which partitions exist.'''
    # The detector probes WBFS partitions through ``wwt``; pass its path so the
    # script uses the same installation Wiithon-NG resolved (PATH, environment
    # override or the bundled copy).
    entorno = dict(os.environ)
    entorno['WIITHON_NG_WWT'] = _toolchain().wwt
    _, lineas = _run([config.DETECTOR_WBFS], timeout=12, env=entorno)

    tabla = _mount_table()
    detectadas = []
    vistos = set()
    for linea in lineas:
        info = _partition_from_detector(linea)
        if info is None or info.device in vistos:
            continue
        vistos.add(info.device)
        detectadas.append(info)
    # FAT32 drives with a wbfs/ library first (they carry `library_path`), then
    # the remaining FAT32 drives including empty ones, so one device is only
    # listed once.
    for info in detect_wbfs_folders(tabla) + detect_fat32_partitions(tabla):
        if info.device not in vistos:
            vistos.add(info.device)
            detectadas.append(info)
    return detectadas


def load_partitions():
    tabla = _mount_table()
    with _session() as session:
        particiones = session.query(Particion).order_by(Particion.device).all()
        return [_partition_info(session, particion, tabla)
                for particion in particiones]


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
    Every detected partition is listed while holding its shared device lock;
    only the row replacement runs inside the database transaction, so listing
    cannot block writes to unrelated devices.
    Returns (refreshed, partitions, games).
    '''
    detectadas = detect_partitions()
    if not detectadas:
        return False, load_partitions(), load_games()

    with _device_lock(*(info.device for info in detectadas)):
        listados = [(info, _list_partition_games(info.device,
                                                info.library_path))
                    for info in detectadas]

    with _write_lock, _session() as session:
        dispositivos = {info.device for info in detectadas}

        for particion in session.query(Particion).all():
            if particion.device not in dispositivos:
                session.query(Juego).filter(Juego.idParticion == particion.idParticion).delete()
                session.delete(particion)

        for info, juegos in listados:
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

            if juegos is not None:
                _store_partition_games(session, particion, juegos)

    return True, load_partitions(), load_games()


# --------------------------------------------------------------- write access
#
# These replace the write methods of core.WiithonCORE (which imports GTK). Each
# call takes the writer lock, runs the bundled tool and commits one transaction;
# failures raise RepositoryError and roll the database back.

def rename_title(game, title, cancel_event=None):
    '''Rename the title stored on the partition and in the database.

    A WBFS partition renames the title stored by the wrapper; a FAT32 `wbfs/`
    library renames the game folder to `<title> [IDGAME]` and stores the
    sanitized name, because the folder name is the title a rescan reads back.

    *cancel_event* is an optional ``threading.Event``; setting it stops the
    helper and raises `RepositoryCancelled`.  The database transaction is
    rolled back, but the partition may keep a partial change, so the caller
    must refresh the library.
    '''
    titulo = _validate_title(title)
    with _device_lock(game.device, cancel_event=cancel_event):
        with _session() as session:
            juego = _require_game(session, game)
            dispositivo = juego.particion.device
            idgame = juego.idgame
            fat32 = _is_fat32_partition(juego.particion)

        if fat32:
            titulo = _fat32_rename_title(dispositivo, idgame, titulo,
                                         cancel_event)
        else:
            herramientas = _toolchain()
            _require_tool('wwt', herramientas)
            _run_checked(
                herramientas.set_title_command(dispositivo, idgame, titulo),
                timeout=300, cancel=cancel_event)

        with _write_lock, _session() as session:
            juego = _require_game(session, game)
            juego.title = titulo
            session.flush()
            return _game_info(juego)


def rename_idgame(game, new_idgame, cancel_event=None):
    '''Rename the IDGAME on the partition and in the database.

    A FAT32 `wbfs/` library renames the game file and its folder instead of
    calling the WBFS wrapper.

    *cancel_event* stops the helper and raises `RepositoryCancelled`; the
    database is rolled back, but the partition may keep a partial change, so
    the caller must refresh the library.
    '''
    codigo = _validate_idgame(new_idgame)
    if codigo == game.idgame:
        return game
    with _device_lock(game.device, cancel_event=cancel_event):
        with _session() as session:
            juego = _require_game(session, game)
            existente = session.query(Juego).filter(
                Juego.idParticion == juego.idParticion,
                Juego.idgame == codigo).first()
            if existente is not None:
                raise RepositoryError(
                    'Game %s already exists in %s' % (codigo, game.device))
            dispositivo = juego.particion.device
            viejo = juego.idgame
            fat32 = _is_fat32_partition(juego.particion)

        if fat32:
            _fat32_rename_idgame(dispositivo, viejo, codigo, cancel_event)
        else:
            herramientas = _toolchain()
            _require_tool('wwt', herramientas)
            _run_checked(
                herramientas.rename_id_command(dispositivo, viejo, codigo),
                timeout=300, cancel=cancel_event)

        with _write_lock, _session() as session:
            juego = _require_game(session, game)
            juego.idgame = codigo
            session.flush()
            return _game_info(juego)


def delete_game(game, cancel_event=None):
    '''Delete a game from the partition and remove its database row.

    A FAT32 `wbfs/` library removes the game file, its split companions and
    the game folder when it is left empty; a WBFS partition keeps using the
    wrapper.

    *cancel_event* stops the helper and raises `RepositoryCancelled`; the
    database is rolled back, but the partition may keep a partial change, so
    the caller must refresh the library.
    '''
    with _device_lock(game.device, cancel_event=cancel_event):
        with _session() as session:
            juego = _require_game(session, game)
            dispositivo = juego.particion.device
            idgame = juego.idgame
            fat32 = _is_fat32_partition(juego.particion)

        if fat32:
            _fat32_delete_game(dispositivo, idgame, cancel_event)
            uso = None
        else:
            herramientas = _toolchain()
            _require_tool('wwt', herramientas)
            _run_checked(
                herramientas.remove_command(dispositivo, idgame),
                timeout=300, cancel=cancel_event)
            uso = _partition_usage(dispositivo)

        with _write_lock, _session() as session:
            juego = _require_game(session, game)
            particion = juego.particion
            session.delete(juego)
            session.flush()
            if fat32:
                montaje, _root = _fat32_library_root(dispositivo)
                _fat32_refresh_usage(session, particion, montaje)
            else:
                _apply_partition_usage(particion, uso)


def add_game(device, image_path, cancel_event=None, on_progress=None):
    '''Add an ISO/WBFS/WDF image to *device*.

    The image goes through `check_add_image()` first, so unsupported formats,
    non-Wii images, duplicate IDGAMEs and already-queued files are rejected
    before the bundled tool runs.  A FAT32 partition stores the game as
    `<mount>/wbfs/<title> [IDGAME]/<IDGAME>.wbfs` through
    `_fat32_add_game()`; a WBFS partition keeps using the bundled tools.
    Returns the stored GameInfo, or None when the IDGAME of the new image could
    not be read (WDF without a readable ID).
    '''
    if not device:
        raise RepositoryError('A target partition is required')
    comprobacion = check_add_image(device, image_path)
    if not comprobacion.ok:
        raise RepositoryError(comprobacion.message)

    ruta = comprobacion.image_path
    idgame = comprobacion.idgame or None

    if stored_partition_kind(device) == 'fat32':
        return _fat32_add_game(device, comprobacion,
                               cancel_event=cancel_event,
                               on_progress=on_progress)

    with _device_lock(device, cancel_event=cancel_event):
        with _session() as session:
            particion = _require_partition(session, device)
            if idgame is not None:
                existente = session.query(Juego).filter(
                    Juego.idParticion == particion.idParticion,
                    Juego.idgame == idgame).first()
                if existente is not None:
                    raise RepositoryError(
                        'Game %s is already in %s' % (idgame, device))

        herramientas = _toolchain()
        _require_tool('wwt', herramientas)
        _run_checked(herramientas.add_command(device, ruta), timeout=3600,
                     cancel=cancel_event, on_progress=on_progress)

        juegos = _list_partition_games(device)
        if juegos is None:
            raise RepositoryError(
                'Could not list the games of %s after adding' % device)
        uso = _partition_usage(device)

        with _write_lock, _session() as session:
            particion = _require_partition(session, device)
            _store_partition_games(session, particion, juegos)
            _apply_partition_usage(particion, uso)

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


# -------------------------------------------------------- FAT32 wbfs/ library
#
# A FAT32 drive keeps one `.wbfs` file per game under `<mount>/wbfs`, inside a
# folder named after the game: `<title> [IDGAME]/<IDGAME>.wbfs`.  That is
# wbfs_file's `-l d2` layout, and it is the only layout these write helpers
# create.  A drive has no WBFS header to update, so every write touches the
# filesystem and then refreshes the database rows by rescanning the folder
# (`_list_partition_games`), which is also what `sync_library()` reads.
#
# Limits that are reported instead of silently worked around:
#
# * a game whose `.wbfs` exceeds the FAT 4 GiB per-file limit cannot be stored:
#   the conversion runs with `-0` (never split) and a split `.wbf1` volume is
#   rejected with an explicit error;
# * only the flat layout and one directory deep are understood; a deeper tree
#   is reported as unsupported rather than guessing which game owns a file;
# * a rename changes the folder/file name and the database title, not the disc
#   header inside the `.wbfs` (no bundled tool rewrites it in place);
# * paths are resolved with `realpath` and must stay inside `<mount>/wbfs/`,
#   so a symlink cannot make a delete or rename escape the library.

def stored_partition_kind(device):
    '''Kind stored for *device* (``''`` when it is not in the library).'''
    if not device:
        return ''
    with _session() as session:
        particion = session.query(Particion).filter(
            Particion.device == device).first()
        return (particion.tipo or '').lower() if particion is not None else ''


def _is_fat32_partition(particion):
    return (particion.tipo or '').lower() == 'fat32'


def _check_cancel(cancel_event, message='The operation was cancelled'):
    '''Raise `RepositoryCancelled` when *cancel_event* is set.'''
    if cancel_event is not None and cancel_event.is_set():
        raise RepositoryCancelled(message)


def _fat32_check_cancel(cancel_event):
    _check_cancel(
        cancel_event,
        'The FAT32 library write was cancelled; the database was not changed')


def _fat32_safe_title(title):
    '''FAT32-safe game title that survives a `_scan_wbfs_dir()` rescan.

    Invalid path characters and control bytes become spaces, and `_` becomes a
    space too because the folder scan turns it back into one; collapsing the
    gaps keeps the stored title identical before and after a rescan.
    '''
    texto = '' if title is None else str(title)
    limpios = []
    for caracter in texto:
        if caracter in _FAT32_NAME_INVALID or caracter == '_' \
                or ord(caracter) < 0x20 or ord(caracter) == 0x7f:
            limpios.append(' ')
        else:
            limpios.append(caracter)
    titulo = ' '.join(''.join(limpios).split()).strip(' .')
    return titulo[:_FAT32_TITLE_MAX].strip(' .')


def _fat32_game_name(title, idgame):
    '''Canonical folder and file name of one FAT32 game.'''
    titulo = _fat32_safe_title(title) or idgame
    return '%s [%s]' % (titulo, idgame), '%s.wbfs' % idgame


def _fat32_mount(device):
    '''Mount point of *device*, or `RepositoryError` when it is not mounted.'''
    punto = _mount_point_for(device)
    if not punto:
        raise RepositoryError(
            'Partition %s is not mounted; mount the FAT32 drive first' % device)
    return punto


def _fat32_library_root(device, create=False):
    '''Return `(mount_point, <mount>/wbfs)`, creating the folder if asked.'''
    punto = _fat32_mount(device)
    root = os.path.join(punto, _WBFS_LIBRARY_DIR)
    if os.path.isdir(root):
        return punto, root
    if os.path.exists(root):
        raise RepositoryError('%s is not a folder' % root)
    if not create:
        raise RepositoryError(
            'The FAT32 library %s does not exist' % root)
    try:
        os.makedirs(root)
    except OSError as error:
        raise RepositoryError(
            'Could not create %s: %s' % (root, error)) from error
    return punto, root


def _fat32_assert_inside(root, path):
    '''Reject *path* when its real location is outside the library *root*.'''
    raiz = os.path.realpath(root)
    real = os.path.realpath(path)
    if real != raiz and not real.startswith(raiz + os.sep):
        raise RepositoryError(
            'Refusing to touch %s: it is outside the FAT32 library %s'
            % (path, root))
    return real


def _fat32_library_files(root):
    '''Yield every `.wbfs` directly under *root* or in one subfolder.'''
    try:
        entradas = sorted(os.listdir(root))
    except OSError as error:
        raise RepositoryError(
            'Could not read %s: %s' % (root, error)) from error
    for nombre in entradas:
        ruta = os.path.join(root, nombre)
        if os.path.isdir(ruta):
            if nombre.startswith('.'):
                continue
            try:
                hijos = sorted(os.listdir(ruta))
            except OSError:
                continue
            for hijo in hijos:
                candidato = os.path.join(ruta, hijo)
                if hijo.lower().endswith('.wbfs') and os.path.isfile(candidato):
                    yield candidato
        elif nombre.lower().endswith('.wbfs') and os.path.isfile(ruta):
            yield ruta


def _fat32_game_id(path):
    '''IDGAME of one library file, read from its folder or file name.'''
    return _wbfs_idgame(os.path.basename(path),
                        os.path.basename(os.path.dirname(path)))


def _fat32_nested_game(root, idgame):
    '''Path of *idgame* when it sits deeper than one folder, else ``''``.'''
    for carpeta, _subcarpetas, ficheros in os.walk(root):
        relativa = os.path.relpath(carpeta, root)
        if relativa == '.' or relativa.count(os.sep) < 1:
            continue
        for fichero in ficheros:
            if not fichero.lower().endswith('.wbfs'):
                continue
            ruta = os.path.join(carpeta, fichero)
            if _fat32_game_id(ruta) == idgame:
                return ruta
    return ''


def _fat32_find_game(root, idgame, required=True):
    '''Path of the `.wbfs` of *idgame* inside *root*.

    Raises `RepositoryError` for an ambiguous match or a game nested deeper
    than one folder; returns ``None`` when it is missing and *required* is
    false.
    '''
    coincidencias = sorted(
        ruta for ruta in _fat32_library_files(root)
        if _fat32_game_id(ruta) == idgame)
    if len(coincidencias) > 1:
        raise RepositoryError(
            'Game %s is ambiguous in %s: %s'
            % (idgame, root, ', '.join(coincidencias)))
    if coincidencias:
        _fat32_assert_inside(root, coincidencias[0])
        return coincidencias[0]
    anidado = _fat32_nested_game(root, idgame)
    if anidado:
        raise RepositoryError(
            'Unsupported layout: game %s sits in %s, deeper than '
            '<wbfs>/<game>/; move it next to the other games first'
            % (idgame, anidado))
    if required:
        raise RepositoryError(
            'Game %s is not in the FAT32 library of %s' % (idgame, root))
    return None


def _fat32_game_file(device, idgame):
    '''Return `(library_root, path)` of a stored game.

    A drive without a `wbfs/` folder is reported as "game not in the library"
    instead of as a missing folder, so delete/rename/extract share one message
    for "this game is not here".
    '''
    montaje = _fat32_mount(device)
    root = os.path.join(montaje, _WBFS_LIBRARY_DIR)
    if not os.path.isdir(root):
        raise RepositoryError(
            'Game %s is not in the FAT32 library of %s' % (idgame, device))
    return root, _fat32_find_game(root, idgame)


def _fat32_companions(path):
    '''Split volumes of *path* (`.wbf1`, `.wbf2`, ...), sorted.'''
    prefijo = re.escape(os.path.splitext(os.path.basename(path))[0].lower())
    patron = re.compile(r'^%s\.wbf[0-9]+$' % prefijo)
    carpeta = os.path.dirname(path)
    try:
        nombres = os.listdir(carpeta)
    except OSError:
        return []
    return [os.path.join(carpeta, nombre) for nombre in sorted(nombres)
            if patron.match(nombre.lower())]


def _fat32_require(name, herramientas=None):
    '''Path of a tool needed by a FAT32 write, as a `RepositoryError`.'''
    return _require_tool(name, herramientas)


def _wdf_virtual_size(path):
    '''ISO size recorded in a WDF header (0 when it cannot be read).'''
    try:
        datos = _read_at(path, 0x18, 8)
    except OSError:
        return 0
    if len(datos) < 8:
        return 0
    tamano = int.from_bytes(datos, 'big')
    return tamano if 0 < tamano <= 16 * 1024 ** 3 else 0


def _fat32_image_title(path, formato, idgame=''):
    '''Title used to name the game folder, before the conversion runs.'''
    if formato in ('iso', 'wbfs'):
        try:
            return read_disc_header(path).title
        except RepositoryError:
            pass
    elif formato == 'wdf':
        try:
            datos = _read_at(path, _WDF_ID_OFFSET + 0x20, 0x40)
        except OSError:
            datos = b''
        titulo = datos.split(b'\0', 1)[0].decode('utf-8', 'replace').strip()
        if titulo:
            return titulo
    return os.path.splitext(os.path.basename(path))[0] or idgame


def _fat32_required_bytes(comprobacion):
    '''Conservative free-space estimate of one FAT32 add (bytes).'''
    tamano = max(0, comprobacion.size_bytes)
    if comprobacion.format == 'wdf':
        # wit expands the WDF while it writes the .wbfs; a conservative
        # estimate counts the expanded size on top of the source file.
        return tamano + (_wdf_virtual_size(comprobacion.image_path) or tamano)
    return tamano


def fat32_add_target(device, image_path, seen_paths=None):
    '''Validate an add into a FAT32 `wbfs/` library without writing anything.

    Extends `check_add_image()` (format, Wii magic, duplicate IDGAME, repeated
    file) with the library rules: the partition must be a mounted FAT32 drive,
    the predicted `<title> [ID]/<ID>.wbfs` must not exist yet, the game folder
    must be free, and the drive must have room for the conservative estimate.
    Returns a `Fat32AddTarget`.
    '''
    return _fat32_add_target(
        device, check_add_image(device, image_path, seen_paths=seen_paths))


def _fat32_target_layout(comprobacion, idgame, mount_point):
    '''Dataclass fields naming the folder/file one FAT32 add will create.'''
    titulo = _fat32_image_title(comprobacion.image_path, comprobacion.format,
                               idgame)
    nombre, fichero = _fat32_game_name(titulo, idgame)
    root = os.path.join(mount_point, _WBFS_LIBRARY_DIR) if mount_point else ''
    directorio = os.path.join(root, nombre) if root else ''
    salida = os.path.join(directorio, fichero) if directorio else ''
    return {
        'title': _fat32_safe_title(titulo) or (idgame or ''),
        'mount_point': mount_point,
        'library_path': root,
        'directory': directorio,
        'path': salida,
    }


def _fat32_target_duplicate(root, directorio, idgame, device):
    '''``(kind, detail)`` for a game/folder the library already stores.'''
    if not idgame or not os.path.isdir(root):
        return None
    if _fat32_find_game(root, idgame, required=False) is not None:
        return ('idgame',
                'Game %s is already on the FAT32 library of %s'
                % (idgame, device))
    if os.path.exists(directorio):
        return 'folder', '%s already exists' % directorio
    return None


def _fat32_source_problems(comprobacion):
    '''``(errors, warnings)`` about the source image of one FAT32 add.'''
    errores = []
    avisos = []
    if comprobacion.format == 'wbfs':
        if comprobacion.size_bytes > _FAT_MAX_FILE_BYTES:
            errores.append(
                '%s is over the 4 GiB FAT32 per-file limit'
                % comprobacion.image_path)
        if _fat32_companions(comprobacion.image_path):
            errores.append(
                '%s is a split WBFS volume (.wbf1); split volumes are not '
                'supported on a FAT32 library'
                % comprobacion.image_path)
    elif comprobacion.format in ('iso', 'wdf'):
        avisos.append(
            'Free space was checked against the source image size; the '
            'scrubbed .wbfs is usually smaller')
        avisos.append(
            'A .wbfs over the 4 GiB FAT32 per-file limit is rejected after '
            'the conversion; split .wbf1 volumes are not supported')
    return errores, avisos


def _fat32_add_target(device, comprobacion):
    errores = list(comprobacion.errors)
    avisos = list(comprobacion.warnings)
    idgame = comprobacion.idgame
    datos = dict(
        image_path=comprobacion.image_path,
        format=comprobacion.format,
        device=device or '',
        idgame=idgame,
        size_bytes=comprobacion.size_bytes,
        duplicate=comprobacion.duplicate,
        duplicate_kind=comprobacion.duplicate_kind,
        duplicate_detail=comprobacion.duplicate_detail,
    )

    if not device:
        errores.append('A target partition is required')
        return Fat32AddTarget(errors=tuple(errores), warnings=tuple(avisos),
                              **datos)

    tipo = stored_partition_kind(device)
    if not tipo:
        errores.append('Partition %s is not in the library' % device)
        return Fat32AddTarget(errors=tuple(errores), warnings=tuple(avisos),
                              **datos)
    if tipo != 'fat32':
        errores.append(
            '%s is not a FAT32 partition; use the WBFS add instead' % device)
        return Fat32AddTarget(errors=tuple(errores), warnings=tuple(avisos),
                              **datos)

    if not idgame:
        errores.append(
            'Could not read the game ID of %s' % comprobacion.image_path)

    punto = _mount_point_for(device)
    datos.update(_fat32_target_layout(comprobacion, idgame, punto))

    if not punto:
        errores.append(
            'Partition %s is not mounted; mount the FAT32 drive first' % device)
        return Fat32AddTarget(errors=tuple(errores), warnings=tuple(avisos),
                              **datos)

    root = datos['library_path']
    if os.path.exists(root) and not os.path.isdir(root):
        errores.append('%s is not a folder' % root)
    carpeta = root if os.path.isdir(root) else punto
    if not os.access(carpeta, os.W_OK):
        errores.append('%s is not writable' % carpeta)

    duplicado = _fat32_target_duplicate(
        root, datos['directory'], idgame, device)
    if duplicado is not None:
        datos.update(duplicate=True, duplicate_kind=duplicado[0],
                     duplicate_detail=duplicado[1])
        errores.append(duplicado[1])

    problemas, avisos_origen = _fat32_source_problems(comprobacion)
    errores.extend(problemas)
    avisos.extend(avisos_origen)

    requerido = _fat32_required_bytes(comprobacion)
    libre = _free_bytes(punto)
    if libre < 0:
        avisos.append(
            'Could not read the free space of %s; it was not verified' % punto)
    elif requerido > libre:
        errores.append(
            'Not enough free space on %s: %.2f GiB required, %.2f GiB '
            'available' % (punto, requerido / 1024 ** 3, libre / 1024 ** 3))

    return Fat32AddTarget(
        required_bytes=requerido,
        free_bytes=libre,
        errors=tuple(errores),
        warnings=tuple(avisos),
        **datos,
    )


def _fat32_add_game(device, comprobacion, cancel_event=None,
                    on_progress=None):
    '''Convert/copy *comprobacion* into the FAT32 `wbfs/` library.

    The image is converted in a hidden staging folder inside `<mount>/wbfs`
    (same filesystem, so the final move is a rename), the produced `.wbfs` is
    checked against the 4 GiB limit and split volumes, and the folder name is
    taken from the disc header of the result.  Any failure removes the staging
    folder and the empty game folder, so a retry does not trip over leftovers.
    '''
    objetivo = _fat32_add_target(device, comprobacion)
    if not objetivo.ok:
        raise RepositoryError(objetivo.message)
    idgame = objetivo.idgame

    with _device_lock(device, cancel_event=cancel_event):
        with _session() as session:
            particion = _require_partition(session, device)
            if not _is_fat32_partition(particion):
                raise RepositoryError('%s is not a FAT32 partition' % device)
        montaje, root = _fat32_library_root(device, create=True)

        if _fat32_find_game(root, idgame, required=False) is not None:
            raise RepositoryError(
                'Game %s is already in %s' % (idgame, device))
        if os.path.exists(objetivo.directory):
            raise RepositoryError(
                '%s already exists' % objetivo.directory)
        _fat32_check_cancel(cancel_event)

        try:
            staging = tempfile.mkdtemp(prefix=_FAT32_TEMP_PREFIX, dir=root)
        except OSError as error:
            raise RepositoryError(
                'Could not create a staging folder in %s: %s'
                % (root, error)) from error
        creado = ''
        try:
            salida = os.path.join(staging, '%s.wbfs' % idgame)
            _fat32_convert(comprobacion, salida, cancel_event, on_progress)
            _fat32_validate_output(salida)
            cabecera = read_disc_header(salida)
            if cabecera.idgame != idgame:
                raise RepositoryError(
                    'The converted image reports game %s instead of %s'
                    % (cabecera.idgame, idgame))
            nombre, fichero = _fat32_game_name(cabecera.title, idgame)
            creado = os.path.join(root, nombre)
            if os.path.exists(creado):
                raise RepositoryError('Game %s is already in %s'
                                      % (idgame, device))
            try:
                os.makedirs(creado)
                os.rename(salida, os.path.join(creado, fichero))
            except OSError as error:
                raise RepositoryError(
                    'Could not store %s in %s: %s'
                    % (idgame, creado, error)) from error
        except BaseException:
            _fat32_discard(staging, creado)
            raise
        else:
            _fat32_discard(staging)

        juegos = _list_partition_games(device, library_path=root)
        if juegos is None:
            raise RepositoryError(
                'Could not list the games of %s after adding' % device)

        with _write_lock, _session() as session:
            particion = _require_partition(session, device)
            _store_partition_games(session, particion, juegos)
            _fat32_refresh_usage(session, particion, montaje)

            juego = session.query(Juego).filter(
                Juego.idParticion == particion.idParticion,
                Juego.idgame == idgame).first()
            if juego is None:
                raise RepositoryError(
                    '%s was added to %s but could not be found afterwards'
                    % (idgame, device))
            return _game_info(juego)


def _fat32_discard(staging, created_dir=''):
    '''Remove a failed add: the staging folder and an empty game folder.'''
    shutil.rmtree(staging, ignore_errors=True)
    if not created_dir:
        return
    try:
        if os.path.isdir(created_dir) and not os.listdir(created_dir):
            os.rmdir(created_dir)
    except OSError:
        pass


def _copy_file(origen, destino, cancel_event=None, on_progress=None,
               progress_base=0, progress_total=None):
    '''Copy one file in chunks, polling *cancel_event* and reporting bytes.

    ``shutil.copyfile`` hands a multi-GB copy to the kernel and cannot be
    stopped, so the FAT32 helpers use this loop instead: each chunk polls the
    cancel event, ``os.copy_file_range`` keeps the kernel-side copy when the
    filesystem supports it (plain read/write otherwise), and a cancelled copy
    removes the partial destination.  Progress is reported as a percentage of
    *progress_total* (defaults to the size of *origen*) plus *progress_base*
    bytes already copied before this file, so a multi-volume extraction still
    spans 0..100 %.
    '''
    try:
        tamano = os.path.getsize(origen)
    except OSError as error:
        raise RepositoryError(
            'Could not read %s: %s' % (origen, error)) from error
    total = progress_total if progress_total else tamano
    origen_fd = destino_fd = None
    copiado = 0
    try:
        origen_fd = os.open(origen, os.O_RDONLY)
        destino_fd = os.open(destino,
                             os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o666)
        usar_rango = hasattr(os, 'copy_file_range')
        while True:
            _fat32_check_cancel(cancel_event)
            if usar_rango:
                try:
                    trozo = os.copy_file_range(
                        origen_fd, destino_fd, _COPY_CHUNK)
                except OSError as error:
                    if error.errno not in _COPY_RANGE_FALLBACK:
                        raise
                    usar_rango = False
                    continue
            else:
                datos = os.read(origen_fd, _COPY_CHUNK)
                trozo = len(datos)
                escrito = 0
                while escrito < trozo:
                    escrito += os.write(destino_fd, datos[escrito:])
            if not trozo:
                break
            copiado += trozo
            if on_progress is not None and total > 0:
                porcentaje = 100.0 * min(
                    1.0, (progress_base + copiado) / float(total))
                on_progress(Progress(porcentaje, origen,
                                     bytes_done=progress_base + copiado,
                                     bytes_total=total))
    except RepositoryCancelled:
        try:
            os.remove(destino)
        except OSError:
            pass
        raise
    finally:
        _close_quietly(origen_fd, destino_fd)
    if on_progress is not None and total <= 0:
        on_progress(Progress(100.0, origen))
    return copiado


def _close_quietly(*descriptores):
    for descriptor in descriptores:
        if descriptor is None:
            continue
        try:
            os.close(descriptor)
        except OSError:
            pass


def _fat32_convert(comprobacion, salida, cancel_event=None,
                   on_progress=None):
    '''Write the `.wbfs` of one image at *salida* with ``wit copy``.

    ``wit`` reads ISO, WBFS and WDF and picks the output format from the
    extension of *salida*, so a WDF source is converted in one step instead of
    the old two (``wdf2iso`` then ``wbfs_file``).  The Python side still owns
    the folder layout: only the file named here is produced.
    '''
    origen = comprobacion.image_path
    formato = comprobacion.format
    _fat32_check_cancel(cancel_event)

    if formato == 'wbfs':
        if _fat32_companions(origen):
            raise RepositoryError(
                '%s is a split WBFS volume (.wbf1); split volumes are not '
                'supported on a FAT32 library' % origen)
        try:
            _copy_file(origen, salida, cancel_event, on_progress)
        except OSError as error:
            raise RepositoryError(
                'Could not copy %s: %s' % (origen, error)) from error
        return

    if formato not in ('iso', 'wdf'):
        raise RepositoryError('Unsupported image format: %s' % formato)

    herramientas = _toolchain()
    _fat32_require('wit', herramientas)
    _run_checked(herramientas.wit_copy_command(origen, salida), timeout=7200,
                 cancel=cancel_event, on_progress=on_progress)


def _fat32_validate_output(path):
    '''Reject a split or over-4 GiB `.wbfs` before it enters the library.'''
    companeros = _fat32_companions(path)
    if companeros:
        raise RepositoryError(
            'The conversion produced split volumes (%s); split .wbf1 volumes '
            'are not supported on a FAT32 library'
            % ', '.join(os.path.basename(fichero) for fichero in companeros))
    try:
        tamano = os.path.getsize(path)
    except OSError as error:
        raise RepositoryError(
            'Could not read %s: %s' % (path, error)) from error
    if tamano > _FAT_MAX_FILE_BYTES:
        raise RepositoryError(
            '%s is %.2f GiB, over the 4 GiB FAT32 per-file limit; split '
            'volumes are not supported, use a WBFS or NTFS drive'
            % (os.path.basename(path), tamano / 1024 ** 3))


def _fat32_refresh_usage(session, particion, mount_point):
    '''Best-effort used/free/total refresh of a FAT32 partition.'''
    try:
        uso = shutil.disk_usage(mount_point)
    except OSError:
        return
    particion.usado = _round_gb(uso.used)
    particion.libre = _round_gb(uso.free)
    particion.total = _round_gb(uso.total)


def _fat32_delete_game(device, idgame, cancel_event=None):
    '''Remove a game file (and its empty folder) from the FAT32 library.'''
    root, ruta = _fat32_game_file(device, idgame)
    _fat32_check_cancel(cancel_event)

    for fichero in [ruta] + _fat32_companions(ruta):
        _fat32_assert_inside(root, fichero)
        try:
            os.remove(fichero)
        except OSError as error:
            raise RepositoryError(
                'Could not remove %s: %s' % (fichero, error)) from error

    directorio = os.path.dirname(ruta)
    if os.path.realpath(directorio) != os.path.realpath(root):
        _fat32_assert_inside(root, directorio)
        try:
            if not os.listdir(directorio):
                os.rmdir(directorio)
        except OSError:
            pass


def _fat32_replace_id(nombre, viejo, nuevo):
    '''Replace the IDGAME inside a folder/file name, keeping the rest.'''
    patron = re.compile(r'\[%s\]' % re.escape(viejo), re.IGNORECASE)
    if patron.search(nombre):
        return patron.sub('[%s]' % nuevo, nombre, count=1)
    if nombre.upper().startswith(viejo.upper()):
        return nuevo + nombre[len(viejo):]
    return nombre


def _fat32_rename_title(device, idgame, titulo, cancel_event=None):
    '''Rename the game folder (or flat file) and return the stored title.'''
    root, ruta = _fat32_game_file(device, idgame)
    _fat32_check_cancel(cancel_event)
    if _fat32_companions(ruta):
        raise RepositoryError(
            '%s is a split WBFS volume (.wbf1); renaming split volumes is not '
            'supported' % ruta)

    titulo_seguro = _fat32_safe_title(titulo) or idgame
    nombre = _fat32_game_name(titulo_seguro, idgame)[0]
    directorio = os.path.dirname(ruta)
    plano = os.path.realpath(directorio) == os.path.realpath(root)

    if plano:
        nuevo = os.path.join(root, '%s [%s].wbfs' % (titulo_seguro, idgame))
        if os.path.abspath(nuevo) == os.path.abspath(ruta):
            return titulo_seguro
        if os.path.exists(nuevo):
            raise RepositoryError('%s already exists' % nuevo)
        try:
            os.rename(ruta, nuevo)
        except OSError as error:
            raise RepositoryError(
                'Could not rename %s: %s' % (ruta, error)) from error
        return titulo_seguro

    ajenos = [otro for otro in os.listdir(directorio)
              if otro.lower().endswith('.wbfs')
              and os.path.join(directorio, otro) != ruta]
    if ajenos:
        raise RepositoryError(
            '%s holds several games; renaming a shared folder is not '
            'supported' % directorio)
    nuevo = os.path.join(root, nombre)
    if os.path.abspath(nuevo) == os.path.abspath(directorio):
        return titulo_seguro
    if os.path.exists(nuevo):
        raise RepositoryError('%s already exists' % nuevo)
    try:
        os.rename(directorio, nuevo)
    except OSError as error:
        raise RepositoryError(
            'Could not rename %s: %s' % (directorio, error)) from error
    return titulo_seguro


def _fat32_rename_idgame(device, idgame, codigo, cancel_event=None):
    '''Rename the file/folder of one game to the new IDGAME.'''
    root, ruta = _fat32_game_file(device, idgame)
    _fat32_check_cancel(cancel_event)
    if _fat32_companions(ruta):
        raise RepositoryError(
            '%s is a split WBFS volume (.wbf1); renaming split volumes is not '
            'supported' % ruta)
    if _fat32_find_game(root, codigo, required=False) is not None:
        raise RepositoryError(
            'Game %s is already in the FAT32 library of %s' % (codigo, device))

    directorio = os.path.dirname(ruta)
    if os.path.realpath(directorio) == os.path.realpath(root):
        nuevo = os.path.join(
            root, _fat32_replace_id(os.path.basename(ruta), idgame, codigo))
        if os.path.exists(nuevo):
            raise RepositoryError('%s already exists' % nuevo)
        try:
            os.rename(ruta, nuevo)
        except OSError as error:
            raise RepositoryError(
                'Could not rename %s: %s' % (ruta, error)) from error
        return

    nuevo_fichero = os.path.join(directorio, '%s.wbfs' % codigo)
    nuevo_directorio = os.path.join(
        root, _fat32_replace_id(os.path.basename(directorio), idgame, codigo))
    if os.path.exists(nuevo_fichero):
        raise RepositoryError('%s already exists' % nuevo_fichero)
    if os.path.abspath(nuevo_directorio) != os.path.abspath(directorio) \
            and os.path.exists(nuevo_directorio):
        raise RepositoryError('%s already exists' % nuevo_directorio)
    try:
        os.rename(ruta, nuevo_fichero)
    except OSError as error:
        raise RepositoryError(
            'Could not rename %s: %s' % (ruta, error)) from error
    if os.path.abspath(nuevo_directorio) == os.path.abspath(directorio):
        return
    try:
        os.rename(directorio, nuevo_directorio)
    except OSError as error:
        try:
            os.rename(nuevo_fichero, ruta)
        except OSError:
            pass
        raise RepositoryError(
            'Could not rename %s: %s' % (directorio, error)) from error


def _fat32_extract_game(game, objetivo, formato, cancel_event=None,
                        on_progress=None):
    '''Extract one FAT32 library game as ISO (converted) or WBFS (copied).'''
    _root, ruta = _fat32_game_file(game.device, game.idgame)
    _fat32_check_cancel(cancel_event)
    salida = objetivo.path

    if formato == 'wbfs':
        padre = os.path.dirname(salida)
        if padre and not os.path.isdir(padre):
            try:
                os.makedirs(padre)
            except OSError as error:
                raise RepositoryError(
                    'Could not create %s: %s' % (padre, error)) from error
        origenes = [ruta] + _fat32_companions(ruta)
        destinos = [
            salida if indice == 0
            else os.path.splitext(salida)[0] + os.path.splitext(origen)[1]
            for indice, origen in enumerate(origenes)
        ]
        total = 0
        for origen in origenes:
            try:
                total += os.path.getsize(origen)
            except OSError:
                pass
        creados = []
        base = 0
        try:
            for origen, destino in zip(origenes, destinos):
                _copy_file(origen, destino, cancel_event, on_progress,
                           progress_base=base, progress_total=total)
                creados.append(destino)
                try:
                    base += os.path.getsize(origen)
                except OSError:
                    pass
        except RepositoryCancelled:
            for destino in creados:
                try:
                    os.remove(destino)
                except OSError:
                    pass
            raise
        except OSError as error:
            raise RepositoryError(
                'Could not copy %s: %s' % (origen, error)) from error
        return salida

    if formato != 'iso':
        raise RepositoryError(
            'Extracting %s from a FAT32 library is not supported; extract the '
            'game as ISO or WBFS' % str(formato).upper())

    herramientas = _toolchain()
    _fat32_require('wit', herramientas)
    padre = os.path.dirname(salida)
    if padre and not os.path.isdir(padre):
        try:
            os.makedirs(padre)
        except OSError as error:
            raise RepositoryError(
                'Could not create %s: %s' % (padre, error)) from error
    _run_checked(herramientas.wit_copy_command(ruta, salida), timeout=3600,
                 cancel=cancel_event, on_progress=on_progress)
    if not os.path.exists(salida):
        raise RepositoryError(
            'Extraction finished but %s was not created' % salida)
    return salida


# ------------------------------------------------------------------- archives
#
# RAR/7z add = unpack the archive into a throw-away folder, hand every
# ISO/WBFS/WDF found there (recursively) to the same pre-checks and write path
# a manual add uses, then delete the folder.  The extractor is discovered at
# run time (`wiithon_ng.services.archive`), so the caller only has to report a missing
# unrar/7z as a normal error.  A cancelled or failed unpack never leaves the
# temporary folder behind; a cancelled batch keeps whatever was already added,
# which is why the result names the target partition for a library refresh.

def archive_tools(preferred=None):
    '''Every RAR/7z extractor usable on this machine, *preferred* first.'''
    return archive.available_tools(preferred)


def archive_images(archive_path, tool=None, cancel_event=None):
    '''List the image members of *archive_path* without unpacking it.

    Returns the ISO/WBFS/WDF member names (nested folders included).  A
    missing/encrypted/damaged archive or a missing extractor raises
    `RepositoryError`; a cancelled listing raises `RepositoryCancelled`.
    '''
    try:
        nombres = archive.list_members(archive_path, tool=tool,
                                       cancel_event=cancel_event)
    except archive.ArchiveCancelled as error:
        raise RepositoryCancelled(str(error)) from error
    except archive.ArchiveError as error:
        raise RepositoryError(str(error)) from error
    return tuple(
        nombre for nombre in nombres
        if os.path.splitext(nombre)[1].lower() in archive.IMAGE_EXTENSIONS)


def scan_add_directory(directory, cancel_event=None, on_progress=None):
    '''Recursively list the addable images and RAR/7z archives of *directory*.

    Hidden folders and ``__MACOSX`` are skipped, like the archive unpacker, so
    a folder copied from another OS does not queue resource-fork junk.  The
    result is sorted to keep a batch deterministic; unreadable subfolders are
    reported in `errors` instead of aborting the scan.

    The walk uses `os.scandir`/`DirEntry` (no second ``stat`` and no
    symlinked-directory descent) and checks *cancel_event* once per folder, so
    it can run in a background worker and be stopped.  *on_progress* receives
    a `Progress` with the scanned file/folder counts after every folder; the
    percentage stays at 0 because the total is unknown while walking.
    '''
    raiz = os.path.abspath(directory or '')
    if not raiz or not os.path.isdir(raiz):
        return DirectoryScan(raiz, errors=('Folder not found: %s' % directory,))

    imagenes = []
    archivos = []
    errores = []
    contadores = {'files': 0, 'folders': 0}

    def _on_error(error):
        errores.append('Could not read %s: %s'
                       % (getattr(error, 'filename', '') or raiz, error))

    def _walk(carpeta):
        _check_cancel(cancel_event, 'The folder scan was cancelled')
        try:
            with os.scandir(carpeta) as entradas:
                nombres = sorted(entradas, key=lambda entrada: entrada.name)
        except OSError as error:
            _on_error(error)
            return
        subcarpetas = []
        ficheros = []
        for entrada in nombres:
            if entrada.name.startswith('.'):
                continue
            try:
                if entrada.is_symlink():
                    # Mirrors os.walk(followlinks=False): a linked directory is
                    # not descended into, a linked file is listed.
                    if entrada.is_dir(follow_symlinks=True):
                        continue
                    ficheros.append(entrada.name)
                elif entrada.is_dir(follow_symlinks=False):
                    if entrada.name in archive.SKIP_DIRS:
                        continue
                    subcarpetas.append(entrada.path)
                else:
                    ficheros.append(entrada.name)
            except OSError as error:
                _on_error(error)
        for nombre in sorted(ficheros):
            extension = os.path.splitext(nombre)[1].lower()
            ruta = os.path.join(carpeta, nombre)
            if extension in archive.IMAGE_EXTENSIONS:
                imagenes.append(ruta)
            elif extension in archive.ARCHIVE_EXTENSIONS:
                archivos.append(ruta)
        contadores['files'] += len(ficheros)
        contadores['folders'] += 1
        if on_progress is not None:
            on_progress(Progress(
                0.0, 'Scanned %d files in %d folders'
                % (contadores['files'], contadores['folders'])))
        for subcarpeta in subcarpetas:
            _walk(subcarpeta)

    _walk(raiz)
    return DirectoryScan(raiz, tuple(imagenes), tuple(archivos),
                         tuple(errores))


def _add_archive_image(device, imagen, cancel_event=None, on_progress=None):
    '''Run one unpacked image through the regular add flow.

    Returns ``(game, skip_message, error_message)``: *game* is the stored
    `GameInfo`, *skip_message* explains a duplicate (the image is skipped, not
    failed) and *error_message* a rejected image.  Cancellation is not an
    ordinary per-image failure: `RepositoryCancelled` propagates so the
    archive loop and task queue stop instead of starting the next image.
    '''
    comprobacion = check_add_image(device, imagen)
    if not comprobacion.ok:
        if comprobacion.duplicate:
            return None, comprobacion.message, ''
        return None, '', comprobacion.message
    try:
        return add_game(device, imagen, cancel_event=cancel_event,
                        on_progress=on_progress), '', ''
    except RepositoryCancelled:
        raise
    except RepositoryError as error:
        return None, '', str(error)


def add_archive(device, archive_path, cancel_event=None, on_progress=None,
                tool=None, temp_parent=None):
    '''Unpack one RAR/7z archive and add its images to *device*.

    The archive is unpacked into a temporary folder (removed in every case),
    and each image goes through `check_add_image()`/`add_game()`, so the usual
    duplicate, bad-image and unsupported-format rules apply.  Images whose
    game already exists are reported in `skipped` instead of failing the
    archive; per-image problems and unpack errors are collected in `errors`.

    *on_progress* receives `Progress` values: the extractor percentages, then
    one "Adding <file>" step per image and a final summary.  *cancel_event*
    stops the extractor (child terminated and reaped) or the loop between
    images; the returned `ArchiveAddResult` then has ``cancelled=True``.  A
    cancellation requested before anything starts raises
    `RepositoryCancelled`, like the other write helpers.
    '''
    if not device:
        raise RepositoryError('A target partition is required')
    ruta = os.path.abspath(archive_path or '')
    if not ruta:
        raise RepositoryError('An archive path is required')
    if not os.path.isfile(ruta):
        raise RepositoryError('Archive not found: %s' % archive_path)
    if cancel_event is not None and cancel_event.is_set():
        raise RepositoryCancelled('%s was cancelled before it started' % ruta)
    try:
        herramienta = archive.resolve_tool(tool)
    except archive.ArchiveToolUnavailable as error:
        raise RepositoryError(str(error)) from error

    agregados = []
    omitidos = []
    errores = []
    imagenes = ()
    cancelado = False

    def _reportar(progreso):
        if on_progress is not None:
            on_progress(progreso)

    try:
        with archive.unpacked(ruta, tool=herramienta,
                              cancel_event=cancel_event,
                              on_progress=on_progress,
                              temp_parent=temp_parent) as encontradas:
            imagenes = tuple(encontradas)
            if not imagenes:
                raise archive.ArchiveError(
                    'The archive %s does not contain any ISO/WBFS/WDF image'
                    % os.path.basename(ruta))
            for indice, imagen in enumerate(imagenes):
                if cancel_event is not None and cancel_event.is_set():
                    cancelado = True
                    break
                nombre_imagen = os.path.basename(imagen)
                base = 100.0 * indice / len(imagenes)
                intervalo = 100.0 / len(imagenes)
                _reportar(Progress(
                    percent=base,
                    message='Adding %s' % nombre_imagen))

                def _on_image_progress(progreso, _base=base,
                                       _intervalo=intervalo,
                                       _nombre=nombre_imagen):
                    _reportar(Progress(
                        percent=_base + _intervalo * max(
                            0.0, min(100.0, float(progreso.percent))) / 100.0,
                        message='Adding %s' % _nombre))

                juego, omitido, error = _add_archive_image(
                    device, imagen, cancel_event=cancel_event,
                    on_progress=_on_image_progress)
                if omitido:
                    omitidos.append((imagen, omitido))
                elif error:
                    errores.append(error)
                elif juego is not None:
                    agregados.append(juego)
    except archive.ArchiveCancelled:
        cancelado = True
    except RepositoryCancelled:
        cancelado = True
    except archive.ArchiveError as error:
        errores.append(str(error))

    if on_progress is not None and imagenes and not cancelado:
        _reportar(Progress(
            percent=100.0,
            message='Added %d of %d image(s)'
                    % (len(agregados), len(imagenes))))

    return ArchiveAddResult(
        archive=ruta,
        tool=herramienta.name,
        images=imagenes,
        added=tuple(agregados),
        skipped=tuple(omitidos),
        errors=tuple(errores),
        cancelled=cancelado,
        refresh_device=device if imagenes else '',
    )


def rar_add_task(device, archive_path, priority=None, tool=None,
                 temp_parent=None):
    '''Queueable `Task` that runs `add_archive()` in the task queue.

    The job locks *device* and its `refresh_devices` names it, exactly like
    the command-based add; progress and cancellation flow through the queue.
    '''
    def _handler(cancel_event, on_progress):
        return add_archive(device, archive_path, cancel_event=cancel_event,
                           on_progress=on_progress, tool=tool,
                           temp_parent=temp_parent)

    return _rar_add_task(
        device, archive_path, _handler,
        priority=Priority.LOW if priority is None else priority)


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


def _adopt_created_output(salida, destination, extension, before, action):
    '''Return the file a bundled tool wrote when *salida* does not exist.

    The tools name WBFS/WDF outputs from the on-disc title, which may differ
    from the stored one, so a single new file with the expected extension is
    adopted.  No candidate, or several, raises `RepositoryError`; *action* is
    the finished verb used in the message ("Extraction", "Conversion").
    '''
    padre = os.path.dirname(salida)
    creados = sorted(
        _extraction_outputs(destination, padre, extension) - before)
    if len(creados) == 1:
        return creados[0]
    if not creados:
        raise RepositoryError(
            '%s finished but %s was not created' % (action, salida))
    raise RepositoryError(
        '%s finished but the output file is ambiguous: %s'
        % (action, ', '.join(creados)))


def extract_game(game, destination, formato='iso',
                 wbfs_format=DEFAULT_WBFS_OUTPUT, overwrite=False,
                 cancel_event=None, on_progress=None):
    '''Extract a game as ISO/WBFS/WDF; returns the created file path.

    The destination is validated with `extract_target()` first.  A FAT32
    `wbfs/` library is read from its `.wbfs` file (ISO through wbfs_file, WBFS
    by copying the file and its split companions); a WBFS partition keeps
    using the wrapper.  For WBFS/WDF the tool names the file from the on-disc
    title, which may differ from the stored one; when the predicted path is
    missing and exactly one new file with the right extension appeared, that
    file is returned instead.  No new file (or several candidates) is reported
    as a `RepositoryError`.  *on_progress* receives `Progress` values; a WBFS
    copy reports bytes copied and is removed when *cancel_event* is set.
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

    if stored_partition_kind(game.device) == 'fat32':
        with _device_lock(game.device, cancel_event=cancel_event):
            return _fat32_extract_game(game, objetivo, formato,
                                       cancel_event=cancel_event,
                                       on_progress=on_progress)

    padre = os.path.dirname(salida)
    extension = os.path.splitext(salida)[1].lower()
    antes = _extraction_outputs(destino, padre, extension)

    herramientas = _toolchain()
    _require_tool('wwt', herramientas)
    relativa = extract_relative_path(game, formato, wbfs_format)
    # The predicted name is passed to wwt as ``ID6=name``, so the tool writes
    # exactly the file the caller was shown (and wwt's own naming rules cannot
    # silently rename it).
    comando = herramientas.extract_command(game.device, game.idgame, relativa,
                                           formato, destino)

    with _device_lock(game.device, cancel_event=cancel_event):
        _run_checked(comando, timeout=3600, cancel=cancel_event)
        if not os.path.exists(salida):
            salida = _adopt_created_output(salida, destino, extension, antes,
                                           'Extraction')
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
    with _device_lock(partition.device, cancel_event=cancel_event):
        with _session() as session:
            _require_partition(session, partition.device)
        herramientas = _toolchain()
        _require_tool('wwt', herramientas)
        # ``force=True`` is the explicit confirmation: the UI asks before this
        # function runs, and `format_command` refuses to build the command
        # without it (it also protects /dev entries and relative paths).
        _run_checked(
            herramientas.format_command(partition.device, force=True),
            timeout=1800, cancel=cancel_event)
        uso = _partition_usage(partition.device)

        with _write_lock, _session() as session:
            particion = _require_partition(session, partition.device)
            session.query(Juego).filter(
                Juego.idParticion == particion.idParticion).delete()
            particion.tipo = 'wbfs'
            _apply_partition_usage(particion, uso)
            session.flush()
            return _partition_info(session, particion)


# --------------------------------------------------------------------- cloning
#
# 1:1 clone = the bundled wrapper copies the WBFS blocks of one game from the
# source partition to the target partition:
#
#     wiithon_wrapper -p <source> clonar <IDGAME> <target>
#
# Semantics and limits:
#
# * both partitions must be formatted as WBFS (`kind == 'wbfs'`); the wrapper
#   copies WBFS blocks and cannot read from - or create - the FAT32
#   `<mount>/wbfs` folder layout used by USB loaders;
# * a FAT32 target has to be formatted as WBFS first (`format_partition`),
#   which erases it; a FAT32 source cannot be cloned at all (extract it to an
#   image, then add it to the target);
# * source and target must be different partitions;
# * the game must still be in the source library and the same IDGAME must not
#   already exist in the target (the wrapper refuses it, this rejects it
#   before any block is written);
# * the target needs at least the stored game size free; a target whose free
#   space is unknown (detector could not run `df`) only warns;
# * only the target library becomes stale: `CloneTarget`/`CloneResult` name it
#   so the UI can refresh that partition instead of the whole library;
# * the tools are not transactional: a cancelled/failed clone can leave a
#   partially written disc on the target, so callers must refresh the library
#   and treat the target content as unknown.

def _as_device(target):
    '''Accept a PartitionInfo, a GameInfo or a plain device path.'''
    device = getattr(target, 'device', target)
    return '' if device is None else str(device)


def _gb_to_bytes(gb):
    try:
        valor = float(gb or 0.0)
    except (TypeError, ValueError):
        return 0
    if valor <= 0:
        return 0
    return int(round(valor * 1024 ** 3))


@dataclass(frozen=True)
class CloneAllTarget:
    '''Read-only plan for cloning every game of one partition into another.

    `games` is the source snapshot ordered by IDGAME, `skip_idgames` the games
    the target already stores (they are skipped, not treated as errors), and
    `required_bytes` the space needed for the remaining ones.  `errors` block
    the batch, `warnings` cover values that could not be checked (unknown
    sizes/free space or nothing to do).
    '''
    source: str
    target: str
    games: tuple = ()
    skip_idgames: tuple = ()
    required_bytes: int = 0
    free_bytes: int = -1
    errors: tuple = ()
    warnings: tuple = ()

    @property
    def total_games(self):
        return len(self.games)

    @property
    def to_clone(self):
        return tuple(juego for juego in self.games
                     if juego.idgame not in self.skip_idgames)

    @property
    def ok(self):
        return not self.errors

    @property
    def message(self):
        return '\n'.join(self.errors)


@dataclass(frozen=True)
class CloneAllProgress:
    '''One "current / total" step of a clone-all batch.

    `stage` is ``clone`` while a game is being copied, ``skipped`` when the
    target already had it and ``failed`` when its copy failed; `percent` is the
    helper percentage for the current game (0 when the helper prints none).
    '''
    index: int
    total: int
    idgame: str
    title: str = ''
    percent: float = 0.0
    stage: str = 'clone'
    message: str = ''


@dataclass(frozen=True)
class CloneAllResult:
    '''Outcome of a clone-all batch, including what was skipped and failed.

    `cloned` holds the `GameInfo` of the games copied in this run, `skipped`
    pairs of ``(idgame, reason)`` for the ones the target already had and
    `failures` pairs of ``(idgame, message)`` for the ones that could not be
    copied.  `cancelled` marks a batch stopped by the caller: the games copied
    before that stay copied, and `refresh_device` (the target) must be
    refreshed because a cancelled copy may have left a partial disc.
    '''
    source_device: str
    target_device: str
    total: int = 0
    cloned: tuple = ()
    skipped: tuple = ()
    failures: tuple = ()
    cancelled: bool = False
    refresh_device: str = ''
    warnings: tuple = ()

    @property
    def ok(self):
        return not self.cancelled and not self.failures

    @property
    def message(self):
        return '\n'.join('%s: %s' % (idgame, detalle)
                         for idgame, detalle in self.failures)

    @property
    def error(self):
        '''Failure text for the task queue's handler protocol.'''
        return self.message


def _clone_partition_errors(origen, destino):
    '''Errors that block cloning between two partitions.

    Shared by `clone_target()` and `clone_all_target()` so the 1:1 clone and
    the batch keep reporting the same partition-type and same-device problems.
    '''
    errores = []
    if origen.device == destino.device:
        errores.append(
            'The source and target partitions are the same: %s'
            % origen.device)
    if (origen.tipo or '') != 'wbfs':
        errores.append(
            'The source partition %s is %s; cloning needs a WBFS partition '
            '(the FAT32 wbfs/ folder layout cannot be read by the wrapper)'
            % (origen.device, origen.tipo or 'not WBFS'))
    if (destino.tipo or '') != 'wbfs':
        errores.append(
            'The target partition %s is %s; format it as WBFS first, the '
            'wrapper cannot clone into a FAT32 wbfs/ folder'
            % (destino.device, destino.tipo or 'not WBFS'))
    return errores


def clone_target(game, target):
    '''Validate a 1:1 clone of *game* into the *target* partition.

    Read-only: nothing is copied and no row is touched.  Returns a
    `CloneTarget` whose `errors` explain every blocking problem (unsupported
    partition type, same partition, game already in the target, not enough
    free space) and whose `warnings` cover values that could not be checked.
    '''
    origen_device = _as_device(game)
    destino_device = _as_device(target)

    if not origen_device or not destino_device:
        return CloneTarget(
            source=origen_device, target=destino_device,
            errors=('A source game and a target partition are required',))

    with _session() as session:
        try:
            origen = _require_partition(session, origen_device)
            destino = _require_partition(session, destino_device)
            juego = _require_game(session, game)
        except RepositoryError as error:
            return CloneTarget(origen_device, destino_device,
                               errors=(str(error),))

        errores = _clone_partition_errors(origen, destino)
        avisos = []
        idgame = juego.idgame or ''
        titulo = juego.title or ''

        existente = session.query(Juego).filter(
            Juego.idParticion == destino.idParticion,
            Juego.idgame == idgame).first()
        if existente is not None:
            errores.append(
                'Game %s is already in %s' % (idgame, destino.device))

        requerido = _gb_to_bytes(juego.size)
        libre = _gb_to_bytes(destino.libre)
        if requerido <= 0:
            avisos.append(
                'The size of %s is unknown; free space was not verified'
                % (idgame or titulo or 'the game'))
        elif float(destino.total or 0.0) <= 0:
            avisos.append(
                'The free space of %s is unknown; it was not verified'
                % destino.device)
        elif libre < requerido:
            errores.append(
                'Not enough free space to clone %s: %.2f GiB required, '
                '%.2f GiB available'
                % (idgame, requerido / 1024 ** 3, libre / 1024 ** 3))

        return CloneTarget(
            source=origen.device,
            target=destino.device,
            idgame=idgame,
            title=titulo,
            source_kind=origen.tipo or '',
            target_kind=destino.tipo or '',
            required_bytes=requerido,
            free_bytes=libre,
            existing=existente is not None,
            errors=tuple(errores),
            warnings=tuple(avisos),
        )


def clone_game(game, target, cancel_event=None, on_progress=None):
    '''Clone one game 1:1 into *target* and refresh the target library.

    `clone_target()` is checked first, so an unsupported partition, a
    duplicate IDGAME, the same partition or a full target is rejected before
    the wrapper runs.  *cancel_event* stops the helper and raises
    `RepositoryCancelled`; *on_progress* receives `Progress` values parsed from
    the helper output.  The database transaction is rolled back on failure,
    but a cancelled clone may leave a partial disc on the target, so the
    caller must refresh the library.  Returns a `CloneResult` whose
    `refresh_device` is the target partition.
    '''
    objetivo = clone_target(game, target)
    if not objetivo.ok:
        raise RepositoryError(objetivo.message)

    with _device_lock(objetivo.source, objetivo.target,
                      cancel_event=cancel_event):
        with _session() as session:
            origen = _require_partition(session, objetivo.source)
            destino = _require_partition(session, objetivo.target)
            juego = _require_game(session, game)
            origen_device = origen.device
            destino_device = destino.device
            idgame = juego.idgame
        herramientas = _toolchain()
        _require_tool('wwt', herramientas)

        # wwt has no partition-to-partition copy: extract the disc to a
        # throw-away WDF and add it to the target.  The folder is removed even
        # when the extract or the add fails or is cancelled.
        temporal = tempfile.mkdtemp(prefix='wiithon-ng-clone-')
        try:
            extraer, anadir = herramientas.clone_commands(
                origen_device, idgame, destino_device, temporal)
            _run_checked(extraer, timeout=7200, cancel=cancel_event,
                         on_progress=on_progress)
            _run_checked(anadir, timeout=7200, cancel=cancel_event,
                         on_progress=on_progress)
        finally:
            shutil.rmtree(temporal, ignore_errors=True)

        juegos = _list_partition_games(destino_device)
        if juegos is None:
            raise RepositoryError(
                '%s was cloned to %s but the target library could not be '
                'listed; refresh it' % (idgame, destino_device))
        uso = _partition_usage(destino_device)

        with _write_lock, _session() as session:
            destino = _require_partition(session, destino_device)
            _store_partition_games(session, destino, juegos)
            _apply_partition_usage(destino, uso)

            clonado = session.query(Juego).filter(
                Juego.idParticion == destino.idParticion,
                Juego.idgame == idgame).first()
            if clonado is None:
                raise RepositoryError(
                    '%s was cloned to %s but could not be found afterwards'
                    % (idgame, destino_device))
            return CloneResult(
                game=_game_info(clonado),
                source_device=origen_device,
                target_device=destino_device,
                refresh_device=destino_device,
                warnings=objetivo.warnings,
            )


def clone_all_target(source, target):
    '''Validate "clone every game of *source* into *target*" without writing.

    Reuses the 1:1 rules: both partitions must be WBFS and different.  A game
    already stored in the target is not an error; it goes to `skip_idgames`
    and only the remaining games count against the free-space pre-check.
    '''
    origen_device = _as_device(source)
    destino_device = _as_device(target)
    if not origen_device or not destino_device:
        return CloneAllTarget(
            source=origen_device, target=destino_device,
            errors=('A source and a target partition are required',))

    with _session() as session:
        try:
            origen = _require_partition(session, origen_device)
            destino = _require_partition(session, destino_device)
        except RepositoryError as error:
            return CloneAllTarget(origen_device, destino_device,
                                  errors=(str(error),))

        errores = _clone_partition_errors(origen, destino)
        avisos = []

        juegos = tuple(
            _game_info(juego) for juego in
            session.query(Juego)
            .filter(Juego.idParticion == origen.idParticion)
            .order_by(Juego.idgame).all())
        existentes = {
            juego.idgame for juego in
            session.query(Juego)
            .filter(Juego.idParticion == destino.idParticion).all()
            if juego.idgame}
        omitidos = tuple(juego.idgame for juego in juegos
                         if juego.idgame in existentes)
        pendientes = [juego for juego in juegos
                      if juego.idgame not in existentes]

        requerido = sum(_gb_to_bytes(juego.size_gb) for juego in pendientes)
        libre = _gb_to_bytes(destino.libre)
        if not juegos:
            avisos.append(
                'The source partition %s has no games to clone' % origen.device)
        elif not pendientes:
            avisos.append(
                'Every game of %s is already in %s'
                % (origen.device, destino.device))
        elif any(_gb_to_bytes(juego.size_gb) <= 0 for juego in pendientes):
            avisos.append(
                'The size of some games is unknown; free space was not fully '
                'verified')
        elif float(destino.total or 0.0) <= 0:
            avisos.append(
                'The free space of %s is unknown; it was not verified'
                % destino.device)
        elif libre < requerido:
            errores.append(
                'Not enough free space to clone %d game(s): %.2f GiB '
                'required, %.2f GiB available'
                % (len(pendientes), requerido / 1024 ** 3,
                   libre / 1024 ** 3))

        return CloneAllTarget(
            source=origen.device,
            target=destino.device,
            games=juegos,
            skip_idgames=omitidos,
            required_bytes=requerido,
            free_bytes=libre,
            errors=tuple(errores),
            warnings=tuple(avisos),
        )


def clone_all(source, target, cancel_event=None, on_progress=None):
    '''Clone every game of *source* into the WBFS *target* partition.

    `clone_all_target()` is checked first (partition types, free space), then
    each game is cloned with the same `clone_game()` used by the single-game
    action, so a game already present in the target is skipped and each copy
    refreshes the target library.  One failed game does not stop the batch: it
    is added to `failures` and the next game runs.  *cancel_event* stops the
    current helper and the batch; the games copied before that stay copied.

    *on_progress* receives a `CloneAllProgress` per game (``index``/``total``,
    the helper percentage and a ``clone``/``skipped``/``failed`` stage), which
    is what a UI needs for a "3 of 12" progress bar.  A blocking pre-check
    failure raises `RepositoryError`; a cancellation requested before the
    batch starts raises `RepositoryCancelled`.  Otherwise the returned
    `CloneAllResult` carries `cancelled` and `refresh_device` (the target).
    '''
    plan = clone_all_target(source, target)
    if not plan.ok:
        raise RepositoryError(plan.message)

    if cancel_event is not None and cancel_event.is_set():
        raise RepositoryCancelled(
            'Cloning %s to %s was cancelled before it started'
            % (plan.source, plan.target))

    total = plan.total_games
    omitidos = set(plan.skip_idgames)
    clonados = []
    saltados = []
    fallos = []
    cancelado = False

    for indice, juego in enumerate(plan.games, start=1):
        if cancel_event is not None and cancel_event.is_set():
            cancelado = True
            break
        if juego.idgame in omitidos:
            saltados.append((
                juego.idgame,
                'Game %s is already in %s' % (juego.idgame, plan.target)))
            if on_progress is not None:
                on_progress(CloneAllProgress(
                    index=indice, total=total, idgame=juego.idgame,
                    title=juego.title, percent=100.0, stage='skipped',
                    message='Skipped %s' % juego.idgame))
            continue

        if on_progress is not None:
            on_progress(CloneAllProgress(
                index=indice, total=total, idgame=juego.idgame,
                title=juego.title, percent=0.0, stage='clone',
                message='Cloning %s' % juego.idgame))

        def _progreso(progreso, _indice=indice, _juego=juego):
            if on_progress is None:
                return
            on_progress(CloneAllProgress(
                index=_indice, total=total, idgame=_juego.idgame,
                title=_juego.title, percent=progreso.percent,
                stage='clone', message=progreso.message))

        try:
            resultado = clone_game(juego, target, cancel_event=cancel_event,
                                   on_progress=_progreso)
        except RepositoryCancelled:
            cancelado = True
            fallos.append((juego.idgame, 'cancelled'))
            break
        except RepositoryError as error:
            fallos.append((juego.idgame, str(error)))
            if on_progress is not None:
                on_progress(CloneAllProgress(
                    index=indice, total=total, idgame=juego.idgame,
                    title=juego.title, percent=0.0, stage='failed',
                    message=str(error)))
            continue
        clonados.append(resultado.game)

    return CloneAllResult(
        source_device=plan.source,
        target_device=plan.target,
        total=total,
        cloned=tuple(clonados),
        skipped=tuple(saltados),
        failures=tuple(fallos),
        cancelled=cancelado,
        refresh_device=plan.target,
        warnings=plan.warnings,
    )


def clone_all_task(source_device, target_device, priority=None):
    '''Queueable `Task` that runs `clone_all()` in the task queue.

    The job locks both partitions (source for reading, target for writing) and
    its `refresh_devices` names the target, so the UI can refresh that
    partition when the batch ends.
    '''
    origen = _as_device(source_device)
    destino = _as_device(target_device)

    def _handler(cancel_event, on_progress):
        return clone_all(origen, destino, cancel_event=cancel_event,
                         on_progress=on_progress)

    return _clone_all_task(
        origen, destino, _handler,
        priority=Priority.LOW if priority is None else priority)


# ---------------------------------------------------------------- conversions
#
# The old GTK converter called the bundled tools directly; these are the same
# commands, with the output name predicted before anything is written:
#
#   ISO  -> WBFS   wbfs_file <iso> convert <dir>        default d2 layout
#   WBFS -> ISO    wbfs_file [-w] <wbfs> convert <dir>  default d2 layout
#   ISO  -> WDF    iso2wdf -oP <iso> -d <dir>/<stem>.wdf
#   WDF  -> ISO    wdf2iso -oP <wdf> -d <dir>/<stem>.iso
#
# `wbfs_file` names its output from the disc header title and IDGAME using its
# default d2 layout (`<title> [<id>]/<id>.<ext>`); the two wwt tools take the
# explicit output name passed with -d, derived from the origin file name.
# ISO output on FAT is refused because a Wii ISO is larger than the 4 GiB
# per-file limit.
#
# Pairs that no bundled tool implements (WBFS->WDF, WDF->WBFS, ISO->ISO, ...)
# are rejected before any tool runs.

_DISC_HEADER_SIZE = 0x60
_CONVERT_WBFS_LAYOUT = 'd2'
_WBFS_CONVERT_PAIRS = frozenset((('iso', 'wbfs'), ('wbfs', 'iso')))
_CONVERT_TOOLS = {
    ('iso', 'wbfs'): 'wit',
    ('wbfs', 'iso'): 'wit',
    ('iso', 'wdf'): 'wit',
    ('wdf', 'iso'): 'wit',
}


@dataclass(frozen=True)
class DiscHeader:
    '''IDGAME and title read from a Wii disc header (0x00 / 0x20).'''
    idgame: str
    title: str


def read_disc_header(path):
    '''Read the Wii disc header embedded in an ISO or WBFS image.

    WDF keeps the header inside its first data chunk, which is why it is not
    supported here; conversions from WDF use the origin file name instead.
    Raises `RepositoryError` for unreadable or non-Wii images.
    '''
    origen = os.path.abspath(path or '')
    formato = detect_format(origen)
    if formato == 'iso':
        try:
            datos = _read_at(origen, 0, _DISC_HEADER_SIZE)
        except OSError as error:
            raise RepositoryError(
                'Could not read %s: %s' % (origen, error)) from error
    elif formato == 'wbfs':
        try:
            cabecera = _read_at(origen, 0, _WBFS_HEADER_SIZE)
            if len(cabecera) < _WBFS_HEADER_SIZE or cabecera[:4] != b'WBFS':
                raise RepositoryError(
                    '%s is not a WBFS image (bad magic)' % origen)
            datos = _read_at(origen, 1 << cabecera[8], _DISC_HEADER_SIZE)
        except OSError as error:
            raise RepositoryError(
                'Could not read %s: %s' % (origen, error)) from error
    else:
        raise RepositoryError(
            'Cannot read the disc header of %s: unsupported image format'
            % origen)
    if len(datos) < _DISC_HEADER_SIZE:
        raise RepositoryError(
            '%s is too small to hold a Wii disc header' % origen)
    idgame = datos[:6].decode('ascii', 'replace')
    if not _IDGAME_RE.match(idgame):
        raise RepositoryError('Could not read the game ID of %s' % origen)
    # The tools stop the title at the first NUL byte (strlen on the 64-byte
    # field); surrogateescape keeps non-ASCII bytes intact for the file name.
    titulo = datos[0x20:_DISC_HEADER_SIZE].split(b'\0', 1)[0]
    return DiscHeader(idgame=idgame,
                      title=titulo.decode('utf-8', 'surrogateescape'))


def convert_output_path(origin, target_format, output_dir):
    '''Return the file a conversion writes, before anything is created.

    Raises `RepositoryError` for an unknown origin format, a pair no bundled
    tool implements, or an ISO/WBFS origin whose disc header cannot be read
    (the wbfs_file name depends on it).
    '''
    origen = os.path.abspath(origin or '')
    formato = detect_format(origen)
    if formato is None:
        raise RepositoryError('Unsupported image format: %s' % origin)
    if (formato, target_format) not in _CONVERT_TOOLS:
        raise RepositoryError(
            'Cannot convert %s to %s'
            % (formato.upper(), str(target_format or '?').upper()))
    destino = os.path.abspath(output_dir or '.')
    if (formato, target_format) in _WBFS_CONVERT_PAIRS:
        if destino.lower().endswith('.%s' % target_format):
            # wbfs_file treats a destination ending with the target extension
            # as a full file name, which would break the layout prediction.
            raise RepositoryError(
                'The output directory %s ends with .%s; choose another name'
                % (destino, target_format))
        cabecera = read_disc_header(origen)
        return os.path.join(destino, _wbfs_layout_name(
            cabecera.title, cabecera.idgame, _CONVERT_WBFS_LAYOUT,
            '.%s' % target_format))
    nombre = os.path.splitext(os.path.basename(origen))[0]
    return os.path.join(destino, '%s.%s' % (nombre, target_format))


def _convert_required_bytes(origen, target_format):
    '''``(required_bytes, warnings)`` for one conversion destination.'''
    avisos = []
    if target_format == 'iso':
        requerido = _ISO_REQUIRED_BYTES
        try:
            tamano_origen = os.path.getsize(origen)
        except OSError:
            tamano_origen = 0
        if tamano_origen > _ISO_REQUIRED_BYTES:
            avisos.append(
                'The source is larger than a single-layer disc; the ISO may '
                'need more space than estimated')
        return requerido, avisos
    try:
        requerido = os.path.getsize(origen)
    except OSError:
        requerido = 0
    if requerido <= 0:
        avisos.append(
            'The size of %s is unknown; free space was not verified'
            % os.path.basename(origen))
    return requerido, avisos


def _convert_space_errors(requerido, sistema, libre, target_format):
    '''FAT 4 GiB and free-space errors of one conversion destination.'''
    errores = []
    if requerido > 0 and sistema in _FAT_FILESYSTEMS \
            and requerido > _FAT_MAX_FILE_BYTES:
        errores.append(
            '%s cannot store a %s file larger than 4 GiB; use NTFS/ext4 or '
            'convert to WBFS/WDF instead'
            % (sistema, target_format.upper()))
    if requerido > 0 and libre >= 0 and libre < requerido:
        errores.append(
            'Not enough free space to convert to %s: %.2f GiB required, '
            '%.2f GiB available'
            % (target_format.upper(), requerido / 1024 ** 3,
               libre / 1024 ** 3))
    return errores


def convert_target(origin, target_format, output_dir, overwrite=False):
    '''Validate an ISO/WBFS/WDF conversion without writing anything.

    Returns a `ConvertTarget` with the predicted `path` and every problem
    found: an unsupported pair, a missing image or destination folder, a
    missing ``wit``, an unreadable disc header, an existing output file
    (unless *overwrite*), the FAT 4 GiB limit and the free-space check.
    `predictable` is False when the output name cannot be trusted.
    '''
    origen = os.path.abspath(origin or '')
    destino = os.path.abspath(output_dir or '.')
    formato = detect_format(origen)
    herramienta = _CONVERT_TOOLS.get((formato, target_format), '')

    base = dict(origin=origen, origin_format=formato or '',
                target_format=str(target_format or ''),
                tool=herramienta, overwrite=overwrite)
    if not herramienta:
        return ConvertTarget(
            path='', predictable=False, **base,
            errors=('Cannot convert %s to %s'
                    % ((formato or '?').upper(),
                       str(target_format or '?').upper()),))
    if not os.path.isfile(origen):
        return ConvertTarget(
            path='', predictable=False, **base,
            errors=('Image not found: %s' % origin,))

    errores = []
    avisos = []
    try:
        salida = convert_output_path(origen, target_format, destino)
    except RepositoryError as error:
        return ConvertTarget(path='', predictable=False, **base,
                             errors=(str(error),))

    try:
        _toolchain().require(herramienta)
    except ToolNotAvailable as error:
        errores.append(str(error))

    if not os.path.isdir(destino):
        errores.append('Destination folder does not exist: %s' % output_dir)

    sonda = probe_image(origen)
    errores.extend(sonda.errors)
    avisos.extend(sonda.warnings)

    existente = os.path.exists(salida)
    if existente and os.path.isdir(salida):
        errores.append('%s is a directory, not a convertible file' % salida)
    elif existente and not overwrite:
        errores.append('%s already exists' % salida)

    sistema = _filesystem_of(destino)
    libre = _free_bytes(destino)
    requerido, avisos_tamano = _convert_required_bytes(origen, target_format)
    avisos.extend(avisos_tamano)

    errores.extend(_convert_space_errors(requerido, sistema, libre,
                                         target_format))

    return ConvertTarget(
        path=salida,
        predictable=True,
        existing=existente,
        filesystem=sistema,
        free_bytes=libre,
        required_bytes=requerido,
        errors=tuple(errores),
        warnings=tuple(avisos),
        **base,
    )


def _convert_command(origin, target_format, output_dir, output_path,
                     overwrite=False):
    '''Build the argv of one supported conversion (``wit copy``).

    The explicit *output_path* is handed to wit, so the file written is the
    file `convert_output_path()` predicted.
    '''
    formato = detect_format(origin)
    if (formato, target_format) not in _CONVERT_TOOLS:
        raise RepositoryError('Cannot convert %s to %s'
                              % ((formato or '?').upper(),
                                 str(target_format or '?').upper()))
    return _toolchain().wit_copy_command(origin, output_path,
                                         overwrite=overwrite)


def _discard_partial_output(path, before, created_dir=None):
    '''Remove a half-written conversion output after a failure.

    Only files that did not exist before the run are removed, so a failed
    overwrite never deletes data the user already had.  A directory created for
    the output (the one-game-per-folder WBFS layout) is removed when it is
    empty.
    '''
    if path in before:
        return
    try:
        if os.path.isfile(path):
            os.remove(path)
    except OSError:
        return
    if created_dir:
        try:
            if os.path.isdir(created_dir) and not os.listdir(created_dir):
                os.rmdir(created_dir)
        except OSError:
            pass


def convert_image(origin, target_format, output_dir, overwrite=False,
                  cancel_event=None, on_progress=None):
    '''Convert an ISO/WBFS/WDF image and return the created `ConvertResult`.

    `convert_target()` is validated first, so unsupported pairs, a missing
    ``wit``, an existing output (unless *overwrite*) and a full/too-small
    destination are rejected before the tool runs.  *cancel_event* stops the
    helper and raises `RepositoryCancelled`; a partially written output is
    removed so a retry does not trip over it.  wit does not create the parent
    folder of an explicit output name, so the one-game-per-folder layout is
    created here and removed again if the run fails; when the predicted name
    is not the file produced, the single new file with the right extension is
    adopted (no or several candidates are an error, like `extract_game`).
    '''
    objetivo = convert_target(origin, target_format, output_dir,
                              overwrite=overwrite)
    if not objetivo.ok:
        raise RepositoryError(objetivo.message)

    destino = os.path.abspath(output_dir or '.')
    salida = objetivo.path
    padre = os.path.dirname(salida)
    extension = os.path.splitext(salida)[1].lower()
    padre_nuevo = not os.path.isdir(padre)
    antes = _extraction_outputs(destino, padre, extension)
    comando = _convert_command(objetivo.origin, target_format, destino, salida,
                               overwrite=overwrite)

    if padre_nuevo:
        try:
            os.makedirs(padre)
        except OSError as error:
            raise RepositoryError(
                'Could not create %s: %s' % (padre, error)) from error
    try:
        _run_checked(comando, timeout=7200, cancel=cancel_event,
                     on_progress=on_progress)
    except RepositoryError:
        _discard_partial_output(salida, antes,
                                created_dir=padre if padre_nuevo else None)
        raise

    if not os.path.exists(salida):
        salida = _adopt_created_output(salida, destino, extension, antes,
                                       'Conversion')

    try:
        tamano = os.path.getsize(salida)
    except OSError:
        tamano = 0
    return ConvertResult(
        origin=objetivo.origin,
        path=salida,
        target_format=target_format,
        size_bytes=tamano,
        warnings=objetivo.warnings,
    )

