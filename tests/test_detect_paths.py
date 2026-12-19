#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Regression tests for the detection chain with awkward paths.

Reported by a user: a FAT32 drive mounted at ``/run/media/kurt/WII`` keeps its
games in ``wbfs/<game>/<file>.wbfs``, but Wiithon-NG detected neither the
partition nor its games.  The folder name contains two consecutive spaces,
Chinese text, an apostrophe, parentheses and a bracketed IDGAME; none of that
may break detection, listing or the database rows.

The fallback for WBFS-formatted partitions is covered too: a detector that
cannot run the wrapper reports the partition with its space fields empty and
the partition must still be listed instead of being dropped.
'''

import logging
import os

import pytest

from wiithon_ng.core import config
from wiithon_ng.services import repository

DEVICE = '/dev/sdb1'
TITULO = "汤姆克兰西  幽灵行动Tom Clancy's Ghost Recon(欧)FPS(第一人称射击)"
IDGAME = 'SGHP41'


@pytest.fixture(autouse=True)
def biblioteca_vacia(empty_library):
    return empty_library


def _juego_en_wbfs(carpeta_wbfs, titulo, idgame, nombre=None):
    '''Create `wbfs/<titulo> [IDGAME]/<nombre>.wbfs` inside *carpeta_wbfs*.'''
    directorio = carpeta_wbfs / ('%s[%s]' % (titulo, idgame))
    directorio.mkdir(parents=True, exist_ok=True)
    fichero = directorio / ('%s.wbfs' % (nombre or ('%s [%s]' % (titulo, idgame))))
    fichero.write_bytes(b'WBFS' + b'\x00' * 60)
    return fichero


def _montaje_publicado(tmp_path):
    '''Build the reported mount tree and return (mount point, wbfs folder).'''
    punto = tmp_path / 'run' / 'media' / 'kurt' / 'WII'
    carpeta = punto / 'wbfs'
    _juego_en_wbfs(carpeta, TITULO, IDGAME)
    return punto, carpeta


def test_reported_layout_is_detected_and_listed(monkeypatch, tmp_path):
    punto, carpeta = _montaje_publicado(tmp_path)

    detectadas = repository.detect_wbfs_folders([(DEVICE, str(punto), 'vfat')])

    assert len(detectadas) == 1
    assert detectadas[0].device == DEVICE
    assert detectadas[0].kind == 'fat32'
    assert detectadas[0].library_path == str(carpeta)
    assert detectadas[0].total_gb > 0

    def _no_wrapper(*args, **kwargs):
        raise AssertionError('a wbfs folder must not be listed by the wrapper')

    monkeypatch.setattr(repository, 'detect_partitions', lambda: detectadas)
    monkeypatch.setattr(repository, '_run', _no_wrapper)

    refreshed, particiones, juegos = repository.sync_library()

    assert refreshed is True
    assert [p.device for p in particiones] == [DEVICE]
    assert particiones[0].games == 1
    assert [(j.idgame, j.title) for j in juegos] == [(IDGAME, TITULO)]

    # A second sync reuses the stored partition and keeps the same game.
    refreshed, particiones, juegos = repository.sync_library()
    assert refreshed is True
    assert particiones[0].games == 1
    assert [j.idgame for j in juegos] == [IDGAME]


def test_mount_point_with_spaces_and_quotes(tmp_path):
    punto = tmp_path / "media" / "Mi disco 'Wii' \"USB\""
    carpeta = punto / 'wbfs'
    _juego_en_wbfs(carpeta, 'Mario Kart Wii', 'RMCP01', 'RMCP01_Mario_Kart_Wii')

    detectadas = repository.detect_wbfs_folders([(DEVICE, str(punto), 'vfat')])

    assert [p.library_path for p in detectadas] == [str(carpeta)]
    assert [j.title for j in repository._scan_wbfs_dir(str(carpeta))] == [
        'Mario Kart Wii']


def test_flat_wbfs_folder_and_non_wbfs_files(tmp_path):
    carpeta = tmp_path / 'wbfs'
    carpeta.mkdir()
    (carpeta / 'RMCP01.wbfs').write_bytes(b'WBFS' + b'\x00' * 60)
    (carpeta / 'RMCP01.wbf1').write_bytes(b'WBFS' + b'\x00' * 60)
    (carpeta / 'notas.txt').write_text('no es un juego')

    juegos = repository._scan_wbfs_dir(str(carpeta))

    assert [(j.idgame, j.title) for j in juegos] == [('RMCP01', 'RMCP01')]


def test_mount_without_wbfs_games_is_ignored(tmp_path):
    punto = tmp_path / 'media' / 'VACIO'
    (punto / 'wbfs').mkdir(parents=True)
    (punto / 'wbfs' / 'notas.txt').write_text('sin juegos')

    assert repository.detect_wbfs_folders([(DEVICE, str(punto), 'vfat')]) == []
    assert repository.detect_wbfs_folders([(DEVICE, '/', 'ext4')]) == []
    assert repository.detect_wbfs_folders(
        [('tmpfs', str(punto), 'tmpfs')]) == []


@pytest.mark.skipif(os.geteuid() == 0, reason='root ignores directory modes')
def test_unreadable_mounts_are_skipped_but_readable_errors_still_abort(
        tmp_path, caplog):
    '''An unreadable mount is skipped; a readable mount keeps strict semantics.

    GitHub runners mount the EFI system partition at ``/boot/efi`` with mode
    0700, so the strict ``<mount>/wbfs`` probe raised ``PermissionError`` and
    detection aborted (0.7 CI failure).  That drive is not probeable for this
    user, so it is skipped and logged while the real library is still found.
    A read error below a readable mount still aborts the scan.
    '''
    efi = tmp_path / 'media' / 'EFI'
    (efi / 'wbfs').mkdir(parents=True)
    efi.chmod(0o000)
    usb = tmp_path / 'media' / 'USB'
    _juego_en_wbfs(usb / 'wbfs', 'Wii Sports', 'RSPP01')
    caplog.set_level(logging.INFO)

    try:
        detectadas = repository.detect_wbfs_folders([
            (DEVICE, str(efi), 'vfat'),
            ('/dev/sdc1', str(usb), 'vfat'),
        ])
    finally:
        efi.chmod(0o700)

    assert [p.device for p in detectadas] == ['/dev/sdc1']
    assert detectadas[0].has_wbfs_library is True
    assert 'Skipping unreadable mount point %s' % efi in caplog.text

    (usb / 'wbfs').chmod(0o000)
    try:
        with pytest.raises(repository.RepositoryError) as error:
            repository.detect_wbfs_folders([('/dev/sdc1', str(usb), 'vfat')])
    finally:
        (usb / 'wbfs').chmod(0o700)

    assert '[Errno 13]' in str(error.value)


def test_mount_table_decodes_escaped_paths(tmp_path):
    tabla = tmp_path / 'mounts'
    tabla.write_text(
        '/dev/sdb1 /run/media/kurt/My\\040WII vfat rw 0 0\n'
        '/dev/sdc1 / ext4 rw 0 0\n')

    assert repository._mount_table(str(tabla)) == [
        ('/dev/sdb1', '/run/media/kurt/My WII', 'vfat'),
        ('/dev/sdc1', '/', 'ext4'),
    ]


def test_detector_path_with_spaces_is_executed_without_a_shell(
        tmp_path, monkeypatch):
    carpeta = tmp_path / "dir con espacios y 'comillas'"
    carpeta.mkdir()
    detector = carpeta / 'detector.sh'
    detector.write_text(
        '#!/bin/sh\n'
        'printf "%s\\n" "/dev/sdb1;@;wbfs;@;1.5G;@;2.5G;@;4.0G;@;Samsung;@;"\n')
    detector.chmod(0o755)
    monkeypatch.setattr(config, 'DETECTOR_WBFS', str(detector))
    monkeypatch.setattr(repository, 'detect_wbfs_folders', lambda mounts=None: [])

    detectadas = repository.detect_partitions()

    assert [p.device for p in detectadas] == [DEVICE]
    assert detectadas[0].total_gb == 4.0
    assert detectadas[0].vendor == 'Samsung'


def test_detector_receives_the_wwt_of_this_checkout(tmp_path, monkeypatch):
    detector = tmp_path / 'detector.sh'
    detector.write_text(
        '#!/bin/sh\n'
        'printf "%s\\n" "/dev/sdb1;@;wbfs;@;1G;@;2G;@;3G;@;$WIITHON_NG_WWT;@;"\n')
    detector.chmod(0o755)
    herramienta = tmp_path / 'wwt'
    herramienta.write_text('#!/bin/sh\nexit 0\n')
    herramienta.chmod(0o755)
    monkeypatch.setattr(config, 'DETECTOR_WBFS', str(detector))
    monkeypatch.setenv('WIITHON_NG_WWT', str(herramienta))
    monkeypatch.setattr(repository, 'detect_wbfs_folders', lambda mounts=None: [])

    detectadas = repository.detect_partitions()

    assert detectadas[0].vendor == str(herramienta)


def test_detector_record_without_space_data_is_kept():
    '''A wrapper that cannot report `df` must not hide the partition.'''
    info = repository._partition_from_detector('/dev/sdb1;@;wbfs;@;;@;Samsung;@;')

    assert info is not None
    assert info.device == '/dev/sdb1'
    assert info.kind == 'wbfs'
    assert (info.used_gb, info.free_gb, info.total_gb) == (0.0, 0.0, 0.0)
    assert info.vendor == 'Samsung'


def test_detector_lines_without_a_device_are_ignored():
    assert repository._partition_from_detector('wbfs;@;1G;@;2G;@;3G') is None
    assert repository._partition_from_detector('') is None


def test_detected_folder_partition_is_merged_with_wbfs_partitions(
        tmp_path, monkeypatch):
    punto = tmp_path / 'run' / 'media' / 'kurt' / 'WII'
    _juego_en_wbfs(punto / 'wbfs', TITULO, IDGAME)
    detector = tmp_path / 'detector.sh'
    detector.write_text(
        '#!/bin/sh\n'
        'printf "%s\\n" "/dev/sdc1;@;wbfs;@;1G;@;2G;@;3G;@;Samsung;@;"\n')
    detector.chmod(0o755)
    monkeypatch.setattr(config, 'DETECTOR_WBFS', str(detector))
    monkeypatch.setattr(
        repository, '_mount_table',
        lambda path='/proc/mounts': [(DEVICE, str(punto), 'vfat')])

    detectadas = repository.detect_partitions()

    assert {p.device: p.kind for p in detectadas} == {
        '/dev/sdc1': 'wbfs', DEVICE: 'fat32'}


def test_scan_uses_the_game_folder_name_as_title(tmp_path):
    carpeta = tmp_path / 'wbfs'
    fichero = _juego_en_wbfs(carpeta, TITULO, IDGAME)
    assert os.path.basename(fichero) == '%s [%s].wbfs' % (TITULO, IDGAME)

    juegos = repository._scan_wbfs_dir(str(carpeta))

    assert juegos[0].title == TITULO
    assert juegos[0].idgame == IDGAME
    # El nombre del fichero y el de la carpeta dan el mismo juego.
    assert len(juegos) == 1
