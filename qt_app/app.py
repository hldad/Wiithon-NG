#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''QApplication bootstrap for the PySide6 front-end.'''

import sys

from PySide6.QtWidgets import QApplication

from qt_app import i18n
from qt_app.main_window import MainWindow
from qt_app.theme import apply_theme


def main(argv=None):
    argumentos = list(sys.argv if argv is None else argv)
    app = QApplication(argumentos)
    app.setApplicationName('Wiithon')
    app.setApplicationDisplayName('Wiithon')
    app.setOrganizationName('Wiithon')
    apply_theme(app)
    # Install the saved language before any widget is built, so every
    # translated label gets the right text on first paint.
    i18n.install_translators(app)

    ventana = MainWindow()
    ventana.show()
    return app.exec()
