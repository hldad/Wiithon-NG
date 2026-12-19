#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''PySide6 application of Wiithon-NG.

The Qt shell talks to the services in ``wiithon_ng.services`` and the shared
business modules in ``wiithon_ng.core``; it never imports GTK.
'''

import os

# Importing config used to delete old database files and copy bundled covers.
# The Qt application disables that at import time (an external script may be
# running at the same time) and only creates the profile folders it needs.
os.environ['WIITHON_NG_CONFIG_AUTOINIT'] = '0'

from wiithon_ng.core import config  # noqa: E402,F401  (after AUTOINIT switch)

config.inicializar_almacenamiento(migrar_bdd=False, copiar_elementos=False)
