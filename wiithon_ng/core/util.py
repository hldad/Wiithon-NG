#!/usr/bin/python3
# -*- coding: utf-8 -*-
# vim: set fileencoding=utf-8 :

'''Shared helpers of the Wiithon-NG business layer.

Nothing here imports GTK: the PySide6 shell and the tests use these helpers on
a GTK-free host.  Function names and existing comments keep their historical
Spanish spelling on purpose; the docstrings describe the contract for the
newer callers.
'''

import fnmatch
import http.client
import os
import re
import struct
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from gettext import gettext as _

import sqlalchemy
from sqlalchemy import create_engine
from sqlalchemy.orm import scoped_session, sessionmaker
from sqlalchemy.pool import QueuePool

from . import config


BLACK_LIST = "/\"$|[]"
BLACK_LIST2 = "\";$\\"

DISC_ORIGINAL, DISC_CUSTOM = '0', '1'
COVER_NORMAL, COVER_3D, COVER_FULL = '0', '1', '2'


class NonRepeatList(list):
    '''List that silently ignores duplicate appends.'''

    def __init__(self, *args):
        list.__init__(self, *args)

    def append(self, element):
        if not self.count(element):
            list.append(self, element)

    def extend(self, iterable):
        for i in iterable:
            self.append(i)


def getExtension(fichero):
    '''Lowercase extension of *fichero*, or *fichero* itself without a dot.'''
    posPunto = fichero.rfind(".")
    if posPunto != -1:
        return fichero[posPunto+1:len(fichero)].lower()
    else:
        return fichero


# si es una ruta -> pasarla por os.path.basename
def getNombreFichero(fichero):
    '''File name without its extension (path is kept as given).'''
    posPunto = fichero.rfind(".")
    if posPunto != -1:
        return fichero[0:posPunto]
    else:
        return fichero


def getMagicISO(imagenISO, formato):
    '''IDGAME of an ISO/WBFS/WDF image, or None when it cannot be read.'''
    magic = ''
    if formato == 'iso':
        if os.path.exists(imagenISO):
            f = open(imagenISO , "r")
            magic = f.read(6)
            f.close()

    elif formato == 'wbfs':
        comando = 'hexdump "%s" -s 0x200 -n 6 -e \'6/1 "%%_u"\'' % imagenISO
        magic = getSTDOUT(comando)

    elif formato == 'wdf':
        comando = 'hexdump "%s" -s 0x38 -n 6 -e \'6/1 "%%_u"\'' % imagenISO
        magic = getSTDOUT(comando)

    if len(magic) == 6 and re.match("[A-Z0-9]{6}",magic):
        return magic
    else:
        return None


def tieneCaracteresRaros(cadena , listaNegra = BLACK_LIST):
    '''True when *cadena* contains any character of *listaNegra*.'''
    for i in range(len(cadena)):
        for j in range(len(listaNegra)):
            if (cadena[i]==listaNegra[j]):
                return True
    return False


def quitarCaracteresRaros(cadena, listaNegra = BLACK_LIST):
    '''Remove every character of *listaNegra* from *cadena*.'''
    for i in range(len(listaNegra)):
        cadena = cadena.replace(listaNegra[i],'')
    return cadena


def getSTDOUT_iterador(comando):
    '''Run *comando* through the shell, returning its output lines.'''
    p = subprocess.Popen(comando , shell=True , stdout=subprocess.PIPE , stderr=subprocess.STDOUT,
                         universal_newlines=True, errors='replace')
    out = p.stdout.readlines()
    return out


def getSTDOUT_NOERROR_iterador(comando):
    '''Run *comando* through the shell, discarding its stderr.'''
    p = subprocess.Popen(comando , shell=True , stdout=subprocess.PIPE , stderr=subprocess.DEVNULL,
                         universal_newlines=True, errors='replace')
    out = p.stdout.readlines()
    return out


def getSTDOUT(comando , mostrarError = False):
    '''Run *comando* and return its output joined into one line.'''
    if mostrarError:
        out = getSTDOUT_iterador(comando)
    else:
        out = getSTDOUT_NOERROR_iterador(comando)
    salida = ""
    for linea in out:
        salida = salida + linea.strip()
    return salida


def try_mkdir(carpeta):
    '''Create *carpeta* and missing parents when it does not exist yet.'''
    os.makedirs(carpeta, exist_ok=True)

# Devuelve una lista de directorios del directorio "path"
# http://newspiritcompany.infogami.com/recursive_glob_py
def glob_get_dirs(path):
    d = []
    try:
        for i in os.listdir(path):
            if os.path.isdir(path+i):
                d.append(os.path.basename(i))

    except NameError as ne:
        print("NameError thrown=", ne)
    except:
        pass
    return d

# Devuelve la lista de resultados que cumplen la Exp.Reg.
# Recorre a partir de "path" y recursivamente.
def rec_glob(path , mask):
    l = []

    if path[-1] != '/':
        path = path + '/'

    for i in glob_get_dirs(path):
        res = rec_glob(path + i, mask)
        l = l + res

    try:
        for i in os.listdir(path):
            ii = i
            i = path + i
            if os.path.isfile(i):
                if fnmatch.fnmatch( ii.lower() , mask.lower() ):
                    l.append(i)
    except NameError as ne:
        print("NameError=", ne)
    except:
        pass
    return l


class ErrorDescargando(Exception):
    '''Raised when a download fails.'''


class YaEstaDescargado(Exception):
    '''Raised when the requested file is already in the cache.'''


def descargar(url, destino):
    '''Download *url* into *destino* with wget, raising ErrorDescargando.'''
    if not call_out_null("wget %s -O %s" % (url, destino)):
        raise ErrorDescargando

def descargarImagen(url, destino, type = "image/png"):
    try:
        dominio, ruta_imagen = getDominioYRuta(url)

        conn = http.client.HTTPConnection(dominio)

        VER, REV = getVersionRevision()
        useragent = "wiithon-ng %s r%s" % (VER, REV)

        params = None
        headers =   {
                        "Host": dominio,
                        "User-Agent": useragent,
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Accept-Encoding": "gzip,deflate",
                        "Accept-Charset": "ISO-8859-1,utf-8;q=0.7,*;q=0.7",
                    }

        conn.request ("GET", '/%s' % (ruta_imagen), params, headers)

        r = conn.getresponse()

        ###  BUSCAR MIME PNG ###
        content_type = r.getheader('content-type') or ""
        encontrado = content_type.split(';')[0].strip() == type
        ### /BUSCAR MIME PNG ###

        if encontrado and r.status == 200 and r.reason == "OK":
            fichero = open( destino, "wb" )
            fichero.write(r.read())
            fichero.close()

            conn.close()
        else:
            conn.close()
            raise ErrorDescargando
    except:
        raise ErrorDescargando

def getDominioYRuta(url, protocolo = 'http://'):
    pos = url.find(protocolo)
    if(pos != -1):
        url = url[len(protocolo):]
    pos = url.find("/")
    if(pos != -1):
        return url[:pos], url[pos+1:]
    else:
        return url , ""

# Identifies APNGs
# Written by Foone/Popcorn Mariachi#!9i78bPeIxI
# This code is in the public domain
# identify_png returns:
# '?'   for non-png or corrupt PNG
# 'png'  for a standard png
# 'apng' for an APNG
# takes one argument, a file handle. When the function reutrns it'll be positioned at the start of the file
# usage:
#  fop=open('tempfile.dat','rb')
#  type=identify_png(fop)
PNG_SIGNATURE=b'\x89\x50\x4e\x47\x0d\x0a\x1a\x0a'


def esPNG(ruta):
    '''True when *ruta* starts with a PNG/APNG signature.'''
    if os.path.exists(ruta):
        f = open(ruta, "rb")
        data=f.read(8)
        if data!=PNG_SIGNATURE:
            return False # not a PNG/APNG
        try:
            while True:
                buffer=f.read(8)
                if len(buffer)!=8:
                    return False # Early EOF
                length,type=struct.unpack('!L4s',buffer)
                if type in (b'IDAT',b'IEND'):
                    # acTL must come before IDAT, so if we see an IDAT this is plain PNG
                    # IEND is end of file.
                    return True
                if type==b'acTL':
                    return True
                f.seek(length+4,1) # +4 because of the CRC (not checked)
        finally:
            f.close()
    else:
        return False


def decode(s, code = 'utf-8'):
    '''Decode bytes with *code*, falling back to the legacy 8-bit codepages.'''
    if isinstance(s, str):
        return s
    try:
        return s.decode(code)
    except UnicodeDecodeError:
        for codificacion in ('ASCII', 'ISO-8859-1', 'ISO-8859-15'):
            try:
                return s.decode(codificacion)
            except UnicodeDecodeError:
                continue
        return s.decode(code, 'replace')


class StorageNotInitialized(RuntimeError):
    '''A database operation was used before ``repository.initialize()``.'''


class CauseException(Exception):
    '''Raised to signal a condition handled by a caller's broad except.'''


# lanzado por particion
class SintaxisInvalida(Exception):
    '''A partition/game record does not have the expected fields.'''


def getBDD(database_path=None):
    '''Create a SQLite engine without creating directories or opening it.

    Callers normally use ``repository.initialize()`` rather than constructing
    another engine.  ``database_path`` accepts a filesystem path; an existing
    SQLAlchemy URL object is also accepted for advanced embedding.
    '''
    if database_path is not None and not isinstance(database_path, str):
        url = database_path
    else:
        url = config.database_url(database_path)
    url = url.update_query_dict({'check_same_thread': 'False'})
    return create_engine(url, poolclass=QueuePool, pool_size=20)


def crearBDD(metadatos, db=None):
    '''Create every table of *metadatos* on *db* or the configured engine.'''
    if db is None:
        from . import wiitdb_schema
        db = wiitdb_schema.require_engine()
    metadatos.create_all(db)


def borrarBDD(metadatos, db=None):
    '''Drop every table of *metadatos* on *db* or the configured engine.'''
    if db is None:
        from . import wiitdb_schema
        db = wiitdb_schema.require_engine()
    metadatos.drop_all(db)


def getSesionBDD(db):
    '''Return one scoped session bound to *db* (thread-safe).'''
    marker = sessionmaker(bind=db, autoflush=True)
    Session = scoped_session(marker)
    session = Session()
    return session


def sql_text(string):
    '''Wrap *string* in the SQLAlchemy text construct.'''
    return sqlalchemy.text(string)


def call_out_file(comando):
    '''Run *comando*, appending its output to the process log.'''
    if config.DEBUG:
        print(comando)
    try:
        salida = subprocess.call( comando , shell=True , stderr=subprocess.STDOUT , stdout=open(config.HOME_WIITHON_LOGS_PROCESO , "w") )
        return salida == 0
    except KeyboardInterrupt:
        return False
    except TypeError:
        return False


def call_out_null(comando):
    '''Run *comando*, discarding its output.'''
    if config.DEBUG:
        print(comando)
    try:
        salida = subprocess.call( comando , shell=True , stderr=subprocess.STDOUT , stdout=open("/dev/null" , "w") )
        return salida == 0
    except KeyboardInterrupt:
        return False
    except TypeError:
        return False


def call_out_screen(comando):
    '''Run *comando*, letting it write to the current terminal.'''
    if config.DEBUG:
        print(comando)
    try:
        salida = subprocess.call( comando , shell=True , stderr=subprocess.STDOUT)
        return salida == 0
    except KeyboardInterrupt:
        return False
    except TypeError:
        return False


def descomprimirZIP(file_in, file_out):
    '''Extract the first (or matching) member of *file_in* into *file_out*.'''
    try:
        import zipfile
        import shutil
        directorio = os.path.dirname(os.path.abspath(file_out))
        with zipfile.ZipFile(file_in) as zip:
            nombres = zip.namelist()
            miembro = os.path.basename(file_out)
            if miembro not in nombres:
                miembro = nombres[0] if nombres else ''
            if miembro:
                zip.extract(miembro, directorio)
                extraido = os.path.join(directorio, miembro)
                if os.path.abspath(extraido) != os.path.abspath(file_out):
                    shutil.move(extraido, file_out)
                return
    except:
        pass
    # alternativa: usar el descompresor del sistema
    comando = 'unzip -o "%s" -d "%s"' % (file_in, os.path.dirname(os.path.abspath(file_out)))
    call_out_null(comando)


def parsear_a_XML(texto):
    '''Escape the XML metacharacters of *texto*.'''
    texto = texto.replace("&" , "&amp;")
    texto = texto.replace(">" , "&gt;")
    texto = texto.replace("<" , "&lt;")
    texto = texto.replace("\'" , "&apos;")
    return texto


# as "urllib.quote()"
def encode_strange_characters_url(texto):
    '''Percent-encode the characters the old wiiboxart URLs needed escaped.'''
    texto = strip_multiples_spaces(texto)
    texto = texto.replace("&" , "%26")
    texto = texto.replace("/" , "%2F")
    texto = texto.replace("á" , "%E1")
    texto = texto.replace("é" , "%E9")
    texto = texto.replace("í" , "%ED")
    texto = texto.replace("ó" , "%F3")
    texto = texto.replace("ú" , "%FA")
    texto = texto.replace("ñ" , "%F1")
    texto = texto.replace("€" , "%80")
    texto = texto.replace(" " , "%20")
    texto = texto.replace(":" , "%3A")
    return texto


def strip_multiples_spaces(texto):
    '''Collapse every run of whitespace into a single space.'''
    return " ".join(texto.split())


def get_lang_default(APP_LANGUAGE_LISTA):
    '''Language code of $LANG when the GUI offers it, else the default.'''
    try:
        LANG = os.environ['LANG'].split('_')[0]
        encontrado = False
        i = 0
        while not encontrado and i<len(APP_LANGUAGE_LISTA):
            value = APP_LANGUAGE_LISTA[i][0]
            encontrado = value.lower() == LANG
            i += 1

        if not encontrado:
            return config.LANGUAGE_WIITHON_DEFAULT
        else:
            return LANG
    except:
        return config.LANGUAGE_WIITHON_DEFAULT


def remove_last_separator(text):
    '''Strip a trailing ", " and ": " from *text*.'''
    text=text.rstrip(', ')
    return text.rstrip(': ')


def get_index_by_code(lista, code):
    '''Index of *code* in a ``[(code, language)]`` list, -1 when missing.'''
    i = 0
    for c, language in lista:
        if c == code:
            return i
        else:
            i += 1
    return -1


def get_code_by_index(lista, index):
    '''Code at *index* in a ``[(code, language)]`` list, None when missing.'''
    i = 0
    for code, language in lista:
        if i == index:
            return code
        else:
            i += 1
    return None


# True ---> space OK
# False --> full disk
def space_for_dvd_iso_wii(path):
    '''True when *path* has room for a 4.4 GB Wii ISO extraction.'''
    # check for 4.4 GB of free space before to extract ISO
    fs = os.statvfs(path)
    return ((fs.f_frsize * fs.f_bavail / 1024) >= 4693504)


def esImagen(fichero):
    '''True for the image extensions accepted as cover/disc art.'''
    return  (getExtension(fichero)=="png") or (getExtension(fichero)=="jpg") or (getExtension(fichero)=="gif") or (getExtension(fichero)=="jpeg")


## check user group and permissions
def check_gids():
    '''True when the user belongs to the ``disk`` group.'''
    try:
        group = 0
        file=open("/etc/group","r")
        for line in file:
            if line.startswith("disk:"):
                group = int(line.split(":")[2])
                break
        file.close()
        return group in os.getgroups()
    except:
        return False


def getVersionRevision():
    '''Installed distribution version, or source ``(VERSION, REVISION)``.'''
    from .paths import get_version_revision
    return get_version_revision(config.WIITHON_FILES)


class SesionWiiTDB:
    '''Legacy GameTDB login session used by the GTK front-end.'''

    def __init__(self):
        self.dominio = config.URL_WIITDB
        self.connected = False
        self.PHPSESSID = None
        self.timeout = 0

    def conectar_wiitdb(self, user, password):
        '''Log in and remember the PHPSESSID cookie.'''
        if config.DEBUG:
            print("conectar_wiitdb")

        if not self.connected:

            conn = http.client.HTTPConnection(self.dominio)

            data = {    'authid': user,
                        'authpw': password}

            params = urllib.parse.urlencode(data).encode('utf-8')

            headers = {
                        "Host": self.dominio,
                        "User-Agent": "Mozilla/5.0 (X11; U; Linux i686; en-US; rv:1.9.1.5) Gecko/20091109 Ubuntu/9.10 (karmic) Firefox/3.5.5",
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Accept-Language": "es-es,es;q=0.8,en-us;q=0.5,en;q=0.3",
                        "Accept-Encoding": "gzip,deflate",
                        "Accept-Charset": "ISO-8859-1,utf-8;q=0.7,*;q=0.7",
                        "Keep-Alive": "300",
                        "Connection": "keep-alive",
                        "Referer": "http://%s/Login/Signup?action=login" % (self.dominio),
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Content-Length": "%d" % len(params)
                        }

            conn.request ("POST", '/Login/Signup?action=login', params, headers)
            r = conn.getresponse()

            ###  BUSCAR PHPSESSID ###
            cookie = r.getheader('set-cookie')
            encontrado = cookie is not None
            ### /BUSCAR MIME PNG ###

            conn.close()

            self.connected = encontrado
            if self.connected:
                s = cookie
                self.PHPSESSID = s[s.find("=")+1:s.find(";")]
                self.timeout = time.time()

    def desconectar_wiitdb(self):
        '''Log out and forget the session cookie.'''
        if config.DEBUG:
            print("desconectar_wiitdb")

        if self.connected:

            conn = http.client.HTTPConnection(self.dominio)

            params = None
            headers = {
                            "Host": self.dominio,
                            "User-Agent": "Mozilla/5.0 (X11; U; Linux i686; en-US; rv:1.9.1.5) Gecko/20091109 Ubuntu/9.10 (karmic) Firefox/3.5.5",
                            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                            "Accept-Language": "es-es,es;q=0.8,en-us;q=0.5,en;q=0.3",
                            "Accept-Encoding": "gzip,deflate",
                            "Accept-Charset": "ISO-8859-1,utf-8;q=0.7,*;q=0.7",
                            "Keep-Alive": "300",
                            "Connection": "keep-alive",
                            "Referer": "http://%s/" % self.dominio,
                            "Cookie": "PHPSESSID=%s" % self.PHPSESSID
                        }
            conn.request ("GET", 'Login/Signup?action=logout', params, headers)
            conn.getresponse()
            conn.close()
            self.connected = False
            self.PHPSESSID = None
            self.timeout = 0

    def connect_if_need_it(self, user, password):
        '''Reconnect at most three times when the session expired.'''
        tries = 3
        minutes_timeout = 15
        i = 0
        while i<tries and not self.connected and (time.time()-self.timeout) > (minutes_timeout*60):
            self.desconectar_wiitdb()
            self.conectar_wiitdb(user, password)
            i += 1
            if i > 1:
                time.sleep(2)

    def get_url_editar_juego(self, IDGAME):
        '''GameTDB edit URL for *IDGAME*, None when not logged in.'''
        if config.DEBUG:
            print("editar_juego")

        if self.connected:
            return "http://%s/Game/%s?action=edit&PHPSESSID=%s" % (self.dominio, IDGAME, self.PHPSESSID)
        else:
            return None


def get_title_for_search(juego):
    '''Title of *juego* in the search language, URL-encoded for wiiboxart.'''
    # valor inicial
    title = juego.title
    encontrado = False

    juego_wiitdb = juego.getJuegoWIITDB()
    if juego_wiitdb is not None:
        i = 0
        while not encontrado and i<len(juego_wiitdb.descripciones):
            descripcion = juego_wiitdb.descripciones[i]
            encontrado = descripcion.lang == config.LANGUAGE_FOR_SEARCH
            i += 1

        if encontrado:
            title = descripcion.title

    title = encode_strange_characters_url(title)

    return title


# FIXME: temporal solution
def get_subinterval_type_disc_art(type_disc_art):
    '''Offset of the custom/original disc art inside the legacy sprite.'''
    if DISC_CUSTOM == type_disc_art:
        return 16
    else: # elif DISC_ORIGINAL == type_disc_art
        return 0


# FIXME: temporal solution
def get_subinterval_type_cover(type_cover):
    '''Offset of the 3D/full cover inside the legacy sprite.'''
    if COVER_3D == type_cover:
        return 16
    elif COVER_FULL == type_cover:
        return 34
    else: # elif COVER_NORMAL == type_cover
        return 0


def remove_multipart_rar(archivoRAR):
    '''Delete a ``.rar`` and the ``.r00``..``.r99`` volumes next to it.'''
    if getExtension(archivoRAR) == 'rar':
        i = 0
        stop = False
        while not stop and i<100: # r00 to r99
            borrar = "%s.r%.2d" % (getNombreFichero(archivoRAR) , i)
            if os.path.exists(borrar):
                os.remove(borrar)
                if config.DEBUG:
                    print("borrar %s" % borrar)
            else:
                stop = True
            i += 1
        if os.path.exists(archivoRAR):
            os.remove(archivoRAR)
            if config.DEBUG:
                print("borrar %s" % archivoRAR)

def notifyDBUS(titulo, texto, segs):
    '''Legacy desktop notification.

    Disabled on purpose: pydbus is incompatible with the gobject2 stack the GTK
    front-end uses, so the call is a no-op that keeps the old signature.
    '''


def getNombreTipoCaratula(tipo_caratula):
    '''Translated name of a cover type.'''
    if tipo_caratula == COVER_3D:
        return _("3D cover")
    if tipo_caratula == COVER_FULL:
        return _("Full cover")
    else: # if tipo_caratula == COVER_NORMAL:
        return _("Normal cover")


def getNombreTipoDisco(tipo_disc_art):
    '''Translated name of a disc-art type.'''
    if tipo_disc_art == DISC_CUSTOM:
        return _("Custom disc")
    else: # if tipo_disc_art == DISC_ORIGINAL:
        return _("Original disc")

