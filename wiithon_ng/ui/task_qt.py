#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Qt adapter for the task queue.

``TaskManager`` reports through plain callbacks that run on worker threads.
This bridge lives in the GUI thread and re-emits them as Qt signals, so the
default connection type queues them safely onto the main loop.  The UI only
needs a ``TaskBridge`` instance: ``submit()`` starts work, ``taskProgress``
updates a bar and ``idle`` tells it to refresh.
'''

from typing import Optional

from PySide6.QtCore import QObject, Signal

from wiithon_ng.services.tasks import (
    Task, TaskEvent, TaskEventType, TaskManager, Toolchain,
)


class TaskBridge(QObject):
    '''Re-emit task queue callbacks as Qt signals from the GUI thread.'''

    taskQueued = Signal(object)
    taskStarted = Signal(object)
    taskProgress = Signal(object, object)
    taskFinished = Signal(object)
    taskCancelled = Signal(object)
    idle = Signal()

    def __init__(self, manager: Optional[TaskManager] = None,
                 parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.manager = (manager if manager is not None
                        else TaskManager(Toolchain.from_config()))
        self.manager.add_listener(self._dispatch)

    def submit(self, task: Task) -> Task:
        '''Queue *task* and return it.'''
        return self.manager.submit(task)

    def cancel(self, task_id: int) -> bool:
        '''Cancel one task; False when it already finished.'''
        return self.manager.cancel(task_id)

    def shutdown(self, timeout: float = 30) -> None:
        '''Cancel pending work and stop the manager threads.'''
        self.manager.shutdown(timeout=timeout)

    def _dispatch(self, event: TaskEvent) -> None:
        '''Forward one task event to its matching signal.'''
        if event.type is TaskEventType.QUEUED:
            self.taskQueued.emit(event.task)
        elif event.type is TaskEventType.STARTED:
            self.taskStarted.emit(event.task)
        elif event.type is TaskEventType.PROGRESS:
            self.taskProgress.emit(event.task, event.progress)
        elif event.type is TaskEventType.FINISHED:
            self.taskFinished.emit(event.task)
        elif event.type is TaskEventType.CANCELLED:
            self.taskCancelled.emit(event.task)
        elif event.type is TaskEventType.IDLE:
            self.idle.emit()
