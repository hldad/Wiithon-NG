#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Window state kept in the shared preferences table: column widths,
selected partition and start-maximized.'''

import unittest
from unittest import mock

import qt_support as support

from PySide6.QtCore import Qt

from wiithon_ng.services import repository
from wiithon_ng.ui.main_window import MainWindow

PARTITIONS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 12.0, 40.0, 52.0, 'USB'),
    repository.PartitionInfo(
        '/dev/sdc1', 'fat32', 30.0, 60.0, 90.0, 'SD',
        library_path='/run/media/SD/wbfs', mount_point='/run/media/SD',
        has_wbfs_library=True),
)

GAMES = (
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5,
                        '/dev/sdb1'),
    repository.GameInfo('RZDE01', 'The Legend of Zelda', 4.0, '/dev/sdc1'),
)


class WindowStateTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from wiithon_ng.ui.theme import apply_theme
        cls.app = support.ensure_app()
        apply_theme(cls.app)

    def setUp(self):
        self._refresh_patch = mock.patch.object(MainWindow, 'refresh_library')
        self._refresh_patch.start()

    def tearDown(self):
        self._refresh_patch.stop()

    def make_window(self):
        window = MainWindow()
        self.addCleanup(window.close)
        return window

    # -------------------------------------------------------- column widths

    def test_column_widths_are_saved_and_restored(self):
        window = self.make_window()
        window.table.horizontalHeader().resizeSection(1, 123)
        window._columns_timer.stop()
        window._save_column_widths()

        guardado = repository.get_preference('qt_column_widths', '')
        self.assertEqual([int(parte) for parte in guardado.split(',')][0], 123)

        otra = self.make_window()
        self.assertEqual(otra.table.horizontalHeader().sectionSize(1), 123)

    def test_invalid_stored_widths_are_ignored(self):
        repository.set_preference('qt_column_widths', 'nope,10', 'string')
        window = self.make_window()
        self.assertGreaterEqual(
            window.table.horizontalHeader().sectionSize(1), 40)

    # ------------------------------------------------------ partition memory

    def test_remembered_partition_is_selected_after_refresh(self):
        repository.set_preference('device_seleccionado', '/dev/sdc1', 'string')
        window = self.make_window()

        window._on_refreshed(True, list(PARTITIONS), list(GAMES))

        self.assertEqual(window._current_device(), '/dev/sdc1')
        self.assertEqual(
            [window.model.game_at(fila).device
             for fila in range(window.model.rowCount())], ['/dev/sdc1'])
        self.assertEqual(
            repository.get_preference('device_seleccionado'), '/dev/sdc1')

    def test_unknown_remembered_partition_falls_back_to_all_games(self):
        repository.set_preference('device_seleccionado', '/dev/nope', 'string')
        window = self.make_window()

        window._on_refreshed(True, list(PARTITIONS), list(GAMES))

        self.assertEqual(window._current_device(), '')
        self.assertEqual(window.model.rowCount(), len(GAMES))
        self.assertEqual(repository.get_preference('device_seleccionado'), '')

    def test_choosing_a_partition_updates_the_preference(self):
        repository.set_preference('device_seleccionado', '', 'string')
        window = self.make_window()
        window._on_refreshed(True, list(PARTITIONS), list(GAMES))

        window.sidebar_list.setCurrentRow(2)

        self.assertEqual(window._current_device(), '/dev/sdc1')
        self.assertEqual(
            repository.get_preference('device_seleccionado'), '/dev/sdc1')

    # ------------------------------------------------------- start maximized

    def test_start_maximized_preference_is_applied(self):
        repository.set_preference('init_minimize', 'True', 'bool')
        try:
            window = self.make_window()
            self.assertTrue(
                window.windowState() & Qt.WindowState.WindowMaximized)
        finally:
            repository.set_preference('init_minimize', 'False', 'bool')


if __name__ == '__main__':
    unittest.main()
