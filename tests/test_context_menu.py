#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Game list context menu: clipboard, partition folder, WIITDB and searches.

The menu is built from the shared preferences table, so the commands and the
search templates can be changed without touching this module.  Web/folder
launches are asserted on ``subprocess.Popen``; nothing is really opened.
'''

from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtGui import QAction, QGuiApplication  # noqa: E402

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui.main_window import MainWindow  # noqa: E402
from wiithon_ng.ui.settings_dialog import SEARCH_ENGINES  # noqa: E402
from wiithon_ng.core.wiitdb_schema import Juego, Particion  # noqa: E402

pytestmark = pytest.mark.smoke

PARTITIONS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 20.0, 40.0, 60.0, 'USB'),
    repository.PartitionInfo(
        '/dev/sdc1', 'fat32', 30.0, 60.0, 90.0, 'SD',
        library_path='/mnt/sd/wbfs'),
)

GAMES = (
    repository.GameInfo('MKWEE9', 'Mario Kart Wii', 3.8, '/dev/sdb1'),
    repository.GameInfo('RZDE01', 'The Legend of Zelda', 4.0, '/dev/sdc1'),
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
def window(qapp, empty_library):
    seed_library(PARTITIONS, GAMES)
    with mock.patch.object(MainWindow, 'refresh_library'):
        ventana = MainWindow()
        ventana._on_refreshed(True, list(PARTITIONS), list(GAMES))
        qapp.processEvents()
        yield ventana
        ventana.close()
        qapp.processEvents()
        ventana.deleteLater()


def game(ventana, idgame):
    for fila in range(ventana.model.rowCount()):
        juego = ventana.model.game_at(fila)
        if juego.idgame == idgame:
            return juego
    raise AssertionError('%s is not in the list' % idgame)


def action(menu, name):
    encontrada = menu.findChild(QAction, name)
    assert encontrada is not None, 'missing action %s' % name
    return encontrada


def metadata(juego, release='2008-04-10'):
    return repository.GameDetails(
        game=juego, region='Europe', developer='Nintendo',
        publisher='Nintendo', release=release)


def test_menu_offers_copy_open_wiitdb_and_all_searches(window):
    juego = game(window, 'MKWEE9')
    with mock.patch.object(repository, 'load_details',
                           return_value=metadata(juego)):
        menu = window._build_context_menu(juego)

    assert action(menu, 'contextCopyTitle').text() == 'Copy title'
    assert action(menu, 'contextCopyIdgame').text() == 'Copy IDGAME'
    assert action(menu, 'contextOpenPartition').text() == 'Open partition'
    assert action(menu, 'contextViewWiitdb').text() == 'View on WiiTDB'
    for etiqueta, _clave, _defecto in SEARCH_ENGINES:
        assert action(menu, 'contextSearch%s' % etiqueta).text() == etiqueta


def test_copy_title_and_idgame_use_the_clipboard(window):
    juego = game(window, 'MKWEE9')
    with mock.patch.object(repository, 'load_details',
                           return_value=repository.GameDetails(game=juego)):
        menu = window._build_context_menu(juego)

    action(menu, 'contextCopyTitle').trigger()
    assert QGuiApplication.clipboard().text() == 'Mario Kart Wii'
    assert window.statusBar().currentMessage() == 'Copied to the clipboard'

    action(menu, 'contextCopyIdgame').trigger()
    assert QGuiApplication.clipboard().text() == 'MKWEE9'


def test_open_partition_uses_the_configured_command(window):
    juego = game(window, 'RZDE01')
    repository.set_preference(
        'COMANDO_ABRIR_CARPETA', '/usr/bin/open-folder', 'string')
    with mock.patch.object(repository, 'load_details',
                           return_value=repository.GameDetails(game=juego)):
        menu = window._build_context_menu(juego)

    abrir = action(menu, 'contextOpenPartition')
    assert abrir.isEnabled()
    with mock.patch('wiithon_ng.ui.main_window.subprocess.Popen') as lanzar:
        abrir.trigger()

    assert lanzar.call_args[0][0] == ['/usr/bin/open-folder', '/mnt/sd']


def test_unmounted_wbfs_partition_disables_open(window):
    juego = game(window, 'MKWEE9')
    with mock.patch.object(MainWindow, '_mount_point', return_value=''), \
            mock.patch.object(repository, 'load_details',
                              return_value=repository.GameDetails(game=juego)):
        menu = window._build_context_menu(juego)

    abrir = action(menu, 'contextOpenPartition')
    assert not abrir.isEnabled()
    assert 'not mounted' in abrir.toolTip()


def test_wiitdb_action_depends_on_local_metadata(window):
    juego = game(window, 'MKWEE9')
    with mock.patch.object(repository, 'load_details',
                           return_value=repository.GameDetails(game=juego)):
        menu = window._build_context_menu(juego)
    assert not action(menu, 'contextViewWiitdb').isEnabled()

    with mock.patch.object(repository, 'load_details',
                           return_value=metadata(juego)):
        menu = window._build_context_menu(juego)
        wiitdb = action(menu, 'contextViewWiitdb')
        assert wiitdb.isEnabled()
        with mock.patch('wiithon_ng.ui.main_window.subprocess.Popen') as lanzar:
            wiitdb.trigger()

    assert lanzar.call_args[0][0] == ['xdg-open', 'http://wiitdb.com/Game/MKWEE9']


def test_search_uses_the_url_template_from_the_settings(window):
    juego = game(window, 'MKWEE9')
    repository.set_preference(
        'BUSCAR_URL_GOOGLE', 'https://search.test/?q=%s', 'string')
    with mock.patch.object(repository, 'load_details',
                           return_value=repository.GameDetails(game=juego)):
        menu = window._build_context_menu(juego)

    with mock.patch('wiithon_ng.ui.main_window.subprocess.Popen') as lanzar:
        action(menu, 'contextSearchGoogle').trigger()

    assert lanzar.call_args[0][0] == [
        'xdg-open', 'https://search.test/?q=Mario%20Kart%20Wii']


def test_search_template_without_placeholder_is_opened_as_is(window):
    juego = game(window, 'MKWEE9')
    repository.set_preference(
        'BUSCAR_URL_WIKIPEDIA', 'https://wiki.test/fixed', 'string')
    with mock.patch.object(repository, 'load_details',
                           return_value=repository.GameDetails(game=juego)):
        menu = window._build_context_menu(juego)

    with mock.patch('wiithon_ng.ui.main_window.subprocess.Popen') as lanzar:
        action(menu, 'contextSearchWikipedia').trigger()

    assert lanzar.call_args[0][0] == ['xdg-open', 'https://wiki.test/fixed']


def test_menu_without_a_game_has_no_actions(window):
    menu = window._build_context_menu(None)

    assert menu.actions() == []
