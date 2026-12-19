#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for the FAT32 `wbfs/` write operations.

A FAT32 drive keeps one `.wbfs` file per game under `<mount>/wbfs`, in a
`<title> [IDGAME]` folder.  These tests mount such a drive at a temporary
folder, install a fake ``wit``/``wwt`` and pin the whole data-layer contract:

* add: ISO (converted), WBFS (copied) and WDF (converted by ``wit copy``),
  canonical folder/file names taken from the disc header;
* add pre-checks: duplicate IDGAME in the database and on disk, missing files,
  non-Wii images, split `.wbf1` sources, not enough free space, 4 GiB limit;
* add cleanup after a failure or a cancellation, with the database untouched;
* delete: file + split companions + empty game folder, never outside the
  library (symlink escape), cancelled before it starts;
* rename title/IDGAME: folder and file renames, target conflicts, illegal FAT
  characters, shared folders and split volumes;
* extract: ISO through ``wit copy``, WBFS by copying the file and its
  companions, WDF reported as unsupported;
* unsupported layouts: a game nested deeper than one folder.
'''

import json
import os
import threading
import time

import pytest

from wiithon_ng.services import repository
from wiithon_ng.core.wiitdb_schema import Juego, Particion

DEVICE = '/dev/sdf1'
GAME_ID = 'RABC12'
OTHER_ID = 'ZXYZ99'
GAME_TITLE = 'My FAT32 Game'

FAKE_TOOL = '''
import json
import os
import sys
import time

args = sys.argv[1:]
log = os.environ.get('FAKE_WBFS_LOG')
if log:
    with open(log, 'a') as fichero:
        fichero.write(json.dumps(args) + '\\n')


def header(path, offset):
    with open(path, 'rb') as fichero:
        fichero.seek(offset)
        return fichero.read(0x100)


def write_wbfs(destino, datos):
    cabecera = b'WBFS' + b'\\0' * 4 + bytes((9, 6, 0, 0))
    with open(destino, 'wb') as fichero:
        fichero.write(cabecera + b'\\0' * (0x200 - len(cabecera)) + datos)
        tamano = int(os.environ.get('FAKE_WBFS_SIZE', '0') or 0)
        if tamano:
            fichero.truncate(tamano)
    if os.environ.get('FAKE_WBFS_SPLIT'):
        with open(os.path.splitext(destino)[0] + '.wbf1', 'wb') as fichero:
            fichero.write(b'WBFS')


def slow():
    pidfile = os.environ.get('FAKE_WBFS_PID')
    if pidfile:
        with open(pidfile, 'w') as fichero:
            fichero.write(str(os.getpid()))
    espera = float(os.environ.get('FAKE_WBFS_SLEEP', '0') or 0)
    if espera:
        time.sleep(espera)


if os.environ.get('FAKE_WBFS_FAIL'):
    print('fake tool failure')
    sys.exit(19)

if 'copy' in args:
    origen = args[args.index('copy') + 1]
    destino = args[args.index('-d') + 1]
    slow()
    if destino.lower().endswith('.wbfs'):
        if origen.lower().endswith('.iso'):
            write_wbfs(destino, header(origen, 0))
        elif origen.lower().endswith('.wdf'):
            write_wbfs(destino, header(origen, 0x38))
        else:
            sys.exit(16)
    elif destino.lower().endswith('.iso'):
        with open(destino, 'wb') as fichero:
            fichero.write(header(origen, 0x200))
    else:
        sys.exit(16)
elif 'ls' in args:
    pass
elif 'df' in args:
    print('1.0G;@;7.0G;@;8.0G')
elif 'add' in args:
    # A WBFS partition add: the fake stores nothing, so the listing stays
    # empty and the repository reports that the game could not be found.
    pass
else:
    sys.exit(0)
'''


# --------------------------------------------------------------- fake helpers

def _wii_header(idgame=GAME_ID, title=GAME_TITLE,
                magic=repository.WII_MAGIC):
    cabecera = bytearray(0x100)
    cabecera[0:6] = idgame.encode('ascii')
    cabecera[0x18:0x1C] = magic.to_bytes(4, 'big')
    texto = title.encode('utf-8')[:0x40]
    cabecera[0x20:0x20 + len(texto)] = texto
    return bytes(cabecera)


def _iso_bytes(idgame=GAME_ID, title=GAME_TITLE):
    return _wii_header(idgame, title)


def _wbfs_bytes(idgame=GAME_ID, title=GAME_TITLE):
    cabecera = b'WBFS' + b'\0' * 4 + bytes((9, 6, 0, 0))
    return cabecera + b'\0' * (0x200 - len(cabecera)) \
        + _wii_header(idgame, title)


def _wdf_bytes(idgame=GAME_ID, title=GAME_TITLE):
    cabecera = bytearray(0x38)
    cabecera[:8] = b'WII\x01DISC'
    cabecera[8:12] = (1).to_bytes(4, 'big')
    cabecera[0x18:0x20] = (0x100000).to_bytes(8, 'big')
    return bytes(cabecera) + _wii_header(idgame, title)


def _write(path, datos):
    path.write_bytes(datos)
    return path


class Tools:
    '''Handle to the installed fake helper and its call log.'''

    def __init__(self, script, log, pidfile):
        self.script = script
        self.log = log
        self.pidfile = pidfile

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as fichero:
            return [json.loads(linea) for linea in fichero if linea.strip()]

    def wait_for_pid(self, timeout=10.0):
        limite = time.monotonic() + timeout
        while time.monotonic() < limite:
            if os.path.exists(self.pidfile):
                return True
            time.sleep(0.01)
        return False


@pytest.fixture()
def tools(tmp_path, monkeypatch, script_factory):
    script = script_factory('fake_wbfs_tools.py', FAKE_TOOL)
    log = str(tmp_path / 'calls.log')
    pidfile = str(tmp_path / 'fake.pid')
    monkeypatch.setenv('WIITHON_NG_WWT', script)
    monkeypatch.setenv('WIITHON_NG_WIT', script)
    monkeypatch.setenv('FAKE_WBFS_LOG', log)
    monkeypatch.setenv('FAKE_WBFS_PID', pidfile)
    return Tools(script, log, pidfile)


@pytest.fixture(autouse=True)
def biblioteca_vacia(empty_library):
    return empty_library


def _seed(kind='fat32', games=()):
    with repository._session() as session:
        particion = Particion([DEVICE, kind, '1G', '7G', '8G', 'WII', ''])
        session.add(particion)
        session.flush()
        for idgame, title in games:
            juego = Juego([idgame, title, '1.0'])
            juego.particion = particion
            session.add(juego)


def _stored(idgame=GAME_ID, title=GAME_TITLE):
    '''Insert the database row a previous sync would have stored.'''
    with repository._session() as session:
        particion = session.query(Particion).filter(
            Particion.device == DEVICE).first()
        juego = Juego([idgame, title, '1.0'])
        juego.particion = particion
        session.add(juego)


@pytest.fixture()
def drive(tmp_path, monkeypatch):
    '''Mounted FAT32 drive with a usable `<mount>/wbfs` library.'''
    punto = tmp_path / 'media' / 'WII'
    punto.mkdir(parents=True)
    monkeypatch.setattr(
        repository, '_mount_table',
        lambda path='/proc/mounts': [(DEVICE, str(punto), 'vfat')])
    _seed()
    return punto


def _library(drive):
    return drive / 'wbfs'


def _game_dir(drive, title=GAME_TITLE, idgame=GAME_ID):
    return _library(drive) / ('%s [%s]' % (title, idgame))


def _create_game(drive, title=GAME_TITLE, idgame=GAME_ID, companions=()):
    directorio = _game_dir(drive, title, idgame)
    directorio.mkdir(parents=True)
    archivo = directorio / ('%s.wbfs' % idgame)
    archivo.write_bytes(_wbfs_bytes(idgame, title))
    for extension in companions:
        (directorio / ('%s%s' % (idgame, extension))).write_bytes(b'WBFS')
    return archivo


def _db_games():
    with repository._session() as session:
        return [(juego.idgame, juego.title, juego.particion.device)
                for juego in session.query(Juego).order_by(Juego.idgame)]


def _game_info(idgame=GAME_ID, title=GAME_TITLE, size=1.0):
    return repository.GameInfo(idgame, title, size, DEVICE)


def _remaining(directorio):
    return sorted(os.listdir(directorio))


# ---------------------------------------------------------------------- add

def test_add_iso_converts_into_the_canonical_layout(drive, tools, tmp_path):
    iso = _write(tmp_path / 'game.iso', _iso_bytes(title='New Game'))

    juego = repository.add_game(DEVICE, str(iso))

    archivo = _game_dir(drive, 'New Game') / ('%s.wbfs' % GAME_ID)
    assert archivo.is_file()
    assert archivo.read_bytes()[:4] == b'WBFS'
    assert (juego.idgame, juego.title, juego.device) == (
        GAME_ID, 'New Game', DEVICE)
    assert _db_games() == [(GAME_ID, 'New Game', DEVICE)]
    assert _remaining(_library(drive)) == ['New Game [%s]' % GAME_ID]
    llamadas = tools.calls()
    assert any('copy' in llamada and '-d' in llamada
               and llamada[-1].endswith('.wbfs') for llamada in llamadas)
    assert not [llamada for llamada in llamadas if 'add' in llamada]


def test_add_wbfs_copies_the_image_without_a_tool(drive, tools, tmp_path):
    origen = _write(tmp_path / 'game.wbfs', _wbfs_bytes(title='Copied Game'))

    juego = repository.add_game(DEVICE, str(origen))

    archivo = _game_dir(drive, 'Copied Game') / ('%s.wbfs' % GAME_ID)
    assert archivo.read_bytes() == origen.read_bytes()
    assert juego.title == 'Copied Game'
    assert tools.calls() == []


def test_add_wdf_converts_straight_to_wbfs(drive, tools, tmp_path):
    origen = _write(tmp_path / 'game.wdf', _wdf_bytes(title='WDF Game'))

    juego = repository.add_game(DEVICE, str(origen))

    directorio = _game_dir(drive, 'WDF Game')
    assert juego.title == 'WDF Game'
    assert _remaining(directorio) == ['%s.wbfs' % GAME_ID]
    llamadas = tools.calls()
    assert len([llamada for llamada in llamadas if 'copy' in llamada]) == 1
    assert not list(directorio.glob('*.iso'))


def test_add_target_predicts_the_layout_without_writing(drive, tmp_path):
    iso = _write(tmp_path / 'game.iso', _iso_bytes(title='Planned Game'))

    objetivo = repository.fat32_add_target(DEVICE, str(iso))

    assert objetivo.ok is True
    assert objetivo.idgame == GAME_ID
    assert objetivo.title == 'Planned Game'
    assert objetivo.directory == str(_game_dir(drive, 'Planned Game'))
    assert objetivo.path.endswith('%s.wbfs' % GAME_ID)
    assert os.path.isdir(_library(drive)) is False
    assert any('source image size' in aviso for aviso in objetivo.warnings)


def test_add_rejects_a_duplicate_idgame(drive, tools, tmp_path):
    _stored(GAME_ID, 'Stored')
    iso = _write(tmp_path / 'game.iso', _iso_bytes())

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_game(DEVICE, str(iso))

    assert 'already in' in str(error.value)
    assert not _library(drive).exists() or not _remaining(_library(drive))


def test_add_rejects_a_game_already_on_the_disk(drive, tools, tmp_path):
    _create_game(drive, 'On Disk')
    iso = _write(tmp_path / 'game.iso', _iso_bytes())

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_game(DEVICE, str(iso))

    assert 'already on the FAT32 library' in str(error.value)
    assert _remaining(_library(drive)) == ['On Disk [%s]' % GAME_ID]


def test_add_rejects_a_non_wii_image(drive, tools, tmp_path):
    malo = _write(tmp_path / 'bad.iso', _wii_header(magic=0))

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_game(DEVICE, str(malo))

    assert 'not a Wii image' in str(error.value)
    assert not _library(drive).exists()


def test_add_rejects_a_missing_file(drive, tools, tmp_path):
    with pytest.raises(repository.RepositoryError) as error:
        repository.add_game(DEVICE, str(tmp_path / 'missing.iso'))

    assert 'Image not found' in str(error.value)


def test_add_rejects_a_split_wbfs_source(drive, tools, tmp_path):
    origen = _write(tmp_path / 'game.wbfs', _wbfs_bytes())
    _write(tmp_path / 'game.wbf1', b'WBFS')

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_game(DEVICE, str(origen))

    assert 'split WBFS volume' in str(error.value)
    assert not _library(drive).exists()


def test_add_rejects_a_drive_without_free_space(drive, tools, tmp_path,
                                                monkeypatch):
    monkeypatch.setattr(repository, '_free_bytes', lambda _path: 1)
    iso = _write(tmp_path / 'game.iso', _iso_bytes())

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_game(DEVICE, str(iso))

    assert 'Not enough free space' in str(error.value)
    assert not _library(drive).exists()


def test_add_target_flags_a_split_output(drive, tools, tmp_path, monkeypatch):
    monkeypatch.setenv('FAKE_WBFS_SPLIT', '1')
    iso = _write(tmp_path / 'game.iso', _iso_bytes())

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_game(DEVICE, str(iso))

    assert 'split' in str(error.value)
    assert _remaining(_library(drive)) == []


def test_add_cleans_up_after_a_failing_tool(drive, tools, tmp_path,
                                            monkeypatch):
    monkeypatch.setenv('FAKE_WBFS_FAIL', '1')
    iso = _write(tmp_path / 'game.iso', _iso_bytes())

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_game(DEVICE, str(iso))

    assert 'fake tool failure' in str(error.value)
    assert _remaining(_library(drive)) == []
    assert _db_games() == []


def test_output_over_the_fat_4gib_limit_is_rejected(tmp_path, monkeypatch):
    archivo = _write(tmp_path / 'RABC12.wbfs', _wbfs_bytes())
    monkeypatch.setattr(repository.os.path, 'getsize',
                        lambda _path: repository._FAT_MAX_FILE_BYTES + 1)

    with pytest.raises(repository.RepositoryError) as error:
        repository._fat32_validate_output(str(archivo))

    assert '4 GiB' in str(error.value)


def test_add_can_be_cancelled_and_leaves_no_partial_game(drive, tools,
                                                         tmp_path,
                                                         monkeypatch):
    monkeypatch.setenv('FAKE_WBFS_SLEEP', '15')
    iso = _write(tmp_path / 'game.iso', _iso_bytes())
    evento = threading.Event()
    resultado = {}

    def _work():
        try:
            repository.add_game(DEVICE, str(iso), cancel_event=evento)
        except BaseException as error:  # noqa: BLE001 - recorded for the assert
            resultado['error'] = error

    hilo = threading.Thread(target=_work, daemon=True)
    hilo.start()
    assert tools.wait_for_pid()
    evento.set()
    hilo.join(20)

    assert isinstance(resultado.get('error'), repository.RepositoryCancelled)
    assert _remaining(_library(drive)) == []
    assert _db_games() == []


# ------------------------------------------------------------------- delete

def test_delete_removes_the_game_folder_and_the_row(drive):
    archivo = _create_game(drive, companions=('.wbf1',))
    _stored()

    repository.delete_game(_game_info())

    assert not archivo.exists()
    assert not _game_dir(drive).exists()
    assert _db_games() == []


def test_delete_keeps_a_folder_that_still_holds_files(drive):
    archivo = _create_game(drive)
    (archivo.parent / 'cover.png').write_bytes(b'png')
    _stored()

    repository.delete_game(_game_info())

    assert not archivo.exists()
    assert _remaining(_game_dir(drive)) == ['cover.png']


def test_delete_rejects_a_game_that_is_not_on_the_disk(drive):
    _stored()

    with pytest.raises(repository.RepositoryError) as error:
        repository.delete_game(_game_info())

    assert 'not in the FAT32 library' in str(error.value)


def test_delete_refuses_to_follow_a_symlink_outside_the_library(drive,
                                                               tmp_path):
    fuera = _write(tmp_path / 'outside.wbfs', _wbfs_bytes())
    directorio = _game_dir(drive, 'Evil')
    directorio.mkdir(parents=True)
    (directorio / ('%s.wbfs' % GAME_ID)).symlink_to(fuera)
    _stored()

    with pytest.raises(repository.RepositoryError) as error:
        repository.delete_game(_game_info())

    assert 'outside the FAT32 library' in str(error.value)
    assert fuera.exists()


def test_delete_can_be_cancelled_before_it_starts(drive):
    archivo = _create_game(drive)
    _stored()
    evento = threading.Event()
    evento.set()

    with pytest.raises(repository.RepositoryCancelled):
        repository.delete_game(_game_info(), cancel_event=evento)

    assert archivo.exists()


def test_a_nested_game_is_reported_as_unsupported(drive):
    anidado = _library(drive) / 'a' / 'b'
    anidado.mkdir(parents=True)
    (anidado / ('%s.wbfs' % GAME_ID)).write_bytes(_wbfs_bytes())
    _stored()

    with pytest.raises(repository.RepositoryError) as error:
        repository.delete_game(_game_info())

    assert 'Unsupported layout' in str(error.value)
    assert (anidado / ('%s.wbfs' % GAME_ID)).exists()


# ------------------------------------------------------------------- rename

def test_rename_title_renames_the_folder_and_updates_the_db(drive):
    _create_game(drive)
    _stored()

    resultado = repository.rename_title(_game_info(), 'New Title')

    assert resultado.title == 'New Title'
    assert not _game_dir(drive).exists()
    assert (_game_dir(drive, 'New Title') / ('%s.wbfs' % GAME_ID)).is_file()
    assert _db_games() == [(GAME_ID, 'New Title', DEVICE)]


def test_rename_title_sanitizes_fat_invalid_characters(drive):
    _create_game(drive)
    _stored()

    resultado = repository.rename_title(_game_info(), 'Zelda: Skyward Sword')

    assert resultado.title == 'Zelda Skyward Sword'
    assert _game_dir(drive, 'Zelda Skyward Sword').is_dir()
    assert _db_games() == [(GAME_ID, 'Zelda Skyward Sword', DEVICE)]
    # A rescan reads the same title back, so the next sync cannot drift.
    juegos = repository._scan_wbfs_dir(str(_library(drive)))
    assert [(j.idgame, j.title) for j in juegos] == [
        (GAME_ID, 'Zelda Skyward Sword')]


def test_rename_title_refuses_an_existing_target(drive):
    _create_game(drive)
    (_library(drive) / ('Taken [%s]' % GAME_ID)).mkdir()
    _stored()

    with pytest.raises(repository.RepositoryError) as error:
        repository.rename_title(_game_info(), 'Taken')

    assert 'already exists' in str(error.value)
    assert _game_dir(drive).is_dir()


def test_rename_title_handles_a_flat_file(drive):
    _library(drive).mkdir()
    archivo = _write(_library(drive) / ('%s.wbfs' % GAME_ID), _wbfs_bytes())
    _stored(GAME_ID, GAME_ID)

    resultado = repository.rename_title(_game_info(title=GAME_ID), 'Flat Game')

    assert resultado.title == 'Flat Game'
    assert not archivo.exists()
    assert (_library(drive) / ('Flat Game [%s].wbfs' % GAME_ID)).is_file()


def test_rename_title_refuses_a_shared_folder(drive):
    directorio = _library(drive) / 'Shared'
    directorio.mkdir(parents=True)
    (directorio / ('%s.wbfs' % GAME_ID)).write_bytes(_wbfs_bytes())
    (directorio / ('%s.wbfs' % OTHER_ID)).write_bytes(
        _wbfs_bytes(OTHER_ID, 'Other'))
    _stored()

    with pytest.raises(repository.RepositoryError) as error:
        repository.rename_title(_game_info(), 'Moved')

    assert 'holds several games' in str(error.value)


def test_rename_idgame_renames_the_file_and_the_folder(drive):
    _create_game(drive)
    _stored()

    resultado = repository.rename_idgame(_game_info(), OTHER_ID.lower())

    assert resultado.idgame == OTHER_ID
    assert not _game_dir(drive).exists()
    nuevo = _game_dir(drive, GAME_TITLE, OTHER_ID)
    assert _remaining(nuevo) == ['%s.wbfs' % OTHER_ID]
    assert _db_games() == [(OTHER_ID, GAME_TITLE, DEVICE)]


def test_rename_idgame_rejects_a_duplicate_on_the_disk(drive):
    _create_game(drive)
    _create_game(drive, 'Other', OTHER_ID)
    _stored()

    with pytest.raises(repository.RepositoryError) as error:
        repository.rename_idgame(_game_info(), OTHER_ID)

    assert 'already in the FAT32 library' in str(error.value)
    assert _game_dir(drive).is_dir()


def test_rename_idgame_refuses_a_split_volume(drive):
    _create_game(drive, companions=('.wbf1',))
    _stored()

    with pytest.raises(repository.RepositoryError) as error:
        repository.rename_idgame(_game_info(), OTHER_ID)

    assert 'split' in str(error.value)


# ----------------------------------------------------------------- extract

def test_extract_iso_converts_with_wit(drive, tools, tmp_path):
    _create_game(drive)
    destino = tmp_path / 'out'
    destino.mkdir()

    ruta = repository.extract_game(_game_info(), str(destino), 'iso')

    assert ruta == str(destino / ('%s.iso' % GAME_TITLE.replace(' ', '_')))
    assert os.path.getsize(ruta) == 0x100
    assert any('copy' in llamada and llamada[-1].endswith('.iso')
               for llamada in tools.calls())


def test_extract_wbfs_copies_the_file_and_its_companions(drive, tmp_path):
    _library(drive).mkdir()
    _write(_library(drive) / 'RABC12_My FAT32 Game.wbfs', _wbfs_bytes())
    _write(_library(drive) / 'RABC12_My FAT32 Game.wbf1', b'WBFS')
    destino = tmp_path / 'out'
    destino.mkdir()

    ruta = repository.extract_game(
        _game_info(), str(destino), 'wbfs', wbfs_format='-l f0')

    assert ruta == str(destino / ('%s.wbfs' % GAME_ID))
    assert os.path.exists(ruta)
    assert (destino / ('%s.wbf1' % GAME_ID)).is_file()


def test_extract_rejects_a_missing_game(drive, tmp_path):
    destino = tmp_path / 'out'
    destino.mkdir()

    with pytest.raises(repository.RepositoryError) as error:
        repository.extract_game(_game_info(), str(destino), 'iso')

    assert 'not in the FAT32 library' in str(error.value)


def test_extract_target_flags_wdf_from_a_fat32_library(drive, tmp_path):
    _create_game(drive)
    destino = tmp_path / 'out'
    destino.mkdir()

    objetivo = repository.extract_target(_game_info(), str(destino), 'wdf')

    assert objetivo.ok is False
    assert 'WDF from a FAT32 library' in objetivo.message
    with pytest.raises(repository.RepositoryError):
        repository.extract_game(_game_info(), str(destino), 'wdf')


# ------------------------------------------------------- chunked copy (T2)

def test_chunked_copy_reports_bytes_and_finishes_at_100(tmp_path):
    origen = tmp_path / 'source.bin'
    origen.write_bytes(os.urandom(3 * 1024 * 1024 + 17))
    destino = tmp_path / 'target.bin'
    vistos = []

    copiado = repository._copy_file(
        str(origen), str(destino), on_progress=vistos.append)

    assert copiado == origen.stat().st_size
    assert destino.read_bytes() == origen.read_bytes()
    assert vistos
    assert vistos[-1].percent == 100.0
    assert vistos[-1].bytes_done == origen.stat().st_size
    assert vistos[-1].bytes_total == origen.stat().st_size
    assert all(progreso.bytes_done is not None for progreso in vistos)
    assert [progreso.percent for progreso in vistos] == sorted(
        progreso.percent for progreso in vistos)


def test_chunked_copy_cancel_removes_the_partial_file(tmp_path):
    origen = tmp_path / 'source.bin'
    origen.write_bytes(b'\0' * (8 * 1024 * 1024))
    destino = tmp_path / 'target.bin'
    evento = threading.Event()
    vistos = []

    def _on_progress(progreso):
        vistos.append(progreso.percent)
        if len(vistos) >= 2:
            evento.set()

    with pytest.raises(repository.RepositoryCancelled):
        repository._copy_file(str(origen), str(destino), evento,
                              on_progress=_on_progress)

    assert vistos and vistos[-1] < 100.0
    assert not destino.exists()


def test_chunked_copy_falls_back_when_copy_file_range_is_unsupported(
        tmp_path, monkeypatch):
    origen = tmp_path / 'source.bin'
    origen.write_bytes(b'chunk' * 1024)
    destino = tmp_path / 'target.bin'

    def _unsupported(*_args, **_kwargs):
        raise OSError(repository.errno.EINVAL, 'not supported')

    monkeypatch.setattr(repository.os, 'copy_file_range', _unsupported)

    repository._copy_file(str(origen), str(destino))

    assert destino.read_bytes() == origen.read_bytes()


def test_extract_wbfs_reports_progress(drive, tmp_path):
    _create_game(drive)
    destino = tmp_path / 'out'
    destino.mkdir()
    vistos = []

    repository.extract_game(
        _game_info(), str(destino), 'wbfs', wbfs_format='-l d2',
        on_progress=vistos.append)

    assert vistos and vistos[-1].percent == 100.0


# -------------------------------------------------------------- dispatch

def test_a_wbfs_partition_uses_wwt_not_wit(tmp_path, tools):
    from wiithon_ng.core.wiitdb_schema import Particion as FilaParticion
    with repository._session() as session:
        particion = FilaParticion(['/dev/sdg1', 'wbfs', '1G', '7G', '8G',
                                   'USB', ''])
        session.add(particion)
    iso = _write(tmp_path / 'game.iso', _iso_bytes())

    with pytest.raises(repository.RepositoryError):
        # The fake helper lists no game after the add, so the partition path is
        # proven by the call it made, not by the returned row.
        repository.add_game('/dev/sdg1', str(iso))

    llamadas = tools.calls()
    assert any('add' in llamada for llamada in llamadas)
    assert not any('copy' in llamada for llamada in llamadas)
