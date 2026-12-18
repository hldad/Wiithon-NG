#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Detail panel linkage: metadata and cover empty states.'''

import unittest
from unittest import mock

import qt_app.tests.support as support

support.install()

from qt_app import repository
from qt_app.main_window import MainWindow

GAME = repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5,
                           '/dev/sdb1')


class DetailsPanelTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from qt_app.theme import apply_theme
        cls.app = support.ensure_app()
        apply_theme(cls.app)

    def setUp(self):
        self._refresh_patch = mock.patch.object(MainWindow, 'refresh_library')
        self._refresh_patch.start()
        self.window = MainWindow()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.app.processEvents()
        self._refresh_patch.stop()

    def show_game(self, detalles):
        with mock.patch.object(repository, 'load_details',
                               return_value=detalles):
            self.window._show_game(GAME)

    def test_game_without_wiitdb_metadata_shows_a_notice(self):
        self.show_game(repository.GameDetails(game=GAME))

        self.assertFalse(self.window.detail_notice.isHidden())
        self.assertIn('WIITDB', self.window.detail_notice.text())
        for clave in ('region', 'developer', 'publisher', 'release',
                      'genres', 'players'):
            self.assertEqual(self.window.meta_values[clave].text(), '—')
        self.assertIn('No description available',
                      self.window.synopsis.text())
        self.assertEqual(self.window.detail_title.text(), GAME.title)

    def test_game_with_wiitdb_metadata_hides_the_notice(self):
        detalles = repository.GameDetails(
            game=GAME, region='Europe', developer='Nintendo',
            publisher='Nintendo', release='2009-11-12', genres='Platform',
            players='4', synopsis='A side-scrolling platform game.')
        self.show_game(detalles)

        self.assertTrue(self.window.detail_notice.isHidden())
        self.assertEqual(self.window.meta_values['region'].text(), 'Europe')
        self.assertEqual(self.window.meta_values['players'].text(), '4')
        self.assertEqual(self.window.synopsis.text(),
                         'A side-scrolling platform game.')

    def test_game_without_cover_shows_the_placeholder(self):
        self.show_game(repository.GameDetails(game=GAME, region='Europe'))

        self.assertEqual(self.window.cover.text(), 'No cover')
        self.assertIn(GAME.idgame, self.window.cover.toolTip())

    def test_clearing_the_selection_resets_the_panel(self):
        self.show_game(repository.GameDetails(game=GAME))
        self.window._show_game(None)

        self.assertEqual(self.window.detail_title.text(), 'No game selected')
        self.assertEqual(self.window.cover.text(), 'No cover')
        self.assertTrue(self.window.detail_notice.isHidden())
        self.assertEqual(self.window.chip_id.text(), '—')
        self.assertIn('Select a game', self.window.synopsis.text())


if __name__ == '__main__':
    unittest.main()
