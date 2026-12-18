#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Settings dialog: defaults from the shared preferences table and saving.'''

import unittest

import qt_app.tests.support as support

support.install()

from qt_app import repository
from qt_app.settings_dialog import SettingsDialog


class SettingsDialogTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = support.ensure_app()

    def test_defaults_are_read_from_preferences(self):
        repository.set_preference('NUM_HILOS', '12', 'int')
        repository.set_preference('APPLICATION_LANGUAGE', 'es', 'select')

        dialogo = SettingsDialog()
        self.addCleanup(dialogo.reject)

        self.assertEqual(dialogo._fields['NUM_HILOS'][1].value(), 12)
        combo = dialogo._fields['APPLICATION_LANGUAGE'][1]
        self.assertEqual(combo.currentData(), 'es')

    def test_accept_persists_every_field(self):
        dialogo = SettingsDialog()
        self.addCleanup(dialogo.reject)

        dialogo._fields['NUM_HILOS'][1].setValue(8)
        combo = dialogo._fields['APPLICATION_LANGUAGE'][1]
        combo.setCurrentIndex(combo.findData('fr'))
        dialogo._fields['init_minimize'][1].setChecked(True)
        dialogo._fields['ruta_extraer_iso'][1].setText('/tmp/iso')

        dialogo.accept()

        self.assertEqual(repository.get_preference('NUM_HILOS'), '8')
        self.assertEqual(repository.get_preference('APPLICATION_LANGUAGE'), 'fr')
        self.assertEqual(repository.get_preference('init_minimize'), 'True')
        self.assertEqual(repository.get_preference('ruta_extraer_iso'), '/tmp/iso')

    def test_blank_path_is_stored_as_empty(self):
        dialogo = SettingsDialog()
        self.addCleanup(dialogo.reject)

        dialogo._fields['ruta_anadir'][1].setText('   ')
        dialogo.accept()

        self.assertEqual(repository.get_preference('ruta_anadir'), '')


if __name__ == '__main__':
    unittest.main()
