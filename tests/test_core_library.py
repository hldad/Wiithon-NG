#!/usr/bin/python3
# -*- coding: utf-8 -*-

"""Zero-side-effect imports and explicit storage initialisation for L1."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _isolated_environment(tmp_path):
    home = tmp_path / 'home'
    env = dict(os.environ)
    env.update({
        'HOME': str(home),
        'WIITHON_NG_HOME': str(tmp_path / 'wiithon-home'),
        'XDG_CONFIG_HOME': str(tmp_path / 'xdg-config'),
        'XDG_DATA_HOME': str(tmp_path / 'xdg-data'),
        'XDG_CACHE_HOME': str(tmp_path / 'xdg-cache'),
        'XDG_STATE_HOME': str(tmp_path / 'xdg-state'),
        'XDG_RUNTIME_DIR': str(tmp_path / 'xdg-runtime'),
        # The old switch must no longer trigger implicit profile creation.
        'WIITHON_NG_CONFIG_AUTOINIT': '1',
        # Historical DEBUG used to call logging.basicConfig() at import.
        'WIITHON_NG_DEBUG': 'True',
        'PYTHONPATH': str(ROOT),
    })
    env.pop('WIITHON_NG_FILES', None)
    return env


def _run_python(tmp_path, code):
    result = subprocess.run(
        [sys.executable, '-c', code], cwd=str(tmp_path),
        env=_isolated_environment(tmp_path), stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return result


def test_importing_core_services_and_facade_has_no_side_effects(tmp_path):
    code = (
        'import logging, sys\n'
        'import wiithon_ng\n'
        'assert wiithon_ng.__version__\n'
        'from wiithon_ng.core import config, util, wiitdb_schema\n'
        'from wiithon_ng.services import covers, repository, wiitdb_import\n'
        'assert repository._engine is None\n'
        'assert wiitdb_schema.db is None\n'
        'assert logging.getLogger().handlers == []\n'
        'assert "PySide6" not in sys.modules\n'
        'print("ok")\n'
    )

    result = _run_python(tmp_path, code)

    assert result.stdout.strip() == 'ok'
    for path in (
            tmp_path / 'home', tmp_path / 'wiithon-home',
            tmp_path / 'xdg-config', tmp_path / 'xdg-data',
            tmp_path / 'xdg-cache', tmp_path / 'xdg-state',
            tmp_path / 'xdg-runtime'):
        assert not path.exists(), 'import created %s' % path
    assert not list(tmp_path.rglob('*.db'))


def test_version_helper_prefers_installed_package_metadata():
    from unittest import mock
    from wiithon_ng.core import paths

    with mock.patch.object(paths, '_installed_version', return_value='9.8.7'):
        assert paths.get_version() == '9.8.7'


def test_version_helper_falls_back_to_source_doc():
    from unittest import mock
    from wiithon_ng.core import paths

    version, revision = paths.read_version_revision(str(ROOT))
    with mock.patch.object(paths, '_installed_version', return_value=''):
        assert paths.get_version() == version
        assert paths.get_version_revision() == (version, revision)


def test_initialize_uses_a_temporary_database_and_creates_schema(tmp_path):
    database = tmp_path / 'custom' / 'library.db'
    code = (
        'import json\n'
        'from wiithon_ng.services import repository\n'
        'info = repository.initialize(\n'
        '    database_path=%r, create_schema=True)\n'
        'assert repository.load_partitions() == []\n'
        'assert repository.load_games() == []\n'
        'repository.set_preference("LIBRARY_TEST", "yes")\n'
        'assert repository.get_preference("LIBRARY_TEST") == "yes"\n'
        'print(json.dumps({\n'
        '  "database_path": info.database_path,\n'
        '  "schema_created": info.schema_created,\n'
        '  "default_db": repository.config.HOME_WIITHON_BDD_BDD,\n'
        '}))\n' % str(database)
    )

    result = _run_python(tmp_path, code)
    data = json.loads(result.stdout)

    assert data['database_path'] == str(database)
    assert data['schema_created'] is True
    assert Path(data['default_db']) != database
    assert database.is_file()
    assert not Path(data['default_db']).exists()


def test_initialize_paths_root_repoints_profile_and_cover_cache(tmp_path):
    profile = tmp_path / 'profile'
    code = (
        'from wiithon_ng.core import config\n'
        'from wiithon_ng.services import repository\n'
        'repository.initialize(paths=%r, create_schema=True)\n'
        'assert config.CONFIG_DIR == %r\n'
        'assert config.DATA_DIR == %r\n'
        'assert config.CACHE_DIR == %r\n'
        'assert config.STATE_DIR == %r\n'
        'assert config.RUNTIME_DIR == %r\n'
        'assert config.HOME_WIITHON_COVER_CACHE == %r\n'
        'assert repository.load_games() == []\n'
        'print("ok")\n' % (
            str(profile), str(profile / 'config'), str(profile / 'data'),
            str(profile / 'cache'), str(profile / 'state'),
            str(profile / 'runtime'),
            str(profile / 'cache' / 'covers'))
    )

    result = _run_python(tmp_path, code)

    assert result.stdout.strip() == 'ok'
    assert (profile / 'data' / 'bdd').is_dir()
    assert (profile / 'cache' / 'covers').is_dir()


def test_facade_exports_documented_common_api():
    import wiithon_ng.api as api

    required = {
        'initialize', 'reset_storage', 'StorageInfo',
        'RepositoryError', 'RepositoryCancelled', 'StorageNotInitialized',
        'PartitionInfo', 'GameInfo', 'GameDetails',
        'load_partitions', 'load_games', 'load_details', 'sync_library',
        'add_game', 'add_archive', 'scan_add_directory',
        'extract_game', 'delete_game', 'rename_title', 'rename_idgame',
        'format_partition', 'clone_game', 'clone_all',
        'convert_image', 'CoverCache', 'CoverRequest', 'CoverResult',
        'download_wiitdb', 'import_wiitdb', 'update_wiitdb',
        'validate_wiitdb', 'ImportStats', 'WiiTdbInfo',
        'Progress', 'TaskManager', 'Task', 'JobKind', 'Priority',
        'Toolchain', 'CommandRunner',
    }
    assert required <= set(api.__all__)
    assert len(api.__all__) == len(set(api.__all__))
    assert api.__doc__ and '0.12' in api.__doc__
    assert 'compatibility' in api.__doc__.lower()
    for name in api.__all__:
        value = getattr(api, name)
        assert value is not None, name
        doc = getattr(value, '__doc__', None)
        assert doc, '%s lacks docstring' % name
        assert 'Compatibility: exposed through ``wiithon_ng.api``' in doc, (
            '%s lacks compatibility note' % name)


def test_facade_supports_a_temporary_database_roundtrip(tmp_path):
    import wiithon_ng.api as api

    from wiithon_ng.core import config
    from wiithon_ng.services import repository

    old_database = repository._engine.url.database
    old_paths = {name: getattr(config, name.upper() + '_DIR')
                 for name in ('config', 'data', 'cache', 'state', 'runtime')}
    database = tmp_path / 'api.db'
    info = api.initialize(database_path=database, create_schema=True)
    try:
        assert isinstance(info, api.StorageInfo)
        assert api.load_partitions() == []
        assert api.load_games() == []
        api.set_preference('language', 'EN')
        assert api.get_preference('language') == 'EN'
        assert api.CoverCache(root=tmp_path / 'covers').root == str(
            tmp_path / 'covers')
    finally:
        # Restore the session-wide isolated test database after replacing the
        # process engine for this explicit temporary-DB example.
        config.configure_paths(old_paths)
        api.initialize(database_path=old_database, create_schema=True)


def test_failed_path_initialization_restores_previous_storage(tmp_path):
    from wiithon_ng.core import config
    from wiithon_ng.services import repository

    old_engine = repository._engine
    old_database = old_engine.url.database
    old_paths = config.snapshot_paths()
    games_before = repository.load_games()
    blocked_root = tmp_path / 'blocked'
    blocked_root.mkdir()
    # <root>/data is a regular file, so creating <root>/data/bdd must fail.
    (blocked_root / 'data').write_text('not a directory', encoding='utf-8')

    try:
        try:
            repository.initialize(paths=blocked_root, create_schema=True)
        except OSError:
            pass
        else:
            raise AssertionError('expected directory creation to fail')
        assert config.DATA_DIR == old_paths['DATA_DIR']
        assert config.HOME_WIITHON_BDD_BDD == old_paths[
            'HOME_WIITHON_BDD_BDD']
        assert repository._engine is old_engine
        assert repository.load_games() == games_before
    finally:
        config.restore_paths(old_paths)
        repository.initialize(database_path=old_database, create_schema=True)


def test_reset_storage_removes_scoped_session_before_dispose(tmp_path):
    database = tmp_path / 'reset.db'
    code = (
        'from unittest import mock\n'
        'from wiithon_ng.core import wiitdb_schema\n'
        'from wiithon_ng.services import repository\n'
        'repository.initialize(database_path=%r, create_schema=True)\n'
        'registry = wiitdb_schema._Session\n'
        'registry()  # checkout the current-thread session\n'
        'with mock.patch.object(registry, "remove", wraps=registry.remove) '
        'as remove:\n'
        '    repository.reset_storage()\n'
        '    remove.assert_called_once_with()\n'
        'assert repository._engine is None\n'
        'assert wiitdb_schema.db is None\n'
        'print("ok")\n' % str(database)
    )

    result = _run_python(tmp_path, code)

    assert result.stdout.strip() == 'ok'


def test_initialize_without_schema_does_not_create_tables(tmp_path):
    database = tmp_path / 'empty-schema.db'
    code = (
        'import sqlalchemy\n'
        'from wiithon_ng.services import repository\n'
        'repository.initialize(database_path=%r, create_schema=False)\n'
        'with repository._engine.connect() as connection:\n'
        '    tables = sqlalchemy.inspect(connection).get_table_names()\n'
        'assert tables == []\n'
        'print("ok")\n' % str(database)
    )

    result = _run_python(tmp_path, code)

    assert result.stdout.strip() == 'ok'
    assert database.is_file()
