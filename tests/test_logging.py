#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Rotating file logging in the XDG state directory (T5).'''

import logging
import os
from logging.handlers import RotatingFileHandler

from wiithon_ng.core import config
from wiithon_ng.core.logging_setup import (
    DEFAULT_LEVEL, LEVEL_ENV, configure_logging, resolve_level,
)
from wiithon_ng.services.tasks import (
    JobKind, Task, TaskManager, Toolchain,
)


def _remove(logger_name):
    logger = logging.getLogger(logger_name)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()


def test_configure_logging_installs_one_rotating_file(tmp_path):
    nombre = 'wiithon-ng-test-logging-a'
    destino = tmp_path / 'state' / 'logs' / 'proceso.log'
    try:
        handler = configure_logging(
            str(destino), level='DEBUG', logger_name=nombre)
        assert isinstance(handler, RotatingFileHandler)
        assert handler.baseFilename == os.path.abspath(str(destino))

        logger = logging.getLogger(nombre)
        logger.debug('hello from the test')
        handler.flush()
        assert 'hello from the test' in destino.read_text()

        # Calling it again reuses the handler instead of duplicating records.
        assert configure_logging(
            str(destino), level='DEBUG', logger_name=nombre) is handler
        assert len(logger.handlers) == 1
    finally:
        _remove(nombre)


def test_rotation_keeps_a_bounded_number_of_backups(tmp_path):
    nombre = 'wiithon-ng-test-logging-b'
    destino = tmp_path / 'logs' / 'proceso.log'
    try:
        handler = configure_logging(
            str(destino), level='INFO', max_bytes=512, backup_count=2,
            logger_name=nombre)
        logger = logging.getLogger(nombre)
        for _ in range(80):
            logger.info('x' * 80)
        handler.flush()

        archivos = sorted(destino.parent.glob('proceso.log*'))
        assert destino.exists()
        assert destino.with_name('proceso.log.1').exists()
        # One active file plus at most `backup_count` rotated files.
        assert len(archivos) <= 3
        assert all(archivo.stat().st_size < 2048 for archivo in archivos)
    finally:
        _remove(nombre)


def test_default_path_is_the_xdg_state_file(tmp_path):
    nombre = 'wiithon-ng-test-logging-c'
    try:
        handler = configure_logging(level='INFO', logger_name=nombre)
        assert handler is not None
        assert handler.baseFilename == os.path.abspath(
            config.HOME_WIITHON_LOGS_PROCESO)
        assert os.path.dirname(handler.baseFilename) == os.path.abspath(
            config.HOME_WIITHON_LOGS)
        assert not os.path.exists(
            os.path.join(os.path.dirname(__file__), 'proceso.log'))
    finally:
        _remove(nombre)


def test_level_can_be_overridden(monkeypatch):
    monkeypatch.setenv(LEVEL_ENV, 'DEBUG')
    assert resolve_level() == logging.DEBUG
    assert resolve_level('warning') == logging.WARNING
    assert resolve_level('nonsense') == DEFAULT_LEVEL
    assert resolve_level(25) == 25


def test_task_lifecycle_is_logged(fake_tool, caplog):
    caplog.set_level(logging.INFO, logger='wiithon_ng')
    manager = TaskManager(
        Toolchain(wwt=fake_tool('sys.exit(0)\n')), max_workers=1)
    manager.submit(Task(JobKind.LIST, ('/dev/fake1',)))

    assert manager.wait_for_idle(10)
    manager.shutdown()

    assert 'task queued' in caplog.text
    assert 'task started' in caplog.text
    assert 'task finished' in caplog.text
    assert 'kind=list' in caplog.text
    assert 'exit=0' in caplog.text
