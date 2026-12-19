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
    '''``doc/`` is release metadata only; ``LICENCIA`` went away in 0.12.1.'''
    names = sorted(path.name for path in (ROOT / 'doc').iterdir())
    assert names in (['REVISION', 'VERSION'],
                     ['README.md', 'REVISION', 'VERSION']), names


def test_only_the_translators_credit_survives_the_history_cleanup():
    '''0.12.1 deleted ``docs/history/`` and kept the translator credit.'''
    assert not (ROOT / 'docs' / 'history').exists()
    assert (ROOT / 'docs' / 'TRANSLATORS').is_file()
    assert not (ROOT / 'doc' / 'TRANSLATORS').exists()
    assert (ROOT / 'LICENSE').is_file()
    assert not (ROOT / 'doc' / 'LICENCIA').exists()


def test_pyproject_version_matches_doc_version():
    text = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    match = re.search(r'^version = "([^"]+)"$', text, re.MULTILINE)
    assert match, 'pyproject.toml has no static [project].version'
    version = subprocess.check_output(
        [sys.executable, str(ROOT / 'doc' / 'VERSION'),
         (ROOT / 'doc' / 'REVISION').read_text(encoding='utf-8').strip()],
        text=True).strip()
    assert match.group(1) == version


def test_source_tree_is_the_resource_root(monkeypatch):
    pytest.importorskip('PySide6', reason='resource assertion uses ui.models')
    from wiithon_ng.core import config, paths, util

    monkeypatch.setattr(paths, '_installed_version', lambda name='': '')
    expected = _expected_version_revision()

    assert Path(config.WIITHON_FILES) == ROOT
    assert Path(config.SCRIPTS_DIR) == ROOT / 'scripts'
    for retired in ('WBFS_APP', 'WBFS_FILE', 'WDF_TO_ISO', 'ISO_TO_WDF',
                    'UNRAR_APP', 'WWT'):
        assert not hasattr(config, retired), (
            'config.%s referenced a helper removed in 0.9.0' % retired)
    assert util.getVersionRevision() == expected


RESOURCE_ENTRIES = ('caratulas_fix', 'discos_fix', 'icons', 'imagenes')


def test_resource_tree_lives_under_resources():
    '''The bundle was renamed ``recursos/`` -> ``resources/`` in 0.9.2.'''
    pytest.importorskip('PySide6', reason='resource assertion uses ui.models')
    from wiithon_ng.core import config
    from wiithon_ng.ui.models import PLACEHOLDER_IMAGE

    resources = ROOT / 'resources'
    assert Path(config.WIITHON_FILES_RESOURCES) == resources
    assert Path(config.WIITHON_FILES_RESOURCES_IMAGENES) == resources / 'imagenes'
    assert Path(config.ICONO) == resources / 'icons' / 'wiithon-ng.png'
    assert Path(config.ICONO).is_file(), config.ICONO
    assert Path(PLACEHOLDER_IMAGE) == resources / 'imagenes' / 'caratula.png'
    assert Path(PLACEHOLDER_IMAGE).is_file(), PLACEHOLDER_IMAGE
    for name in RESOURCE_ENTRIES:
        assert (resources / name).exists(), name
    assert not (ROOT / 'recursos').exists(), (
        'the bundled assets live in resources/ since 0.9.2')
    assert not hasattr(config, 'WIITHON_FILES_RECURSOS')


def test_unused_theme_graphics_were_removed_in_0_12_1():
    '''0.12.1 keeps only the assets the Qt shell still reads.'''
    resources = ROOT / 'resources'
    for retired in ('donate.html', 'icons/wiithon-ng.xpm',
                    'imagenes/idle-icon.png', 'imagenes/loading.gif',
                    'imagenes/disco.png', 'imagenes/ranking/pegi.gif'):
        assert not (resources / retired).exists(), retired
    assert not list((resources / 'imagenes').glob('busy-icon*.png'))

    accesorios = sorted(path.name for path in
                        (resources / 'imagenes' / 'accesorio').glob('*.jpg'))
    assert len(accesorios) == 15, accesorios
    assert (ROOT / 'resources' / 'icons' / 'wiithon-ng.svg').is_file()
    assert (ROOT / 'resources' / 'icons' / 'wiithon-ng.png').is_file()


def test_prefix_candidates_keep_the_usr_share_fallback():
    '''``/usr/share/wiithon-ng`` is the system layout for site-packages.'''
    from wiithon_ng.core import paths

    assert list(paths._prefix_candidates('/usr')) == ['/usr/share/wiithon-ng']
    assert list(paths._prefix_candidates('/opt/wiithon')) == [
        '/opt/wiithon/share/wiithon-ng', '/usr/share/wiithon-ng']


def test_installed_application_layout_resolves_the_bundled_assets(tmp_path):
    '''PKGBUILD and build-deb.sh stage ``<prefix>/share/wiithon-ng`` as root.'''
    installed = tmp_path / 'prefix' / 'share' / 'wiithon-ng'
    shutil.copytree(ROOT / 'wiithon_ng', installed / 'wiithon_ng',
                    ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(ROOT / 'resources', installed / 'resources')
    (installed / 'scripts').mkdir()
    _copy_version_files(installed / 'doc')

    env = _isolated_env(tmp_path)
    env['PYTHONPATH'] = str(installed)
    code = (
        'import json, os\n'
        'from wiithon_ng.core import config, util, paths\n'
        'paths._installed_version = lambda package_name="": ""\n'
        'print(json.dumps({\n'
        '  "root": config.WIITHON_FILES,\n'
        '  "icon": config.ICONO,\n'
        '  "icon_exists": os.path.isfile(config.ICONO),\n'
        '  "placeholder": os.path.join(\n'
        '      config.WIITHON_FILES_RESOURCES_IMAGENES, "caratula.png"),\n'
        '  "placeholder_exists": os.path.isfile(os.path.join(\n'
        '      config.WIITHON_FILES_RESOURCES_IMAGENES, "caratula.png")),\n'
        '  "scripts": config.SCRIPTS_DIR,\n'
        '  "version": util.getVersionRevision(),\n'
        '}))\n')

    paths = _run_python(code, cwd=tmp_path, env=env)

    assert paths['root'] == str(installed)
    assert paths['icon'] == str(installed / 'resources' / 'icons'
                               / 'wiithon-ng.png')
    assert paths['icon_exists'] is True
    assert paths['placeholder'] == str(installed / 'resources' / 'imagenes'
                                       / 'caratula.png')
    assert paths['placeholder_exists'] is True
    assert paths['scripts'] == str(installed / 'scripts')
    assert tuple(paths['version']) == _expected_version_revision()


def test_resource_env_override_has_priority(tmp_path):
    from wiithon_ng.core.paths import resolve_resource_root

    explicit = tmp_path / 'explicit-resources'
    installed = tmp_path / 'prefix' / 'share' / 'wiithon-ng'
    (installed / 'resources').mkdir(parents=True)

    assert resolve_resource_root(
        environ={'WIITHON_NG_FILES': str(explicit)},
        prefix=str(tmp_path / 'prefix'),
        core_dir=str(ROOT / 'wiithon_ng' / 'core')) == str(explicit)


def test_package_adjacent_root_is_preferred_when_it_has_resources(tmp_path):
    from wiithon_ng.core.paths import resolve_resource_root

    package_root = tmp_path / 'share' / 'wiithon-ng'
    core_dir = package_root / 'wiithon_ng' / 'core'
    (package_root / 'resources').mkdir(parents=True)
    prefix = tmp_path / 'other-prefix'

    assert resolve_resource_root(
        environ={}, prefix=str(prefix),
        core_dir=str(core_dir)) == str(package_root)


def test_sys_prefix_share_is_used_for_a_site_packages_install(tmp_path):
    from wiithon_ng.core.paths import resolve_resource_root

    prefix = tmp_path / 'prefix'
    resource_root = prefix / 'share' / 'wiithon-ng'
    (resource_root / 'resources').mkdir(parents=True)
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
def test_package_import_never_initialises_legacy_storage(tmp_path, preset):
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
    assert not (profile / 'cache' / 'covers').exists()
    assert not (database_dir / 'wiithon-ng_db_ver-7.db').exists()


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
    (resource_root / 'resources').mkdir(parents=True)
    (resource_root / 'scripts').mkdir()
    _copy_version_files(resource_root / 'doc')

    env = _isolated_env(tmp_path)
    env['PYTHONPATH'] = str(site_packages)
    code = (
        'import json, sys\n'
        'sys.prefix = %r\n'
        'from wiithon_ng.core import config, util, paths\n'
        'paths._installed_version = lambda package_name="": ""\n'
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
