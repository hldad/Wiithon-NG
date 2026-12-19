#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Discovery, capability checks and argv builders for the system Wii tools.

Wiithon-NG used to drive four bundled C helpers (``wiithon_wrapper``,
``wiithon_wbfs_file``, ``wiithon_iso2wdf``/``wiithon_wdf2iso`` and
``wiithon_unrar``).  This module replaces that private ABI with the upstream
command line interfaces of the Wiimms tools and of libarchive:

===========  ==========================================================
tool         used for
===========  ==========================================================
``wwt``      WBFS partitions: list, space, add, extract, remove, rename,
             settitle, format
``wit``      image -> image conversions (ISO/WBFS/WDF), including the
             ``wbfs/`` files of a FAT32 library
``wdf``      WDF container inspection (capability checks; ``wit copy``
             does the actual conversion)
``bsdtar``   RAR/7z unpacking through libarchive
===========  ==========================================================

Resolution order for every tool is the environment override
(``WIITHON_NG_WWT``/``WIITHON_NG_WIT``/``WIITHON_NG_WDF``/
``WIITHON_NG_BSDTAR``), then ``PATH``; ``wwt`` additionally falls back to the
bundled copy built by ``make compile`` (``config.WWT``, installed as
``wiithon_wwt``), because it is the same program with the same command line.

Command semantics that used to live in the C wrappers (output formats, exit
codes, confirmation/force rules) are mapped here, so callers such as
``wiithon_ng.tasks`` and ``wiithon_ng.repository`` never parse or build a
wiimms command line themselves.
'''

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

# Environment overrides, one per tool; tests use them to install fakes.
ENV_OVERRIDES: Dict[str, str] = {
    'wwt': 'WIITHON_NG_WWT',
    'wit': 'WIITHON_NG_WIT',
    'wdf': 'WIITHON_NG_WDF',
    'bsdtar': 'WIITHON_NG_BSDTAR',
}


@dataclass(frozen=True)
class ToolSpec:
    '''Static description of one external tool.

    *commands* are the subcommands Wiithon-NG relies on; they are looked up in
    the tool help text (``-h``) so a too old build is reported instead of
    failing in the middle of a write.  *packages* maps a distribution family
    to the package that ships the tool.
    '''

    name: str
    summary: str
    commands: Tuple[str, ...] = ()
    version_args: Tuple[str, ...] = ('--version',)
    help_args: Tuple[str, ...] = ('-h',)
    packages: Tuple[Tuple[str, str], ...] = ()

    def package_for(self, family: str) -> str:
        '''Package name for the distribution *family* ('' when unknown).'''
        for nombre, paquete in self.packages:
            if nombre == family:
                return paquete
        return ''


TOOLSPECS: Dict[str, ToolSpec] = {
    'wwt': ToolSpec(
        name='wwt',
        summary='WBFS partition manager',
        commands=('add', 'extract', 'format', 'list', 'remove', 'rename',
                  'settitle', 'space'),
        packages=(('arch', 'wit'), ('debian', 'wit')),
    ),
    'wit': ToolSpec(
        name='wit',
        summary='Wii image converter',
        commands=('copy',),
        packages=(('arch', 'wit'), ('debian', 'wit')),
    ),
    'wdf': ToolSpec(
        name='wdf',
        summary='WDF container tool',
        commands=('copy',),
        packages=(('arch', 'wit'), ('debian', 'wit')),
    ),
    'bsdtar': ToolSpec(
        name='bsdtar',
        summary='libarchive archiver (RAR/7z unpack)',
        version_args=('--version',),
        help_args=(),
        packages=(('arch', 'libarchive'), ('debian', 'libarchive-tools')),
    ),
}

# Bundled fallbacks: the only helper that keeps a checkout usable without the
# distribution package is the ``wwt`` build shipped by ``make compile``.  It is
# the same upstream program, so its command line is identical.
_BUNDLED_ATTRIBUTE = {'wwt': 'WWT'}

# ``/dev`` entries that are never a removable drive.
_FORBIDDEN_FORMAT_TARGETS = frozenset((
    '/dev', '/dev/null', '/dev/zero', '/dev/random', '/dev/urandom',
    '/dev/full', '/dev/tty', '/dev/stdin', '/dev/stdout', '/dev/stderr',
))

EXIT_CODES: Dict[int, str] = {
    0: 'ok',
    1: 'files differ',
    2: 'job ignored',
    3: 'warning',
    4: 'no WDF',
    5: 'unsupported WDF version',
    6: 'split WDF',
    7: 'invalid WDF',
    8: 'disc not found',
    9: 'no WBFS found',
    10: 'too many WBFS found',
    11: 'invalid WBFS',
    12: 'already exists',
    13: 'cannot open file',
    14: 'cannot create file',
    15: 'cannot create directory',
    16: 'wrong file type',
    17: 'read failed',
    18: 'remove failed',
    19: 'write failed',
    20: 'WBFS error',
    21: 'missing parameter',
    22: 'semantic error',
    23: 'syntax error',
    24: 'interrupted',
    25: 'not implemented',
    26: 'internal error',
    27: 'out of memory',
    28: 'fatal error',
}

# The wiimms error enum separates warnings (<= 3) from real errors; anything at
# or below this value means the job finished and its output can be used.
WARNING_MAX = 3

_MIB_PER_GIB = 1024.0

# wwt/wit long listing: ``<ID6><time> <size MiB> <region4> <title>``.
_LIST_LINE = re.compile(
    r'^(?P<id>[A-Za-z0-9]{6})\s+(?P<size>\d+)\s'
    r'(?:(?P<region>[A-Z]{2,4})\s+)?(?P<title>.*)$')
# Legacy ``wiithon_wrapper ls`` line: ``id;@;title;@;size_gb``.
_LEGACY_LIST_LINE = re.compile(
    r'^(?P<id>[A-Za-z0-9]{6});@;(?P<title>.*);@;(?P<size>[0-9.,]+)\s*$')
# wwt SPACE: ``total used NN% free used/total path`` (all sizes in MiB).
_SPACE_LINE = re.compile(
    r'^\s*(?P<total>\d+)\s+(?P<used>\d+)\s+\d+%\s+(?P<free>\d+)\s+')
_LIST_HEADER = ('ID6', 'Total:', 'Grand total:', '-----', '=====')
# Region code alone (``EUR``), used to drop a row whose title is missing.
_REGION_ONLY = re.compile(r'^[A-Z]{2,4}$')


class ToolNotAvailable(RuntimeError):
    '''A required external tool is not installed.

    The message names the command and the package that provides it on the
    detected distribution, so the user can fix it without reading the code.
    '''


@dataclass(frozen=True)
class ToolInfo:
    '''Result of probing one tool: where it is, its version and its commands.'''

    name: str
    path: str = ''
    version: str = ''
    ok: bool = False
    error: str = ''
    capabilities: Tuple[str, ...] = ()
    missing_capabilities: Tuple[str, ...] = ()
    packages: Tuple[Tuple[str, str], ...] = ()
    bundled: bool = False

    @property
    def available(self) -> bool:
        '''True when the executable was found.'''
        return bool(self.path)

    def package_hint(self) -> str:
        '''``Arch: wit, Debian: wit`` style hint for this tool.'''
        return _package_hint(self.packages)


@dataclass(frozen=True)
class ListedGame:
    '''One disc of a WBFS list: IDGAME, title and size in GiB.'''

    idgame: str
    title: str
    size_gb: float


@dataclass(frozen=True)
class WbfsSpace:
    '''Used/free/total size of one WBFS partition, in GiB.'''

    used_gb: float
    free_gb: float
    total_gb: float


@dataclass(frozen=True)
class Toolchain:
    '''Executable paths of the tools a session runs.

    Paths are resolved once per ``Toolchain`` so a task queue and a write
    operation see the same binaries.  An empty path means the tool is missing;
    `require` turns that into a user-facing error.
    '''

    wwt: str = ''
    wit: str = ''
    wdf: str = ''
    bsdtar: str = ''

    @classmethod
    def from_config(cls) -> 'Toolchain':
        '''Resolve every tool from the environment, ``PATH`` and ``config``.'''
        return cls(
            wwt=find('wwt'),
            wit=find('wit'),
            wdf=find('wdf'),
            bsdtar=find('bsdtar'),
        )

    def path(self, name: str) -> str:
        '''Resolved path of *name* (empty when it is missing).'''
        return str(getattr(self, name, '') or '')

    def available(self, name: str) -> bool:
        '''True when *name* resolves to an executable.'''
        return tool_available(self.path(name))

    def require(self, name: str) -> str:
        '''Resolved path of *name*, raising `ToolNotAvailable` when missing.'''
        return require(name, self.path(name))

    def missing(self) -> Tuple[str, ...]:
        '''Names of the tools that are not available.'''
        return tuple(nombre for nombre in TOOLSPECS
                     if not self.available(nombre))

    # ------------------------------------------------------- command builders
    #
    # Thin methods so a caller with a resolved toolchain does not have to pass
    # the executable path around; each one documents its command line on the
    # module-level builder it wraps.

    def list_command(self, device: str) -> Tuple[str, ...]:
        '''``wwt -p <device> -H -l ls``.'''
        return list_command(self.wwt, device)

    def space_command(self, device: str) -> Tuple[str, ...]:
        '''``wwt -p <device> -H df``.'''
        return space_command(self.wwt, device)

    def add_command(self, device: str, image: str) -> Tuple[str, ...]:
        '''``wwt -p <device> add <image>``.'''
        return add_command(self.wwt, device, image)

    def remove_command(self, device: str, idgame: str) -> Tuple[str, ...]:
        '''``wwt -p <device> rm <ID6>``.'''
        return remove_command(self.wwt, device, idgame)

    def set_title_command(self, device: str, idgame: str,
                          title: str) -> Tuple[str, ...]:
        '''``wwt -p <device> settitle <ID6>=<title>``.'''
        return set_title_command(self.wwt, device, idgame, title)

    def rename_id_command(self, device: str, old_id: str,
                          new_id: str) -> Tuple[str, ...]:
        '''``wwt -p <device> rename <OLD>=<NEW>``.'''
        return rename_id_command(self.wwt, device, old_id, new_id)

    def extract_command(self, device: str, idgame: str, name: str,
                        output_format: str = 'iso',
                        destination: str = '.') -> Tuple[str, ...]:
        '''``wwt -p <device> extract -D <destination> ID6=<name>``.'''
        return extract_command(self.wwt, device, idgame, name, output_format,
                               destination)

    def format_command(self, device: str,
                       force: bool = False) -> Tuple[str, ...]:
        '''``wwt format <device> --force`` (explicit force required).'''
        return format_command(self.wwt, device, force=force)

    def wit_copy_command(self, origin: str, output: str,
                         overwrite: bool = False) -> Tuple[str, ...]:
        '''``wit copy <origin> -d <output>``.'''
        return wit_copy_command(self.wit, origin, output, overwrite=overwrite)

    def clone_commands(self, source: str, idgame: str, target: str,
                       temp_dir: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
        '''``(extract to WDF, add WDF)`` for one clone.'''
        return clone_commands(self.wwt, source, idgame, target, temp_dir)


# ------------------------------------------------------------------ discovery

def _config_value(attribute: str) -> str:
    '''Value of ``config.<attribute>``, or '' when config cannot be imported.'''
    try:
        from wiithon_ng.core import config
        return str(getattr(config, attribute, '') or '')
    except Exception:  # noqa: BLE001 - a broken config must not hide PATH tools
        return ''


def tool_available(path: str) -> bool:
    '''True when *path* names an executable file.

    A bare command name is looked up on ``PATH`` so a system installation and
    a checkout-local build are both accepted.
    '''
    if not path:
        return False
    if os.sep in path or (os.altsep and os.altsep in path):
        return os.path.isfile(path) and os.access(path, os.X_OK)
    return shutil.which(path) is not None


def find(name: str, env: Optional[Dict[str, str]] = None) -> str:
    '''Resolve *name* to an executable path, or '' when it is not installed.

    Order: ``WIITHON_NG_<NAME>`` environment override, ``PATH`` and, for
    ``wwt`` only, the bundled build from ``config.WWT``.
    '''
    if name not in TOOLSPECS:
        raise ValueError('unknown tool: %s' % name)
    entorno = os.environ if env is None else env

    override = str(entorno.get(ENV_OVERRIDES[name], '') or '')
    if override:
        return override if tool_available(override) else ''

    encontrado = shutil.which(name)
    if encontrado:
        return encontrado

    atributo = _BUNDLED_ATTRIBUTE.get(name)
    if atributo:
        candidato = _config_value(atributo)
        if tool_available(candidato):
            return candidato
    return ''


def _is_bundled(name: str, path: str) -> bool:
    '''True when *path* is the copy built by ``make compile``.'''
    atributo = _BUNDLED_ATTRIBUTE.get(name)
    if not atributo or not path:
        return False
    candidato = _config_value(atributo)
    return bool(candidato) and os.path.realpath(candidato) == os.path.realpath(path)


_PROBE_CACHE: Dict[Tuple[str, str], ToolInfo] = {}


def _probe(argv: Sequence[str]) -> Tuple[int, str]:
    '''Run a probe command, returning ``(returncode, first output line)``.'''
    try:
        proceso = subprocess.run(
            list(argv), shell=False, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=10, universal_newlines=True,
            errors='replace')
    except (OSError, subprocess.SubprocessError):
        return 1, ''
    texto = (proceso.stdout or '').strip()
    primera = texto.splitlines()[0].strip() if texto else ''
    return proceso.returncode, primera


def _help_text(argv: Sequence[str]) -> str:
    '''Full help output of *argv* ('' when it cannot be read).'''
    try:
        proceso = subprocess.run(
            list(argv), shell=False, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=10, universal_newlines=True,
            errors='replace')
    except (OSError, subprocess.SubprocessError):
        return ''
    return proceso.stdout or ''


def _capabilities(spec: ToolSpec, path: str) -> Tuple[Tuple[str, ...],
                                                      Tuple[str, ...]]:
    '''``(present, missing)`` subcommands of *spec* according to its help.

    A tool whose help cannot be read reports every command as missing instead
    of pretending the capability is there.
    '''
    if not spec.commands:
        return (), ()
    texto = _help_text((path,) + spec.help_args)
    encontrados: List[str] = []
    faltan: List[str] = []
    for comando in spec.commands:
        patron = re.compile(r'(?<![A-Za-z])%s(?![A-Za-z])' % re.escape(comando),
                            re.IGNORECASE)
        (encontrados if texto and patron.search(texto) else faltan).append(
            comando)
    return tuple(encontrados), tuple(faltan)


def discover(name: str, path: Optional[str] = None) -> ToolInfo:
    '''Probe one tool once and return its `ToolInfo`.

    The probe result is cached per ``(name, path)``: a task queue resolves the
    toolchain once, so the extra processes are only paid on the first check.
    '''
    spec = TOOLSPECS[name]
    ruta = find(name) if path is None else path
    clave = (name, ruta or '')
    cacheado = _PROBE_CACHE.get(clave)
    if cacheado is not None:
        return cacheado

    if not ruta:
        info = ToolInfo(name=name, packages=spec.packages,
                        error='not installed')
        _PROBE_CACHE[clave] = info
        return info
    if not tool_available(ruta):
        info = ToolInfo(name=name, path=ruta, packages=spec.packages,
                        error='%s is not executable' % ruta)
        _PROBE_CACHE[clave] = info
        return info

    codigo, version = _probe((ruta,) + spec.version_args)
    presentes, faltan = _capabilities(spec, ruta)
    error = ''
    if codigo != 0:
        error = '%s --version failed: %s' % (ruta, version or 'exit %d' % codigo)
    info = ToolInfo(
        name=name,
        path=ruta,
        version=version,
        ok=(codigo == 0),
        error=error,
        capabilities=presentes,
        missing_capabilities=faltan,
        packages=spec.packages,
        bundled=_is_bundled(name, ruta),
    )
    _PROBE_CACHE[clave] = info
    return info


def _os_release() -> Dict[str, str]:
    '''Minimal ``/etc/os-release`` parse (``ID``/``ID_LIKE``).'''
    datos: Dict[str, str] = {}
    try:
        with open('/etc/os-release', encoding='utf-8', errors='replace') as fichero:
            for linea in fichero:
                clave, _, valor = linea.strip().partition('=')
                if clave:
                    datos[clave] = valor.strip('"')
    except OSError:
        return {}
    return datos


def distro_family() -> str:
    '''``arch``/``debian`` style family, or '' when it cannot be told.'''
    datos = _os_release()
    valores = [datos.get('ID', '')] + datos.get('ID_LIKE', '').split()
    for valor in valores:
        valor = valor.lower()
        if valor in ('arch', 'manjaro', 'endeavouros'):
            return 'arch'
        if valor in ('debian', 'ubuntu', 'linuxmint', 'pop', 'raspbian'):
            return 'debian'
    return ''


def _package_hint(packages: Tuple[Tuple[str, str], ...]) -> str:
    '''``Arch: wit, Debian: wit`` for *packages* (all families listed).'''
    partes = []
    for familia, paquete in packages:
        if not paquete:
            continue
        partes.append('%s: %s' % (familia.capitalize(), paquete))
    return ', '.join(partes)


def install_hint(name: str) -> str:
    '''Package names that provide *name* on the detected distribution.'''
    spec = TOOLSPECS[name]
    familia = distro_family()
    propio = spec.package_for(familia)
    if propio:
        return '%s (%s)' % (propio, familia.capitalize())
    return _package_hint(spec.packages)


def require(name: str, path: Optional[str] = None) -> str:
    '''Resolved path of *name*, raising `ToolNotAvailable` when missing.'''
    ruta = find(name) if path is None else path
    if tool_available(ruta):
        return ruta
    spec = TOOLSPECS[name]
    raise ToolNotAvailable(
        '%s is not available (%s); install %s'
        % (name, spec.summary, install_hint(name)))


def missing() -> Tuple[str, ...]:
    '''Names of the tools that are not installed.'''
    return tuple(nombre for nombre in TOOLSPECS if not find(nombre))


def diagnostics(toolchain: Optional[Toolchain] = None) -> str:
    '''Human-readable report of every tool and its required subcommands.

    Used by tests and by support requests: it names the missing command, the
    package that ships it for the detected distribution and any subcommand the
    installed build does not provide.
    '''
    lineas = []
    for nombre in TOOLSPECS:
        ruta = toolchain.path(nombre) if toolchain is not None else find(nombre)
        info = discover(nombre, ruta)
        if not info.path:
            lineas.append('%s: missing; install %s'
                          % (nombre, install_hint(nombre)))
            continue
        detalle = info.version or 'unknown version'
        if info.bundled:
            detalle += ', bundled'
        lineas.append('%s: %s (%s)' % (nombre, info.path, detalle))
        if info.error:
            lineas.append('  error: %s' % info.error)
        if info.missing_capabilities:
            lineas.append('  missing commands: %s; install %s'
                          % (', '.join(info.missing_capabilities),
                             install_hint(nombre)))
    return '\n'.join(lineas)


# --------------------------------------------------------------- exit codes

def is_success(returncode: int) -> bool:
    '''True when a wiimms exit code means the job finished (warnings are ok).'''
    return 0 <= int(returncode) <= WARNING_MAX


def describe_exit(returncode: int) -> str:
    '''Text for a wiimms/wit/wwt exit code (``unknown`` outside the table).'''
    try:
        codigo = int(returncode)
    except (TypeError, ValueError):
        return 'unknown exit code'
    texto = EXIT_CODES.get(codigo)
    if texto is None:
        return 'unknown exit code %d' % codigo
    return 'exit code %d (%s)' % (codigo, texto)


# ------------------------------------------------------------------ parsers

def _to_gib_mib(text: str) -> float:
    '''GiB from a MiB integer string, rounded to 2 decimals.'''
    try:
        return round(float(text) / _MIB_PER_GIB, 2)
    except (TypeError, ValueError):
        return 0.0


def _to_float(text: str) -> float:
    '''Float from a ``1.5G``/``1,5`` legacy size, or 0.0.'''
    limpio = str(text).replace(',', '.').replace('G', '').strip()
    try:
        return float(limpio)
    except (TypeError, ValueError):
        return 0.0


def parse_listing(lines: Sequence[str]) -> Tuple[ListedGame, ...]:
    '''Parse the games of ``wwt -H -l ls`` (legacy wrapper lines also work).

    ``wwt`` prints ``<ID6> <size MiB> <region4> <title>``; the retired
    ``wiithon_wrapper`` printed ``<ID6>;@;<title>;@;<size GiB>``.  Header,
    footer and separator lines are skipped, as is anything that does not start
    with a six-character IDGAME.
    '''
    juegos: List[ListedGame] = []
    for bruto in lines:
        linea = (bruto or '').rstrip('\r\n')
        if not linea.strip():
            continue
        if linea.lstrip().startswith(_LIST_HEADER):
            continue
        legado = _LEGACY_LIST_LINE.match(linea.strip())
        if legado is not None:
            juegos.append(ListedGame(
                idgame=legado.group('id'),
                title=legado.group('title'),
                size_gb=_to_float(legado.group('size')),
            ))
            continue
        actual = _LIST_LINE.match(linea)
        if actual is None:
            continue
        titulo = actual.group('title').strip()
        if not titulo:
            continue
        if actual.group('region') is None and _REGION_ONLY.match(titulo):
            # ``ID6  4608 EUR``: a region without title is not a usable row.
            continue
        juegos.append(ListedGame(
            idgame=actual.group('id'),
            title=titulo,
            size_gb=_to_gib_mib(actual.group('size')),
        ))
    return tuple(juegos)


def parse_space(lines: Sequence[str]) -> Optional[WbfsSpace]:
    '''Parse the line of ``wwt -H df`` (legacy ``used;@;free;@;total`` too).

    ``wwt`` prints ``total used NN% free used/total path`` with sizes in MiB;
    the retired ``wiithon_wrapper df`` printed three GB values separated by
    ``;@;``.  Returns ``None`` when no size line could be read.
    '''
    for bruto in lines:
        linea = (bruto or '').rstrip('\r\n')
        if not linea.strip():
            continue
        actual = _SPACE_LINE.match(linea)
        if actual is not None:
            return WbfsSpace(
                used_gb=_to_gib_mib(actual.group('used')),
                free_gb=_to_gib_mib(actual.group('free')),
                total_gb=_to_gib_mib(actual.group('total')),
            )
        if ';@;' in linea:
            partes = [parte.strip() for parte in linea.split(';@;')]
            if len(partes) == 3:
                return WbfsSpace(
                    used_gb=_to_float(partes[0]),
                    free_gb=_to_float(partes[1]),
                    total_gb=_to_float(partes[2]),
                )
    return None


# ------------------------------------------------------------- argv builders

def _escape_subst(name: str) -> str:
    '''Quote ``%`` for the wwt ``-d``/name substitution mini-language.'''
    return str(name).replace('%', '%%')


def list_command(wwt: str, device: str) -> Tuple[str, ...]:
    '''``wwt -p <device> -H -l ls``: machine-readable game list.'''
    return (wwt, '-p', device, '-H', '-l', 'ls')


def space_command(wwt: str, device: str) -> Tuple[str, ...]:
    '''``wwt -p <device> -H df``: one size line, sizes in MiB.'''
    return (wwt, '-p', device, '-H', 'df')


def add_command(wwt: str, device: str, image: str) -> Tuple[str, ...]:
    '''``wwt -p <device> -qP add <image>`` (ISO, WBFS and WDF sources).'''
    return (wwt, '-p', device, '-qP', 'add', image)


def remove_command(wwt: str, device: str, idgame: str) -> Tuple[str, ...]:
    '''``wwt -p <device> -q rm <ID6>``.'''
    return (wwt, '-p', device, '-q', 'rm', idgame)


def set_title_command(wwt: str, device: str, idgame: str,
                      title: str) -> Tuple[str, ...]:
    '''``wwt ... settitle <ID6>=<title>`` (the title is stored verbatim).'''
    return (wwt, '-p', device, '-q', 'settitle', '%s=%s' % (idgame, title))


def rename_id_command(wwt: str, device: str, old_id: str,
                      new_id: str) -> Tuple[str, ...]:
    '''``wwt ... rename <OLD>=<NEW>``: change the IDGAME of one disc.'''
    return (wwt, '-p', device, '-q', 'rename', '%s=%s' % (old_id, new_id))


_EXTRACT_FLAGS = {'iso': '--iso', 'wbfs': '--wbfs', 'wdf': '--wdf'}


def extract_command(wwt: str, device: str, idgame: str, name: str,
                    output_format: str = 'iso',
                    destination: str = '.') -> Tuple[str, ...]:
    '''Extract one disc to ``<destination>/<name>``.

    ``name`` is passed as the ``ID6=name`` parameter, so the caller keeps
    control of the file name (the repository predicts it before writing);
    ``-D`` makes wwt create the parent folders of a nested layout.  The name
    must carry its extension: wwt does not add one to an explicit name.
    '''
    flag = _EXTRACT_FLAGS.get(output_format)
    if flag is None:
        raise ValueError('unsupported extraction format: %s' % output_format)
    return (wwt, '-p', device, '-qP', 'extract', flag, '-D', destination,
            '%s=%s' % (idgame, _escape_subst(name)))


def format_command(wwt: str, device: str, force: bool = False) -> Tuple[str, ...]:
    '''``wwt -q format <device> --force``: erase and initialise a WBFS.

    Formatting always needs an explicit ``force=True`` from the caller (the UI
    confirmation) and a protected target: an absolute path that is either a
    ``/dev`` node or an existing image file.  Anything else is rejected here,
    not by the tool.
    '''
    if force is not True:
        raise ValueError('formatting requires explicit confirmation (force=True)')
    if not device:
        raise ValueError('a device is required for formatting')
    if not os.path.isabs(device):
        raise ValueError('refusing to format a relative path: %s' % device)
    limpio = device.rstrip('/') or '/'
    if limpio in _FORBIDDEN_FORMAT_TARGETS:
        raise ValueError('refusing to format %s' % device)
    if not limpio.startswith('/dev/') and not os.path.isfile(limpio):
        raise ValueError(
            'refusing to format %s: not a /dev device or image file' % device)
    return (wwt, '-q', 'format', device, '--force')


def wit_copy_command(wit: str, origin: str, output: str,
                     overwrite: bool = False) -> Tuple[str, ...]:
    '''``wit -qP [-o] copy <origin> -d <output>``.

    *output* is the full destination path (wit derives the format from the
    extension), so the name prediction of the repository stays valid.
    '''
    partes = [wit, '-qP']
    if overwrite:
        partes.append('-o')
    partes += ['copy', origin, '-d', output]
    return tuple(partes)


def clone_commands(wwt: str, source: str, idgame: str, target: str,
                   temp_dir: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    '''Two wwt commands that copy one disc between WBFS partitions.

    wwt has no partition-to-partition copy, so the disc is extracted to a
    throw-away WDF and added to the target.  The caller owns *temp_dir* and is
    responsible for removing it afterwards.
    '''
    wdf = os.path.join(temp_dir, '%s.wdf' % idgame)
    extraer = extract_command(wwt, source, idgame,
                              '%s.wdf' % idgame, 'wdf', temp_dir)
    anadir = add_command(wwt, target, wdf)
    return extraer, anadir
