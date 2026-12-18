#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Shared helpers for the Qt test-suite.

The legacy business modules (`util`, and therefore `config`) still import
`gi_compat`, which pulls PyGObject in.  The Qt layer must not depend on GTK,
so the tests install a tiny in-memory stand-in for `gi` before importing
anything from `qt_app`.  A throw-away HOME keeps the tests away from the
user's real Wiithon database and covers.
'''

import atexit
import os
import shutil
import sys
import tempfile
import types

_installed = False


class _StubMeta(type):
    '''Makes fake namespaces produce subclasses on demand, so legacy code can
    both call and subclass names like `gtk.Entry`.'''

    def __getattr__(cls, name):
        if name.startswith('__'):
            raise AttributeError(name)
        value = _StubMeta(name, (_StubBase,), {})
        setattr(cls, name, value)
        return value


class _StubBase(metaclass=_StubMeta):

    def __init__(self, *args, **kwargs):
        pass

    def __call__(self, *args, **kwargs):
        return _StubBase()

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        value = _StubMeta(name, (_StubBase,), {})
        object.__setattr__(self, name, value)
        return value


def install():
    '''Fake `gi` and isolate HOME; idempotent.'''
    global _installed
    if _installed:
        return
    home = tempfile.mkdtemp(prefix='wiithon-qt-tests-')
    os.environ['HOME'] = home

    gi = types.ModuleType('gi')
    gi.require_version = lambda *args, **kwargs: None
    repositorio = types.ModuleType('gi.repository')
    for nombre in ('Gdk', 'GdkPixbuf', 'GLib', 'GObject', 'Gtk', 'Pango'):
        setattr(repositorio, nombre, _StubMeta(nombre, (_StubBase,), {}))
    # gi_compat computes Pango attribute scales at import time.
    repositorio.Pango.SCALE = 1024
    gi.repository = repositorio
    sys.modules['gi'] = gi
    sys.modules['gi.repository'] = repositorio

    atexit.register(shutil.rmtree, home, ignore_errors=True)
    _installed = True


def ensure_app():
    '''Return the single QApplication instance for the test session.'''
    from PySide6.QtWidgets import QApplication
    aplicacion = QApplication.instance()
    if aplicacion is None:
        aplicacion = QApplication([])
    return aplicacion
