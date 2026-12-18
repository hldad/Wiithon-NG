#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''QApplication bootstrap for the PySide6 front-end.'''

import sys

from PySide6.QtWidgets import QApplication

from qt_app import i18n
from qt_app.main_window import MainWindow
from qt_app.theme import apply_theme


def main(argv=None):
    arguments = list(sys.argv if argv is None else argv)
    app = QApplication(arguments)
    app.setApplicationName('Wiithon')
    app.setApplicationDisplayName('Wiithon')
    app.setOrganizationName('Wiithon')
    apply_theme(app)
    # Install the saved language before any widget is built, so every
    # translated label gets the right text on first paint.
    i18n.install_translators(app)

    window = MainWindow()
    window.show()
    return app.exec()
