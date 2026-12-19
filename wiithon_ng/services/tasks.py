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
import tempfile
import threading
import time
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from wiithon_ng.services import toolchain
from wiithon_ng.services.device import PartitionLocks, shared_locks
from wiithon_ng.services.progress import Progress, parse_progress
from wiithon_ng.services.toolchain import Toolchain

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
    '''A required external tool is missing or not executable on this machine.'''


def tool_available(path: str) -> bool:
    '''True when *path* names an executable tool.

    System tools are usually bare names resolved on ``PATH``; tests use
    absolute paths.
    '''
    return toolchain.tool_available(path)


def require_tool(path: str, label: Optional[str] = None,
                 tool: str = '') -> str:
    '''Return *path* if the tool can run, else raise `ToolUnavailable`.

    The message names the missing command and the package that ships it on the
    detected distribution, so a missing ``wit``/``libarchive`` is reported
    instead of a generic spawn failure.  *tool* selects the package hint when
    the executable name is not the canonical one.
    '''
    if tool_available(path):
        return path
    nombre = tool or label or os.path.basename(path) or str(path)
    if nombre in toolchain.TOOLSPECS:
        detalle = 'install %s' % toolchain.install_hint(nombre)
    else:
        detalle = 'check the installation of %s' % nombre
    raise ToolUnavailable(
        '%s is not available at %s; %s'
        % (nombre, path or '<unset>', detalle))


@dataclass(frozen=True)
class Invocation:
    '''One fully built command, its working directory and its tool name.

    *tool* is the canonical tool (``wwt``/``wit``/``bsdtar``) so a missing
    executable is reported with its package name even when the resolved path
    is a wrapper script.
    '''

    argv: Tuple[str, ...]
    cwd: Optional[str] = None
    tool: str = ''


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
    # Monotonic timestamp of the last PROGRESS event actually emitted, used to
    # coalesce high-frequency helper output into at most 10 events per second.
    _progress_emitted_at: Optional[float] = field(
        default=None, repr=False, compare=False)
    # Last progress object delivered to the listeners, so a stage/index change
    # or a percentage reset is never throttled away.
    _progress_sent: Optional[Any] = field(
        default=None, repr=False, compare=False)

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


def build_invocations(toolchain: Toolchain, kind: JobKind,
                      args: Sequence[str],
                      temp_dir: Optional[str] = None) -> Tuple[Invocation, ...]:
    '''Translate a job into the commands that replace the old C helper.

    Argument layout per kind:

    ``LIST``/``DF``            ``(device,)``
    ``RENAME_TITLE``           ``(device, idgame, new_title)``
    ``RENAME_IDGAME``          ``(device, idgame, new_idgame)``
    ``DELETE``                 ``(device, idgame)``
    ``FORMAT``                 ``(device, partition_kind, force)``
    ``ADD``                    ``(device, path)``
    ``EXTRACT``                ``(device, idgame, formato, destination, out_fmt
                               [, relative_name])``
    ``CLONE``                  ``(source_device, idgame, target_device)``
    ``CONVERT``                ``(origin, target_format, output_dir
                               [, overwrite[, output_path]])``

    ``CLONE`` is the only kind that needs more than one command (wwt has no
    partition-to-partition copy: the disc is extracted to a WDF inside
    *temp_dir* and added to the target), which is why *temp_dir* is required
    for it.  ``COVER``, ``RAR_ADD`` and ``CLONE_ALL`` run an in-process
    handler instead; building commands for them is a programming error.
    '''
    kind = JobKind(kind)

    if kind in _HANDLER_KINDS:
        raise UnsupportedOperation(
            '%s jobs need an in-process handler, not a command' % kind.value)

    builder = _INVOCATION_BUILDERS.get(kind)
    if builder is None:
        raise UnsupportedOperation('unknown job kind: %s' % kind)
    return builder(toolchain, tuple(args), temp_dir)


def build_invocation(toolchain: Toolchain, kind: JobKind,
                     args: Sequence[str],
                     temp_dir: Optional[str] = None) -> Invocation:
    '''First command of a job; use `build_invocations` for the full plan.

    Kept for callers that build a single command (add/delete/rename/list); a
    clone plan raises `UnsupportedOperation` unless *temp_dir* is given.
    '''
    return build_invocations(toolchain, kind, args, temp_dir=temp_dir)[0]


def _list_invocation(toolchain: Toolchain, args: Sequence[str],
                     temp_dir: Optional[str] = None) -> Tuple[Invocation, ...]:
    '''``wwt -p <device> -H -l ls``.'''
    device, = args
    return (Invocation(toolchain.list_command(device), tool='wwt'),)


def _df_invocation(toolchain: Toolchain, args: Sequence[str],
                   temp_dir: Optional[str] = None) -> Tuple[Invocation, ...]:
    '''``wwt -p <device> -H df``.'''
    device, = args
    return (Invocation(toolchain.space_command(device), tool='wwt'),)


def _rename_title_invocation(toolchain: Toolchain, args: Sequence[str],
                             temp_dir: Optional[str] = None
                             ) -> Tuple[Invocation, ...]:
    '''``wwt -p <device> settitle <ID6>=<title>``.'''
    device, idgame, title = args
    return (Invocation(
        toolchain.set_title_command(device, idgame, title), tool='wwt'),)


def _rename_idgame_invocation(toolchain: Toolchain, args: Sequence[str],
                              temp_dir: Optional[str] = None
                              ) -> Tuple[Invocation, ...]:
    '''``wwt -p <device> rename <OLD>=<NEW>``.'''
    device, idgame, new_idgame = args
    return (Invocation(
        toolchain.rename_id_command(device, idgame, new_idgame),
        tool='wwt'),)


def _delete_invocation(toolchain: Toolchain, args: Sequence[str],
                       temp_dir: Optional[str] = None
                       ) -> Tuple[Invocation, ...]:
    '''``wwt -p <device> rm <ID6>``.'''
    device, idgame = args
    return (Invocation(toolchain.remove_command(device, idgame),
                       tool='wwt'),)


def _format_invocation(toolchain: Toolchain, args: Sequence[str],
                       temp_dir: Optional[str] = None
                       ) -> Tuple[Invocation, ...]:
    '''``wwt format <device> --force``: FAT32 partition erased as WBFS.

    The job is only built with an explicit ``force`` argument: the queue must
    never format a drive because the caller forgot to confirm it.
    '''
    device, partition_kind = args[:2]
    force = args[2] if len(args) > 2 else False
    _require(partition_kind == 'fat32',
             'formatting is only implemented for fat32 partitions')
    _require(bool(force),
             'formatting requires explicit confirmation (force)')
    return (Invocation(
        toolchain.format_command(device, force=True), tool='wwt'),)


def _add_invocation(toolchain: Toolchain, args: Sequence[str],
                    temp_dir: Optional[str] = None
                    ) -> Tuple[Invocation, ...]:
    '''``wwt -p <device> add <image>`` for ISO, WBFS and WDF sources.

    wwt reads all three formats itself, so the old per-format helper choice
    (wrapper/wbfs_file/wwt) is gone.  Only a WBFS *partition* can be a target:
    a FAT32 ``wbfs/`` library is written by the Python side through
    ``wit copy`` (``repository._fat32_convert``).
    '''
    device, path = args
    image_format = _extension(path)
    _require(os.path.isfile(path), 'ISO/WBFS/WDF file does not exist: %s'
             % path)
    _require(image_format in ('iso', 'wbfs', 'wdf'),
             'unsupported file format: %s' % path)
    return (Invocation(toolchain.add_command(device, path), tool='wwt'),)


def _extract_invocation(toolchain: Toolchain, args: Sequence[str],
                        temp_dir: Optional[str] = None
                        ) -> Tuple[Invocation, ...]:
    '''``wwt -p <device> extract --iso|--wbfs|--wdf -D <dir> ID6=<name>``.

    The output name is passed explicitly so the file the repository predicted
    is the file wwt writes; without it wwt would name the file after the
    on-disc title, which is not what the UI showed.
    '''
    device, idgame, image_format, destination, _output_format = args[:5]
    relative = str(args[5]) if len(args) > 5 else ''
    if not relative:
        relative = '%s.%s' % (idgame, image_format)
    directory = os.path.abspath(destination or '.')
    return (Invocation(
        toolchain.extract_command(device, idgame, relative, image_format,
                                  directory),
        tool='wwt'),)


def _clone_invocation(toolchain: Toolchain, args: Sequence[str],
                      temp_dir: Optional[str] = None
                      ) -> Tuple[Invocation, ...]:
    '''Clone one game: extract it to a WDF, then add it to the target.'''
    source, idgame, target = args
    _require(bool(temp_dir),
             'cloning needs a temporary folder for the intermediate WDF')
    extraer, anadir = toolchain.clone_commands(source, idgame, target,
                                               temp_dir)
    return (Invocation(extraer, tool='wwt'), Invocation(anadir, tool='wwt'))


def _convert_invocation(toolchain: Toolchain, args: Sequence[str],
                        temp_dir: Optional[str] = None
                        ) -> Tuple[Invocation, ...]:
    '''Convert one image between ISO, WBFS and WDF with ``wit copy``.'''
    origin, target_format, directory = args[:3]
    overwrite = bool(args[3]) if len(args) > 3 else False
    output = str(args[4]) if len(args) > 4 else ''
    source_format = _extension(origin)
    stem = os.path.splitext(os.path.basename(origin))[0]

    if (source_format, target_format) not in _CONVERT_PAIRS:
        raise UnsupportedOperation('cannot convert %s to %s'
                                   % (source_format or '?', target_format))
    if not output:
        output = os.path.join(os.path.abspath(directory or '.'),
                              '%s.%s' % (stem, target_format))
    return (Invocation(
        toolchain.wit_copy_command(origin, output, overwrite=overwrite),
        tool='wit'),)


# Pairs ``wit copy`` performs for Wiithon-NG; the repository advertises the
# same list, so a task can never ask for an untested combination.
_CONVERT_PAIRS = frozenset((('iso', 'wbfs'), ('wbfs', 'iso'),
                            ('iso', 'wdf'), ('wdf', 'iso')))

# Kinds that run an in-process handler instead of an external command.
_HANDLER_KINDS = (JobKind.COVER, JobKind.RAR_ADD, JobKind.CLONE_ALL)

# One argv builder per command kind; `build_invocations` dispatches through it.
_INVOCATION_BUILDERS: Dict[JobKind, Callable[[Toolchain, Sequence[str],
                                              Optional[str]],
                                             Tuple[Invocation, ...]]] = {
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

# Minimum seconds between two PROGRESS events of one task; the final 100 % is
# always delivered by `TaskManager._complete`.
_PROGRESS_INTERVAL = 0.1

# Worker slots used when cross-device parallelism is requested.  The default
# stays at one worker until the two-drive acceptance (HW-70) passes.
PARALLEL_DEVICE_WORKERS = 4

_MIB = 1024.0 * 1024.0


def _task_duration(task: 'Task') -> float:
    '''Wall-clock seconds between the start and the final state of *task*.'''
    if task.started_at is None or task.finished_at is None:
        return 0.0
    return max(0.0, task.finished_at - task.started_at)


def _log_task_final(task: 'Task', status: 'TaskStatus') -> None:
    '''Log one summary line with duration, exit code and optional throughput.

    Byte counters come from `Progress` objects that carry them (the chunked
    FAT32 copies); command-line helpers only print percentages, so those jobs
    log no throughput instead of inventing one.
    '''
    duracion = _task_duration(task)
    campos = ['duration=%.3fs' % duracion, 'exit=%s' % task.returncode]
    progreso = task.progress
    if progreso is not None and getattr(progreso, 'bytes_done', None) is not None:
        campos.append('bytes=%d' % progreso.bytes_done)
        total = getattr(progreso, 'bytes_total', None)
        if total:
            campos.append('total=%d' % total)
        if duracion > 0:
            campos.append('throughput=%.1fMiB/s' % (
                progreso.bytes_done / _MIB / duracion))
    verbo = ('cancelled' if status is TaskStatus.CANCELLED
             else 'finished')
    _LOG.info('task %s id=%s kind=%s status=%s devices=%s %s error=%r',
              verbo, task.id, task.kind.value,
              status.value, ','.join(task.lock_devices) or '-',
              ' '.join(campos), task.error or '')


def _progress_milestone(progress: Progress) -> Tuple[Any, Any, Any]:
    '''Stage identity of *progress*; clone-all steps must never be throttled.'''
    return (getattr(progress, 'index', None), getattr(progress, 'total', None),
            getattr(progress, 'stage', None))


class TaskManager:
    '''Priority queue with per-partition serialisation and cancellation.

    A single scheduler thread moves eligible jobs from the priority list to the
    worker pool; eligibility means the partition lock could be taken.  Workers
    run one command each and always release the lock, so a failed or cancelled
    job never blocks its partition.

    A manager instance is single-use per lifecycle: ``shutdown()`` stops its
    threads, after which ``submit()`` starts a fresh set of threads.

    *parallel_devices* is the explicit cross-device switch.  It defaults to
    False so a single worker keeps the historical sequential behaviour; jobs
    for the same partition are always serialised by `PartitionLocks`, even when
    the switch is on.  Do not enable it in the UI until the two-drive hardware
    acceptance (HW-70) has passed.
    '''

    def __init__(self, toolchain: Toolchain,
                 locks: Optional[PartitionLocks] = None,
                 max_workers: Optional[int] = None,
                 runner: Optional[CommandRunner] = None,
                 parallel_devices: bool = False) -> None:
        self.toolchain = toolchain
        self.locks = locks if locks is not None else shared_locks()
        self.parallel_devices = bool(parallel_devices)
        if max_workers is None:
            max_workers = (PARALLEL_DEVICE_WORKERS if self.parallel_devices
                           else 1)
        self.max_workers = max(1, int(max_workers))
        # A job only leaves the pending queue when a worker can run it.  If a
        # dispatch sat in the ready queue until a busy worker was free, it
        # would hold its device lock while waiting and a later high-priority
        # job could not jump ahead.
        self._slots = threading.Semaphore(self.max_workers)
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
        _LOG.info('task queued id=%s kind=%s devices=%s priority=%s',
                  task.id, task.kind.value, ','.join(task.lock_devices) or '-',
                  task.priority.name)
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
        '''Move eligible jobs to free workers until shutdown is requested.'''
        while True:
            if not self._slots.acquire(False):
                with self._cond:
                    stopping = (self._stopping and not self._pending
                                and not self._active)
                    if not stopping:
                        self._cond.wait(0.1)
                if stopping:
                    return
                continue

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

            if task is not None:
                self._ready.put(task)
            else:
                self._slots.release()
            if stopping:
                return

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
                _log_task_final(task, TaskStatus.CANCELLED)
                continue
            if not self._acquire_all(task.lock_devices):
                continue
            # The scheduler must not re-enter these locks for the next job;
            # the worker reowns them before running the handler.
            self.locks.detach(task.lock_devices)
            self._pending.remove(task)
            task.status = TaskStatus.RUNNING
            task.started_at = time.time()
            self._active[task.id] = task
            _LOG.info('task started id=%s kind=%s devices=%s',
                      task.id, task.kind.value,
                      ','.join(task.lock_devices) or '-')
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
            # The scheduler took the locks; hand them to this worker so a
            # repository call made by the job is reentrant on the same device.
            self.locks.reown(task.lock_devices)
            try:
                self._execute(task)
            finally:
                for device in task.lock_devices:
                    self.locks.release(device)
                self._slots.release()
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

        temp_dir = None
        try:
            if task.kind is JobKind.CLONE:
                temp_dir = tempfile.mkdtemp(prefix='wiithon-ng-clone-')
            invocations = build_invocations(self.toolchain, task.kind,
                                            task.args, temp_dir=temp_dir)
            for invocation in invocations:
                require_tool(invocation.argv[0], tool=invocation.tool)
        except Exception as error:  # noqa: BLE001 - report, do not crash workers
            self._cleanup_temp(temp_dir)
            self._complete(task, TaskStatus.FAILED, error=str(error))
            return

        def _on_line(line: str) -> None:
            progress = parse_progress(line)
            if progress is not None:
                self._report_progress(task, progress)

        try:
            result = None
            for invocation in invocations:
                result = self._runner.run(invocation.argv, cwd=invocation.cwd,
                                          cancel=task.cancel_event,
                                          on_line=_on_line)
                if result.cancelled or not toolchain.is_success(
                        result.returncode):
                    break
        except Exception as error:  # noqa: BLE001
            self._cleanup_temp(temp_dir)
            self._complete(task, TaskStatus.FAILED, error=str(error))
            return
        finally:
            self._cleanup_temp(temp_dir)

        self._finish_command(task, result)

    @staticmethod
    def _cleanup_temp(temp_dir: Optional[str]) -> None:
        '''Remove the throw-away folder of a multi-step job, if any.'''
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _finish_command(self, task: Task, result: CommandResult) -> None:
        '''Record a finished command result on *task*.

        The wiimms tools exit with 1..3 for "differ/ignored/warning", which are
        finished jobs; anything above that is a real error and is reported with
        the tool's own wording plus the last output line.
        '''
        task.returncode = result.returncode
        task.output.extend(result.lines)

        if result.cancelled:
            self._complete(task, TaskStatus.CANCELLED)
        elif toolchain.is_success(result.returncode):
            self._complete(task, TaskStatus.DONE)
        else:
            detalle = (result.lines[-1] if result.lines
                       else toolchain.describe_exit(result.returncode))
            self._complete(task, TaskStatus.FAILED, error=detalle)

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
        '''Store *progress* on *task* and notify the listeners, at most 10 Hz.

        A helper can print thousands of percentage lines; every event would
        cross a queued Qt connection and pump the GUI event loop.  Repeated
        values are throttled, but a new clone-all step (``index``/``stage``), a
        percentage reset (a new phase of the job) and the final 100 % are always
        delivered, so the dialog label and bar never skip a stage.
        '''
        task.progress = progress
        ahora = time.monotonic()
        anterior = task._progress_sent
        ultimo = task._progress_emitted_at
        hito = _progress_milestone(progress)
        cambio_hito = (anterior is None
                       or hito != _progress_milestone(anterior))
        reinicio = anterior is not None and progress.percent < anterior.percent
        if (not cambio_hito and not reinicio and progress.percent < 100.0
                and ultimo is not None
                and ahora - ultimo < _PROGRESS_INTERVAL):
            return
        task._progress_emitted_at = ahora
        task._progress_sent = progress
        self._emit(TaskEvent(TaskEventType.PROGRESS, task,
                             progress=progress))

    def _emit_final_progress(self, task: Task) -> None:
        '''Deliver the closing 100 % event when the job reported progress.'''
        if task.progress is None or task.progress.percent >= 100.0:
            return
        anterior = task.progress
        final = Progress(100.0, anterior.message,
                         getattr(anterior, 'bytes_done', None),
                         getattr(anterior, 'bytes_total', None))
        task.progress = final
        task._progress_emitted_at = time.monotonic()
        task._progress_sent = final
        self._emit(TaskEvent(TaskEventType.PROGRESS, task, progress=final))

    def _complete(self, task: Task, status: TaskStatus,
                  error: str = '') -> None:
        '''Mark *task* final with *status* and emit the matching event.'''
        task.status = status
        if error:
            task.error = error
        task.finished_at = time.time()
        if status is TaskStatus.DONE:
            self._emit_final_progress(task)
        _log_task_final(task, status)
        event_type = (TaskEventType.CANCELLED if status is TaskStatus.CANCELLED
                      else TaskEventType.FINISHED)
        self._emit(TaskEvent(event_type, task))
