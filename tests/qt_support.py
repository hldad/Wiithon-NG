#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Shared helper for the Qt shell tests.

``util`` loads GTK lazily and ``tests/conftest.py`` already redirects HOME to a
throw-away profile, so there is nothing to stub or isolate here any more: the
unittest-style modules only need the single ``QApplication`` instance.
'''

from PySide6.QtWidgets import QApplication


def ensure_app():
    '''Return the single QApplication instance for the test session.'''
    aplicacion = QApplication.instance()
    if aplicacion is None:
        aplicacion = QApplication([])
    return aplicacion
