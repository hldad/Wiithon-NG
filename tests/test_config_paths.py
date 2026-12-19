#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''XDG base-directory resolution and derived Wiithon-NG paths.

Every resolver test clears the application override and all XDG variables,
then supplies isolated temporary locations.  The session-wide conftest also
redirects HOME, XDG_CONFIG_HOME, XDG_DATA_HOME, XDG_CACHE_HOME, XDG_STATE_HOME
and WIITHON_NG_HOME before project modules are imported, so the real
``~/.config``, ``~/.cache`` and ``~/.local`` are never read or written.
'''

import json
import os
import pwd
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from wiithon_ng.core import config
from wiithon_ng.services import covers

APP_DIR = 'wiithon-ng'
ROOT = Path(__file__).resolve().parents[1]

XDG_CASES = (
    ('config', 'XDG_CONFIG_HOME', ('.config',)),
    ('data', 'XDG_DATA_HOME', ('.local', 'share')),
    ('cache', 'XDG_CACHE_HOME', ('.cache',)),
    ('state', 'XDG_STATE_HOME', ('.local', 'state')),
)
XDG_ENV_VARS = tuple(case[1] for case in XDG_CASES) + ('XDG_RUNTIME_DIR',)


@pytest.fixture()
def path_env(monkeypatch, tmp_path):
    '''Provide an isolated HOME and no application/XDG overrides.'''
    monkeypatch.delenv('WIITHON_NG_HOME', raising=False)
    for name in XDG_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setenv('HOME', str(home))
    return home


def _default_root(home, default_parts):
    return home.joinpath(*default_parts) / APP_DIR


def _run_config(home, extra_env, code):
    env = {
        key: value for key, value in os.environ.items()
        if key not in XDG_ENV_VARS + ('WIITHON_NG_HOME',)
    }
    env.update({
        'HOME': str(home),
        'WIITHON_NG_CONFIG_AUTOINIT': '0',
        'PYTHONPATH': str(ROOT) + os.pathsep + env.get('PYTHONPATH', ''),
    })
    env.update(extra_env)
    result = subprocess.run(
        [sys.executable, '-c', code], cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return result


def _run_config_json(home, extra_env, code):
    return json.loads(_run_config(home, extra_env, code).stdout)


@pytest.mark.parametrize('kind,env_name,default_parts', XDG_CASES,
                         ids=[case[0] for case in XDG_CASES])
def test_absolute_xdg_dir_is_used(
        path_env, monkeypatch, tmp_path, kind, env_name, default_parts):
    xdg_home = tmp_path / ('xdg-' + kind)
    monkeypatch.setenv(env_name, str(xdg_home))

    expected = xdg_home / APP_DIR
    assert config.resolve_xdg_dir(kind) == str(expected)
    assert getattr(config, 'resolve_%s_dir' % kind)() == str(expected)


@pytest.mark.parametrize('kind,env_name,default_parts', XDG_CASES,
                         ids=[case[0] for case in XDG_CASES])
@pytest.mark.parametrize('xdg_value', ['', 'relative/path'],
                         ids=['empty', 'relative'])
def test_invalid_xdg_dir_falls_back_to_home(
        path_env, monkeypatch, kind, env_name, default_parts, xdg_value):
    monkeypatch.setenv(env_name, xdg_value)

    assert config.resolve_xdg_dir(kind) == str(
        _default_root(path_env, default_parts))


@pytest.mark.parametrize('kind,env_name,default_parts', XDG_CASES,
                         ids=[case[0] for case in XDG_CASES])
def test_unset_xdg_dir_uses_xdg_default(
        path_env, kind, env_name, default_parts):
    assert config.resolve_xdg_dir(kind) == str(
        _default_root(path_env, default_parts))


@pytest.mark.parametrize('kind,env_name,default_parts', XDG_CASES,
                         ids=[case[0] for case in XDG_CASES])
def test_missing_home_uses_path_home(
        path_env, monkeypatch, tmp_path, kind, env_name, default_parts):
    fallback_home = tmp_path / 'path-home'
    monkeypatch.delenv('HOME')
    monkeypatch.setattr(
        Path, 'home', classmethod(lambda cls: fallback_home))

    assert config.resolve_xdg_dir(kind) == str(
        _default_root(fallback_home, default_parts))


@pytest.mark.parametrize('kind,env_name,default_parts', XDG_CASES,
                         ids=[case[0] for case in XDG_CASES])
def test_empty_home_uses_account_database_home(
        path_env, monkeypatch, tmp_path, kind, env_name, default_parts):
    account_home = tmp_path / 'account-home'
    monkeypatch.setenv('HOME', '')
    monkeypatch.setattr(
        pwd, 'getpwuid',
        lambda uid: SimpleNamespace(pw_dir=str(account_home)))

    assert config.resolve_xdg_dir(kind) == str(
        _default_root(account_home, default_parts))


@pytest.mark.parametrize('kind', [case[0] for case in XDG_CASES] + ['runtime'])
def test_wiithon_ng_home_is_a_single_root_override(
        path_env, monkeypatch, tmp_path, kind):
    override = tmp_path / 'explicit-home'
    monkeypatch.setenv('WIITHON_NG_HOME', str(override))
    for env_name in XDG_ENV_VARS:
        monkeypatch.setenv(env_name, str(tmp_path / ('ignored-' + env_name)))

    assert config.resolve_xdg_dir(kind) == str(override / kind)


@pytest.mark.parametrize('override', ['', 'relative/root'],
                         ids=['empty', 'relative'])
def test_invalid_application_override_does_not_replace_xdg(
        path_env, monkeypatch, override):
    monkeypatch.setenv('WIITHON_NG_HOME', override)

    assert config.resolve_config_dir() == str(
        path_env / '.config' / APP_DIR)


def test_unknown_xdg_kind_is_rejected(path_env):
    with pytest.raises(ValueError):
        config.resolve_xdg_dir('unknown')


def test_absolute_xdg_runtime_dir_is_used(path_env, monkeypatch, tmp_path):
    runtime_home = tmp_path / 'xdg-runtime'
    monkeypatch.setenv('XDG_RUNTIME_DIR', str(runtime_home))

    expected = runtime_home / APP_DIR
    assert config.resolve_runtime_dir() == str(expected)
    assert config.resolve_xdg_dir('runtime') == str(expected)


@pytest.mark.parametrize('runtime_value', [None, '', 'relative/runtime'],
                         ids=['unset', 'empty', 'relative'])
def test_runtime_without_valid_xdg_dir_falls_back_to_cache(
        path_env, monkeypatch, runtime_value):
    if runtime_value is None:
        monkeypatch.delenv('XDG_RUNTIME_DIR', raising=False)
    else:
        monkeypatch.setenv('XDG_RUNTIME_DIR', runtime_value)

    assert config.resolve_runtime_dir() == os.path.join(
        config.resolve_cache_dir(), 'runtime')


def test_legacy_directory_is_never_used(path_env):
    legacy = path_env / '.wiithon-ng'
    legacy.mkdir()

    for kind, _env_name, default_parts in XDG_CASES:
        assert Path(config.resolve_xdg_dir(kind)) != legacy
    assert Path(config.resolve_runtime_dir()) != legacy


def test_imported_paths_use_each_xdg_base(tmp_path):
    home = tmp_path / 'home'
    home.mkdir()
    xdg = {
        name: str(tmp_path / kind)
        for kind, name, _default_parts in XDG_CASES
    }
    xdg['XDG_RUNTIME_DIR'] = str(tmp_path / 'runtime')
    code = (
        'import json\n'
        'from wiithon_ng.core import config\n'
        'from wiithon_ng.services import repository\n'
        'repository.initialize()\n'
        'print(json.dumps({\n'
        '  "config": config.CONFIG_DIR,\n'
        '  "data": config.DATA_DIR,\n'
        '  "cache": config.CACHE_DIR,\n'
        '  "state": config.STATE_DIR,\n'
        '  "runtime": config.RUNTIME_DIR,\n'
        '  "db_dir": config.HOME_WIITHON_BDD,\n'
        '  "db_file": config.HOME_WIITHON_BDD_BDD,\n'
        '  "logs": config.HOME_WIITHON_LOGS,\n'
        '  "art": config.HOME_WIITHON_CARATULAS,\n'
        '  "uri": config.URI_ENGINE,\n'
        '  "engine_url": str(repository._engine.url),\n'
        '}))\n'
    )

    paths = _run_config_json(home, xdg, code)

    config_base = Path(xdg['XDG_CONFIG_HOME']) / APP_DIR
    data_base = Path(xdg['XDG_DATA_HOME']) / APP_DIR
    cache_base = Path(xdg['XDG_CACHE_HOME']) / APP_DIR
    state_base = Path(xdg['XDG_STATE_HOME']) / APP_DIR
    runtime_base = Path(xdg['XDG_RUNTIME_DIR']) / APP_DIR
    assert Path(paths['config']) == config_base
    assert Path(paths['data']) == data_base
    assert Path(paths['cache']) == cache_base
    assert Path(paths['state']) == state_base
    assert Path(paths['runtime']) == runtime_base
    assert Path(paths['db_dir']) == data_base / 'bdd'
    assert Path(paths['db_file']) == (
        data_base / 'bdd' / 'wiithon-ng_db_ver-7.db')
    assert Path(paths['logs']) == state_base / 'logs'
    assert Path(paths['art']) == cache_base / 'caratulas'
    assert paths['uri'] == 'sqlite:///' + paths['db_file']
    assert paths['engine_url'].split('?', 1)[0] == \
        'sqlite:///' + paths['db_file']


def test_database_url_preserves_question_mark_in_path(tmp_path):
    home = tmp_path / 'home'
    home.mkdir()
    data_home = tmp_path / 'data?with#special'
    code = (
        'import json\n'
        'from wiithon_ng.core import config\n'
        'from wiithon_ng.services import repository\n'
        'repository.initialize()\n'
        'print(json.dumps({\n'
        '  "db_file": config.HOME_WIITHON_BDD_BDD,\n'
        '  "engine_database": repository._engine.url.database,\n'
        '}))\n'
    )

    paths = _run_config(
        home, {'XDG_DATA_HOME': str(data_home)}, code)
    result = json.loads(paths.stdout)

    expected = data_home / APP_DIR / 'bdd' / 'wiithon-ng_db_ver-7.db'
    assert Path(result['db_file']) == expected
    assert Path(result['engine_database']) == expected


def test_cover_caches_use_xdg_cache_base():
    expected = os.path.join(config.CACHE_DIR, 'covers')

    assert covers.CoverCache(fetcher=lambda request: None).root == expected
    from wiithon_ng.ui import cover_ui
    assert cover_ui.DEFAULT_COVER_CACHE == expected


def test_creating_directories_creates_all_xdg_locations(tmp_path):
    home = tmp_path / 'new-home'
    home.mkdir()
    code = ('from wiithon_ng.core import config; '
            'config.inicializar_almacenamiento(False, False)\n')

    _run_config(home, {}, code)

    config_base = home / '.config' / APP_DIR
    data_base = home / '.local' / 'share' / APP_DIR
    cache_base = home / '.cache' / APP_DIR
    state_base = home / '.local' / 'state' / APP_DIR
    assert (config_base).is_dir()
    assert (data_base / 'bdd').is_dir()
    assert (cache_base / 'caratulas' / '3d').is_dir()
    assert (cache_base / 'discos' / 'custom').is_dir()
    assert (cache_base / 'covers').is_dir()
    assert (cache_base / 'runtime').is_dir()
    assert (state_base / 'logs').is_dir()
    assert not (home / '.wiithon-ng').exists()


def test_runtime_without_home_uses_path_home_cache(
        path_env, monkeypatch, tmp_path):
    fallback_home = tmp_path / 'path-home'
    monkeypatch.delenv('HOME')
    monkeypatch.delenv('XDG_RUNTIME_DIR', raising=False)
    monkeypatch.setattr(
        Path, 'home', classmethod(lambda cls: fallback_home))

    assert config.resolve_runtime_dir() == str(
        fallback_home / '.cache' / APP_DIR / 'runtime')


def test_legacy_constants_remain_aliases_for_existing_callers():
    assert config.HOME_WIITHON == config.DATA_DIR
    assert config.HOME_WIITHON_CONFIG == config.CONFIG_DIR
    assert config.HOME_WIITHON_DATA == config.DATA_DIR
    assert config.HOME_WIITHON_CACHE == config.CACHE_DIR
    assert config.HOME_WIITHON_STATE == config.STATE_DIR
    assert config.HOME_WIITHON_RUNTIME == config.RUNTIME_DIR
    assert config.HOME_WIITHON_BDD == os.path.join(
        config.DATA_DIR, 'bdd')
    assert config.HOME_WIITHON_LOGS == os.path.join(
        config.STATE_DIR, 'logs')
    assert config.HOME_WIITHON_LOGS_PROCESO == os.path.join(
        config.STATE_DIR, 'logs', 'proceso.log')
    assert config.HOME_WIITHON_CARATULAS == os.path.join(
        config.CACHE_DIR, 'caratulas')
    assert config.HOME_WIITHON_DISCOS == os.path.join(
        config.CACHE_DIR, 'discos')
    assert config.HOME_WIITHON_COVER_CACHE == os.path.join(
        config.CACHE_DIR, 'covers')
    assert config.HOME_WIITHON_LOCKS == config.RUNTIME_DIR
    assert config.HOME_WIITHON_BDD_BDD == os.path.join(
        config.DATA_DIR, 'bdd', 'wiithon-ng_db_ver-7.db')
