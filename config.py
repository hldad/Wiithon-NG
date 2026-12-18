#!/usr/bin/python3
# -*- coding: utf-8 -*-
# vim: set fileencoding=utf-8 :

'''On that file are the configurable parameters of the program.
Some variable names are generated from some os functions
'''

import logging
import os
import shutil
import sys

import util
from xdg_paths import (
    resolve_cache_dir, resolve_config_dir, resolve_data_dir,
    resolve_home_dir, resolve_runtime_dir, resolve_state_dir,
    resolve_xdg_dir,
)

try:
    if (os.environ['WIITHON_NG_DEBUG'] == 'True'):
        DEBUG = True
        SUPERDEBUG = True
    else:
        raise util.CauseException
except:
    DEBUG = False
    SUPERDEBUG = False

WIITHON_FILES = os.path.dirname(__file__)
WIITHON_FILES_RECURSOS = os.path.join(WIITHON_FILES, "recursos")
WIITHON_FILES_RECURSOS_GLADE = os.path.join(WIITHON_FILES_RECURSOS, "glade")
WIITHON_FILES_RECURSOS_IMAGENES = os.path.join(WIITHON_FILES_RECURSOS, "imagenes")
WIITHON_FILES_RECURSOS_IMAGENES_ACCESORIO = os.path.join(WIITHON_FILES_RECURSOS_IMAGENES, "accesorio")

WIITHON_DONATE_HTML = os.path.join(WIITHON_FILES_RECURSOS, "donate.html")

LOCALE = "/usr/share/locale/"
ICONO = os.path.join(WIITHON_FILES_RECURSOS, "icons", "wiithon-ng.png")
WBFS_APP = os.path.join(WIITHON_FILES, "wiithon_wrapper")
UNRAR_APP = os.path.join(WIITHON_FILES, "wiithon_unrar")
LOADING_APP = os.path.join(WIITHON_FILES, "legacy", "loading.py")

APP = "wiithon-ng"
try:
    VER, REV = util.getVersionRevision()
except:
    VER, REV = "?", "?"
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


def database_url():
    '''Build a SQLite URL without treating ?/# in a path as URL syntax.'''
    from sqlalchemy.engine import URL
    return URL.create('sqlite', database=HOME_WIITHON_BDD_BDD)

# Interruptor explicito de los efectos colaterales historicos del import:
#   - borrar los ficheros de versiones antiguas de la BDD
#   - crear el perfil del usuario
#   - copiar las caratulas/discos incluidos en el paquete
# La GUI GTK depende de ellos, asi que siguen activos por defecto.  El
# front-end PySide6 pone WIITHON_NG_CONFIG_AUTOINIT=0 y llama solo a
# crear_directorios() para no borrar datos ni copiar ficheros al importar.
AUTOINIT = os.environ.get('WIITHON_NG_CONFIG_AUTOINIT', '1').strip().lower() \
    not in ('0', 'false', 'no', 'off', '')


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
        util.try_mkdir(carpeta)


def migrar_bdd_antigua():
    '''Borra los ficheros de BDD de versiones antiguas.

    Es destructivo: solo se ejecuta desde inicializar_almacenamiento() (o desde
    el import cuando AUTOINIT esta activo).  Devuelve True si borro alguno.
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
            (os.path.join(WIITHON_FILES_RECURSOS, 'caratulas_fix'),
             HOME_WIITHON_CARATULAS),
            (os.path.join(WIITHON_FILES_RECURSOS, 'discos_fix'),
             HOME_WIITHON_DISCOS),
    ):
        if os.path.isdir(origen) and not any(
                f.lower().endswith('.png') for f in os.listdir(destino)):
            for fichero in os.listdir(origen):
                if fichero.lower().endswith('.png'):
                    shutil.copyfile(os.path.join(origen, fichero),
                                    os.path.join(destino, fichero))


def inicializar_almacenamiento(migrar_bdd=True, copiar_elementos=True):
    '''Prepara el perfil del usuario de forma explicita e idempotente.

    Los front-ends que no quieran efectos colaterales al importar config
    (p.ej. PySide6) deben llamar aqui con los pasos que acepten.
    '''
    crear_directorios()
    if migrar_bdd:
        migrar_bdd_antigua()
    if copiar_elementos:
        copiar_elementos_incluidos()


if AUTOINIT:
    try:
        inicializar_almacenamiento()
    except (AttributeError, OSError):
        pass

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
WBFS_FILE = os.path.join(WIITHON_FILES, "wiithon_wbfs_file")
WDF_TO_ISO = os.path.join(WIITHON_FILES, "wiithon_wdf2iso")
ISO_TO_WDF = os.path.join(WIITHON_FILES, "wiithon_iso2wdf")
WWT = os.path.join(WIITHON_FILES, "wiithon_wwt")

# Definido en libwbfs, longitud maxima de un titulo
TITULO_LONGITUD_MAX = 0x80

# Separador para la interactividad con wiithon_wrapper
# OJO, si se modifica hay que modificar los wiithon_autodetectar*.sh
SEPARADOR = ";@;"

# Maximos juegos que aparecerán en la lista de copia de disco duro completa
MAX_LISTA_COPIA_1on1 = 15

# CLI
# Lineas de pantallazo en consola
NUM_LINEAS_PAUSA = 21

# ALTO de las imagenes de los accesorios
SIZE_IMAGE_ACCESORIOS = 80

# URL BUGS
URL_BUGS = "https://bugs.launchpad.net/wiithon/+filebug"

# URL WIITDB
URL_WIITDB = "gametdb.com"

# LANGUAGE IF DONT AUTODETECT
LANGUAGE_WIITHON_DEFAULT = 'en'

# LANGUAGE FOR SEARCH
LANGUAGE_FOR_SEARCH = 'EN'

if DEBUG and SUPERDEBUG:
    logging.basicConfig()
    logging.getLogger('sqlalchemy.engine').setLevel(logging.INFO)
    logging.getLogger('sqlalchemy.orm.unitofwork').setLevel(logging.DEBUG)
