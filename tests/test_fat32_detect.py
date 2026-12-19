#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Regression tests for empty-FAT32 detection (P0, docs/TODO-pyside6.md).

`detect_wbfs_folders` only lists FAT drives that already hold games under
`<mount>/wbfs`, so a freshly formatted USB drive (empty FAT32) never reached
the library and could not be offered to `format_partition`.  These tests pin
the `detect_fat32_partitions` contract:

* every removable FAT32 partition is listed as ``kind='fat32'`` with device,
  mount point, space and ``has_wbfs_library``;
* a drive with a `wbfs/` library is listed once, never duplicated;
* WBFS detection and the existing `wbfs/` folder scan keep working;
* non-FAT filesystems and the system/root (EFI) partitions are filtered out;
* a failing or missing detector falls back to the mount table instead of
  being read as "no partitions";
* `wiithon_autodetectar_fat32.sh` matches `df` by exact device, falls back to
  the mount table when `blkid`/`file` are absent, and still reports partitions
  whose space could not be read.
'''

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from wiithon_ng.core import config
from wiithon_ng.services import repository

DEVICE = '/dev/sdc1'
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'wiithon_autodetectar_fat32.sh'
BASH = shutil.which('bash')
necesita_bash = pytest.mark.skipif(BASH is None, reason='bash is required')


@pytest.fixture(autouse=True)
def biblioteca_vacia(empty_library):
    return empty_library


def _media_root(tmp_path, monkeypatch):
    '''Turn a temporary folder into the only removable-media root.'''
    raiz = tmp_path / 'media'
    raiz.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(repository, '_MEDIA_ROOTS', (str(raiz) + '/',))
    return raiz


def _montajes(monkeypatch, entradas):
    monkeypatch.setattr(
        repository, '_mount_table',
        lambda path='/proc/mounts': list(entradas))


def _detector_fat32(script_factory, *lineas):
    source = 'for line in %r:\n    print(line)\n' % (lineas,)
    return script_factory('fake_fat32_detector.py', source)


def _juego(carpeta_wbfs, titulo, idgame):
    '''Create `wbfs/<titulo> [IDGAME]/<IDGAME>.wbfs`.'''
    directorio = carpeta_wbfs / ('%s [%s]' % (titulo, idgame))
    directorio.mkdir(parents=True, exist_ok=True)
    (directorio / ('%s.wbfs' % idgame)).write_bytes(b'WBFS' + b'\x00' * 60)


def _registro(device, usado='0.0', libre='0.0', total='0.0', nombre=''):
    return '%s;@;fat32;@;%s;@;%s;@;%s;@;%s;@;' % (
        device, usado, libre, total, nombre)


def test_empty_fat32_partition_is_detected_and_stored(
        tmp_path, monkeypatch, detector_factory, script_factory):
    raiz = _media_root(tmp_path, monkeypatch)
    punto = raiz / 'WII'
    punto.mkdir()
    _montajes(monkeypatch, [(DEVICE, str(punto), 'vfat')])
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory())
    monkeypatch.setattr(config, 'DETECTOR_WBFS_FAT32',
                        _detector_fat32(script_factory, _registro(DEVICE)))

    detectadas = repository.detect_partitions()

    assert [p.device for p in detectadas] == [DEVICE]
    info = detectadas[0]
    assert info.kind == 'fat32'
    assert info.mount_point == str(punto)
    assert info.has_wbfs_library is False
    assert info.library_path == ''
    assert info.total_gb > 0            # measured with shutil.disk_usage
    assert info.vendor == 'WII'         # mount-point fallback, no udev name

    refreshed, particiones, juegos = repository.sync_library()

    assert refreshed is True
    assert [(p.device, p.kind) for p in particiones] == [(DEVICE, 'fat32')]
    assert particiones[0].mount_point == str(punto)
    assert particiones[0].has_wbfs_library is False
    assert particiones[0].games == 0
    assert juegos == []


@pytest.mark.parametrize('con_detector', [True, False])
def test_fat32_with_a_library_is_listed_once(
        con_detector, tmp_path, monkeypatch, detector_factory, script_factory):
    raiz = _media_root(tmp_path, monkeypatch)
    punto = raiz / 'WII'
    carpeta = punto / 'wbfs'
    _juego(carpeta, 'Mario Kart Wii', 'RMCP01')
    _montajes(monkeypatch, [(DEVICE, str(punto), 'vfat')])
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory())
    monkeypatch.setattr(
        config, 'DETECTOR_WBFS_FAT32',
        _detector_fat32(script_factory, *([_registro(DEVICE)] if con_detector else [])))

    detectadas = repository.detect_partitions()

    assert [(p.device, p.kind) for p in detectadas] == [(DEVICE, 'fat32')]
    info = detectadas[0]
    assert info.has_wbfs_library is True
    assert info.library_path == str(carpeta)
    assert info.mount_point == str(punto)

    refreshed, particiones, juegos = repository.sync_library()

    assert refreshed is True
    assert particiones[0].has_wbfs_library is True
    assert particiones[0].games == 1
    assert [(j.idgame, j.title) for j in juegos] == [('RMCP01', 'Mario Kart Wii')]


def test_wbfs_partition_is_kept_and_not_shadowed(
        tmp_path, monkeypatch, detector_factory, script_factory):
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory(
        '/dev/sdb1;@;wbfs;@;1.0G;@;2.0G;@;3.0G;@;Samsung;@;'))
    # A FAT32 detector that (wrongly) reports the same device must not replace
    # the WBFS record.
    monkeypatch.setattr(config, 'DETECTOR_WBFS_FAT32',
                        _detector_fat32(script_factory,
                                        _registro('/dev/sdb1', '1.0', '2.0', '3.0')))
    _montajes(monkeypatch, [])
    monkeypatch.setattr(repository, '_is_removable',
                        lambda device, sysfs='/sys/block': True)

    detectadas = repository.detect_partitions()

    assert [(p.device, p.kind) for p in detectadas] == [('/dev/sdb1', 'wbfs')]
    assert detectadas[0].total_gb == 3.0
    assert detectadas[0].has_wbfs_library is False


def test_non_fat32_filesystems_are_not_listed(
        tmp_path, monkeypatch, detector_factory):
    raiz = _media_root(tmp_path, monkeypatch)
    ext4 = raiz / 'EXT4'
    ext4.mkdir()
    ntfs = raiz / 'NTFS'
    ntfs.mkdir()
    _montajes(monkeypatch, [('/dev/sdd1', str(ext4), 'ext4'),
                            ('/dev/sde1', str(ntfs), 'ntfs')])
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory())
    monkeypatch.setattr(config, 'DETECTOR_WBFS_FAT32', detector_factory())
    monkeypatch.setattr(repository, '_is_removable',
                        lambda device, sysfs='/sys/block': True)

    assert repository.detect_fat32_partitions() == []
    assert repository.detect_partitions() == []


@pytest.mark.parametrize('modo', ['falla', 'falta'])
def test_failed_fat32_detector_falls_back_to_the_mount_table(
        modo, tmp_path, monkeypatch, detector_factory, script_factory):
    raiz = _media_root(tmp_path, monkeypatch)
    punto = raiz / 'WII'
    punto.mkdir()
    _montajes(monkeypatch, [(DEVICE, str(punto), 'vfat')])
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory())
    detector = (script_factory('detector_roto.py', 'import sys\nsys.exit(3)\n')
                if modo == 'falla' else str(tmp_path / 'no-existe.sh'))
    monkeypatch.setattr(config, 'DETECTOR_WBFS_FAT32', detector)
    # A USB-SATA bridge can report removable=0: the media root still wins.
    monkeypatch.setattr(repository, '_is_removable',
                        lambda device, sysfs='/sys/block': False)

    detectadas = repository.detect_partitions()

    assert [(p.device, p.kind, p.mount_point) for p in detectadas] == [
        (DEVICE, 'fat32', str(punto))]


def test_system_and_internal_partitions_are_filtered(
        tmp_path, monkeypatch, detector_factory, script_factory):
    raiz = _media_root(tmp_path, monkeypatch)
    usb = raiz / 'USB'
    usb.mkdir()
    interno = tmp_path / 'datos'
    interno.mkdir()
    _montajes(monkeypatch, [
        ('/dev/sda1', '/boot/efi', 'vfat'),      # EFI partition: FAT32
        ('/dev/sda2', '/', 'ext4'),              # root
        ('/dev/sdb1', str(interno), 'vfat'),     # internal data disk
        (DEVICE, str(usb), 'vfat'),              # removable stick
    ])
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory())
    monkeypatch.setattr(config, 'DETECTOR_WBFS_FAT32',
                        _detector_fat32(script_factory,
                                        _registro('/dev/sda1'),
                                        _registro('/dev/sdb1')))
    removibles = {'/dev/sda1': True, '/dev/sdb1': False, DEVICE: True}
    monkeypatch.setattr(
        repository, '_is_removable',
        lambda device, sysfs='/sys/block': removibles.get(device))

    detectadas = repository.detect_partitions()

    assert [p.device for p in detectadas] == [DEVICE]


def test_unmounted_removable_fat32_keeps_the_detector_values(
        monkeypatch, detector_factory, script_factory):
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory())
    monkeypatch.setattr(
        config, 'DETECTOR_WBFS_FAT32',
        _detector_fat32(script_factory,
                        _registro(DEVICE, '1.5', '6.5', '8.0', 'Kingston')))
    _montajes(monkeypatch, [])
    monkeypatch.setattr(repository, '_is_removable',
                        lambda device, sysfs='/sys/block': device == DEVICE)

    detectadas = repository.detect_fat32_partitions()

    assert len(detectadas) == 1
    info = detectadas[0]
    assert info.kind == 'fat32'
    assert info.mount_point == ''
    assert (info.used_gb, info.free_gb, info.total_gb) == (1.5, 6.5, 8.0)
    assert info.vendor == 'Kingston'
    assert info.has_wbfs_library is False

    # Unknown removable flag and no mount point: nothing proves it is a drive.
    monkeypatch.setattr(repository, '_is_removable', lambda *a, **k: None)
    assert repository.detect_fat32_partitions() == []


@pytest.mark.parametrize('device, esperado', [
    ('/dev/sdb1', 'sdb'),
    ('/dev/sdb', 'sdb'),
    ('/dev/nvme0n1p2', 'nvme0n1'),
    ('/dev/mmcblk0p1', 'mmcblk0'),
])
def test_disk_name(device, esperado):
    assert repository._disk_name(device) == esperado


def test_is_removable_reads_sysfs(tmp_path):
    for disco, valor in (('sdb', '1\n'), ('sda', '0\n'), ('nvme0n1', '1\n')):
        (tmp_path / disco).mkdir()
        (tmp_path / disco / 'removable').write_text(valor)

    assert repository._is_removable('/dev/sdb1', str(tmp_path)) is True
    assert repository._is_removable('/dev/sda2', str(tmp_path)) is False
    assert repository._is_removable('/dev/nvme0n1p1', str(tmp_path)) is True
    assert repository._is_removable('/dev/sdc1', str(tmp_path)) is None
    assert repository._is_removable('tmpfs', str(tmp_path)) is None


def _script_env(tmp_path, particiones, monturas, herramientas):
    '''Fake /proc tables plus a private PATH for the shell detector.'''
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir(exist_ok=True)
    for nombre, cuerpo in herramientas.items():
        ruta = bin_dir / nombre
        if cuerpo is None:
            ruta.symlink_to(shutil.which(nombre))
        else:
            ruta.write_text('#!/bin/sh\n' + cuerpo)
            ruta.chmod(0o755)
    tabla = tmp_path / 'partitions'
    tabla.write_text(particiones)
    montajes = tmp_path / 'mounts'
    montajes.write_text(monturas)
    env = dict(os.environ)
    env['PATH'] = str(bin_dir) + os.pathsep + env.get('PATH', '')
    env['WIITHON_NG_PROC_PARTITIONS'] = str(tabla)
    env['WIITHON_NG_PROC_MOUNTS'] = str(montajes)
    return env


def _ejecutar(env):
    return subprocess.run([BASH, str(SCRIPT)], env=env, capture_output=True,
                          text=True, timeout=30)


@necesita_bash
def test_script_matches_df_by_exact_device(tmp_path):
    env = _script_env(
        tmp_path,
        'major minor  #blocks  name\n\n'
        '   7        0   100000 loop0\n'
        '   8        0  1000000 sda\n'
        '   8        1   500000 sda1\n'
        '   8       16  1000000 sdb\n'
        '   8       17   500000 sdb1\n',
        '/dev/sda1 /media/A vfat rw 0 0\n',
        {
            # Real blkid says nothing for a whole disk with a partition table.
            'blkid': 'case "$5" in /dev/sda1|/dev/sdb1) echo vfat ;; '
                     '*) exit 2 ;; esac\n',
            # Always answers with the /dev/sda1 row: a fuzzy match would give
            # /dev/sdb1 someone else's space values.
            'df': 'echo "/dev/sda1 8000000 3000000 5000000 38% /media/A"\n',
            'udevadm': 'echo \'ATTRS{model}=="FakeDisk"\'\n',
        })
    salida = _ejecutar(env)

    assert salida.returncode == 0, salida.stderr
    assert salida.stdout.splitlines() == [
        '/dev/sda1;@;fat32;@;2.86;@;4.77;@;7.63;@;FakeDisk;@;',
        '/dev/sdb1;@;fat32;@;0.0;@;0.0;@;0.0;@;FakeDisk;@;',
    ]


@necesita_bash
def test_script_uses_the_mount_table_without_blkid_or_file(tmp_path):
    env = _script_env(
        tmp_path,
        'major minor  #blocks  name\n\n'
        '   8        1   500000 sda1\n'
        '   8       17   500000 sdb1\n',
        '/dev/sda1 /media/FAT vfat rw 0 0\n'
        '/dev/sdb1 /media/EXT4 ext4 rw 0 0\n',
        {'awk': None, 'df': 'exit 1\n'})
    # No blkid, file or udevadm: only the mount table can recognise the FS.
    env['PATH'] = str(tmp_path / 'bin')
    salida = _ejecutar(env)

    assert salida.returncode == 0, salida.stderr
    assert salida.stdout.splitlines() == [
        '/dev/sda1;@;fat32;@;0.0;@;0.0;@;0.0;@;;@;']


@necesita_bash
def test_script_reports_nothing_without_fat_partitions(tmp_path):
    env = _script_env(
        tmp_path,
        'major minor  #blocks  name\n\n'
        '   8        1   500000 sda1\n',
        '/dev/sda1 / ext4 rw 0 0\n',
        {'blkid': 'echo ext4\n', 'df': 'exit 1\n'})
    salida = _ejecutar(env)

    assert salida.returncode == 0, salida.stderr
    assert salida.stdout.strip() == ''
