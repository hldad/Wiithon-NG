#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Cancellation and progress of the background folder scans (T3).'''

import os
import threading

import pytest

from wiithon_ng.services import archive, repository


def _tree(tmp_path):
    raiz = tmp_path / 'tree'
    for carpeta in ('one', 'two', 'two/deep'):
        (raiz / carpeta).mkdir(parents=True)
    for indice, carpeta in enumerate(('one', 'two', 'two/deep')):
        (raiz / carpeta / ('game-%d.iso' % indice)).write_bytes(b'\0' * 32)
        (raiz / carpeta / ('bundle-%d.rar' % indice)).write_bytes(b'RAR')
    (raiz / 'one' / 'notes.txt').write_text('ignored')
    (raiz / 'one' / '.hidden.iso').write_bytes(b'\0' * 32)
    (raiz / '.hidden').mkdir()
    (raiz / '.hidden' / 'skip.iso').write_bytes(b'\0' * 32)
    return raiz


def test_scan_lists_images_and_archives_sorted(tmp_path):
    raiz = _tree(tmp_path)

    scan = repository.scan_add_directory(str(raiz))

    assert not scan.errors
    # Depth-first with sorted entries, like the old os.walk pass: the order is
    # deterministic (each folder's files sorted, folders visited sorted).
    assert [os.path.basename(ruta) for ruta in scan.images] == [
        'game-0.iso', 'game-1.iso', 'game-2.iso']
    assert [os.path.basename(ruta) for ruta in scan.archives] == [
        'bundle-0.rar', 'bundle-1.rar', 'bundle-2.rar']
    assert all('.hidden' not in ruta for ruta in scan.images)


def test_scan_reports_progress_and_stops_on_cancel(tmp_path):
    raiz = _tree(tmp_path)
    evento = threading.Event()
    vistos = []

    def _on_progress(progreso):
        vistos.append(progreso.message)
        evento.set()

    with pytest.raises(repository.RepositoryCancelled):
        repository.scan_add_directory(
            str(raiz), cancel_event=evento, on_progress=_on_progress)

    assert vistos
    assert 'Scanned' in vistos[0]
    # The root folder was reported before the nested one noticed the cancel.
    assert len(vistos) == 1


def test_archive_find_images_can_be_cancelled(tmp_path):
    raiz = _tree(tmp_path)
    evento = threading.Event()
    evento.set()

    with pytest.raises(archive.ArchiveCancelled):
        archive.find_images(str(raiz), cancel_event=evento)
