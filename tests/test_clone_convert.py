#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Task-layer tests for 1:1 clones and ISO/WBFS/WDF conversions.

The bundled tools cannot run without hardware/``make compile``, so the write
helpers are driven against fake helpers: what matters here is the argument
layout, the pre-checks (partition type, duplicate IDGAME, free space, existing
output, missing tool), progress and cancellation, and the library rows the
clone leaves behind.
'''

import os
import threading
import time

import pytest

from wiithon_ng.core import config
from wiithon_ng import repository, tasks
from wiithon_ng.progress import parse_progress
from wiithon_ng.tasks import (
    Invocation, JobKind, Task, TaskManager, TaskStatus, Toolchain,
    ToolUnavailable, build_invocation, clone_task, convert_task, require_tool,
    tool_available,
)
from wiithon_ng.core.wiitdb_schema import Juego, Particion

SOURCE = '/dev/source1'
TARGET = '/dev/target1'
IDGAME = 'RABC12'
TITLE = 'My Game'
GAME = repository.GameInfo(IDGAME, TITLE, 2.0, SOURCE)

TOOLCHAIN = Toolchain(
    wbfs_app='/tools/wiithon_wrapper',
    wbfs_file='/tools/wiithon_wbfs_file',
    wwt='/tools/wiithon_wwt',
    wdf_to_iso='/tools/wiithon_wdf2iso',
    iso_to_wdf='/tools/wiithon_iso2wdf',
)


@pytest.fixture(autouse=True)
def biblioteca_vacia(empty_library):
    '''Every test starts from a freshly created, empty library.'''
    return empty_library


# ------------------------------------------------------------------- helpers

def _seed_library(source_kind='wbfs', target_kind='wbfs',
                  target_free=9.0, size=2.0):
    '''Store one source game plus an empty target partition.'''
    with repository._session() as session:
        origen = Particion([SOURCE, source_kind, '1G', '9G', '10G', 'Src', ''])
        destino = Particion([TARGET, target_kind, '1G',
                             '%.1fG' % target_free, '10G', 'Dst', ''])
        session.add_all([origen, destino])
        session.flush()
        juego = Juego([IDGAME, TITLE, '%.2f' % size])
        juego.particion = origen
        session.add(juego)


def _wii_header(idgame=IDGAME, title=TITLE, magic=repository.WII_MAGIC):
    '''Minimal Wii disc header (ID at 0x00, magic at 0x18, title at 0x20).'''
    cabecera = bytearray(0x60)
    cabecera[0:6] = idgame.encode('ascii')
    cabecera[0x18:0x1C] = magic.to_bytes(4, 'big')
    texto = title.encode('utf-8')
    cabecera[0x20:0x20 + len(texto)] = texto
    return bytes(cabecera)


def _iso(tmp_path, idgame=IDGAME, title=TITLE,
         magic=repository.WII_MAGIC, name='game.iso'):
    ruta = tmp_path / name
    ruta.write_bytes(_wii_header(idgame, title, magic))
    return ruta


def _wbfs(tmp_path, idgame=IDGAME, title=TITLE,
          magic=repository.WII_MAGIC, name='game.wbfs'):
    ruta = tmp_path / name
    cabecera = b'WBFS' + b'\0' * 4 + bytes((9, 6, 0, 0))
    ruta.write_bytes(cabecera + b'\0' * (0x200 - len(cabecera))
                     + _wii_header(idgame, title, magic))
    return ruta


def _wdf(tmp_path, idgame=IDGAME, name='game.wdf'):
    ruta = tmp_path / name
    datos = bytearray(0x100)
    datos[0:len(repository._WDF_MAGIC)] = repository._WDF_MAGIC
    datos[repository._WDF_ID_OFFSET:repository._WDF_ID_OFFSET + 6] = \
        idgame.encode('ascii')
    ruta.write_bytes(bytes(datos))
    return ruta


def _wait_until(predicado, timeout=5.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        if predicado():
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


@pytest.fixture()
def herramientas(monkeypatch, tmp_path):
    '''Point every bundled helper at an executable stub.'''
    rutas = {}
    for atributo in ('WBFS_APP', 'WBFS_FILE', 'ISO_TO_WDF', 'WDF_TO_ISO'):
        ruta = tmp_path / ('tool_%s.sh' % atributo.lower())
        ruta.write_text('#!/bin/sh\nexit 0\n')
        ruta.chmod(0o755)
        monkeypatch.setattr(config, atributo, str(ruta))
        rutas[atributo] = str(ruta)
    return rutas


@pytest.fixture()
def destino_seguro(monkeypatch):
    '''Deterministic destination: ext4 with plenty of free space.'''
    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'ext4')
    monkeypatch.setattr(repository, '_free_bytes',
                        lambda _path: 64 * 1024 ** 3)


# -------------------------------------------------------------- clone checks

def test_clone_target_accepts_a_wbfs_source_and_target():
    _seed_library()

    objetivo = repository.clone_target(GAME, TARGET)

    assert objetivo.ok is True
    assert objetivo.source == SOURCE
    assert objetivo.target == TARGET
    assert objetivo.source_kind == 'wbfs'
    assert objetivo.target_kind == 'wbfs'
    assert objetivo.required_bytes == 2 * 1024 ** 3
    assert objetivo.free_bytes == 9 * 1024 ** 3
    assert objetivo.errors == ()
    assert objetivo.warnings == ()


def test_clone_target_rejects_a_full_target():
    _seed_library(target_free=0.5)

    objetivo = repository.clone_target(GAME, TARGET)

    assert objetivo.ok is False
    assert 'Not enough free space to clone' in objetivo.message


def test_clone_target_rejects_a_fat32_target():
    _seed_library(target_kind='fat32')

    objetivo = repository.clone_target(GAME, TARGET)

    assert objetivo.ok is False
    assert 'format it as WBFS first' in objetivo.message


def test_clone_target_rejects_a_fat32_source():
    _seed_library(source_kind='fat32')

    objetivo = repository.clone_target(GAME, TARGET)

    assert objetivo.ok is False
    assert 'FAT32 wbfs/ folder' in objetivo.message


def test_clone_target_rejects_the_same_partition():
    _seed_library()

    objetivo = repository.clone_target(GAME, SOURCE)

    assert objetivo.ok is False
    assert 'same' in objetivo.message


def test_clone_target_rejects_an_existing_idgame():
    _seed_library()
    with repository._session() as session:
        destino = session.query(Particion).filter(
            Particion.device == TARGET).first()
        juego = Juego([IDGAME, 'Old copy', '2.0'])
        juego.particion = destino
        session.add(juego)

    objetivo = repository.clone_target(GAME, TARGET)

    assert objetivo.ok is False
    assert objetivo.existing is True
    assert 'already in %s' % TARGET in objetivo.message


def test_clone_target_rejects_an_unknown_partition():
    _seed_library()

    objetivo = repository.clone_target(GAME, '/dev/missing')

    assert objetivo.ok is False
    assert 'not in the library' in objetivo.message


def test_clone_target_warns_when_the_size_is_unknown():
    _seed_library(size=0.0)

    objetivo = repository.clone_target(GAME, TARGET)

    assert objetivo.ok is True
    assert objetivo.required_bytes == 0
    assert objetivo.warnings
    assert 'not verified' in objetivo.warnings[0]


# ----------------------------------------------------------- clone execution

def test_clone_game_runs_the_wrapper_and_refreshes_the_target(
        fake_tool, monkeypatch, tmp_path):
    _seed_library()
    registro = tmp_path / 'argv'
    herramienta = fake_tool(
        "if 'clonar' in sys.argv:\n"
        "    open(%r, 'w').write('\\n'.join(sys.argv[1:]))\n"
        "    print('50;@;0;@;0;@;0', flush=True)\n"
        "    print('FIN;@;0;@;0;@;0', flush=True)\n"
        "elif 'ls' in sys.argv:\n"
        "    print('RABC12;@;My Game;@;2.0')\n" % str(registro))
    monkeypatch.setattr(config, 'WBFS_APP', herramienta)
    progreso = []

    resultado = repository.clone_game(
        GAME, TARGET, on_progress=progreso.append)

    assert registro.read_text().splitlines() == [
        '-p', SOURCE, 'clonar', IDGAME, TARGET]
    assert resultado.game.idgame == IDGAME
    assert resultado.game.device == TARGET
    assert resultado.source_device == SOURCE
    assert resultado.target_device == TARGET
    assert resultado.refresh_device == TARGET
    assert [valor.percent for valor in progreso] == [50.0, 100.0]
    assert [(j.idgame, j.device) for j in repository.load_games(TARGET)] == [
        (IDGAME, TARGET)]
    assert [j.idgame for j in repository.load_games(SOURCE)] == [IDGAME]
    _assert_lock_released()


def test_clone_cancel_before_start_never_runs_the_helper(
        fake_tool, monkeypatch, tmp_path):
    _seed_library()
    marca = tmp_path / 'ran'
    monkeypatch.setattr(config, 'WBFS_APP', fake_tool(
        'open(%r, "w").close()\n' % str(marca)))
    cancel = threading.Event()
    cancel.set()

    with pytest.raises(repository.RepositoryCancelled) as error:
        repository.clone_game(GAME, TARGET, cancel_event=cancel)

    assert error.value.cancelled is True
    assert not marca.exists()
    assert repository.load_games(TARGET) == []
    _assert_lock_released()


def test_clone_cancel_stops_the_helper_and_rolls_back(
        fake_tool, monkeypatch, tmp_path):
    _seed_library()
    pidfile = tmp_path / 'pid'
    terminado = tmp_path / 'finished'
    monkeypatch.setattr(config, 'WBFS_APP', fake_tool(
        "if 'clonar' in sys.argv:\n"
        "    open(%r, 'w').write(str(os.getpid()))\n"
        "    time.sleep(30)\n"
        "    open(%r, 'w').close()\n"
        % (str(pidfile), str(terminado))))
    cancel = threading.Event()
    errores = []

    def _clonar():
        try:
            repository.clone_game(GAME, TARGET, cancel_event=cancel)
        except BaseException as error:  # noqa: BLE001 - asserted below
            errores.append(error)

    hilo = threading.Thread(target=_clonar, daemon=True)
    hilo.start()
    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())

    cancel.set()
    hilo.join(15)

    assert not hilo.is_alive()
    assert len(errores) == 1
    assert isinstance(errores[0], repository.RepositoryCancelled)
    assert _wait_until(lambda: not _alive(pid))
    assert not terminado.exists()
    assert repository.load_games(TARGET) == []
    _assert_lock_released()


def test_clone_failure_is_reported_and_rolls_back(fake_tool, monkeypatch):
    _seed_library()
    monkeypatch.setattr(config, 'WBFS_APP', fake_tool(
        "if 'clonar' in sys.argv:\n"
        "    print('target is read-only', flush=True)\n"
        "    sys.exit(2)\n"))

    with pytest.raises(repository.RepositoryError) as error:
        repository.clone_game(GAME, TARGET)

    assert not isinstance(error.value, repository.RepositoryCancelled)
    assert 'target is read-only' in str(error.value)
    assert repository.load_games(TARGET) == []
    assert [j.idgame for j in repository.load_games(SOURCE)] == [IDGAME]
    _assert_lock_released()


def test_clone_reports_a_missing_wrapper(monkeypatch, tmp_path):
    _seed_library()
    monkeypatch.setattr(config, 'WBFS_APP',
                        str(tmp_path / 'wiithon_wrapper'))

    with pytest.raises(repository.RepositoryError) as error:
        repository.clone_game(GAME, TARGET)

    assert 'wiithon_wrapper' in str(error.value)
    assert 'not available' in str(error.value)
    assert repository.load_games(TARGET) == []


# ----------------------------------------------------------- convert naming

def test_convert_output_path_follows_the_tool_rules(tmp_path):
    iso = _iso(tmp_path)
    wbfs = _wbfs(tmp_path)
    wdf = _wdf(tmp_path)
    salida = tmp_path / 'out'
    salida.mkdir()
    carpeta = os.path.join(str(salida), '%s [%s]' % (TITLE, IDGAME))

    assert repository.convert_output_path(
        str(iso), 'wbfs', str(salida)) == os.path.join(
            carpeta, '%s.wbfs' % IDGAME)
    assert repository.convert_output_path(
        str(wbfs), 'iso', str(salida)) == os.path.join(
            carpeta, '%s.iso' % IDGAME)
    assert repository.convert_output_path(
        str(iso), 'wdf', str(salida)) == os.path.join(
            str(salida), 'game.wdf')
    assert repository.convert_output_path(
        str(wdf), 'iso', str(salida)) == os.path.join(
            str(salida), 'game.iso')


def test_convert_output_path_rejects_a_directory_ending_with_the_extension(
        tmp_path):
    iso = _iso(tmp_path)

    with pytest.raises(repository.RepositoryError) as error:
        repository.convert_output_path(
            str(iso), 'wbfs', os.path.join(str(tmp_path), 'out.wbfs'))

    assert 'ends with .wbfs' in str(error.value)


def test_convert_output_path_rejects_unsupported_pairs(tmp_path):
    wbfs = _wbfs(tmp_path)
    wdf = _wdf(tmp_path)

    for origen, destino in ((wbfs, 'wdf'), (wdf, 'wbfs')):
        with pytest.raises(repository.RepositoryError):
            repository.convert_output_path(str(origen), destino,
                                           str(tmp_path))

    objetivo = repository.convert_target(str(wbfs), 'wdf', str(tmp_path))
    assert objetivo.ok is False
    assert objetivo.predictable is False
    assert 'Cannot convert' in objetivo.message


# ---------------------------------------------------------- convert pre-checks

def test_convert_target_flags_an_existing_file(tmp_path, herramientas,
                                               destino_seguro):
    iso = _iso(tmp_path)
    salida = tmp_path / 'out'
    salida.mkdir()
    previsto = repository.convert_output_path(str(iso), 'wbfs', str(salida))
    os.makedirs(os.path.dirname(previsto), exist_ok=True)
    open(previsto, 'wb').close()

    rechazado = repository.convert_target(str(iso), 'wbfs', str(salida))
    permitido = repository.convert_target(
        str(iso), 'wbfs', str(salida), overwrite=True)

    assert rechazado.ok is False
    assert rechazado.existing is True
    assert 'already exists' in rechazado.message
    assert permitido.ok is True
    assert permitido.path == previsto


def test_convert_target_reports_insufficient_space(tmp_path, herramientas,
                                                   destino_seguro, monkeypatch):
    monkeypatch.setattr(repository, '_free_bytes',
                        lambda _path: 1024 ** 3)
    wbfs = _wbfs(tmp_path)
    salida = tmp_path / 'out'
    salida.mkdir()

    objetivo = repository.convert_target(str(wbfs), 'iso', str(salida))

    assert objetivo.ok is False
    assert 'Not enough free space' in objetivo.message


def test_convert_target_applies_the_fat_limit(tmp_path, herramientas,
                                              destino_seguro, monkeypatch):
    monkeypatch.setattr(repository, '_filesystem_of', lambda _path: 'vfat')
    wbfs = _wbfs(tmp_path)
    salida = tmp_path / 'out'
    salida.mkdir()

    objetivo = repository.convert_target(str(wbfs), 'iso', str(salida))

    assert objetivo.ok is False
    assert '4 GiB' in objetivo.message


def test_convert_target_rejects_a_non_wii_image(tmp_path, herramientas,
                                                destino_seguro):
    malo = _iso(tmp_path, magic=0)
    salida = tmp_path / 'out'
    salida.mkdir()

    objetivo = repository.convert_target(str(malo), 'wbfs', str(salida))

    assert objetivo.ok is False
    assert 'not a Wii image' in objetivo.message


def test_convert_target_requires_an_existing_folder(tmp_path, herramientas,
                                                    destino_seguro):
    iso = _iso(tmp_path)

    objetivo = repository.convert_target(
        str(iso), 'wbfs', str(tmp_path / 'missing'))

    assert objetivo.ok is False
    assert 'Destination folder does not exist' in objetivo.message


def test_convert_target_reports_a_missing_iso2wdf(tmp_path, herramientas,
                                                  destino_seguro, monkeypatch):
    monkeypatch.setattr(config, 'ISO_TO_WDF',
                        str(tmp_path / 'wiithon_iso2wdf'))
    iso = _iso(tmp_path)
    salida = tmp_path / 'out'
    salida.mkdir()

    objetivo = repository.convert_target(str(iso), 'wdf', str(salida))

    assert objetivo.ok is False
    assert 'wiithon_iso2wdf' in objetivo.message
    assert 'not available' in objetivo.message

    with pytest.raises(repository.RepositoryError) as error:
        repository.convert_image(str(iso), 'wdf', str(salida))
    assert 'not available' in str(error.value)


# -------------------------------------------------------- convert execution

def test_convert_iso_to_wdf_creates_the_file(fake_tool, monkeypatch,
                                             tmp_path, herramientas,
                                             destino_seguro):
    iso = _iso(tmp_path)
    salida = tmp_path / 'out'
    salida.mkdir()
    registro = tmp_path / 'argv'
    esperado = os.path.join(str(salida), 'game.wdf')
    monkeypatch.setattr(config, 'ISO_TO_WDF', fake_tool(
        "open(%r, 'w').write('\\n'.join(sys.argv[1:]))\n"
        "destino = sys.argv[sys.argv.index('-d') + 1]\n"
        "open(destino, 'wb').write(b'wdf')\n"
        "print('50;@;0;@;0;@;0', flush=True)\n" % str(registro)))
    progreso = []

    resultado = repository.convert_image(
        str(iso), 'wdf', str(salida), on_progress=progreso.append)

    assert resultado.path == esperado
    assert resultado.target_format == 'wdf'
    assert resultado.size_bytes == 3
    assert open(esperado, 'rb').read() == b'wdf'
    assert registro.read_text().splitlines() == [
        '-oP', str(iso), '-d', esperado]
    assert [valor.percent for valor in progreso] == [50.0]
    _assert_lock_released()


def test_convert_wbfs_to_iso_creates_the_preselected_name(
        fake_tool, monkeypatch, tmp_path, herramientas, destino_seguro):
    wbfs = _wbfs(tmp_path)
    salida = tmp_path / 'out'
    salida.mkdir()
    esperado = repository.convert_output_path(str(wbfs), 'iso', str(salida))
    carpeta = os.path.dirname(esperado)
    nombre = os.path.basename(esperado)
    monkeypatch.setattr(config, 'WBFS_FILE', fake_tool(
        "carpeta, nombre = %r, %r\n"
        "os.makedirs(carpeta, exist_ok=True)\n"
        "open(os.path.join(carpeta, nombre), 'wb').write(b'iso')\n"
        % (carpeta, nombre)))

    resultado = repository.convert_image(str(wbfs), 'iso', str(salida))

    assert resultado.path == esperado
    assert open(esperado, 'rb').read() == b'iso'


def test_convert_failure_removes_the_partial_output(fake_tool, monkeypatch,
                                                    tmp_path, herramientas,
                                                    destino_seguro):
    iso = _iso(tmp_path)
    salida = tmp_path / 'out'
    salida.mkdir()
    esperado = os.path.join(str(salida), 'game.wdf')
    monkeypatch.setattr(config, 'ISO_TO_WDF', fake_tool(
        "destino = sys.argv[sys.argv.index('-d') + 1]\n"
        "open(destino, 'wb').write(b'part')\n"
        "print('conversion failed', flush=True)\n"
        "sys.exit(1)\n"))

    with pytest.raises(repository.RepositoryError) as error:
        repository.convert_image(str(iso), 'wdf', str(salida))

    assert 'conversion failed' in str(error.value)
    assert not os.path.exists(esperado)
    _assert_lock_released()


def test_convert_cancel_stops_the_helper(fake_tool, monkeypatch, tmp_path,
                                         herramientas, destino_seguro):
    iso = _iso(tmp_path)
    salida = tmp_path / 'out'
    salida.mkdir()
    pidfile = tmp_path / 'pid'
    terminado = tmp_path / 'finished'
    monkeypatch.setattr(config, 'ISO_TO_WDF', fake_tool(
        "open(%r, 'w').write(str(os.getpid()))\n"
        "time.sleep(30)\n"
        "open(%r, 'w').close()\n" % (str(pidfile), str(terminado))))
    cancel = threading.Event()
    errores = []

    def _convertir():
        try:
            repository.convert_image(str(iso), 'wdf', str(salida),
                                     cancel_event=cancel)
        except BaseException as error:  # noqa: BLE001 - asserted below
            errores.append(error)

    hilo = threading.Thread(target=_convertir, daemon=True)
    hilo.start()
    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())

    cancel.set()
    hilo.join(15)

    assert not hilo.is_alive()
    assert len(errores) == 1
    assert isinstance(errores[0], repository.RepositoryCancelled)
    assert _wait_until(lambda: not _alive(pid))
    assert not terminado.exists()
    assert not os.path.exists(os.path.join(str(salida), 'game.wdf'))
    _assert_lock_released()


# ------------------------------------------------------------ task-layer API

def test_convert_task_can_request_overwrite():
    invocacion = build_invocation(
        TOOLCHAIN, JobKind.CONVERT,
        ('/tmp/game.wbfs', 'iso', '/tmp/out', True))

    assert invocacion == Invocation(
        ('/tools/wiithon_wbfs_file', '-w', '/tmp/game.wbfs', 'convert',
         '/tmp/out'))


def test_convert_task_rejects_an_unknown_target_format():
    with pytest.raises(tasks.UnsupportedOperation):
        convert_task('/tmp/game.iso', 'rar', '/tmp/out')


def test_clone_task_locks_both_partitions_and_hints_the_target():
    tarea = clone_task(SOURCE, IDGAME, TARGET)

    assert tarea.device == TARGET
    assert tarea.lock_devices == (TARGET, SOURCE)
    assert tarea.refresh_devices == (TARGET,)
    assert Task(JobKind.CONVERT, ('a.iso', 'wbfs', '/tmp', False))\
        .refresh_devices == ()


def test_a_clone_holds_its_source_and_target(fake_tool, tmp_path):
    registro = tmp_path / 'log'
    herramienta = fake_tool(
        "with open(%r, 'a') as f:\n"
        "    f.write(('clone' if 'clonar' in sys.argv else 'list')"
        " + '-start\\n')\n"
        "time.sleep(0.2)\n"
        "with open(%r, 'a') as f:\n"
        "    f.write(('clone' if 'clonar' in sys.argv else 'list')"
        " + '-end\\n')\n" % (str(registro), str(registro)))
    toolchain = Toolchain(herramienta, herramienta, herramienta,
                          herramienta, herramienta)
    manager = TaskManager(toolchain, max_workers=2)

    manager.submit(clone_task(SOURCE, IDGAME, TARGET))
    manager.submit(Task(JobKind.LIST, (SOURCE,)))

    assert manager.wait_for_idle(15)
    assert registro.read_text().splitlines() == [
        'clone-start', 'clone-end', 'list-start', 'list-end']
    manager.shutdown()


def test_a_task_with_a_missing_tool_fails_clearly(fake_tool, tmp_path):
    herramienta = fake_tool('sys.exit(0)\n')
    ausente = str(tmp_path / 'wiithon_iso2wdf')
    toolchain = Toolchain(herramienta, herramienta, herramienta,
                          herramienta, ausente)
    manager = TaskManager(toolchain, max_workers=1)
    origen = _iso(tmp_path)

    tarea = manager.submit(
        Task(JobKind.CONVERT, (str(origen), 'wdf', str(tmp_path))))

    assert manager.wait_for_idle(10)
    assert tarea.status is TaskStatus.FAILED
    assert 'wiithon_iso2wdf' in tarea.error
    assert 'not available' in tarea.error
    manager.shutdown()


def test_tool_availability_covers_the_wdf_helpers(fake_tool, tmp_path):
    assert tool_available('/nonexistent/wiithon_wwt') is False
    assert tool_available(str(tmp_path / 'wiithon_wdf2iso')) is False
    wwt = fake_tool('sys.exit(0)\n', name='wiithon_wwt')
    assert tool_available(wwt) is True
    assert require_tool(wwt) == wwt

    with pytest.raises(ToolUnavailable) as error:
        require_tool(str(tmp_path / 'wiithon_wdf2iso'))
    assert 'wiithon_wdf2iso' in str(error.value)
    assert 'make compile' in str(error.value)


def test_progress_parses_the_bundled_record():
    assert parse_progress('37;@;0;@;2;@;5').percent == 37.0
    assert parse_progress('FIN;@;0;@;0;@;0').percent == 100.0
    assert parse_progress('RABC12;@;My Game;@;2.0') is None
    assert parse_progress('0.0;@;9.0;@;10.0') is None
    assert parse_progress('42%').percent == 42.0
