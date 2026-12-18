#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Tests for cloning every game of a source WBFS partition into a target one.

The bundled wrapper cannot run without ``make compile``/hardware, so the
stateful stand-in in ``wbfs_stub`` moves a game from the source to the target
on ``clonar`` and answers ``ls`` from the resulting library.  The tests cover
the batch pre-check, per-game "current / total" progress, skipping games the
target already has, cancellation (including a running helper) and the failure
summary of a partially successful batch.
'''

import os
import threading
import time

import pytest

from wiithon_ng.core import config
import wbfs_stub
from wiithon_ng import repository
from wiithon_ng.tasks import JobKind, TaskManager, TaskStatus, Toolchain

SOURCE = '/dev/source1'
TARGET = '/dev/target1'


def _seed(source_games, target_games=(), source_kind='wbfs',
          target_kind='wbfs', target_free=9.0):
    with repository._session() as session:
        from wiithon_ng.core.wiitdb_schema import Juego, Particion
        # Start from a clean library so one test can seed several scenarios.
        session.query(Juego).delete()
        session.query(Particion).delete()
        origen = Particion([SOURCE, source_kind, '1G', '9G', '10G', 'Src', ''])
        destino = Particion([TARGET, target_kind, '1G',
                             '%.1fG' % target_free, '10G', 'Dst', ''])
        session.add_all([origen, destino])
        session.flush()
        for idgame, title, size in source_games:
            juego = Juego([idgame, title, '%.2f' % size])
            juego.particion = origen
            session.add(juego)
        for idgame, title, size in target_games:
            juego = Juego([idgame, title, '%.2f' % size])
            juego.particion = destino
            session.add(juego)


def _install(fake_tool, monkeypatch, tmp_path, source_games, target_games=()):
    return wbfs_stub.install(
        fake_tool, monkeypatch, config, tmp_path / 'state.json',
        {SOURCE: list(source_games), TARGET: list(target_games)})


def _toolchain(herramienta):
    return Toolchain(herramienta, herramienta, herramienta, herramienta,
                     herramienta)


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


def _assert_lock_released():
    assert repository._write_lock.acquire(timeout=2)
    repository._write_lock.release()


# ---------------------------------------------------------- batch pre-checks

def test_clone_all_target_plans_every_source_game():
    _seed([('RCCC03', 'C', 3.0), ('RAAA01', 'A', 1.0),
           ('RBBB02', 'B', 2.0)])

    plan = repository.clone_all_target(SOURCE, TARGET)

    assert plan.ok is True
    assert plan.source == SOURCE
    assert plan.target == TARGET
    assert plan.total_games == 3
    assert [juego.idgame for juego in plan.games] == [
        'RAAA01', 'RBBB02', 'RCCC03']
    assert plan.skip_idgames == ()
    assert plan.to_clone == plan.games
    assert plan.required_bytes == 6 * 1024 ** 3
    assert plan.free_bytes == 9 * 1024 ** 3
    assert plan.warnings == ()


def test_clone_all_target_checks_the_free_space_of_the_remaining_games():
    _seed([('RAAA01', 'A', 2.0), ('RBBB02', 'B', 3.0)], target_free=1.0)

    plan = repository.clone_all_target(SOURCE, TARGET)

    assert plan.ok is False
    assert 'Not enough free space to clone 2 game(s)' in plan.message


def test_clone_all_target_skips_games_already_in_the_target():
    _seed([('RAAA01', 'A', 2.0), ('RBBB02', 'B', 3.0)],
          target_games=[('RAAA01', 'Old copy', 2.0)])

    plan = repository.clone_all_target(SOURCE, TARGET)

    assert plan.ok is True
    assert plan.skip_idgames == ('RAAA01',)
    assert [juego.idgame for juego in plan.to_clone] == ['RBBB02']
    assert plan.required_bytes == 3 * 1024 ** 3


def test_clone_all_target_rejects_unsupported_partitions():
    _seed([('RAAA01', 'A', 1.0)], source_kind='fat32')
    plan = repository.clone_all_target(SOURCE, TARGET)
    assert plan.ok is False
    assert 'FAT32 wbfs/ folder' in plan.message

    _seed([('RAAA01', 'A', 1.0)], target_kind='fat32')
    plan = repository.clone_all_target(SOURCE, TARGET)
    assert plan.ok is False
    assert 'format it as WBFS first' in plan.message

    _seed([('RAAA01', 'A', 1.0)])
    plan = repository.clone_all_target(SOURCE, SOURCE)
    assert plan.ok is False
    assert 'same' in plan.message


# -------------------------------------------------------------- batch cloning

def test_clone_all_clones_every_game_with_current_over_total_progress(
        fake_tool, monkeypatch, tmp_path):
    source = [('RAAA01', 'A', 1.0), ('RBBB02', 'B', 2.0),
              ('RCCC03', 'C', 3.0)]
    _seed(source)
    _install(fake_tool, monkeypatch, tmp_path, source)
    progreso = []

    resultado = repository.clone_all(
        SOURCE, TARGET, on_progress=progreso.append)

    assert resultado.ok is True
    assert resultado.cancelled is False
    assert resultado.total == 3
    assert [juego.idgame for juego in resultado.cloned] == [
        'RAAA01', 'RBBB02', 'RCCC03']
    assert resultado.skipped == ()
    assert resultado.failures == ()
    assert resultado.refresh_device == TARGET
    assert {juego.idgame for juego in repository.load_games(TARGET)} == {
        'RAAA01', 'RBBB02', 'RCCC03'}
    assert sorted(wbfs_stub.idgames(tmp_path / 'state.json', TARGET)) == [
        'RAAA01', 'RBBB02', 'RCCC03']
    assert all(paso.total == 3 for paso in progreso)
    assert [(paso.index, paso.idgame) for paso in progreso
            if paso.stage == 'clone' and paso.percent == 10.0] == [
        (1, 'RAAA01'), (2, 'RBBB02'), (3, 'RCCC03')]
    _assert_lock_released()


def test_clone_all_skips_games_the_target_already_has(
        fake_tool, monkeypatch, tmp_path):
    source = [('RAAA01', 'A', 1.0), ('RBBB02', 'B', 2.0)]
    _seed(source, target_games=[('RAAA01', 'Old copy', 1.0)])
    _install(fake_tool, monkeypatch, tmp_path, source,
             target_games=[('RAAA01', 'Old copy', 1.0)])
    progreso = []

    resultado = repository.clone_all(
        SOURCE, TARGET, on_progress=progreso.append)

    assert resultado.ok is True
    assert [juego.idgame for juego in resultado.cloned] == ['RBBB02']
    assert resultado.skipped == ((
        'RAAA01', 'Game RAAA01 is already in %s' % TARGET),)
    assert resultado.failures == ()
    assert [paso.stage for paso in progreso if paso.idgame == 'RAAA01'] == [
        'skipped']
    assert {juego.idgame for juego in repository.load_games(TARGET)} == {
        'RAAA01', 'RBBB02'}


def test_clone_all_reports_all_games_already_present(
        fake_tool, monkeypatch, tmp_path):
    source = [('RAAA01', 'A', 1.0)]
    _seed(source, target_games=[('RAAA01', 'Old copy', 1.0)])
    _install(fake_tool, monkeypatch, tmp_path, source,
             target_games=[('RAAA01', 'Old copy', 1.0)])

    resultado = repository.clone_all(SOURCE, TARGET)

    assert resultado.ok is True
    assert resultado.cloned == ()
    assert len(resultado.skipped) == 1
    assert resultado.warnings
    assert 'already in %s' % TARGET in resultado.warnings[0]


def test_clone_all_cancels_a_running_clone_and_keeps_the_summary(
        fake_tool, monkeypatch, tmp_path):
    source = [('RAAA01', 'A', 1.0)]
    _seed(source)
    _install(fake_tool, monkeypatch, tmp_path, source)
    pidfile = tmp_path / 'pid'
    monkeypatch.setenv('FAKE_WBFS_CLONE_SLEEP', '30')
    monkeypatch.setenv('FAKE_WBFS_CLONE_PID', str(pidfile))
    cancel = threading.Event()

    def _cancelar(paso):
        if paso.stage == 'clone' and paso.percent >= 10.0:
            cancel.set()

    resultado = repository.clone_all(
        SOURCE, TARGET, cancel_event=cancel, on_progress=_cancelar)

    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())
    assert resultado.cancelled is True
    assert resultado.cloned == ()
    assert resultado.failures == (('RAAA01', 'cancelled'),)
    assert resultado.ok is False
    assert _wait_until(lambda: not _alive(pid))
    assert repository.load_games(TARGET) == []
    assert wbfs_stub.idgames(tmp_path / 'state.json', TARGET) == []
    assert resultado.refresh_device == TARGET
    _assert_lock_released()


def test_clone_all_keeps_going_after_one_game_fails(
        fake_tool, monkeypatch, tmp_path):
    source = [('RAAA01', 'A', 1.0), ('RBBB02', 'B', 2.0),
              ('RCCC03', 'C', 3.0)]
    _seed(source)
    _install(fake_tool, monkeypatch, tmp_path, source)
    monkeypatch.setenv('FAKE_WBFS_FAIL', 'RBBB02')
    progreso = []

    resultado = repository.clone_all(
        SOURCE, TARGET, on_progress=progreso.append)

    assert resultado.ok is False
    assert resultado.cancelled is False
    assert [juego.idgame for juego in resultado.cloned] == [
        'RAAA01', 'RCCC03']
    assert len(resultado.failures) == 1
    idgame, detalle = resultado.failures[0]
    assert idgame == 'RBBB02'
    assert 'read-only' in detalle
    assert 'RBBB02' in resultado.message
    assert 'target is read-only' in resultado.message
    assert {juego.idgame for juego in repository.load_games(TARGET)} == {
        'RAAA01', 'RCCC03'}
    assert any(paso.stage == 'failed' and paso.idgame == 'RBBB02'
               for paso in progreso)


def test_clone_all_rejects_a_pre_cancelled_batch(
        fake_tool, monkeypatch, tmp_path):
    _seed([('RAAA01', 'A', 1.0)])
    _install(fake_tool, monkeypatch, tmp_path, [('RAAA01', 'A', 1.0)])
    cancel = threading.Event()
    cancel.set()

    with pytest.raises(repository.RepositoryCancelled):
        repository.clone_all(SOURCE, TARGET, cancel_event=cancel)


# -------------------------------------------------------------- task queue API

def test_clone_all_task_locks_both_partitions_and_names_the_target(
        fake_tool, monkeypatch, tmp_path):
    source = [('RAAA01', 'A', 1.0), ('RBBB02', 'B', 2.0)]
    _seed(source)
    herramienta = _install(fake_tool, monkeypatch, tmp_path, source)

    tarea = repository.clone_all_task(SOURCE, TARGET)

    assert tarea.kind is JobKind.CLONE_ALL
    assert tarea.device == TARGET
    assert tarea.lock_devices == (TARGET, SOURCE)
    assert tarea.refresh_devices == (TARGET,)

    manager = TaskManager(_toolchain(herramienta), max_workers=1)
    manager.submit(tarea)

    assert manager.wait_for_idle(20)
    assert tarea.status is TaskStatus.DONE
    assert tarea.error == ''
    assert tarea.progress is not None
    assert {juego.idgame for juego in repository.load_games(TARGET)} == {
        'RAAA01', 'RBBB02'}
    manager.shutdown()
    _assert_lock_released()
