#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Stateful stand-in for ``wwt`` (and the ``wit`` add path).

The archive and clone-all tests need the helper to keep one library: adding an
image must make it appear in the next ``ls``, and cloning must move a game from
the source to the target.  This module writes a small Python helper that keeps
that state in a JSON file, plus helpers to seed and read it.

The helper understands the command line ``wiithon_ng.services.toolchain`` builds:

``-p DEVICE -H -l ls``           list the games of DEVICE
``-p DEVICE -H df``             used/free/total sizes
``-p DEVICE add IMAGE``         add one image (IDGAME read from the file)
``-p DEVICE extract ... -D DIR ID6=NAME``   write a WDF copy (clone step 1)
``-p DEVICE rm ID6``            remove a game
``-p DEVICE rename OLD=NEW``    rename the IDGAME
``-p DEVICE settitle ID6=T``    rename the title
``format DEVICE --force``       empty the library

Environment variables understood by the helper:

``FAKE_WBFS_STATE``       JSON file with ``{device: [game, ...]}``
``FAKE_WBFS_LOG``         file where every command line is appended
``FAKE_WBFS_FAIL``        comma separated IDGAMEs whose clone add exits with 19
``FAKE_WBFS_CLONE_SLEEP`` seconds to wait inside an extraction
``FAKE_WBFS_CLONE_PID``   file where the extraction writes its PID
'''

import json

STATE_ENV = 'FAKE_WBFS_STATE'
LOG_ENV = 'FAKE_WBFS_LOG'

SCRIPT = '''
import json
import os
import sys
import time

STATE = os.environ['FAKE_WBFS_STATE']


def load_state():
    if os.path.exists(STATE):
        with open(STATE) as fichero:
            return json.load(fichero)
    return {}


def save_state(estado):
    with open(STATE, 'w') as fichero:
        json.dump(estado, fichero)


def device_arg(args):
    return args[args.index('-p') + 1]


def param_id6(args):
    for arg in args:
        if '=' in arg and not arg.startswith('-'):
            return arg.split('=', 1)
    return ('', '')


def game_id(path):
    extension = path.rsplit('.', 1)[-1].lower()
    with open(path, 'rb') as fichero:
        if extension == 'wbfs':
            fichero.seek(0x200)
        elif extension == 'wdf':
            fichero.seek(0x38)
        return fichero.read(6).decode('ascii', 'replace')


args = sys.argv[1:]
estado = load_state()
device = device_arg(args) if '-p' in args else ''

if os.environ.get('FAKE_WBFS_LOG'):
    with open(os.environ['FAKE_WBFS_LOG'], 'a') as bitacora:
        bitacora.write(' '.join(args) + '\\n')

if 'ls' in args:
    for juego in estado.get(device, []):
        print('%s;@;%s;@;%s' % (juego['idgame'], juego['title'],
                                juego['size']))
elif 'df' in args:
    print('1.0G;@;8.0G;@;9.0G')
elif 'extract' in args:
    if '--wdf' not in args:
        print('only WDF extraction is emulated', flush=True)
        sys.exit(23)
    idgame, nombre = param_id6(args)
    destino = os.path.abspath(args[args.index('-D') + 1])
    pidfile = os.environ.get('FAKE_WBFS_CLONE_PID')
    if pidfile:
        with open(pidfile, 'w') as fichero:
            fichero.write(str(os.getpid()))
    print('10;@;0;@;0;@;0', flush=True)
    espera = float(os.environ.get('FAKE_WBFS_CLONE_SLEEP', '0') or 0)
    if espera:
        time.sleep(espera)
    juego = None
    for candidato in estado.get(device, []):
        if candidato['idgame'] == idgame:
            juego = candidato
    if juego is None:
        print('game %s is not in %s' % (idgame, device), flush=True)
        sys.exit(8)
    os.makedirs(destino, exist_ok=True)
    ruta = os.path.join(destino, nombre or ('%s.wdf' % idgame))
    os.makedirs(os.path.dirname(ruta) or destino, exist_ok=True)
    with open(ruta, 'wb') as fichero:
        fichero.write(b'\\0' * 0x38 + idgame.encode('ascii') + b'\\0' * 0x20)
    print('100;@;0;@;0;@;0', flush=True)
    print('FIN;@;0;@;0;@;0', flush=True)
elif 'add' in args:
    imagen = args[-1]
    idgame = game_id(imagen)
    if 'FAKE_WBFS_FAIL' in os.environ:
        fallos = [valor.strip()
                  for valor in os.environ['FAKE_WBFS_FAIL'].split(',')
                  if valor.strip()]
        if idgame in fallos:
            print('could not write disc %s: target is read-only' % idgame,
                  flush=True)
            sys.exit(19)
    juegos = estado.setdefault(device, [])
    if not any(otro['idgame'] == idgame for otro in juegos):
        juegos.append({'idgame': idgame, 'title': 'Added %s' % idgame,
                       'size': 1.0})
    save_state(estado)
elif 'rm' in args:
    idgame = [arg for arg in args if not arg.startswith('-')][-1]
    estado[device] = [juego for juego in estado.get(device, [])
                      if juego['idgame'] != idgame]
    save_state(estado)
elif 'rename' in args:
    viejo, nuevo = param_id6(args)
    for juego in estado.get(device, []):
        if juego['idgame'] == viejo:
            juego['idgame'] = nuevo
    save_state(estado)
elif 'settitle' in args:
    idgame, titulo = param_id6(args)
    for juego in estado.get(device, []):
        if juego['idgame'] == idgame:
            juego['title'] = titulo
    save_state(estado)
elif 'format' in args:
    estado[device] = []
    save_state(estado)
'''


def install(fake_tool, monkeypatch, state_path, games=None,
            name='wiithon_ng_wbfs_stub.py', wit=False):
    '''Install the helper as ``wwt`` (and optionally ``wit``) and seed it.

    Returns the helper path.  ``games`` maps device -> list of
    ``(idgame, title, size)`` tuples.
    '''
    ruta = fake_tool(SCRIPT, name=name)
    monkeypatch.setenv(STATE_ENV, str(state_path))
    monkeypatch.setenv('WIITHON_NG_WWT', ruta)
    if wit:
        monkeypatch.setenv('WIITHON_NG_WIT', ruta)
    seed(state_path, games or {})
    return ruta


def seed(state_path, games):
    '''Write ``{device: [game, ...]}``; each game is a 3-tuple.'''
    estado = {
        device: [{'idgame': idgame, 'title': title, 'size': size}
                 for idgame, title, size in juegos]
        for device, juegos in games.items()
    }
    with open(str(state_path), 'w') as fichero:
        json.dump(estado, fichero)
    return str(state_path)


def read(state_path):
    with open(str(state_path)) as fichero:
        return json.load(fichero)


def idgames(state_path, device):
    return [juego['idgame'] for juego in read(state_path).get(device, [])]
