#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for the empty-FAT32 wiring in the main window.

The data layer already reports every removable FAT32 partition, empty ones
included (``repository.detect_fat32_partitions``).  These tests check that the
sidebar distinguishes an empty drive from a writable ``wbfs/`` library and
from an unmounted device, that "Format as WBFS" is offered for mounted FAT32
partitions only, and that the format flow keeps its confirmations, progress,
cancellation and the switch to the newly formatted partition.
'''

import threading
import time
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtCore import QTranslator, Qt  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui import i18n  # noqa: E402
from wiithon_ng.ui.main_window import MainWindow  # noqa: E402
from wiithon_ng.ui.theme import apply_theme  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No

WBFS = repository.PartitionInfo('/dev/sdb1', 'wbfs', 12.0, 40.0, 52.0, 'USB')
EMPTY = repository.PartitionInfo(
    '/dev/sdc1', 'fat32', 0.0, 60.0, 60.0, 'EMPTY',
    mount_point='/run/media/EMPTY')
LIBRARY = repository.PartitionInfo(
    '/dev/sdd1', 'fat32', 10.0, 50.0, 60.0, 'LIB', games=1,
    library_path='/run/media/LIB/wbfs', mount_point='/run/media/LIB',
    has_wbfs_library=True)
UNMOUNTED = repository.PartitionInfo('/dev/sde1', 'fat32', 0.0, 0.0, 0.0, 'GONE')

PARTITIONS = (WBFS, EMPTY, LIBRARY, UNMOUNTED)
GAMES = (repository.GameInfo('LIB001', 'Library Game', 4.0, '/dev/sdd1'),)

FORMATTED = repository.PartitionInfo(
    '/dev/sdc1', 'wbfs', 0.1, 59.9, 60.0, 'EMPTY',
    mount_point='/run/media/EMPTY')


def seed_library(partitions, games):
    '''Mirror the rows ``_on_refreshed`` would have stored.'''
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


@pytest.fixture(scope='session', autouse=True)
def _theme(qapp):
    apply_theme(qapp)
    return qapp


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
        wait_until(qapp, lambda: ventana._batch is None, timeout=5)
        ventana.close()
        qapp.processEvents()
        ventana.deleteLater()
    qapp.processEvents()


def select_partition(window, row):
    window.sidebar_list.setCurrentRow(row)


def item_text(window, row):
    return window.sidebar_list.item(row).text()


# ------------------------------------------------------------------- sidebar

def test_sidebar_distinguishes_empty_library_and_unmounted_fat32(make_window):
    window = make_window()

    # Row 0 is "All games"; the partitions follow in detection order.
    assert 'Empty FAT32' in item_text(window, 2)
    assert 'FAT32 (wbfs library)' in item_text(window, 3)
    assert 'FAT32 (not mounted)' in item_text(window, 4)
    assert window.sidebar_list.item(2).data(
        Qt.ItemDataRole.UserRole) == '/dev/sdc1'

    for fila in (1, 2, 3):
        assert window.sidebar_list.item(fila).flags() \
            & Qt.ItemFlag.ItemIsSelectable

    perdida = window.sidebar_list.item(4)
    assert not perdida.flags() & Qt.ItemFlag.ItemIsSelectable
    assert not perdida.flags() & Qt.ItemFlag.ItemIsEnabled
    assert 'not mounted' in perdida.toolTip()


def test_empty_fat32_keeps_game_actions_disabled(make_window):
    window = make_window()
    select_partition(window, 2)

    assert window._current_device() == '/dev/sdc1'
    assert 'Empty FAT32' in item_text(window, 2)
    assert window.format_action.isEnabled()
    assert not window.add_action.isEnabled()
    assert not window.extract_action.isEnabled()
    assert not window.rename_action.isEnabled()
    assert not window.delete_action.isEnabled()
    assert not window.clone_action.isEnabled()
    assert not window.extract_button.isEnabled()
    assert not window.rename_button.isEnabled()
    assert not window.delete_button.isEnabled()


def test_existing_wbfs_library_accepts_writes(make_window):
    window = make_window()
    select_partition(window, 3)

    assert window._selected_game() is not None
    assert window.format_action.isEnabled()
    assert window.add_action.isEnabled()
    assert window.add_archive_action.isEnabled()
    assert window.add_folder_action.isEnabled()
    assert window.extract_action.isEnabled()
    assert window.rename_action.isEnabled()
    assert window.delete_action.isEnabled()
    assert not window.clone_action.isEnabled()
    assert not window.clone_all_action.isEnabled()
    assert window.rename_button.isEnabled()
    assert window.extract_button.isEnabled()
    assert window.delete_button.isEnabled()


def test_unmounted_fat32_cannot_be_selected_or_formatted(make_window):
    window = make_window(partitions=(UNMOUNTED,), games=())

    assert 'FAT32 (not mounted)' in item_text(window, 1)
    select_partition(window, 1)
    assert window._current_device() == ''
    assert not window.format_action.isEnabled()


# -------------------------------------------------------------------- format

def test_format_can_be_cancelled_at_either_confirmation(make_window, qapp,
                                                        refresh_mock):
    window = make_window()
    select_partition(window, 2)

    with mock.patch.object(repository, 'format_partition') as formatear, \
            mock.patch.object(QMessageBox, 'warning', return_value=NO) as aviso:
        window.format_action.trigger()
        qapp.processEvents()

    formatear.assert_not_called()
    aviso.assert_called_once()
    mensaje = aviso.call_args[0][2]
    assert 'erases the whole partition' in mensaje
    assert 'cannot be undone' in mensaje
    assert window._write_thread is None

    with mock.patch.object(repository, 'format_partition') as formatear, \
            mock.patch.object(
                QMessageBox, 'warning', side_effect=[YES, NO]) as aviso:
        window.format_action.trigger()
        qapp.processEvents()

    formatear.assert_not_called()
    assert aviso.call_count == 2
    assert window._write_thread is None
    refresh_mock.assert_not_called()


def test_format_runs_in_a_worker_and_switches_to_the_new_wbfs_partition(
        make_window, qapp, refresh_mock):
    window = make_window()
    select_partition(window, 2)
    particion = window._current_partition()

    with mock.patch.object(
            repository, 'format_partition',
            return_value=FORMATTED) as formatear, \
            mock.patch.object(QMessageBox, 'warning', return_value=YES), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.format_action.trigger()

        assert window._write_thread is not None
        assert window._write_progress is not None
        assert window._write_cancel_button is not None
        assert not window.format_action.isEnabled()
        assert wait_until(qapp, lambda: window._write_thread is None)

    formatear.assert_called_once_with(particion, cancel_event=mock.ANY)
    evento = formatear.call_args[1]['cancel_event']
    assert isinstance(evento, threading.Event) and not evento.is_set()
    error.assert_not_called()

    assert refresh_mock.call_count == 1
    assert window._pending_selection == ('row', 0)
    assert window._remembered_device == '/dev/sdc1'
    assert repository.get_preference('device_seleccionado') == '/dev/sdc1'
    # The sidebar is cleared before the refresh so the formatted device wins.
    assert window.sidebar_list.currentRow() == -1

    window._on_refreshed(
        True, [WBFS, FORMATTED, LIBRARY, UNMOUNTED], list(GAMES))
    assert window._current_device() == '/dev/sdc1'
    assert window._current_partition().kind == 'wbfs'
    assert not window.format_action.isEnabled()


def test_format_cancel_button_stops_the_helper_and_refreshes(
        make_window, qapp, refresh_mock):
    window = make_window()
    select_partition(window, 2)
    vistos = []

    def _formatear(particion, cancel_event=None):
        limite = time.monotonic() + 10
        while not cancel_event.is_set() and time.monotonic() < limite:
            time.sleep(0.01)
        vistos.append(cancel_event.is_set())
        raise repository.RepositoryCancelled('format was cancelled')

    with mock.patch.object(
            repository, 'format_partition', side_effect=_formatear), \
            mock.patch.object(QMessageBox, 'warning', return_value=YES), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.format_action.trigger()
        assert window._write_progress is not None
        window._write_cancel_button.click()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_not_called()
    assert vistos == [True]
    assert refresh_mock.call_count == 1
    assert 'Operation cancelled' in window.statusBar().currentMessage()
    assert window.format_action.isEnabled()


# --------------------------------------------------------------- translations

def test_fat32_labels_have_chinese_translations(qapp):
    traductor = QTranslator()
    assert traductor.load(i18n.catalogue_path('zh_CN'))
    traducciones = {
        'Empty FAT32': '空 FAT32',
        'FAT32 (wbfs library)': 'FAT32（wbfs 库）',
        'FAT32 (not mounted)': 'FAT32（未挂载）',
        '%s was formatted as WBFS': '%s 已格式化为 WBFS',
    }
    for fuente, esperado in traducciones.items():
        assert traductor.translate('MainWindow', fuente) == esperado
