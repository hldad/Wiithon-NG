#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for the archive/folder add and clone-all UI.

The window drives the real task queue and repository helpers; a stateful fake
wrapper (`wbfs_stub`) answers ``ls``/``add``/``clonar`` and a small Python
stand-in for ``unrar`` unpacks a ZIP renamed ``.rar``.  That keeps the tests
independent from the non-free binaries while covering progress, cancellation,
the final summary and the sidebar switch to the clone target.
'''

import threading
import time
import zipfile
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

import wbfs_stub  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QFileDialog, QInputDialog, QMessageBox,
)

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui.main_window import MainWindow  # noqa: E402
from wiithon_ng.ui.theme import apply_theme  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

YES = QMessageBox.StandardButton.Yes
NO = QMessageBox.StandardButton.No

SOURCE = '/dev/sdb1'
TARGET = '/dev/sdc1'
FAT32 = '/dev/sdd1'

PARTITIONS = (
    repository.PartitionInfo(SOURCE, 'wbfs', 12.0, 40.0, 52.0, 'USB'),
    repository.PartitionInfo(TARGET, 'wbfs', 0.0, 100.0, 100.0, 'USB2'),
    repository.PartitionInfo(
        FAT32, 'fat32', 30.0, 60.0, 90.0, 'SD',
        library_path='/run/media/SD/wbfs', mount_point='/run/media/SD',
        has_wbfs_library=True),
)

GAMES = (
    repository.GameInfo('AAAA01', 'Existing game', 1.0, SOURCE),
)


def seed_library(partitions, games):
    '''Keep the fake window models and the library database in sync.'''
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


def wii_iso(path, idgame='RABC12', magic=None):
    '''Write the minimal Wii header the format probe reads.'''
    valor = repository.WII_MAGIC if magic is None else magic
    path.write_bytes(
        idgame.encode('ascii') + b'\0' * 18
        + valor.to_bytes(4, 'big') + b'\0' * 4)
    return path


def wii_wbfs(path, idgame='RABC12'):
    '''Minimal WBFS image: WBFS header then the disc header at 0x200.'''
    cabecera = b'WBFS' + b'\0' * 4 + bytes((9, 6, 0, 0))
    path.write_bytes(cabecera + b'\0' * (0x200 - len(cabecera))
                     + idgame.encode('ascii') + b'\0' * 18
                     + repository.WII_MAGIC.to_bytes(4, 'big') + b'\0' * 4)
    return path


def zip_archive(path, entries):
    '''Write a ZIP renamed ``.rar`` so the fake unrar can extract it.'''
    with zipfile.ZipFile(str(path), 'w') as fichero:
        for miembro, datos in entries:
            fichero.writestr(miembro, datos)
    return str(path)


def fake_extractor(fake_tool, body=None):
    '''Executable stand-in for ``bsdtar`` backed by ``zipfile``.'''
    if body is None:
        body = (
            "import zipfile\n"
            "args = sys.argv[1:]\n"
            "if '-tf' in args:\n"
            "    with zipfile.ZipFile(args[args.index('-tf') + 1]) as z:\n"
            "        print('\\n'.join(z.namelist()))\n"
            "    sys.exit(0)\n"
            "destino = args[args.index('-C') + 1]\n"
            "with zipfile.ZipFile(args[args.index('-f') + 1]) as z:\n"
            "    z.extractall(destino)\n"
            "print('50%', flush=True)\n"
            "print('100%', flush=True)\n")
    return str(fake_tool(body, name='fake_bsdtar.py'))


def wait_until(qapp, predicate, timeout=15.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


def dialogs(*patches):
    '''Texts passed to the patched message boxes, in call order.'''
    textos = []
    for parche in patches:
        textos.extend(llamada[0][2] for llamada in parche.call_args_list)
    return textos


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

    def _make(partitions=PARTITIONS, games=()):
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


# --------------------------------------------------------------------- enabling

def test_new_actions_follow_the_partition_and_need_a_second_wbfs(
        make_window, monkeypatch):
    monkeypatch.setenv('WIITHON_NG_WWT', '/bin/sh')
    window = make_window(games=GAMES)

    assert not window.add_archive_action.isEnabled()
    assert not window.add_folder_action.isEnabled()
    assert not window.clone_all_action.isEnabled()

    select_partition(window, 1)  # WBFS source
    assert window.add_archive_action.isEnabled()
    assert window.add_folder_action.isEnabled()
    assert window.clone_all_action.isEnabled()

    select_partition(window, 3)  # writable FAT32 library
    assert window.add_archive_action.isEnabled()
    assert window.add_folder_action.isEnabled()
    assert not window.clone_all_action.isEnabled()


def test_clone_all_needs_another_wbfs_partition(make_window, monkeypatch):
    monkeypatch.setenv('WIITHON_NG_WWT', '/bin/sh')
    ventana = make_window(partitions=(PARTITIONS[0], PARTITIONS[2]))
    select_partition(ventana, 1)

    assert ventana.add_archive_action.isEnabled()
    assert not ventana.clone_all_action.isEnabled()


def test_new_actions_are_disabled_while_a_write_runs(make_window):
    window = make_window(games=GAMES)
    select_partition(window, 1)

    with mock.patch.object(window, '_write_busy', return_value=True):
        window._update_actions()

    assert not window.add_archive_action.isEnabled()
    assert not window.add_folder_action.isEnabled()
    assert not window.clone_all_action.isEnabled()


def test_new_actions_are_in_the_file_menu(make_window):
    window = make_window()
    acciones = [accion.text() for accion in window.menuBar().actions()[0].menu()
                .actions() if accion.text()]

    assert 'Add archive…' in acciones
    assert 'Add folder…' in acciones
    assert 'Clone all games…' in acciones


# ------------------------------------------------------------------ add archive

def test_add_archive_reports_progress_and_the_summary(
        make_window, qapp, refresh_mock, fake_tool, monkeypatch, tmp_path):
    wbfs_stub.install(fake_tool, monkeypatch, tmp_path / 'state.json',
                      {SOURCE: []})
    monkeypatch.setenv('WIITHON_NG_BSDTAR', fake_extractor(fake_tool))
    archivo = zip_archive(tmp_path / 'games.rar',
                          (('nested/game.iso', wii_iso(
                              tmp_path / 'inside.iso', 'RARA01').read_bytes()),))
    window = make_window()
    select_partition(window, 1)
    eventos = []
    window.tasks.taskProgress.connect(
        lambda tarea, progreso: eventos.append(
            (window._progress is not None, progreso.percent,
             progreso.message)))

    with mock.patch.object(
            QFileDialog, 'getOpenFileNames',
            return_value=([archivo], '')), \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_archive_action.trigger()
        lote = window._batch
        assert lote is not None
        assert lote['kind'] == 'add_archive'
        assert lote['total'] == 1
        assert not window.add_archive_action.isEnabled()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert any(visto for visto, _p, _m in eventos)
    assert any(percent == 50.0 for _v, percent, _m in eventos)
    assert any(mensaje.startswith('Adding ') for _v, _p, mensaje in eventos)
    assert [juego.idgame for juego in repository.load_games(SOURCE)] == [
        'RARA01']
    textos = dialogs(aviso, aviso2)
    assert any('Archive add: 1 added, 0 skipped, 0 failed' in texto
               for texto in textos)
    assert refresh_mock.call_count == 1
    assert window.add_archive_action.isEnabled()


def test_add_archive_can_be_cancelled(
        make_window, qapp, refresh_mock, fake_tool, monkeypatch, tmp_path):
    wbfs_stub.install(fake_tool, monkeypatch, tmp_path / 'state.json',
                      {SOURCE: []})
    pidfile = tmp_path / 'pid'
    monkeypatch.setenv(
        'WIITHON_NG_BSDTAR', fake_extractor(fake_tool, (
            "open(%r, 'w').write(str(os.getpid()))\n"
            "time.sleep(30)\n" % str(pidfile))))
    imagen = wii_iso(tmp_path / 'inside.iso', 'RARB02')
    archivo = zip_archive(tmp_path / 'games.rar',
                          (('game.iso', imagen.read_bytes()),))
    window = make_window()
    select_partition(window, 1)

    with mock.patch.object(
            QFileDialog, 'getOpenFileNames',
            return_value=([archivo], '')), \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_archive_action.trigger()
        assert wait_until(qapp, lambda: pidfile.exists())
        window._cancel_batch()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    textos = dialogs(aviso, aviso2)
    assert any('Cancelled before finishing.' in texto for texto in textos)
    assert repository.load_games(SOURCE) == []
    assert refresh_mock.call_count == 1


def test_add_archive_without_an_extractor_warns(
        make_window, qapp, fake_tool, monkeypatch, tmp_path):
    monkeypatch.setenv('PATH', str(tmp_path / 'empty'))
    window = make_window()
    select_partition(window, 1)

    with mock.patch.object(QMessageBox, 'critical') as error, \
            mock.patch.object(QFileDialog, 'getOpenFileNames') as dialogo:
        window.add_archive_action.trigger()
        qapp.processEvents()

    error.assert_called_once()
    assert 'RAR/7z extractor was found' in error.call_args[0][2]
    dialogo.assert_not_called()
    assert window._batch is None


# ------------------------------------------------------------------- add folder

def test_add_folder_scans_recursively_and_summarises_duplicates(
        make_window, qapp, refresh_mock, fake_tool, monkeypatch, tmp_path):
    wbfs_stub.install(fake_tool, monkeypatch, tmp_path / 'state.json',
                      {SOURCE: [('AAAA01', 'Existing game', 1.0)]})
    monkeypatch.setenv('WIITHON_NG_BSDTAR', fake_extractor(fake_tool))
    carpeta = tmp_path / 'library'
    (carpeta / 'nested' / 'deep').mkdir(parents=True)
    wii_iso(carpeta / 'valid.iso', 'DDDD01')
    wii_wbfs(carpeta / 'nested' / 'deep' / 'valid2.wbfs', 'EEEE02')
    wii_iso(carpeta / 'duplicate.iso', 'AAAA01')
    wii_iso(carpeta / 'bad.iso', 'BBBB01', magic=0)
    interior = wii_iso(tmp_path / 'inner.iso', 'FFFF03')
    zip_archive(carpeta / 'bundle.rar',
                (('folder/inner.iso', interior.read_bytes()),))

    window = make_window(games=GAMES)
    select_partition(window, 1)
    iniciadas = []
    window.tasks.taskStarted.connect(
        lambda tarea: iniciadas.append(tarea.id))

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(carpeta)), \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_folder_action.trigger()
        assert wait_until(qapp, lambda: window._batch is not None)
        lote = window._batch
        assert lote is not None
        assert lote['kind'] == 'add_folder'
        assert lote['total'] == 3
        assert lote['skipped'] == 1
        assert lote['duplicates'] == 1
        assert lote['invalid'] == 1
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert len(iniciadas) == 3
    assert len(set(iniciadas)) == 3
    assert {juego.idgame for juego in repository.load_games(SOURCE)} == {
        'AAAA01', 'DDDD01', 'EEEE02', 'FFFF03'}
    textos = dialogs(aviso, aviso2)
    resumen = next(texto for texto in textos if 'Folder add:' in texto)
    assert '3 added, 1 skipped, 1 failed' in resumen
    assert 'Duplicates: 1' in resumen
    assert 'Invalid or missing images: 1' in resumen
    assert 'bad.iso' in resumen
    assert refresh_mock.call_count == 1


def test_add_folder_can_be_cancelled(
        make_window, qapp, refresh_mock, fake_tool, monkeypatch, tmp_path):
    herramienta = fake_tool(
        "if 'ls' in sys.argv:\n"
        "    sys.exit(0)\n"
        "if 'add' in sys.argv:\n"
        "    print('10%', flush=True)\n"
        "    time.sleep(30)\n"
        "sys.exit(0)\n", name='slow_add.py')
    monkeypatch.setenv('WIITHON_NG_WWT', herramienta)
    carpeta = tmp_path / 'library'
    carpeta.mkdir()
    wii_iso(carpeta / 'one.iso', 'DDDD01')
    wii_iso(carpeta / 'two.iso', 'EEEE02')

    window = make_window()
    select_partition(window, 1)
    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(carpeta)), \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_folder_action.trigger()
        assert wait_until(
            qapp, lambda: window._batch is not None
            and window._batch.get('percent', 0) >= 10)
        window._cancel_batch()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    textos = dialogs(aviso, aviso2)
    assert any('Cancelled before finishing.' in texto for texto in textos)
    assert refresh_mock.call_count == 1


def test_add_folder_scan_runs_off_the_gui_thread_and_can_be_cancelled(
        make_window, qapp, monkeypatch, tmp_path):
    window = make_window()
    select_partition(window, 1)
    carpeta = tmp_path / 'tree'
    carpeta.mkdir()
    iniciado = threading.Event()

    def _slow_scan(directory, cancel_event=None, on_progress=None):
        iniciado.set()
        while not cancel_event.is_set():
            time.sleep(0.01)
        raise repository.RepositoryCancelled('cancelled')

    monkeypatch.setattr(repository, 'scan_add_directory', _slow_scan)

    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(carpeta)), \
            mock.patch.object(QMessageBox, 'information'), \
            mock.patch.object(QMessageBox, 'warning'), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.add_folder_action.trigger()
        # The slot returned immediately and no batch exists yet.
        assert window._batch is None
        assert wait_until(qapp, lambda: window._scan_thread is not None)
        assert iniciado.wait(5)
        window._cancel_scan()
        assert wait_until(qapp, lambda: window._scan_thread is None)

    error.assert_not_called()
    assert window._batch is None
    assert window._scan_progress is None
    assert 'cancelled' in window.statusBar().currentMessage().lower()


# ------------------------------------------------------------------- clone all

def _target_label():
    return '%s · USB2 (100.0 GB free)' % TARGET


def _clone_window(make_window, fake_tool, monkeypatch, tmp_path, games,
                  fail='', sleep='0', pidfile=None):
    wbfs_stub.install(fake_tool, monkeypatch, tmp_path / 'state.json',
                      {SOURCE: [(idgame, 'Game %s' % idgame, size)
                                for idgame, size in games], TARGET: []})
    if fail:
        monkeypatch.setenv('FAKE_WBFS_FAIL', fail)
    if sleep:
        monkeypatch.setenv('FAKE_WBFS_CLONE_SLEEP', sleep)
    if pidfile is not None:
        monkeypatch.setenv('FAKE_WBFS_CLONE_PID', str(pidfile))
    return make_window(games=tuple(
        repository.GameInfo(idgame, 'Game %s' % idgame, size, SOURCE)
        for idgame, size in games))


def test_clone_all_confirms_and_switches_to_the_target(
        make_window, qapp, refresh_mock, fake_tool, monkeypatch, tmp_path):
    window = _clone_window(
        make_window, fake_tool, monkeypatch, tmp_path,
        [('RAAA01', 1.0), ('RBBB02', 2.0)])
    select_partition(window, 1)
    pasos = []
    window.tasks.taskProgress.connect(
        lambda tarea, progreso: pasos.append(progreso))

    with mock.patch.object(
            QInputDialog, 'getItem',
            return_value=(_target_label(), True)), \
            mock.patch.object(QMessageBox, 'question',
                              return_value=YES) as pregunta, \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.clone_all_action.trigger()
        lote = window._batch
        assert lote is not None
        assert lote['kind'] == 'clone_all'
        assert lote['switch_to'] == TARGET
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    pregunta.assert_called_once()
    assert '2 game(s)' in pregunta.call_args[0][2]
    textos = dialogs(aviso, aviso2)
    assert any('Clone all: 2 succeeded, 0 skipped, 0 failed' in texto
               for texto in textos)
    # Coalescing may drop an intermediate percentage, but every clone step
    # and the final 100 % are delivered.
    assert any(paso.index == 1 and paso.total == 2 for paso in pasos)
    assert any(paso.index == 2 and paso.total == 2 for paso in pasos)
    assert pasos[-1].percent == 100.0
    assert {juego.idgame for juego in repository.load_games(TARGET)} == {
        'RAAA01', 'RBBB02'}
    assert refresh_mock.call_count == 1
    assert window._remembered_device == TARGET


def test_clone_all_can_be_cancelled_before_it_starts(
        make_window, qapp, refresh_mock, fake_tool, monkeypatch, tmp_path):
    window = _clone_window(
        make_window, fake_tool, monkeypatch, tmp_path, [('RAAA01', 1.0)])
    select_partition(window, 1)

    with mock.patch.object(
            QInputDialog, 'getItem',
            return_value=(_target_label(), True)), \
            mock.patch.object(QMessageBox, 'question', return_value=NO), \
            mock.patch.object(repository, 'clone_all') as clonar:
        window.clone_all_action.trigger()
        qapp.processEvents()

    clonar.assert_not_called()
    assert window._batch is None
    refresh_mock.assert_not_called()
    assert repository.load_games(TARGET) == []


def test_clone_all_cancels_a_running_copy(
        make_window, qapp, refresh_mock, fake_tool, monkeypatch, tmp_path):
    pidfile = tmp_path / 'pid'
    window = _clone_window(
        make_window, fake_tool, monkeypatch, tmp_path,
        [('RAAA01', 1.0)], sleep='30', pidfile=pidfile)
    select_partition(window, 1)

    with mock.patch.object(
            QInputDialog, 'getItem',
            return_value=(_target_label(), True)), \
            mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.clone_all_action.trigger()
        assert wait_until(qapp, lambda: pidfile.exists())
        window._cancel_batch()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    textos = dialogs(aviso, aviso2)
    assert any('Cancelled before finishing.' in texto for texto in textos)
    assert repository.load_games(TARGET) == []
    assert refresh_mock.call_count == 1
    assert window._remembered_device == TARGET


def test_clone_all_summarises_a_partial_failure(
        make_window, qapp, refresh_mock, fake_tool, monkeypatch, tmp_path):
    window = _clone_window(
        make_window, fake_tool, monkeypatch, tmp_path,
        [('RAAA01', 1.0), ('RBBB02', 2.0), ('RCCC03', 3.0)],
        fail='RBBB02')
    select_partition(window, 1)

    with mock.patch.object(
            QInputDialog, 'getItem',
            return_value=(_target_label(), True)), \
            mock.patch.object(QMessageBox, 'question', return_value=YES), \
            mock.patch.object(QMessageBox, 'information') as aviso, \
            mock.patch.object(QMessageBox, 'warning') as aviso2, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.clone_all_action.trigger()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    textos = dialogs(aviso, aviso2)
    resumen = next(texto for texto in textos if 'Clone all:' in texto)
    assert '2 succeeded, 0 skipped, 1 failed' in resumen
    assert 'RBBB02' in resumen
    assert {juego.idgame for juego in repository.load_games(TARGET)} == {
        'RAAA01', 'RCCC03'}
    assert refresh_mock.call_count == 1
    assert window._remembered_device == TARGET


def test_clone_all_reports_a_precheck_failure(
        make_window, qapp, refresh_mock, fake_tool, monkeypatch, tmp_path):
    window = _clone_window(
        make_window, fake_tool, monkeypatch, tmp_path, [('RAAA01', 200.0)])
    select_partition(window, 1)

    with mock.patch.object(
            QInputDialog, 'getItem',
            return_value=(_target_label(), True)), \
            mock.patch.object(QMessageBox, 'question') as pregunta, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.clone_all_action.trigger()
        qapp.processEvents()

    pregunta.assert_not_called()
    error.assert_called_once()
    assert 'Not enough free space' in error.call_args[0][2]
    assert window._batch is None
    refresh_mock.assert_not_called()
