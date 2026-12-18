#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Background task queue for external Wiithon-NG helpers.

This module wraps the command semantics that used to live in
``legacy/core.py`` (``renombrarNOMBRE``/``borrarJuego``/``anadirISO``/
``extraerJuego``/``formatearWBFS`` and friends) and the job/priority model that
used to live in ``legacy/trabajo.py``.  Neither module is imported: ``legacy``
pulls GTK in at import time and ``legacy/trabajo.py`` depends on
``util``/``legacy/wiitdb_xml.py``.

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
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from wiithon_ng.device import PartitionLocks
from wiithon_ng.progress import Progress, parse_progress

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
    '''``HIGH`` jumps ahead of queued ``LOW`` jobs, never of running ones.'''

    HIGH = 0
    LOW = 1


class TaskStatus(str, Enum):
    '''Lifecycle of one job, from the queue to its final state.'''

    PENDING = 'pending'
    RUNNING = 'running'
    DONE = 'done'
    FAILED = 'failed'
    CANCELLED = 'cancelled'


class TaskEventType(str, Enum):
    '''Kind of state change carried by a `TaskEvent`.'''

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


def tool_available(path: str) -> bool:
    '''True when *path* names an executable helper.

    Bundled helpers are absolute paths inside the checkout/installation, but a
    bare command name is looked up on ``PATH`` so an out-of-tree build works.
    '''
    if not path:
        return False
    if os.sep in path or (os.altsep and os.altsep in path):
        return os.path.isfile(path) and os.access(path, os.X_OK)
    return shutil.which(path) is not None


def require_tool(path: str, label: Optional[str] = None) -> str:
    '''Return *path* if the helper can run, else raise `ToolUnavailable`.

    The message names the missing helper and how to build it: the bundled C
    tools are not part of a plain checkout, so a forgotten ``make compile``
    must be reported as such instead of as a generic spawn failure.
    '''
    if tool_available(path):
        return path
    name = label or os.path.basename(path) or str(path)
    raise ToolUnavailable(
        '%s is not available at %s; build the bundled tools with make compile'
        % (name, path or '<unset>'))


@dataclass(frozen=True)
class Toolchain:
    '''Paths of the bundled helpers, injected so tests need no binary build.'''

    wbfs_app: str
    wbfs_file: str
    wwt: str
    wdf_to_iso: str
    iso_to_wdf: str

    @classmethod
    def from_config(cls) -> 'Toolchain':
        '''Read the helper paths from ``config`` (GTK-free, lazily).'''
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

    argv: Tuple[str, ...]
    cwd: Optional[str] = None


@dataclass(frozen=True)
class CommandResult:
    '''Exit code, captured output lines and whether a cancel stopped it.'''

    returncode: int
    lines: Tuple[str, ...]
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
    args: Tuple[str, ...] = ()
    device: str = ''
    priority: Priority = Priority.LOW
    id: int = field(default_factory=lambda: next(_IDS))
    status: TaskStatus = TaskStatus.PENDING
    returncode: Optional[int] = None
    output: List[str] = field(default_factory=list)
    error: str = ''
    progress: Optional[Progress] = None
    extra_devices: Tuple[str, ...] = ()
    cancel_event: threading.Event = field(default_factory=threading.Event,
                                          repr=False)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    # Optional in-process worker: ``handler(cancel_event, on_progress)`` returns
    # an object with an ``ok`` flag (a `covers.CoverResult`, for instance) or
    # ``None``.  Used by JobKind.COVER so it shares the queue's cancellation,
    # progress and failure reporting with the command jobs.
    handler: Optional[Callable[..., Any]] = field(
        default=None, repr=False, compare=False)
    # Result returned by an in-process handler, kept so the UI can summarise
    # how many images/games were added, skipped or failed.
    result: Optional[Any] = field(default=None, repr=False, compare=False)
    _order: int = field(default=0, repr=False)

    def __post_init__(self) -> None:
        self.kind = JobKind(self.kind)
        self.args = tuple(self.args)
        self.extra_devices = tuple(self.extra_devices)
        if not self.device:
            index = _DEVICE_ARG.get(self.kind)
            if index is not None and len(self.args) > index:
                self.device = str(self.args[index])
        if self.kind in (JobKind.CLONE, JobKind.CLONE_ALL) \
                and len(self.args) >= 1:
            source = str(self.args[0])
            if source and source not in self.extra_devices:
                self.extra_devices = (source,) + self.extra_devices

    @property
    def lock_devices(self) -> Tuple[str, ...]:
        '''Every partition this job must hold, without repetitions.'''
        seen = []
        for device in (self.device,) + tuple(self.extra_devices):
            if device and device not in seen:
                seen.append(device)
        return tuple(seen)

    @property
    def refresh_devices(self) -> Tuple[str, ...]:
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

    def cancel(self) -> None:
        '''Ask the running helper to stop at its next poll.'''
        self.cancel_event.set()

    @property
    def cancelled(self) -> bool:
        '''True once cancellation has been requested for this task.'''
        return self.cancel_event.is_set()

    def finish(self) -> bool:
        '''True when the task already reached a final state.'''
        return self.status in (TaskStatus.DONE, TaskStatus.FAILED,
                               TaskStatus.CANCELLED)


@dataclass(frozen=True)
class TaskEvent:
    '''One state change, delivered to every registered listener.'''

    type: TaskEventType
    task: Optional[Task] = None
    progress: Optional[Progress] = None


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


def _extension(path: str) -> str:
    '''Lower-case extension of *path* without the dot, or ``''``.'''
    name = os.path.basename(path)
    if '.' not in name:
        return ''
    return name.rsplit('.', 1)[1].lower()


def _require(condition: bool, message: str) -> None:
    '''Raise `UnsupportedOperation` when *condition* is false.'''
    if not condition:
        raise UnsupportedOperation(message)


def build_invocation(toolchain: Toolchain, kind: JobKind,
                     args: Sequence[str]) -> Invocation:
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

    if kind in _HANDLER_KINDS:
        raise UnsupportedOperation(
            '%s jobs need an in-process handler, not a command' % kind.value)

    builder = _INVOCATION_BUILDERS.get(kind)
    if builder is None:
        raise UnsupportedOperation('unknown job kind: %s' % kind)
    return builder(toolchain, args)


def _list_invocation(toolchain: Toolchain, args: Sequence[str]) -> Invocation:
    '''``wiithon_wrapper -p <device> ls``.'''
    device, = args
    return Invocation((toolchain.wbfs_app, '-p', device, 'ls'))


def _df_invocation(toolchain: Toolchain, args: Sequence[str]) -> Invocation:
    '''``wiithon_wrapper -p <device> df``.'''
    device, = args
    return Invocation((toolchain.wbfs_app, '-p', device, 'df'))


def _rename_title_invocation(toolchain: Toolchain,
                             args: Sequence[str]) -> Invocation:
    '''``wiithon_wrapper -p <device> rename <idgame> <title>``.'''
    device, idgame, title = args
    return Invocation((toolchain.wbfs_app, '-p', device, 'rename',
                       idgame, title))


def _rename_idgame_invocation(toolchain: Toolchain,
                              args: Sequence[str]) -> Invocation:
    '''``wiithon_wrapper -p <device> rename_idgame <idgame> <new id>``.'''
    device, idgame, new_idgame = args
    return Invocation((toolchain.wbfs_app, '-p', device, 'rename_idgame',
                       idgame, new_idgame))


def _delete_invocation(toolchain: Toolchain,
                       args: Sequence[str]) -> Invocation:
    '''``wiithon_wrapper -p <device> rm <idgame>``.'''
    device, idgame = args
    return Invocation((toolchain.wbfs_app, '-p', device, 'rm', idgame))


def _format_invocation(toolchain: Toolchain,
                       args: Sequence[str]) -> Invocation:
    '''``wiithon_wrapper -p <device> formatear`` (fat32 partitions only).'''
    device, partition_kind = args
    _require(partition_kind == 'fat32',
             'formatting is only implemented for fat32 partitions')
    return Invocation((toolchain.wbfs_app, '-p', device, 'formatear'))


def _add_invocation(toolchain: Toolchain, args: Sequence[str]) -> Invocation:
    '''Add one ISO, WBFS or WDF image, choosing the helper by extension.'''
    device, path = args
    image_format = _extension(path)
    _require(os.path.isfile(path), 'ISO/WBFS/WDF file does not exist: %s'
             % path)
    if image_format == 'iso':
        return Invocation((toolchain.wbfs_app, '-p', device, 'add', path))
    if image_format == 'wbfs':
        return Invocation((toolchain.wbfs_file, '-f', device, 'add_wbfs',
                           path))
    if image_format == 'wdf':
        return Invocation((toolchain.wwt, '-qP', 'ADD', '-p', device, path))
    raise UnsupportedOperation('unsupported file format: %s' % path)


def _extract_invocation(toolchain: Toolchain,
                        args: Sequence[str]) -> Invocation:
    '''Extract one game, running inside the requested destination folder.'''
    device, idgame, image_format, destination, output_format = args
    directory = destination or None
    if image_format == 'iso':
        return Invocation((toolchain.wbfs_app, '-p', device, 'extract',
                           idgame), cwd=directory)
    if image_format == 'wbfs':
        return Invocation((toolchain.wbfs_file, device, 'extract_wbfs',
                           idgame, '.', output_format), cwd=directory)
    if image_format == 'wdf':
        return Invocation((toolchain.wwt, 'EXTRACT', '-qP', '-p', device,
                           '-oW', idgame), cwd=directory)
    raise UnsupportedOperation('unsupported extraction format: %s'
                               % image_format)


def _clone_invocation(toolchain: Toolchain, args: Sequence[str]) -> Invocation:
    '''Clone one game from the source partition into the target one.'''
    source, idgame, target = args
    return Invocation((toolchain.wbfs_app, '-p', source, 'clonar', idgame,
                       target))


def _convert_invocation(toolchain: Toolchain,
                        args: Sequence[str]) -> Invocation:
    '''Convert one image between ISO, WBFS and WDF.'''
    origin, target_format, directory = args[:3]
    overwrite = bool(args[3]) if len(args) > 3 else False
    source_format = _extension(origin)
    stem = os.path.splitext(os.path.basename(origin))[0]

    if target_format == 'iso' and source_format == 'wbfs':
        extra = ('-w',) if overwrite else ()
        return Invocation((toolchain.wbfs_file,) + extra
                          + (origin, 'convert', directory))
    if target_format == 'iso' and source_format == 'wdf':
        output = os.path.join(directory, '%s.iso' % stem)
        return Invocation((toolchain.wdf_to_iso, '-oP', origin, '-d', output))
    if target_format == 'wbfs' and source_format == 'iso':
        return Invocation((toolchain.wbfs_file, origin, 'convert', directory))
    if target_format == 'wdf' and source_format == 'iso':
        output = os.path.join(directory, '%s.wdf' % stem)
        return Invocation((toolchain.iso_to_wdf, '-oP', origin, '-d', output))
    raise UnsupportedOperation('cannot convert %s to %s'
                               % (source_format or '?', target_format))


# Kinds that run an in-process handler instead of an external command.
_HANDLER_KINDS = (JobKind.COVER, JobKind.RAR_ADD, JobKind.CLONE_ALL)

# One argv builder per command kind; `build_invocation` dispatches through it.
_INVOCATION_BUILDERS: Dict[JobKind, Callable[[Toolchain, Sequence[str]],
                                             Invocation]] = {
    JobKind.LIST: _list_invocation,
    JobKind.DF: _df_invocation,
    JobKind.RENAME_TITLE: _rename_title_invocation,
    JobKind.RENAME_IDGAME: _rename_idgame_invocation,
    JobKind.DELETE: _delete_invocation,
    JobKind.FORMAT: _format_invocation,
    JobKind.ADD: _add_invocation,
    JobKind.EXTRACT: _extract_invocation,
    JobKind.CLONE: _clone_invocation,
    JobKind.CONVERT: _convert_invocation,
}


def clone_task(source_device: str, idgame: str, target_device: str,
               priority: Priority = Priority.LOW) -> Task:
    '''Build a 1:1 clone job (source on the left, target on the right).

    The job locks both partitions while it runs and reports the target through
    ``Task.refresh_devices``.  The target must be a WBFS partition and the
    source must be a WBFS partition too; `repository.clone_target()` is the
    pre-check that enforces it (format, duplicate, free space) before the job
    is queued.
    '''
    return Task(JobKind.CLONE, (source_device, idgame, target_device),
                priority=priority)


def rar_add_task(device: str, archive: str,
                 handler: Callable[..., Any],
                 priority: Priority = Priority.LOW) -> Task:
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


def clone_all_task(source_device: str, target_device: str,
                   handler: Callable[..., Any],
                   priority: Priority = Priority.LOW) -> Task:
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


def convert_task(origin: str, target_format: str, output_dir: str,
                 overwrite: bool = False,
                 priority: Priority = Priority.LOW) -> Task:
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

    def __init__(self, poll_interval: float = 0.1,
                 terminate_timeout: float = 5.0) -> None:
        self.poll_interval = poll_interval
        self.terminate_timeout = terminate_timeout

    def run(self, argv: Sequence[str], cwd: Optional[str] = None,
            cancel: Optional[threading.Event] = None,
            on_line: Optional[Callable[[str], None]] = None,
            timeout: Optional[float] = None,
            shell: bool = False) -> CommandResult:
        '''Run *argv* and return its result once it exits or is stopped.

        With ``shell=True`` *argv* is a command string handed to the shell;
        otherwise it is an argument list.  A set *cancel* stops the child
        (SIGTERM, then SIGKILL) and returns ``cancelled=True``.  *timeout*
        stops the child and raises ``subprocess.TimeoutExpired``.
        '''
        command = argv if shell else list(argv)
        if cancel is not None and cancel.is_set():
            return CommandResult(0, (), True)
        process = self._spawn(command, cwd, shell)
        deadline = None if timeout is None else time.monotonic() + timeout

        output, cancelled, expired = self._consume(
            process, cancel=cancel, on_line=on_line, deadline=deadline)

        returncode = process.wait()
        if expired:
            raise subprocess.TimeoutExpired(command, timeout)
        return CommandResult(returncode, tuple(output), cancelled)

    def _spawn(self, command, cwd: Optional[str],
               shell: bool) -> subprocess.Popen:
        '''Start *command*, or raise `CommandError` when it cannot spawn.'''
        try:
            return subprocess.Popen(
                command, cwd=cwd, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, errors='replace',
                bufsize=1, start_new_session=True, shell=shell)
        except OSError as error:
            label = command if shell else command[0]
            raise CommandError('cannot run %s: %s' % (label, error)) from error

    def _consume(self, process: subprocess.Popen,
                 cancel: Optional[threading.Event] = None,
                 on_line: Optional[Callable[[str], None]] = None,
                 deadline: Optional[float] = None
                 ) -> Tuple[List[str], bool, bool]:
        '''Read the child output until it exits, is cancelled or times out.

        Returns ``(lines, cancelled, expired)``; the caller reaps the child so
        the exit code is still available after a stop.
        '''
        lines = queue.Queue()
        reader = self._start_reader(process, lines)
        output = []
        cancelled = False
        expired = False
        stopped = False
        while True:
            if not stopped and process.poll() is None:
                if cancel is not None and cancel.is_set():
                    cancelled = True
                    stopped = True
                    self._terminate(process)
                elif deadline is not None and time.monotonic() >= deadline:
                    expired = True
                    stopped = True
                    self._terminate(process)

            try:
                item = lines.get(timeout=self.poll_interval)
            except queue.Empty:
                if process.poll() is None or reader.is_alive():
                    continue
                break

            if item is None:
                break
            line = item.rstrip('\r\n')
            output.append(line)
            if on_line is not None:
                on_line(line)
        return output, cancelled, expired

    @staticmethod
    def _start_reader(process: subprocess.Popen,
                      lines: 'queue.Queue') -> threading.Thread:
        '''Copy the child output to *lines*, ending with one ``None``.'''
        def _read() -> None:
            try:
                for line in process.stdout:
                    lines.put(line)
            finally:
                lines.put(None)

        thread = threading.Thread(target=_read, name='wiithon-ng-reader',
                                  daemon=True)
        thread.start()
        return thread

    def _terminate(self, process: subprocess.Popen) -> None:
        '''Ask the whole process group to stop, then insist.'''
        self._signal(process, signal.SIGTERM)
        try:
            process.wait(timeout=self.terminate_timeout)
        except subprocess.TimeoutExpired:
            self._signal(process, signal.SIGKILL)
            process.wait()

    @staticmethod
    def _signal(process: subprocess.Popen, signum: int) -> None:
        '''Send *signum* to the child process group when possible.'''
        try:
            if hasattr(os, 'killpg'):
                os.killpg(os.getpgid(process.pid), signum)
            else:
                process.send_signal(signum)
        except (ProcessLookupError, PermissionError, OSError):
            pass


def run_command(command: Sequence[str], cwd: Optional[str] = None,
                cancel: Optional[threading.Event] = None,
                timeout: Optional[float] = None, shell: bool = False,
                on_line: Optional[Callable[[str], None]] = None,
                poll_interval: float = 0.1,
                terminate_timeout: float = 5.0) -> CommandResult:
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

    def __init__(self, toolchain: Toolchain,
                 locks: Optional[PartitionLocks] = None,
                 max_workers: int = 2,
                 runner: Optional[CommandRunner] = None) -> None:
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

    def add_listener(self, listener: Callable[['TaskEvent'], None]) -> None:
        '''Register *listener*, called once per emitted `TaskEvent`.'''
        with self._cond:
            self._listeners.append(listener)

    def remove_listener(self, listener: Callable[['TaskEvent'], None]) -> None:
        '''Unregister *listener* if it was registered.'''
        with self._cond:
            if listener in self._listeners:
                self._listeners.remove(listener)

    def _emit(self, event: TaskEvent) -> None:
        '''Deliver *event* to every listener, isolating listener failures.'''
        with self._cond:
            listeners = tuple(self._listeners)
        for listener in listeners:
            try:
                listener(event)
            except Exception:  # noqa: BLE001 - a bad listener must not stop us
                _LOG.exception('task listener failed')

    # ----------------------------------------------------------------- queue

    def submit(self, task: Task) -> Task:
        '''Queue *task* and return it; starts the threads on first use.'''
        with self._cond:
            self._ensure_started()
            task._order = next(self._sequence)
            task.status = TaskStatus.PENDING
            self._known[task.id] = task
            self._pending.append(task)
            self._cond.notify_all()
        self._emit(TaskEvent(TaskEventType.QUEUED, task))
        return task

    def cancel(self, task_id: int) -> bool:
        '''Cancel a pending or running job.  Returns False if already done.'''
        with self._cond:
            task = self._known.get(task_id)
            if task is None or task.finish():
                return False
            task.cancel_event.set()
            self._cond.notify_all()
            return True

    def cancel_all(self) -> None:
        '''Request cancellation of every pending and running job.'''
        with self._cond:
            for task in list(self._pending) + list(self._active.values()):
                if not task.finish():
                    task.cancel_event.set()
            self._cond.notify_all()

    @property
    def pending_count(self) -> int:
        '''Jobs waiting for a worker.'''
        with self._cond:
            return len(self._pending)

    @property
    def active_count(self) -> int:
        '''Jobs currently held by a worker.'''
        with self._cond:
            return len(self._active)

    @property
    def idle(self) -> bool:
        '''True when nothing is pending and nothing is running.'''
        with self._cond:
            return not self._pending and not self._active

    def wait_for_idle(self, timeout: Optional[float] = None) -> bool:
        '''Wait until the queue drains; False when *timeout* expires first.'''
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while self._pending or self._active:
                if deadline is None:
                    self._cond.wait(0.1)
                    continue
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._cond.wait(remaining)
            return True

    def shutdown(self, timeout: float = 30) -> None:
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
        for thread in self._workers:
            thread.join(timeout=timeout)
        self._scheduler = None
        self._workers = []

    # ------------------------------------------------------------- internals

    def _ensure_started(self) -> None:
        '''Start the scheduler and worker threads once.'''
        if self._scheduler is not None:
            return
        self._stopping = False
        self._scheduler = threading.Thread(target=self._schedule,
                                           name='wiithon-ng-scheduler',
                                           daemon=True)
        self._scheduler.start()
        for index in range(self.max_workers):
            thread = threading.Thread(target=self._work,
                                      name='wiithon-ng-worker-%d' % index,
                                      daemon=True)
            thread.start()
            self._workers.append(thread)

    def _schedule(self) -> None:
        '''Move eligible jobs to the workers until shutdown is requested.'''
        while True:
            cancelled = []
            with self._cond:
                task = self._take_eligible(cancelled)
                stopping = (task is None and not cancelled
                            and self._stopping and not self._pending)
                if task is None and not cancelled and not stopping:
                    self._cond.wait(0.2)

            for stale in cancelled:
                self._emit(TaskEvent(TaskEventType.CANCELLED, stale))
            if cancelled and self.idle:
                self._emit(TaskEvent(TaskEventType.IDLE))

            if stopping:
                return
            if task is not None:
                self._ready.put(task)

    def _take_eligible(self, cancelled: List[Task]) -> Optional[Task]:
        '''Pick the best pending job whose partitions are all free.

        Every lock of the job is taken (``lock_devices``); a job that would
        need a busy partition is skipped, and the locks it did take are
        released at once, so another job can use them.  Locks are tried
        non-blocking, which makes a clone (source + target) deadlock-free.

        Jobs cancelled while pending are moved to *cancelled* and marked as
        final before they leave the queue.
        '''
        for task in sorted(self._pending,
                           key=lambda item: (item.priority.value,
                                             item._order)):
            if task.cancel_event.is_set():
                self._pending.remove(task)
                # Mark it right away: ``wait_for_idle`` only looks at the
                # counters, so a task leaving the queue must already be final.
                task.status = TaskStatus.CANCELLED
                task.finished_at = time.time()
                cancelled.append(task)
                continue
            if not self._acquire_all(task.lock_devices):
                continue
            self._pending.remove(task)
            task.status = TaskStatus.RUNNING
            task.started_at = time.time()
            self._active[task.id] = task
            return task
        return None

    def _acquire_all(self, devices: Tuple[str, ...]) -> bool:
        '''Take every lock in *devices*, rolling back on the first busy one.'''
        acquired = []
        for device in devices:
            if self.locks.try_acquire(device):
                acquired.append(device)
                continue
            for held in acquired:
                self.locks.release(held)
            return False
        return True

    def _work(self) -> None:
        '''Run jobs from the ready queue until the stop sentinel arrives.'''
        while True:
            task = self._ready.get()
            if task is _STOP:
                return
            try:
                self._execute(task)
            finally:
                for device in task.lock_devices:
                    self.locks.release(device)
                with self._cond:
                    self._active.pop(task.id, None)
                    self._cond.notify_all()
                    idle = not self._pending and not self._active
                if idle:
                    self._emit(TaskEvent(TaskEventType.IDLE))

    def _execute(self, task: Task) -> None:
        '''Run one command job and map its result onto the task states.'''
        self._emit(TaskEvent(TaskEventType.STARTED, task))

        if task.handler is not None:
            self._execute_handler(task)
            return

        try:
            invocation = build_invocation(self.toolchain, task.kind,
                                          task.args)
            require_tool(invocation.argv[0])
        except Exception as error:  # noqa: BLE001 - report, do not crash workers
            self._complete(task, TaskStatus.FAILED, error=str(error))
            return

        def _on_line(line: str) -> None:
            progress = parse_progress(line)
            if progress is not None:
                self._report_progress(task, progress)

        try:
            result = self._runner.run(invocation.argv, cwd=invocation.cwd,
                                      cancel=task.cancel_event,
                                      on_line=_on_line)
        except Exception as error:  # noqa: BLE001
            self._complete(task, TaskStatus.FAILED, error=str(error))
            return

        self._finish_command(task, result)

    def _finish_command(self, task: Task, result: CommandResult) -> None:
        '''Record a finished command result on *task*.'''
        task.returncode = result.returncode
        task.output.extend(result.lines)

        if result.cancelled:
            self._complete(task, TaskStatus.CANCELLED)
        elif result.returncode == 0:
            self._complete(task, TaskStatus.DONE)
        else:
            detail = (result.lines[-1] if result.lines
                      else 'exit code %s' % result.returncode)
            self._complete(task, TaskStatus.FAILED, error=detail)

    def _execute_handler(self, task: Task) -> None:
        '''Run an in-process job and map its result onto the task states.'''

        def _on_progress(progress: Progress) -> None:
            self._report_progress(task, progress)

        try:
            result = task.handler(task.cancel_event, _on_progress)
        except Exception as error:  # noqa: BLE001 - report, do not crash workers
            self._complete(task, TaskStatus.FAILED, error=str(error))
            return

        self._finish_handler(task, result)

    def _finish_handler(self, task: Task, result: Any) -> None:
        '''Record a finished in-process result on *task*.'''
        task.result = result
        if task.cancel_event.is_set():
            self._complete(task, TaskStatus.CANCELLED)
            return
        if result is None:
            self._complete(task, TaskStatus.DONE)
            return
        state = getattr(result, 'status', '')
        if state:
            task.output.append(str(state))
        if getattr(result, 'ok', False):
            self._complete(task, TaskStatus.DONE)
            return
        detail = (getattr(result, 'error', '') or str(state)
                  or 'job failed')
        self._complete(task, TaskStatus.FAILED, error=detail)

    def _report_progress(self, task: Task, progress: Progress) -> None:
        '''Store *progress* on *task* and notify the listeners.'''
        task.progress = progress
        self._emit(TaskEvent(TaskEventType.PROGRESS, task,
                             progress=progress))

    def _complete(self, task: Task, status: TaskStatus,
                  error: str = '') -> None:
        '''Mark *task* final with *status* and emit the matching event.'''
        task.status = status
        if error:
            task.error = error
        task.finished_at = time.time()
        event_type = (TaskEventType.CANCELLED if status is TaskStatus.CANCELLED
                      else TaskEventType.FINISHED)
        self._emit(TaskEvent(event_type, task))
