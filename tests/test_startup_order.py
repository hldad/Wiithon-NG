#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Startup order (``ORDEN_INICIAL``) and the remembered IDGAME.

``F`` sorts by the newest WIITDB release first, ``N`` keeps the alphabetical
title order.  The selected IDGAME is stored in the shared preferences table and
re-selected after the next library refresh.
'''

from datetime import date
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtCore import Qt  # noqa: E402

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui.main_window import IDGAME_PREF, MainWindow  # noqa: E402
from wiithon_ng.core.wiitdb_schema import (  # noqa: E402
    Juego, JuegoWIITDB, Particion,
)

pytestmark = pytest.mark.smoke

PARTITION = repository.PartitionInfo(
    '/dev/sdb1', 'wbfs', 20.0, 40.0, 60.0, 'USB')

GAMES = (
    repository.GameInfo('MKWEE9', 'Mario Kart Wii', 3.8, '/dev/sdb1'),
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, '/dev/sdb1'),
    repository.GameInfo('WSPE01', 'Wii Sports', 0.4, '/dev/sdb1'),
)

RELEASES = {
    'MKWEE9': date(2008, 4, 10),
    'SMNE01': date(2009, 11, 12),
}


def seed_library():
    with repository._session() as session:
        particion = Particion([
            PARTITION.device, PARTITION.kind, '%.1fG' % PARTITION.used_gb,
            '%.1fG' % PARTITION.free_gb, '%.1fG' % PARTITION.total_gb,
            PARTITION.vendor, ''])
        session.add(particion)
        session.flush()
        for info in GAMES:
            juego = Juego([info.idgame, info.title, str(info.size_gb)])
            juego.particion = particion
            session.add(juego)
        for idgame, fecha in RELEASES.items():
            info = JuegoWIITDB(idgame, 'Title %s' % idgame, region='Europe')
            info.fecha_lanzamiento = fecha
            session.add(info)


def titles(ventana):
    return [ventana.model.game_at(fila).title
            for fila in range(ventana.model.rowCount())]


@pytest.fixture()
def window(qapp, empty_library):
    seed_library()
    with mock.patch.object(MainWindow, 'refresh_library'):
        ventana = MainWindow()
    ventana._on_refreshed(True, [PARTITION], list(GAMES))
    qapp.processEvents()
    yield ventana
    ventana.close()
    qapp.processEvents()
    ventana.deleteLater()


def test_name_order_keeps_titles_alphabetical(window):
    repository.set_preference('ORDEN_INICIAL', 'N', 'select')
    window._start_order_applied = False
    window._on_refreshed(True, [PARTITION], list(GAMES))

    assert titles(window) == [
        'Mario Kart Wii', 'New Super Mario Bros. Wii', 'Wii Sports']


def test_date_order_puts_the_newest_release_first(window):
    repository.set_preference('ORDEN_INICIAL', 'F', 'select')
    window._start_order_applied = False
    window._on_refreshed(True, [PARTITION], list(GAMES))

    assert titles(window) == [
        'New Super Mario Bros. Wii', 'Mario Kart Wii', 'Wii Sports']


def test_header_click_returns_to_plain_column_sorting(window):
    repository.set_preference('ORDEN_INICIAL', 'F', 'select')
    window._start_order_applied = False
    window._on_refreshed(True, [PARTITION], list(GAMES))

    window.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)

    assert titles(window)[0] == 'Mario Kart Wii'


def test_remembered_idgame_is_selected_after_refresh(window):
    repository.set_preference(IDGAME_PREF, 'WSPE01', 'string')
    window._remembered_idgame = 'WSPE01'
    window._on_refreshed(True, [PARTITION], list(GAMES))

    assert window._selected_game().idgame == 'WSPE01'


def test_unknown_remembered_idgame_falls_back_to_the_first_row(window):
    window._remembered_idgame = 'ZZZZZZ'
    window._on_refreshed(True, [PARTITION], list(GAMES))

    assert window._selected_rows() == [0]


def test_selecting_a_game_updates_the_preference(window):
    fila = next(fila for fila in range(window.model.rowCount())
                if window.model.game_at(fila).idgame == 'WSPE01')
    window.table.selectRow(fila)
    window.repaint()
    window._on_game_selected()

    assert repository.get_preference(IDGAME_PREF) == 'WSPE01'
