#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Stateful stand-in for the bundled WBFS helpers.

The archive and clone-all tests need the wrapper, ``wbfs_file`` and ``wwt`` to
share one library: adding an image must make it appear in the next ``ls``, and
cloning must move a game from the source to the target.  This module writes a
small Python helper that keeps that state in a JSON file, plus helpers to seed
and read it.

Environment variables understood by the helper:

``FAKE_WBFS_STATE``       JSON file with ``{device: [game, ...]}``
``FAKE_WBFS_FAIL``        comma separated IDGAMEs whose clone exits with 2
``FAKE_WBFS_CLONE_SLEEP`` seconds to wait inside a clone (cancellation tests)
``FAKE_WBFS_CLONE_PID``   file where the clone writes its PID
'''

import json

STATE_ENV = 'FAKE_WBFS_STATE'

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

if 'ls' in args:
    for juego in estado.get(device_arg(args), []):
        print('%s;@;%s;@;%s' % (juego['idgame'], juego['title'],
                                juego['size']))
elif 'df' in args:
    print('1.0G;@;8.0G;@;9.0G')
elif 'clonar' in args:
    indice = args.index('clonar')
    idgame, destino = args[indice + 1], args[indice + 2]
    origen = device_arg(args)
    pidfile = os.environ.get('FAKE_WBFS_CLONE_PID')
    if pidfile:
        with open(pidfile, 'w') as fichero:
            fichero.write(str(os.getpid()))
    print('10;@;0;@;0;@;0', flush=True)
    espera = float(os.environ.get('FAKE_WBFS_CLONE_SLEEP', '0') or 0)
    if espera:
        time.sleep(espera)
    fallos = [valor.strip()
              for valor in os.environ.get('FAKE_WBFS_FAIL', '').split(',')
              if valor.strip()]
    if idgame in fallos:
        print('target is read-only', flush=True)
        sys.exit(2)
    juego = None
    for candidato in estado.get(origen, []):
        if candidato['idgame'] == idgame:
            juego = candidato
    if juego is None:
        print('game %s is not in %s' % (idgame, origen), flush=True)
        sys.exit(3)
    destino_juegos = estado.setdefault(destino, [])
    if not any(otro['idgame'] == idgame for otro in destino_juegos):
        destino_juegos.append(dict(juego))
    save_state(estado)
    print('100;@;0;@;0;@;0', flush=True)
    print('FIN;@;0;@;0;@;0', flush=True)
elif 'add_wbfs' in args or 'add' in args or 'ADD' in args:
    dispositivo = (args[1] if 'add_wbfs' in args else device_arg(args))
    idgame = game_id(args[-1])
    estado.setdefault(dispositivo, []).append({
        'idgame': idgame, 'title': 'Added %s' % idgame, 'size': 1.0})
    save_state(estado)
'''


def install(fake_tool, monkeypatch, config, state_path, games=None,
            name='wiithon_ng_wbfs_stub.py'):
    '''Install the helper for the three bundled commands and seed its state.

    Returns the helper path.  ``games`` maps device -> list of
    ``(idgame, title, size)`` tuples.
    '''
    ruta = fake_tool(SCRIPT, name=name)
    monkeypatch.setenv(STATE_ENV, str(state_path))
    for atributo in ('WBFS_APP', 'WBFS_FILE', 'WWT'):
        monkeypatch.setattr(config, atributo, ruta)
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
