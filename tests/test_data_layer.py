#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Smoke tests for the GTK-free data layer (wiithon_ng.services.repository).

Run from the repository root:

    python -m unittest tests.test_data_layer -v

No WBFS hardware is needed: the bundled wrapper is replaced by a small fake
that keeps its library in a JSON file.  The tests use a temporary HOME so the
real user profile is never touched.
'''

import json
import os
import shutil
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# The data layer must not migrate/delete databases or copy covers on import.
os.environ['WIITHON_NG_CONFIG_AUTOINIT'] = '0'
# tests/conftest.py already redirects HOME for the whole pytest session and
# owns its cleanup; only the standalone `python -m unittest` run needs its own
# throw-away profile (deleting it would break the shared SQLite file otherwise).
_OWN_HOME = 'WIITHON_NG_TEST_HOME' not in os.environ
if _OWN_HOME:
    _TEST_HOME = tempfile.mkdtemp(prefix='wiithon-ng-data-layer-')
    os.environ['HOME'] = _TEST_HOME
    os.environ['WIITHON_NG_HOME'] = os.path.join(
        _TEST_HOME, 'wiithon-ng-data')

from wiithon_ng.core import config  # noqa: E402
import wiithon_ng.services.repository as repository  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

repository.initialize(create_schema=True)

FAKE_TOOL = '''#!/usr/bin/env python3
import json, os, sys

estado_path = os.environ['FAKE_WBFS_STATE']
estado = {'juegos': {}, 'formateos': 0}
if os.path.exists(estado_path):
    with open(estado_path) as fichero:
        estado = json.load(fichero)

args = sys.argv[1:]


def param():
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


if 'ls' in args:
    for juego in estado['juegos'].values():
        print('%s;@;%s;@;%s' % (juego['idgame'], juego['title'], juego['size']))
elif 'df' in args:
    print('1.5G;@;2.5G;@;4G')
elif 'format' in args:
    estado['juegos'] = {}
    estado['formateos'] += 1
elif 'rename' in args:
    viejo, nuevo = param()
    juego = estado['juegos'].pop(viejo, {'title': viejo, 'size': 1.0})
    juego['idgame'] = nuevo
    estado['juegos'][nuevo] = juego
elif 'settitle' in args:
    idgame, titulo = param()
    juego = estado['juegos'].setdefault(
        idgame, {'idgame': idgame, 'size': 1.0})
    juego['title'] = titulo
elif 'rm' in args:
    estado['juegos'].pop(args[args.index('rm') + 1], None)
elif 'add' in args:
    idgame = game_id(args[args.index('add') + 1])
    estado['juegos'][idgame] = {
        'idgame': idgame, 'title': 'Added game', 'size': 1.0}
elif 'extract' in args:
    idgame, nombre = param()
    destino = args[args.index('-D') + 1]
    if not nombre:
        juego = estado['juegos'].get(idgame, {'title': idgame})
        nombre = (juego['title'].replace(' ', '_').replace('/', '_')
                  .replace(':', '_') + '.iso')
    ruta = os.path.join(destino, nombre)
    os.makedirs(os.path.dirname(ruta) or destino, exist_ok=True)
    with open(ruta, 'wb') as fichero:
        fichero.write(b'fake iso')

with open(estado_path, 'w') as fichero:
    json.dump(estado, fichero)
'''


def tearDownModule():
    if _OWN_HOME:
        shutil.rmtree(_TEST_HOME, ignore_errors=True)


class RepositoryWriteTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='wiithon-ng-smoke-')
        self.state = os.path.join(self.tmp, 'state.json')
        os.environ['FAKE_WBFS_STATE'] = self.state

        self.tool = os.path.join(self.tmp, 'wwt')
        with open(self.tool, 'w') as fichero:
            fichero.write(FAKE_TOOL)
        os.chmod(self.tool, 0o755)

        self._entorno = os.environ.get('WIITHON_NG_WWT')
        os.environ['WIITHON_NG_WWT'] = self.tool

        self._limpiar_bdd()

    def tearDown(self):
        if self._entorno is None:
            os.environ.pop('WIITHON_NG_WWT', None)
        else:
            os.environ['WIITHON_NG_WWT'] = self._entorno
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---------------------------------------------------------------- helpers

    def _limpiar_bdd(self):
        with repository._session() as session:
            session.query(Juego).delete()
            session.query(Particion).delete()

    def _particion(self, device='/dev/fake1', tipo='wbfs'):
        with repository._session() as session:
            session.add(Particion([device, tipo, '1G', '2G', '3G', 'Fake', '']))

    def _juego(self, idgame='RABC12', title='Original', size=1.0):
        self._particion()
        with repository._session() as session:
            particion = session.query(Particion).first()
            juego = Juego([idgame, title, str(size)])
            juego.particion = particion
            session.add(juego)
        self._guardar_estado({'juegos': {
            idgame: {'idgame': idgame, 'title': title, 'size': size}},
            'formateos': 0})
        return repository.GameInfo(
            idgame=idgame, title=title, size_gb=size, device='/dev/fake1')

    def _estado(self):
        if not os.path.exists(self.state):
            return {'juegos': {}, 'formateos': 0}
        with open(self.state) as fichero:
            return json.load(fichero)

    def _guardar_estado(self, estado):
        with open(self.state, 'w') as fichero:
            json.dump(estado, fichero)

    def _iso(self, contenido=b'RABC12' + b'\0' * 18 + b'\x5d\x1c\x9e\xa3'
             + b'\0' * 4):
        ruta = os.path.join(self.tmp, 'game.iso')
        with open(ruta, 'wb') as fichero:
            fichero.write(contenido)
        return ruta

    # ------------------------------------------------------------------ tests

    def test_qt_layer_does_not_import_gtk(self):
        self.assertNotIn('gi', sys.modules)
        self.assertNotIn('gi_compat', sys.modules)

    def test_rename_title(self):
        juego = self._juego()

        renombrado = repository.rename_title(juego, 'New title')

        self.assertEqual(renombrado.title, 'New title')
        self.assertEqual(renombrado.idgame, 'RABC12')
        self.assertEqual(repository.load_games()[0].title, 'New title')
        self.assertEqual(self._estado()['juegos']['RABC12']['title'], 'New title')

    def test_rename_title_rejects_invalid_values(self):
        juego = self._juego()
        for invalido in ('', '   ', 'bad;@;title', 'x' * config.TITULO_LONGITUD_MAX):
            with self.assertRaises(repository.RepositoryError):
                repository.rename_title(juego, invalido)
        self.assertEqual(repository.load_games()[0].title, 'Original')

    def test_rename_idgame(self):
        juego = self._juego()

        renombrado = repository.rename_idgame(juego, 'rzzz99')

        self.assertEqual(renombrado.idgame, 'RZZZ99')
        self.assertEqual(repository.load_games()[0].idgame, 'RZZZ99')
        self.assertIn('RZZZ99', self._estado()['juegos'])

    def test_rename_idgame_rejects_duplicates_and_bad_codes(self):
        self._juego('RABC12')
        with repository._session() as session:
            particion = session.query(Particion).first()
            otro = Juego(['RABC13', 'Other', '1.0'])
            otro.particion = particion
            session.add(otro)

        with self.assertRaises(repository.RepositoryError):
            repository.rename_idgame(
                repository.GameInfo('RABC12', 'Original', 1.0, '/dev/fake1'),
                'RABC13')
        with self.assertRaises(repository.RepositoryError):
            repository.rename_idgame(
                repository.GameInfo('RABC12', 'Original', 1.0, '/dev/fake1'),
                'SHORT')

        ids = {juego.idgame for juego in repository.load_games()}
        self.assertEqual(ids, {'RABC12', 'RABC13'})

    def test_delete_game(self):
        juego = self._juego()

        repository.delete_game(juego)

        self.assertEqual(repository.load_games(), [])
        self.assertNotIn('RABC12', self._estado()['juegos'])

    def test_delete_unknown_game_keeps_database(self):
        self._juego()

        with self.assertRaises(repository.RepositoryError):
            repository.delete_game(
                repository.GameInfo('XXXXXX', 'Ghost', 1.0, '/dev/fake1'))

        self.assertEqual(len(repository.load_games()), 1)

    def test_add_game(self):
        self._particion()
        iso = self._iso()

        agregado = repository.add_game('/dev/fake1', iso)

        self.assertEqual(agregado.idgame, 'RABC12')
        self.assertEqual(agregado.device, '/dev/fake1')
        self.assertEqual([juego.idgame for juego in repository.load_games()],
                         ['RABC12'])
        self.assertIn('RABC12', self._estado()['juegos'])

        particion = repository.load_partitions()[0]
        self.assertEqual(particion.used_gb, 1.5)
        self.assertEqual(particion.total_gb, 4.0)

    def test_add_game_rejects_duplicates_and_missing_files(self):
        self._particion()
        iso = self._iso()
        repository.add_game('/dev/fake1', iso)

        with self.assertRaises(repository.RepositoryError):
            repository.add_game('/dev/fake1', iso)
        with self.assertRaises(repository.RepositoryError):
            repository.add_game('/dev/fake1', os.path.join(self.tmp, 'nope.iso'))

    def test_extract_game(self):
        juego = self._juego(title='My Game')
        destino = os.path.join(self.tmp, 'out')
        os.makedirs(destino)

        ruta = repository.extract_game(juego, destino, 'iso')

        self.assertEqual(ruta, os.path.join(destino, 'My_Game.iso'))
        self.assertTrue(os.path.exists(ruta))

    def test_extract_game_refuses_overwrite(self):
        juego = self._juego(title='My Game')
        destino = os.path.join(self.tmp, 'out')
        os.makedirs(destino)
        repository.extract_game(juego, destino, 'iso')

        with self.assertRaises(repository.RepositoryError):
            repository.extract_game(juego, destino, 'iso')
        self.assertTrue(os.path.exists(
            repository.extract_game(juego, destino, 'iso', overwrite=True)))

    def test_format_partition(self):
        self._particion(tipo='fat32')
        with repository._session() as session:
            particion = session.query(Particion).first()
            juego = Juego(['RABC12', 'Original', '1.0'])
            juego.particion = particion
            session.add(juego)

        formateada = repository.format_partition(
            repository.PartitionInfo('/dev/fake1', 'fat32', 1.5, 2.5, 4.0, 'Fake'))

        self.assertEqual(formateada.kind, 'wbfs')
        self.assertEqual(formateada.games, 0)
        self.assertEqual(repository.load_games(), [])
        self.assertEqual(self._estado()['formateos'], 1)

    def test_format_partition_requires_fat32(self):
        self._particion()

        with self.assertRaises(repository.RepositoryError):
            repository.format_partition(
                repository.PartitionInfo('/dev/fake1', 'wbfs', 1.5, 2.5, 4.0, 'Fake'))


if __name__ == '__main__':
    unittest.main()
