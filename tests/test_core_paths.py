#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Tests for the package move and read-only resource-root resolution.'''

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MOVED_MODULES = ('config.py', 'util.py', 'wiitdb_schema.py', 'xdg_paths.py')
HISTORICAL_DOCS = (
    'CARACTERISTICAS', 'CHANGELOG', 'DEPS.txt', 'INSTALAR', 'LEEME', 'LINKS',
    'MANUAL', 'NOVEDADES', 'PROCESO_NUEVO_IDIOMA',
    'PROCESO_WBFS_FILE_ADAPTACION', 'TRANSLATORS')


def _copy_version_files(destination):
    destination.mkdir(parents=True, exist_ok=True)
    for name in ('VERSION', 'REVISION'):
        shutil.copyfile(ROOT / 'doc' / name, destination / name)


def _run_python(code, *, cwd, env):
    result = subprocess.run(
        [sys.executable, '-c', code], cwd=str(cwd), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _isolated_env(tmp_path):
    env = dict(os.environ)
    env.update({
        'HOME': str(tmp_path / 'home'),
        'WIITHON_NG_HOME': str(tmp_path / 'profile'),
        'WIITHON_NG_CONFIG_AUTOINIT': '0',
    })
    env.pop('WIITHON_NG_FILES', None)
    env.pop('WIITHON_NG_SCRIPTS_DIR', None)
    return env


@pytest.mark.parametrize('name', MOVED_MODULES)
def test_shared_modules_only_exist_inside_core(name):
    assert not (ROOT / name).exists(), '%s must not remain at the root' % name
    assert (ROOT / 'wiithon_ng' / 'core' / name).is_file()


def _expected_version_revision():
    revision = (ROOT / 'doc' / 'REVISION').read_text(encoding='utf-8').strip()
    version = subprocess.check_output(
        [sys.executable, str(ROOT / 'doc' / 'VERSION'), revision],
        text=True).strip()
    if '-' in version:
        return tuple(version.split('-', 1))
    return version, ''


def test_doc_keeps_only_release_metadata():
    '''``doc/`` is release metadata; the Spanish history lives in docs/history.'''
    assert sorted(path.name for path in (ROOT / 'doc').iterdir()) == [
        'LICENCIA', 'REVISION', 'VERSION']


def test_historical_docs_live_under_docs_history():
    history = ROOT / 'docs' / 'history'
    for name in HISTORICAL_DOCS:
        assert (history / name).is_file(), name
        assert not (ROOT / 'doc' / name).exists(), name


def test_pyproject_version_matches_doc_version():
    text = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    match = re.search(r'^version = "([^"]+)"$', text, re.MULTILINE)
    assert match, 'pyproject.toml has no static [project].version'
    version = subprocess.check_output(
        [sys.executable, str(ROOT / 'doc' / 'VERSION'),
         (ROOT / 'doc' / 'REVISION').read_text(encoding='utf-8').strip()],
        text=True).strip()
    assert match.group(1) == version


def test_source_tree_is_the_resource_root():
    from wiithon_ng.core import config, util

    expected = _expected_version_revision()

    assert Path(config.WIITHON_FILES) == ROOT
    assert Path(config.SCRIPTS_DIR) == ROOT / 'scripts'
    for retired in ('WBFS_APP', 'WBFS_FILE', 'WDF_TO_ISO', 'ISO_TO_WDF',
                    'UNRAR_APP', 'WWT'):
        assert not hasattr(config, retired), (
            'config.%s referenced a helper removed in 0.9.0' % retired)
    assert util.getVersionRevision() == expected


def test_resource_env_override_has_priority(tmp_path):
    from wiithon_ng.core.paths import resolve_resource_root

    explicit = tmp_path / 'explicit-resources'
    installed = tmp_path / 'prefix' / 'share' / 'wiithon-ng'
    (installed / 'recursos').mkdir(parents=True)

    assert resolve_resource_root(
        environ={'WIITHON_NG_FILES': str(explicit)},
        prefix=str(tmp_path / 'prefix'),
        core_dir=str(ROOT / 'wiithon_ng' / 'core')) == str(explicit)


def test_package_adjacent_root_is_preferred_when_it_has_resources(tmp_path):
    from wiithon_ng.core.paths import resolve_resource_root

    package_root = tmp_path / 'share' / 'wiithon-ng'
    core_dir = package_root / 'wiithon_ng' / 'core'
    (package_root / 'recursos').mkdir(parents=True)
    prefix = tmp_path / 'other-prefix'

    assert resolve_resource_root(
        environ={}, prefix=str(prefix),
        core_dir=str(core_dir)) == str(package_root)


def test_sys_prefix_share_is_used_for_a_site_packages_install(tmp_path):
    from wiithon_ng.core.paths import resolve_resource_root

    prefix = tmp_path / 'prefix'
    resource_root = prefix / 'share' / 'wiithon-ng'
    (resource_root / 'recursos').mkdir(parents=True)
    core_dir = prefix / 'lib' / 'python3.13' / 'site-packages' / 'wiithon_ng' / 'core'

    assert resolve_resource_root(
        environ={}, prefix=str(prefix),
        core_dir=str(core_dir)) == str(resource_root)


def test_wiithon_files_env_override_controls_all_anchors(tmp_path):
    resource_root = tmp_path / 'override'
    (resource_root / 'scripts').mkdir(parents=True)
    _copy_version_files(resource_root / 'doc')
    env = _isolated_env(tmp_path)
    env['WIITHON_NG_FILES'] = str(resource_root)
    env['PYTHONPATH'] = str(ROOT)

    paths = _run_python(
        'import json\n'
        'from wiithon_ng.core import config, util\n'
        'print(json.dumps({\n'
        '  "root": config.WIITHON_FILES,\n'
        '  "scripts": config.SCRIPTS_DIR,\n'
        '  "detector": config.DETECTOR_WBFS,\n'
        '  "version": util.getVersionRevision(),\n'
        '}))\n',
        cwd=tmp_path, env=env)

    expected = _expected_version_revision()
    assert paths['root'] == str(resource_root)
    assert paths['scripts'] == str(resource_root / 'scripts')
    assert paths['detector'] == str(resource_root / 'scripts'
                                    / 'wiithon_autodetectar.sh')
    assert tuple(paths['version']) == expected


def test_version_falls_back_to_prefix_share_doc(tmp_path, monkeypatch):
    from wiithon_ng.core.paths import read_version_revision

    prefix = tmp_path / 'prefix'
    resource_root = prefix / 'share' / 'wiithon-ng'
    doc_dir = prefix / 'share' / 'doc' / 'wiithon-ng'
    _copy_version_files(doc_dir)
    # A custom Makefile PREFIX (for example /usr/local) need not be Python's
    # sys.prefix, so the resource-root prefix must be considered too.
    monkeypatch.setattr(sys, 'prefix', '/usr')

    assert tuple(read_version_revision(str(resource_root))) == (
        _expected_version_revision())


@pytest.mark.parametrize('preset', [None, '1'], ids=['unset', 'enabled'])
def test_qt_package_disables_legacy_config_side_effects_before_import(
        tmp_path, preset):
    profile = tmp_path / 'profile'
    database_dir = profile / 'data' / 'bdd'
    database_dir.mkdir(parents=True)
    legacy_db = database_dir / 'wiithon-ng_db_ver-6.db'
    legacy_db.write_bytes(b'keep')
    env = _isolated_env(tmp_path)
    if preset is None:
        env.pop('WIITHON_NG_CONFIG_AUTOINIT', None)
    else:
        env['WIITHON_NG_CONFIG_AUTOINIT'] = preset
    env['WIITHON_NG_HOME'] = str(profile)
    env['PYTHONPATH'] = str(ROOT)

    result = subprocess.run(
        [sys.executable, '-c',
         'import wiithon_ng\n'
         'from wiithon_ng.core import config\n'
         'assert config.AUTOINIT is False\n'],
        cwd=str(tmp_path), env=env, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, universal_newlines=True, timeout=60)

    assert result.returncode == 0, result.stderr
    assert legacy_db.read_bytes() == b'keep'
    assert (profile / 'cache' / 'covers').is_dir()


def test_installed_site_packages_layout_uses_prefix_share(tmp_path):
    prefix = tmp_path / 'prefix'
    site_packages = prefix / 'lib' / 'python3.13' / 'site-packages'
    package = site_packages / 'wiithon_ng'
    core = package / 'core'
    core.mkdir(parents=True)
    shutil.copyfile(ROOT / 'wiithon_ng' / '__init__.py',
                    package / '__init__.py')
    for source in (ROOT / 'wiithon_ng' / 'core').glob('*.py'):
        shutil.copyfile(source, core / source.name)

    resource_root = prefix / 'share' / 'wiithon-ng'
    (resource_root / 'recursos').mkdir(parents=True)
    (resource_root / 'scripts').mkdir()
    _copy_version_files(resource_root / 'doc')

    env = _isolated_env(tmp_path)
    env['PYTHONPATH'] = str(site_packages)
    code = (
        'import json, sys\n'
        'sys.prefix = %r\n'
        'from wiithon_ng.core import config, util\n'
        'print(json.dumps({\n'
        '  "root": config.WIITHON_FILES,\n'
        '  "scripts": config.SCRIPTS_DIR,\n'
        '  "version": util.getVersionRevision(),\n'
        '}))\n' % str(prefix)
    )

    paths = _run_python(code, cwd=tmp_path, env=env)

    assert paths['root'] == str(resource_root)
    assert paths['scripts'] == str(resource_root / 'scripts')
    assert tuple(paths['version']) == _expected_version_revision()
