#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Tests for unpacking RAR/7z archives and adding their images.

A real archive is written as a ZIP and renamed ``.rar``; a small executable
stand-in for ``unrar`` extracts it with ``zipfile``.  That keeps the tests
independent from the non-free ``unrar`` binary while still exercising the real
tool detection, argument layout, temporary folder, progress and cancellation
paths.
'''

import os
import threading
import time
import zipfile

import pytest

from wiithon_ng.core import config
import wbfs_stub
from wiithon_ng import archive, repository
from wiithon_ng.tasks import (
    JobKind, TaskManager, TaskStatus, Toolchain,
)

DEVICE = '/dev/fake1'
IDGAME = 'RAAA01'
OTHER_IDGAME = 'RBBB02'
THIRD_IDGAME = 'RCCC03'

pytestmark = pytest.mark.usefixtures('empty_library')


# ------------------------------------------------------------------- helpers

def _seed_partition(device=DEVICE, kind='wbfs', free='9G'):
    with repository._session() as session:
        from wiithon_ng.core.wiitdb_schema import Particion
        session.add(Particion([device, kind, '1G', free, '10G', 'Fake', '']))


def _wii_header(idgame):
    return (idgame.encode('ascii') + b'\0' * 18
            + repository.WII_MAGIC.to_bytes(4, 'big') + b'\0' * 4)


def _iso_bytes(idgame):
    return _wii_header(idgame)


def _wbfs_bytes(idgame):
    cabecera = b'WBFS' + b'\0' * 4 + bytes((9, 6, 0, 0))
    return cabecera + b'\0' * (0x200 - len(cabecera)) + _wii_header(idgame)


def _wdf_bytes(idgame):
    datos = bytearray(0x100)
    datos[0:len(repository._WDF_MAGIC)] = repository._WDF_MAGIC
    datos[repository._WDF_ID_OFFSET:repository._WDF_ID_OFFSET + 6] = \
        idgame.encode('ascii')
    return bytes(datos)


def _zip_archive(tmp_path, entries, name='games.rar'):
    ruta = tmp_path / name
    with zipfile.ZipFile(str(ruta), 'w') as fichero:
        for miembro, datos in entries:
            fichero.writestr(miembro, datos)
    return str(ruta)


def _unrar_tool(fake_tool, body=None):
    '''Executable fake unrar plus the ArchiveTool wrapper pointing at it.'''
    if body is None:
        body = (
            "import zipfile\n"
            "args = sys.argv[1:]\n"
            "if args[0] == 'lb':\n"
            "    with zipfile.ZipFile(args[-1]) as z:\n"
            "        print('\\n'.join(z.namelist()))\n"
            "    sys.exit(0)\n"
            "with zipfile.ZipFile(args[-2]) as z:\n"
            "    z.extractall(args[-1])\n"
            "print('50%', flush=True)\n"
            "print('100%', flush=True)\n")
    ruta = fake_tool(body, name='fake_unrar.py')
    return archive.ArchiveTool(name='fake_unrar', path=ruta, kind='unrar')


def _assert_lock_released():
    assert repository._write_lock.acquire(timeout=2)
    repository._write_lock.release()


def _wait_until(predicado, timeout=5.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        if predicado():
            return True
        time.sleep(0.01)
    return False


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# ---------------------------------------------------------------- happy path

def test_add_archive_unpacks_nested_images_and_adds_them(
        fake_tool, monkeypatch, tmp_path):
    _seed_partition()
    wbfs_stub.install(fake_tool, monkeypatch, config, tmp_path / 'state.json')
    herramienta = _unrar_tool(fake_tool)
    rar = _zip_archive(tmp_path, (
        ('nested/game1.iso', _iso_bytes(IDGAME)),
        ('deep/inner/game2.wbfs', _wbfs_bytes(OTHER_IDGAME)),
        ('deep/third/game3.wdf', _wdf_bytes(THIRD_IDGAME)),
        ('readme.txt', b'not an image'),
    ))
    temp_parent = tmp_path / 'tmp'
    progreso = []

    resultado = repository.add_archive(
        DEVICE, rar, tool=herramienta, temp_parent=str(temp_parent),
        on_progress=progreso.append)

    assert resultado.ok is True
    assert resultado.archive == rar
    assert resultado.tool == 'fake_unrar'
    assert len(resultado.images) == 3
    assert {juego.idgame for juego in resultado.added} == {
        IDGAME, OTHER_IDGAME, THIRD_IDGAME}
    assert resultado.skipped == ()
    assert resultado.errors == ()
    assert resultado.cancelled is False
    assert resultado.refresh_device == DEVICE
    assert {juego.idgame for juego in repository.load_games(DEVICE)} == {
        IDGAME, OTHER_IDGAME, THIRD_IDGAME}
    assert sorted(wbfs_stub.idgames(tmp_path / 'state.json', DEVICE)) == [
        IDGAME, OTHER_IDGAME, THIRD_IDGAME]
    # The throw-away folder is removed and never leaks into the target.
    assert list(temp_parent.iterdir()) == []
    assert 50.0 in [p.percent for p in progreso]
    assert any(p.message.startswith('Adding game1.iso') for p in progreso)
    assert progreso[-1].percent == 100.0
    assert progreso[-1].message == 'Added 3 of 3 image(s)'
    _assert_lock_released()


def test_archive_tools_find_unrar_and_7z_on_path(monkeypatch, tmp_path):
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for nombre in ('unrar', '7z'):
        ruta = bin_dir / nombre
        ruta.write_text('#!/bin/sh\nexit 0\n')
        ruta.chmod(0o755)
    monkeypatch.setattr(config, 'UNRAR_APP', str(tmp_path / 'wiithon_unrar'))
    monkeypatch.setenv('PATH', str(bin_dir))

    herramientas = repository.archive_tools()

    assert [herramienta.name for herramienta in herramientas] == [
        'unrar', '7z']
    assert [herramienta.kind for herramienta in herramientas] == [
        'unrar', '7z']
    assert archive.resolve_tool().name == 'unrar'


def test_archive_images_lists_only_supported_members(fake_tool, tmp_path):
    rar = _zip_archive(tmp_path, (
        ('nested/game1.iso', _iso_bytes(IDGAME)),
        ('deep/OTHER.ISO', _iso_bytes(OTHER_IDGAME)),
        ('readme.txt', b'not an image'),
    ))
    herramienta = _unrar_tool(fake_tool)

    nombres = repository.archive_images(rar, tool=herramienta)

    assert nombres == ('nested/game1.iso', 'deep/OTHER.ISO')


# ------------------------------------------------------------- error handling

def test_add_archive_reports_a_missing_tool(fake_tool, monkeypatch, tmp_path):
    _seed_partition()
    monkeypatch.setattr(config, 'UNRAR_APP',
                        str(tmp_path / 'wiithon_unrar'))
    vacio = tmp_path / 'empty-bin'
    vacio.mkdir()
    monkeypatch.setenv('PATH', str(vacio))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_archive(DEVICE, rar)

    mensaje = str(error.value)
    assert 'unrar' in mensaje
    assert '7z' in mensaje
    assert repository.load_games(DEVICE) == []


def test_add_archive_reports_a_password_protected_archive(
        fake_tool, tmp_path):
    _seed_partition()
    herramienta = _unrar_tool(fake_tool, (
        "print('Enter password for game.iso:', flush=True)\n"
        "sys.exit(3)\n"))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'

    resultado = repository.add_archive(
        DEVICE, rar, tool=herramienta, temp_parent=str(temp_parent))

    assert resultado.ok is False
    assert 'password protected' in resultado.message
    assert resultado.images == ()
    assert list(temp_parent.iterdir()) == []
    assert repository.load_games(DEVICE) == []


def test_add_archive_reports_a_damaged_archive(fake_tool, tmp_path):
    _seed_partition()
    herramienta = _unrar_tool(fake_tool, (
        "print('Cannot open game.rar: CRC failed', flush=True)\n"
        "sys.exit(2)\n"))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'

    resultado = repository.add_archive(
        DEVICE, rar, tool=herramienta, temp_parent=str(temp_parent))

    assert resultado.ok is False
    assert 'damaged' in resultado.message
    assert 'CRC failed' in resultado.message
    assert list(temp_parent.iterdir()) == []
    assert repository.load_games(DEVICE) == []


def test_add_archive_without_images_is_an_error(fake_tool, tmp_path):
    _seed_partition()
    herramienta = _unrar_tool(fake_tool)
    rar = _zip_archive(tmp_path, (('readme.txt', b'nothing to add'),))

    resultado = repository.add_archive(DEVICE, rar, tool=herramienta)

    assert resultado.ok is False
    assert 'does not contain any ISO/WBFS/WDF image' in resultado.message
    assert resultado.added == ()
    assert repository.load_games(DEVICE) == []


def test_add_archive_rejects_a_missing_or_pre_cancelled_archive(
        tmp_path):
    _seed_partition()

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_archive(DEVICE, str(tmp_path / 'missing.rar'))
    assert 'not found' in str(error.value)

    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    cancel = threading.Event()
    cancel.set()

    with pytest.raises(repository.RepositoryCancelled):
        repository.add_archive(DEVICE, rar, cancel_event=cancel)


# ---------------------------------------------------------- duplicates/cancel

def test_add_archive_skips_a_game_already_in_the_partition(
        fake_tool, tmp_path):
    _seed_partition()
    with repository._session() as session:
        from wiithon_ng.core.wiitdb_schema import Juego, Particion
        particion = session.query(Particion).filter(
            Particion.device == DEVICE).first()
        juego = Juego([IDGAME, 'Existing', '1.0'])
        juego.particion = particion
        session.add(juego)
    herramienta = _unrar_tool(fake_tool)
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))

    resultado = repository.add_archive(DEVICE, rar, tool=herramienta)

    assert resultado.ok is True
    assert resultado.added == ()
    assert len(resultado.skipped) == 1
    imagen, motivo = resultado.skipped[0]
    assert imagen.endswith('game.iso')
    assert 'already in %s' % DEVICE in motivo
    assert [juego.idgame for juego in repository.load_games(DEVICE)] == [IDGAME]


def test_add_archive_cancel_stops_the_tool_and_cleans_up(
        fake_tool, tmp_path):
    _seed_partition()
    pidfile = tmp_path / 'pid'
    herramienta = _unrar_tool(fake_tool, (
        "open(%r, 'w').write(str(os.getpid()))\n"
        "time.sleep(30)\n" % str(pidfile)))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'
    cancel = threading.Event()
    resultados = []

    def _descomprimir():
        try:
            resultados.append(repository.add_archive(
                DEVICE, rar, tool=herramienta, cancel_event=cancel,
                temp_parent=str(temp_parent)))
        except BaseException as error:  # noqa: BLE001 - asserted below
            resultados.append(error)

    hilo = threading.Thread(target=_descomprimir, daemon=True)
    hilo.start()
    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())

    cancel.set()
    hilo.join(15)

    assert not hilo.is_alive()
    assert len(resultados) == 1
    assert isinstance(resultados[0], repository.ArchiveAddResult)
    assert resultados[0].cancelled is True
    assert resultados[0].ok is False
    assert _wait_until(lambda: not _alive(pid))
    assert list(temp_parent.iterdir()) == []
    assert repository.load_games(DEVICE) == []
    _assert_lock_released()


# -------------------------------------------------------------- task queue API

def test_rar_add_task_runs_in_the_queue_and_hints_the_target(
        fake_tool, monkeypatch, tmp_path):
    _seed_partition()
    herramienta_wbfs = wbfs_stub.install(
        fake_tool, monkeypatch, config, tmp_path / 'state.json')
    herramienta_rar = _unrar_tool(fake_tool)
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'

    tarea = repository.rar_add_task(
        DEVICE, rar, tool=herramienta_rar, temp_parent=str(temp_parent))

    assert tarea.kind is JobKind.RAR_ADD
    assert tarea.device == DEVICE
    assert tarea.lock_devices == (DEVICE,)
    assert tarea.refresh_devices == (DEVICE,)

    toolchain = Toolchain(herramienta_wbfs, herramienta_wbfs,
                          herramienta_wbfs, herramienta_wbfs,
                          herramienta_wbfs)
    manager = TaskManager(toolchain, max_workers=1)
    manager.submit(tarea)

    assert manager.wait_for_idle(20)
    assert tarea.status is TaskStatus.DONE
    assert tarea.error == ''
    assert tarea.progress is not None
    assert [juego.idgame for juego in repository.load_games(DEVICE)] == [
        IDGAME]
    manager.shutdown()
    _assert_lock_released()
