#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Logging bootstrap: one rotating file under the XDG state directory.

`config.HOME_WIITHON_LOGS_PROCESO` already promises ``proceso.log``; this module
installs the handler the rest of the code logs to.  The level can be overridden
with ``WIITHON_NG_LOG_LEVEL`` (``DEBUG``, ``INFO``, ``WARNING``, ``ERROR`` or a
number) and the file rotates at a fixed size with a fixed number of backups, so
a long-running session never fills the state directory.
'''

import logging
import os
from logging.handlers import RotatingFileHandler
from typing import Optional, Union

from . import config

LOGGER_NAME = 'wiithon_ng'
LOG_FORMAT = '%(asctime)s %(levelname)s %(name)s: %(message)s'
MAX_BYTES = 1024 * 1024
BACKUP_COUNT = 3
DEFAULT_LEVEL = logging.INFO
LEVEL_ENV = 'WIITHON_NG_LOG_LEVEL'


def resolve_level(value: Optional[Union[str, int]] = None) -> int:
    '''Return the level from *value* or ``WIITHON_NG_LOG_LEVEL``.

    An unknown name falls back to `DEFAULT_LEVEL` instead of failing startup.
    '''
    if value is None:
        value = os.environ.get(LEVEL_ENV, '')
    if isinstance(value, int):
        return value
    texto = str(value or '').strip().upper()
    if not texto:
        return DEFAULT_LEVEL
    if texto.isdigit():
        return int(texto)
    nivel = logging.getLevelName(texto)
    return nivel if isinstance(nivel, int) else DEFAULT_LEVEL


def configured_handler(logger: logging.Logger,
                       path: str) -> Optional[RotatingFileHandler]:
    '''The handler this module already installed for *path*, if any.'''
    destino = os.path.abspath(path)
    for handler in logger.handlers:
        if isinstance(handler, RotatingFileHandler) \
                and os.path.abspath(handler.baseFilename) == destino:
            return handler
    return None


def configure_logging(path: Optional[str] = None,
                      level: Optional[Union[str, int]] = None,
                      max_bytes: int = MAX_BYTES,
                      backup_count: int = BACKUP_COUNT,
                      logger_name: str = LOGGER_NAME) -> Optional[
                          RotatingFileHandler]:
    '''Install (or refresh) the rotating file handler of *logger_name*.

    Returns the handler, or ``None`` when the state directory cannot be
    created/written: logging must never prevent the application from starting.
    Calling it twice for the same path reuses the handler instead of adding a
    duplicate.
    '''
    destino = os.path.abspath(path or config.HOME_WIITHON_LOGS_PROCESO)
    logger = logging.getLogger(logger_name)
    logger.setLevel(resolve_level(level))
    # The file handler is the sink; propagating to the root logger would print
    # the same records again through lastResort.
    logger.propagate = False
    handler = configured_handler(logger, destino)
    if handler is not None:
        handler.setLevel(resolve_level(level))
        return handler
    try:
        carpeta = os.path.dirname(destino)
        if carpeta:
            os.makedirs(carpeta, exist_ok=True)
        handler = RotatingFileHandler(
            destino, maxBytes=max_bytes, backupCount=backup_count,
            encoding='utf-8')
    except OSError:
        return None
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.setLevel(resolve_level(level))
    logger.addHandler(handler)
    return handler
