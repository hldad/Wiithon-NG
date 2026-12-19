#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for the write actions of the main window.

They drive the real Qt widgets with ``QT_QPA_PLATFORM=offscreen`` and check the
three integration paths: the enable/disable rules, the confirmation/overwrite
prompts and the refresh that follows a successful write.  Add/extract also run
through the real task queue against a fake helper script, so progress,
cancellation and error reporting are exercised end to end.
'''

import os
import threading
import time
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtWidgets import (  # noqa: E402
    QFileDialog, QInputDialog, QMessageBox,
)

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui.main_window import MainWindow, RenameDialog  # noqa: E402
from wiithon_ng.services.progress import Progress  # noqa: E402
from wiithon_ng.services.tasks import JobKind, Task  # noqa: E402
from wiithon_ng.ui.theme import apply_theme  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No

PARTITIONS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 12.0, 40.0, 52.0, 'USB'),
    repository.PartitionInfo(
        '/dev/sdc1', 'fat32', 30.0, 60.0, 90.0, 'SD',
        library_path='/run/media/SD/wbfs', mount_point='/run/media/SD',
        has_wbfs_library=True),
)

GAMES = (
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, '/dev/sdb1'),
    repository.GameInfo('RZDE01', 'The Legend of Zelda', 4.0, '/dev/sdc1'),
)


def seed_library(partitions, games):
    '''Mirror the data shown by ``_on_refreshed`` in the library database.

    The add pre-check queries the stored partition/game rows, so the window
    fixtures must keep the fake models and the database in sync.
    '''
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


def wii_iso(path, idgame='RABC12'):
    '''Write the minimal Wii header the format probe reads.'''
    path.write_bytes(
        idgame.encode('ascii') + b'\0' * 18
        + repository.WII_MAGIC.to_bytes(4, 'big') + b'\0' * 4)
    return path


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
    '''Apply the stylesheet once: re-polishing every test can crash Qt.'''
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
        # Let the singleShot(0) refresh scheduled by __init__ run, so later
        # assertions only see the calls made by the action under test.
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


def fake_helper(tmp_path, body, name='fake_wbfs.py'):
    '''Write an executable stand-in for the bundled wrapper.'''
    ruta = tmp_path / name
    ruta.write_text('#!/usr/bin/env python3\n'
                    'import os\n'
                    'import sys\n'
                    'import time\n' + body, encoding='utf-8')
    ruta.chmod(0o755)
    return str(ruta)


class FakeRenameDialog:
    title = 'New title'
    idgame = 'NEW001'

    def __init__(self, game, parent=None):
        self.game = game

    def exec(self):
        return 1

    def values(self):
        return self.title, self.idgame


# --------------------------------------------------------------------- enabling

def test_actions_follow_the_selection_and_partition(make_window):
    window = make_window()

    # "All games" is selected after the refresh: no target partition.
    assert window.rename_action.isEnabled()
    assert window.extract_action.isEnabled()
    assert window.delete_action.isEnabled()
    assert not window.add_action.isEnabled()
    assert not window.format_action.isEnabled()

    select_partition(window, 1)  # WBFS partition
    assert window.add_action.isEnabled()
    assert window.rename_action.isEnabled()
    assert not window.format_action.isEnabled()

    select_partition(window, 2)  # FAT32 wbfs/ library: writable
    assert window.add_action.isEnabled()
    assert window.add_archive_action.isEnabled()
    assert window.add_folder_action.isEnabled()
    assert window.format_action.isEnabled()
    assert window.rename_action.isEnabled()
    assert window.delete_action.isEnabled()
    assert window.extract_action.isEnabled()


def test_actions_need_a_selected_game(make_window):
    window = make_window(games=())

    select_partition(window, 1)
    assert window.add_action.isEnabled()
    assert not window.rename_action.isEnabled()
    assert not window.extract_action.isEnabled()
    assert not window.delete_action.isEnabled()


def test_delete_and_format_are_in_the_file_menu(make_window):
    window = make_window()
    acciones = [accion.text() for accion in window.menuBar().actions()[0].menu()
                .actions() if accion.text()]
    assert 'Add ISO…' in acciones
    assert 'Extract…' in acciones
    assert 'Rename…' in acciones
    assert 'Delete' in acciones
    assert 'Format as WBFS…' in acciones


# ----------------------------------------------------------------------- delete

def test_delete_is_cancelled_without_touching_the_game(make_window, qapp,
                                                       refresh_mock):
    window = make_window()

    with mock.patch.object(repository, 'delete_game') as borrar, \
            mock.patch.object(QMessageBox, 'question', return_value=NO):
        window.delete_action.trigger()
        qapp.processEvents()

    borrar.assert_not_called()
    assert window._write_thread is None
    refresh_mock.assert_not_called()


def test_delete_runs_in_a_worker_and_refreshes(make_window, qapp,
                                               refresh_mock):
    window = make_window()
    hilos = []
    eventos = []

    def _borrar(juego_recibido, cancel_event=None):
        hilos.append(threading.current_thread())
        eventos.append(cancel_event)
        return None

    with mock.patch.object(repository, 'delete_game', side_effect=_borrar), \
            mock.patch.object(QMessageBox, 'question', return_value=YES):
        window.delete_action.trigger()

        assert window._write_thread is not None
        assert window._write_progress is not None
        assert not window.delete_action.isEnabled()
        assert not window.refresh_action.isEnabled()
        assert wait_until(qapp, lambda: window._write_thread is None)

    assert hilos and hilos[0] is not threading.main_thread()
    assert eventos and isinstance(eventos[0], threading.Event)
    assert not eventos[0].is_set()
    assert window._write_progress is None
    assert refresh_mock.call_count == 1
    assert window._pending_selection == ('row', 0)


def test_delete_failure_is_reported_and_actions_come_back(make_window, qapp,
                                                          refresh_mock):
    window = make_window()

    with mock.patch.object(
            repository, 'delete_game',
            side_effect=repository.RepositoryError('partition is read-only')), \
            mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.delete_action.trigger()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_called_once()
    assert 'read-only' in error.call_args[0][2]
    refresh_mock.assert_not_called()
    assert window.delete_action.isEnabled()


# ----------------------------------------------------------------------- rename

def test_rename_dialog_cancel_does_nothing(make_window, qapp):
    window = make_window()

    with mock.patch.object(RenameDialog, 'exec', return_value=0), \
            mock.patch.object(repository, 'rename_title') as renombrar:
        window.rename_action.trigger()
        qapp.processEvents()

    renombrar.assert_not_called()
    assert window._write_thread is None


def test_rename_applies_title_and_idgame(make_window, qapp, refresh_mock):
    window = make_window()
    juego = window._selected_game()

    with mock.patch('wiithon_ng.ui.main_window.RenameDialog', FakeRenameDialog), \
            mock.patch.object(
                repository, 'rename_title',
                return_value=repository.GameInfo(
                    'SMNE01', 'New title', 4.5, '/dev/sdb1')) as titulo, \
            mock.patch.object(
                repository, 'rename_idgame',
                return_value=repository.GameInfo(
                    'NEW001', 'New title', 4.5, '/dev/sdb1')) as idgame:
        window.rename_action.trigger()
        assert wait_until(qapp, lambda: window._write_thread is None)

    titulo.assert_called_once_with(juego, 'New title', cancel_event=mock.ANY)
    evento = titulo.call_args[1]['cancel_event']
    assert isinstance(evento, threading.Event) and not evento.is_set()
    idgame.assert_called_once()
    assert idgame.call_args[0][1] == 'NEW001'
    assert refresh_mock.call_count == 1
    assert window._write_progress is None
    assert window._pending_selection == ('game', '/dev/sdb1', 'NEW001')


def test_rename_failure_is_reported(make_window, qapp, refresh_mock):
    window = make_window()

    with mock.patch('wiithon_ng.ui.main_window.RenameDialog', FakeRenameDialog), \
            mock.patch.object(
                repository, 'rename_title',
                side_effect=repository.RepositoryError('invalid title')), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.rename_action.trigger()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_called_once()
    assert 'invalid title' in error.call_args[0][2]
    refresh_mock.assert_not_called()


# ----------------------------------------------------------------------- format

def test_format_needs_two_confirmations(make_window, qapp, refresh_mock):
    window = make_window()
    select_partition(window, 2)
    particion = window._current_partition()

    with mock.patch.object(repository, 'format_partition') as formatear, \
            mock.patch.object(QMessageBox, 'warning', return_value=NO):
        window.format_action.trigger()
        qapp.processEvents()
    formatear.assert_not_called()

    with mock.patch.object(repository, 'format_partition') as formatear, \
            mock.patch.object(QMessageBox, 'warning', return_value=YES):
        window.format_action.trigger()
        assert wait_until(qapp, lambda: window._write_thread is None)

    formatear.assert_called_once_with(particion, cancel_event=mock.ANY)
    assert refresh_mock.call_count == 1


# ------------------------------------------------------------------ cancellation

def test_rename_cancel_button_sets_the_event_and_refreshes(
        make_window, qapp, refresh_mock):
    '''Clicking Cancel must set the helper's event, not show an error dialog.'''
    window = make_window()
    vistos = []

    def _renombrar(juego, titulo, cancel_event=None):
        limite = time.monotonic() + 10
        while not cancel_event.is_set() and time.monotonic() < limite:
            time.sleep(0.01)
        vistos.append(cancel_event.is_set())
        raise repository.RepositoryCancelled('renaming was cancelled')

    with mock.patch('wiithon_ng.ui.main_window.RenameDialog', FakeRenameDialog), \
            mock.patch.object(repository, 'rename_title',
                              side_effect=_renombrar), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.rename_action.trigger()
        assert window._write_thread is not None
        assert window._write_progress is not None
        assert window._write_cancel_button is not None
        assert window._write_cancel_button.isEnabled()

        window._write_cancel_button.click()  # real Cancel button click
        assert not window._write_cancel_button.isEnabled()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_not_called()
    assert vistos == [True]
    assert window._write_progress is None
    assert 'Operation cancelled' in window.statusBar().currentMessage()
    assert refresh_mock.call_count == 1
    assert window.rename_action.isEnabled()
    assert window.refresh_action.isEnabled()


def test_repository_cancelled_is_not_reported_as_an_error(
        make_window, qapp, refresh_mock):
    window = make_window()

    with mock.patch.object(
            repository, 'delete_game',
            side_effect=repository.RepositoryCancelled('cancelled')), \
            mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.delete_action.trigger()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_not_called()
    assert refresh_mock.call_count == 1
    assert 'Operation cancelled' in window.statusBar().currentMessage()
    assert window.delete_action.isEnabled()


def test_cancelled_format_refreshes_and_restores_the_partition_state(
        make_window, qapp, refresh_mock):
    '''A cancelled format leaves the partition in an unknown state: the window
    forces a sync (which re-detects the partition type) and re-enables format.'''
    window = make_window()
    select_partition(window, 2)

    with mock.patch.object(
            repository, 'format_partition',
            side_effect=repository.RepositoryCancelled('format was cancelled')), \
            mock.patch.object(QMessageBox, 'warning', return_value=YES), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.format_action.trigger()
        assert window._write_thread is not None
        assert window._write_progress is not None
        window._cancel_write()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_not_called()
    assert refresh_mock.call_count == 1
    assert 'Operation cancelled' in window.statusBar().currentMessage()
    assert window.format_action.isEnabled()


# -------------------------------------------------------------------------- add

def test_add_without_a_partition_only_warns(make_window, qapp):
    window = make_window()

    with mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QFileDialog, 'getOpenFileNames') as dialogo:
        window.add_games()
        qapp.processEvents()

    aviso.assert_called_once()
    dialogo.assert_not_called()


def test_add_reports_progress_and_refreshes(make_window, qapp, refresh_mock,
                                            tmp_path, monkeypatch):
    herramienta = fake_helper(tmp_path, (
        "if 'add' in sys.argv:\n"
        "    print('10%', flush=True)\n"
        "    time.sleep(0.2)\n"
        "    print('100%', flush=True)\n"
        "sys.exit(0)\n"))
    monkeypatch.setenv('WIITHON_NG_WWT', herramienta)

    window = make_window()
    select_partition(window, 1)
    imagen = tmp_path / 'game.iso'
    wii_iso(imagen)

    with mock.patch.object(
            QFileDialog, 'getOpenFileNames',
            return_value=([str(imagen)], '')), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_action.trigger()

        assert window._batch is not None
        assert window._progress is not None
        assert not window.add_action.isEnabled()
        assert wait_until(
            qapp, lambda: window._batch is not None
            and window._batch['percent'] >= 10)
        assert window._progress.maximum() == 100
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert refresh_mock.call_count == 1
    assert 'Added 1 game' in window.statusBar().currentMessage()
    assert window.add_action.isEnabled()


def test_add_can_be_cancelled(make_window, qapp, refresh_mock, tmp_path,
                              monkeypatch):
    herramienta = fake_helper(tmp_path, (
        "if 'add' in sys.argv:\n"
        "    print('10%', flush=True)\n"
        "    time.sleep(5)\n"
        "sys.exit(0)\n"))
    monkeypatch.setenv('WIITHON_NG_WWT', herramienta)

    window = make_window()
    select_partition(window, 1)
    imagen = tmp_path / 'game.iso'
    wii_iso(imagen)

    with mock.patch.object(
            QFileDialog, 'getOpenFileNames',
            return_value=([str(imagen)], '')), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_action.trigger()
        assert wait_until(
            qapp, lambda: window._batch is not None
            and window._batch['percent'] >= 10)

        window._cancel_batch()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert refresh_mock.call_count == 1
    assert 'cancelled' in window.statusBar().currentMessage().lower()
    assert window.add_action.isEnabled()


def test_add_failure_is_reported(make_window, qapp, refresh_mock, tmp_path,
                                 monkeypatch):
    herramienta = fake_helper(tmp_path, (
        "if 'add' in sys.argv:\n"
        "    print('error: disk full', flush=True)\n"
        "    sys.exit(19)\n"))
    monkeypatch.setenv('WIITHON_NG_WWT', herramienta)

    window = make_window()
    select_partition(window, 1)
    imagen = tmp_path / 'game.iso'
    wii_iso(imagen)

    with mock.patch.object(
            QFileDialog, 'getOpenFileNames',
            return_value=([str(imagen)], '')), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_action.trigger()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_called_once()
    assert 'disk full' in error.call_args[0][2]
    refresh_mock.assert_not_called()
    assert window.add_action.isEnabled()


# ---------------------------------------------------------------------- extract

def test_extract_refuses_to_overwrite_when_cancelled(make_window, qapp,
                                                     refresh_mock, tmp_path):
    window = make_window()
    juego = window._selected_game()
    salida = repository.extracted_path(juego, str(tmp_path), 'iso')
    with open(salida, 'wb') as fichero:
        fichero.write(b'old')

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory', return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(QMessageBox, 'question', return_value=NO):
        window.extract_action.trigger()
        qapp.processEvents()

    assert os.path.exists(salida)
    assert window._batch is None
    refresh_mock.assert_not_called()


def test_extract_creates_the_file_and_refreshes(make_window, qapp,
                                                refresh_mock, tmp_path,
                                                monkeypatch):
    salida = repository.extracted_path(GAMES[0], str(tmp_path), 'iso')
    helper = fake_helper(
        tmp_path,
        "if 'extract' in sys.argv:\n"
        "    destino = sys.argv[sys.argv.index('-D') + 1]\n"
        "    open(os.path.join(destino, %r), 'w').close()\n"
        "sys.exit(0)\n" % os.path.basename(salida))
    monkeypatch.setenv('WIITHON_NG_WWT', helper)

    window = make_window()
    assert window._selected_game().idgame == GAMES[0].idgame

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory', return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert os.path.exists(salida)
    assert refresh_mock.call_count == 1
    assert 'Extraction finished' in window.statusBar().currentMessage()


# ------------------------------------------------------------------- selection

def test_progress_after_the_batch_closed_is_ignored(make_window, qapp):
    '''QProgressDialog.setValue pumps events; a late progress event must not
    touch a closed dialog or a cleared batch.'''
    window = make_window()
    tarea = Task(JobKind.ADD, ('/dev/sdb1', '/tmp/x.iso'))
    window._batch = {
        'kind': 'add',
        'tasks': {tarea.id: (tarea, 'x.iso')},
        'total': 1,
        'done': 0,
        'added': 0,
        'cancelled': 0,
        'failures': [],
        'percent': 0.0,
        'verify': None,
        'cancelling': False,
        'selection': None,
    }
    dialogo = mock.Mock()
    dialogo.maximum.return_value = 100

    def _cerrar(_valor):
        window._finish_batch(window._batch)

    dialogo.setValue.side_effect = _cerrar
    window._progress = dialogo

    with mock.patch.object(QMessageBox, 'critical'):
        window._on_task_progress(tarea, Progress(50))

    assert window._batch is None
    dialogo.setLabelText.assert_not_called()


def test_refresh_restores_the_selected_game(make_window, qapp):
    window = make_window()

    window._pending_selection = ('game', '/dev/sdc1', 'RZDE01')
    window._on_refreshed(True, list(PARTITIONS), list(GAMES))
    qapp.processEvents()

    juego = window._selected_game()
    assert juego is not None and juego.idgame == 'RZDE01'


def test_refresh_falls_back_to_the_first_row(make_window, qapp):
    window = make_window()

    window._pending_selection = ('game', '/dev/sdb1', 'GONE00')
    window._on_refreshed(True, list(PARTITIONS), list(GAMES))
    qapp.processEvents()

    assert window._selected_row() == 0
