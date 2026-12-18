#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Command assembly tests: the argv must match what core.py used to build.'''

import pytest

from wiithon_ng.tasks import (
    Invocation, JobKind, Priority, Task, Toolchain, UnsupportedOperation,
    build_invocation,
)

TOOLCHAIN = Toolchain(
    wbfs_app='/tools/wiithon_wrapper',
    wbfs_file='/tools/wiithon_wbfs_file',
    wwt='/tools/wiithon_wwt',
    wdf_to_iso='/tools/wiithon_wdf2iso',
    iso_to_wdf='/tools/wiithon_iso2wdf',
)


def test_list_and_df():
    assert build_invocation(TOOLCHAIN, JobKind.LIST,
                            ('/dev/sdb1',)).argv == (
        '/tools/wiithon_wrapper', '-p', '/dev/sdb1', 'ls')
    assert build_invocation(TOOLCHAIN, JobKind.DF,
                            ('/dev/sdb1',)).argv == (
        '/tools/wiithon_wrapper', '-p', '/dev/sdb1', 'df')


def test_rename_title_and_idgame():
    assert build_invocation(
        TOOLCHAIN, JobKind.RENAME_TITLE,
        ('/dev/sdb1', 'RMGE01', 'Metroid Prime 3')).argv == (
        '/tools/wiithon_wrapper', '-p', '/dev/sdb1', 'rename', 'RMGE01',
        'Metroid Prime 3')
    assert build_invocation(
        TOOLCHAIN, JobKind.RENAME_IDGAME,
        ('/dev/sdb1', 'RMGE01', 'RMGE02')).argv == (
        '/tools/wiithon_wrapper', '-p', '/dev/sdb1', 'rename_idgame',
        'RMGE01', 'RMGE02')


def test_delete():
    assert build_invocation(TOOLCHAIN, JobKind.DELETE,
                            ('/dev/sdb1', 'RMGE01')).argv == (
        '/tools/wiithon_wrapper', '-p', '/dev/sdb1', 'rm', 'RMGE01')


def test_add_dispatches_on_extension(tmp_path):
    iso = tmp_path / 'game.iso'
    wbfs = tmp_path / 'game.wbfs'
    wdf = tmp_path / 'game.wdf'
    for fichero in (iso, wbfs, wdf):
        fichero.write_bytes(b'x')

    assert build_invocation(TOOLCHAIN, JobKind.ADD,
                            ('/dev/sdb1', str(iso))).argv == (
        '/tools/wiithon_wrapper', '-p', '/dev/sdb1', 'add', str(iso))
    assert build_invocation(TOOLCHAIN, JobKind.ADD,
                            ('/dev/sdb1', str(wbfs))).argv == (
        '/tools/wiithon_wbfs_file', '-f', '/dev/sdb1', 'add_wbfs',
        str(wbfs))
    assert build_invocation(TOOLCHAIN, JobKind.ADD,
                            ('/dev/sdb1', str(wdf))).argv == (
        '/tools/wiithon_wwt', '-qP', 'ADD', '-p', '/dev/sdb1', str(wdf))


def test_add_rejects_unknown_formats_and_missing_files(tmp_path):
    raro = tmp_path / 'game.rar'
    raro.write_bytes(b'x')
    with pytest.raises(UnsupportedOperation):
        build_invocation(TOOLCHAIN, JobKind.ADD, ('/dev/sdb1', str(raro)))
    with pytest.raises(UnsupportedOperation):
        build_invocation(TOOLCHAIN, JobKind.ADD,
                         ('/dev/sdb1', str(tmp_path / 'gone.iso')))


def test_extract_builds_each_format_with_its_workdir(tmp_path):
    destino = str(tmp_path)
    assert build_invocation(
        TOOLCHAIN, JobKind.EXTRACT,
        ('/dev/sdb1', 'RMGE01', 'iso', destino, '')).argv == (
        '/tools/wiithon_wrapper', '-p', '/dev/sdb1', 'extract', 'RMGE01')
    assert build_invocation(
        TOOLCHAIN, JobKind.EXTRACT,
        ('/dev/sdb1', 'RMGE01', 'iso', destino, '')).cwd == destino

    invocacion = build_invocation(
        TOOLCHAIN, JobKind.EXTRACT,
        ('/dev/sdb1', 'RMGE01', 'wbfs', destino, 'wbfs'))
    assert invocacion.argv == (
        '/tools/wiithon_wbfs_file', '/dev/sdb1', 'extract_wbfs', 'RMGE01',
        '.', 'wbfs')
    assert invocacion.cwd == destino

    assert build_invocation(
        TOOLCHAIN, JobKind.EXTRACT,
        ('/dev/sdb1', 'RMGE01', 'wdf', destino, '')).argv == (
        '/tools/wiithon_wwt', 'EXTRACT', '-qP', '-p', '/dev/sdb1', '-oW',
        'RMGE01')


def test_extract_without_destination_runs_in_place():
    invocacion = build_invocation(
        TOOLCHAIN, JobKind.EXTRACT, ('/dev/sdb1', 'RMGE01', 'iso', '', ''))
    assert invocacion.cwd is None


def test_clone_uses_source_on_the_left_and_target_on_the_right():
    assert build_invocation(
        TOOLCHAIN, JobKind.CLONE,
        ('/dev/sdb1', 'RMGE01', '/dev/sdc1')).argv == (
        '/tools/wiithon_wrapper', '-p', '/dev/sdb1', 'clonar', 'RMGE01',
        '/dev/sdc1')


def test_format_is_limited_to_fat32_partitions():
    assert build_invocation(TOOLCHAIN, JobKind.FORMAT,
                            ('/dev/sdb1', 'fat32')).argv == (
        '/tools/wiithon_wrapper', '-p', '/dev/sdb1', 'formatear')
    with pytest.raises(UnsupportedOperation):
        build_invocation(TOOLCHAIN, JobKind.FORMAT, ('/dev/sdb1', 'wbfs'))


def test_convert_matrix(tmp_path):
    origen_iso = str(tmp_path / 'game.iso')
    origen_wbfs = str(tmp_path / 'game.wbfs')
    origen_wdf = str(tmp_path / 'game.wdf')
    salida = str(tmp_path / 'out')

    assert build_invocation(TOOLCHAIN, JobKind.CONVERT,
                            (origen_iso, 'wbfs', salida)) == Invocation(
        ('/tools/wiithon_wbfs_file', origen_iso, 'convert', salida))
    assert build_invocation(TOOLCHAIN, JobKind.CONVERT,
                            (origen_wbfs, 'iso', salida)) == Invocation(
        ('/tools/wiithon_wbfs_file', origen_wbfs, 'convert', salida))
    assert build_invocation(TOOLCHAIN, JobKind.CONVERT,
                            (origen_iso, 'wdf', salida)) == Invocation(
        ('/tools/wiithon_iso2wdf', '-oP', origen_iso, '-d',
         salida + '/game.wdf'))
    assert build_invocation(TOOLCHAIN, JobKind.CONVERT,
                            (origen_wdf, 'iso', salida)) == Invocation(
        ('/tools/wiithon_wdf2iso', '-oP', origen_wdf, '-d',
         salida + '/game.iso'))


def test_convert_rejects_the_unsupported_pairs(tmp_path):
    origen_wbfs = str(tmp_path / 'game.wbfs')
    with pytest.raises(UnsupportedOperation):
        build_invocation(TOOLCHAIN, JobKind.CONVERT,
                         (origen_wbfs, 'wdf', str(tmp_path)))


def test_task_fills_the_device_from_its_arguments():
    assert Task(JobKind.DELETE, ('/dev/sdb1', 'RMGE01')).device == '/dev/sdb1'
    assert Task(JobKind.CLONE,
                ('/dev/sdb1', 'RMGE01', '/dev/sdc1')).device == '/dev/sdc1'
    assert Task(JobKind.CONVERT, ('a.iso', 'wbfs', '/tmp')).device == ''
    assert Task(JobKind.LIST, ('/dev/sdb1',),
                device='/dev/sdx').device == '/dev/sdx'
    assert Task(JobKind.LIST, ('/dev/sdb1',),
                priority=Priority.HIGH).priority is Priority.HIGH
