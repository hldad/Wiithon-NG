#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Import, behaviour and dependency-direction baseline for the application.

These cases pin the public import surface and a few key behaviours of every
UI and service module plus the ``wiithon_ng.py`` entry point.  The Qt shell
lives in ``wiithon_ng/ui/``; services must not depend on the UI package and
``core`` must stay independent of both upper layers.
'''

import ast
import importlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QMainWindow  # noqa: E402

from wiithon_ng.services import (  # noqa: E402
    archive, covers, device, progress, repository, tasks, toolchain,
    wiitdb_import,
)
from wiithon_ng.ui import cover_ui, i18n, theme, wiitdb_ui  # noqa: E402
from wiithon_ng.ui import app as app_module  # noqa: E402
from wiithon_ng.ui.main_window import MainWindow, RenameDialog  # noqa: E402
from wiithon_ng.ui.models import GameTableModel, PLACEHOLDER_IMAGE  # noqa: E402
from wiithon_ng.ui.settings_dialog import (  # noqa: E402
    SEARCH_ENGINES, SettingsDialog,
)
from wiithon_ng.ui.task_qt import TaskBridge  # noqa: E402
from wiithon_ng.services.tasks import (  # noqa: E402
    JobKind, Task, TaskEvent, TaskEventType,
)

ROOT = Path(__file__).resolve().parents[1]

UI_MODULES = (
    ('app', 'main'),
    ('main_window', 'MainWindow'),
    ('models', 'GameTableModel'),
    ('settings_dialog', 'SettingsDialog'),
    ('theme', 'apply_theme'),
    ('i18n', 'install_translators'),
    ('cover_ui', 'CoverService'),
    ('wiitdb_ui', 'WiiTdbWorker'),
    ('task_qt', 'TaskBridge'),
)
SERVICE_MODULES = (
    ('repository', 'GameInfo'),
    ('tasks', 'TaskManager'),
    ('toolchain', 'Toolchain'),
    ('archive', 'ArchiveTool'),
    ('covers', 'CoverCache'),
    ('device', 'PartitionLocks'),
    ('progress', 'Progress'),
    ('wiitdb_import', 'validate_wiitdb'),
)
SERVICE_NAMES = {name for name, _symbol in SERVICE_MODULES}
UI_MODULE_NAMES = {name for name, _symbol in UI_MODULES}


def test_entry_script_exposes_the_app_main():
    spec = importlib.util.spec_from_file_location(
        'wiithon_ng_entry', ROOT / 'wiithon_ng.py')
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)

    assert modulo.main is app_module.main


@pytest.mark.parametrize('name,symbol', UI_MODULES)
def test_ui_module_imports_and_exposes_its_public_symbol(name, symbol):
    modulo = importlib.import_module('wiithon_ng.ui.%s' % name)
    assert hasattr(modulo, symbol)


def test_ui_modules_live_under_the_ui_package_without_root_shims():
    package = ROOT / 'wiithon_ng' / 'ui'
    assert (package / '__init__.py').is_file()
    for name, _symbol in UI_MODULES:
        assert (package / ('%s.py' % name)).is_file(), name
        assert not (ROOT / 'wiithon_ng' / ('%s.py' % name)).exists(), (
            '%s must not remain at the package root' % name)


@pytest.mark.parametrize('name,symbol', SERVICE_MODULES)
def test_service_module_imports_and_exposes_its_public_symbol(name, symbol):
    modulo = importlib.import_module('wiithon_ng.services.%s' % name)
    assert getattr(modulo, symbol) is not None


@pytest.mark.parametrize('name,_symbol', SERVICE_MODULES)
def test_service_modules_live_under_services_without_root_shims(name, _symbol):
    package = ROOT / 'wiithon_ng' / 'services'
    assert (package / '__init__.py').is_file()
    assert (package / ('%s.py' % name)).is_file(), name
    assert not (ROOT / 'wiithon_ng' / ('%s.py' % name)).exists(), (
        '%s must not remain at the package root' % name)
    assert not (ROOT / 'wiithon_ng' / 'ui' / ('%s.py' % name)).exists(), name


def test_translations_stay_next_to_the_package_modules():
    translations = ROOT / 'wiithon_ng' / 'translations'
    assert Path(i18n.TRANSLATIONS_DIR) == translations
    assert Path(i18n.catalogue_path('zh_CN')).parent == translations
    assert Path(i18n.catalogue_path('zh_CN')).is_file()


def test_staged_install_resolves_translations_and_resources(tmp_path):
    installed = tmp_path / 'prefix' / 'share' / 'wiithon-ng'
    shutil.copytree(
        ROOT / 'wiithon_ng', installed / 'wiithon_ng',
        ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(ROOT / 'resources', installed / 'resources')
    (installed / 'scripts').mkdir()
    doc = installed / 'doc'
    doc.mkdir()
    for name in ('VERSION', 'REVISION'):
        shutil.copyfile(ROOT / 'doc' / name, doc / name)

    env = dict(os.environ)
    env.update({
        'HOME': str(tmp_path / 'home'),
        'WIITHON_NG_HOME': str(tmp_path / 'profile'),
        'XDG_CONFIG_HOME': str(tmp_path / '.config'),
        'XDG_DATA_HOME': str(tmp_path / '.local' / 'share'),
        'XDG_CACHE_HOME': str(tmp_path / '.cache'),
        'XDG_STATE_HOME': str(tmp_path / '.local' / 'state'),
        'XDG_RUNTIME_DIR': str(tmp_path / 'runtime'),
        'PYTHONPATH': str(installed),
        'QT_QPA_PLATFORM': 'offscreen',
        'WIITHON_NG_CONFIG_AUTOINIT': '0',
    })
    env.pop('WIITHON_NG_FILES', None)
    code = (
        'import json, os\n'
        'from wiithon_ng.ui import i18n\n'
        'from wiithon_ng.core import config\n'
        'from PySide6.QtCore import QTranslator\n'
        'catalogue = i18n.catalogue_path("zh_CN")\n'
        'translator = QTranslator()\n'
        'print(json.dumps({\n'
        '  "root": config.WIITHON_FILES,\n'
        '  "translations": i18n.TRANSLATIONS_DIR,\n'
        '  "catalogue": catalogue,\n'
        '  "catalogue_exists": os.path.isfile(catalogue),\n'
        '  "catalogue_loads": translator.load(catalogue),\n'
        '  "icon_exists": os.path.isfile(config.ICONO),\n'
        '}))\n'
    )
    result = subprocess.run(
        [sys.executable, '-c', code], cwd=str(tmp_path), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True, timeout=60)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)

    assert data['root'] == str(installed)
    assert data['translations'] == str(installed / 'wiithon_ng' / 'translations')
    assert data['catalogue'] == str(
        installed / 'wiithon_ng' / 'translations' / 'wiithon_ng_zh_CN.qm')
    assert data['catalogue_exists'] is True
    assert data['catalogue_loads'] is True
    assert data['icon_exists'] is True


def _imported_modules(path, module_name):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
            continue
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.level:
            parts = module_name.split('.')
            parts.pop()  # module filename or __init__ sentinel
            for _level in range(1, node.level):
                parts.pop()
            if node.module:
                parts.extend(node.module.split('.'))
            module = '.'.join(parts)
        else:
            module = node.module or ''
        if module:
            imported.append(module)
        if module.startswith('wiithon_ng'):
            imported.extend(
                '%s.%s' % (module, alias.name) for alias in node.names)
    return imported


def test_service_modules_do_not_depend_on_ui_modules():
    package = ROOT / 'wiithon_ng' / 'services'
    for source in sorted(package.glob('*.py')):
        module_name = 'wiithon_ng.services.%s' % source.stem
        imported = _imported_modules(source, module_name)
        offenders = [
            module for module in imported
            if module.startswith('wiithon_ng.ui')
            or (module.startswith('wiithon_ng.')
                and module.split('.')[1] in UI_MODULE_NAMES)
        ]
        assert not offenders, '%s imports UI modules: %s' % (
            source.name, offenders)


def test_core_does_not_depend_on_services_or_ui():
    core = ROOT / 'wiithon_ng' / 'core'
    for source in sorted(core.glob('*.py')):
        module_name = 'wiithon_ng.core.%s' % source.stem
        imported = _imported_modules(source, module_name)
        offenders = [
            module for module in imported
            if module.startswith(('wiithon_ng.ui', 'wiithon_ng.services'))
            or (module.startswith('wiithon_ng.')
                and module.split('.')[1] in SERVICE_NAMES | UI_MODULE_NAMES)
        ]
        assert not offenders, '%s imports an upper layer: %s' % (
            source.name, offenders)


def test_repository_game_contract_and_predictable_extract_paths():
    game = repository.GameInfo('RMCE01', 'Mario Kart', 2.25, '/dev/sdb1')

    assert game.idgame == 'RMCE01'
    assert game.device == '/dev/sdb1'
    assert repository.extract_relative_path(game, 'iso') == 'Mario_Kart.iso'
    assert repository.extract_relative_path(game, 'wbfs') == (
        'RMCE01_Mario Kart.wbfs')
    assert repository.extract_relative_path(
        game, 'wbfs', '-l d2') == 'Mario Kart [RMCE01]/RMCE01.wbfs'
    assert repository.wbfs_output_layout('-l f1') == 'f1'
    with pytest.raises(repository.RepositoryError):
        repository.wbfs_output_layout('-l bad')


def test_task_clone_locks_both_partitions_and_refreshes_only_target():
    tarea = Task(JobKind.CLONE, ('/dev/sdb1', 'RMCE01', '/dev/sdc1'))

    assert tarea.device == '/dev/sdc1'
    assert tarea.extra_devices == ('/dev/sdb1',)
    assert tarea.lock_devices == ('/dev/sdc1', '/dev/sdb1')
    assert tarea.refresh_devices == ('/dev/sdc1',)
    assert tarea.finish() is False
    tarea.cancel()
    assert tarea.cancelled is True


def test_toolchain_parses_a_listing_without_running_wwt():
    juegos = toolchain.parse_listing([
        'ID6   MiB Reg.  Title',
        'RMCE01  2304 USA  Mario Kart Wii',
        'Total: 1 games',
    ])

    assert len(juegos) == 1
    assert juegos[0].idgame == 'RMCE01'
    assert juegos[0].title == 'Mario Kart Wii'
    assert juegos[0].size_gb == 2.25


def test_archive_finds_images_recursively_and_skips_hidden_files(tmp_path):
    (tmp_path / 'sub').mkdir()
    (tmp_path / '__MACOSX').mkdir()
    (tmp_path / 'game.iso').write_bytes(b'iso')
    (tmp_path / 'sub' / 'GAME.WBFS').write_bytes(b'wbfs')
    (tmp_path / '.hidden.iso').write_bytes(b'hidden')
    (tmp_path / 'notes.txt').write_text('not an image', encoding='utf-8')
    (tmp_path / '__MACOSX' / 'ignored.wdf').write_bytes(b'wdf')

    found = [Path(path).relative_to(tmp_path).as_posix()
             for path in archive.find_images(str(tmp_path))]

    assert found == ['game.iso', 'sub/GAME.WBFS']


def test_cover_url_and_image_signature_contract():
    assert covers.build_url('rmce01') == (
        'https://art.gametdb.com/wii/cover/EN/RMCE01.png')
    assert covers.detect_image_format(
        b'\x89PNG\r\n\x1a\npayload') == 'png'
    assert covers.detect_image_format(b'not an image') == ''


def test_partition_locks_are_exclusive_and_independent_per_device():
    locks = device.PartitionLocks()

    assert locks.try_acquire('/dev/sdb1') is True
    assert locks.is_busy('/dev/sdb1') is True
    # The owner may re-enter (a queued job calling a repository helper), but
    # another thread must not get the same device.
    resultado = []
    hilo = threading.Thread(
        target=lambda: resultado.append(locks.try_acquire('/dev/sdb1')))
    hilo.start()
    hilo.join(5)
    assert resultado == [False]
    assert locks.try_acquire('/dev/sdc1') is True
    locks.release('/dev/sdb1')
    assert locks.is_busy('/dev/sdb1') is False
    locks.release('/dev/sdc1')


def test_progress_parses_percent_and_ignores_unrelated_output():
    progreso = progress.parse_progress('Copying 45.5%')

    assert isinstance(progreso, progress.Progress)
    assert progreso.percent == 45.5
    assert progress.parse_progress('listing RMCE01') is None


def test_wiitdb_validates_a_local_xml_without_network_or_database(tmp_path):
    xml = tmp_path / 'wiitdb.xml'
    xml.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<datafile><WiiTDB version="20240101" games="1"/>'
        '<game><id>RMCE01</id></game></datafile>\n',
        encoding='utf-8')

    info = wiitdb_import.validate_wiitdb(str(xml))

    assert info.version == 20240101
    assert info.declared_games == 1
    assert info.game_count == 1


def test_app_main_bootstraps_qapplication_theme_and_translators():
    events = []
    fake_app = mock.Mock()
    fake_app.exec.return_value = 0
    fake_window = mock.Mock()

    with mock.patch.object(
            app_module, 'QApplication', return_value=fake_app) as qapp_cls, \
            mock.patch.object(
                app_module.repository, 'initialize') as initialize, \
            mock.patch.object(
                app_module, 'MainWindow', return_value=fake_window), \
            mock.patch.object(
                app_module, 'apply_theme',
                side_effect=lambda app: events.append(('theme', app))), \
            mock.patch.object(
                app_module.i18n, 'install_translators',
                side_effect=lambda app: events.append(('i18n', app))):
        assert app_module.main(['wiithon_ng.py']) == 0

    qapp_cls.assert_called_once_with(['wiithon_ng.py'])
    initialize.assert_called_once_with(create_schema=True)
    assert events == [('theme', fake_app), ('i18n', fake_app)]
    fake_window.show.assert_called_once_with()
    fake_app.exec.assert_called_once_with()


def test_models_filter_and_sort_games(qapp):
    games = [
        repository.GameInfo('RMCE01', 'Mario Kart Wii', 2.25, '/dev/sdb1'),
        repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 3.0,
                            '/dev/sdc1'),
    ]
    modelo = GameTableModel()
    modelo.set_games(games)

    assert Path(PLACEHOLDER_IMAGE).is_file()
    assert modelo.rowCount() == 2
    assert modelo.columnCount() == 4

    modelo.set_text_filter('smne')
    assert modelo.rowCount() == 1
    assert modelo.game_at(0).title == 'New Super Mario Bros. Wii'

    modelo.set_text_filter('KART')
    assert modelo.rowCount() == 1
    assert modelo.game_at(0).idgame == 'RMCE01'

    modelo.set_text_filter('')
    modelo.sort(2)
    assert modelo.game_at(0).idgame == 'RMCE01'


def test_settings_dialog_builds_with_shared_defaults(qapp, empty_library):
    dialogo = SettingsDialog()
    try:
        assert dialogo._fields['NUM_HILOS'][1].value() > 0
        combo = dialogo._fields['APPLICATION_LANGUAGE'][1]
        assert combo.findData('system') >= 0
        assert combo.findData('en') >= 0
        assert combo.findData('zh_CN') >= 0
        assert SEARCH_ENGINES
    finally:
        dialogo.reject()


def test_theme_applies_the_builtin_stylesheet(qapp):
    theme.apply_theme(qapp)

    assert qapp.styleSheet() in (
        theme.LIGHT_STYLESHEET, theme.DARK_STYLESHEET)


def test_i18n_finds_and_loads_the_chinese_catalogue(qapp):
    assert 'zh_CN' in i18n.available_locales()
    assert Path(i18n.catalogue_path('zh_CN')).is_file()
    i18n.remove_translators(qapp)
    try:
        assert i18n.install_translators(qapp, 'zh_CN') == 'zh_CN'
        assert QCoreApplication.translate(
            'MainWindow', 'All games') == '全部游戏'
    finally:
        i18n.remove_translators(qapp)


def test_cover_ui_loads_default_cover_settings(empty_library):
    settings = cover_ui.load_cover_settings(repository)

    assert cover_ui.DEFAULT_COVER_CACHE
    assert settings.provider == cover_ui.DEFAULT_PROVIDER
    assert settings.size_for('front') == settings.cover_size
    assert settings.size_for('disc') == settings.disc_size


def test_wiitdb_ui_helpers_format_languages_and_progress():
    assert wiitdb_ui.settings_languages('en', 'en') == ('EN',)
    assert wiitdb_ui.settings_languages('', '') is None
    assert wiitdb_ui.progress_text(
        'download', 25, 100) == 'Downloading WIITDB… 25%'


def test_task_bridge_forwards_dispatch_as_qt_signals(qapp):
    class FakeManager:
        def __init__(self):
            self.listeners = []
            self.shutdown_calls = []

        def add_listener(self, listener):
            self.listeners.append(listener)

        def submit(self, task):
            return task

        def cancel(self, task_id):
            return False

        def shutdown(self, timeout=30):
            self.shutdown_calls.append(timeout)

    manager = FakeManager()
    bridge = TaskBridge(manager)
    eventos = []
    bridge.taskQueued.connect(
        lambda task: eventos.append(('queued', task)))
    bridge.idle.connect(lambda: eventos.append(('idle', None)))

    tarea = Task(JobKind.LIST, ('/dev/fake',))
    bridge._dispatch(TaskEvent(TaskEventType.QUEUED, task=tarea))
    bridge._dispatch(TaskEvent(TaskEventType.IDLE))

    assert manager.listeners == [bridge._dispatch]
    assert eventos == [('queued', tarea), ('idle', None)]
    assert bridge.submit(tarea) is tarea
    bridge.shutdown(timeout=5)
    assert manager.shutdown_calls == [5]


def test_main_window_builds_the_empty_three_pane_state(qapp, empty_library):
    assert issubclass(MainWindow, QMainWindow)
    assert issubclass(RenameDialog, object)
    with mock.patch.object(MainWindow, 'refresh_library'):
        ventana = MainWindow()
    try:
        qapp.processEvents()
        assert ventana.windowTitle() == 'Wiithon-NG'
        assert ventana.model.rowCount() == 0
        assert ventana.model.columnCount() == 4
        assert ventana.empty_title.text() == 'No WBFS partition found'
        assert ventana.stack.currentIndex() == 0
    finally:
        ventana.close()
        qapp.processEvents()
