#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for multi-selection and the batch write actions.

The list now uses Qt's extended selection, so the details panel has to switch
to a summary, Rename must stay single-game and Extract/Delete must act on the
whole selection.  Batch delete and batch extract run through the real task
queue against fake helpers, which lets the tests cover progress, cancellation
and partial failures without any hardware.
'''

import os
import time
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtCore import QItemSelectionModel  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractItemView, QFileDialog, QInputDialog, QMessageBox,
)

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui.main_window import MainWindow  # noqa: E402
from wiithon_ng.ui.theme import apply_theme  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No

PARTITIONS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 20.0, 40.0, 60.0, 'USB'),
    repository.PartitionInfo(
        '/dev/sdc1', 'fat32', 30.0, 60.0, 90.0, 'SD',
        library_path='/run/media/SD/wbfs', mount_point='/run/media/SD',
        has_wbfs_library=True),
)

GAMES = (
    repository.GameInfo('MKWEE9', 'Mario Kart Wii', 3.8, '/dev/sdb1'),
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, '/dev/sdb1'),
    repository.GameInfo('RZDE01', 'The Legend of Zelda', 4.0, '/dev/sdc1'),
    repository.GameInfo('WSPE01', 'Wii Sports', 0.4, '/dev/sdb1'),
)


def seed_library(partitions, games):
    '''Mirror the rows shown by ``_on_refreshed`` in the library database.'''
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


def fake_helper(tmp_path, body, name='fake_batch_wbfs.py'):
    ruta = tmp_path / name
    ruta.write_text('#!/usr/bin/env python3\n'
                    'import os\n'
                    'import sys\n'
                    'import time\n' + body, encoding='utf-8')
    ruta.chmod(0o755)
    return str(ruta)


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


def row_of(window, idgame):
    for fila in range(window.model.rowCount()):
        if window.model.game_at(fila).idgame == idgame:
            return fila
    raise AssertionError('game %s is not in the model' % idgame)


def select_games(window, *idgames):
    '''Select rows by IDGAME with the same flags Ctrl/Shift produce.'''
    modelo = window.model
    seleccion = window.table.selectionModel()
    seleccion.clearSelection()
    for idgame in idgames:
        indice = modelo.index(row_of(window, idgame), 0)
        seleccion.select(
            indice,
            QItemSelectionModel.SelectionFlag.Select
            | QItemSelectionModel.SelectionFlag.Rows)


# ----------------------------------------------------------------- selection

def test_list_uses_extended_selection(make_window):
    window = make_window()
    assert window.table.selectionMode() \
        == QAbstractItemView.SelectionMode.ExtendedSelection


def test_extended_selection_accumulates_rows(make_window):
    '''Ctrl/Shift rely on extended mode; additive selection keeps both rows.'''
    window = make_window()
    select_games(window, 'MKWEE9')
    assert len(window._selected_games()) == 1

    seleccion = window.table.selectionModel()
    seleccion.select(
        window.model.index(row_of(window, 'SMNE01'), 0),
        QItemSelectionModel.SelectionFlag.Select
        | QItemSelectionModel.SelectionFlag.Rows)

    assert [juego.idgame for juego in window._selected_games()] \
        == ['MKWEE9', 'SMNE01']


def test_multi_selection_shows_a_summary_and_keeps_rename_single(make_window):
    window = make_window()
    select_games(window, 'MKWEE9', 'SMNE01')

    assert [juego.idgame for juego in window._selected_games()] \
        == ['MKWEE9', 'SMNE01']
    assert window.detail_title.text() == '2 games selected'
    assert 'Batch actions apply' in window.detail_notice.text()
    assert window.rename_action.isEnabled() is False
    assert window.rename_button.isEnabled() is False
    assert window.extract_action.isEnabled() is True
    assert window.delete_action.isEnabled() is True
    assert window.extract_button.isEnabled() is True
    assert window.delete_button.isEnabled() is True


def test_multi_selection_including_a_fat32_library_is_enabled(make_window):
    window = make_window()
    select_games(window, 'MKWEE9', 'RZDE01')  # one WBFS, one FAT32 library

    assert len(window._selected_games()) == 2
    assert window.extract_action.isEnabled() is True
    assert window.delete_action.isEnabled() is True
    assert window.extract_button.isEnabled() is True
    assert window.delete_button.isEnabled() is True
    assert window.rename_action.isEnabled() is False


def test_single_selection_keeps_the_old_details_view(make_window):
    window = make_window()
    select_games(window, 'SMNE01')

    assert window.detail_title.text() == 'New Super Mario Bros. Wii'
    assert window.rename_action.isEnabled() is True
    assert window.detail_notice.isVisible() is False


# -------------------------------------------------------------- batch delete

def test_batch_delete_asks_once_and_queues_every_game(
        make_window, qapp, refresh_mock, tmp_path, monkeypatch):
    monkeypatch.setenv('WIITHON_NG_WWT', fake_helper(tmp_path, 'sys.exit(0)\n'))
    window = make_window()
    select_games(window, 'MKWEE9', 'SMNE01')

    with mock.patch.object(QMessageBox, 'question', return_value=YES) as pregunta, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.delete_action.trigger()

        assert window._batch is not None
        assert window._batch['kind'] == 'delete'
        assert window._batch['total'] == 2
        assert window._batch['grouped'] is True
        assert window._progress is not None
        assert not window.delete_action.isEnabled()
        assert wait_until(qapp, lambda: window._batch is None)

    pregunta.assert_called_once()
    assert '2 games' in pregunta.call_args[0][2]
    error.assert_not_called()
    assert refresh_mock.call_count == 1
    assert window._pending_selection[0] == 'row'
    assert 'Batch delete: 2 succeeded, 0 failed, 0 cancelled' \
        in window.statusBar().currentMessage()
    assert window.delete_action.isEnabled() is True


def test_batch_delete_confirmation_cancel_does_nothing(
        make_window, qapp, refresh_mock):
    window = make_window()
    select_games(window, 'MKWEE9', 'SMNE01')

    with mock.patch.object(QMessageBox, 'question', return_value=NO) as pregunta, \
            mock.patch.object(MainWindow, '_start_batch') as lote:
        window.delete_action.trigger()
        qapp.processEvents()

    pregunta.assert_called_once()
    lote.assert_not_called()
    assert window._batch is None
    refresh_mock.assert_not_called()
    assert window.delete_action.isEnabled() is True


# ------------------------------------------------------------- batch extract

def _extract_helper(tmp_path, fail_idgame=None, sleep=0.15):
    '''Fake ``wwt`` that writes the ``ID6=name`` file inside ``-D``.'''
    cuerpo = (
        'fallo = %r\n'
        "if 'extract' in sys.argv:\n"
        "    param = [arg for arg in sys.argv\n"
        "             if '=' in arg and not arg.startswith('-')][0]\n"
        '    idgame, nombre = param.split("=", 1)\n'
        "    destino = sys.argv[sys.argv.index('-D') + 1]\n"
        "    print('10%%', flush=True)\n"
        '    time.sleep(%r)\n'
        '    if idgame == fallo:\n'
        "        print('error: cannot read the disc', flush=True)\n"
        '        sys.exit(19)\n'
        "    open(os.path.join(destino, nombre), 'w').close()\n"
        "    print('100%%', flush=True)\n"
        'sys.exit(0)\n'
    ) % (fail_idgame, sleep)
    return fake_helper(tmp_path, cuerpo)


def test_batch_extract_reports_progress_and_summarises(
        make_window, qapp, refresh_mock, tmp_path, monkeypatch):
    monkeypatch.setenv('WIITHON_NG_WWT', _extract_helper(tmp_path))
    window = make_window()
    select_games(window, 'MKWEE9', 'SMNE01')

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory', return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()

        assert window._batch is not None
        assert window._batch['kind'] == 'extract'
        assert window._batch['total'] == 2
        assert window._batch['grouped'] is True
        assert wait_until(
            qapp, lambda: window._progress is not None
            and window._progress.maximum() == 200)
        assert wait_until(
            qapp, lambda: window._progress is not None
            and '(1/2' in window._progress.labelText())
        assert wait_until(qapp, lambda: window._batch is None)

    error.assert_not_called()
    for idgame in ('MKWEE9', 'SMNE01'):
        juego = next(j for j in GAMES if j.idgame == idgame)
        assert os.path.exists(
            repository.extracted_path(juego, str(tmp_path), 'iso'))
    assert refresh_mock.call_count == 1
    assert 'Batch extraction: 2 succeeded, 0 failed, 0 cancelled' \
        in window.statusBar().currentMessage()


def test_batch_extract_can_be_cancelled_as_a_whole(
        make_window, qapp, refresh_mock, tmp_path, monkeypatch):
    monkeypatch.setenv(
        'WIITHON_NG_WWT', _extract_helper(tmp_path, sleep=5))
    window = make_window()
    select_games(window, 'MKWEE9', 'SMNE01', 'WSPE01')

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory', return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        assert window._batch is not None
        assert window._batch['total'] == 3
        assert wait_until(
            qapp, lambda: window._progress is not None
            and '(1/3' in window._progress.labelText())

        window._cancel_batch()
        assert wait_until(qapp, lambda: window._batch is None)

    error.assert_not_called()
    assert refresh_mock.call_count == 1
    mensaje = window.statusBar().currentMessage()
    assert '0 succeeded' in mensaje
    assert '3 cancelled' in mensaje


def test_batch_extract_reports_partial_failures(
        make_window, qapp, refresh_mock, tmp_path, monkeypatch):
    monkeypatch.setenv(
        'WIITHON_NG_WWT', _extract_helper(tmp_path, fail_idgame='SMNE01'))
    window = make_window()
    select_games(window, 'MKWEE9', 'SMNE01', 'WSPE01')

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory', return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        assert wait_until(qapp, lambda: window._batch is None)

    error.assert_called_once()
    assert 'cannot read the disc' in error.call_args[0][2]
    assert refresh_mock.call_count == 1
    assert 'Batch extraction: 2 succeeded, 1 failed, 0 cancelled' \
        in window.statusBar().currentMessage()
    assert not os.path.exists(
        repository.extracted_path(
            next(j for j in GAMES if j.idgame == 'SMNE01'),
            str(tmp_path), 'iso'))


def test_batch_extract_existing_files_is_confirmed_once(
        make_window, qapp, refresh_mock, tmp_path, monkeypatch):
    monkeypatch.setenv('WIITHON_NG_WWT', _extract_helper(tmp_path))
    window = make_window()
    select_games(window, 'MKWEE9', 'SMNE01')
    for idgame in ('MKWEE9', 'SMNE01'):
        juego = next(j for j in GAMES if j.idgame == idgame)
        salida = repository.extracted_path(juego, str(tmp_path), 'iso')
        with open(salida, 'wb') as fichero:
            fichero.write(b'old')

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory', return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(QMessageBox, 'warning') as aviso, \
            mock.patch.object(QMessageBox, 'question', return_value=YES) as pregunta:
        window.extract_action.trigger()
        assert wait_until(qapp, lambda: window._batch is None)

    aviso.assert_not_called()
    pregunta.assert_called_once()
    assert '2 files already exist' in pregunta.call_args[0][2]
    assert 'Batch extraction: 2 succeeded, 0 failed, 0 cancelled' \
        in window.statusBar().currentMessage()
