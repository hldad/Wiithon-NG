#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Guards the hard rule that the whole project is GTK-free.

Wiithon-NG 0.5 retired the GTK/CLI front-end, so no Python source of the
application (Qt shell, shared layer, tests and build scripts) may import
``gi``/``gtk``/``gobject``/``pango``/``gi_compat`` or the removed ``legacy``
package.  ``resources/nautilus-wiithon-ng-extension`` is a bundled GNOME desktop
integration, not part of the application, and is the only excluded tree.
'''

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_DIRS = {'__pycache__', '.git', '.pytest_cache', '.venv', 'node_modules'}
# GNOME Files extension shipped under resources/: it is a desktop integration,
# never imported by Wiithon-NG, and it does need PyGObject.
EXCLUDED_TREES = {'resources'}
GTK_MODULES = {'gi', 'gtk', 'gobject', 'pango', 'gi_compat'}
REMOVED_PACKAGE = 'legacy'
REMOVED_PATHS = (
    'legacy',
    'wiithon_ng_gtk.py',
    os.path.join('resources', 'glade'),
    'po',
    'debian',
    'python2_pkgs',
    'wiithon_extract.sh',
)
RETIRED_REFERENCES = (
    'wiithon_extract.sh',
    'python2_pkgs',
    'wiithon_ng_gtk',
    'wiithon-ng-gtk',
    'legacy/',
    'resources/glade',
    'po/man',
    'po/locale',
    'debian/control',
    'gi_compat',
    'python-gobject',
    'gir1.2-gtk',
    'gtk3',
)


def _sources():
    paths = []
    for path in sorted(ROOT.rglob('*.py')):
        relative = path.relative_to(ROOT)
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        if relative.parts and relative.parts[0] in EXCLUDED_TREES:
            continue
        paths.append(path)
    return paths


SOURCES = _sources()


def _imported_modules(source):
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module


def test_the_scan_reaches_the_whole_tree():
    names = {path.relative_to(ROOT).as_posix() for path in SOURCES}
    assert {
        'wiithon_ng.py', 'wiithon_ng/core/config.py',
        'wiithon_ng/core/util.py', 'wiithon_ng/core/xdg_paths.py',
        'wiithon_ng/core/wiitdb_schema.py', 'wiithon_ng/ui/main_window.py',
        'packaging/arch/make-srcinfo.py', 'tests/test_no_gtk_in_qt.py',
    } <= names


@pytest.mark.parametrize('path', SOURCES,
                         ids=lambda path: path.relative_to(ROOT).as_posix())
def test_sources_do_not_import_gtk(path):
    imports = list(_imported_modules(path.read_text(encoding='utf-8')))
    offenders = sorted({
        name for name in imports if name.split('.')[0] in GTK_MODULES})
    assert not offenders, '%s imports GTK modules: %s' % (
        path.relative_to(ROOT).as_posix(), offenders)


@pytest.mark.parametrize('path', SOURCES,
                         ids=lambda path: path.relative_to(ROOT).as_posix())
def test_sources_do_not_import_the_removed_legacy_package(path):
    imports = list(_imported_modules(path.read_text(encoding='utf-8')))
    offenders = sorted({
        name for name in imports if name.split('.')[0] == REMOVED_PACKAGE})
    assert not offenders, (
        '%s imports the removed GTK package: %s'
        % (path.relative_to(ROOT).as_posix(), offenders))


@pytest.mark.parametrize('relative', REMOVED_PATHS)
def test_the_retired_tree_is_gone(relative):
    assert not (ROOT / relative).exists(), (
        '%s should have been removed with the GTK front-end' % relative)


def test_no_packager_or_build_file_mentions_the_retired_entry_points():
    files = [
        ROOT / 'Makefile',
        ROOT / 'wiithon-ng.desktop',
        ROOT / 'packaging' / 'arch' / 'PKGBUILD',
        ROOT / 'packaging' / 'arch' / '.SRCINFO',
        ROOT / 'packaging' / 'debian' / 'build-deb.sh',
    ]
    files += sorted((ROOT / 'scripts').glob('*.sh'))
    for path in files:
        text = path.read_text(encoding='utf-8')
        for needle in RETIRED_REFERENCES:
            assert needle not in text, (
                '%s still references %s' % (path.relative_to(ROOT).as_posix(),
                                            needle))


def test_repository_imports_without_gtk(tmp_path):
    code = (
        'import importlib.abc, sys\n'
        'class Block(importlib.abc.MetaPathFinder):\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "gi" or name.startswith("gi.") '
        'or name == "gi_compat" or name == "legacy":\n'
        '            raise ImportError("GTK disabled for this test")\n'
        'sys.meta_path.insert(0, Block())\n'
        'from wiithon_ng.core import util, config\n'
        'import wiithon_ng.services.repository\n'
        'assert "gi" not in sys.modules\n'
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
