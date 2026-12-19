#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''QApplication bootstrap for the PySide6 front-end.'''

import sys

from PySide6.QtWidgets import QApplication

from wiithon_ng.core.logging_setup import configure_logging
from wiithon_ng.services import repository
from wiithon_ng.ui import i18n
from wiithon_ng.ui.main_window import MainWindow
from wiithon_ng.ui.theme import apply_theme


def main(argv=None):
    arguments = list(sys.argv if argv is None else argv)
    # Explicit application startup: create the normal XDG profile and open
    # (but do not migrate or delete) the default database.
    repository.initialize(create_schema=True)
    # Install the rotating log before any window is built, so task lifecycle
    # and repository failures reach the XDG state directory.
    configure_logging()
    app = QApplication(arguments)
    app.setApplicationName('Wiithon-NG')
    app.setApplicationDisplayName('Wiithon-NG')
    app.setOrganizationName('Wiithon-NG')
    apply_theme(app)
    # Install the saved language before any widget is built, so every
    # translated label gets the right text on first paint.
    i18n.install_translators(app)

    window = MainWindow()
    window.show()
    return app.exec()
