#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Cancellation tests for the repository write helpers.

`rename_title`, `rename_idgame`, `delete_game` and `format_partition` accept an
optional ``threading.Event``; setting it must stop the helper, raise
`RepositoryCancelled`, release the writer lock and roll the database back.  The
partition itself is not transactional, so these tests only assert the database
and lock side effects: a real helper may leave a partial change on the device,
which the caller has to refresh.
'''

import os
import shlex
import subprocess
import threading
import time

import pytest

from wiithon_ng.core import config
from wiithon_ng import repository
from wiithon_ng.repository import PartitionInfo
from wiithon_ng.tasks import run_command
from wiithon_ng.core.wiitdb_schema import Juego, Particion

DEVICE = '/dev/fake1'
IDGAME = 'RABC12'
TITLE = 'Original'
ACTIONS = ('rename_title', 'rename_idgame', 'delete_game', 'format_partition')


@pytest.fixture(autouse=True)
def biblioteca_vacia(empty_library):
    '''Every test starts from a freshly created, empty library.'''
    return empty_library


def _seed(kind='wbfs'):
    with repository._session() as session:
        particion = Particion([DEVICE, kind, '1G', '2G', '3G', 'Fake', ''])
        session.add(particion)
        session.flush()
        juego = Juego([IDGAME, TITLE, '1.0'])
        juego.particion = particion
        session.add(juego)
    return repository.GameInfo(IDGAME, TITLE, 1.0, DEVICE)


def _target(action):
    if action == 'format_partition':
        _seed('fat32')
        return PartitionInfo(DEVICE, 'fat32', 1.0, 2.0, 3.0, 'Fake')
    return _seed()


def _invoke(action, target, cancel):
    if action == 'rename_title':
        return repository.rename_title(target, 'Renamed', cancel_event=cancel)
    if action == 'rename_idgame':
        return repository.rename_idgame(target, 'RXYZ99', cancel_event=cancel)
    if action == 'delete_game':
        return repository.delete_game(target, cancel_event=cancel)
    if action == 'format_partition':
        return repository.format_partition(target, cancel_event=cancel)
    raise AssertionError('unknown action %s' % action)


def _wait_until(predicate, timeout=5.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        if predicate():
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


def _assert_library_untouched(action):
    juegos = repository.load_games()
    assert [(juego.idgame, juego.title) for juego in juegos] == [
        (IDGAME, TITLE)]
    if action == 'format_partition':
        assert repository.load_partitions()[0].kind == 'fat32'


def _run_in_thread(function):
    errores = []

    def _worker():
        try:
            function()
        except BaseException as error:  # noqa: BLE001 - asserted by the test
            errores.append(error)

    hilo = threading.Thread(target=_worker, daemon=True)
    hilo.start()
    return hilo, errores


def _blocking_helper(fake_tool, tmp_path):
    '''Helper that records its PID, sleeps, then leaves a completion mark.'''
    pidfile = tmp_path / 'pid'
    terminado = tmp_path / 'finished'
    helper = fake_tool(
        'with open(%r, "w") as fichero:\n'
        '    fichero.write(str(os.getpid()))\n'
        'time.sleep(30)\n'
        'open(%r, "w").close()\n' % (str(pidfile), str(terminado)))
    return helper, pidfile, terminado


# --------------------------------------------------------------------- normal


def test_an_unset_cancel_event_keeps_the_normal_path(fake_tool, monkeypatch):
    monkeypatch.setattr(config, 'WBFS_APP', fake_tool('sys.exit(0)\n'))
    juego = _seed()

    resultado = repository.rename_title(
        juego, 'Renamed', cancel_event=threading.Event())

    assert resultado.title == 'Renamed'
    assert repository.load_games()[0].title == 'Renamed'
    _assert_lock_released()


# ---------------------------------------------------------------- before start


@pytest.mark.parametrize('action', ACTIONS)
def test_cancel_before_start_never_runs_the_helper(
        action, fake_tool, monkeypatch, tmp_path):
    marca = tmp_path / 'ran'
    monkeypatch.setattr(config, 'WBFS_APP', fake_tool(
        'open(%r, "w").close()\n' % str(marca)))
    target = _target(action)
    cancel = threading.Event()
    cancel.set()

    with pytest.raises(repository.RepositoryCancelled) as error:
        _invoke(action, target, cancel)

    assert error.value.cancelled is True
    assert not marca.exists()
    _assert_library_untouched(action)
    _assert_lock_released()


# ------------------------------------------------------------------- cancelling


@pytest.mark.parametrize('action', ACTIONS)
def test_cancel_stops_the_helper_and_rolls_back(
        action, fake_tool, monkeypatch, tmp_path):
    helper, pidfile, terminado = _blocking_helper(fake_tool, tmp_path)
    monkeypatch.setattr(config, 'WBFS_APP', helper)
    target = _target(action)
    cancel = threading.Event()

    hilo, errores = _run_in_thread(lambda: _invoke(action, target, cancel))
    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())

    cancel.set()
    hilo.join(15)

    assert not hilo.is_alive()
    assert len(errores) == 1
    assert isinstance(errores[0], repository.RepositoryCancelled)
    assert isinstance(errores[0], repository.RepositoryError)
    assert _wait_until(lambda: not _alive(pid))
    assert not terminado.exists()
    _assert_library_untouched(action)
    _assert_lock_released()


# --------------------------------------------------------------------- failure


def test_helper_failure_rolls_back_and_releases_the_lock(
        fake_tool, monkeypatch):
    monkeypatch.setattr(config, 'WBFS_APP', fake_tool(
        'print("disk full", flush=True)\n'
        'sys.exit(2)\n'))
    juego = _seed()

    with pytest.raises(repository.RepositoryError) as error:
        repository.delete_game(juego)

    assert not isinstance(error.value, repository.RepositoryCancelled)
    assert 'disk full' in str(error.value)
    _assert_library_untouched('delete_game')
    _assert_lock_released()


# ------------------------------------------------------------ generic wrapper


def test_run_command_cancels_a_shell_child(fake_tool, tmp_path):
    helper, pidfile, terminado = _blocking_helper(fake_tool, tmp_path)
    cancel = threading.Event()
    resultados = []

    hilo = threading.Thread(
        target=lambda: resultados.append(
            run_command(shlex.quote(helper), cancel=cancel, shell=True)),
        daemon=True)
    hilo.start()
    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())

    cancel.set()
    hilo.join(15)

    assert not hilo.is_alive()
    assert resultados and resultados[0].cancelled
    assert _wait_until(lambda: not _alive(pid))
    assert not terminado.exists()


def test_run_command_times_out_and_stops_the_child(fake_tool):
    helper = fake_tool('time.sleep(30)\n')

    with pytest.raises(subprocess.TimeoutExpired):
        run_command([helper], timeout=0.2)
