#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Test setup shared by the task-layer tests.

The legacy business modules (``config``/``util``/``wiitdb_schema``) are reused
by the regression tests, but ``util`` imports GTK at module level.  GTK is not
available in CI, so a minimal ``gi_compat`` stand-in is installed *before* any
of those modules is imported.  ``HOME`` is redirected to a temporary folder so
``config`` writes its database and cover folders there instead of in the real
user profile.
'''

import os
import sys
import tempfile
import types

import pytest

_HOME = tempfile.mkdtemp(prefix='wiithon-tests-')
os.environ['HOME'] = _HOME


class _Meta(type):
    '''Metaclass returning another dummy class for any attribute lookup.'''

    def __getattr__(cls, name):
        if name.startswith('__'):
            raise AttributeError(name)
        return _Meta(name, (), {})


if 'gi_compat' not in sys.modules:
    _stub = types.ModuleType('gi_compat')
    _stub.gtk = _Meta('gtk', (), {})
    _stub.gobject = _Meta('gobject', (), {})
    _stub.pango = _Meta('pango', (), {})
    sys.modules['gi_compat'] = _stub


@pytest.fixture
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
