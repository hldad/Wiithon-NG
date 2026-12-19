#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Status bar: partition space, last sync time and multi-select summary.

The window reads the space values reported by the data layer, aggregates them
when the sidebar shows "All games", and stores the last successful sync in the
shared preferences table so it survives a restart.
'''

from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui.main_window import (  # noqa: E402
    LAST_SYNC_PREF, MainWindow,
)
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

PARTITIONS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 20.0, 40.0, 60.0, 'USB'),
    repository.PartitionInfo(
        '/dev/sdc1', 'fat32', 30.0, 60.0, 90.0, 'SD',
        library_path='/run/media/SD/wbfs', mount_point='/run/media/SD',
        has_wbfs_library=True),
)

GAMES = (
    repository.GameInfo('MKWEE9', 'Mario Kart Wii', 3.8, '/dev/sdb1'),
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, '/dev/sdb1'),
    repository.GameInfo('RZDE01', 'The Legend of Zelda', 4.0, '/dev/sdc1'),
    repository.GameInfo('WSPE01', 'Wii Sports', 0.4, '/dev/sdb1'),
)


def seed_library(partitions, games):
    with repository._session() as session:
        por_device = {}
        for info in partitions:
            particion = Particion([
                info.device, info.kind, '%.1fG' % info.used_gb,
                '%.1fG' % info.free_gb, '%.1fG' % info.total_gb,
                info.vendor, ''])
            session.add(particion)
            por_device[info.device] = particion
        session.flush()
        for info in games:
            juego = Juego([info.idgame, info.title, str(info.size_gb)])
            juego.particion = por_device[info.device]
            session.add(juego)


@pytest.fixture()
def make_window(qapp, empty_library):
    with mock.patch.object(MainWindow, 'refresh_library'):
        ventanas = []

        def _make(partitions=PARTITIONS, games=GAMES, refreshed=True):
            seed_library(partitions, games)
            ventana = MainWindow()
            ventanas.append(ventana)
            ventana._on_refreshed(
                refreshed, list(partitions), list(games))
            qapp.processEvents()
            return ventana

        yield _make

        for ventana in ventanas:
            ventana.close()
            qapp.processEvents()
            ventana.deleteLater()


def test_all_games_shows_the_aggregate_space(make_window):
    ventana = make_window()

    assert '50.0 / 150.0 GB' in ventana.status_space.text()
    assert '100.0 GB free' in ventana.status_space.text()
    assert '2 partitions' in ventana.status_space.toolTip()


def test_selecting_a_partition_shows_its_own_space(make_window):
    ventana = make_window()

    ventana.sidebar_list.setCurrentRow(1)

    assert '20.0 / 60.0 GB' in ventana.status_space.text()
    assert '40.0 GB free' in ventana.status_space.text()
    assert ventana.status_space.toolTip().startswith('/dev/sdb1')


def test_successful_sync_is_stored_and_displayed(make_window):
    ventana = make_window()

    assert repository.get_preference(LAST_SYNC_PREF, '')
    assert ventana.status_sync.text().startswith('Last sync: ')
    assert ventana.status_sync.text() != 'Not synced yet'


def test_empty_library_reports_no_partition_and_no_sync(make_window):
    ventana = make_window(partitions=(), games=(), refreshed=False)

    assert ventana.status_space.text() == 'No partition detected'
    assert ventana.status_counts.text().startswith('0 partitions')
    assert ventana.status_sync.text() == 'Not synced yet'
    assert ventana.status_selection.isHidden()


def test_multiple_selected_games_are_summarised(make_window):
    ventana = make_window()

    ventana._select_rows([0, 1])

    assert not ventana.status_selection.isHidden()
    texto = ventana.status_selection.text()
    assert '2 games selected' in texto
    assert 'GB' in texto


def test_single_selection_hides_the_batch_summary(make_window):
    ventana = make_window()

    ventana.table.selectRow(0)

    assert ventana.status_selection.isHidden()


def test_corrupt_sync_timestamp_is_shown_verbatim(make_window):
    ventana = make_window()
    repository.set_preference(LAST_SYNC_PREF, 'not-a-date', 'string')

    assert ventana._sync_text() == 'Last sync: not-a-date'
