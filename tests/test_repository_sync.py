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

import pytest

from wiithon_ng.core import config
from wiithon_ng import repository
from wiithon_ng.repository import PartitionInfo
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
        detector_factory, wrapper_factory, monkeypatch):
    _seed(repository, '/dev/sdb1', [('GAME01', 'Wii Sports', 1.5)])
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory())
    monkeypatch.setattr(config, 'WBFS_APP', wrapper_factory({}))

    refreshed, partitions, games = repository.sync_library()

    assert refreshed is False
    assert [p.device for p in partitions] == ['/dev/sdb1']
    assert [g.idgame for g in games] == ['GAME01']
    assert [g.title for g in repository.load_games()] == ['Wii Sports']


def test_wbfs_only_populates_library(
        detector_factory, wrapper_factory, monkeypatch):
    detector = detector_factory('/dev/sdb1;@;wbfs;@;2.0G;@;8.0G;@;10.0G;@;Samsung;@;')
    wrapper = wrapper_factory({'/dev/sdb1': [
        'GAME01;@;Wii Sports;@;1.500000',
        'GAME02;@;Mario Kart Wii;@;2.250000',
    ]})
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector)
    monkeypatch.setattr(config, 'WBFS_APP', wrapper)

    refreshed, partitions, games = repository.sync_library()

    assert refreshed is True
    assert len(partitions) == 1
    assert partitions[0].device == '/dev/sdb1'
    assert partitions[0].kind == 'wbfs'
    assert partitions[0].games == 2
    assert {g.title for g in games} == {'Wii Sports', 'Mario Kart Wii'}
    assert {g.idgame for g in games} == {'GAME01', 'GAME02'}
    assert all(g.device == '/dev/sdb1' for g in games)


def test_fat32_and_wbfs_partitions_are_listed_separately(
        detector_factory, wrapper_factory, monkeypatch):
    detector = detector_factory(
        '/dev/sdc1;@;fat32;@;1.0G;@;15.0G;@;16.0G;@;Kingston;@;',
        '/dev/sdb1;@;wbfs;@;3.0G;@;7.0G;@;10.0G;@;Samsung;@;',
    )
    wrapper = wrapper_factory({
        '/dev/sdc1': ['FAT001;@;Mario Kart Wii;@;2.000000'],
        '/dev/sdb1': ['WBFS01;@;Wii Fit;@;3.000000'],
    })
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector)
    monkeypatch.setattr(config, 'WBFS_APP', wrapper)

    refreshed, partitions, games = repository.sync_library()

    assert refreshed is True
    assert {p.device: p.kind for p in partitions} == {
        '/dev/sdc1': 'fat32', '/dev/sdb1': 'wbfs'}
    assert {g.device for g in games} == {'/dev/sdc1', '/dev/sdb1'}
    assert [g.title for g in repository.load_games('/dev/sdc1')] == ['Mario Kart Wii']
    assert [g.title for g in repository.load_games('/dev/sdb1')] == ['Wii Fit']


def test_ls_failure_does_not_wipe_games(
        detector_factory, wrapper_factory, monkeypatch):
    _seed(repository, '/dev/sdb1', [('GAME01', 'Wii Sports', 1.5)])
    detector = detector_factory('/dev/sdb1;@;wbfs;@;3.0G;@;7.0G;@;10.0G;@;Samsung;@;')
    wrapper = wrapper_factory({}, failing=['/dev/sdb1'])
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector)
    monkeypatch.setattr(config, 'WBFS_APP', wrapper)

    refreshed, partitions, games = repository.sync_library()

    assert refreshed is True
    assert [p.used_gb for p in partitions] == [3.0]
    assert [p.free_gb for p in partitions] == [7.0]
    assert [g.idgame for g in games] == ['GAME01']
