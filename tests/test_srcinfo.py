#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Evita que ``packaging/arch/.SRCINFO`` vuelva a quedarse atras respecto a
``PKGBUILD``.

El contenedor de CI es Ubuntu y no trae ``makepkg``; por eso el generador
``packaging/arch/make-srcinfo.py`` reproduce el orden de campos de pacman y es
la referencia local.  Cuando ``makepkg`` existe (Arch), el ultimo test compara
su salida real con el fichero versionado.
'''

import importlib.util
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ARCH_DIR = ROOT / 'packaging' / 'arch'
PKGBUILD = ARCH_DIR / 'PKGBUILD'
SRCINFO = ARCH_DIR / '.SRCINFO'
GENERATOR = ARCH_DIR / 'make-srcinfo.py'


def _generator():
    spec = importlib.util.spec_from_file_location('wiithon_ng_make_srcinfo',
                                                  GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _generated():
    return _generator().generate(PKGBUILD.read_text(encoding='utf-8'))


def test_srcinfo_is_in_sync_with_pkgbuild():
    assert SRCINFO.read_text(encoding='utf-8') == _generated(), (
        'regenera con `python3 packaging/arch/make-srcinfo.py --write` o '
        '`cd packaging/arch && makepkg --printsrcinfo > .SRCINFO`')


def test_srcinfo_declares_qt_runtime_dependencies():
    text = SRCINFO.read_text(encoding='utf-8')
    assert '\tdepends = pyside6\n' in text
    assert '\tdepends = systemd\n' in text
    assert '\tdepends = udev\n' not in text
    assert '\tinstall = wiithon-ng.install\n' in text
    assert 'PySide6' in text


def test_pkgbuild_still_builds_from_the_local_tree():
    '''Sin fuentes remotas: source/sha256sums deben seguir vacios.'''
    data = _generator().parse_pkgbuild(PKGBUILD.read_text(encoding='utf-8'))
    assert not data.get('source')
    assert not data.get('sha256sums')
    text = SRCINFO.read_text(encoding='utf-8')
    assert 'source =' not in text
    assert 'sha256sums =' not in text


@pytest.mark.skipif(shutil.which('makepkg') is None,
                    reason='makepkg is not installed')
def test_srcinfo_matches_makepkg(tmp_path):
    if os.geteuid() == 0:
        pytest.skip('makepkg refuses to run as root')
    shutil.copy(PKGBUILD, tmp_path / 'PKGBUILD')
    shutil.copy(ARCH_DIR / 'wiithon-ng.install', tmp_path / 'wiithon-ng.install')
    result = subprocess.run(['makepkg', '--printsrcinfo'], cwd=tmp_path,
                            capture_output=True, text=True, check=True)

    def normalize(text):
        return [line.rstrip() for line in text.splitlines()
                if line.strip() and not line.lstrip().startswith('#')]

    assert normalize(result.stdout) == normalize(SRCINFO.read_text(encoding='utf-8'))
