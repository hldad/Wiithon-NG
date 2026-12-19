#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Shared fixtures for the whole Wiithon-NG test suite (Qt shell + data layer).

Importing ``config`` is side-effect free since 0.12, but HOME, all XDG base
directories and WIITHON_NG_HOME are still redirected to throw-away locations
before any project module is imported.  The session fixture then calls
``repository.initialize(create_schema=True)`` explicitly.  No PyGObject/GTK3
stand-in is needed: the Qt front-end and tests run on GTK-free hosts.
'''

import os
import shutil
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

_HOME = tempfile.mkdtemp(prefix='wiithon-ng-test-home-')
_RUNTIME = tempfile.mkdtemp(prefix='wiithon-ng-test-runtime-')
os.environ['HOME'] = _HOME
os.environ['WIITHON_NG_HOME'] = os.path.join(_HOME, 'wiithon-ng-data')
os.environ['XDG_CONFIG_HOME'] = os.path.join(_HOME, '.config')
os.environ['XDG_DATA_HOME'] = os.path.join(_HOME, '.local', 'share')
os.environ['XDG_CACHE_HOME'] = os.path.join(_HOME, '.cache')
os.environ['XDG_STATE_HOME'] = os.path.join(_HOME, '.local', 'state')
os.environ['XDG_RUNTIME_DIR'] = _RUNTIME
os.environ['WIITHON_NG_TEST_HOME'] = _HOME
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
# Tests must never touch the real cover providers.  Cover UI tests inject an
# explicit service with ``autofetch=True`` and a fake fetcher instead.
os.environ.setdefault('WIITHON_NG_COVER_AUTOFETCH', '0')


@pytest.fixture(scope='session', autouse=True)
def _throwaway_home():
    yield
    shutil.rmtree(_HOME, ignore_errors=True)
    shutil.rmtree(_RUNTIME, ignore_errors=True)


@pytest.fixture(scope='session', autouse=True)
def _initialized_repository():
    """Use the isolated XDG database explicitly for every test."""
    from wiithon_ng.services import repository
    repository.initialize(create_schema=True)
    yield repository


@pytest.fixture(scope='session')
def qapp():
    pytest.importorskip('PySide6', reason='PySide6 is not installed')
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture()
def empty_library():
    '''Reset the SQLite library and return the repository module.'''
    from wiithon_ng.services import repository
    from wiithon_ng.core.wiitdb_schema import Base
    Base.metadata.drop_all(repository._engine)
    Base.metadata.create_all(repository._engine)
    return repository


@pytest.fixture(autouse=True)
def isolated_toolchain(monkeypatch):
    '''Never run the host's ``wwt``/``wit``/``wdf``/``bsdtar`` by accident.

    Every test starts with the four tools pointing at a path that does not
    exist, so a missing helper is the deterministic baseline; a test that needs
    one installs a fake through the ``install_tools`` fixture (or with its own
    ``monkeypatch.setenv``).
    '''
    ausente = os.path.join(_HOME, 'no-such-tool')
    for variable in ('WIITHON_NG_WWT', 'WIITHON_NG_WIT', 'WIITHON_NG_WDF',
                     'WIITHON_NG_BSDTAR'):
        monkeypatch.setenv(variable, ausente)
    return ausente


@pytest.fixture()
def install_tools(monkeypatch):
    '''Point the system-tool overrides at fake executables.

    ``install_tools(wwt=path, wit=path, ...)`` sets
    ``WIITHON_NG_WWT``/``WIITHON_NG_WIT``/``WIITHON_NG_WDF``/
    ``WIITHON_NG_BSDTAR``, which is what ``wiithon_ng.services.toolchain`` resolves
    first.
    '''
    def _install(**rutas):
        for nombre, ruta in rutas.items():
            monkeypatch.setenv('WIITHON_NG_%s' % nombre.upper(), str(ruta))
        return rutas
    return _install


@pytest.fixture()
def fake_tool(tmp_path):
    '''Create an executable Python helper and return its path.'''

    def _make(body, name='tool.py'):
        ruta = tmp_path / name
        ruta.write_text('#!/usr/bin/env python3\n'
                        'import os\n'
                        'import sys\n'
                        'import time\n' + body)
        ruta.chmod(0o755)
        return str(ruta)

    return _make


@pytest.fixture()
def script_factory(tmp_path):
    '''Write an executable Python stand-in for an external tool.'''
    def _write(name, source):
        path = tmp_path / name
        path.write_text(
            '#!/usr/bin/env python3\n' + textwrap.dedent(source).lstrip(),
            encoding='utf-8')
        path.chmod(0o755)
        return str(path)
    return _write


@pytest.fixture()
def detector_factory(script_factory):
    '''Build a fake `wiithon_autodetectar.sh` printing the given lines.'''
    def _make(*lines):
        source = 'for line in %r:\n    print(line)\n' % (lines,)
        return script_factory('fake_detector.py', source)
    return _make


@pytest.fixture()
def wwt_factory(script_factory):
    '''Build a fake ``wwt`` answering ``-p DEVICE -H -l ls`` and ``df``.

    `outputs` maps device -> iterable of lines printed for ``ls``; the accepted
    legacy ``id;@;title;@;size`` form is parsed by
    ``wiithon_ng.services.toolchain.parse_listing`` like the upstream long format.
    Devices in `failing` exit with status 1.
    '''
    def _make(outputs=None, failing=()):
        source = (
            'import sys\n'
            'OUTPUTS = %r\n'
            'FAILING = set(%r)\n'
            'args = sys.argv[1:]\n'
            'if "-p" not in args:\n'
            '    sys.exit(0)\n'
            'device = args[args.index("-p") + 1]\n'
            'if "ls" not in args:\n'
            '    sys.exit(0)\n'
            'if device in FAILING:\n'
            '    sys.exit(1)\n'
            'for line in OUTPUTS.get(device, ()):\n'
            '    print(line)\n'
        ) % (dict(outputs or {}), sorted(failing))
        return script_factory('fake_wwt.py', source)
    return _make
