#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Tests for the in-memory filtering done by GameTableModel.'''

from dataclasses import dataclass

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from wiithon_ng.ui.models import GameTableModel  # noqa: E402


@dataclass(frozen=True)
class _Game:
    '''Stand-in for repository.GameInfo (kept local to avoid the GTK import).'''
    idgame: str
    title: str
    size_gb: float
    device: str
    cover_path: str = ''


GAMES = [
    _Game('RMCE01', 'Mario Kart Wii', 2.25, '/dev/sdb1'),
    _Game('RSPE01', 'Wii Sports', 1.5, '/dev/sdb1'),
    _Game('SMNE01', 'New Super Mario Bros. Wii', 3.0, '/dev/sdc1'),
]


@pytest.fixture()
def model(qapp):
    modelo = GameTableModel()
    modelo.set_games(GAMES)
    return modelo


def test_all_games_are_listed(model):
    assert model.rowCount() == 3
    assert model.columnCount() == 4


def test_text_filter_matches_title_case_insensitively(model):
    model.set_text_filter('MARIO')

    assert model.rowCount() == 2
    assert {model.game_at(0).idgame, model.game_at(1).idgame} == {'RMCE01', 'SMNE01'}


def test_text_filter_matches_idgame(model):
    model.set_text_filter('rspe')

    assert model.rowCount() == 1
    assert model.game_at(0).title == 'Wii Sports'


def test_device_and_text_filters_combine(model):
    model.set_device_filter('/dev/sdb1')
    model.set_text_filter('mario')

    assert model.rowCount() == 1
    assert model.game_at(0).title == 'Mario Kart Wii'


def test_clearing_filters_restores_every_game(model):
    model.set_device_filter('/dev/sdc1')
    model.set_text_filter('mario')
    assert model.rowCount() == 1

    model.set_text_filter('')
    model.set_device_filter('')

    assert model.rowCount() == 3
