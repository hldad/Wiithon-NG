#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Regression tests for repository.sync_library() (docs/TODO-pyside6.md §9).

Both test styles are kept: a detected partition whose ``ls`` command fails must
keep the games already stored in the database; only a successful listing may
replace them.  The detector and the WBFS wrapper are replaced by generated
scripts (or by direct monkeypatching of the repository helpers), so the
scenario matrix runs without hardware:

* no drives detected  -> existing library untouched, refreshed == False
* WBFS only           -> partition and game list written to the database
* FAT32 + WBFS        -> both partitions handled independently
* `ls` failure        -> space data updated but games are not wiped
'''

import os

import pytest

from wiithon_ng.core import config
from wiithon_ng.services import repository
from wiithon_ng.services.repository import PartitionInfo
from wiithon_ng.core.wiitdb_schema import Juego, Particion

DEVICE = '/dev/sdb1'


@pytest.fixture(autouse=True)
def biblioteca_vacia(empty_library):
    '''Every test starts from an empty, freshly created library.'''
    return empty_library


def _seed(repository, device, games=(), kind='wbfs', vendor='FakeVendor'):
    with repository._session() as session:
        partition = Particion([device, kind, '1.0G', '9.0G', '10.0G', vendor, ''])
        session.add(partition)
        session.flush()
        for idgame, title, size in games:
            game = Juego([idgame, title, size])
            game.particion = partition
            session.add(game)


def _sembrar():
    with repository._session() as session:
        particion = Particion([
            DEVICE, 'wbfs', '1.0G', '2.0G', '8.0G', 'Vendor', ''])
        session.add(particion)
        session.flush()
        juego = Juego(['RMGE01', 'Metroid Prime 3', '4.2'])
        juego.particion = particion
        session.add(juego)


def _detectada():
    return [PartitionInfo(DEVICE, 'wbfs', 3.5, 4.5, 8.0, 'Vendor')]


def test_failed_ls_keeps_the_stored_games(monkeypatch):
    _sembrar()
    monkeypatch.setattr(repository, 'detect_partitions', _detectada)
    monkeypatch.setattr(repository, '_run', lambda comando, **kw: (1, []))

    refreshed, particiones, juegos = repository.sync_library()

    assert refreshed is True
    assert [juego.idgame for juego in juegos] == ['RMGE01']
    assert particiones[0].used_gb == 3.5
    assert particiones[0].free_gb == 4.5


def test_successful_ls_replaces_the_stored_games(monkeypatch):
    _sembrar()
    monkeypatch.setattr(repository, 'detect_partitions', _detectada)
    monkeypatch.setattr(
        repository, '_run',
        lambda comando, **kw: (0, ['RSBE01;@;Smash Bros;@;7.9']))

    _, _, juegos = repository.sync_library()

    assert [juego.idgame for juego in juegos] == ['RSBE01']


def test_empty_ls_clears_the_games_of_that_partition(monkeypatch):
    _sembrar()
    monkeypatch.setattr(repository, 'detect_partitions', _detectada)
    monkeypatch.setattr(repository, '_run', lambda comando, **kw: (0, []))

    _, _, juegos = repository.sync_library()

    assert juegos == []


def test_no_partition_detected_keeps_the_library(monkeypatch):
    _sembrar()
    monkeypatch.setattr(repository, 'detect_partitions', lambda: [])
    monkeypatch.setattr(repository, '_run', lambda comando, **kw: (0, []))

    refreshed, _, juegos = repository.sync_library()

    assert refreshed is False
    assert [juego.idgame for juego in juegos] == ['RMGE01']


def test_no_hardware_keeps_existing_library(
        detector_factory, wwt_factory, monkeypatch, install_tools):
    _seed(repository, '/dev/sdb1', [('GAME01', 'Wii Sports', 1.5)])
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory())
    install_tools(wwt=wwt_factory({}))

    refreshed, partitions, games = repository.sync_library()

    assert refreshed is False
    assert [p.device for p in partitions] == ['/dev/sdb1']
    assert [g.idgame for g in games] == ['GAME01']
    assert [g.title for g in repository.load_games()] == ['Wii Sports']


def test_wbfs_only_populates_library(
        detector_factory, wwt_factory, monkeypatch, install_tools):
    detector = detector_factory('/dev/sdb1;@;wbfs;@;2.0G;@;8.0G;@;10.0G;@;Samsung;@;')
    herramienta = wwt_factory({'/dev/sdb1': [
        'GAME01;@;Wii Sports;@;1.500000',
        'GAME02;@;Mario Kart Wii;@;2.250000',
    ]})
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector)
    install_tools(wwt=herramienta)

    refreshed, partitions, games = repository.sync_library()

    assert refreshed is True
    assert len(partitions) == 1
    assert partitions[0].device == '/dev/sdb1'
    assert partitions[0].kind == 'wbfs'
    assert partitions[0].games == 2
    assert {g.title for g in games} == {'Wii Sports', 'Mario Kart Wii'}
    assert {g.idgame for g in games} == {'GAME01', 'GAME02'}
    assert all(g.device == '/dev/sdb1' for g in games)


def test_wwt_long_listing_is_parsed_with_mib_sizes(
        detector_factory, script_factory, monkeypatch, install_tools):
    '''``wwt -H -l ls`` prints ``<ID6> <MiB> <region> <title>``.'''
    detector = detector_factory('/dev/sdb1;@;wbfs;@;2.0G;@;8.0G;@;10.0G;@;Samsung;@;')
    herramienta = script_factory('fake_wwt.py', '''
        import sys
        args = sys.argv[1:]
        if "ls" in args:
            print("GAME01 1536 EUR Wii Sports")
            print("GAME02 2304 USA  Mario Kart Wii")
        elif "df" in args:
            print("10240  3072  30%  7168  2/2  /dev/sdb1")
    ''')
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector)
    install_tools(wwt=herramienta)

    refreshed, partitions, games = repository.sync_library()

    assert refreshed is True
    assert {g.title for g in games} == {'Wii Sports', 'Mario Kart Wii'}
    assert {g.idgame: g.size_gb for g in games} == {
        'GAME01': 1.5, 'GAME02': 2.25}
    # The detector supplies the sizes; the wwt SPACE line is only a refresh.
    assert partitions[0].used_gb == 2.0
    assert partitions[0].free_gb == 8.0
    assert partitions[0].total_gb == 10.0


def test_fat32_and_wbfs_partitions_are_listed_separately(
        detector_factory, wwt_factory, monkeypatch, install_tools):
    detector = detector_factory(
        '/dev/sdc1;@;fat32;@;1.0G;@;15.0G;@;16.0G;@;Kingston;@;',
        '/dev/sdb1;@;wbfs;@;3.0G;@;7.0G;@;10.0G;@;Samsung;@;',
    )
    herramienta = wwt_factory({
        '/dev/sdc1': ['FAT001;@;Mario Kart Wii;@;2.000000'],
        '/dev/sdb1': ['WBFS01;@;Wii Fit;@;3.000000'],
    })
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector)
    install_tools(wwt=herramienta)

    refreshed, partitions, games = repository.sync_library()

    assert refreshed is True
    assert {p.device: p.kind for p in partitions} == {
        '/dev/sdc1': 'fat32', '/dev/sdb1': 'wbfs'}
    assert {g.device for g in games} == {'/dev/sdc1', '/dev/sdb1'}
    assert [g.title for g in repository.load_games('/dev/sdc1')] == ['Mario Kart Wii']
    assert [g.title for g in repository.load_games('/dev/sdb1')] == ['Wii Fit']


def _seed_fat32_library(library, games=(('RMGE01', 'Metroid Prime 3'),)):
    _seed(repository, DEVICE,
          [(idgame, title, '1.0') for idgame, title in games], kind='fat32')
    for idgame, title in games:
        folder = library / ('%s [%s]' % (title, idgame))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ('%s.wbfs' % idgame)).write_bytes(
            b'WBFS' + bytes([9, 6, 0, 0]) + b'\0' * 60)
    return str(library)


def _fat32_detected(library):
    return [PartitionInfo(
        DEVICE, 'fat32', 3.5, 4.5, 8.0, 'Vendor',
        library_path=str(library), mount_point=str(library.parent),
        has_wbfs_library=True)]


@pytest.mark.parametrize('partial', [False, True])
def test_fat32_scan_error_keeps_all_stored_games_and_reports_failure(
        partial, tmp_path, monkeypatch):
    mount = tmp_path / 'mount'
    library = mount / 'wbfs'
    inaccessible = library / 'Broken [BRKE01]'
    accessible = library / 'Accessible [PLAY01]'
    _seed_fat32_library(library)
    accessible.mkdir(parents=True)
    (accessible / 'PLAY01.wbfs').write_bytes(b'WBFS' + b'\0' * 60)
    if partial:
        inaccessible.mkdir(parents=True)
        (inaccessible / 'BRKE01.wbfs').write_bytes(b'WBFS' + b'\0' * 60)

    monkeypatch.setattr(repository, 'detect_partitions',
                        lambda: _fat32_detected(library))
    real_scandir = os.scandir
    target = str(inaccessible if partial else library)

    def _scandir_with_error(path='.'):
        if os.path.abspath(os.fspath(path)) == target:
            raise PermissionError(13, 'Permission denied', target)
        return real_scandir(path)

    monkeypatch.setattr(repository.os, 'scandir', _scandir_with_error)

    with pytest.raises(repository.RepositoryError) as error:
        repository.sync_library()

    assert 'Could not read' in str(error.value)
    assert str(inaccessible if partial else library) in str(error.value)
    assert [game.idgame for game in repository.load_games(DEVICE)] == [
        'RMGE01']
    assert [game.idgame for game in repository.load_games()] == ['RMGE01']
    assert repository.load_partitions()[0].used_gb == 1.0


def test_unreadable_fat32_root_fails_during_real_detection_and_keeps_games(
        tmp_path, monkeypatch):
    mount = tmp_path / 'mount'
    library = mount / 'wbfs'
    _seed_fat32_library(library)
    monkeypatch.setattr(repository, '_MEDIA_ROOTS',
                        (str(mount) + os.sep,))
    monkeypatch.setattr(repository, '_mount_table',
                        lambda path='/proc/mounts': [
                            (DEVICE, str(mount), 'vfat')])
    monkeypatch.setattr(repository, '_run',
                        lambda command, **kwargs: (0, []))
    real_scandir = os.scandir

    def _scandir_with_error(path='.'):
        if os.path.abspath(os.fspath(path)) == str(library):
            raise PermissionError(13, 'Permission denied', str(library))
        return real_scandir(path)

    monkeypatch.setattr(repository.os, 'scandir', _scandir_with_error)

    with pytest.raises(repository.RepositoryError) as error:
        repository.sync_library()

    assert 'Could not read' in str(error.value)
    assert [game.idgame for game in repository.load_games(DEVICE)] == [
        'RMGE01']


class _FailingStatEntry:
    '''DirEntry wrapper whose directory metadata cannot be read.'''

    def __init__(self, entry, target):
        self._entry = entry
        self._target = target

    def __getattr__(self, name):
        return getattr(self._entry, name)

    def is_dir(self, *, follow_symlinks=True):
        if os.path.abspath(self._entry.path) == self._target:
            raise PermissionError(13, 'Permission denied', self._entry.path)
        return self._entry.is_dir(follow_symlinks=follow_symlinks)


def test_fat32_child_stat_error_keeps_games_and_reports_failure(
        tmp_path, monkeypatch):
    library = tmp_path / 'mount' / 'wbfs'
    broken = library / 'Broken [BRKE01]'
    _seed_fat32_library(library)
    broken.mkdir()
    real_scandir = os.scandir

    class _FailingEntries:
        def __init__(self, entries):
            self._entries = entries

        def __enter__(self):
            self._entries.__enter__()
            return self

        def __exit__(self, *args):
            return self._entries.__exit__(*args)

        def __iter__(self):
            return self

        def __next__(self):
            entry = next(self._entries)
            return _FailingStatEntry(entry, str(broken))

    def _scandir(path='.'):
        return _FailingEntries(real_scandir(path))

    monkeypatch.setattr(repository.os, 'scandir', _scandir)
    monkeypatch.setattr(repository, 'detect_partitions',
                        lambda: _fat32_detected(library))

    with pytest.raises(repository.RepositoryError) as error:
        repository.sync_library()

    assert str(broken) in str(error.value)
    assert [game.idgame for game in repository.load_games(DEVICE)] == [
        'RMGE01']


def test_fat32_file_stat_failure_keeps_games_and_reports_failure(
        tmp_path, monkeypatch):
    library = tmp_path / 'mount' / 'wbfs'
    _seed_fat32_library(library)
    monkeypatch.setattr(repository, 'detect_partitions',
                        lambda: _fat32_detected(library))
    real_getsize = repository.os.path.getsize
    image = next(library.rglob('*.wbfs'))

    def _getsize(path):
        if os.path.abspath(os.fspath(path)) == str(image):
            raise PermissionError(13, 'Permission denied', str(image))
        return real_getsize(path)

    monkeypatch.setattr(repository.os.path, 'getsize', _getsize)

    with pytest.raises(repository.RepositoryError) as error:
        repository.sync_library()

    assert str(image) in str(error.value)
    assert [game.idgame for game in repository.load_games(DEVICE)] == [
        'RMGE01']


def test_missing_game_subdir_during_detection_is_a_failed_scan(
        tmp_path, monkeypatch):
    mount = tmp_path / 'mount'
    library = mount / 'wbfs'
    _seed_fat32_library(library)
    missing = library / 'Vanished [VANI01]'
    missing.mkdir()
    monkeypatch.setattr(repository, '_MEDIA_ROOTS',
                        (str(mount.parent) + os.sep,))
    monkeypatch.setattr(repository, '_mount_table',
                        lambda path='/proc/mounts': [
                            (DEVICE, str(mount), 'vfat')])
    monkeypatch.setattr(repository, '_run',
                        lambda command, **kwargs: (0, []))
    real_scandir = os.scandir

    def _scandir(path='.'):
        if os.path.abspath(os.fspath(path)) == str(missing):
            raise FileNotFoundError(2, 'No such file or directory', str(missing))
        return real_scandir(path)

    monkeypatch.setattr(repository.os, 'scandir', _scandir)

    with pytest.raises(repository.RepositoryError) as error:
        repository.sync_library()

    assert str(missing) in str(error.value)
    assert [game.idgame for game in repository.load_games(DEVICE)] == [
        'RMGE01']


def test_successful_fat32_scan_still_replaces_the_stored_games(
        tmp_path, monkeypatch):
    library = tmp_path / 'mount' / 'wbfs'
    _seed_fat32_library(library)
    # The stale row no longer has a matching file; a complete scan may and
    # must replace it with the game actually present in the library.
    with repository._session() as session:
        particion = session.query(Particion).filter(
            Particion.device == DEVICE).first()
        session.query(Juego).filter(Juego.idgame == 'RMGE01').delete()
        stale = Juego(['OLD01', 'Stale record', '1.0'])
        stale.particion = particion
        session.add(stale)
    monkeypatch.setattr(repository, 'detect_partitions',
                        lambda: _fat32_detected(library))

    refreshed, _partitions, games = repository.sync_library()

    assert refreshed is True
    assert [game.idgame for game in games] == ['RMGE01']


def test_ls_failure_does_not_wipe_games(
        detector_factory, wwt_factory, monkeypatch, install_tools):
    _seed(repository, '/dev/sdb1', [('GAME01', 'Wii Sports', 1.5)])
    detector = detector_factory('/dev/sdb1;@;wbfs;@;3.0G;@;7.0G;@;10.0G;@;Samsung;@;')
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector)
    install_tools(wwt=wwt_factory({}, failing=['/dev/sdb1']))

    refreshed, partitions, games = repository.sync_library()

    assert refreshed is True
    assert [p.used_gb for p in partitions] == [3.0]
    assert [p.free_gb for p in partitions] == [7.0]
    assert [g.idgame for g in games] == ['GAME01']
