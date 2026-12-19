#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Smoke test for the Qt signal bridge (skipped when PySide6 is absent).'''

import time

import pytest

pytest.importorskip('PySide6')

from PySide6.QtCore import QCoreApplication  # noqa: E402

from wiithon_ng.ui.task_qt import TaskBridge  # noqa: E402
from wiithon_ng.services.tasks import (  # noqa: E402
    JobKind, Task, TaskManager, TaskStatus, Toolchain,
)


def test_bridge_turns_callbacks_into_signals(fake_tool):
    app = QCoreApplication.instance() or QCoreApplication([])
    ruta = fake_tool(
        'print("10%", flush=True)\n'
        'time.sleep(0.05)\n'
        'print("100%", flush=True)\n')
    toolchain = Toolchain(wwt=ruta, wit=ruta)
    bridge = TaskBridge(TaskManager(toolchain, max_workers=1))

    recibidos = []
    bridge.taskQueued.connect(lambda tarea: recibidos.append('queued'))
    bridge.taskStarted.connect(lambda tarea: recibidos.append('started'))
    bridge.taskProgress.connect(
        lambda tarea, progreso: recibidos.append(progreso.percent))
    bridge.taskFinished.connect(lambda tarea: recibidos.append('finished'))
    bridge.idle.connect(lambda: recibidos.append('idle'))

    tarea = bridge.submit(Task(JobKind.LIST, ('/dev/fake1',)))
    limite = time.monotonic() + 10
    while time.monotonic() < limite:
        app.processEvents()
        if 'finished' in recibidos and 'idle' in recibidos:
            break
        time.sleep(0.01)

    assert tarea.status is TaskStatus.DONE
    assert recibidos[0] == 'queued'
    assert 'started' in recibidos
    assert 10.0 in recibidos and 100.0 in recibidos
    assert 'finished' in recibidos
    assert 'idle' in recibidos
    bridge.shutdown()
