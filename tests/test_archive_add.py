#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Tests for unpacking RAR/7z archives and adding their images.

A real archive is written as a ZIP and renamed ``.rar``; a small executable
stand-in for the extractor unpacks it with ``zipfile``.  That keeps the tests
independent from ``bsdtar``/``unrar`` binaries while still exercising the real
tool detection, argument layout, temporary folder, progress and cancellation
paths.  The ``bsdtar`` backend (the default one) is covered explicitly at the
end of the module.
'''

import os
import threading
import time
import zipfile

import pytest

from wiithon_ng.core import config
import wbfs_stub
from wiithon_ng import archive, repository
from wiithon_ng.tasks import (
    JobKind, TaskManager, TaskStatus, Toolchain,
)

DEVICE = '/dev/fake1'
IDGAME = 'RAAA01'
OTHER_IDGAME = 'RBBB02'
THIRD_IDGAME = 'RCCC03'

pytestmark = pytest.mark.usefixtures('empty_library')


# ------------------------------------------------------------------- helpers

def _seed_partition(device=DEVICE, kind='wbfs', free='9G'):
    with repository._session() as session:
        from wiithon_ng.core.wiitdb_schema import Particion
        session.add(Particion([device, kind, '1G', free, '10G', 'Fake', '']))


def _seed_existing_game(idgame):
    with repository._session() as session:
        from wiithon_ng.core.wiitdb_schema import Juego, Particion
        particion = session.query(Particion).filter(
            Particion.device == DEVICE).one()
        juego = Juego([idgame, 'Existing', '1.0'])
        juego.particion = particion
        session.add(juego)


def _wii_header(idgame):
    return (idgame.encode('ascii') + b'\0' * 18
            + repository.WII_MAGIC.to_bytes(4, 'big') + b'\0' * 4)


def _iso_bytes(idgame):
    return _wii_header(idgame)


def _wbfs_bytes(idgame):
    cabecera = b'WBFS' + b'\0' * 4 + bytes((9, 6, 0, 0))
    return cabecera + b'\0' * (0x200 - len(cabecera)) + _wii_header(idgame)


def _wdf_bytes(idgame):
    datos = bytearray(0x100)
    datos[0:len(repository._WDF_MAGIC)] = repository._WDF_MAGIC
    datos[repository._WDF_ID_OFFSET:repository._WDF_ID_OFFSET + 6] = \
        idgame.encode('ascii')
    return bytes(datos)


def _zip_archive(tmp_path, entries, name='games.rar'):
    ruta = tmp_path / name
    with zipfile.ZipFile(str(ruta), 'w') as fichero:
        for miembro, datos in entries:
            fichero.writestr(miembro, datos)
    return str(ruta)


def _unrar_tool(fake_tool, body=None):
    '''Executable fake unrar plus the ArchiveTool wrapper pointing at it.'''
    if body is None:
        body = (
            "import zipfile\n"
            "args = sys.argv[1:]\n"
            "if args[0] == 'lb':\n"
            "    with zipfile.ZipFile(args[-1]) as z:\n"
            "        print('\\n'.join(z.namelist()))\n"
            "    sys.exit(0)\n"
            "with zipfile.ZipFile(args[-2]) as z:\n"
            "    z.extractall(args[-1])\n"
            "print('50%', flush=True)\n"
            "print('100%', flush=True)\n")
    ruta = fake_tool(body, name='fake_unrar.py')
    return archive.ArchiveTool(name='fake_unrar', path=ruta, kind='unrar')


def _assert_lock_released():
    assert repository._write_lock.acquire(timeout=2)
    repository._write_lock.release()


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


# ---------------------------------------------------------------- happy path

def test_add_archive_unpacks_nested_images_and_adds_them(
        fake_tool, monkeypatch, tmp_path):
    _seed_partition()
    wbfs_stub.install(fake_tool, monkeypatch, tmp_path / 'state.json')
    herramienta = _unrar_tool(fake_tool)
    rar = _zip_archive(tmp_path, (
        ('nested/game1.iso', _iso_bytes(IDGAME)),
        ('deep/inner/game2.wbfs', _wbfs_bytes(OTHER_IDGAME)),
        ('deep/third/game3.wdf', _wdf_bytes(THIRD_IDGAME)),
        ('readme.txt', b'not an image'),
    ))
    temp_parent = tmp_path / 'tmp'
    progreso = []

    resultado = repository.add_archive(
        DEVICE, rar, tool=herramienta, temp_parent=str(temp_parent),
        on_progress=progreso.append)

    assert resultado.ok is True
    assert resultado.archive == rar
    assert resultado.tool == 'fake_unrar'
    assert len(resultado.images) == 3
    assert {juego.idgame for juego in resultado.added} == {
        IDGAME, OTHER_IDGAME, THIRD_IDGAME}
    assert resultado.skipped == ()
    assert resultado.errors == ()
    assert resultado.cancelled is False
    assert resultado.refresh_device == DEVICE
    assert {juego.idgame for juego in repository.load_games(DEVICE)} == {
        IDGAME, OTHER_IDGAME, THIRD_IDGAME}
    assert sorted(wbfs_stub.idgames(tmp_path / 'state.json', DEVICE)) == [
        IDGAME, OTHER_IDGAME, THIRD_IDGAME]
    # The throw-away folder is removed and never leaks into the target.
    assert list(temp_parent.iterdir()) == []
    assert 50.0 in [p.percent for p in progreso]
    assert any(p.message.startswith('Adding game1.iso') for p in progreso)
    assert progreso[-1].percent == 100.0
    assert progreso[-1].message == 'Added 3 of 3 image(s)'
    _assert_lock_released()


def test_archive_tools_find_unrar_and_7z_on_path(monkeypatch, tmp_path):
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    for nombre in ('unrar', '7z'):
        ruta = bin_dir / nombre
        ruta.write_text('#!/bin/sh\nexit 0\n')
        ruta.chmod(0o755)
    monkeypatch.setattr(config, 'UNRAR_APP', str(tmp_path / 'wiithon_unrar'))
    monkeypatch.setenv('PATH', str(bin_dir))

    herramientas = repository.archive_tools()

    assert [herramienta.name for herramienta in herramientas] == [
        'unrar', '7z']
    assert [herramienta.kind for herramienta in herramientas] == [
        'unrar', '7z']
    assert archive.resolve_tool().name == 'unrar'


def test_archive_images_lists_only_supported_members(fake_tool, tmp_path):
    rar = _zip_archive(tmp_path, (
        ('nested/game1.iso', _iso_bytes(IDGAME)),
        ('deep/OTHER.ISO', _iso_bytes(OTHER_IDGAME)),
        ('readme.txt', b'not an image'),
    ))
    herramienta = _unrar_tool(fake_tool)

    nombres = repository.archive_images(rar, tool=herramienta)

    assert nombres == ('nested/game1.iso', 'deep/OTHER.ISO')


# ------------------------------------------------------------- error handling

def test_add_archive_reports_a_missing_tool(fake_tool, monkeypatch, tmp_path):
    _seed_partition()
    monkeypatch.setattr(config, 'UNRAR_APP',
                        str(tmp_path / 'wiithon_unrar'))
    vacio = tmp_path / 'empty-bin'
    vacio.mkdir()
    monkeypatch.setenv('PATH', str(vacio))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_archive(DEVICE, rar)

    mensaje = str(error.value)
    assert 'RAR/7z extractor was found' in mensaje
    assert 'install' in mensaje
    assert repository.load_games(DEVICE) == []


def test_add_archive_reports_a_password_protected_archive(
        fake_tool, tmp_path):
    _seed_partition()
    herramienta = _unrar_tool(fake_tool, (
        "print('Enter password for game.iso:', flush=True)\n"
        "sys.exit(3)\n"))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'

    resultado = repository.add_archive(
        DEVICE, rar, tool=herramienta, temp_parent=str(temp_parent))

    assert resultado.ok is False
    assert 'password protected' in resultado.message
    assert resultado.images == ()
    assert list(temp_parent.iterdir()) == []
    assert repository.load_games(DEVICE) == []


def test_add_archive_reports_a_damaged_archive(fake_tool, tmp_path):
    _seed_partition()
    herramienta = _unrar_tool(fake_tool, (
        "print('Cannot open game.rar: CRC failed', flush=True)\n"
        "sys.exit(2)\n"))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'

    resultado = repository.add_archive(
        DEVICE, rar, tool=herramienta, temp_parent=str(temp_parent))

    assert resultado.ok is False
    assert 'damaged' in resultado.message
    assert 'CRC failed' in resultado.message
    assert list(temp_parent.iterdir()) == []
    assert repository.load_games(DEVICE) == []


def test_add_archive_without_images_is_an_error(fake_tool, tmp_path):
    _seed_partition()
    herramienta = _unrar_tool(fake_tool)
    rar = _zip_archive(tmp_path, (('readme.txt', b'nothing to add'),))

    resultado = repository.add_archive(DEVICE, rar, tool=herramienta)

    assert resultado.ok is False
    assert 'does not contain any ISO/WBFS/WDF image' in resultado.message
    assert resultado.added == ()
    assert repository.load_games(DEVICE) == []


def test_add_archive_rejects_a_missing_or_pre_cancelled_archive(
        tmp_path):
    _seed_partition()

    with pytest.raises(repository.RepositoryError) as error:
        repository.add_archive(DEVICE, str(tmp_path / 'missing.rar'))
    assert 'not found' in str(error.value)

    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    cancel = threading.Event()
    cancel.set()

    with pytest.raises(repository.RepositoryCancelled):
        repository.add_archive(DEVICE, rar, cancel_event=cancel)


# ---------------------------------------------------------- duplicates/cancel

def _blocking_wbfs_add(fake_tool, tmp_path):
    '''Fake WBFS writer that reports progress and blocks until killed/released.'''
    pidfile = tmp_path / 'wbfs-pid'
    release = tmp_path / 'wbfs-release'
    finished = tmp_path / 'wbfs-finished'
    calls = tmp_path / 'wbfs-calls'
    ruta = fake_tool(
        "args = sys.argv[1:]\n"
        "if 'ls' in args:\n"
        "    sys.exit(0)\n"
        "if 'df' in args:\n"
        "    print('1.0G;@;8.0G;@;9.0G')\n"
        "    sys.exit(0)\n"
        "if not any(item in args for item in ('add',)):\n"
        "    sys.exit(0)\n"
        "with open(%r, 'a') as fichero:\n"
        "    fichero.write(os.path.basename(args[-1]) + '\\n')\n"
        "with open(%r, 'w') as fichero:\n"
        "    fichero.write(str(os.getpid()))\n"
        "print('25;@;0;@;0;@;0', flush=True)\n"
        "limite = time.time() + 30\n"
        "while not os.path.exists(%r) and time.time() < limite:\n"
        "    time.sleep(0.02)\n"
        "if os.path.exists(%r):\n"
        "    open(%r, 'w').close()\n"
        % (str(calls), str(pidfile), str(release), str(release),
           str(finished)))
    return ruta, pidfile, release, finished, calls


def test_wbfs_add_forwards_cancel_and_progress_to_the_write_command(
        fake_tool, monkeypatch, tmp_path):
    _seed_partition()
    _seed_existing_game(THIRD_IDGAME)
    herramienta, pidfile, release, finished, _calls = _blocking_wbfs_add(
        fake_tool, tmp_path)
    monkeypatch.setenv('WIITHON_NG_WWT', herramienta)
    imagen = tmp_path / 'game.iso'
    imagen.write_bytes(_iso_bytes(IDGAME))
    cancel = threading.Event()
    progress_seen = threading.Event()
    progresos = []

    def _on_progress(progress):
        progresos.append(progress)
        if progress.percent == 25.0:
            progress_seen.set()

    resultados = []

    def _add():
        try:
            resultados.append(repository.add_game(
                DEVICE, str(imagen), cancel_event=cancel,
                on_progress=_on_progress))
        except BaseException as error:  # noqa: BLE001 - asserted below
            resultados.append(error)

    hilo = threading.Thread(target=_add, daemon=True)
    hilo.start()
    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())
    progress_seen.wait(1.0)

    cancel.set()
    hilo.join(5)
    terminated_promptly = not hilo.is_alive()
    if not terminated_promptly:
        # Let the unfixed baseline finish so this failing test cannot leak a
        # daemon thread or the partition lock into the rest of the suite.
        release.touch()
    hilo.join(15)

    assert not hilo.is_alive()
    assert terminated_promptly, 'cancel did not stop the WBFS writer'
    assert len(resultados) == 1
    assert isinstance(resultados[0], repository.RepositoryCancelled)
    assert _wait_until(lambda: not _alive(pid))
    assert not finished.exists()
    assert any(progress.percent == 25.0 for progress in progresos)
    assert [game.idgame for game in repository.load_games(DEVICE)] == [
        THIRD_IDGAME]
    _assert_lock_released()


def test_add_archive_skips_a_game_already_in_the_partition(
        fake_tool, tmp_path):
    _seed_partition()
    with repository._session() as session:
        from wiithon_ng.core.wiitdb_schema import Juego, Particion
        particion = session.query(Particion).filter(
            Particion.device == DEVICE).first()
        juego = Juego([IDGAME, 'Existing', '1.0'])
        juego.particion = particion
        session.add(juego)
    herramienta = _unrar_tool(fake_tool)
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))

    resultado = repository.add_archive(DEVICE, rar, tool=herramienta)

    assert resultado.ok is True
    assert resultado.added == ()
    assert len(resultado.skipped) == 1
    imagen, motivo = resultado.skipped[0]
    assert imagen.endswith('game.iso')
    assert 'already in %s' % DEVICE in motivo
    assert [juego.idgame for juego in repository.load_games(DEVICE)] == [IDGAME]


def test_add_archive_cancel_stops_the_tool_and_cleans_up(
        fake_tool, tmp_path):
    _seed_partition()
    pidfile = tmp_path / 'pid'
    herramienta = _unrar_tool(fake_tool, (
        "open(%r, 'w').write(str(os.getpid()))\n"
        "time.sleep(30)\n" % str(pidfile)))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'
    cancel = threading.Event()
    resultados = []

    def _descomprimir():
        try:
            resultados.append(repository.add_archive(
                DEVICE, rar, tool=herramienta, cancel_event=cancel,
                temp_parent=str(temp_parent)))
        except BaseException as error:  # noqa: BLE001 - asserted below
            resultados.append(error)

    hilo = threading.Thread(target=_descomprimir, daemon=True)
    hilo.start()
    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())

    cancel.set()
    hilo.join(15)

    assert not hilo.is_alive()
    assert len(resultados) == 1
    assert isinstance(resultados[0], repository.ArchiveAddResult)
    assert resultados[0].cancelled is True
    assert resultados[0].ok is False
    assert _wait_until(lambda: not _alive(pid))
    assert list(temp_parent.iterdir()) == []
    assert repository.load_games(DEVICE) == []
    _assert_lock_released()


def test_archive_cancel_during_wbfs_write_stops_later_images_and_cleans_up(
        fake_tool, monkeypatch, tmp_path):
    _seed_partition()
    _seed_existing_game(THIRD_IDGAME)
    herramienta, pidfile, release, finished, calls = _blocking_wbfs_add(
        fake_tool, tmp_path)
    monkeypatch.setenv('WIITHON_NG_WWT', herramienta)
    rar = _zip_archive(tmp_path, (
        ('game1.iso', _iso_bytes(IDGAME)),
        ('game2.iso', _iso_bytes(OTHER_IDGAME)),
    ))
    extractor = _unrar_tool(fake_tool)
    temp_parent = tmp_path / 'tmp'
    tarea = repository.rar_add_task(
        DEVICE, rar, tool=extractor, temp_parent=str(temp_parent))
    chain = Toolchain(wwt=herramienta)
    manager = TaskManager(chain, max_workers=1)
    eventos = []
    manager.add_listener(eventos.append)
    manager.submit(tarea)

    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())
    assert manager.cancel(tarea.id)
    finished_promptly = manager.wait_for_idle(5)
    if not finished_promptly:
        # Avoid a leaked worker in the red baseline run.
        release.touch()
    assert manager.wait_for_idle(15)
    manager.shutdown()

    assert finished_promptly, 'archive cancellation did not reach WBFS add'
    assert tarea.status is TaskStatus.CANCELLED
    assert isinstance(tarea.result, repository.ArchiveAddResult)
    assert tarea.result.cancelled is True
    assert tarea.result.errors == ()
    assert tarea.result.added == ()
    assert calls.read_text().splitlines() == ['game1.iso']
    assert _wait_until(lambda: not _alive(pid))
    assert not finished.exists()
    assert [game.idgame for game in repository.load_games(DEVICE)] == [
        THIRD_IDGAME]
    assert list(temp_parent.iterdir()) == []
    assert any(getattr(evento.progress, 'percent', None) == 12.5
               for evento in eventos)
    assert not any(
        getattr(evento.progress, 'percent', None) == 100.0
        and getattr(evento.progress, 'message', '').startswith('Added ')
        for evento in eventos)
    _assert_lock_released()


# -------------------------------------------------------------- task queue API

def test_rar_add_task_runs_in_the_queue_and_hints_the_target(
        fake_tool, monkeypatch, tmp_path):
    _seed_partition()
    herramienta_wbfs = wbfs_stub.install(
        fake_tool, monkeypatch, tmp_path / 'state.json')
    herramienta_rar = _unrar_tool(fake_tool)
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'

    tarea = repository.rar_add_task(
        DEVICE, rar, tool=herramienta_rar, temp_parent=str(temp_parent))

    assert tarea.kind is JobKind.RAR_ADD
    assert tarea.device == DEVICE
    assert tarea.lock_devices == (DEVICE,)
    assert tarea.refresh_devices == (DEVICE,)

    toolchain = Toolchain(wwt=herramienta_wbfs)
    manager = TaskManager(toolchain, max_workers=1)
    manager.submit(tarea)

    assert manager.wait_for_idle(20)
    assert tarea.status is TaskStatus.DONE
    assert tarea.error == ''
    assert tarea.progress is not None
    assert [juego.idgame for juego in repository.load_games(DEVICE)] == [
        IDGAME]
    manager.shutdown()
    _assert_lock_released()


# ----------------------------------------------------------- bsdtar backend
#
# ``bsdtar`` (libarchive) is the default extractor: it is packaged by every
# distribution Wiithon-NG targets, while ``unrar``/7-Zip stay as explicit
# alternatives.  Its command line differs from both: ``-tf`` lists and
# ``-x -f <archive> -C <dir>`` unpacks.

FAKE_BSDTAR = '''
import zipfile

args = sys.argv[1:]
if '-tf' in args:
    with zipfile.ZipFile(args[args.index('-tf') + 1]) as z:
        print('\\n'.join(z.namelist()))
    sys.exit(0)
destino = args[args.index('-C') + 1]
with zipfile.ZipFile(args[args.index('-f') + 1]) as z:
    z.extractall(destino)
print('50;@;0;@;0;@;0', flush=True)
print('100;@;0;@;0;@;0', flush=True)
'''


def _bsdtar_tool(fake_tool, body=None):
    '''Executable fake bsdtar plus the ArchiveTool wrapper pointing at it.'''
    ruta = fake_tool(body or FAKE_BSDTAR, name='fake_bsdtar.py')
    return archive.ArchiveTool(name='bsdtar', path=ruta, kind='bsdtar')


def test_bsdtar_is_the_default_extractor(fake_tool, install_tools):
    herramienta = _bsdtar_tool(fake_tool)
    install_tools(bsdtar=herramienta.path)

    herramientas = repository.archive_tools()

    assert herramientas[0].kind == 'bsdtar'
    assert archive.resolve_tool().kind == 'bsdtar'


def test_bsdtar_uses_its_own_list_and_extract_syntax(fake_tool, tmp_path):
    herramienta = _bsdtar_tool(fake_tool)
    archivo = str(tmp_path / 'games.rar')

    assert herramienta.list_command(archivo) == (
        herramienta.path, '-tf', archivo)
    assert herramienta.extract_command(archivo, '/tmp/out') == (
        herramienta.path, '-x', '-f', archivo, '-C', '/tmp/out', '-p')


def test_bsdtar_unpacks_the_images_and_removes_the_temp_folder(
        fake_tool, monkeypatch, tmp_path):
    _seed_partition()
    wbfs_stub.install(fake_tool, monkeypatch, tmp_path / 'state.json')
    herramienta = _bsdtar_tool(fake_tool)
    rar = _zip_archive(tmp_path, (('nested/game1.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'

    resultado = repository.add_archive(
        DEVICE, rar, tool=herramienta, temp_parent=str(temp_parent))

    assert resultado.ok is True
    assert [juego.idgame for juego in repository.load_games(DEVICE)] == [
        IDGAME]
    assert list(temp_parent.iterdir()) == []


def test_bsdtar_reports_a_password_protected_archive(fake_tool, tmp_path):
    _seed_partition()
    herramienta = _bsdtar_tool(fake_tool, (
        "print('Passphrase required for game.iso', flush=True)\n"
        "sys.exit(1)\n"))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))

    resultado = repository.add_archive(DEVICE, rar, tool=herramienta)

    assert resultado.ok is False
    assert 'password protected' in resultado.message
    assert repository.load_games(DEVICE) == []


def test_bsdtar_reports_a_damaged_archive(fake_tool, tmp_path):
    _seed_partition()
    herramienta = _bsdtar_tool(fake_tool, (
        "print('Unrecognized archive format', flush=True)\n"
        "sys.exit(1)\n"))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))

    resultado = repository.add_archive(DEVICE, rar, tool=herramienta)

    assert resultado.ok is False
    assert 'damaged' in resultado.message
    assert 'Unrecognized archive format' in resultado.message
    assert repository.load_games(DEVICE) == []


def test_bsdtar_cancel_stops_the_tool_and_cleans_up(fake_tool, tmp_path):
    _seed_partition()
    pidfile = tmp_path / 'pid'
    herramienta = _bsdtar_tool(fake_tool, (
        "open(%r, 'w').write(str(os.getpid()))\n"
        "time.sleep(30)\n" % str(pidfile)))
    rar = _zip_archive(tmp_path, (('game.iso', _iso_bytes(IDGAME)),))
    temp_parent = tmp_path / 'tmp'
    cancel = threading.Event()
    resultados = []

    def _descomprimir():
        try:
            resultados.append(repository.add_archive(
                DEVICE, rar, tool=herramienta, cancel_event=cancel,
                temp_parent=str(temp_parent)))
        except BaseException as error:  # noqa: BLE001 - asserted below
            resultados.append(error)

    hilo = threading.Thread(target=_descomprimir, daemon=True)
    hilo.start()
    assert _wait_until(
        lambda: pidfile.exists() and pidfile.read_text().strip().isdigit())
    pid = int(pidfile.read_text())

    cancel.set()
    hilo.join(15)

    assert not hilo.is_alive()
    assert isinstance(resultados[0], repository.ArchiveAddResult)
    assert resultados[0].cancelled is True
    assert _wait_until(lambda: not _alive(pid))
    assert list(temp_parent.iterdir()) == []
    assert repository.load_games(DEVICE) == []


def test_unrar_stays_an_explicit_alternative(fake_tool, install_tools):
    '''A caller that passes an unrar tool still gets the unrar syntax.'''
    install_tools(bsdtar=_bsdtar_tool(fake_tool).path)
    alternativa = _unrar_tool(fake_tool)

    resuelto = archive.resolve_tool(alternativa)

    assert resuelto.kind == 'unrar'
    assert archive.available_tools(alternativa)[0].kind == 'unrar'
