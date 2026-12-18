#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''PySide6 application of Wiithon-NG.

The package talks to the shared business modules (config, util, wiitdb_schema)
through repository.py and never imports GTK.
'''

import os

# Importing config used to delete old database files and copy bundled covers.
# The Qt application disables that at import time (an external script may be
# running at the same time) and only creates the profile folders it needs.
os.environ.setdefault('WIITHON_NG_CONFIG_AUTOINIT', '0')

import config  # noqa: E402  (must run after the environment switch above)

config.inicializar_almacenamiento(migrar_bdd=False, copiar_elementos=False)
