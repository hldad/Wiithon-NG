#!/usr/bin/python3
# -*- coding: utf-8 -*-
# vim: set fileencoding=utf-8 :

'''On that file are the configurable parameters of the program.
Some variable names are generated from some os functions
'''

import os
import shutil

from .paths import get_version_revision, resolve_resource_root
from .xdg_paths import (
    resolve_cache_dir, resolve_config_dir, resolve_data_dir,
    resolve_home_dir, resolve_runtime_dir, resolve_state_dir,
    resolve_xdg_dir,
)

DEBUG = os.environ.get('WIITHON_NG_DEBUG') == 'True'
SUPERDEBUG = DEBUG


WIITHON_FILES = resolve_resource_root()
WIITHON_FILES_RESOURCES = os.path.join(WIITHON_FILES, "resources")
WIITHON_FILES_RESOURCES_IMAGENES = os.path.join(
    WIITHON_FILES_RESOURCES, "imagenes")

ICONO = os.path.join(WIITHON_FILES_RESOURCES, "icons", "wiithon-ng.png")

APP = "wiithon-ng"
VER, REV = get_version_revision(WIITHON_FILES)
VERS_BDD = [1, 2, 3, 4, 5, 6, 7]  # last is active


HOME = resolve_home_dir()
CONFIG_DIR = HOME_WIITHON_CONFIG = resolve_config_dir()
DATA_DIR = HOME_WIITHON_DATA = resolve_data_dir()
CACHE_DIR = HOME_WIITHON_CACHE = resolve_cache_dir()
STATE_DIR = HOME_WIITHON_STATE = resolve_state_dir()
RUNTIME_DIR = HOME_WIITHON_RUNTIME = resolve_runtime_dir()

# BACKCOMPAT: HOME_WIITHON used to be the single profile root.  Existing
# callers that display or operate on the library now mean the data directory.
HOME_WIITHON = DATA_DIR
HOME_WIITHON_BDD = os.path.join(DATA_DIR, 'bdd')
HOME_WIITHON_LOGS = os.path.join(STATE_DIR, 'logs')
HOME_WIITHON_LOGS_PROCESO = os.path.join(HOME_WIITHON_LOGS, "proceso.log")

# Las caratulas y discos son imagenes recuperables y por eso viven en la cache
# del usuario (no en /usr/share, que es de solo lectura).
HOME_WIITHON_CARATULAS = os.path.join(CACHE_DIR, 'caratulas')
HOME_WIITHON_DISCOS = os.path.join(CACHE_DIR, 'discos')
HOME_WIITHON_CARATULAS_3D = os.path.join(HOME_WIITHON_CARATULAS, '3d')
HOME_WIITHON_CARATULAS_TOTAL = os.path.join(HOME_WIITHON_CARATULAS, 'total')
HOME_WIITHON_DISCOS_CUSTOM = os.path.join(HOME_WIITHON_DISCOS, 'custom')
HOME_WIITHON_COVER_CACHE = os.path.join(CACHE_DIR, 'covers')
HOME_WIITHON_LOCKS = RUNTIME_DIR

NEW_BDD_VERSION = False

HOME_WIITHON_BDD_BDD = os.path.join(
    HOME_WIITHON_BDD, '%s_db_ver-%d.db' % (APP, VERS_BDD[-1]))
URI_ENGINE = 'sqlite:///%s' % HOME_WIITHON_BDD_BDD


def database_url(path=None):
    '''Build a SQLite URL without treating ?/# in a path as URL syntax.'''
    from sqlalchemy.engine import URL
    return URL.create('sqlite', database=path or HOME_WIITHON_BDD_BDD)


def configure_paths(paths):
    """Rebind derived profile constants after an explicit library configure.

    ``paths`` is either a root directory containing ``config``, ``data``,
    ``cache``, ``state`` and ``runtime`` children, or a mapping with those keys
    pointing at the actual application directories.  Missing mapping entries
    keep their current value except ``runtime``, which defaults to
    ``<cache>/runtime``.  This function performs no filesystem writes.
    """
    global CONFIG_DIR, DATA_DIR, CACHE_DIR, STATE_DIR, RUNTIME_DIR
    global HOME_WIITHON_CONFIG, HOME_WIITHON_DATA, HOME_WIITHON_CACHE
    global HOME_WIITHON_STATE, HOME_WIITHON_RUNTIME, HOME_WIITHON
    global HOME_WIITHON_BDD, HOME_WIITHON_LOGS, HOME_WIITHON_LOGS_PROCESO
    global HOME_WIITHON_CARATULAS, HOME_WIITHON_DISCOS
    global HOME_WIITHON_CARATULAS_3D, HOME_WIITHON_CARATULAS_TOTAL
    global HOME_WIITHON_DISCOS_CUSTOM, HOME_WIITHON_COVER_CACHE
    global HOME_WIITHON_LOCKS, HOME_WIITHON_BDD_BDD, URI_ENGINE

    if isinstance(paths, (str, os.PathLike)):
        root = os.path.abspath(os.path.expanduser(os.fspath(paths)))
        values = {name: os.path.join(root, name)
                  for name in ('config', 'data', 'cache', 'state', 'runtime')}
    elif isinstance(paths, dict):
        values = dict(paths)
    else:
        raise TypeError('paths must be a directory or a mapping')

    def selected(name, current):
        value = values.get(name)
        if value is None or value == '':
            return current
        return os.path.abspath(os.path.expanduser(os.fspath(value)))

    CONFIG_DIR = HOME_WIITHON_CONFIG = selected('config', CONFIG_DIR)
    DATA_DIR = HOME_WIITHON_DATA = selected('data', DATA_DIR)
    CACHE_DIR = HOME_WIITHON_CACHE = selected('cache', CACHE_DIR)
    STATE_DIR = HOME_WIITHON_STATE = selected('state', STATE_DIR)
    default_runtime = os.path.join(CACHE_DIR, 'runtime')
    RUNTIME_DIR = HOME_WIITHON_RUNTIME = selected('runtime', default_runtime)

    HOME_WIITHON = DATA_DIR
    HOME_WIITHON_BDD = os.path.join(DATA_DIR, 'bdd')
    HOME_WIITHON_LOGS = os.path.join(STATE_DIR, 'logs')
    HOME_WIITHON_LOGS_PROCESO = os.path.join(HOME_WIITHON_LOGS, 'proceso.log')
    HOME_WIITHON_CARATULAS = os.path.join(CACHE_DIR, 'caratulas')
    HOME_WIITHON_DISCOS = os.path.join(CACHE_DIR, 'discos')
    HOME_WIITHON_CARATULAS_3D = os.path.join(HOME_WIITHON_CARATULAS, '3d')
    HOME_WIITHON_CARATULAS_TOTAL = os.path.join(HOME_WIITHON_CARATULAS, 'total')
    HOME_WIITHON_DISCOS_CUSTOM = os.path.join(HOME_WIITHON_DISCOS, 'custom')
    HOME_WIITHON_COVER_CACHE = os.path.join(CACHE_DIR, 'covers')
    HOME_WIITHON_LOCKS = RUNTIME_DIR
    HOME_WIITHON_BDD_BDD = os.path.join(
        HOME_WIITHON_BDD, '%s_db_ver-%d.db' % (APP, VERS_BDD[-1]))
    URI_ENGINE = 'sqlite:///%s' % HOME_WIITHON_BDD_BDD

    return {
        'config': CONFIG_DIR, 'data': DATA_DIR, 'cache': CACHE_DIR,
        'state': STATE_DIR, 'runtime': RUNTIME_DIR,
    }


_PATH_STATE_NAMES = (
    'CONFIG_DIR', 'DATA_DIR', 'CACHE_DIR', 'STATE_DIR', 'RUNTIME_DIR',
    'HOME_WIITHON_CONFIG', 'HOME_WIITHON_DATA', 'HOME_WIITHON_CACHE',
    'HOME_WIITHON_STATE', 'HOME_WIITHON_RUNTIME', 'HOME_WIITHON',
    'HOME_WIITHON_BDD', 'HOME_WIITHON_LOGS', 'HOME_WIITHON_LOGS_PROCESO',
    'HOME_WIITHON_CARATULAS', 'HOME_WIITHON_DISCOS',
    'HOME_WIITHON_CARATULAS_3D', 'HOME_WIITHON_CARATULAS_TOTAL',
    'HOME_WIITHON_DISCOS_CUSTOM', 'HOME_WIITHON_COVER_CACHE',
    'HOME_WIITHON_LOCKS', 'HOME_WIITHON_BDD_BDD', 'URI_ENGINE',
)


def snapshot_paths():
    """Return an opaque snapshot of derived path globals (for rollback/tests)."""
    return {name: globals()[name] for name in _PATH_STATE_NAMES}


def restore_paths(snapshot):
    """Restore globals from :func:`snapshot_paths` without filesystem I/O."""
    for name in _PATH_STATE_NAMES:
        if name in snapshot:
            globals()[name] = snapshot[name]


# Deprecated compatibility flag.  Importing config never initialises storage;
# applications must call ``repository.initialize()`` (or the older explicit
# ``inicializar_almacenamiento``) themselves.  The environment variable is no
# longer read.
AUTOINIT = False


def crear_directorios():
    '''Crea el perfil del usuario sin tocar datos existentes.'''
    for carpeta in (
            CONFIG_DIR,
            DATA_DIR,
            CACHE_DIR,
            STATE_DIR,
            RUNTIME_DIR,
            HOME_WIITHON_BDD,
            HOME_WIITHON_LOGS,
            HOME_WIITHON_CARATULAS,
            HOME_WIITHON_DISCOS,
            HOME_WIITHON_CARATULAS_3D,
            HOME_WIITHON_CARATULAS_TOTAL,
            HOME_WIITHON_DISCOS_CUSTOM,
            HOME_WIITHON_COVER_CACHE,
    ):
        os.makedirs(carpeta, exist_ok=True)


def migrar_bdd_antigua():
    '''Borra los ficheros de BDD de versiones antiguas.

    .. deprecated:: 0.12.0
       This destructive helper is not called by import or by
       ``repository.initialize()``.  Call it only after an explicit user or
       maintainer decision to delete the old database files.
    '''
    global NEW_BDD_VERSION

    borrado = False
    for ver in VERS_BDD[:-1]:
        ruta = os.path.join(HOME_WIITHON_BDD, '%s_db_ver-%d.db' % (APP, ver))
        if os.path.exists(ruta):
            os.remove(ruta)
            borrado = True
    if borrado:
        NEW_BDD_VERSION = True
    return borrado


def copiar_elementos_incluidos():
    '''Copia las caratulas y discos que vienen con el paquete la primera vez.'''
    for origen, destino in (
            (os.path.join(WIITHON_FILES_RESOURCES, 'caratulas_fix'),
             HOME_WIITHON_CARATULAS),
            (os.path.join(WIITHON_FILES_RESOURCES, 'discos_fix'),
             HOME_WIITHON_DISCOS),
    ):
        if os.path.isdir(origen) and not any(
                f.lower().endswith('.png') for f in os.listdir(destino)):
            for fichero in os.listdir(origen):
                if fichero.lower().endswith('.png'):
                    shutil.copyfile(os.path.join(origen, fichero),
                                    os.path.join(destino, fichero))


def inicializar_almacenamiento(migrar_bdd=False, copiar_elementos=False):
    '''Prepare the user profile only when explicitly called.

    The defaults are non-destructive and do not copy bundled assets.
    ``migrar_bdd=True`` retains the historical deletion of older database
    files and therefore requires an explicit data-safety decision.
    '''
    crear_directorios()
    if migrar_bdd:
        migrar_bdd_antigua()
    if copiar_elementos:
        copiar_elementos_incluidos()

# Los scripts de deteccion/depuracion viven en scripts/ desde 0.4.  El orden de
# resolucion es: WIITHON_NG_SCRIPTS_DIR (empaquetados alternativos) ->
# <raiz>/scripts -> <raiz> (arbol sin reempaquetar).
SCRIPTS_DIR = os.environ.get('WIITHON_NG_SCRIPTS_DIR', '').strip()
if not SCRIPTS_DIR:
    SCRIPTS_DIR = os.path.join(WIITHON_FILES, "scripts")
    if not os.path.isdir(SCRIPTS_DIR):
        SCRIPTS_DIR = WIITHON_FILES

DETECTOR_WBFS = os.path.join(SCRIPTS_DIR, "wiithon_autodetectar.sh")
DETECTOR_WBFS_LECTOR = os.path.join(SCRIPTS_DIR, "wiithon_autodetectar_lector.sh")
DETECTOR_WBFS_FAT32 = os.path.join(SCRIPTS_DIR, "wiithon_autodetectar_fat32.sh")

# Definido en libwbfs, longitud maxima de un titulo
TITULO_LONGITUD_MAX = 0x80

# Separador de los registros de los scripts de deteccion
# OJO, si se modifica hay que modificar los wiithon_autodetectar*.sh
SEPARADOR = ";@;"

# URL BUGS
URL_BUGS = "https://bugs.launchpad.net/wiithon/+filebug"

# URL WIITDB
URL_WIITDB = "gametdb.com"

# LANGUAGE IF DONT AUTODETECT
LANGUAGE_WIITHON_DEFAULT = 'en'

# LANGUAGE FOR SEARCH
LANGUAGE_FOR_SEARCH = 'EN'

# DEBUG only affects explicit command output in legacy helpers.  Importing the
# library must not install logging handlers or change SQLAlchemy logger levels.
