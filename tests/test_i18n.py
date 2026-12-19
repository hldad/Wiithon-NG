#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Simplified Chinese catalogue: loading, preference mapping and UI text.

The Qt front-end ships its own .ts/.qm pair under ``wiithon_ng/translations`` and
uses only ``QTranslator``; these tests pin the loading path and the key labels
so a broken catalogue is caught before release.
'''

import os
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

import qt_support as support

from PySide6.QtCore import QCoreApplication, QTranslator, Qt
from PySide6.QtWidgets import QDialogButtonBox

from wiithon_ng.services import repository
from wiithon_ng.ui import i18n
from wiithon_ng.ui.main_window import MainWindow
from wiithon_ng.ui.settings_dialog import SettingsDialog

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TS_PATH = os.path.join(ROOT, 'wiithon_ng', 'translations', 'wiithon_ng_zh_CN.ts')


class CatalogueTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = support.ensure_app()

    def tearDown(self):
        i18n.remove_translators(self.app)

    def test_simplified_chinese_catalogue_is_shipped(self):
        self.assertIn('zh_CN', i18n.available_locales())
        self.assertTrue(os.path.isfile(i18n.catalogue_path('zh_CN')))

    def test_qtranslator_loads_the_compiled_catalogue(self):
        traductor = QTranslator()
        self.assertTrue(traductor.load(i18n.catalogue_path('zh_CN')))
        self.assertEqual(
            traductor.translate('MainWindow', 'All games'), '全部游戏')
        self.assertEqual(
            traductor.translate('GameTableModel', 'Title'), '标题')
        self.assertEqual(
            traductor.translate(
                'MainWindow',
                'Batch extraction: %d succeeded, %d failed, %d cancelled'),
            '批量提取：成功 %d，失败 %d，取消 %d')
        self.assertEqual(
            traductor.translate('MainWindow', 'No partition detected'),
            '未检测到分区')
        self.assertEqual(
            traductor.translate('MainWindow', 'Copy title'), '复制标题')
        self.assertEqual(
            traductor.translate('MainWindow', 'Add archive…'), '添加压缩包…')
        self.assertEqual(
            traductor.translate(
                'MainWindow',
                'Clone all: %d succeeded, %d skipped, %d failed') % (2, 1, 0),
            '克隆全部：成功 2，跳过 1，失败 0')
        self.assertEqual(
            traductor.translate('SettingsDialog', 'Cover width'), '封面宽度')
        self.assertEqual(
            traductor.translate(
                'MainWindow', 'Update WIITDB from GameTDB'),
            '从 GameTDB 更新 WIITDB')
        self.assertEqual(
            traductor.translate('SettingsDialog', 'HTTP proxy (optional)'),
            'HTTP 代理（可选）')
        self.assertEqual(
            traductor.translate('WiiTdb', 'Added: %d') % 3, '新增：3')
        self.assertEqual(
            traductor.translate('WiiTdb', 'Downloading WIITDB… %d%%') % 40,
            '正在下载 WIITDB… 40%')
        self.assertEqual(
            traductor.translate('WiiTdbFilterDialog', 'All regions'),
            '所有区域')

    def test_source_catalogue_has_no_unfinished_message(self):
        arbol = ET.parse(TS_PATH)
        pendientes = [
            mensaje.findtext('source')
            for mensaje in arbol.getroot().iter('message')
            if mensaje.find('translation').get('type') == 'unfinished'
        ]
        self.assertEqual(pendientes, [])

    def test_every_source_has_a_translation(self):
        arbol = ET.parse(TS_PATH)
        vacias = [
            mensaje.findtext('source')
            for mensaje in arbol.getroot().iter('message')
            if not (mensaje.findtext('translation') or '').strip()
        ]
        self.assertEqual(vacias, [])


class TranslatorInstallTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = support.ensure_app()

    def tearDown(self):
        i18n.remove_translators(self.app)

    def test_preference_selects_the_catalogue(self):
        self.assertEqual(i18n.install_translators(self.app, 'zh_CN'), 'zh_CN')
        self.assertEqual(
            QCoreApplication.translate('MainWindow', 'Ready'), '就绪')
        self.assertEqual(
            QCoreApplication.translate('SettingsDialog', 'Follow system'),
            '跟随系统')

    def test_qt_standard_buttons_are_localised_too(self):
        i18n.install_translators(self.app, 'zh_CN')
        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self.assertEqual(
            [boton.text() for boton in botones.buttons()], ['确定', '取消'])

    def test_english_keeps_the_source_strings(self):
        self.assertEqual(i18n.install_translators(self.app, 'en'), '')
        self.assertEqual(
            QCoreApplication.translate('MainWindow', 'All games'), 'All games')

    def test_language_without_catalogue_falls_back_to_english(self):
        self.assertEqual(i18n.resolve_locale('es'), '')
        self.assertEqual(i18n.install_translators(self.app, 'es'), '')

    def test_follow_system_uses_the_desktop_locale(self):
        with mock.patch.object(i18n.QLocale, 'system') as sistema:
            sistema.return_value.name.return_value = 'zh_CN'
            self.assertEqual(i18n.resolve_locale('system'), 'zh_CN')
            self.assertEqual(i18n.install_translators(self.app, 'system'),
                             'zh_CN')

    def test_system_language_region_falls_back_to_the_language(self):
        with mock.patch.object(i18n.QLocale, 'system') as sistema:
            sistema.return_value.name.return_value = 'zh_TW'
            self.assertEqual(i18n.resolve_locale('system'), 'zh_CN')

    def test_install_reads_the_saved_preference(self):
        repository.set_preference('APPLICATION_LANGUAGE', 'zh_CN', 'select')
        self.assertEqual(i18n.install_translators(self.app), 'zh_CN')
        self.assertEqual(
            QCoreApplication.translate('MainWindow', 'Library refreshed'),
            '游戏库已刷新')

    def test_removing_translators_restores_the_source_text(self):
        i18n.install_translators(self.app, 'zh_CN')
        i18n.remove_translators(self.app)
        self.assertEqual(
            QCoreApplication.translate('MainWindow', 'All games'), 'All games')

    def test_startup_installs_the_saved_translators(self):
        from wiithon_ng.ui import app as app_module

        with mock.patch.object(app_module, 'QApplication') as aplicacion, \
                mock.patch.object(app_module, 'MainWindow'), \
                mock.patch.object(app_module, 'apply_theme'), \
                mock.patch.object(app_module.i18n,
                                  'install_translators') as instalar:
            aplicacion.return_value.exec.return_value = 0
            app_module.main(['wiithon_ng.py'])

        instalar.assert_called_once()


class TranslatedUiTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from wiithon_ng.ui.theme import apply_theme
        cls.app = support.ensure_app()
        apply_theme(cls.app)

    def setUp(self):
        self._refresh = mock.patch.object(MainWindow, 'refresh_library')
        self._refresh.start()

    def tearDown(self):
        self._refresh.stop()
        i18n.remove_translators(self.app)

    def make_window(self):
        ventana = MainWindow()
        self.addCleanup(ventana.close)
        return ventana

    def test_main_window_uses_chinese_labels(self):
        i18n.install_translators(self.app, 'zh_CN')
        ventana = self.make_window()

        self.assertEqual(ventana.menuBar().actions()[0].text(), '文件')
        self.assertEqual(ventana.settings_action.text(), '设置…')
        self.assertEqual(ventana.search.placeholderText(), '搜索标题或 ID…')
        self.assertEqual(ventana.view_title.text(), '全部游戏')
        self.assertEqual(ventana.view_count.text(), '0 款游戏')
        self.assertEqual(ventana.empty_title.text(), '未找到 WBFS 分区')
        self.assertEqual(ventana.empty_button.text(), '重新扫描')
        self.assertEqual(ventana.detail_title.text(), '未选择游戏')
        self.assertEqual(ventana.cover.text(), '无封面')
        self.assertEqual(
            ventana.table.model().headerData(0, Qt.Orientation.Horizontal),
            '标题')

    def test_main_window_falls_back_to_english(self):
        ventana = self.make_window()

        self.assertEqual(ventana.menuBar().actions()[0].text(), 'File')
        self.assertEqual(ventana.empty_title.text(), 'No WBFS partition found')
        self.assertEqual(
            ventana.table.model().headerData(0, Qt.Orientation.Horizontal),
            'Title')

    def test_settings_dialog_is_translated(self):
        repository.set_preference('APPLICATION_LANGUAGE', 'system', 'select')
        i18n.install_translators(self.app, 'zh_CN')
        dialogo = SettingsDialog()
        self.addCleanup(dialogo.reject)

        self.assertEqual(dialogo.windowTitle(), '设置')
        combo = dialogo._fields['APPLICATION_LANGUAGE'][1]
        self.assertEqual(combo.currentText(), '跟随系统')

    def test_saving_a_new_language_prompts_for_a_restart(self):
        repository.set_preference('APPLICATION_LANGUAGE', 'en', 'select')

        class DialogoFalso:
            language_changed = True

            def __init__(self, parent=None):
                pass

            def exec(self):
                return 1

        ventana = self.make_window()
        with mock.patch('wiithon_ng.ui.main_window.SettingsDialog', DialogoFalso), \
                mock.patch('wiithon_ng.ui.main_window.QMessageBox.information') \
                as aviso:
            ventana._show_settings()

        aviso.assert_called_once()
        self.assertIn('restarted', aviso.call_args[0][2])

    def test_saving_without_language_change_does_not_prompt(self):
        class DialogoFalso:
            language_changed = False

            def __init__(self, parent=None):
                pass

            def exec(self):
                return 1

        ventana = self.make_window()
        with mock.patch('wiithon_ng.ui.main_window.SettingsDialog', DialogoFalso), \
                mock.patch('wiithon_ng.ui.main_window.QMessageBox.information') \
                as aviso:
            ventana._show_settings()

        aviso.assert_not_called()
        self.assertEqual(ventana.statusBar().currentMessage(), 'Settings saved')


if __name__ == '__main__':
    unittest.main()
