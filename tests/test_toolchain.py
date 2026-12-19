#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Tests for the system-tool adapter (`wiithon_ng.services.toolchain`).

The module is the only place that knows how ``wwt``/``wit``/``wdf``/``bsdtar``
are installed, which package ships them, how their output is parsed and how
their exit codes map to success.  Everything here runs against fake
executables, so the suite works without the real tools.
'''

import os

import pytest

from wiithon_ng.services import toolchain


@pytest.fixture(autouse=True)
def _sin_herramientas(monkeypatch):
    '''Start every test without the host tools (see conftest isolate fixture).'''
    return monkeypatch


# ------------------------------------------------------------------ discovery

def test_find_prefers_the_environment_override(fake_tool, monkeypatch):
    falsa = fake_tool('sys.exit(0)\n', name='wwt')
    monkeypatch.setenv('WIITHON_NG_WWT', falsa)

    assert toolchain.find('wwt') == falsa
    assert toolchain.tool_available(falsa) is True


def test_find_ignores_an_override_that_is_not_executable(tmp_path):
    assert toolchain.find('wit') != str(tmp_path / 'missing')
    assert toolchain.Toolchain(wwt='', wit=str(tmp_path / 'missing'))\
        .available('wit') is False


def test_find_only_uses_the_environment_and_path(monkeypatch):
    '''No bundled helper is shipped any more, so PATH is the last resort.'''
    for variable in ('WIITHON_NG_WWT', 'WIITHON_NG_WIT'):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(toolchain.shutil, 'which',
                        lambda name: '/usr/bin/%s' % name)

    assert toolchain.find('wwt') == '/usr/bin/wwt'
    assert toolchain.find('wit') == '/usr/bin/wit'

    monkeypatch.setattr(toolchain.shutil, 'which', lambda _name: None)
    assert toolchain.find('wwt') == ''


def test_discover_reports_the_version_and_the_missing_subcommands(fake_tool):
    herramienta = fake_tool(
        "if '--version' in sys.argv:\n"
        "    print('wwt V03.04 r8204 x64')\n"
        "elif '-h' in sys.argv:\n"
        "    print('wwt: commands are ADD LIST EXTRACT')\n"
        "sys.exit(0)\n", name='wwt')

    info = toolchain.discover('wwt', herramienta)

    assert info.available is True
    assert info.ok is True
    assert info.version == 'wwt V03.04 r8204 x64'
    assert 'add' in info.capabilities
    assert 'extract' in info.capabilities
    assert 'format' in info.missing_capabilities
    assert info.error == ''


def test_discover_reports_a_broken_binary(fake_tool):
    herramienta = fake_tool(
        "print('cannot execute: wrong architecture', flush=True)\n"
        "sys.exit(126)\n", name='wdf')

    info = toolchain.discover('wdf', herramienta)

    assert info.available is True
    assert info.ok is False
    assert 'cannot execute' in info.error


def test_require_names_the_package_to_install(monkeypatch):
    monkeypatch.setattr(toolchain, 'find', lambda _name: '')
    monkeypatch.setattr(toolchain, 'distro_family', lambda: 'debian')

    with pytest.raises(toolchain.ToolNotAvailable) as error:
        toolchain.require('bsdtar')

    assert 'bsdtar' in str(error.value)
    assert 'libarchive-tools' in str(error.value)
    assert 'Debian' in str(error.value)


def test_install_hint_uses_the_detected_distribution(monkeypatch):
    monkeypatch.setattr(toolchain, 'distro_family', lambda: 'arch')
    assert toolchain.install_hint('wwt') == 'wit (Arch)'
    assert toolchain.install_hint('bsdtar') == 'libarchive (Arch)'

    monkeypatch.setattr(toolchain, 'distro_family', lambda: 'debian')
    assert toolchain.install_hint('wit') == 'wit (Debian)'
    assert toolchain.install_hint('bsdtar') == 'libarchive-tools (Debian)'

    monkeypatch.setattr(toolchain, 'distro_family', lambda: '')
    assert toolchain.install_hint('bsdtar') == (
        'Arch: libarchive, Debian: libarchive-tools')


def test_diagnostics_lists_every_tool_and_the_missing_ones(fake_tool):
    wwt = fake_tool(
        "if '--version' in sys.argv:\n"
        "    print('wwt V03.04')\n"
        "elif '-h' in sys.argv:\n"
        "    print('ADD EXTRACT FORMAT LIST REMOVE RENAME SETTITLE SPACE')\n"
        "sys.exit(0)\n", name='wwt')
    otros = fake_tool('sys.exit(0)\n', name='fake')
    chain = toolchain.Toolchain(wwt=wwt, wit=otros, wdf=otros, bsdtar='')

    informe = toolchain.diagnostics(chain)

    assert 'wwt: %s (wwt V03.04)' % wwt in informe
    assert 'bsdtar: missing; install' in informe
    assert 'libarchive' in informe


def test_diagnostics_points_out_an_incomplete_build(fake_tool):
    herramienta = fake_tool(
        "if '--version' in sys.argv:\n"
        "    print('wwt V01.00')\n"
        "elif '-h' in sys.argv:\n"
        "    print('ADD LIST')\n"
        "sys.exit(0)\n", name='wwt')

    informe = toolchain.diagnostics(
        toolchain.Toolchain(wwt=herramienta))

    assert 'missing commands: extract, format, remove' in informe


def test_toolchain_reports_what_is_missing(fake_tool, tmp_path):
    wwt = fake_tool('sys.exit(0)\n', name='wwt')
    chain = toolchain.Toolchain(wwt=wwt, bsdtar='', wit='', wdf='')

    assert chain.available('wwt') is True
    assert chain.require('wwt') == wwt
    assert set(chain.missing()) == {'wit', 'wdf', 'bsdtar'}
    assert str(tmp_path) not in chain.missing()


# -------------------------------------------------------------------- parsers

def test_parse_listing_accepts_the_wwt_long_format():
    juegos = toolchain.parse_listing([
        'ID6   MiB Reg.  Title',
        '---------------',
        'SMNE01  4608 EUR  New Super Mario Bros. Wii',
        'GAME02   512      Wii Sports',
        'Total: 2 games',
        '',
    ])

    assert [(j.idgame, j.title, j.size_gb) for j in juegos] == [
        ('SMNE01', 'New Super Mario Bros. Wii', 4.5),
        ('GAME02', 'Wii Sports', 0.5),
    ]


def test_parse_listing_still_accepts_the_legacy_wrapper_format():
    juegos = toolchain.parse_listing([
        'SMNE01;@;New Super Mario Bros. Wii;@;4.500000',
        'RZDE01;@;Zelda;@;3.25',
        'basura',
    ])

    assert [(j.idgame, j.title, j.size_gb) for j in juegos] == [
        ('SMNE01', 'New Super Mario Bros. Wii', 4.5),
        ('RZDE01', 'Zelda', 3.25),
    ]


def test_parse_listing_skips_lines_without_an_idgame():
    assert toolchain.parse_listing([
        'no id here',
        'SMNE0 4608 EUR Too short',
        'SMNE01  4608 EUR',
    ]) == ()


def test_parse_space_reads_the_wwt_line():
    espacio = toolchain.parse_space([
        'Total Used Free ...',
        '15360  3072  20%  12288  2/8  /dev/sdb1',
    ])

    assert espacio == toolchain.WbfsSpace(
        used_gb=3.0, free_gb=12.0, total_gb=15.0)


def test_parse_space_reads_the_legacy_line():
    espacio = toolchain.parse_space(['1.5G;@;2.5G;@;4.0G'])

    assert espacio == toolchain.WbfsSpace(
        used_gb=1.5, free_gb=2.5, total_gb=4.0)


def test_parse_space_returns_none_without_a_size_line():
    assert toolchain.parse_space([]) is None
    assert toolchain.parse_space(['no sizes here']) is None


# ---------------------------------------------------------------- exit codes

def test_exit_codes_map_to_success_and_messages():
    assert toolchain.is_success(0) is True
    assert toolchain.is_success(1) is True
    assert toolchain.is_success(toolchain.WARNING_MAX) is True
    assert toolchain.is_success(toolchain.WARNING_MAX + 1) is False
    assert toolchain.is_success(-9) is False

    assert toolchain.describe_exit(0) == 'exit code 0 (ok)'
    assert 'already exists' in toolchain.describe_exit(12)
    assert 'cannot create directory' in toolchain.describe_exit(15)
    assert toolchain.describe_exit(99) == 'unknown exit code 99'


# ------------------------------------------------------------- argv builders

def test_command_builders_use_the_wwt_syntax():
    assert toolchain.list_command('wwt', '/dev/sdb1') == (
        'wwt', '-p', '/dev/sdb1', '-H', '-l', 'ls')
    assert toolchain.space_command('wwt', '/dev/sdb1') == (
        'wwt', '-p', '/dev/sdb1', '-H', 'df')
    assert toolchain.add_command('wwt', '/dev/sdb1', '/tmp/a.iso') == (
        'wwt', '-p', '/dev/sdb1', '-qP', 'add', '/tmp/a.iso')
    assert toolchain.remove_command('wwt', '/dev/sdb1', 'SMNE01') == (
        'wwt', '-p', '/dev/sdb1', '-q', 'rm', 'SMNE01')
    assert toolchain.set_title_command(
        'wwt', '/dev/sdb1', 'SMNE01', 'New title') == (
        'wwt', '-p', '/dev/sdb1', '-q', 'settitle', 'SMNE01=New title')
    assert toolchain.rename_id_command(
        'wwt', '/dev/sdb1', 'SMNE01', 'SMNE02') == (
        'wwt', '-p', '/dev/sdb1', '-q', 'rename', 'SMNE01=SMNE02')


def test_extract_command_escapes_percent_and_creates_the_folder():
    argv = toolchain.extract_command(
        'wwt', '/dev/sdb1', 'SMNE01', '100% [SMNE01].wbfs', 'wbfs', '/tmp/out')

    assert argv == ('wwt', '-p', '/dev/sdb1', '-qP', 'extract', '--wbfs',
                    '-D', '/tmp/out', 'SMNE01=100%% [SMNE01].wbfs')
    with pytest.raises(ValueError):
        toolchain.extract_command('wwt', '/dev/sdb1', 'SMNE01', 'x', 'rar')


def test_wit_copy_command_and_its_overwrite_flag():
    assert toolchain.wit_copy_command(
        'wit', '/tmp/a.iso', '/tmp/b.wbfs') == (
        'wit', '-qP', 'copy', '/tmp/a.iso', '-d', '/tmp/b.wbfs')
    assert toolchain.wit_copy_command(
        'wit', '/tmp/a.iso', '/tmp/b.wbfs', overwrite=True) == (
        'wit', '-qP', '-o', 'copy', '/tmp/a.iso', '-d', '/tmp/b.wbfs')


def test_clone_commands_go_through_a_temporary_wdf(tmp_path):
    extraer, anadir = toolchain.clone_commands(
        'wwt', '/dev/sdb1', 'SMNE01', '/dev/sdc1', str(tmp_path))

    assert extraer == ('wwt', '-p', '/dev/sdb1', '-qP', 'extract', '--wdf',
                       '-D', str(tmp_path), 'SMNE01=SMNE01.wdf')
    assert anadir == ('wwt', '-p', '/dev/sdc1', '-qP', 'add',
                      os.path.join(str(tmp_path), 'SMNE01.wdf'))


# ------------------------------------------------------------- format safety

def test_format_command_requires_an_explicit_confirmation():
    with pytest.raises(ValueError) as error:
        toolchain.format_command('wwt', '/dev/sdb1')
    assert 'confirmation' in str(error.value)

    with pytest.raises(ValueError):
        toolchain.format_command('wwt', '/dev/sdb1', force=False)

    assert toolchain.format_command('wwt', '/dev/sdb1', force=True) == (
        'wwt', '-q', 'format', '/dev/sdb1', '--force')


def test_format_command_protects_relative_and_special_targets():
    for objetivo in ('', 'sdb1', '/dev', '/dev/null', '/dev/zero'):
        with pytest.raises(ValueError):
            toolchain.format_command('wwt', objetivo, force=True)


def test_format_command_accepts_an_image_file_for_isolated_tests(tmp_path):
    imagen = tmp_path / 'disk.img'
    imagen.write_bytes(b'\0' * 1024)

    assert toolchain.format_command('wwt', str(imagen), force=True)[-2:] == (
        str(imagen), '--force')


def test_format_command_rejects_a_path_that_is_not_a_device(tmp_path):
    with pytest.raises(ValueError) as error:
        toolchain.format_command(
            'wwt', str(tmp_path / 'missing.img'), force=True)
    assert 'not a /dev device or image file' in str(error.value)
