#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for the FAT32 `wbfs/` library write UI wiring.

The sidebar and action enablement are covered in ``test_fat32_ui.py``; these
tests drive the real Qt window and task queue to pin the wiring itself: add,
extract, batch delete, rename, archive add and folder add on a FAT32 library
must route through the FAT32-aware repository helpers, keep progress and
cancellation, and refresh/restore the selection afterwards.
'''

import os
import threading
import time
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtCore import QItemSelectionModel  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QFileDialog, QInputDialog, QMessageBox,
)

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui.main_window import MainWindow  # noqa: E402
from wiithon_ng.services.progress import Progress  # noqa: E402
from wiithon_ng.services.tasks import JobKind  # noqa: E402
from wiithon_ng.ui.theme import apply_theme  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No

DEVICE = '/dev/sdd1'
GAMES = (
    repository.GameInfo('RZDE01', 'The Legend of Zelda', 4.0, DEVICE),
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, DEVICE),
)


def _partition(mount_point):
    return repository.PartitionInfo(
        DEVICE, 'fat32', 10.0, 50.0, 60.0, 'SD', games=2,
        library_path=os.path.join(mount_point, 'wbfs'),
        mount_point=mount_point, has_wbfs_library=True)


def seed_library(partition, games):
    with repository._session() as session:
        particion = Particion([
            partition.device, partition.kind, '%.1fG' % partition.used_gb,
            '%.1fG' % partition.free_gb, '%.1fG' % partition.total_gb,
            partition.vendor, ''])
        session.add(particion)
        session.flush()
        for info in games:
            juego = Juego([info.idgame, info.title, str(info.size_gb)])
            juego.particion = particion
            session.add(juego)


def wii_iso(path, idgame='RABC12', title='Dropped Game'):
    cabecera = bytearray(0x100)
    cabecera[0:6] = idgame.encode('ascii')
    cabecera[0x18:0x1C] = repository.WII_MAGIC.to_bytes(4, 'big')
    texto = title.encode('utf-8')[:0x40]
    cabecera[0x20:0x20 + len(texto)] = texto
    path.write_bytes(bytes(cabecera))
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
    apply_theme(qapp)
    return qapp


@pytest.fixture()
def refresh_mock():
    with mock.patch.object(MainWindow, 'refresh_library') as refresco:
        yield refresco


@pytest.fixture()
def make_window(qapp, empty_library, refresh_mock, tmp_path, monkeypatch):
    mount = tmp_path / 'mount'
    (mount / 'wbfs').mkdir(parents=True)
    monkeypatch.setattr(
        repository, '_mount_table',
        lambda path='/proc/mounts': [(DEVICE, str(mount), 'vfat')])
    partition = _partition(str(mount))
    ventanas = []

    def _make(games=GAMES):
        seed_library(partition, games)
        ventana = MainWindow()
        ventanas.append(ventana)
        ventana._on_refreshed(True, [partition], list(games))
        qapp.processEvents()
        refresh_mock.reset_mock()
        return ventana

    yield _make, mount

    for ventana in ventanas:
        ventana._cancel_batch()
        wait_until(qapp, lambda: ventana._batch is None, timeout=5)
        ventana.close()
        qapp.processEvents()
        ventana.deleteLater()
    qapp.processEvents()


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


# ----------------------------------------------------------------------- add

def test_add_on_fat32_library_uses_repository_add_game(
        make_window, qapp, refresh_mock, tmp_path):
    make, _mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    imagen = wii_iso(tmp_path / 'new.iso')
    llamadas = []
    progreso = []

    def _add(device, path, cancel_event=None, on_progress=None):
        llamadas.append((device, path, cancel_event))
        if on_progress is not None:
            on_progress(Progress(50))
        return repository.GameInfo('RABC12', 'Dropped Game', 1.0, device)

    with mock.patch.object(repository, 'add_game', side_effect=_add), \
            mock.patch.object(
                QFileDialog, 'getOpenFileNames',
                return_value=([str(imagen)], '')), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_action.trigger()
        lote = window._batch
        assert lote is not None and lote['kind'] == 'add'
        tarea = next(iter(lote['tasks'].values()))[0]
        assert tarea.kind is JobKind.ADD
        assert tarea.handler is not None
        assert tarea.args == (DEVICE, str(imagen))
        assert wait_until(
            qapp, lambda: lote.get('percent', 0) >= 50)
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert len(llamadas) == 1
    assert llamadas[0][0] == DEVICE and llamadas[0][1] == str(imagen)
    assert isinstance(llamadas[0][2], threading.Event)
    assert refresh_mock.call_count == 1
    assert 'Added 1 game' in window.statusBar().currentMessage()
    assert window.add_action.isEnabled()


def test_add_on_fat32_library_can_be_cancelled(
        make_window, qapp, refresh_mock, tmp_path):
    make, _mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    imagen = wii_iso(tmp_path / 'slow.iso')
    vistos = []

    def _add(device, path, cancel_event=None, on_progress=None):
        limite = time.monotonic() + 10
        while not cancel_event.is_set() and time.monotonic() < limite:
            time.sleep(0.01)
        vistos.append(cancel_event.is_set())
        raise repository.RepositoryCancelled('cancelled')

    with mock.patch.object(repository, 'add_game', side_effect=_add), \
            mock.patch.object(
                QFileDialog, 'getOpenFileNames',
                return_value=([str(imagen)], '')), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_action.trigger()
        assert window._batch is not None
        assert wait_until(qapp, lambda: window._batch is not None)
        time.sleep(0.05)
        window._cancel_batch()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert vistos == [True]
    assert refresh_mock.call_count == 1
    assert 'cancelled' in window.statusBar().currentMessage().lower()


def test_add_on_fat32_library_reports_failure(
        make_window, qapp, refresh_mock, tmp_path):
    make, _mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    imagen = wii_iso(tmp_path / 'bad.iso')

    with mock.patch.object(
            repository, 'add_game',
            side_effect=repository.RepositoryError('disk full')), \
            mock.patch.object(
                QFileDialog, 'getOpenFileNames',
                return_value=([str(imagen)], '')), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_action.trigger()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_called_once()
    assert 'disk full' in error.call_args[0][2]
    refresh_mock.assert_not_called()


def test_fat32_add_precheck_uses_fat32_add_target(
        make_window, qapp, refresh_mock, tmp_path):
    make, mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    imagen = wii_iso(tmp_path / 'too_big.iso')
    objetivo = repository.Fat32AddTarget(
        image_path=str(imagen), device=DEVICE, idgame='RABC12',
        errors=('Not enough free space on %s' % mount,))

    with mock.patch.object(
            repository, 'fat32_add_target', return_value=objetivo) as chequeo, \
            mock.patch.object(
                QFileDialog, 'getOpenFileNames',
                return_value=([str(imagen)], '')), \
            mock.patch.object(QMessageBox, 'warning') as aviso:
        window.add_action.trigger()
        qapp.processEvents()

    chequeo.assert_called_once_with(
        DEVICE, str(imagen), seen_paths=[])
    aviso.assert_called_once()
    assert 'Not enough free space' in aviso.call_args[0][2]
    assert window._batch is None


# ------------------------------------------------------------------- extract

def test_extract_on_fat32_library_uses_repository_extract_game(
        make_window, qapp, refresh_mock, tmp_path):
    make, _mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    select_games(window, 'RZDE01')
    juego = window._selected_game()
    salida = repository.extract_target(juego, str(tmp_path), 'iso').path
    llamadas = []

    def _extract(game, destination, formato='iso',
                 wbfs_format=repository.DEFAULT_WBFS_OUTPUT, overwrite=False,
                 cancel_event=None, on_progress=None):
        llamadas.append((game, destination, formato, wbfs_format, overwrite,
                         cancel_event))
        if on_progress is not None:
            on_progress(repository.Progress(100.0, 'copied'))
        open(salida, 'w').close()
        return salida

    with mock.patch.object(repository, 'extract_game', side_effect=_extract), \
            mock.patch.object(
                QFileDialog, 'getExistingDirectory',
                return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        lote = window._batch
        assert lote is not None and lote['kind'] == 'extract'
        tarea = next(iter(lote['tasks'].values()))[0]
        assert tarea.kind is JobKind.EXTRACT
        assert tarea.handler is not None
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert len(llamadas) == 1
    assert llamadas[0][0] == juego
    assert llamadas[0][1] == str(tmp_path)
    assert llamadas[0][2] == 'iso'
    assert llamadas[0][4] is True
    assert isinstance(llamadas[0][5], threading.Event)
    assert os.path.exists(salida)
    assert refresh_mock.call_count == 1


def test_extract_wdf_from_fat32_library_is_refused_by_precheck(
        make_window, qapp, refresh_mock, tmp_path):
    make, _mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    select_games(window, 'RZDE01')

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('WDF image', True)), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        qapp.processEvents()

    error.assert_called_once()
    assert 'WDF' in error.call_args[0][2]
    assert window._batch is None
    refresh_mock.assert_not_called()


# -------------------------------------------------------------------- delete

def test_batch_delete_on_fat32_library_uses_repository_delete_game(
        make_window, qapp, refresh_mock):
    make, _mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    select_games(window, 'RZDE01', 'SMNE01')
    juegos = [window.model.game_at(row) for row in range(window.model.rowCount())]
    borrados = []

    def _delete(game, cancel_event=None):
        borrados.append((game, cancel_event))

    with mock.patch.object(repository, 'delete_game', side_effect=_delete), \
            mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.delete_action.trigger()
        lote = window._batch
        assert lote is not None and lote['kind'] == 'delete'
        for tarea, _label in lote['tasks'].values():
            assert tarea.kind is JobKind.DELETE
            assert tarea.handler is not None
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert {juego.idgame for juego, _event in borrados} == {
        'RZDE01', 'SMNE01'}
    assert all(isinstance(event, threading.Event)
               for _juego, event in borrados)
    assert len(juegos) == 2
    assert refresh_mock.call_count == 1
    assert 'Batch delete: 2 succeeded, 0 failed, 0 cancelled' \
        in window.statusBar().currentMessage()


# -------------------------------------------------------------------- rename

def test_rename_on_fat32_library_uses_repository_helpers(
        make_window, qapp, refresh_mock):
    make, _mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    select_games(window, 'RZDE01')
    juego = window._selected_game()

    class FakeDialog:
        def __init__(self, game, parent=None):
            self.game = game

        def exec(self):
            return 1

        def values(self):
            return 'Zelda Renamed', 'ZEL001'

    with mock.patch('wiithon_ng.ui.main_window.RenameDialog', FakeDialog), \
            mock.patch.object(
                repository, 'rename_title',
                return_value=repository.GameInfo(
                    'RZDE01', 'Zelda Renamed', 4.0, DEVICE)) as titulo, \
            mock.patch.object(
                repository, 'rename_idgame',
                return_value=repository.GameInfo(
                    'ZEL001', 'Zelda Renamed', 4.0, DEVICE)) as idgame, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.rename_action.trigger()
        assert wait_until(qapp, lambda: window._write_thread is None)

    error.assert_not_called()
    titulo.assert_called_once_with(
        juego, 'Zelda Renamed', cancel_event=mock.ANY)
    idgame.assert_called_once()
    assert idgame.call_args[0][1] == 'ZEL001'
    assert refresh_mock.call_count == 1
    assert window._pending_selection == ('game', DEVICE, 'ZEL001')


# ---------------------------------------------------------- archive / folder

def test_add_archive_on_fat32_library_queues_archive_task(
        make_window, qapp, refresh_mock, tmp_path):
    make, _mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    archivo = tmp_path / 'games.rar'
    archivo.write_bytes(b'rar')
    resultado = repository.ArchiveAddResult(
        archive=str(archivo), tool='fake',
        added=(repository.GameInfo('RABC12', 'Added', 1.0, DEVICE),))

    with mock.patch.object(
            repository, 'archive_tools', return_value=[object()]), \
            mock.patch.object(
                repository, 'add_archive', return_value=resultado), \
            mock.patch.object(
                QFileDialog, 'getOpenFileNames',
                return_value=([str(archivo)], '')), \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_archive_action.trigger()
        lote = window._batch
        assert lote is not None and lote['kind'] == 'add_archive'
        tarea = next(iter(lote['tasks'].values()))[0]
        assert tarea.kind is JobKind.RAR_ADD
        assert tarea.handler is not None
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    textos = [llamada[0][2] for llamada in
              (aviso.call_args_list + aviso2.call_args_list)]
    assert any('Archive add: 1 added, 0 skipped, 0 failed' in texto
               for texto in textos)
    assert refresh_mock.call_count == 1


def test_add_folder_on_fat32_library_routes_images_through_repository(
        make_window, qapp, refresh_mock, tmp_path):
    make, _mount = make_window
    window = make()
    window.sidebar_list.setCurrentRow(1)
    carpeta = tmp_path / 'library'
    carpeta.mkdir()
    imagen = wii_iso(carpeta / 'game.iso', 'RABC12')
    llamadas = []

    def _add(device, path, cancel_event=None, on_progress=None):
        llamadas.append((device, path))
        return repository.GameInfo('RABC12', 'Dropped Game', 1.0, device)

    with mock.patch.object(repository, 'add_game', side_effect=_add), \
            mock.patch.object(
                QFileDialog, 'getExistingDirectory',
                return_value=str(carpeta)), \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_folder_action.trigger()
        assert wait_until(qapp, lambda: window._batch is not None)
        lote = window._batch
        assert lote is not None and lote['kind'] == 'add_folder'
        tarea = next(iter(lote['tasks'].values()))[0]
        assert tarea.kind is JobKind.ADD
        assert tarea.handler is not None
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert llamadas == [(DEVICE, str(imagen))]
    textos = [llamada[0][2] for llamada in
              (aviso.call_args_list + aviso2.call_args_list)]
    assert any('Folder add: 1 added, 0 skipped, 0 failed' in texto
               for texto in textos)
    assert refresh_mock.call_count == 1
