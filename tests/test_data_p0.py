#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''P0 data-layer gaps: add pre-checks and extraction target validation.

Covers the branches requested for the add/extract paths without hardware:

* duplicate game (same partition + IDGAME) and duplicate file (same inode)
* invalid/non-Wii images (bad ISO/WBFS magic, unsupported extension)
* extraction target already exists, with and without overwrite
* not enough free space and the FAT 4 GiB per-file limit
* unpredictable WBFS output names (unknown ``FORMATO_WBFS_SALIDA`` layout)
'''

import os

import pytest

from wiithon_ng.core import config
from wiithon_ng import repository
from wiithon_ng.core.wiitdb_schema import Juego, Particion

DEVICE = '/dev/fake1'
OTHER_DEVICE = '/dev/fake2'
GAME = repository.GameInfo('RABC12', 'My Game', 4.2, DEVICE)


def _seed(device=DEVICE, games=()):
    with repository._session() as session:
        particion = Particion([device, 'wbfs', '1G', '9G', '10G', 'Fake', ''])
        session.add(particion)
        session.flush()
        for idgame, title, size in games:
            juego = Juego([idgame, title, str(size)])
            juego.particion = particion
            session.add(juego)


def _wii_header(idgame='RABC12', magic=repository.WII_MAGIC):
    return idgame.encode('ascii') + b'\0' * 18 \
        + magic.to_bytes(4, 'big') + b'\0' * 4


def _iso(tmp_path, idgame='RABC12', magic=repository.WII_MAGIC,
         name='game.iso'):
    ruta = tmp_path / name
    ruta.write_bytes(_wii_header(idgame, magic))
    return ruta


def _wbfs(tmp_path, idgame='RABC12', magic=repository.WII_MAGIC,
          name='game.wbfs'):
    ruta = tmp_path / name
    cabecera = b'WBFS' + b'\0' * 4 + bytes((9, 6, 0, 0))
    ruta.write_bytes(cabecera + b'\0' * (0x200 - len(cabecera))
                     + _wii_header(idgame, magic))
    return ruta


def _tool(monkeypatch, fake_tool, output_name='out.iso'):
    '''Point every bundled tool at one fake that creates *output_name*.'''
    herramienta = fake_tool(
        "if any(arg in sys.argv for arg in ('extract', 'extract_wbfs',"
        " 'EXTRACT')):\n"
        "    destino = os.path.join(os.getcwd(),"
        " os.environ['FAKE_EXTRACT_NAME'])\n"
        "    os.makedirs(os.path.dirname(destino) or '.', exist_ok=True)\n"
        "    open(destino, 'wb').write(b'game')\n")
    for atributo in ('WBFS_APP', 'WBFS_FILE', 'WWT'):
        monkeypatch.setattr(config, atributo, herramienta)
    monkeypatch.setenv('FAKE_EXTRACT_NAME', output_name)
    return herramienta


@pytest.fixture()
def destino(tmp_path, monkeypatch):
    '''Writable destination whose filesystem checks are deterministic.'''
    carpeta = tmp_path / 'out'
    carpeta.mkdir()
    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'ext4')
    monkeypatch.setattr(repository, '_free_bytes', lambda _path: 64 * 1024 ** 3)
    return carpeta


@pytest.fixture(autouse=True)
def biblioteca_vacia(empty_library):
    return empty_library


# ------------------------------------------------------------- add pre-checks

def test_check_add_image_flags_duplicate_idgame(monkeypatch, tmp_path):
    _seed(DEVICE, [('RABC12', 'Original', 1.0)])
    _seed(OTHER_DEVICE)
    iso = _iso(tmp_path)

    duplicado = repository.check_add_image(DEVICE, str(iso))
    libre = repository.check_add_image(OTHER_DEVICE, str(iso))

    assert duplicado.ok is False
    assert duplicado.duplicate is True
    assert duplicado.duplicate_kind == 'idgame'
    assert duplicado.idgame == 'RABC12'
    assert 'already in %s' % DEVICE in duplicado.message
    assert libre.ok is True


def test_check_add_image_flags_the_same_file_in_a_batch(tmp_path):
    _seed(DEVICE)
    iso = _iso(tmp_path)
    enlace = os.path.join(str(tmp_path), 'copy.iso')
    os.link(str(iso), enlace)

    comprobacion = repository.check_add_image(
        DEVICE, str(iso), seen_paths=[enlace])

    assert comprobacion.ok is False
    assert comprobacion.duplicate_kind == 'file'
    assert 'already queued' in comprobacion.message


def test_check_add_image_rejects_non_wii_and_unknown_formats(tmp_path):
    malo = _iso(tmp_path, magic=0)
    texto = tmp_path / 'notes.txt'
    texto.write_bytes(b'hello')
    wbfs_malo = tmp_path / 'bad.wbfs'
    wbfs_malo.write_bytes(b'NOPE' + b'\0' * 604)

    comprobacion = repository.check_add_image('', str(malo))
    assert comprobacion.ok is False
    assert 'not a Wii image' in comprobacion.message

    assert 'Unsupported image format' in \
        repository.check_add_image('', str(texto)).message
    assert 'not a WBFS image' in \
        repository.check_add_image('', str(wbfs_malo)).message
    assert repository.check_add_image('', str(_iso(tmp_path))).ok is True
    assert repository.check_add_image('', str(_wbfs(tmp_path))).idgame \
        == 'RABC12'


def test_add_game_rejects_a_non_wii_image(tmp_path):
    _seed(DEVICE)

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_game(DEVICE, str(_iso(tmp_path, magic=0)))

    assert 'not a Wii image' in str(error.value)


# --------------------------------------------------------- extraction targets

@pytest.mark.parametrize('formato,formato_wbfs,esperado', [
    ('iso', repository.DEFAULT_WBFS_OUTPUT, 'My_Game.iso'),
    ('wdf', repository.DEFAULT_WBFS_OUTPUT, 'My Game [RABC12].wdf'),
    ('wbfs', '-l f0', 'RABC12.wbfs'),
    ('wbfs', '-l f1', 'RABC12_My Game.wbfs'),
    ('wbfs', '-l f2', 'My Game [RABC12].wbfs'),
    ('wbfs', '-l d0', os.path.join('RABC12', 'RABC12.wbfs')),
    ('wbfs', '-l d1', os.path.join('RABC12_My Game', 'RABC12.wbfs')),
    ('wbfs', '-l d2', os.path.join('My Game [RABC12]', 'RABC12.wbfs')),
    ('wbfs', '', os.path.join('My Game [RABC12]', 'RABC12.wbfs')),
])
def test_extract_relative_path_follows_the_tool_rules(
        formato, formato_wbfs, esperado):
    assert repository.extract_relative_path(
        GAME, formato, formato_wbfs) == esperado


def test_extract_target_rejects_unpredictable_wbfs_layout(destino):
    objetivo = repository.extract_target(
        GAME, str(destino), 'wbfs', wbfs_format='-l f9')

    assert objetivo.ok is False
    assert objetivo.predictable is False
    assert objetivo.path == ''
    assert 'Cannot predict the WBFS file name' in objetivo.message

    with pytest.raises(repository.RepositoryError):
        repository.extract_game(GAME, str(destino), 'wbfs', wbfs_format='-l f9')


def test_extract_target_flags_an_existing_file(destino):
    salida = repository.extracted_path(GAME, str(destino), 'iso')
    with open(salida, 'wb') as fichero:
        fichero.write(b'old')

    rechazado = repository.extract_target(GAME, str(destino), 'iso')
    permitido = repository.extract_target(
        GAME, str(destino), 'iso', overwrite=True)

    assert rechazado.ok is False
    assert rechazado.existing is True
    assert 'already exists' in rechazado.message
    assert permitido.ok is True
    assert permitido.path == salida


def test_extract_game_overwrites_an_existing_file(destino, monkeypatch,
                                                 fake_tool):
    nombre = os.path.basename(
        repository.extracted_path(GAME, str(destino), 'iso'))
    _tool(monkeypatch, fake_tool, nombre)
    salida = repository.extracted_path(GAME, str(destino), 'iso')
    with open(salida, 'wb') as fichero:
        fichero.write(b'old')

    ruta = repository.extract_game(GAME, str(destino), 'iso', overwrite=True)

    assert ruta == salida
    assert open(ruta, 'rb').read() == b'game'


def test_extract_target_reports_insufficient_space(destino, monkeypatch):
    monkeypatch.setattr(repository, '_free_bytes', lambda _path: 1024 ** 3)

    iso = repository.extract_target(GAME, str(destino), 'iso')
    wbfs = repository.extract_target(GAME, str(destino), 'wbfs')

    assert iso.ok is False
    assert 'Not enough free space' in iso.message
    assert wbfs.ok is False
    assert 'Not enough free space' in wbfs.message


def test_extract_target_applies_the_fat_4gib_limit(destino, monkeypatch):
    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'vfat')
    pequeno = repository.GameInfo('RABC12', 'My Game', 0.5, DEVICE)

    iso = repository.extract_target(GAME, str(destino), 'iso')
    wbfs = repository.extract_target(pequeno, str(destino), 'wbfs')

    assert iso.ok is False
    assert '4 GiB' in iso.message
    assert wbfs.ok is True


def test_extract_target_requires_a_destination(tmp_path):
    objetivo = repository.extract_target(
        GAME, str(tmp_path / 'missing'), 'iso')

    assert objetivo.ok is False
    assert 'Destination folder does not exist' in objetivo.message


def test_extract_game_returns_the_predictable_wbfs_path(destino, monkeypatch,
                                                       fake_tool):
    _tool(monkeypatch, fake_tool, 'RABC12_My Game.wbfs')
    esperado = repository.extracted_path(
        GAME, str(destino), 'wbfs', '-l f1')

    ruta = repository.extract_game(GAME, str(destino), 'wbfs', '-l f1')

    assert ruta == esperado
    assert os.path.exists(ruta)


def test_extract_game_adopts_the_real_name_when_it_differs(destino,
                                                          monkeypatch,
                                                          fake_tool):
    _tool(monkeypatch, fake_tool, 'OTHER.wbfs')
    esperado = repository.extracted_path(
        GAME, str(destino), 'wbfs', '-l f1')
    assert not os.path.exists(esperado)

    ruta = repository.extract_game(GAME, str(destino), 'wbfs', '-l f1')

    assert ruta == str(destino / 'OTHER.wbfs')
    assert os.path.exists(ruta)


def test_extract_game_reports_an_ambiguous_output(destino, monkeypatch,
                                                  fake_tool):
    herramienta = fake_tool(
        "for nombre in ('A.wbfs', 'B.wbfs'):\n"
        "    open(os.path.join(os.getcwd(), nombre), 'wb').close()\n")
    for atributo in ('WBFS_APP', 'WBFS_FILE', 'WWT'):
        monkeypatch.setattr(config, atributo, herramienta)

    with pytest.raises(repository.RepositoryError) as error:
        repository.extract_game(GAME, str(destino), 'wbfs', '-l f1')

    assert 'ambiguous' in str(error.value)
