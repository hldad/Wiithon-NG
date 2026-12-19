#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for the add/extract pre-checks wired into the main window.

The data layer already validates images and extraction targets; these tests
pin the window contract: rejected files are grouped and skipped before the
task queue, duplicates never reach the helper, and the extraction prompt uses
the real target computed from ``FORMATO_WBFS_SALIDA`` instead of a fixed f1
name.
'''

import os
import time
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtWidgets import (  # noqa: E402
    QFileDialog, QInputDialog, QMessageBox,
)

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui.main_window import MainWindow  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

PARTITIONS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 12.0, 40.0, 52.0, 'USB'),
)
GAMES = (
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, '/dev/sdb1'),
)


def wait_until(qapp, predicate, timeout=10.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


def seed_library():
    with repository._session() as session:
        por_device = {}
        for info in PARTITIONS:
            particion = Particion([
                info.device, info.kind, '%.1fG' % info.used_gb,
                '%.1fG' % info.free_gb, '%.1fG' % info.total_gb,
                info.vendor, ''])
            session.add(particion)
            por_device[info.device] = particion
        session.flush()
        for info in GAMES:
            juego = Juego([info.idgame, info.title, str(info.size_gb)])
            juego.particion = por_device[info.device]
            session.add(juego)


def wii_iso(path, idgame='RABC12', magic=None):
    '''Write the minimal Wii header read by ``repository.probe_image``.'''
    if magic is None:
        magic = repository.WII_MAGIC
    path.write_bytes(
        idgame.encode('ascii') + b'\0' * 18
        + magic.to_bytes(4, 'big') + b'\0' * 4)
    return path


@pytest.fixture()
def refresh_mock():
    with mock.patch.object(MainWindow, 'refresh_library') as refresco:
        yield refresco


@pytest.fixture()
def make_window(qapp, empty_library, refresh_mock):
    ventanas = []

    def _make():
        seed_library()
        ventana = MainWindow()
        ventanas.append(ventana)
        ventana._on_refreshed(True, list(PARTITIONS), list(GAMES))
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


def select_wbfs(window):
    window.sidebar_list.setCurrentRow(1)


def fake_helper(tmp_path, body, name='fake_wbfs.py'):
    ruta = tmp_path / name
    ruta.write_text('#!/usr/bin/env python3\n'
                    'import os\n'
                    'import sys\n'
                    'import time\n' + body, encoding='utf-8')
    ruta.chmod(0o755)
    return str(ruta)


# ----------------------------------------------------------------- add precheck

def test_add_skips_duplicate_bad_and_missing_images(
        make_window, qapp, tmp_path):
    valid = wii_iso(tmp_path / 'valid.iso')
    duplicate = wii_iso(tmp_path / 'duplicate.iso', idgame='SMNE01')
    bad = wii_iso(tmp_path / 'bad.iso', magic=0)
    missing = tmp_path / 'missing.iso'

    window = make_window()
    select_wbfs(window)

    with mock.patch.object(
            QFileDialog, 'getOpenFileNames',
            return_value=([str(duplicate), str(bad), str(missing),
                           str(valid)], '')), \
            mock.patch.object(
                MainWindow, '_start_batch', return_value=True) as lote, \
            mock.patch.object(QMessageBox, 'warning') as aviso:
        window.add_action.trigger()
        qapp.processEvents()

    aviso.assert_called_once()
    mensaje = aviso.call_args[0][2]
    assert 'already in /dev/sdb1' in mensaje
    assert 'not a Wii image' in mensaje
    assert 'Image not found' in mensaje
    assert 'valid.iso' not in mensaje

    lote.assert_called_once()
    tareas = lote.call_args[0][1]
    assert len(tareas) == 1
    assert tareas[0][0].args == ('/dev/sdb1', str(valid))


def test_add_skips_the_same_file_twice_in_one_batch(make_window, qapp,
                                                     tmp_path):
    imagen = wii_iso(tmp_path / 'game.iso')

    window = make_window()
    select_wbfs(window)

    with mock.patch.object(
            QFileDialog, 'getOpenFileNames',
            return_value=([str(imagen), str(imagen)], '')), \
            mock.patch.object(
                MainWindow, '_start_batch', return_value=True) as lote, \
            mock.patch.object(QMessageBox, 'warning') as aviso:
        window.add_action.trigger()
        qapp.processEvents()

    aviso.assert_called_once()
    assert 'already queued' in aviso.call_args[0][2]
    lote.assert_called_once()
    assert len(lote.call_args[0][1]) == 1


# -------------------------------------------------------------- extract target

def test_extract_refuses_an_unwritable_destination(make_window, qapp,
                                                   tmp_path, monkeypatch):
    destino = tmp_path / 'readonly'
    destino.mkdir()
    destino.chmod(0o500)
    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'ext4')
    monkeypatch.setattr(
        repository, '_free_bytes', lambda _path: 64 * 1024 ** 3)

    window = make_window()
    try:
        with mock.patch.object(
                QFileDialog, 'getExistingDirectory',
                return_value=str(destino)), \
                mock.patch.object(
                    QInputDialog, 'getItem', return_value=('ISO image', True)), \
                mock.patch.object(
                    MainWindow, '_start_batch', return_value=True) as lote, \
                mock.patch.object(QMessageBox, 'critical') as error:
            window.extract_action.trigger()
            qapp.processEvents()
    finally:
        destino.chmod(0o700)

    error.assert_called_once()
    assert 'not writable' in error.call_args[0][2]
    lote.assert_not_called()
    assert window._batch is None


def test_extract_asks_before_overwriting_and_respects_no(
        make_window, qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'ext4')
    monkeypatch.setattr(
        repository, '_free_bytes', lambda _path: 64 * 1024 ** 3)
    salida = repository.extracted_path(GAMES[0], str(tmp_path), 'iso')
    with open(salida, 'wb') as fichero:
        fichero.write(b'old')

    window = make_window()
    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(
                MainWindow, '_start_batch', return_value=True) as lote, \
            mock.patch.object(QMessageBox, 'question', return_value=
                              QMessageBox.StandardButton.No):
        window.extract_action.trigger()
        qapp.processEvents()

    lote.assert_not_called()
    assert os.path.exists(salida)


def test_extract_reports_insufficient_space_and_fat_limit(
        make_window, qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'ext4')
    monkeypatch.setattr(repository, '_free_bytes', lambda _path: 1024 ** 3)

    window = make_window()
    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(
                MainWindow, '_start_batch', return_value=True) as lote, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        qapp.processEvents()

    error.assert_called_once()
    assert 'Not enough free space' in error.call_args[0][2]
    lote.assert_not_called()

    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'vfat')
    monkeypatch.setattr(
        repository, '_free_bytes', lambda _path: 64 * 1024 ** 3)
    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(
                MainWindow, '_start_batch', return_value=True) as lote, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        qapp.processEvents()

    error.assert_called_once()
    assert '4 GiB' in error.call_args[0][2]
    lote.assert_not_called()


def test_extract_rejects_an_unpredictable_wbfs_layout(
        make_window, qapp, tmp_path, monkeypatch):
    repository.set_preference(
        'FORMATO_WBFS_SALIDA', '-l f9', 'string')

    window = make_window()
    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('WBFS image', True)), \
            mock.patch.object(
                MainWindow, '_start_batch', return_value=True) as lote, \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        qapp.processEvents()

    error.assert_called_once()
    assert 'Cannot predict' in error.call_args[0][2]
    lote.assert_not_called()


def test_extract_success_reports_the_computed_path(
        make_window, qapp, tmp_path, monkeypatch):
    salida = repository.extracted_path(GAMES[0], str(tmp_path), 'iso')
    helper = fake_helper(
        tmp_path,
        "if 'extract' in sys.argv:\n"
        "    destino = sys.argv[sys.argv.index('-D') + 1]\n"
        "    open(os.path.join(destino, %r), 'w').close()\n"
        "sys.exit(0)\n" % os.path.basename(salida))
    monkeypatch.setenv('WIITHON_NG_WWT', helper)
    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'ext4')
    monkeypatch.setattr(
        repository, '_free_bytes', lambda _path: 64 * 1024 ** 3)

    window = make_window()
    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('ISO image', True)), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert os.path.exists(salida)
    assert salida in window.statusBar().currentMessage()


def test_extract_wbfs_uses_the_configured_layout_not_f1(
        make_window, qapp, tmp_path, monkeypatch):
    repository.set_preference('FORMATO_WBFS_SALIDA', '-l f2', 'string')
    esperado = repository.extract_target(
        GAMES[0], str(tmp_path), 'wbfs', wbfs_format='-l f2').path
    f1 = repository.extract_target(
        GAMES[0], str(tmp_path), 'wbfs', wbfs_format='-l f1').path
    assert esperado != f1

    helper = fake_helper(
        tmp_path,
        "if 'extract' in sys.argv:\n"
        "    destino = sys.argv[sys.argv.index('-D') + 1]\n"
        "    param = [arg for arg in sys.argv\n"
        "             if '=' in arg and not arg.startswith('-')][0]\n"
        "    nombre = param.split('=', 1)[1]\n"
        "    ruta = os.path.join(destino, nombre)\n"
        "    os.makedirs(os.path.dirname(ruta), exist_ok=True)\n"
        "    open(ruta, 'w').close()\n"
        "sys.exit(0)\n")
    monkeypatch.setenv('WIITHON_NG_WWT', helper)
    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'ext4')
    monkeypatch.setattr(
        repository, '_free_bytes', lambda _path: 64 * 1024 ** 3)

    window = make_window()
    with mock.patch.object(
            QFileDialog, 'getExistingDirectory',
            return_value=str(tmp_path)), \
            mock.patch.object(
                QInputDialog, 'getItem', return_value=('WBFS image', True)), \
            mock.patch.object(QMessageBox, 'critical') as error:
        window.extract_action.trigger()
        assert wait_until(
            qapp, lambda: window._batch is None and window._progress is None)

    error.assert_not_called()
    assert os.path.exists(esperado)
    assert esperado in window.statusBar().currentMessage()
    assert f1 not in window.statusBar().currentMessage()
