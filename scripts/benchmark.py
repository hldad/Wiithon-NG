#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Opt-in performance benchmark for Wiithon-NG.

This script is informational only: it is not collected by pytest, it is not
part of the default test run and it is never a CI gate.  It measures the four
paths that phase 7 of ``docs/REFACTOR-PLAN.md`` may change:

* the FAT32/WBFS ``wbfs/`` library scan,
* the recursive add-folder scan (1 000 files in 100 folders),
* ``GameTableModel.set_games`` + filter + sort for 500 and 2 000 games,
* one 256 MiB ``shutil.copyfile`` (the current Python-side copy path).

Run it from the repository root:

    python3 scripts/benchmark.py

Every number is printed with the machine, the Python version, the working
directory and its filesystem so two runs can be compared honestly.  The user
profile and the XDG directories are redirected to a throw-away folder unless
``--workdir`` is given, so a benchmark never touches the real library.
'''

import argparse
import json
import os
import platform
import shutil
import statistics
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_MIB = 1024 * 1024


def _isolate_profile(home):
    '''Point HOME and every XDG root at *home* before any project import.'''
    os.environ['HOME'] = home
    os.environ['WIITHON_NG_HOME'] = os.path.join(home, 'wiithon-ng-data')
    os.environ['XDG_CONFIG_HOME'] = os.path.join(home, '.config')
    os.environ['XDG_DATA_HOME'] = os.path.join(home, '.local', 'share')
    os.environ['XDG_CACHE_HOME'] = os.path.join(home, '.cache')
    os.environ['XDG_STATE_HOME'] = os.path.join(home, '.local', 'state')
    os.environ['XDG_RUNTIME_DIR'] = os.path.join(home, 'run')
    os.environ['WIITHON_NG_CONFIG_AUTOINIT'] = '0'
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')


def _filesystem(path):
    '''Filesystem type of *path*, from the longest ``/proc/mounts`` match.'''
    destino = os.path.realpath(path)
    mejor = ('unknown', '')
    try:
        with open('/proc/mounts', encoding='utf-8', errors='replace') as lineas:
            for linea in lineas:
                campos = linea.split()
                if len(campos) < 3:
                    continue
                punto = campos[1].replace('\\040', ' ')
                if destino == punto or destino.startswith(punto.rstrip('/') + '/'):
                    if len(punto) >= len(mejor[1]):
                        mejor = (campos[2], punto)
    except OSError:
        pass
    return mejor[0]


def _write_file(path, size):
    '''Create *path* with *size* zero bytes, using one buffered write.'''
    with open(path, 'wb') as fichero:
        fichero.write(b'\0' * size)


def _make_library(root, games):
    '''Synthetic `<root>/wbfs/<title> [ID]/<ID>.wbfs` FAT32 library.'''
    library = os.path.join(root, 'wbfs')
    for index in range(games):
        idgame = 'W%05d' % index
        folder = os.path.join(library, 'Game %05d [%s]' % (index, idgame))
        os.makedirs(folder, exist_ok=True)
        _write_file(os.path.join(folder, '%s.wbfs' % idgame), 4096)
    return library


def _make_add_tree(root, folders, per_folder):
    '''Synthetic add folder: *folders* directories with *per_folder* images.'''
    for folder in range(folders):
        carpeta = os.path.join(root, 'folder-%03d' % folder)
        os.makedirs(carpeta, exist_ok=True)
        for index in range(per_folder):
            _write_file(os.path.join(carpeta, 'game-%04d.iso' % index), 128)
    return root


def _measure(function, repeat):
    '''Run *function* *repeat* times and return the sorted durations.'''
    tiempos = []
    resultado = None
    for _ in range(repeat):
        inicio = time.perf_counter()
        resultado = function()
        tiempos.append(time.perf_counter() - inicio)
    return sorted(tiempos), resultado


def _row(name, tiempos, detail=''):
    mediana = statistics.median(tiempos)
    return (name, mediana, tiempos[0], tiempos[-1], detail)


def _model_benchmark(games, repeat, app):
    '''set_games + text filter + sort over a synthetic game list.'''
    from PySide6.QtCore import Qt
    from wiithon_ng.services.repository import GameInfo
    from wiithon_ng.ui.models import GameTableModel

    datos = [
        GameInfo('G%05d' % index, 'Game %05d' % index,
                 0.5 + (index % 40) / 10.0,
                 '/dev/sdb1' if index % 2 else '/dev/sdc1')
        for index in range(games)
    ]

    def _run():
        modelo = GameTableModel()
        modelo.set_games(datos)
        modelo.set_text_filter('game 0')
        modelo.sort(2, Qt.SortOrder.DescendingOrder)
        return modelo.rowCount()

    tiempos, filas = _measure(_run, repeat)
    return _row('model-%d' % games, tiempos, '%d rows' % (filas or 0))


def _copy_benchmark(workdir, size, repeat):
    '''One ``shutil.copyfile`` of *size* bytes, with MiB/s per repetition.'''
    origen = os.path.join(workdir, 'copy-source.bin')
    destino = os.path.join(workdir, 'copy-target.bin')
    _write_file(origen, size)

    def _run():
        return shutil.copyfile(origen, destino)

    tiempos, _ = _measure(_run, repeat)
    mediana = statistics.median(tiempos)
    mib = size / float(_MIB)
    detalle = '%.1f MiB/s' % (mib / mediana if mediana else 0.0)
    return _row('copy-%dMiB' % int(mib), tiempos, detalle)


def _chunked_copy_benchmark(workdir, size, repeat):
    '''The repository chunked copy used by the FAT32 add/extract paths (T2).'''
    from wiithon_ng.services import repository

    origen = os.path.join(workdir, 'chunked-source.bin')
    destino = os.path.join(workdir, 'chunked-target.bin')
    _write_file(origen, size)

    def _run():
        return repository._copy_file(origen, destino)

    tiempos, _ = _measure(_run, repeat)
    mediana = statistics.median(tiempos)
    mib = size / float(_MIB)
    detalle = '%.1f MiB/s' % (mib / mediana if mediana else 0.0)
    return _row('chunked-copy-%dMiB' % int(mib), tiempos, detalle)


def _print_table(filas):
    print('')
    print('%-20s %10s %10s %10s  %s'
          % ('benchmark', 'median', 'min', 'max', 'detail'))
    for nombre, mediana, minimo, maximo, detalle in filas:
        print('%-20s %9.4fs %9.4fs %9.4fs  %s'
              % (nombre, mediana, minimo, maximo, detalle))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Informational Wiithon-NG performance benchmark.')
    parser.add_argument('--repeat', type=int, default=3,
                        help='repetitions per benchmark (default: 3)')
    parser.add_argument('--size-mib', type=int, default=256,
                        help='size of the copy source in MiB (default: 256)')
    parser.add_argument('--workdir', default='',
                        help='existing folder for the synthetic data '
                             '(default: a throw-away folder)')
    parser.add_argument('--json', action='store_true',
                        help='also print one JSON object with the results')
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error('--repeat must be at least 1')

    temporal = ''
    workdir = args.workdir
    if not workdir:
        temporal = tempfile.mkdtemp(prefix='wiithon-ng-bench-')
        workdir = temporal
        _isolate_profile(os.path.join(temporal, 'home'))
    elif not os.path.isdir(workdir):
        parser.error('--workdir does not exist: %s' % workdir)

    from wiithon_ng.services import repository
    repository.initialize(create_schema=True)

    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])

    try:
        print('Wiithon-NG benchmark (informational only; not a CI gate)')
        print('machine   : %s | %s %s'
              % (platform.platform(), platform.python_implementation(),
                 platform.python_version()))
        print('workdir   : %s' % workdir)
        print('filesystem: %s' % _filesystem(workdir))
        print('repeat    : %d' % args.repeat)

        library = _make_library(os.path.join(workdir, 'library'), 100)
        add_tree = _make_add_tree(os.path.join(workdir, 'add'), 100, 10)

        filas = []
        tiempos, juegos = _measure(
            lambda: repository._scan_wbfs_dir(library), args.repeat)
        filas.append(_row('library-scan', tiempos,
                          '%d games' % len(juegos or ())))

        tiempos, scan = _measure(
            lambda: repository.scan_add_directory(add_tree), args.repeat)
        filas.append(_row('add-folder-scan', tiempos,
                          '%d images / 100 dirs' % len(scan.images)))

        filas.append(_model_benchmark(500, args.repeat, app))
        filas.append(_model_benchmark(2000, args.repeat, app))
        filas.append(_copy_benchmark(
            workdir, args.size_mib * _MIB, args.repeat))
        filas.append(_chunked_copy_benchmark(
            workdir, args.size_mib * _MIB, args.repeat))

        _print_table(filas)
        if args.json:
            print('')
            print(json.dumps(
                {nombre: {'median_s': mediana, 'min_s': minimo,
                          'max_s': maximo, 'detail': detalle}
                 for nombre, mediana, minimo, maximo, detalle in filas},
                sort_keys=True))
        return 0
    finally:
        if temporal:
            shutil.rmtree(temporal, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
