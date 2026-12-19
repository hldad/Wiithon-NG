#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Behaviour tests for the queue: progress, failures, cancel, priorities,
per-partition serialisation and shutdown.'''

import time

from wiithon_ng.services.tasks import (
    JobKind, Priority, Task, TaskEventType, TaskStatus, Toolchain, TaskManager,
)


def _wait_until(predicado, timeout=5.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        if predicado():
            return True
        time.sleep(0.01)
    return False


def _manager(fake_tool, cuerpo, **kwargs):
    ruta = fake_tool(cuerpo)
    toolchain = Toolchain(wwt=ruta, wit=ruta)
    manager = TaskManager(toolchain, **kwargs)
    eventos = []
    manager.add_listener(eventos.append)
    return manager, eventos


def test_success_reports_progress_and_output(fake_tool):
    manager, eventos = _manager(
        fake_tool,
        'print("0%", flush=True)\n'
        'time.sleep(0.2)\n'
        'print("50%", flush=True)\n'
        'print("done", flush=True)\n',
        max_workers=1,
    )
    tarea = manager.submit(Task(JobKind.LIST, ('/dev/fake1',)))

    assert manager.wait_for_idle(10)
    assert tarea.status is TaskStatus.DONE
    assert tarea.returncode == 0
    assert tarea.output[-1] == 'done'
    assert [evento.progress.percent for evento in eventos
            if evento.type is TaskEventType.PROGRESS] == [0.0, 50.0, 100.0]

    tipos = [evento.type for evento in eventos]
    assert tipos[0] is TaskEventType.QUEUED
    assert tipos[1] is TaskEventType.STARTED
    assert TaskEventType.FINISHED in tipos
    assert TaskEventType.IDLE in tipos
    assert tarea.finished_at >= tarea.started_at
    manager.shutdown()


def test_high_rate_progress_is_coalesced_and_ends_at_100(fake_tool):
    manager, eventos = _manager(
        fake_tool,
        'for value in range(1000):\n'
        '    print("%d%%" % (value // 10), flush=True)\n',
        max_workers=1,
    )
    tarea = manager.submit(Task(JobKind.LIST, ('/dev/fake1',)))

    assert manager.wait_for_idle(10)
    valores = [evento.progress.percent for evento in eventos
               if evento.type is TaskEventType.PROGRESS]
    assert tarea.status is TaskStatus.DONE
    # 1 000 output lines are coalesced at the listener boundary, but the final
    # value is always delivered.
    assert 1 <= len(valores) <= 20
    assert valores[0] == 0.0
    assert valores[-1] == 100.0
    manager.shutdown()


def test_a_task_without_progress_does_not_invent_a_final_value(fake_tool):
    manager, eventos = _manager(fake_tool, 'print("done", flush=True)\n',
                                max_workers=1)
    manager.submit(Task(JobKind.LIST, ('/dev/fake1',)))

    assert manager.wait_for_idle(10)
    assert not [evento for evento in eventos
                if evento.type is TaskEventType.PROGRESS]
    manager.shutdown()


def test_failure_keeps_exit_code_and_last_line(fake_tool, tmp_path):
    iso = tmp_path / 'game.iso'
    iso.write_bytes(b'x')
    manager, _ = _manager(
        fake_tool,
        'print("iso is not a wii game", flush=True)\n'
        'sys.exit(16)\n',
        max_workers=1,
    )
    tarea = manager.submit(Task(JobKind.ADD, ('/dev/fake1', str(iso))))

    assert manager.wait_for_idle(10)
    assert tarea.status is TaskStatus.FAILED
    assert tarea.returncode == 16
    assert 'not a wii game' in tarea.error
    manager.shutdown()


def test_warning_exit_codes_finish_the_job(fake_tool, tmp_path):
    '''The wiimms tools exit with 1..3 for "differ/ignored/warning".'''
    iso = tmp_path / 'game.iso'
    iso.write_bytes(b'x')
    manager, _ = _manager(
        fake_tool,
        'print("job ignored, the disc is already there", flush=True)\n'
        'sys.exit(2)\n',
        max_workers=1,
    )
    tarea = manager.submit(Task(JobKind.ADD, ('/dev/fake1', str(iso))))

    assert manager.wait_for_idle(10)
    assert tarea.status is TaskStatus.DONE
    assert tarea.returncode == 2
    assert 'already there' in '\n'.join(tarea.output)
    manager.shutdown()


def test_invalid_command_marks_task_failed_but_keeps_pool_alive(fake_tool):
    manager, _ = _manager(fake_tool, 'print("ok", flush=True)\n',
                          max_workers=1)
    mala = manager.submit(Task(JobKind.FORMAT, ('/dev/fake1', 'wbfs')))
    buena = manager.submit(Task(JobKind.LIST, ('/dev/fake1',)))

    assert manager.wait_for_idle(10)
    assert mala.status is TaskStatus.FAILED
    assert 'fat32' in mala.error
    assert buena.status is TaskStatus.DONE
    manager.shutdown()


def test_cancel_stops_a_running_command(fake_tool):
    manager, _ = _manager(fake_tool, 'time.sleep(30)\n', max_workers=1)
    tarea = manager.submit(Task(JobKind.LIST, ('/dev/fake1',)))
    assert _wait_until(lambda: manager.active_count == 1)

    inicio = time.monotonic()
    assert manager.cancel(tarea.id)
    assert manager.wait_for_idle(10)
    assert tarea.status is TaskStatus.CANCELLED
    assert time.monotonic() - inicio < 10
    manager.shutdown()


def test_cancelled_pending_task_never_runs(fake_tool, tmp_path):
    puerta = tmp_path / 'gate'
    marca = tmp_path / 'marker'
    manager, _ = _manager(
        fake_tool,
        'if %r in sys.argv:\n'
        '    while not os.path.exists(%r):\n'
        '        time.sleep(0.01)\n'
        'else:\n'
        '    open(%r, "w").close()\n'
        % ('/dev/blocked', str(puerta), str(marca)),
        max_workers=1,
    )
    bloqueante = manager.submit(Task(JobKind.LIST, ('/dev/blocked',)))
    assert _wait_until(lambda: manager.active_count == 1)

    pendiente = manager.submit(Task(JobKind.LIST, ('/dev/later',)))
    assert manager.cancel(pendiente.id)

    puerta.touch()
    assert manager.wait_for_idle(10)
    assert bloqueante.status is TaskStatus.DONE
    assert pendiente.status is TaskStatus.CANCELLED
    assert pendiente.started_at is None
    assert not marca.exists()
    manager.shutdown()


def test_tasks_on_the_same_partition_never_overlap(fake_tool, tmp_path):
    registro = tmp_path / 'log'
    manager, _ = _manager(
        fake_tool,
        'with open(%r, "a") as f:\n'
        '    f.write("start %%s\\n" %% os.getpid())\n'
        'time.sleep(0.2)\n'
        'with open(%r, "a") as f:\n'
        '    f.write("end %%s\\n" %% os.getpid())\n'
        % (str(registro), str(registro)),
        max_workers=2,
    )
    primera = manager.submit(Task(JobKind.LIST, ('/dev/same',)))
    segunda = manager.submit(Task(JobKind.LIST, ('/dev/same',)))

    assert manager.wait_for_idle(10)
    assert primera.status is TaskStatus.DONE
    assert segunda.status is TaskStatus.DONE

    eventos = [linea.split() for linea in registro.read_text().splitlines()]
    assert [evento[0] for evento in eventos] == [
        'start', 'end', 'start', 'end']
    assert eventos[0][1] == eventos[1][1]
    assert eventos[2][1] == eventos[3][1]
    assert eventos[0][1] != eventos[2][1]
    manager.shutdown()


def test_high_priority_jumps_the_queue(fake_tool, tmp_path):
    puerta = tmp_path / 'gate'
    registro = tmp_path / 'log'
    manager, _ = _manager(
        fake_tool,
        'if %r in sys.argv:\n'
        '    with open(%r, "a") as f:\n'
        '        f.write("blocked\\n")\n'
        '    while not os.path.exists(%r):\n'
        '        time.sleep(0.01)\n'
        'else:\n'
        '    with open(%r, "a") as f:\n'
        '        f.write(sys.argv[2] + "\\n")\n'
        % ('/dev/blocked', str(registro), str(puerta), str(registro)),
        max_workers=1,
    )
    manager.submit(Task(JobKind.LIST, ('/dev/blocked',)))
    assert _wait_until(lambda: manager.active_count == 1)

    manager.submit(Task(JobKind.LIST, ('/dev/low',), priority=Priority.LOW))
    manager.submit(Task(JobKind.LIST, ('/dev/high',), priority=Priority.HIGH))

    puerta.touch()
    assert manager.wait_for_idle(10)
    assert registro.read_text().splitlines() == [
        'blocked', '/dev/high', '/dev/low']
    manager.shutdown()


def test_shutdown_cancels_running_work(fake_tool):
    manager, _ = _manager(fake_tool, 'time.sleep(30)\n', max_workers=1)
    tarea = manager.submit(Task(JobKind.LIST, ('/dev/fake1',)))
    assert _wait_until(lambda: manager.active_count == 1)

    manager.shutdown(timeout=10)
    assert tarea.status is TaskStatus.CANCELLED
    assert manager.idle


def test_commands_receive_paths_as_single_arguments(fake_tool, tmp_path):
    '''Titles with spaces/quotes must not be split by a shell.'''
    registro = tmp_path / 'argv'
    manager, _ = _manager(
        fake_tool,
        'open(%r, "w").write("\\n".join(sys.argv[1:]))\n' % str(registro),
        max_workers=1,
    )
    titulo = 'A "quoted" title; rm -rf /'
    tarea = manager.submit(
        Task(JobKind.RENAME_TITLE, ('/dev/fake1', 'RMGE01', titulo)))

    assert manager.wait_for_idle(10)
    assert tarea.status is TaskStatus.DONE
    assert registro.read_text().splitlines() == [
        '-p', '/dev/fake1', '-q', 'settitle', 'RMGE01=%s' % titulo]
    manager.shutdown()


# --------------------------------------------------- cross-device switch (T6)

def test_parallel_devices_defaults_to_a_single_worker(fake_tool):
    manager = TaskManager(Toolchain(wwt=fake_tool('sys.exit(0)\n')))
    assert manager.parallel_devices is False
    assert manager.max_workers == 1


def test_default_single_worker_serialises_different_partitions(
        fake_tool, tmp_path):
    registro = tmp_path / 'log'
    puerta = tmp_path / 'gate'
    manager, _ = _manager(
        fake_tool, _gated_device_tool_body(registro, puerta))
    primera = manager.submit(Task(JobKind.LIST, ('/dev/a',)))
    assert _wait_until(lambda: registro.exists())
    segunda = manager.submit(Task(JobKind.LIST, ('/dev/b',)))

    time.sleep(0.3)
    assert registro.read_text().splitlines() == ['start /dev/a']
    assert segunda.started_at is None

    puerta.touch()
    assert manager.wait_for_idle(10)
    assert primera.status is TaskStatus.DONE
    assert segunda.status is TaskStatus.DONE
    assert registro.read_text().splitlines() == [
        'start /dev/a', 'end /dev/a', 'start /dev/b', 'end /dev/b']
    manager.shutdown()


def _gated_device_tool_body(registro, puerta):
    '''Python body shared by the gated helper (fake_tool prepends imports).'''
    return (
        'dispositivo = sys.argv[sys.argv.index("-p") + 1]\n'
        'with open(%r, "a") as f:\n'
        '    f.write("start %%s\\n" %% dispositivo)\n'
        'if dispositivo == "/dev/a":\n'
        '    while not os.path.exists(%r):\n'
        '        time.sleep(0.01)\n'
        'with open(%r, "a") as f:\n'
        '    f.write("end %%s\\n" %% dispositivo)\n'
        % (str(registro), str(puerta), str(registro)))


def test_parallel_devices_runs_different_partitions_concurrently(
        fake_tool, tmp_path):
    registro = tmp_path / 'log'
    puerta = tmp_path / 'gate'
    manager, _ = _manager(
        fake_tool, _gated_device_tool_body(registro, puerta),
        parallel_devices=True)
    assert manager.max_workers > 1

    primera = manager.submit(Task(JobKind.LIST, ('/dev/a',)))
    assert _wait_until(lambda: registro.exists())
    segunda = manager.submit(Task(JobKind.LIST, ('/dev/b',)))

    assert _wait_until(
        lambda: 'start /dev/b' in registro.read_text().splitlines())
    assert primera.started_at is not None
    assert segunda.started_at is not None

    puerta.touch()
    assert manager.wait_for_idle(10)
    assert primera.status is TaskStatus.DONE
    assert segunda.status is TaskStatus.DONE
    manager.shutdown()


def test_parallel_devices_keep_the_same_partition_serial(fake_tool, tmp_path):
    registro = tmp_path / 'log'
    manager, _ = _manager(
        fake_tool,
        'dispositivo = sys.argv[sys.argv.index("-p") + 1]\n'
        'with open(%r, "a") as f:\n'
        '    f.write("start %%s\\n" %% dispositivo)\n'
        'time.sleep(0.2)\n'
        'with open(%r, "a") as f:\n'
        '    f.write("end %%s\\n" %% dispositivo)\n'
        % (str(registro), str(registro)),
        parallel_devices=True)
    primera = manager.submit(Task(JobKind.LIST, ('/dev/same',)))
    segunda = manager.submit(Task(JobKind.LIST, ('/dev/same',)))

    assert manager.wait_for_idle(10)
    assert primera.status is TaskStatus.DONE
    assert segunda.status is TaskStatus.DONE
    assert registro.read_text().splitlines() == [
        'start /dev/same', 'end /dev/same',
        'start /dev/same', 'end /dev/same']
    manager.shutdown()


def test_parallel_devices_isolate_cancellation_and_failure(fake_tool):
    manager, _ = _manager(
        fake_tool,
        'dispositivo = sys.argv[sys.argv.index("-p") + 1]\n'
        'if dispositivo == "/dev/slow":\n'
        '    time.sleep(30)\n'
        'elif dispositivo == "/dev/broken":\n'
        '    sys.exit(4)\n'
        'print("ok", flush=True)\n',
        parallel_devices=True)
    lenta = manager.submit(Task(JobKind.LIST, ('/dev/slow',)))
    rota = manager.submit(Task(JobKind.LIST, ('/dev/broken',)))
    buena = manager.submit(Task(JobKind.LIST, ('/dev/ok',)))

    assert _wait_until(lambda: lenta.started_at is not None)
    assert _wait_until(lambda: manager.active_count == 3)
    assert manager.cancel(lenta.id)
    assert manager.wait_for_idle(10)

    assert lenta.status is TaskStatus.CANCELLED
    assert rota.status is TaskStatus.FAILED
    assert rota.returncode == 4
    assert buena.status is TaskStatus.DONE
    # A cancelled or failed worker must release its partition for the next job.
    for device in ('/dev/slow', '/dev/broken', '/dev/ok'):
        assert manager.locks.try_acquire(device)
        manager.locks.release(device)
    manager.shutdown()
