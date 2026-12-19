#!/usr/bin/python3
# -*- coding: utf-8 -*-

"""Toolkit-free Wiithon-NG core library.

Importing this package is side-effect free: it does not create XDG directories,
open a database, install logging, import Qt or delete/copy user data.  Call
:func:`wiithon_ng.services.repository.initialize` before using database-backed
operations.  The PySide6 application performs that step explicitly in
``wiithon_ng.ui.app.main``.

The supported common entry point is :mod:`wiithon_ng.api`; existing ``core``
and ``services`` modules remain available for advanced callers.
"""

from wiithon_ng.core.paths import get_version

__all__ = ['__version__']

# Metadata first, source-tree doc/VERSION as the checkout/application fallback.
__version__ = get_version()
