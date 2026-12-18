#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Unpack RAR/7z archives so their images can go through the add flow.

The old GTK front-end shelled out to the bundled ``wiithon_unrar`` and left
the ISO next to the archive (or in the ``ruta_extraer_rar`` preference).  This
module keeps the same idea but is UI-free and GTK-free:

* the extractor is discovered at run time (bundled wrapper, then ``unrar`` and
  ``7z``/``7za``/``7zz`` on ``PATH``), so a missing tool is reported clearly;
* the archive is unpacked into a throw-away directory that is always removed,
  including after a cancellation or a broken archive;
* the images are collected recursively, so archives with nested folders work;
* progress is parsed from the tool output with `qt_app.progress.parse_progress`
  and cancellation goes through `qt_app.tasks.run_command`, which terminates
  and reaps the child process.

Nothing here touches the library database: `qt_app.repository.add_archive()`
wraps this module and hands every image to the existing `add_game()` pre-checks
and write path.
'''

import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass

from qt_app.progress import parse_progress
from qt_app.tasks import CommandError, run_command, tool_available

# Extensions the add flow understands; matching is case-insensitive.
IMAGE_EXTENSIONS = ('.iso', '.wbfs', '.wdf')
ARCHIVE_EXTENSIONS = ('.rar', '.7z')

# Directories that hold metadata, not images (macOS resource forks, hidden
# folders); skipped while looking for images.
SKIP_DIRS = frozenset(('__MACOSX',))

# Tool names tried on PATH, in order, when no bundled wrapper is available.
_PATH_TOOLS = ('unrar', '7z', '7za', '7zz')

# Output markers used to tell a password-protected archive from a damaged one.
_ENCRYPTED_MARKERS = (
    'password', 'encrypted', 'wrong password', 'password is incorrect',
)
_CORRUPT_MARKERS = (
    'crc failed', 'checksum error', 'unexpected end', 'is not rar archive',
    'corrupt', 'data error', 'damaged', 'cannot open', 'cannot find archive',
)


class ArchiveError(RuntimeError):
    '''An archive could not be listed or unpacked.

    The message is meant for the user: `qt_app.repository.add_archive()`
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

    ``kind`` is ``unrar`` or ``7z``: the two families differ in how they list
    members and in the syntax of the extraction destination.  ``name`` is the
    executable basename shown in messages.
    '''

    name: str
    path: str
    kind: str

    def list_command(self, archive):
        '''Command that prints the member names of *archive*.'''
        if self.kind == '7z':
            return (self.path, 'l', '-slt', '-p-', archive)
        return (self.path, 'lb', '-p-', archive)

    def extract_command(self, archive, destination):
        '''Command that unpacks *archive* below *destination*.'''
        if self.kind == '7z':
            return (self.path, 'x', '-y', '-p-', '-o' + destination, archive)
        return (self.path, 'x', '-o+', '-p-', '-y', archive,
                destination + os.sep)


def _configured_unrar():
    '''Bundled wrapper from ``config``, or an empty string.

    Imported lazily so importing this module never runs ``config``'s setup;
    the repository already imports ``config`` for the other helpers.
    '''
    try:
        import config
        return getattr(config, 'UNRAR_APP', '') or ''
    except Exception:  # noqa: BLE001 - a broken config must not hide the PATH tools
        return ''


def _as_tool(path):
    '''Build an `ArchiveTool` from an executable path (kind from the name).'''
    nombre = os.path.basename(path)
    kind = '7z' if '7z' in nombre.lower() else 'unrar'
    return ArchiveTool(name=nombre or path, path=path, kind=kind)


def _resolve_path(candidate):
    '''Absolute executable path for *candidate*, or '' when unusable.'''
    if not candidate:
        return ''
    if os.sep in candidate or (os.altsep and os.altsep in candidate):
        return candidate if tool_available(candidate) else ''
    encontrado = shutil.which(candidate)
    return encontrado if encontrado and tool_available(encontrado) else ''


def available_tools(preferred=None):
    '''Every usable extractor, *preferred* first, without duplicates.

    The bundled ``config.UNRAR_APP`` comes next, then ``unrar`` and the 7-Zip
    variants found on ``PATH``.  An empty tuple means RAR/7z archives cannot be
    opened on this machine.
    '''
    candidatos = []
    if preferred is not None:
        candidatos.append(getattr(preferred, 'path', preferred))
    candidatos.append(_configured_unrar())
    candidatos.extend(_PATH_TOOLS)

    herramientas = []
    vistos = set()
    for candidato in candidatos:
        ruta = _resolve_path(candidato)
        if not ruta:
            continue
        real = os.path.realpath(ruta)
        if real in vistos:
            continue
        vistos.add(real)
        herramientas.append(_as_tool(ruta))
    return tuple(herramientas)


def resolve_tool(tool=None):
    '''Return the `ArchiveTool` to use, raising `ArchiveToolUnavailable`.

    *tool* may be an `ArchiveTool`, an executable path or a bare command name.
    Without it the first result of `available_tools()` is used.
    '''
    if isinstance(tool, ArchiveTool):
        if tool_available(tool.path):
            return tool
        raise ArchiveToolUnavailable(
            '%s is not available at %s; install unrar or 7z'
            % (tool.name, tool.path or '<unset>'))
    if tool:
        ruta = _resolve_path(str(tool))
        if ruta:
            return _as_tool(ruta)
        raise ArchiveToolUnavailable(
            '%s is not available; install unrar or 7z' % tool)

    herramientas = available_tools()
    if not herramientas:
        raise ArchiveToolUnavailable(
            'No RAR/7z extractor was found; install unrar or 7z (or build the '
            'bundled tools with make compile)')
    return herramientas[0]


def _detail(lines, returncode):
    '''Last meaningful output line, or the exit code.'''
    for linea in reversed(lines or ()):
        texto = linea.strip()
        if texto:
            return texto
    return 'exit code %s' % returncode


def _raise_for_failure(tool, archive, lines, returncode):
    '''Map a failed extractor run onto encrypted/corrupt/error exceptions.'''
    nombre = os.path.basename(archive)
    texto = '\n'.join(lines or ()).lower()
    if any(marca in texto for marca in _ENCRYPTED_MARKERS):
        raise ArchiveEncrypted(
            'The archive %s is password protected; unpack it manually and add '
            'the image' % nombre)
    if any(marca in texto for marca in _CORRUPT_MARKERS) or not texto:
        raise ArchiveCorrupt(
            'The archive %s is damaged or is not a valid RAR/7z file: %s'
            % (nombre, _detail(lines, returncode)))
    raise ArchiveError(
        '%s could not unpack %s: %s'
        % (tool.name, nombre, _detail(lines, returncode)))


def _run_tool(tool, argv, archive, cancel_event=None, on_progress=None,
              timeout=None):
    '''Run one extractor command, forwarding percentages and honouring cancel.'''
    def _on_line(linea):
        if on_progress is None:
            return
        progreso = parse_progress(linea)
        if progreso is not None:
            on_progress(progreso)

    try:
        resultado = run_command(argv, cancel=cancel_event, timeout=timeout,
                                on_line=_on_line if on_progress else None)
    except CommandError as error:
        raise ArchiveError('Could not run %s: %s' % (tool.path, error)) from error
    except subprocess.TimeoutExpired as error:
        raise ArchiveError('%s timed out while unpacking %s'
                           % (tool.name, os.path.basename(archive))) from error

    if resultado.cancelled:
        raise ArchiveCancelled('Unpacking was cancelled')
    lineas = list(resultado.lines)
    if resultado.returncode != 0:
        _raise_for_failure(tool, archive, lineas, resultado.returncode)
    return lineas


def list_members(archive, tool=None, cancel_event=None):
    '''Names stored in *archive* (folders included), without unpacking it.

    Useful for a UI pre-check.  Encrypted or damaged archives raise
    `ArchiveEncrypted`/`ArchiveCorrupt`.
    '''
    ruta = os.path.abspath(archive or '')
    if not os.path.isfile(ruta):
        raise ArchiveError('Archive not found: %s' % archive)
    herramienta = resolve_tool(tool)
    lineas = _run_tool(herramienta, herramienta.list_command(ruta), ruta,
                       cancel_event=cancel_event)
    if herramienta.kind == '7z':
        nombres = []
        for linea in lineas:
            if linea.startswith('Path = '):
                nombre = linea[len('Path = '):].strip()
                if nombre and os.path.abspath(nombre) != ruta:
                    nombres.append(nombre)
        return tuple(nombres)
    return tuple(linea.strip() for linea in lineas if linea.strip())


def find_images(root):
    '''ISO/WBFS/WDF files below *root*, recursively and case-insensitively.

    Hidden folders and ``__MACOSX`` are skipped; the result is sorted so a
    batch is deterministic.
    '''
    imagenes = []
    for carpeta, subcarpetas, ficheros in os.walk(root):
        subcarpetas[:] = sorted(
            nombre for nombre in subcarpetas
            if nombre not in SKIP_DIRS and not nombre.startswith('.'))
        for nombre in sorted(ficheros):
            if nombre.startswith('.'):
                continue
            if os.path.splitext(nombre)[1].lower() in IMAGE_EXTENSIONS:
                imagenes.append(os.path.join(carpeta, nombre))
    return tuple(imagenes)


def extract_archive(archive, destination, tool=None, cancel_event=None,
                    on_progress=None, timeout=6 * 60 * 60):
    '''Unpack *archive* into the existing *destination* directory.

    Returns the image paths found below *destination* (empty when the archive
    holds no ISO/WBFS/WDF).  *on_progress* receives `Progress` values parsed
    from the tool output; *cancel_event* terminates the child and raises
    `ArchiveCancelled`.  The caller owns *destination*: use `unpacked()` to get
    automatic cleanup.
    '''
    ruta = os.path.abspath(archive or '')
    if not os.path.isfile(ruta):
        raise ArchiveError('Archive not found: %s' % archive)
    if not os.path.isdir(destination):
        raise ArchiveError('Destination folder does not exist: %s'
                           % destination)
    herramienta = resolve_tool(tool)
    _run_tool(herramienta,
              herramienta.extract_command(ruta, os.path.abspath(destination)),
              ruta, cancel_event=cancel_event, on_progress=on_progress,
              timeout=timeout)
    return find_images(destination)


@contextmanager
def unpacked(archive, tool=None, cancel_event=None, on_progress=None,
             temp_parent=None, timeout=6 * 60 * 60):
    '''Unpack *archive* into a temporary folder and always remove it.

    Yields the image paths found inside.  *temp_parent* chooses where the
    throw-away folder is created (the system temp directory by default); the
    folder is removed in a ``finally`` block, so a cancelled, failed or
    successful unpack leaves nothing behind.
    '''
    herramienta = resolve_tool(tool)
    if temp_parent:
        os.makedirs(temp_parent, exist_ok=True)
    temporal = tempfile.mkdtemp(prefix='wiithon-unpack-', dir=temp_parent)
    try:
        yield extract_archive(
            archive, temporal, tool=herramienta, cancel_event=cancel_event,
            on_progress=on_progress, timeout=timeout)
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
