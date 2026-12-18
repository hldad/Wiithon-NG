#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Search filtering and sorting of the game list model.'''

import unittest

import qt_app.tests.support as support

support.install()

from PySide6.QtCore import Qt

from qt_app.models import GameTableModel
from qt_app.repository import GameInfo

GAMES = (
    GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5, '/dev/sdb1'),
    GameInfo('RMCE01', 'Mario Kart Wii', 3.2, '/dev/sdb1'),
    GameInfo('RZDE01', 'The Legend of Zelda: Twilight Princess', 4.0,
             '/dev/sdc1'),
)


def build_model():
    modelo = GameTableModel()
    modelo.set_games(GAMES)
    return modelo


def titles(modelo):
    return [modelo.game_at(fila).title for fila in range(modelo.rowCount())]


class SearchFilterTest(unittest.TestCase):

    def setUp(self):
        self.model = build_model()

    def test_empty_filter_keeps_every_game(self):
        self.assertEqual(self.model.rowCount(), len(GAMES))

    def test_title_match_is_case_insensitive(self):
        self.model.set_text_filter('mario')
        self.assertEqual(self.model.rowCount(), 2)
        self.model.set_text_filter('MARIO')
        self.assertEqual(self.model.rowCount(), 2)
        self.model.set_text_filter('MaRiO')
        self.assertEqual(self.model.rowCount(), 2)

    def test_idgame_match_is_case_insensitive(self):
        for filtro in ('smne01', 'SMNE01', 'SmNe01'):
            self.model.set_text_filter(filtro)
            self.assertEqual(
                [self.model.game_at(0).idgame], ['SMNE01'], filtro)
            self.assertEqual(self.model.rowCount(), 1)
        self.model.set_text_filter('rzde')
        self.assertEqual([self.model.game_at(0).idgame], ['RZDE01'])

    def test_filter_ignores_surrounding_whitespace(self):
        self.model.set_text_filter('  zelda  ')
        self.assertEqual(self.model.rowCount(), 1)

    def test_unknown_text_empties_the_view(self):
        self.model.set_text_filter('metroid')
        self.assertEqual(self.model.rowCount(), 0)

    def test_clearing_the_filter_restores_every_game(self):
        self.model.set_text_filter('mario')
        self.model.set_text_filter('')
        self.assertEqual(self.model.rowCount(), len(GAMES))

    def test_search_is_combined_with_the_device_filter(self):
        self.model.set_device_filter('/dev/sdc1')
        self.model.set_text_filter('zelda')
        self.assertEqual(
            [self.model.game_at(fila).device
             for fila in range(self.model.rowCount())], ['/dev/sdc1'])
        self.model.set_text_filter('mario')
        self.assertEqual(self.model.rowCount(), 0)
        self.model.set_text_filter('')
        self.model.set_device_filter('')
        self.assertEqual(self.model.rowCount(), len(GAMES))


class SortTest(unittest.TestCase):

    def setUp(self):
        self.model = build_model()

    def test_default_order_is_title_ascending(self):
        self.assertEqual(titles(self.model), sorted(titles(self.model)))

    def test_sort_by_size_descending(self):
        self.model.sort(2, Qt.SortOrder.DescendingOrder)
        tamanos = [self.model.game_at(fila).size_gb
                   for fila in range(self.model.rowCount())]
        self.assertEqual(tamanos, sorted(tamanos, reverse=True))

    def test_sort_by_id_and_partition(self):
        self.model.sort(1, Qt.SortOrder.AscendingOrder)
        identificadores = [self.model.game_at(fila).idgame
                           for fila in range(self.model.rowCount())]
        self.assertEqual(identificadores, sorted(identificadores))

        self.model.sort(3, Qt.SortOrder.AscendingOrder)
        dispositivos = [self.model.game_at(fila).device
                        for fila in range(self.model.rowCount())]
        self.assertEqual(dispositivos, sorted(dispositivos))

    def test_sort_survives_a_filter_change(self):
        self.model.sort(2, Qt.SortOrder.DescendingOrder)
        self.model.set_text_filter('mario')
        tamanos = [self.model.game_at(fila).size_gb
                   for fila in range(self.model.rowCount())]
        self.assertEqual(tamanos, sorted(tamanos, reverse=True))


if __name__ == '__main__':
    unittest.main()
