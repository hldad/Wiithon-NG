#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Guards the hard rule that the Qt side never imports GTK.

`util.py` loads GTK lazily, so importing `wiithon_ng.repository` (and therefore the
whole Qt shell) must work on hosts without PyGObject/GTK3 installed.
'''

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
QT_SOURCES = sorted((ROOT / 'wiithon_ng').glob('*.py')) + [ROOT / 'wiithon_ng.py']
GTK_MODULES = {'gi', 'gtk', 'gobject', 'pango', 'gi_compat'}
LEGACY_PACKAGE = 'legacy'


def _imported_modules(source):
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module


@pytest.mark.parametrize('path', QT_SOURCES, ids=lambda path: path.name)
def test_qt_sources_do_not_import_gtk(path):
    imports = list(_imported_modules(path.read_text(encoding='utf-8')))
    offenders = sorted({
        name for name in imports if name.split('.')[0] in GTK_MODULES})
    assert not offenders, '%s imports GTK modules: %s' % (path.name, offenders)


@pytest.mark.parametrize('path', QT_SOURCES, ids=lambda path: path.name)
def test_qt_sources_do_not_import_the_legacy_package(path):
    imports = list(_imported_modules(path.read_text(encoding='utf-8')))
    offenders = sorted({
        name for name in imports if name.split('.')[0] == LEGACY_PACKAGE})
    assert not offenders, (
        '%s imports the legacy GTK package: %s' % (path.name, offenders))


def test_repository_imports_without_gtk(tmp_path):
    code = (
        'import importlib.abc, sys\n'
        'class Block(importlib.abc.MetaPathFinder):\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "gi" or name.startswith("gi.") '
        'or name == "gi_compat":\n'
        '            raise ImportError("GTK disabled for this test")\n'
        'sys.meta_path.insert(0, Block())\n'
        'import wiithon_ng.repository\n'
    )
    env = dict(
        os.environ, HOME=str(tmp_path),
        XDG_CONFIG_HOME=str(tmp_path / '.config'),
        XDG_DATA_HOME=str(tmp_path / '.local' / 'share'),
        XDG_CACHE_HOME=str(tmp_path / '.cache'),
        XDG_STATE_HOME=str(tmp_path / '.local' / 'state'),
        XDG_RUNTIME_DIR=str(tmp_path / 'runtime'), PYTHONPATH=str(ROOT))
    env.pop('WIITHON_NG_HOME', None)
    resultado = subprocess.run(
        [sys.executable, '-c', code], cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, timeout=60)
    assert resultado.returncode == 0, resultado.stderr
