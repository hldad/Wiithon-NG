#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Lock-boundary tests shared by the task queue and the repository.

The queue and the repository write helpers must observe one per-device lock
registry: a queued job and a direct write on the same partition never overlap,
writes to two different partitions may overlap, and a clone holds source and
target in a deterministic order without deadlocking.
'''

import threading
import time

import pytest

from wiithon_ng.services import repository
from wiithon_ng.services.device import shared_locks
from wiithon_ng.services.tasks import (
    JobKind, Task, TaskManager, Toolchain,
)
from wiithon_ng.core.wiitdb_schema import Juego, Particion

import wbfs_stub

DEVICE = '/dev/lock1'
OTHER = '/dev/lock2'
IDGAME = 'RABC12'
TITLE = 'Original'


@pytest.fixture(autouse=True)
def biblioteca_vacia(empty_library):
    '''Every test starts from a freshly created, empty library.'''
    return empty_library


def _seed():
    with repository._session() as session:
        primero = Particion([DEVICE, 'wbfs', '1G', '2G', '3G', 'Fake', ''])
        segundo = Particion([OTHER, 'wbfs', '1G', '2G', '3G', 'Fake', ''])
        session.add_all([primero, segundo])
        session.flush()
        juego = Juego([IDGAME, TITLE, '1.0'])
        juego.particion = primero
        session.add(juego)
    return repository.GameInfo(IDGAME, TITLE, 1.0, DEVICE)


def _timing_tool(fake_tool, log, sleep=0.4):
    '''Fake ``wwt`` writing ``start/end DEVICE TIMESTAMP`` for every call.'''
    return fake_tool(
        'device = sys.argv[sys.argv.index("-p") + 1] '
        'if "-p" in sys.argv else "-"\n'
        'with open(%r, "a") as fichero:\n'
        '    fichero.write("start %%s %%.6f\\n" %% (device, time.time()))\n'
        'time.sleep(%r)\n'
        'with open(%r, "a") as fichero:\n'
        '    fichero.write("end %%s %%.6f\\n" %% (device, time.time()))\n'
        % (str(log), sleep, str(log)))


def _entries(log):
    filas = []
    for linea in log.read_text().splitlines():
        accion, device, marca = linea.split()
        filas.append((accion, device, float(marca)))
    return filas


def _wait_until(predicado, timeout=5.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        if predicado():
            return True
        time.sleep(0.01)
    return False


def _image(tmp_path):
    '''Minimal file with an accepted extension for an ADD job argument.'''
    ruta = tmp_path / 'game.iso'
    ruta.write_bytes(b'\0' * 0x60)
    return ruta


def _start(function):
    '''Run *function* in a thread, collecting any exception it raises.'''
    errores = []

    def _worker():
        try:
            function()
        except BaseException as error:  # noqa: BLE001 - asserted by the test
            errores.append(error)

    hilo = threading.Thread(target=_worker, daemon=True)
    hilo.start()
    return hilo, errores


def test_queue_job_and_repository_write_are_mutually_exclusive(
        fake_tool, monkeypatch, tmp_path):
    log = tmp_path / 'timing.log'
    herramienta = _timing_tool(fake_tool, log)
    monkeypatch.setenv('WIITHON_NG_WWT', herramienta)
    manager = TaskManager(Toolchain(wwt=herramienta, wit=herramienta),
                          max_workers=1)
    juego = _seed()

    manager.submit(Task(JobKind.ADD, (DEVICE, str(_image(tmp_path)))))
    assert _wait_until(lambda: log.exists() and 'start' in log.read_text())

    hilo, errores = _start(
        lambda: repository.rename_title(juego, 'Renamed'))
    hilo.join(15)
    assert not hilo.is_alive()
    assert not errores
    assert manager.wait_for_idle(15)
    manager.shutdown()

    filas = _entries(log)
    assert [fila[0] for fila in filas] == ['start', 'end', 'start', 'end']
    assert all(fila[1] == DEVICE for fila in filas)
    # The repository call could only start after the queued job released the
    # device, so the two helper runs never overlap.
    assert filas[2][2] >= filas[1][2] - 0.02
    assert repository.load_games(DEVICE)[0].title == 'Renamed'


def test_repository_writes_on_different_devices_overlap(
        fake_tool, monkeypatch, tmp_path):
    log = tmp_path / 'timing.log'
    herramienta = _timing_tool(fake_tool, log, sleep=0.6)
    monkeypatch.setenv('WIITHON_NG_WWT', herramienta)
    manager = TaskManager(Toolchain(wwt=herramienta, wit=herramienta),
                          max_workers=1)
    juego = _seed()
    otro = repository.GameInfo(IDGAME, TITLE, 1.0, OTHER)
    with repository._session() as session:
        particion = session.query(Particion).filter(
            Particion.device == OTHER).first()
        copia = Juego([IDGAME, TITLE, '1.0'])
        copia.particion = particion
        session.add(copia)

    manager.submit(Task(JobKind.ADD, (DEVICE, str(_image(tmp_path)))))
    assert _wait_until(lambda: log.exists() and 'start' in log.read_text())

    hilo, errores = _start(
        lambda: repository.rename_title(otro, 'Renamed'))
    hilo.join(15)
    assert not hilo.is_alive()
    assert not errores
    assert manager.wait_for_idle(15)
    manager.shutdown()

    filas = _entries(log)
    por_device = {}
    for accion, device, marca in filas:
        por_device.setdefault(device, {})[accion] = marca
    assert set(por_device) == {DEVICE, OTHER}
    # Overlap: the second device starts before the first one ends, which the
    # old global write lock prevented.
    assert por_device[OTHER]['start'] < por_device[DEVICE]['end']
    assert por_device[OTHER]['end'] > por_device[DEVICE]['start']


def test_clone_holds_source_and_target_without_deadlock(
        fake_tool, monkeypatch, tmp_path):
    wbfs_stub.install(fake_tool, monkeypatch, tmp_path / 'state.json',
                      {DEVICE: [(IDGAME, TITLE, 2.0)], OTHER: []})
    monkeypatch.setenv('FAKE_WBFS_CLONE_SLEEP', '0.6')
    juego = _seed()

    resultado = []

    def _clone():
        resultado.append(repository.clone_game(juego, OTHER))

    hilo = threading.Thread(target=_clone, daemon=True)
    hilo.start()
    assert _wait_until(
        lambda: shared_locks().is_busy(DEVICE)
        and shared_locks().is_busy(OTHER))
    # Both partitions are held for the whole clone and the test thread cannot
    # take either one.
    assert not shared_locks().try_acquire(DEVICE)
    assert not shared_locks().try_acquire(OTHER)

    hilo.join(20)
    assert not hilo.is_alive()
    assert resultado and resultado[0].game.idgame == IDGAME
    assert not shared_locks().is_busy(DEVICE)
    assert not shared_locks().is_busy(OTHER)
    assert wbfs_stub.idgames(tmp_path / 'state.json', OTHER) == [IDGAME]
