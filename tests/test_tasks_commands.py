#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Command assembly tests: the argv the system tools receive.

The Wiithon-NG helpers were replaced by ``wwt``/``wit``; this module pins the
command line (and therefore the behaviour) the task queue builds for every job
kind, including the multi-step clone and the explicit format confirmation.
'''

import os

import pytest

from wiithon_ng.services.tasks import (
    Invocation, JobKind, Priority, Task, Toolchain, UnsupportedOperation,
    build_invocations,
)
from wiithon_ng.services.tasks import build_invocation

TOOLCHAIN = Toolchain(
    wwt='/tools/wwt',
    wit='/tools/wit',
    wdf='/tools/wdf',
    bsdtar='/tools/bsdtar',
)


def test_list_and_df_are_machine_readable():
    assert build_invocation(TOOLCHAIN, JobKind.LIST,
                            ('/dev/sdb1',)).argv == (
        '/tools/wwt', '-p', '/dev/sdb1', '-H', '-l', 'ls')
    assert build_invocation(TOOLCHAIN, JobKind.DF,
                            ('/dev/sdb1',)).argv == (
        '/tools/wwt', '-p', '/dev/sdb1', '-H', 'df')
    assert build_invocation(TOOLCHAIN, JobKind.LIST,
                            ('/dev/sdb1',)).tool == 'wwt'


def test_rename_title_and_idgame():
    assert build_invocation(
        TOOLCHAIN, JobKind.RENAME_TITLE,
        ('/dev/sdb1', 'RMGE01', 'Metroid Prime 3')).argv == (
        '/tools/wwt', '-p', '/dev/sdb1', '-q', 'settitle',
        'RMGE01=Metroid Prime 3')
    assert build_invocation(
        TOOLCHAIN, JobKind.RENAME_IDGAME,
        ('/dev/sdb1', 'RMGE01', 'RMGE02')).argv == (
        '/tools/wwt', '-p', '/dev/sdb1', '-q', 'rename', 'RMGE01=RMGE02')


def test_delete():
    assert build_invocation(TOOLCHAIN, JobKind.DELETE,
                            ('/dev/sdb1', 'RMGE01')).argv == (
        '/tools/wwt', '-p', '/dev/sdb1', '-q', 'rm', 'RMGE01')


def test_add_uses_wwt_for_every_format(tmp_path):
    iso = tmp_path / 'game.iso'
    wbfs = tmp_path / 'game.wbfs'
    wdf = tmp_path / 'game.wdf'
    for fichero in (iso, wbfs, wdf):
        fichero.write_bytes(b'x')

    for fichero in (iso, wbfs, wdf):
        assert build_invocation(TOOLCHAIN, JobKind.ADD,
                                ('/dev/sdb1', str(fichero))).argv == (
            '/tools/wwt', '-p', '/dev/sdb1', '-qP', 'add', str(fichero))


def test_add_rejects_unknown_formats_and_missing_files(tmp_path):
    raro = tmp_path / 'game.rar'
    raro.write_bytes(b'x')
    with pytest.raises(UnsupportedOperation):
        build_invocation(TOOLCHAIN, JobKind.ADD, ('/dev/sdb1', str(raro)))
    with pytest.raises(UnsupportedOperation):
        build_invocation(TOOLCHAIN, JobKind.ADD,
                         ('/dev/sdb1', str(tmp_path / 'gone.iso')))


def test_extract_passes_the_predicted_name_and_destination(tmp_path):
    destino = str(tmp_path)

    invocacion = build_invocation(
        TOOLCHAIN, JobKind.EXTRACT,
        ('/dev/sdb1', 'RMGE01', 'iso', destino, '', 'Metroid_Prime.iso'))
    assert invocacion.argv == (
        '/tools/wwt', '-p', '/dev/sdb1', '-qP', 'extract', '--iso', '-D',
        destino, 'RMGE01=Metroid_Prime.iso')

    invocacion = build_invocation(
        TOOLCHAIN, JobKind.EXTRACT,
        ('/dev/sdb1', 'RMGE01', 'wbfs', destino, '-l f1',
         'RMGE01_Metroid.wbfs'))
    assert invocacion.argv == (
        '/tools/wwt', '-p', '/dev/sdb1', '-qP', 'extract', '--wbfs', '-D',
        destino, 'RMGE01=RMGE01_Metroid.wbfs')

    invocacion = build_invocation(
        TOOLCHAIN, JobKind.EXTRACT,
        ('/dev/sdb1', 'RMGE01', 'wdf', destino, ''))
    assert invocacion.argv == (
        '/tools/wwt', '-p', '/dev/sdb1', '-qP', 'extract', '--wdf', '-D',
        destino, 'RMGE01=RMGE01.wdf')


def test_extract_escapes_percent_signs_for_wwt(tmp_path):
    invocacion = build_invocation(
        TOOLCHAIN, JobKind.EXTRACT,
        ('/dev/sdb1', 'RMGE01', 'iso', str(tmp_path), '',
         '100%_Complete.iso'))
    assert invocacion.argv[-1] == 'RMGE01=100%%_Complete.iso'


def test_extract_without_destination_uses_the_current_folder():
    invocacion = build_invocation(
        TOOLCHAIN, JobKind.EXTRACT, ('/dev/sdb1', 'RMGE01', 'iso', '', ''))
    assert invocacion.argv[6] == '-D'
    assert invocacion.argv[7] == os.path.abspath('.')


def test_clone_is_two_wwt_steps_through_a_temporary_wdf(tmp_path):
    plan = build_invocations(TOOLCHAIN, JobKind.CLONE,
                             ('/dev/sdb1', 'RMGE01', '/dev/sdc1'),
                             temp_dir=str(tmp_path))
    assert [paso.argv for paso in plan] == [
        ('/tools/wwt', '-p', '/dev/sdb1', '-qP', 'extract', '--wdf', '-D',
         str(tmp_path), 'RMGE01=RMGE01.wdf'),
        ('/tools/wwt', '-p', '/dev/sdc1', '-qP', 'add',
         str(tmp_path / 'RMGE01.wdf')),
    ]
    assert all(paso.tool == 'wwt' for paso in plan)


def test_clone_without_a_temporary_folder_is_rejected():
    with pytest.raises(UnsupportedOperation):
        build_invocations(TOOLCHAIN, JobKind.CLONE,
                          ('/dev/sdb1', 'RMGE01', '/dev/sdc1'))


def test_format_needs_fat32_and_explicit_confirmation():
    assert build_invocation(TOOLCHAIN, JobKind.FORMAT,
                            ('/dev/sdb1', 'fat32', True)).argv == (
        '/tools/wwt', '-q', 'format', '/dev/sdb1', '--force')
    with pytest.raises(UnsupportedOperation):
        build_invocation(TOOLCHAIN, JobKind.FORMAT, ('/dev/sdb1', 'wbfs',
                                                     True))
    with pytest.raises(UnsupportedOperation):
        build_invocation(TOOLCHAIN, JobKind.FORMAT, ('/dev/sdb1', 'fat32'))


def test_format_refuses_a_relative_or_special_target():
    for objetivo in ('sdb1', '/dev/null', ''):
        with pytest.raises(ValueError):
            build_invocation(TOOLCHAIN, JobKind.FORMAT,
                             (objetivo, 'fat32', True))


def test_convert_matrix(tmp_path):
    origen_iso = str(tmp_path / 'game.iso')
    origen_wbfs = str(tmp_path / 'game.wbfs')
    origen_wdf = str(tmp_path / 'game.wdf')
    salida = str(tmp_path / 'out')

    assert build_invocation(TOOLCHAIN, JobKind.CONVERT,
                            (origen_iso, 'wbfs', salida)) == Invocation(
        ('/tools/wit', '-qP', 'copy', origen_iso, '-d',
         salida + '/game.wbfs'), tool='wit')
    assert build_invocation(TOOLCHAIN, JobKind.CONVERT,
                            (origen_wbfs, 'iso', salida)) == Invocation(
        ('/tools/wit', '-qP', 'copy', origen_wbfs, '-d',
         salida + '/game.iso'), tool='wit')
    assert build_invocation(TOOLCHAIN, JobKind.CONVERT,
                            (origen_iso, 'wdf', salida)) == Invocation(
        ('/tools/wit', '-qP', 'copy', origen_iso, '-d',
         salida + '/game.wdf'), tool='wit')
    assert build_invocation(TOOLCHAIN, JobKind.CONVERT,
                            (origen_wdf, 'iso', salida)) == Invocation(
        ('/tools/wit', '-qP', 'copy', origen_wdf, '-d',
         salida + '/game.iso'), tool='wit')


def test_convert_uses_the_predicted_output_path_and_overwrite(tmp_path):
    origen = str(tmp_path / 'game.iso')
    salida = str(tmp_path / 'out')
    esperado = str(tmp_path / 'out' / 'Metroid [RMGE01]' / 'RMGE01.wbfs')

    assert build_invocation(
        TOOLCHAIN, JobKind.CONVERT,
        (origen, 'wbfs', salida, True, esperado)).argv == (
        '/tools/wit', '-qP', '-o', 'copy', origen, '-d', esperado)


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
