#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Background task queue for external Wiithon helpers.

This module wraps the command semantics that used to live in ``core.py``
(``renombrarNOMBRE``/``borrarJuego``/``anadirISO``/``extraerJuego``/
``formatearWBFS`` and friends) and the job/priority model that used to live in
``trabajo.py``.  Neither module is imported: ``core`` pulls GTK in at import
time and ``trabajo`` depends on ``util``/``wiitdb_xml``.

Design:

* commands are built as argv lists (no ``shell=True``), so titles and paths
  with spaces or quotes reach the helpers unchanged;
* one scheduler thread dispatches jobs to a small pool of worker threads;
* every job holds the lock of the partition it touches (``device.py``), which
  serialises writes per device but still allows different devices to overlap;
* progress and completion are reported through plain callbacks, so the Qt
  adapter (``task_qt.py``) can turn them into queued signals.
'''

import itertools
import logging
import os
import queue
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from enum import Enum, IntEnum

from qt_app.device import PartitionLocks
from qt_app.progress import Progress, parse_progress

_LOG = logging.getLogger(__name__)


class JobKind(str, Enum):
    '''Job types, named after the pseudo-enum in ``trabajo.py``.'''

    ADD = 'add'
    # Unpack a RAR/7z archive and add its images through the normal add flow.
    # Runs an in-process handler (repository.add_archive), not a command.
    RAR_ADD = 'rar_add'
    EXTRACT = 'extract'
    CLONE = 'clone'
    # Clone every game of the source partition into the target one, one job
    # per game inside a single in-process handler (repository.clone_all).
    CLONE_ALL = 'clone_all'
    RENAME_TITLE = 'rename'
    RENAME_IDGAME = 'rename_idgame'
    DELETE = 'delete'
    FORMAT = 'format'
    LIST = 'list'
    DF = 'df'
    CONVERT = 'convert'
    # A pure-Python job (cover download) executed through ``Task.handler``;
    # it touches no partition and builds no external command.
    COVER = 'cover'


class Priority(IntEnum):
    '''``ALTA`` jumps ahead of queued ``BAJA`` jobs, never of running ones.'''

    HIGH = 0
    LOW = 1


class TaskStatus(str, Enum):
    PENDING = 'pending'
    RUNNING = 'running'
    DONE = 'done'
    FAILED = 'failed'
    CANCELLED = 'cancelled'


class TaskEventType(str, Enum):
    QUEUED = 'queued'
    STARTED = 'started'
    PROGRESS = 'progress'
    FINISHED = 'finished'
    CANCELLED = 'cancelled'
    IDLE = 'idle'


class UnsupportedOperation(ValueError):
    '''The requested job cannot be translated into a helper command.'''


class CommandError(RuntimeError):
    '''The helper could not be started at all.'''


class ToolUnavailable(CommandError):
    '''A bundled helper is missing or not executable on this machine.'''


def tool_available(path):
    '''True when *path* names an executable helper.

    Bundled helpers are absolute paths inside the checkout/installation, but a
    bare command name is looked up on ``PATH`` so an out-of-tree build works.
    '''
    if not path:
        return False
    if os.sep in path or (os.altsep and os.altsep in path):
        return os.path.isfile(path) and os.access(path, os.X_OK)
    return shutil.which(path) is not None


def require_tool(path, label=None):
    '''Return *path* if the helper can run, else raise `ToolUnavailable`.

    The message names the missing helper and how to build it: the bundled C
    tools are not part of a plain checkout, so a forgotten ``make compile``
    must be reported as such instead of as a generic spawn failure.
    '''
    if tool_available(path):
        return path
    nombre = label or os.path.basename(path) or str(path)
    raise ToolUnavailable(
        '%s is not available at %s; build the bundled tools with make compile'
        % (nombre, path or '<unset>'))


@dataclass(frozen=True)
class Toolchain:
    '''Paths of the bundled helpers, injected so tests need no binary build.'''

    wbfs_app: str
    wbfs_file: str
    wwt: str
    wdf_to_iso: str
    iso_to_wdf: str

    @classmethod
    def from_config(cls):
        # Imported lazily: config imports util, which imports GTK through
        # gi_compat.  The task layer itself must stay usable without GTK.
        import config
        return cls(
            wbfs_app=config.WBFS_APP,
            wbfs_file=config.WBFS_FILE,
            wwt=config.WWT,
            wdf_to_iso=config.WDF_TO_ISO,
            iso_to_wdf=config.ISO_TO_WDF,
        )


@dataclass(frozen=True)
class Invocation:
    '''One fully built command plus the directory it must run in.'''

    argv: tuple
    cwd: str = None


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    lines: tuple
    cancelled: bool = False


@dataclass
class Task:
    '''A queued command, its scheduling metadata and its result.

    *device* is the partition the job writes to; *extra_devices* holds any
    further partition the job touches (a clone also reads its source).  Both
    are locked by the scheduler so a clone cannot race a delete/add on either
    side.
    '''

    kind: JobKind
    args: tuple = ()
    device: str = ''
    priority: Priority = Priority.LOW
    id: int = field(default_factory=lambda: next(_IDS))
    status: TaskStatus = TaskStatus.PENDING
    returncode: int = None
    output: list = field(default_factory=list)
    error: str = ''
    progress: Progress = None
    extra_devices: tuple = ()
    cancel_event: threading.Event = field(default_factory=threading.Event,
                                         repr=False)
    started_at: float = None
    finished_at: float = None
    # Optional in-process worker: ``handler(cancel_event, on_progress)`` returns
    # an object with an ``ok`` flag (a `covers.CoverResult`, for instance) or
    # ``None``.  Used by JobKind.COVER so it shares the queue's cancellation,
    # progress and failure reporting with the command jobs.
    handler: object = field(default=None, repr=False, compare=False)
    # Result returned by an in-process handler, kept so the UI can summarise
    # how many images/games were added, skipped or failed.
    result: object = field(default=None, repr=False, compare=False)
    _order: int = field(default=0, repr=False)

    def __post_init__(self):
        self.kind = JobKind(self.kind)
        self.args = tuple(self.args)
        self.extra_devices = tuple(self.extra_devices)
        if not self.device:
            indice = _DEVICE_ARG.get(self.kind)
            if indice is not None and len(self.args) > indice:
                self.device = str(self.args[indice])
        if self.kind in (JobKind.CLONE, JobKind.CLONE_ALL) \
                and len(self.args) >= 1:
            origen = str(self.args[0])
            if origen and origen not in self.extra_devices:
                self.extra_devices = (origen,) + self.extra_devices

    @property
    def lock_devices(self):
        '''Every partition this job must hold, without repetitions.'''
        vistos = []
        for device in (self.device,) + tuple(self.extra_devices):
            if device and device not in vistos:
                vistos.append(device)
        return tuple(vistos)

    @property
    def refresh_devices(self):
        '''Partitions whose stored game list is stale once this job ends.

        The UI uses this as the "refresh the library after the task"
        hint: a clone only changes the target, a conversion changes no
        partition, and the other write jobs change the partition they run on.
        '''
        if self.kind is JobKind.CLONE:
            if len(self.args) > 2 and self.args[2]:
                return (str(self.args[2]),)
            return ()
        if self.kind is JobKind.CLONE_ALL:
            if len(self.args) > 1 and self.args[1]:
                return (str(self.args[1]),)
            return ()
        if self.kind in (JobKind.ADD, JobKind.RAR_ADD, JobKind.DELETE,
                         JobKind.RENAME_TITLE, JobKind.RENAME_IDGAME,
                         JobKind.FORMAT):
            return (self.device,) if self.device else ()
        return ()

    def cancel(self):
        self.cancel_event.set()

    @property
    def cancelled(self):
        return self.cancel_event.is_set()

    def finish(self):
        return self.status in (TaskStatus.DONE, TaskStatus.FAILED,
                               TaskStatus.CANCELLED)


@dataclass(frozen=True)
class TaskEvent:
    '''One state change, delivered to every registered listener.'''

    type: TaskEventType
    task: Task = None
    progress: Progress = None


_IDS = itertools.count(1)

# Position of the device inside ``Task.args``; used to auto-fill ``Task.device``
# so a forgotten argument cannot bypass the partition lock.
_DEVICE_ARG = {
    JobKind.LIST: 0,
    JobKind.DF: 0,
    JobKind.RENAME_TITLE: 0,
    JobKind.RENAME_IDGAME: 0,
    JobKind.DELETE: 0,
    JobKind.ADD: 0,
    JobKind.RAR_ADD: 0,
    JobKind.EXTRACT: 0,
    JobKind.FORMAT: 0,
    JobKind.CLONE: 2,
    JobKind.CLONE_ALL: 1,
}


def _extension(path):
    nombre = os.path.basename(path)
    if '.' not in nombre:
        return ''
    return nombre.rsplit('.', 1)[1].lower()


def _require(condition, message):
    if not condition:
        raise UnsupportedOperation(message)


def build_invocation(toolchain, kind, args):
    '''Translate a job into the argv that ``core.py`` used to build.

    Argument layout per kind:

    ``LIST``/``DF``            ``(device,)``
    ``RENAME_TITLE``           ``(device, idgame, new_title)``
    ``RENAME_IDGAME``          ``(device, idgame, new_idgame)``
    ``DELETE``                 ``(device, idgame)``
    ``FORMAT``                 ``(device, partition_kind)``
    ``ADD``                    ``(device, path)``
    ``EXTRACT``                ``(device, idgame, formato, destination, out_fmt)``
    ``CLONE``                  ``(source_device, idgame, target_device)``
    ``CONVERT``                ``(origin, target_format, output_dir[, overwrite])``

    ``COVER``, ``RAR_ADD`` and ``CLONE_ALL`` are in-process handler jobs, not
    commands; building an invocation for them is a programming error.
    '''
    kind = JobKind(kind)

    if kind in (JobKind.COVER, JobKind.RAR_ADD, JobKind.CLONE_ALL):
        raise UnsupportedOperation(
            '%s jobs need an in-process handler, not a command' % kind.value)

    if kind is JobKind.LIST:
        device, = args
        return Invocation((toolchain.wbfs_app, '-p', device, 'ls'))

    if kind is JobKind.DF:
        device, = args
        return Invocation((toolchain.wbfs_app, '-p', device, 'df'))

    if kind is JobKind.RENAME_TITLE:
        device, idgame, titulo = args
        return Invocation((toolchain.wbfs_app, '-p', device, 'rename',
                           idgame, titulo))

    if kind is JobKind.RENAME_IDGAME:
        device, idgame, nuevo = args
        return Invocation((toolchain.wbfs_app, '-p', device, 'rename_idgame',
                           idgame, nuevo))

    if kind is JobKind.DELETE:
        device, idgame = args
        return Invocation((toolchain.wbfs_app, '-p', device, 'rm', idgame))

    if kind is JobKind.FORMAT:
        device, tipo = args
        _require(tipo == 'fat32',
                 'formatting is only implemented for fat32 partitions')
        return Invocation((toolchain.wbfs_app, '-p', device, 'formatear'))

    if kind is JobKind.ADD:
        device, ruta = args
        formato = _extension(ruta)
        _require(os.path.isfile(ruta), 'ISO/WBFS/WDF file does not exist: %s'
                 % ruta)
        if formato == 'iso':
            return Invocation((toolchain.wbfs_app, '-p', device, 'add', ruta))
        if formato == 'wbfs':
            return Invocation((toolchain.wbfs_file, '-f', device, 'add_wbfs',
                               ruta))
        if formato == 'wdf':
            return Invocation((toolchain.wwt, '-qP', 'ADD', '-p', device, ruta))
        raise UnsupportedOperation('unsupported file format: %s' % ruta)

    if kind is JobKind.EXTRACT:
        device, idgame, formato, destino, formato_salida = args
        directorio = destino or None
        if formato == 'iso':
            return Invocation((toolchain.wbfs_app, '-p', device, 'extract',
                               idgame), cwd=directorio)
        if formato == 'wbfs':
            return Invocation((toolchain.wbfs_file, device, 'extract_wbfs',
                               idgame, '.', formato_salida), cwd=directorio)
        if formato == 'wdf':
            return Invocation((toolchain.wwt, 'EXTRACT', '-qP', '-p', device,
                               '-oW', idgame), cwd=directorio)
        raise UnsupportedOperation('unsupported extraction format: %s'
                                   % formato)

    if kind is JobKind.CLONE:
        origen, idgame, destino = args
        return Invocation((toolchain.wbfs_app, '-p', origen, 'clonar', idgame,
                           destino))

    if kind is JobKind.CONVERT:
        origen, destino_formato, directorio = args[:3]
        sobreescribir = bool(args[3]) if len(args) > 3 else False
        formato_origen = _extension(origen)
        if destino_formato == 'iso':
            if formato_origen == 'wbfs':
                extra = ('-w',) if sobreescribir else ()
                return Invocation((toolchain.wbfs_file,) + extra
                                  + (origen, 'convert', directorio))
            if formato_origen == 'wdf':
                salida = os.path.join(directorio, '%s.iso'
                                      % os.path.splitext(os.path.basename(origen))[0])
                return Invocation((toolchain.wdf_to_iso, '-oP', origen, '-d',
                                   salida))
        elif destino_formato == 'wbfs':
            if formato_origen == 'iso':
                return Invocation((toolchain.wbfs_file, origen, 'convert',
                                   directorio))
        elif destino_formato == 'wdf':
            if formato_origen == 'iso':
                salida = os.path.join(directorio, '%s.wdf'
                                      % os.path.splitext(os.path.basename(origen))[0])
                return Invocation((toolchain.iso_to_wdf, '-oP', origen, '-d',
                                   salida))
        raise UnsupportedOperation('cannot convert %s to %s'
                                   % (formato_origen or '?', destino_formato))

    raise UnsupportedOperation('unknown job kind: %s' % kind)


def clone_task(source_device, idgame, target_device, priority=Priority.LOW):
    '''Build a 1:1 clone job (source on the left, target on the right).

    The job locks both partitions while it runs and reports the target through
    ``Task.refresh_devices``.  The target must be a WBFS partition and the
    source must be a WBFS partition too; `repository.clone_target()` is the
    pre-check that enforces it (format, duplicate, free space) before the job
    is queued.
    '''
    return Task(JobKind.CLONE, (source_device, idgame, target_device),
                priority=priority)


def rar_add_task(device, archive, handler, priority=Priority.LOW):
    '''Build an "unpack this archive and add its images" job.

    The archive is unpacked by *handler* (``repository.add_archive`` in the
    real app) inside the task queue, so progress/cancel follow the same rules
    as the command jobs.  The job locks the target partition and reports it
    through ``Task.refresh_devices``, because the add may create library rows.
    '''
    if not device:
        raise UnsupportedOperation('a target partition is required')
    if not archive:
        raise UnsupportedOperation('an archive path is required')
    if handler is None:
        raise UnsupportedOperation('a handler is required')
    return Task(JobKind.RAR_ADD, (device, archive), device=device,
                handler=handler, priority=priority)


def clone_all_task(source_device, target_device, handler,
                   priority=Priority.LOW):
    '''Build a "clone every game of the source partition" job.

    Only the target library changes, so the job locks both partitions while it
    runs and reports the target through ``Task.refresh_devices``.  The
    per-game pre-checks, skip and failure summary live in
    `repository.clone_all_target()`/`repository.clone_all()`, which *handler*
    is expected to call.
    '''
    if not source_device or not target_device:
        raise UnsupportedOperation(
            'a source and a target partition are required')
    if source_device == target_device:
        raise UnsupportedOperation(
            'the source and target partitions are the same')
    if handler is None:
        raise UnsupportedOperation('a handler is required')
    return Task(JobKind.CLONE_ALL, (source_device, target_device),
                device=target_device, handler=handler, priority=priority)


def convert_task(origin, target_format, output_dir, overwrite=False,
                 priority=Priority.LOW):
    '''Build an ISO/WBFS/WDF conversion job.

    `repository.convert_target()` is the pre-check for the supported pairs,
    the output path rule, the tool availability and the free space; this
    factory only rejects an unknown target format early.
    '''
    if target_format not in ('iso', 'wbfs', 'wdf'):
        raise UnsupportedOperation(
            'unsupported conversion target: %s' % target_format)
    return Task(JobKind.CONVERT,
                (origin, target_format, output_dir, bool(overwrite)),
                priority=priority)


class CommandRunner:
    '''Run one external command, streaming output and honouring cancel.'''

    def __init__(self, poll_interval=0.1, terminate_timeout=5.0):
        self.poll_interval = poll_interval
        self.terminate_timeout = terminate_timeout

    def run(self, argv, cwd=None, cancel=None, on_line=None, timeout=None,
            shell=False):
        '''Run *argv* and return its result once it exits or is stopped.

        With ``shell=True`` *argv* is a command string handed to the shell;
        otherwise it is an argument list.  A set *cancel* stops the child
        (SIGTERM, then SIGKILL) and returns ``cancelled=True``.  *timeout*
        stops the child and raises ``subprocess.TimeoutExpired``.
        '''
        comando = argv if shell else list(argv)
        if cancel is not None and cancel.is_set():
            return CommandResult(0, (), True)
        try:
            proceso = subprocess.Popen(
                comando, cwd=cwd, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, errors='replace',
                bufsize=1, start_new_session=True, shell=shell)
        except OSError as error:
            etiqueta = comando if shell else comando[0]
            raise CommandError('cannot run %s: %s' % (etiqueta, error)) from error

        lineas = queue.Queue()

        def _read():
            try:
                for linea in proceso.stdout:
                    lineas.put(linea)
            finally:
                lineas.put(None)

        hilo = threading.Thread(target=_read, name='wiithon-reader',
                                daemon=True)
        hilo.start()

        salida = []
        cancelado = False
        expirado = False
        terminado = False
        limite = None if timeout is None else time.monotonic() + timeout
        while True:
            if not terminado and proceso.poll() is None:
                if cancel is not None and cancel.is_set():
                    cancelado = True
                    terminado = True
                    self._terminate(proceso)
                elif limite is not None and time.monotonic() >= limite:
                    expirado = True
                    terminado = True
                    self._terminate(proceso)

            try:
                elemento = lineas.get(timeout=self.poll_interval)
            except queue.Empty:
                if proceso.poll() is None or hilo.is_alive():
                    continue
                break

            if elemento is None:
                break
            limpia = elemento.rstrip('\r\n')
            salida.append(limpia)
            if on_line is not None:
                on_line(limpia)

        codigo = proceso.wait()
        if expirado:
            raise subprocess.TimeoutExpired(comando, timeout)
        return CommandResult(codigo, tuple(salida), cancelado)

    def _terminate(self, proceso):
        '''Ask the whole process group to stop, then insist.'''
        self._signal(proceso, signal.SIGTERM)
        try:
            proceso.wait(timeout=self.terminate_timeout)
        except subprocess.TimeoutExpired:
            self._signal(proceso, signal.SIGKILL)
            proceso.wait()

    @staticmethod
    def _signal(proceso, numero):
        try:
            if hasattr(os, 'killpg'):
                os.killpg(os.getpgid(proceso.pid), numero)
            else:
                proceso.send_signal(numero)
        except (ProcessLookupError, PermissionError, OSError):
            pass


def run_command(command, cwd=None, cancel=None, timeout=None, shell=False,
                on_line=None, poll_interval=0.1, terminate_timeout=5.0):
    '''Run one command with an optional cancellation event.

    Convenience wrapper for callers that do not need a ``TaskManager`` (the
    repository write helpers).  *command* is an argv sequence, or a command
    string when *shell* is true.  Cancellation is cooperative: a set *cancel*
    stops the child and returns ``CommandResult(cancelled=True)``, while
    *timeout* raises ``subprocess.TimeoutExpired``.  ``CommandError`` means the
    child could not be started at all.
    '''
    return CommandRunner(poll_interval, terminate_timeout).run(
        command, cwd=cwd, cancel=cancel, on_line=on_line, timeout=timeout,
        shell=shell)


_STOP = object()


class TaskManager:
    '''Priority queue with per-partition serialisation and cancellation.

    A single scheduler thread moves eligible jobs from the priority list to the
    worker pool; eligibility means the partition lock could be taken.  Workers
    run one command each and always release the lock, so a failed or cancelled
    job never blocks its partition.

    A manager instance is single-use per lifecycle: ``shutdown()`` stops its
    threads, after which ``submit()`` starts a fresh set of threads.
    '''

    def __init__(self, toolchain, locks=None, max_workers=2, runner=None):
        self.toolchain = toolchain
        self.locks = locks if locks is not None else PartitionLocks()
        self.max_workers = max(1, int(max_workers))
        self._runner = runner if runner is not None else CommandRunner()

        self._cond = threading.Condition()
        self._pending = []
        self._ready = queue.Queue()
        self._active = {}
        self._known = {}
        self._listeners = []
        self._sequence = itertools.count()
        self._scheduler = None
        self._workers = []
        self._stopping = False

    # ------------------------------------------------------------- listeners

    def add_listener(self, listener):
        with self._cond:
            self._listeners.append(listener)

    def remove_listener(self, listener):
        with self._cond:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def _emit(self, event):
        with self._cond:
            listeners = tuple(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception:  # noqa: BLE001 - a bad listener must not stop us
                _LOG.exception('task listener failed')

    # ----------------------------------------------------------------- queue

    def submit(self, task):
        with self._cond:
            self._ensure_started()
            task._order = next(self._sequence)
            task.status = TaskStatus.PENDING
            self._known[task.id] = task
            self._pending.append(task)
            self._cond.notify_all()
        self._emit(TaskEvent(TaskEventType.QUEUED, task))
        return task

    def cancel(self, task_id):
        '''Cancel a pending or running job.  Returns False if already done.'''
        with self._cond:
            task = self._known.get(task_id)
            if task is None or task.finish():
                return False
            task.cancel_event.set()
            self._cond.notify_all()
            return True

    def cancel_all(self):
        with self._cond:
            for task in list(self._pending) + list(self._active.values()):
                if not task.finish():
                    task.cancel_event.set()
            self._cond.notify_all()

    @property
    def pending_count(self):
        with self._cond:
            return len(self._pending)

    @property
    def active_count(self):
        with self._cond:
            return len(self._active)

    @property
    def idle(self):
        with self._cond:
            return not self._pending and not self._active

    def wait_for_idle(self, timeout=None):
        limite = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while self._pending or self._active:
                if limite is None:
                    self._cond.wait(0.1)
                    continue
                restante = limite - time.monotonic()
                if restante <= 0:
                    return False
                self._cond.wait(restante)
            return True

    def shutdown(self, timeout=30):
        '''Cancel everything and stop the scheduler and worker threads.'''
        with self._cond:
            if self._scheduler is None:
                return
            self._stopping = True
            for task in self._pending + list(self._active.values()):
                task.cancel_event.set()
            self._cond.notify_all()

        self.wait_for_idle(timeout=timeout)

        for _ in self._workers:
            self._ready.put(_STOP)
        if self._scheduler is not None:
            self._scheduler.join(timeout=timeout)
        for hilo in self._workers:
            hilo.join(timeout=timeout)
        self._scheduler = None
        self._workers = []

    # ------------------------------------------------------------- internals

    def _ensure_started(self):
        if self._scheduler is not None:
            return
        self._stopping = False
        self._scheduler = threading.Thread(target=self._schedule,
                                           name='wiithon-scheduler',
                                           daemon=True)
        self._scheduler.start()
        for indice in range(self.max_workers):
            hilo = threading.Thread(target=self._work,
                                    name='wiithon-worker-%d' % indice,
                                    daemon=True)
            hilo.start()
            self._workers.append(hilo)

    def _schedule(self):
        while True:
            canceladas = []
            with self._cond:
                tarea = self._take_eligible(canceladas)
                if tarea is None and not canceladas:
                    if self._stopping and not self._pending:
                        sin_trabajo = True
                    else:
                        self._cond.wait(0.2)
                        sin_trabajo = False
                else:
                    sin_trabajo = False

            for cancelada in canceladas:
                self._emit(TaskEvent(TaskEventType.CANCELLED, cancelada))
            if canceladas and self.idle:
                self._emit(TaskEvent(TaskEventType.IDLE))

            if sin_trabajo:
                return
            if tarea is not None:
                self._ready.put(tarea)

    def _take_eligible(self, canceladas):
        '''Pick the best pending job whose partitions are all free.

        Every lock of the job is taken (``lock_devices``); a job that would
        need a busy partition is skipped, and the locks it did take are
        released at once, so another job can use them.  Locks are tried
        non-blocking, which makes a clone (source + target) deadlock-free.
        '''
        for tarea in sorted(self._pending,
                            key=lambda t: (t.priority.value, t._order)):
            if tarea.cancel_event.is_set():
                self._pending.remove(tarea)
                # Mark it right away: ``wait_for_idle`` only looks at the
                # counters, so a task leaving the queue must already be final.
                tarea.status = TaskStatus.CANCELLED
                tarea.finished_at = time.time()
                canceladas.append(tarea)
                continue
            if not self._acquire_all(tarea.lock_devices):
                continue
            self._pending.remove(tarea)
            tarea.status = TaskStatus.RUNNING
            tarea.started_at = time.time()
            self._active[tarea.id] = tarea
            return tarea
        return None

    def _acquire_all(self, devices):
        '''Take every lock in *devices*, rolling back on the first busy one.'''
        adquiridos = []
        for device in devices:
            if self.locks.try_acquire(device):
                adquiridos.append(device)
                continue
            for tomado in adquiridos:
                self.locks.release(tomado)
            return False
        return True

    def _work(self):
        while True:
            tarea = self._ready.get()
            if tarea is _STOP:
                return
            try:
                self._execute(tarea)
            finally:
                for device in tarea.lock_devices:
                    self.locks.release(device)
                with self._cond:
                    self._active.pop(tarea.id, None)
                    self._cond.notify_all()
                    ocioso = not self._pending and not self._active
                if ocioso:
                    self._emit(TaskEvent(TaskEventType.IDLE))

    def _execute(self, tarea):
        self._emit(TaskEvent(TaskEventType.STARTED, tarea))

        if tarea.handler is not None:
            self._execute_handler(tarea)
            return

        try:
            invocacion = build_invocation(self.toolchain, tarea.kind,
                                          tarea.args)
            require_tool(invocacion.argv[0])
        except Exception as error:  # noqa: BLE001 - report, do not crash workers
            self._complete(tarea, TaskStatus.FAILED, error=str(error))
            return

        def _on_line(linea):
            progreso = parse_progress(linea)
            if progreso is not None:
                tarea.progress = progreso
                self._emit(TaskEvent(TaskEventType.PROGRESS, tarea,
                                     progress=progreso))

        try:
            resultado = self._runner.run(invocacion.argv, cwd=invocacion.cwd,
                                         cancel=tarea.cancel_event,
                                         on_line=_on_line)
        except Exception as error:  # noqa: BLE001
            self._complete(tarea, TaskStatus.FAILED, error=str(error))
            return

        tarea.returncode = resultado.returncode
        tarea.output.extend(resultado.lines)

        if resultado.cancelled:
            self._complete(tarea, TaskStatus.CANCELLED)
        elif resultado.returncode == 0:
            self._complete(tarea, TaskStatus.DONE)
        else:
            detalle = (resultado.lines[-1] if resultado.lines
                       else 'exit code %s' % resultado.returncode)
            self._complete(tarea, TaskStatus.FAILED, error=detalle)

    def _execute_handler(self, tarea):
        '''Run an in-process job and map its result onto the task states.'''

        def _on_progress(progreso):
            tarea.progress = progreso
            self._emit(TaskEvent(TaskEventType.PROGRESS, tarea,
                                 progress=progreso))

        try:
            resultado = tarea.handler(tarea.cancel_event, _on_progress)
        except Exception as error:  # noqa: BLE001 - report, do not crash workers
            self._complete(tarea, TaskStatus.FAILED, error=str(error))
            return

        tarea.result = resultado
        if tarea.cancel_event.is_set():
            self._complete(tarea, TaskStatus.CANCELLED)
            return
        if resultado is None:
            self._complete(tarea, TaskStatus.DONE)
            return
        estado = getattr(resultado, 'status', '')
        if estado:
            tarea.output.append(str(estado))
        if getattr(resultado, 'ok', False):
            self._complete(tarea, TaskStatus.DONE)
            return
        detalle = (getattr(resultado, 'error', '') or str(estado)
                   or 'job failed')
        self._complete(tarea, TaskStatus.FAILED, error=detalle)

    def _complete(self, tarea, estado, error=''):
        tarea.status = estado
        if error:
            tarea.error = error
        tarea.finished_at = time.time()
        tipo = (TaskEventType.CANCELLED if estado is TaskStatus.CANCELLED
                else TaskEventType.FINISHED)
        self._emit(TaskEvent(tipo, tarea))
