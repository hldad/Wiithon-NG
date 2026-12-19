#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Parsing tests for the ``;@;`` helpers and the progress heuristic.'''

import pytest

from wiithon_ng.services.progress import (
    DiskUsage, GameRecord, MalformedOutput, Progress, parse_df,
    parse_game_line, parse_ls, parse_progress, split_fields,
)


def test_split_fields_strips_every_value():
    assert split_fields(' GAME01 ;@; Some title ;@; 1.5 ') == [
        'GAME01', 'Some title', '1.5']


def test_parse_df_returns_three_sizes():
    assert parse_df('1,5;@;3.2G;@;4.7') == DiskUsage(1.5, 3.2, 4.7)


def test_parse_df_rejects_wrong_field_count():
    with pytest.raises(MalformedOutput):
        parse_df('1.5;@;3.2')


def test_parse_game_line_matches_the_old_tres_campos_rule():
    assert parse_game_line('RMGE01;@;Metroid Prime 3;@;4.2') == GameRecord(
        'RMGE01', 'Metroid Prime 3', 4.2)


def test_parse_game_line_rejects_missing_size():
    with pytest.raises(MalformedOutput):
        parse_game_line('RMGE01;@;Metroid Prime 3')


def test_parse_ls_skips_broken_records():
    juegos = parse_ls([
        'RMGE01;@;Metroid Prime 3;@;4.2',
        '',
        'garbage line',
        'RSBE01;@;Smash Bros;@;7,9',
    ])
    assert [juego.idgame for juego in juegos] == ['RMGE01', 'RSBE01']
    assert juegos[1].size_gb == 7.9


@pytest.mark.parametrize('linea, esperado', [
    ('Copying 45.5%', 45.5),
    (' 100% done', 100.0),
    ('progress: 0,5%', 0.5),
    ('150%', 100.0),
    ('no numbers here', None),
    ('', None),
])
def test_parse_progress(linea, esperado):
    progreso = parse_progress(linea)
    if esperado is None:
        assert progreso is None
    else:
        assert isinstance(progreso, Progress)
        assert progreso.percent == esperado


def test_parse_progress_keeps_the_original_line():
    assert parse_progress('extract 10%').message == 'extract 10%'
