#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for the clone and conversion actions of the main window.

The data layer already validates both operations; these tests pin the window
contract: which partitions and tools enable the actions, the confirmation and
overwrite prompts, progress and cancellation through the worker thread, and the
refresh of the target partition (clone) or the reported output path
(conversion).
'''

import threading
import time
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from wiithon_ng.core import config  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QFileDialog, QInputDialog, QMessageBox, QToolBar,
)

from wiithon_ng import repository  # noqa: E402
from wiithon_ng.main_window import MainWindow  # noqa: E402
from wiithon_ng.progress import Progress  # noqa: E402
from wiithon_ng.theme import apply_theme  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No

PARTITIONS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 12.0, 40.0, 52.0, 'USB'),
    repository.PartitionInfo('/dev/sdc1', 'wbfs', 5.0, 60.0, 65.0, 'SD'),
    repository.PartitionInfo(
        '/dev/sdd1', 'fat32', 30.0, 60.0, 90.0, 'FAT',
        library_path='/run/media/FAT/wbfs', mount_point='/run/media/FAT',
        has_wbfs_library=True),
)

GAMES = (
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, '/dev/sdb1'),
    repository.GameInfo('RZDE01', 'The Legend of Zelda', 4.0, '/dev/sdc1'),
    repository.GameInfo('RZFJ01', 'Wii Sports', 0.5, '/dev/sdd1'),
)

OTHERS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 12.0, 40.0, 52.0, 'USB'),
    repository.PartitionInfo(
        '/dev/sdd1', 'fat32', 30.0, 60.0, 90.0, 'FAT',
        library_path='/run/media/FAT/wbfs', mount_point='/run/media/FAT',
        has_wbfs_library=True),
)

OTHER_GAMES = (
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, '/dev/sdb1'),
)

CLONE_RESULT = repository.CloneResult(
    game=repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5,
                             '/dev/sdc1'),
    source_device='/dev/sdb1',
    target_device='/dev/sdc1',
    refresh_device='/dev/sdc1',
)


def clone_target(**overrides):
    '''Valid `CloneTarget` for a 4.5 GiB game into a 60 GiB-free target.'''
    base = dict(
        source='/dev/sdb1', target='/dev/sdc1', idgame='SMNE01',
        title='New Super Mario Bros. Wii', source_kind='wbfs',
        target_kind='wbfs', required_bytes=int(4.5 * 1024 ** 3),
        free_bytes=int(60 * 1024 ** 3))
    base.update(overrides)
    return repository.CloneTarget(**base)


def convert_target(path, **overrides):
    '''Valid `ConvertTarget` predicting *path*.'''
    base = dict(
        origin='/tmp/game.iso', origin_format='iso', target_format='wdf',
        path=path, tool='wiithon_iso2wdf', predictable=True,
        existing=False, overwrite=False, filesystem='ext4',
        free_bytes=100 * 1024 ** 3, required_bytes=1024 ** 3)
    base.update(overrides)
    return repository.ConvertTarget(**base)


def seed_library(partitions, games):
    '''Mirror the fake models in the SQLite library read by the pre-checks.'''
    with repository._session() as session:
        por_device = {}
        for info in partitions:
            particion = Particion([
                info.device, info.kind, '%.1fG' % info.used_gb,
                '%.1fG' % info.free_gb, '%.1fG' % info.total_gb,
                info.vendor, ''])
            session.add(particion)
            por_device[info.device] = particion
        session.flush()
        for info in games:
            juego = Juego([info.idgame, info.title, str(info.size_gb)])
            juego.particion = por_device[info.device]
            session.add(juego)


def wait_until(qapp, predicate, timeout=10.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


def first_item(*args, **_kwargs):
    '''QInputDialog.getItem stand-in: accept the first offered item.'''
    return args[3][0], True


def second_item(*args, **_kwargs):
    '''QInputDialog.getItem stand-in: accept the second offered item.'''
    return args[3][1], True


@pytest.fixture(scope='session', autouse=True)
def _theme(qapp):
    apply_theme(qapp)
    return qapp


@pytest.fixture(autouse=True)
def bundled_tools(tmp_path, monkeypatch):
    '''Pretend the bundled helpers were built, so both actions are enabled.'''
    ruta = tmp_path / 'wiithon_ng_tool'
    ruta.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
    ruta.chmod(0o755)
    for nombre in ('WBFS_APP', 'WBFS_FILE', 'ISO_TO_WDF', 'WDF_TO_ISO'):
        monkeypatch.setattr(config, nombre, str(ruta))
    return str(ruta)


@pytest.fixture()
def refresh_mock():
    with mock.patch.object(MainWindow, 'refresh_library') as refresco:
        yield refresco


@pytest.fixture()
def make_window(qapp, empty_library, refresh_mock):
    ventanas = []

    def _make(partitions=PARTITIONS, games=GAMES):
        seed_library(partitions, games)
        ventana = MainWindow()
        ventanas.append(ventana)
        ventana._on_refreshed(True, list(partitions), list(games))
        qapp.processEvents()
        refresh_mock.reset_mock()
        return ventana

    yield _make

    for ventana in ventanas:
        ventana._cancel_batch()
        if ventana._write_thread is not None:
            ventana._cancel_write()
        wait_until(qapp, lambda: ventana._batch is None
                   and ventana._write_thread is None, timeout=5)
        ventana.close()
        qapp.processEvents()
        ventana.deleteLater()
    qapp.processEvents()


def wii_image(tmp_path, nombre):
    ruta = tmp_path / nombre
    ruta.write_bytes(b'\0' * 64)
    return str(ruta)


# ------------------------------------------------------------------- enabling

def test_clone_needs_two_wbfs_partitions(make_window):
    window = make_window(partitions=OTHERS, games=OTHER_GAMES)
    assert window._selected_game().idgame == 'SMNE01'
    assert not window.clone_action.isEnabled()


def test_clone_needs_a_wbfs_source(make_window):
    window = make_window()
    window.table.selectRow(2)  # Wii Sports lives on the FAT32 partition
    window._update_actions()
    assert window._selected_game().idgame == 'RZFJ01'
    assert not window.clone_action.isEnabled()


def test_clone_needs_the_bundled_wrapper(make_window, monkeypatch):
    monkeypatch.setattr(config, 'WBFS_APP', '/nonexistent/wiithon_wrapper')
    window = make_window()
    window._update_actions()
    assert not window.clone_action.isEnabled()


def test_clone_is_disabled_for_several_games(make_window):
    window = make_window()
    window.table.selectAll()
    window._update_actions()
    assert len(window._selected_games()) > 1
    assert not window.clone_action.isEnabled()


def test_convert_needs_a_bundled_tool(make_window, monkeypatch, tmp_path,
                                      bundled_tools):
    for nombre in ('WBFS_FILE', 'ISO_TO_WDF', 'WDF_TO_ISO'):
        monkeypatch.setattr(config, nombre, str(tmp_path / 'missing'))
    window = make_window()
    window._update_actions()
    assert not window.convert_action.isEnabled()

    monkeypatch.setattr(config, 'WBFS_FILE', bundled_tools)
    window._update_actions()
    assert window.convert_action.isEnabled()


def test_actions_are_in_the_file_menu_and_toolbar(make_window):
    window = make_window()
    acciones = [accion.text() for accion in window.menuBar().actions()[0].menu()
                .actions() if accion.text()]
    assert 'Clone 1:1…' in acciones
    assert 'Convert image…' in acciones

    barra = window.findChild(QToolBar, 'mainToolbar')
    herramientas = [accion.text() for accion in barra.actions()
                    if accion.text()]
    assert 'Clone 1:1…' in herramientas
    assert 'Convert image…' in herramientas


# ---------------------------------------------------------------------- clone

def test_clone_target_picker_cancel_does_nothing(make_window, qapp,
                                                 refresh_mock):
    window = make_window()

    with mock.patch.object(
            QInputDialog, 'getItem', return_value=('', False)), \
            mock.patch.object(repository, 'clone_target') as precheck, \
            mock.patch.object(repository, 'clone_game') as clonar:
        window.clone_action.trigger()
        qapp.processEvents()

    precheck.assert_not_called()
    clonar.assert_not_called()
    assert window._write_thread is None
    refresh_mock.assert_not_called()


def test_clone_confirmation_cancel_does_nothing(make_window, qapp,
                                                refresh_mock):
    window = make_window()

    with mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(
                repository, 'clone_target',
                return_value=clone_target()) as precheck, \
            mock.patch.object(repository, 'clone_game') as clonar, \
            mock.patch.object(QMessageBox, 'question', return_value=NO) as ask:
        window.clone_action.trigger()
        qapp.processEvents()

    precheck.assert_called_once()
    ask.assert_called_once()
    assert '/dev/sdc1' in ask.call_args[0][2]
    clonar.assert_not_called()
    assert window._write_thread is None
    refresh_mock.assert_not_called()


@pytest.mark.parametrize('mensaje', (
    'Not enough free space to clone SMNE01: 4.50 GiB required, '
    '1.00 GiB available',
    'Game SMNE01 is already in /dev/sdc1',
    'The source and target partitions are the same: /dev/sdb1',
))
def test_clone_precheck_error_is_reported(mensaje, make_window, qapp,
                                          refresh_mock):
    window = make_window()
    fallo = clone_target(errors=(mensaje,))

    with mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(repository, 'clone_target', return_value=fallo), \
            mock.patch.object(repository, 'clone_game') as clonar, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.clone_action.trigger()
        qapp.processEvents()

    error.assert_called_once()
    assert mensaje in error.call_args[0][2]
    clonar.assert_not_called()
    assert window._write_thread is None
    refresh_mock.assert_not_called()


def test_clone_reports_a_missing_wrapper(make_window, qapp, monkeypatch,
                                         refresh_mock):
    window = make_window()
    monkeypatch.setattr(config, 'WBFS_APP', '/nonexistent/wiithon_wrapper')

    with mock.patch.object(repository, 'clone_target') as precheck, \
            mock.patch.object(repository, 'clone_game') as clonar, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.clone_game()
        qapp.processEvents()

    error.assert_called_once()
    assert 'make compile' in error.call_args[0][2]
    precheck.assert_not_called()
    clonar.assert_not_called()
    assert window._write_thread is None
    refresh_mock.assert_not_called()


def test_clone_runs_in_a_worker_and_refreshes_the_target(
        make_window, qapp, refresh_mock):
    window = make_window()
    juego = window._selected_game()
    hilos = []

    def _clonar(juego_recibido, destino, cancel_event=None, on_progress=None):
        hilos.append(threading.current_thread())
        assert destino == '/dev/sdc1'
        assert callable(on_progress)
        return CLONE_RESULT

    with mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(
                repository, 'clone_target',
                return_value=clone_target()), \
            mock.patch.object(repository, 'clone_game', side_effect=_clonar) \
            as clonar, \
            mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.clone_action.trigger()

        assert window._write_thread is not None
        assert window._write_progress is not None
        assert not window.clone_action.isEnabled()
        assert not window.refresh_action.isEnabled()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_not_called()
    clonar.assert_called_once()
    assert clonar.call_args.args == (juego, '/dev/sdc1')
    evento = clonar.call_args.kwargs['cancel_event']
    assert isinstance(evento, threading.Event) and not evento.is_set()
    assert callable(clonar.call_args.kwargs['on_progress'])
    assert hilos and hilos[0] is not threading.main_thread()
    assert window._write_progress is None
    assert refresh_mock.call_count == 1
    assert window._remembered_device == '/dev/sdc1'
    assert window.sidebar_list.currentRow() == -1
    assert window._pending_selection == ('game', '/dev/sdc1', 'SMNE01')
    assert '/dev/sdc1' in window.statusBar().currentMessage()
    assert window.clone_action.isEnabled()


def test_clone_reports_progress_and_can_be_cancelled(make_window, qapp,
                                                     refresh_mock):
    window = make_window()

    def _clonar(juego, destino, cancel_event=None, on_progress=None):
        on_progress(Progress(42))
        while not cancel_event.is_set():
            time.sleep(0.01)
        raise repository.RepositoryCancelled('clone was cancelled')

    with mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(
                repository, 'clone_target', return_value=clone_target()), \
            mock.patch.object(repository, 'clone_game', side_effect=_clonar), \
            mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.clone_action.trigger()
        assert window._write_progress is not None
        assert wait_until(
            qapp, lambda: window._write_progress is not None
            and window._write_progress.value() == 42)
        assert window._write_progress.maximum() == 100
        assert '42%' in window._write_progress.labelText()
        assert window._write_cancel_button.isEnabled()

        window._write_cancel_button.click()
        assert not window._write_cancel_button.isEnabled()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_not_called()
    assert window._write_progress is None
    assert 'Operation cancelled' in window.statusBar().currentMessage()
    assert refresh_mock.call_count == 1
    assert window.clone_action.isEnabled()


def test_clone_failure_is_reported(make_window, qapp, refresh_mock):
    window = make_window()

    with mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(
                repository, 'clone_target', return_value=clone_target()), \
            mock.patch.object(
                repository, 'clone_game',
                side_effect=repository.RepositoryError(
                    'Game SMNE01 is already in /dev/sdc1')), \
            mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.clone_action.trigger()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_called_once()
    assert 'already in' in error.call_args[0][2]
    refresh_mock.assert_not_called()


# ------------------------------------------------------------------- convert

@pytest.mark.parametrize('nombre, etiquetas, indice, formato', (
    ('game.iso', ['WBFS image', 'WDF image'], 0, 'wbfs'),
    ('game.iso', ['WBFS image', 'WDF image'], 1, 'wdf'),
    ('game.wbfs', ['ISO image'], 0, 'iso'),
    ('game.wdf', ['ISO image'], 0, 'iso'),
))
def test_convert_offers_only_supported_formats(
        nombre, etiquetas, indice, formato, make_window, qapp, refresh_mock,
        tmp_path):
    window = make_window()
    origen = wii_image(tmp_path, nombre)
    destino = tmp_path / 'out'
    destino.mkdir()
    salida = str(destino / ('game.' + formato))

    def _elegir(*args, **_kwargs):
        assert args[3] == etiquetas
        return args[3][indice], True

    with mock.patch.object(
            QFileDialog, 'getOpenFileName',
            return_value=(origen, '')), \
            mock.patch.object(QInputDialog, 'getItem', side_effect=_elegir), \
            mock.patch.object(
                QFileDialog, 'getExistingDirectory',
                return_value=str(destino)), \
            mock.patch.object(
                repository, 'convert_target',
                return_value=convert_target(salida, target_format=formato,
                                            origin=origen)) \
            as precheck, \
            mock.patch.object(
                repository, 'convert_image',
                return_value=repository.ConvertResult(
                    origin=origen, path=salida, target_format=formato)) \
            as convertir, \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.convert_image()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_not_called()
    precheck.assert_called_once()
    assert precheck.call_args.args == (origen, formato, str(destino))
    convertir.assert_called_once()
    assert convertir.call_args.args == (origen, formato, str(destino), False)
    aviso.assert_called_once()
    assert salida in aviso.call_args[0][2]
    assert salida in window.statusBar().currentMessage()


def test_convert_refuses_an_unknown_extension(make_window, qapp,
                                              refresh_mock, tmp_path):
    window = make_window()
    origen = wii_image(tmp_path, 'notes.txt')

    with mock.patch.object(
            QFileDialog, 'getOpenFileName',
            return_value=(origen, '')), \
            mock.patch.object(repository, 'convert_target') as precheck, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.convert_image()
        qapp.processEvents()

    precheck.assert_not_called()
    error.assert_called_once()
    assert 'Unsupported image format' in error.call_args[0][2]
    assert window._write_thread is None
    refresh_mock.assert_not_called()


def test_convert_dialogs_can_be_cancelled(make_window, qapp, tmp_path):
    window = make_window()
    origen = wii_image(tmp_path, 'game.iso')

    with mock.patch.object(
            QFileDialog, 'getOpenFileName', return_value=('', '')), \
            mock.patch.object(repository, 'convert_target') as precheck:
        window.convert_image()
        qapp.processEvents()
    precheck.assert_not_called()

    with mock.patch.object(
            QFileDialog, 'getOpenFileName', return_value=(origen, '')), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('', False)), \
            mock.patch.object(repository, 'convert_target') as precheck:
        window.convert_image()
        qapp.processEvents()
    precheck.assert_not_called()

    with mock.patch.object(
            QFileDialog, 'getOpenFileName', return_value=(origen, '')), \
            mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(
                QFileDialog, 'getExistingDirectory', return_value=''), \
            mock.patch.object(repository, 'convert_target') as precheck:
        window.convert_image()
        qapp.processEvents()
    precheck.assert_not_called()
    assert window._write_thread is None


def test_convert_existing_output_asks_before_overwriting(
        make_window, qapp, refresh_mock, tmp_path):
    window = make_window()
    origen = wii_image(tmp_path, 'game.iso')
    destino = tmp_path / 'out'
    destino.mkdir()
    salida = str(destino / 'game.wbfs')

    def _precheck(_origen, _formato, _directorio, overwrite=False):
        return convert_target(salida, existing=True, overwrite=overwrite,
                              target_format='wbfs', origin=origen)

    with mock.patch.object(
            QFileDialog, 'getOpenFileName', return_value=(origen, '')), \
            mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(
                QFileDialog, 'getExistingDirectory',
                return_value=str(destino)), \
            mock.patch.object(repository, 'convert_target',
                              side_effect=_precheck) as precheck, \
            mock.patch.object(
                repository, 'convert_image',
                return_value=repository.ConvertResult(
                    origin=origen, path=salida, target_format='wbfs')) \
            as convertir, \
            mock.patch.object(QMessageBox, 'question', return_value=YES) \
            as ask, \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.convert_image()
        assert wait_until(qapp, lambda: window._write_thread is None)

    ask.assert_called_once()
    assert salida in ask.call_args[0][2]
    assert precheck.call_count == 2
    assert precheck.call_args.kwargs['overwrite'] is True
    error.assert_not_called()
    convertir.assert_called_once()
    assert convertir.call_args.args == (origen, 'wbfs', str(destino), True)
    aviso.assert_called_once()
    assert salida in aviso.call_args[0][2]


def test_convert_overwrite_cancel_keeps_the_file(
        make_window, qapp, refresh_mock, tmp_path):
    window = make_window()
    origen = wii_image(tmp_path, 'game.iso')
    destino = tmp_path / 'out'
    destino.mkdir()
    salida = str(destino / 'game.wbfs')

    with mock.patch.object(
            QFileDialog, 'getOpenFileName', return_value=(origen, '')), \
            mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(
                QFileDialog, 'getExistingDirectory',
                return_value=str(destino)), \
            mock.patch.object(
                repository, 'convert_target',
                return_value=convert_target(salida, existing=True)), \
            mock.patch.object(repository, 'convert_image') as convertir, \
            mock.patch.object(QMessageBox, 'question', return_value=NO):
        window.convert_image()
        qapp.processEvents()

    convertir.assert_not_called()
    assert window._write_thread is None
    refresh_mock.assert_not_called()


def test_convert_precheck_failure_is_reported(make_window, qapp, refresh_mock,
                                              tmp_path):
    window = make_window()
    origen = wii_image(tmp_path, 'game.iso')
    destino = tmp_path / 'out'
    destino.mkdir()

    with mock.patch.object(
            QFileDialog, 'getOpenFileName', return_value=(origen, '')), \
            mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(
                QFileDialog, 'getExistingDirectory',
                return_value=str(destino)), \
            mock.patch.object(
                repository, 'convert_target',
                return_value=convert_target(
                    '', predictable=False,
                    errors=('wiithon_iso2wdf is not available at '
                            '/usr/share/wiithon-ng/wiithon_iso2wdf; build the '
                            'bundled tools with make compile',))), \
            mock.patch.object(repository, 'convert_image') as convertir, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.convert_image()
        qapp.processEvents()

    error.assert_called_once()
    assert 'make compile' in error.call_args[0][2]
    convertir.assert_not_called()
    assert window._write_thread is None
    refresh_mock.assert_not_called()


def test_convert_worker_failure_is_reported(make_window, qapp, refresh_mock,
                                            tmp_path):
    window = make_window()
    origen = wii_image(tmp_path, 'game.iso')
    destino = tmp_path / 'out'
    destino.mkdir()
    salida = str(destino / 'game.wdf')

    with mock.patch.object(
            QFileDialog, 'getOpenFileName', return_value=(origen, '')), \
            mock.patch.object(QInputDialog, 'getItem', side_effect=first_item), \
            mock.patch.object(
                QFileDialog, 'getExistingDirectory',
                return_value=str(destino)), \
            mock.patch.object(
                repository, 'convert_target',
                return_value=convert_target(salida)), \
            mock.patch.object(
                repository, 'convert_image',
                side_effect=repository.RepositoryError(
                    'Conversion finished but %s was not created' % salida)), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.convert_image()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_called_once()
    assert 'was not created' in error.call_args[0][2]
    refresh_mock.assert_not_called()
    assert window.convert_action.isEnabled()
