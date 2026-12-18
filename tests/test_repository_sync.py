#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Regression test for docs/TODO-pyside6.md section 9.

A detected partition whose ``ls`` command fails must keep the games already
stored in the database; only a successful listing may replace them.
'''

import pytest

from qt_app import repository
from qt_app.repository import PartitionInfo
from wiitdb_schema import Juego, Particion

DEVICE = '/dev/sdb1'


@pytest.fixture(autouse=True)
def biblioteca_vacia():
    with repository._session() as session:
        session.query(Juego).delete()
        session.query(Particion).delete()
    yield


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
