#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for keyboard navigation/shortcuts and drag-and-drop import.

Keyboard navigation relies on the table view's built-in row navigation plus
action shortcuts (Delete, F2, Ctrl+E, Ctrl+O, Ctrl+F).  Drops of ISO/WBFS/WDF
files, RAR/7z archives and folders must reuse the normal add flow with a
confirmation, pre-checks, error prompts and the shared task queue.
'''

import os
import time
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtCore import (  # noqa: E402
    QItemSelectionModel, QMimeData, QPointF, Qt, QUrl,
)
from PySide6.QtGui import QDropEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QFileDialog, QMessageBox  # noqa: E402

from wiithon_ng.core import config  # noqa: E402
from wiithon_ng import repository  # noqa: E402
from wiithon_ng.main_window import MainWindow  # noqa: E402
from wiithon_ng.theme import apply_theme  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No

DEVICE = '/dev/sdb1'
PARTITION = repository.PartitionInfo(
    DEVICE, 'wbfs', 12.0, 40.0, 52.0, 'USB')
GAMES = (
    repository.GameInfo('MKWEE9', 'Mario Kart Wii', 3.8, DEVICE),
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, DEVICE),
    repository.GameInfo('RZDE01', 'The Legend of Zelda', 4.0, DEVICE),
)


def seed_library(partitions=(PARTITION,), games=GAMES):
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


def wii_iso(path, idgame='RABC12', title='Dropped Game'):
    cabecera = bytearray(0x100)
    cabecera[0:6] = idgame.encode('ascii')
    cabecera[0x18:0x1C] = repository.WII_MAGIC.to_bytes(4, 'big')
    texto = title.encode('utf-8')[:0x40]
    cabecera[0x20:0x20 + len(texto)] = texto
    path.write_bytes(bytes(cabecera))
    return path


def fake_helper(tmp_path, body, name='fake_dnd_wbfs.py'):
    ruta = tmp_path / name
    ruta.write_text('#!/usr/bin/env python3\n'
                    'import os\n'
                    'import sys\n'
                    'import time\n' + body, encoding='utf-8')
    ruta.chmod(0o755)
    return str(ruta)


def mime_for(*paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
    return mime


class FakeDropEvent:
    def __init__(self, mime):
        self._mime = mime
        self.accepted = False
        self.ignored = False

    def mimeData(self):
        return self._mime

    def acceptProposedAction(self):
        self.accepted = True

    def ignore(self):
        self.ignored = True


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

    def _make(partitions=(PARTITION,), games=GAMES):
        seed_library(partitions, games)
        ventana = MainWindow()
        ventanas.append(ventana)
        ventana.show()
        ventana.activateWindow()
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


def press_ctrl_key(window, key):
    '''Send Ctrl+key through the window and release Ctrl cleanly.

    ``QTest.keyClick`` with a modifier on a QWindow leaves
    ``QGuiApplication.keyboardModifiers()`` sticky in offscreen Qt, which
    would leak into later tests and alter table selection commands.
    '''
    handle = window.windowHandle()
    QTest.keyPress(handle, Qt.Key.Key_Control)
    QTest.keyClick(handle, key, Qt.KeyboardModifier.ControlModifier)
    QTest.keyRelease(handle, Qt.Key.Key_Control)


def select_games(window, *idgames):
    seleccion = window.table.selectionModel()
    seleccion.clearSelection()
    for idgame in idgames:
        for row in range(window.model.rowCount()):
            if window.model.game_at(row).idgame == idgame:
                seleccion.select(
                    window.model.index(row, 0),
                    QItemSelectionModel.SelectionFlag.Select
                    | QItemSelectionModel.SelectionFlag.Rows)
                break


# --------------------------------------------------------------- keyboard nav

def test_arrow_home_end_navigate_the_game_list(make_window, qapp):
    window = make_window()
    window.table.setFocus()
    qapp.processEvents()
    assert window._selected_game().idgame == 'MKWEE9'  # first row selected

    QTest.keyClick(window.windowHandle(), Qt.Key.Key_Down)
    qapp.processEvents()
    assert window._selected_game().idgame == 'SMNE01'

    QTest.keyClick(window.windowHandle(), Qt.Key.Key_End)
    qapp.processEvents()
    assert window._selected_game().idgame == 'RZDE01'

    QTest.keyClick(window.windowHandle(), Qt.Key.Key_Home)
    qapp.processEvents()
    assert window._selected_game().idgame == 'MKWEE9'

    QTest.keyClick(window.windowHandle(), Qt.Key.Key_PageDown)
    qapp.processEvents()
    assert window._selected_game() is not None


def test_common_action_shortcuts_are_assigned(make_window):
    window = make_window()
    assert window.delete_action.shortcut().toString() in ('Delete', 'Del')
    assert window.rename_action.shortcut().toString() == 'F2'
    assert window.extract_action.shortcut().toString() == 'Ctrl+E'
    assert window.add_action.shortcut().toString() == 'Ctrl+O'
    assert window.refresh_action.shortcut().toString() == 'F5'
    assert window._search_shortcut.key().toString() == 'Ctrl+F'


def test_delete_shortcut_asks_for_confirmation(make_window, qapp):
    window = make_window()
    window.table.setFocus()
    qapp.processEvents()

    with mock.patch.object(
            QMessageBox, 'question', return_value=NO) as pregunta:
        QTest.keyClick(window.windowHandle(), Qt.Key.Key_Delete)
        qapp.processEvents()

    pregunta.assert_called_once()
    assert window._batch is None


def test_f2_shortcut_opens_rename(make_window, qapp):
    window = make_window()
    window.table.setFocus()
    qapp.processEvents()

    with mock.patch('wiithon_ng.main_window.RenameDialog') as dialogo:
        dialogo.return_value.exec.return_value = 0
        QTest.keyClick(window.windowHandle(), Qt.Key.Key_F2)
        qapp.processEvents()

    dialogo.assert_called_once()


def test_ctrl_e_shortcut_starts_extract_prompt(make_window, qapp):
    window = make_window()
    window.table.setFocus()
    qapp.processEvents()

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory', return_value='') as dialogo:
        press_ctrl_key(window, Qt.Key.Key_E)
        qapp.processEvents()

    dialogo.assert_called_once()


def test_ctrl_f_focuses_the_search_box(make_window, qapp):
    window = make_window()
    window.search.setText('Mario')
    window.table.setFocus()
    qapp.processEvents()
    assert not window.search.hasFocus()

    press_ctrl_key(window, Qt.Key.Key_F)
    qapp.processEvents()
    assert window.search.hasFocus()
    assert window.search.selectedText() == 'Mario'


# ------------------------------------------------------------------ drag/drop

def test_drag_enter_accepts_local_urls_and_rejects_text(make_window):
    window = make_window()
    event = FakeDropEvent(mime_for('/tmp/game.iso'))
    window.dragEnterEvent(event)
    assert event.accepted is True

    text = QMimeData()
    text.setText('not a file')
    rejected = FakeDropEvent(text)
    window.dragEnterEvent(rejected)
    assert rejected.ignored is True


def test_table_event_filter_handles_drop(make_window, tmp_path):
    window = make_window()
    imagen = wii_iso(tmp_path / 'game.iso')
    mime = mime_for(imagen)
    event = QDropEvent(
        QPointF(5, 5), Qt.DropAction.CopyAction, mime,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)

    with mock.patch.object(window, 'handle_dropped_paths') as manejar:
        handled = window.eventFilter(window.table.viewport(), event)

    assert handled is True
    manejar.assert_called_once_with([str(imagen)])


def test_drop_without_a_target_partition_shows_an_error(make_window, tmp_path):
    window = make_window(partitions=(), games=())
    imagen = wii_iso(tmp_path / 'game.iso')

    with mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(MainWindow, '_start_batch') as lote:
        assert window.handle_dropped_paths([str(imagen)]) is False

    aviso.assert_called_once()
    lote.assert_not_called()


def test_drop_of_unsupported_files_warns_and_does_nothing(
        make_window, tmp_path):
    window = make_window()
    window.sidebar_list.setCurrentRow(1)
    archivo = tmp_path / 'notes.txt'
    archivo.write_text('hello', encoding='utf-8')

    with mock.patch.object(QMessageBox, 'warning') as aviso, \
            mock.patch.object(QMessageBox, 'question') as pregunta, \
            mock.patch.object(MainWindow, '_start_batch') as lote:
        assert window.handle_dropped_paths([str(archivo)]) is False

    aviso.assert_called_once()
    assert 'No supported' in aviso.call_args[0][2]
    pregunta.assert_not_called()
    lote.assert_not_called()


def test_drop_confirmation_cancel_does_nothing(make_window, tmp_path):
    window = make_window()
    window.sidebar_list.setCurrentRow(1)
    imagen = wii_iso(tmp_path / 'game.iso')

    with mock.patch.object(QMessageBox, 'question', return_value=NO) as pregunta, \
            mock.patch.object(MainWindow, '_start_batch') as lote:
        assert window.handle_dropped_paths([str(imagen)]) is False

    pregunta.assert_called_once()
    assert DEVICE in pregunta.call_args[0][2]
    lote.assert_not_called()


def test_drop_of_image_confirms_and_runs_the_add_flow(
        make_window, qapp, refresh_mock, tmp_path, monkeypatch):
    helper = fake_helper(
        tmp_path,
        "if 'add' in sys.argv:\n"
        "    print('100%', flush=True)\n"
        "sys.exit(0)\n")
    monkeypatch.setattr(config, 'WBFS_APP', helper)
    window = make_window()
    window.sidebar_list.setCurrentRow(1)
    imagen = wii_iso(tmp_path / 'game.iso')

    with mock.patch.object(QMessageBox, 'question', return_value=YES) as pregunta, \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        assert window.handle_dropped_paths([str(imagen)]) is True
        lote = window._batch
        assert lote is not None and lote['kind'] == 'add_drop'
        assert lote['total'] == 1
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    pregunta.assert_called_once()
    assert '1 item(s)' in pregunta.call_args[0][2]
    assert DEVICE in pregunta.call_args[0][2]
    error.assert_not_called()
    textos = [llamada[0][2] for llamada in
              (aviso.call_args_list + aviso2.call_args_list)]
    assert any('Dropped add: 1 added, 0 skipped, 0 failed' in texto
               for texto in textos)
    assert refresh_mock.call_count == 1


def test_drop_of_folder_and_archive_reuses_scan_and_precheck(
        make_window, qapp, refresh_mock, tmp_path, monkeypatch):
    helper = fake_helper(
        tmp_path,
        "if 'add' in sys.argv:\n"
        "    sys.exit(0)\n")
    monkeypatch.setattr(config, 'WBFS_APP', helper)
    window = make_window()
    window.sidebar_list.setCurrentRow(1)

    carpeta = tmp_path / 'library'
    carpeta.mkdir()
    wii_iso(carpeta / 'game.iso', 'RABC12')
    archivo = tmp_path / 'bundle.rar'
    archivo.write_bytes(b'rar')
    suelto = tmp_path / 'readme.txt'
    suelto.write_text('x', encoding='utf-8')
    resultado = repository.ArchiveAddResult(
        archive=str(archivo), tool='fake',
        added=(repository.GameInfo('ZXYZ99', 'Archived', 1.0, DEVICE),))

    with mock.patch.object(
            repository, 'archive_tools', return_value=[object()]), \
            mock.patch.object(
                repository, 'add_archive', return_value=resultado), \
            mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        assert window.handle_dropped_paths(
            [str(carpeta), str(archivo), str(suelto)]) is True
        lote = window._batch
        assert lote is not None and lote['kind'] == 'add_drop'
        assert lote['total'] == 2
        assert lote['invalid'] == 1
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    textos = [llamada[0][2] for llamada in
              (aviso.call_args_list + aviso2.call_args_list)]
    assert any('Some files were skipped' in texto
               and 'readme.txt' in texto for texto in textos)
    resumen = next(texto for texto in textos if 'Dropped add:' in texto)
    assert '2 added, 0 skipped, 1 failed' in resumen
    assert refresh_mock.call_count == 1


def test_drop_archive_without_extractor_reports_an_error(
        make_window, tmp_path):
    window = make_window()
    window.sidebar_list.setCurrentRow(1)
    archivo = tmp_path / 'bundle.rar'
    archivo.write_bytes(b'rar')

    with mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(
                repository, 'archive_tools', return_value=[]), \
            mock.patch.object(QMessageBox, 'critical') as error, \
            mock.patch.object(MainWindow, '_start_batch') as lote:
        assert window.handle_dropped_paths([str(archivo)]) is False

    error.assert_called_once()
    assert 'extractor' in error.call_args[0][2]
    lote.assert_not_called()
