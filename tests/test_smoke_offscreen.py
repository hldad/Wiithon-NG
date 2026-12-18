#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless smoke tests for the PySide6 shell.

Mirrors the snippet documented in docs/TODO-pyside6.md section 6: build the
main window, wait for the refresh thread to finish, then check the empty state
and a populated library. Always run with QT_QPA_PLATFORM=offscreen.
'''

import time

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from wiithon_ng.core import config  # noqa: E402
from wiithon_ng.main_window import MainWindow  # noqa: E402
from wiithon_ng.theme import apply_theme  # noqa: E402

pytestmark = pytest.mark.smoke

TIMEOUT = 30.0


def _run_refresh(qapp, window):
    '''Pump the event loop until the refresh thread has come and gone.'''
    deadline = time.time() + TIMEOUT
    started = False
    while time.time() < deadline:
        qapp.processEvents()
        started = started or window._thread is not None
        if started and window._thread is None:
            return True
        time.sleep(0.02)
    return False


def test_main_window_offscreen_empty_library(
        qapp, empty_library, detector_factory, wrapper_factory, monkeypatch):
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector_factory())
    monkeypatch.setattr(config, 'WBFS_APP', wrapper_factory({}))
    apply_theme(qapp)

    window = MainWindow()
    window.show()
    assert _run_refresh(qapp, window), 'refresh thread did not finish'

    assert 'No WBFS partition found' in window.empty_title.text()
    assert window.status_counts.text().startswith('0 partitions')
    assert window.stack.currentIndex() == 0

    window.close()
    qapp.processEvents()


def test_main_window_offscreen_lists_detected_games(
        qapp, empty_library, detector_factory, wrapper_factory, monkeypatch):
    detector = detector_factory(
        '/dev/sdb1;@;wbfs;@;3.0G;@;7.0G;@;10.0G;@;Samsung;@;')
    wrapper = wrapper_factory({'/dev/sdb1': [
        'GAME01;@;Wii Sports;@;1.500000',
        'GAME02;@;Mario Kart Wii;@;2.250000',
    ]})
    monkeypatch.setattr(config, 'DETECTOR_WBFS', detector)
    monkeypatch.setattr(config, 'WBFS_APP', wrapper)
    apply_theme(qapp)

    window = MainWindow()
    window.show()
    assert _run_refresh(qapp, window), 'refresh thread did not finish'

    assert window.model.rowCount() == 2
    assert window.sidebar_list.count() == 2  # "All games" + the partition
    assert window.stack.currentIndex() == 1
    # The first row is selected automatically and rendered without WIITDB
    # metadata or a cover; both fallbacks must not crash.
    assert window.detail_title.text() == 'Mario Kart Wii'
    assert window.cover.text() == 'No cover'
    assert 'No description available' in window.synopsis.text()
    assert window.status_counts.text().startswith('1 partition')
    assert '2 games' in window.status_counts.text()

    window.close()
    qapp.processEvents()
