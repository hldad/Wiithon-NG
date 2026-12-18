#!/usr/bin/python3
# -*- coding: utf-8 -*-
# vim: set fileencoding=utf-8 :

'''On that file are the configurable parameters of the program.
Some variable names are generated from some os functions
'''

import os
import sys
import shutil

import util
import logging

try:
    if (os.environ['WIITHON_DEBUG'] == 'True'):
        DEBUG = True
        SUPERDEBUG = True
    else:
        raise util.CauseException
except:
    DEBUG = False
    SUPERDEBUG = False

WIITHON_PATH = os.path.dirname(sys.argv[0])
WIITHON_FILES = os.path.dirname(__file__)
WIITHON_FILES_RECURSOS = os.path.join(WIITHON_FILES , "recursos")
WIITHON_FILES_RECURSOS_GLADE = os.path.join(WIITHON_FILES_RECURSOS , "glade")
WIITHON_FILES_RECURSOS_IMAGENES = os.path.join(WIITHON_FILES_RECURSOS , "imagenes")
WIITHON_FILES_RECURSOS_IMAGENES_ACCESORIO = os.path.join(WIITHON_FILES_RECURSOS_IMAGENES , "accesorio")

WIITHON_DONATE_HTML = os.path.join(WIITHON_FILES_RECURSOS, "donate.html")

LOCALE = "/usr/share/locale/"
ICONO = os.path.join(WIITHON_FILES_RECURSOS, "icons", "wiithon.png")
WBFS_APP = os.path.join(WIITHON_FILES , "wiithon_wrapper")
UNRAR_APP = os.path.join(WIITHON_FILES , "wiithon_unrar")
LOADING_APP = os.path.join(WIITHON_FILES , "loading.py")

APP = "wiithon"
try:
    VER, REV = util.getVersionRevision()
except:
    VER, REV = "?", "?"
VERS_BDD = [1,2,3,4,5,6,7] # last is active
HOME = os.environ['HOME']
HOME_WIITHON = os.path.join(HOME , '.%s' % APP)
HOME_WIITHON_BDD = os.path.join(HOME_WIITHON , 'bdd')
HOME_WIITHON_LOGS = os.path.join(HOME_WIITHON , 'logs')
HOME_WIITHON_LOGS_PROCESO = os.path.join(HOME_WIITHON_LOGS , "proceso.log")

# Las caratulas y discos se guardan en el perfil del usuario (no en
# /usr/share, que es de solo lectura).
HOME_WIITHON_CARATULAS = os.path.join(HOME_WIITHON , 'caratulas')
HOME_WIITHON_DISCOS = os.path.join(HOME_WIITHON , 'discos')
HOME_WIITHON_CARATULAS_3D = os.path.join(HOME_WIITHON_CARATULAS , '3d')
HOME_WIITHON_CARATULAS_TOTAL = os.path.join(HOME_WIITHON_CARATULAS , 'total')
HOME_WIITHON_DISCOS_CUSTOM = os.path.join(HOME_WIITHON_DISCOS , 'custom')

NEW_BDD_VERSION = False

HOME_WIITHON_BDD_BDD = os.path.join(
    HOME_WIITHON_BDD, '%s_db_ver-%d.db' % (APP, VERS_BDD[-1]))
URI_ENGINE = 'sqlite:///%s' % HOME_WIITHON_BDD_BDD

# Interruptor explicito de los efectos colaterales historicos del import:
#   - borrar los ficheros de versiones antiguas de la BDD
#   - crear el perfil del usuario
#   - copiar las caratulas/discos incluidos en el paquete
# La GUI GTK depende de ellos, asi que siguen activos por defecto.  El
# front-end PySide6 pone WIITHON_CONFIG_AUTOINIT=0 y llama solo a
# crear_directorios() para no borrar datos ni copiar ficheros al importar.
AUTOINIT = os.environ.get('WIITHON_CONFIG_AUTOINIT', '1').strip().lower() \
    not in ('0', 'false', 'no', 'off', '')


def crear_directorios():
    '''Crea el perfil del usuario sin tocar datos existentes.'''
    for carpeta in (
            HOME_WIITHON,
            HOME_WIITHON_BDD,
            HOME_WIITHON_LOGS,
            HOME_WIITHON_CARATULAS,
            HOME_WIITHON_DISCOS,
            HOME_WIITHON_CARATULAS_3D,
            HOME_WIITHON_CARATULAS_TOTAL,
            HOME_WIITHON_DISCOS_CUSTOM,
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
            (os.path.join(WIITHON_FILES_RECURSOS, 'caratulas_fix'), HOME_WIITHON_CARATULAS),
            (os.path.join(WIITHON_FILES_RECURSOS, 'discos_fix'), HOME_WIITHON_DISCOS),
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

DETECTOR_WBFS = os.path.join( WIITHON_FILES , "wiithon_autodetectar.sh" )
DETECTOR_WBFS_LECTOR = os.path.join( WIITHON_FILES , "wiithon_autodetectar_lector.sh" )
DETECTOR_WBFS_FAT32 = os.path.join( WIITHON_FILES , "wiithon_autodetectar_fat32.sh" )
WBFS_FILE = os.path.join( WIITHON_FILES , "wiithon_wbfs_file" )
WDF_TO_ISO = os.path.join( WIITHON_FILES , "wiithon_wdf2iso" )
ISO_TO_WDF = os.path.join( WIITHON_FILES , "wiithon_iso2wdf" )
WWT = os.path.join( WIITHON_FILES , "wiithon_wwt" )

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

#URL BUGS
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
