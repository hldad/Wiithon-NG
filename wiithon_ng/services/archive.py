#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Unpack RAR/7z archives so their images can go through the add flow.

The old GTK front-end shelled out to a bundled ``unrar`` helper and left the
ISO next to the archive (or in the ``ruta_extraer_rar`` preference).  This
module keeps the same idea but is UI-free and GTK-free:

* the extractor is discovered at run time: ``bsdtar`` (libarchive) first, then
  ``unrar`` and ``7z``/``7za``/``7zz`` on ``PATH`` as explicit alternatives,
  so a missing tool is reported clearly;
* the archive is unpacked into a throw-away directory that is always removed,
  including after a cancellation or a broken archive;
* the images are collected recursively, so archives with nested folders work;
* progress is parsed from the tool output with `wiithon_ng.services.progress.parse_progress`
  and cancellation goes through `wiithon_ng.services.tasks.run_command`, which terminates
  and reaps the child process.

Nothing here touches the library database: `wiithon_ng.services.repository.add_archive()`
wraps this module and hands every image to the existing `add_game()` pre-checks
and write path.
'''

import os
import shutil
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, FrozenSet, Iterator, List, Optional, Sequence, Tuple

from wiithon_ng.services import toolchain
from wiithon_ng.services.progress import Progress, parse_progress
from wiithon_ng.services.tasks import (
    CommandError, run_command, tool_available,
)

# Extensions the add flow understands; matching is case-insensitive.
IMAGE_EXTENSIONS: Tuple[str, ...] = ('.iso', '.wbfs', '.wdf')
ARCHIVE_EXTENSIONS: Tuple[str, ...] = ('.rar', '.7z')

# Directories that hold metadata, not images (macOS resource forks, hidden
# folders); skipped while looking for images.
SKIP_DIRS: FrozenSet[str] = frozenset(('__MACOSX',))

# Tool names tried on PATH, in order, when no extractor was requested.
_PATH_TOOLS: Tuple[str, ...] = ('bsdtar', 'unrar', '7z', '7za', '7zz')

# Output markers used to tell a password-protected archive from a damaged one.
_ENCRYPTED_MARKERS: Tuple[str, ...] = (
    'password', 'encrypted', 'wrong password', 'password is incorrect',
    'passphrase required', 'enter password', 'passphrase',
)
_CORRUPT_MARKERS: Tuple[str, ...] = (
    'crc failed', 'checksum error', 'unexpected end', 'is not rar archive',
    'corrupt', 'data error', 'damaged', 'cannot open', 'cannot find archive',
    'unrecognized archive format', 'truncated', 'error exit delayed',
    'malformed archive',
)


class ArchiveError(RuntimeError):
    '''An archive could not be listed or unpacked.

    The message is meant for the user: `wiithon_ng.services.repository.add_archive()`
    forwards it unchanged into its result errors.
    '''


class ArchiveToolUnavailable(ArchiveError):
    '''No usable unrar/7z executable was found.'''


class ArchiveCancelled(ArchiveError):
    '''Unpacking was cancelled; the child process has been terminated.'''

    cancelled = True


class ArchiveEncrypted(ArchiveError):
    '''The archive needs a password.'''


class ArchiveCorrupt(ArchiveError):
    '''The archive is damaged or is not a RAR/7z file.'''


@dataclass(frozen=True)
class ArchiveTool:
    '''One discovered extractor plus the command layouts it understands.

    ``kind`` is ``bsdtar``, ``unrar`` or ``7z``: the families differ in how
    they list members and in the syntax of the extraction destination.
    ``name`` is the executable basename shown in messages.
    '''

    name: str
    path: str
    kind: str

    def list_command(self, archive: str) -> Tuple[str, ...]:
        '''Command that prints the member names of *archive*.'''
        if self.kind == 'bsdtar':
            return (self.path, '-tf', archive)
        if self.kind == '7z':
            return (self.path, 'l', '-slt', '-p-', archive)
        return (self.path, 'lb', '-p-', archive)

    def extract_command(self, archive: str,
                        destination: str) -> Tuple[str, ...]:
        '''Command that unpacks *archive* below *destination*.'''
        if self.kind == 'bsdtar':
            # ``-p`` keeps the archived modes; ``-x``/``-f`` select the file,
            # ``-C`` chooses the folder (created by the caller).
            return (self.path, '-x', '-f', archive, '-C', destination, '-p')
        if self.kind == '7z':
            return (self.path, 'x', '-y', '-p-', '-o' + destination, archive)
        return (self.path, 'x', '-o+', '-p-', '-y', archive,
                destination + os.sep)


def _as_tool(path: str) -> ArchiveTool:
    '''Build an `ArchiveTool` from an executable path (kind from the name).'''
    name = os.path.basename(path)
    if 'bsdtar' in name.lower() or name.lower() == 'tar':
        kind = 'bsdtar'
    elif '7z' in name.lower():
        kind = '7z'
    else:
        kind = 'unrar'
    return ArchiveTool(name=name or path, path=path, kind=kind)


def _resolve_path(candidate: str) -> str:
    '''Absolute executable path for *candidate*, or '' when unusable.'''
    if not candidate:
        return ''
    if os.sep in candidate or (os.altsep and os.altsep in candidate):
        return candidate if tool_available(candidate) else ''
    found = shutil.which(candidate)
    return found if found and tool_available(found) else ''


def available_tools(preferred: Any = None) -> Tuple[ArchiveTool, ...]:
    '''Every usable extractor, *preferred* first, without duplicates.

    The environment override (``WIITHON_NG_BSDTAR``) and ``bsdtar`` on
    ``PATH`` come next, then the ``unrar``/7-Zip variants as explicit
    fallbacks.  An empty tuple means archives cannot be opened on this machine.
    '''
    candidates = []
    if preferred is not None:
        candidates.append(getattr(preferred, 'path', preferred))
    candidates.append(os.environ.get(toolchain.ENV_OVERRIDES['bsdtar'], ''))
    candidates.extend(_PATH_TOOLS)

    tools = []
    seen = set()
    for candidate in candidates:
        path = _resolve_path(candidate)
        if not path:
            continue
        resolved = os.path.realpath(path)
        if resolved in seen:
            continue
        seen.add(resolved)
        tools.append(_as_tool(path))
    return tuple(tools)


def resolve_tool(tool: Any = None) -> ArchiveTool:
    '''Return the `ArchiveTool` to use, raising `ArchiveToolUnavailable`.

    *tool* may be an `ArchiveTool`, an executable path or a bare command name.
    Without it the first result of `available_tools()` is used (``bsdtar``).
    '''
    if isinstance(tool, ArchiveTool):
        if tool_available(tool.path):
            return tool
        raise ArchiveToolUnavailable(
            '%s is not available at %s; install %s'
            % (tool.name, tool.path or '<unset>', _install_hint()))
    if tool:
        path = _resolve_path(str(tool))
        if path:
            return _as_tool(path)
        raise ArchiveToolUnavailable(
            '%s is not available; install %s' % (tool, _install_hint()))

    tools = available_tools()
    if not tools:
        raise ArchiveToolUnavailable(
            'No RAR/7z extractor was found; install %s'
            % _install_hint())
    return tools[0]


def _install_hint() -> str:
    '''Package hint for the archive backend on the detected distribution.'''
    return toolchain.install_hint('bsdtar')


def _detail(lines: Optional[Sequence[str]], returncode: int) -> str:
    '''Last meaningful output line, or the exit code.'''
    for line in reversed(lines or ()):
        text = line.strip()
        if text:
            return text
    return 'exit code %s' % returncode


def _raise_for_failure(tool: ArchiveTool, archive: str,
                       lines: Sequence[str], returncode: int) -> None:
    '''Map a failed extractor run onto encrypted/corrupt/error exceptions.'''
    name = os.path.basename(archive)
    text = '\n'.join(lines or ()).lower()
    if any(marker in text for marker in _ENCRYPTED_MARKERS):
        raise ArchiveEncrypted(
            'The archive %s is password protected; unpack it manually and add '
            'the image' % name)
    if any(marker in text for marker in _CORRUPT_MARKERS) or not text:
        raise ArchiveCorrupt(
            'The archive %s is damaged or is not a valid RAR/7z file: %s'
            % (name, _detail(lines, returncode)))
    raise ArchiveError(
        '%s could not unpack %s: %s'
        % (tool.name, name, _detail(lines, returncode)))


def _run_tool(tool: ArchiveTool, argv: Sequence[str], archive: str,
              cancel_event: Optional[threading.Event] = None,
              on_progress: Optional[Callable[[Progress], None]] = None,
              timeout: Optional[float] = None) -> List[str]:
    '''Run one extractor command, forwarding percentages and honouring cancel.'''
    def _on_line(line: str) -> None:
        if on_progress is None:
            return
        progress = parse_progress(line)
        if progress is not None:
            on_progress(progress)

    try:
        result = run_command(argv, cancel=cancel_event, timeout=timeout,
                             on_line=_on_line)
    except CommandError as error:
        raise ArchiveError('Could not run %s: %s'
                           % (tool.path, error)) from error
    except subprocess.TimeoutExpired as error:
        raise ArchiveError('%s timed out while unpacking %s'
                           % (tool.name, os.path.basename(archive))) from error

    if result.cancelled:
        raise ArchiveCancelled('Unpacking was cancelled')
    lines = list(result.lines)
    if result.returncode != 0:
        _raise_for_failure(tool, archive, lines, result.returncode)
    return lines


def list_members(archive: str, tool: Any = None,
                 cancel_event: Optional[threading.Event] = None
                 ) -> Tuple[str, ...]:
    '''Names stored in *archive* (folders included), without unpacking it.

    Useful for a UI pre-check.  Encrypted or damaged archives raise
    `ArchiveEncrypted`/`ArchiveCorrupt`.
    '''
    path = os.path.abspath(archive or '')
    if not os.path.isfile(path):
        raise ArchiveError('Archive not found: %s' % archive)
    resolved = resolve_tool(tool)
    lines = _run_tool(resolved, resolved.list_command(path), path,
                      cancel_event=cancel_event)
    if resolved.kind == '7z':
        names = []
        for line in lines:
            if line.startswith('Path = '):
                name = line[len('Path = '):].strip()
                if name and os.path.abspath(name) != path:
                    names.append(name)
        return tuple(names)
    return tuple(line.strip() for line in lines if line.strip())


def find_images(root: str, cancel_event=None,
                on_progress=None) -> Tuple[str, ...]:
    '''ISO/WBFS/WDF files below *root*, recursively and case-insensitively.

    Hidden folders and ``__MACOSX`` are skipped; the result is sorted so a
    batch is deterministic.  The walk uses ``os.scandir`` and checks
    *cancel_event* once per folder, so a cancelled unpack stops instead of
    listing a huge tree; *on_progress* receives `Progress` with the counts.
    '''
    imagenes = []
    contadores = {'files': 0, 'folders': 0}

    def _walk(carpeta):
        if cancel_event is not None and cancel_event.is_set():
            raise ArchiveCancelled('The image scan was cancelled')
        try:
            with os.scandir(carpeta) as entradas:
                nombres = sorted(entradas, key=lambda entrada: entrada.name)
        except OSError:
            return
        subcarpetas = []
        ficheros = []
        for entrada in nombres:
            if entrada.name.startswith('.'):
                continue
            try:
                if entrada.is_symlink():
                    if entrada.is_dir(follow_symlinks=True):
                        continue
                    ficheros.append(entrada.name)
                elif entrada.is_dir(follow_symlinks=False):
                    if entrada.name in SKIP_DIRS:
                        continue
                    subcarpetas.append(entrada.path)
                else:
                    ficheros.append(entrada.name)
            except OSError:
                continue
        for nombre in sorted(ficheros):
            if os.path.splitext(nombre)[1].lower() in IMAGE_EXTENSIONS:
                imagenes.append(os.path.join(carpeta, nombre))
        contadores['files'] += len(ficheros)
        contadores['folders'] += 1
        if on_progress is not None:
            on_progress(Progress(
                0.0, 'Scanned %d files in %d folders'
                % (contadores['files'], contadores['folders'])))
        for subcarpeta in subcarpetas:
            _walk(subcarpeta)

    _walk(root)
    return tuple(imagenes)


def extract_archive(archive: str, destination: str, tool: Any = None,
                    cancel_event: Optional[threading.Event] = None,
                    on_progress: Optional[Callable[[Progress], None]] = None,
                    timeout: float = 6 * 60 * 60) -> Tuple[str, ...]:
    '''Unpack *archive* into the existing *destination* directory.

    Returns the image paths found below *destination* (empty when the archive
    holds no ISO/WBFS/WDF).  *on_progress* receives `Progress` values parsed
    from the tool output; *cancel_event* terminates the child and raises
    `ArchiveCancelled`.  The caller owns *destination*: use `unpacked()` to get
    automatic cleanup.
    '''
    path = os.path.abspath(archive or '')
    if not os.path.isfile(path):
        raise ArchiveError('Archive not found: %s' % archive)
    if not os.path.isdir(destination):
        raise ArchiveError('Destination folder does not exist: %s'
                           % destination)
    resolved = resolve_tool(tool)
    _run_tool(resolved,
              resolved.extract_command(path, os.path.abspath(destination)),
              path, cancel_event=cancel_event, on_progress=on_progress,
              timeout=timeout)
    return find_images(destination, cancel_event=cancel_event)


@contextmanager
def unpacked(archive: str, tool: Any = None,
             cancel_event: Optional[threading.Event] = None,
             on_progress: Optional[Callable[[Progress], None]] = None,
             temp_parent: Optional[str] = None,
             timeout: float = 6 * 60 * 60) -> Iterator[Tuple[str, ...]]:
    '''Unpack *archive* into a temporary folder and always remove it.

    Yields the image paths found inside.  *temp_parent* chooses where the
    throw-away folder is created (the system temp directory by default); the
    folder is removed in a ``finally`` block, so a cancelled, failed or
    successful unpack leaves nothing behind.
    '''
    resolved = resolve_tool(tool)
    if temp_parent:
        os.makedirs(temp_parent, exist_ok=True)
    temporary = tempfile.mkdtemp(prefix='wiithon-ng-unpack-', dir=temp_parent)
    try:
        yield extract_archive(
            archive, temporary, tool=resolved, cancel_event=cancel_event,
            on_progress=on_progress, timeout=timeout)
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
