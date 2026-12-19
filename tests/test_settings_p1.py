#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Settings dialog: P1 entries stored in the shared preferences table.

Covers image sizes and providers, default cover/disc types, WIITDB language and
account, the six search templates, partition colours and the RAR toggles.
'''

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtWidgets import QLineEdit  # noqa: E402

from wiithon_ng.services import repository  # noqa: E402
from wiithon_ng.ui.settings_dialog import (  # noqa: E402
    DEFAULT_COVER_PROVIDERS, DEFAULT_DISC_PROVIDERS, SEARCH_ENGINES,
    SettingsDialog,
)

pytestmark = pytest.mark.smoke


@pytest.fixture()
def dialog(qapp, empty_library):
    dialogo = SettingsDialog()
    yield dialogo
    dialogo.reject()
    dialogo.deleteLater()


def widget(dialogo, clave):
    return dialogo._fields[clave][1]


def test_image_sizes_and_providers_have_defaults(dialog):
    assert widget(dialog, 'WIDTH_COVERS').value() == 160
    assert widget(dialog, 'HEIGHT_COVERS').value() == 224
    assert widget(dialog, 'WIDTH_DISCS').value() == 160
    assert widget(dialog, 'HEIGHT_DISCS').value() == 160
    assert widget(dialog, 'PROVIDER_COVERS').toPlainText() \
        == DEFAULT_COVER_PROVIDERS
    assert widget(dialog, 'PROVIDER_DISCS').toPlainText() \
        == DEFAULT_DISC_PROVIDERS
    assert 'art.gametdb.com' in widget(dialog, 'PROVIDER_COVERS').toPlainText()


def test_wiitdb_and_search_defaults(dialog):
    assert widget(dialog, 'URL_ZIP_WIITDB').text().endswith('wiitdb.zip')
    assert widget(dialog, 'LANG_PRINCIPAL').currentData() == 'EN'
    assert widget(dialog, 'LANG_SECUNDARIO').currentData() == 'ES'
    assert widget(dialog, 'PASS_WIITDB').echoMode() \
        == QLineEdit.EchoMode.Password
    for _etiqueta, clave, defecto in SEARCH_ENGINES:
        assert widget(dialog, clave).text() == defecto


def test_cover_and_disc_types_offer_every_legacy_value(dialog):
    portada = widget(dialog, 'tipo_caratula')
    assert [portada.itemData(fila) for fila in range(portada.count())] \
        == ['0', '1', '2']
    disco = widget(dialog, 'tipo_disc_art')
    assert [disco.itemData(fila) for fila in range(disco.count())] == ['0', '1']


def test_colour_choices_match_the_legacy_palette(dialog):
    combo = widget(dialog, 'COLOR_BACKGROUND1')
    assert combo.findData('darkred') >= 0
    assert combo.findData('#FF0000') >= 0
    assert widget(dialog, 'COLOR_BACKGROUND1').currentData() == 'white'
    assert widget(dialog, 'COLOR_FOREGROUND2').currentData() == 'darkgreen'
    assert widget(dialog, 'COLOR_FOREGROUND3').currentData() == 'darkblue'


def test_accept_persists_the_new_fields(dialog):
    widget(dialog, 'WIDTH_COVERS').setValue(320)
    widget(dialog, 'HEIGHT_COVERS').setValue(480)
    widget(dialog, 'WIDTH_DISCS').setValue(200)
    widget(dialog, 'HEIGHT_DISCS').setValue(200)
    widget(dialog, 'PROVIDER_COVERS').setPlainText('http://covers.test/%s.png')
    widget(dialog, 'PROVIDER_DISCS').setPlainText('http://discs.test/%s.png')
    widget(dialog, 'tipo_caratula').setCurrentIndex(
        widget(dialog, 'tipo_caratula').findData('1'))
    widget(dialog, 'tipo_disc_art').setCurrentIndex(
        widget(dialog, 'tipo_disc_art').findData('1'))
    widget(dialog, 'URL_ZIP_WIITDB').setText('https://db.test/wiitdb.zip')
    widget(dialog, 'LANG_PRINCIPAL').setCurrentIndex(
        widget(dialog, 'LANG_PRINCIPAL').findData('ZHCN'))
    widget(dialog, 'LANG_SECUNDARIO').setCurrentIndex(
        widget(dialog, 'LANG_SECUNDARIO').findData('JA'))
    widget(dialog, 'USER_WIITDB').setText('player')
    widget(dialog, 'PASS_WIITDB').setText('secret')
    widget(dialog, 'BUSCAR_URL_GOOGLE').setText('https://g.test/?q=%s')
    widget(dialog, 'COLOR_BACKGROUND1').setCurrentIndex(
        widget(dialog, 'COLOR_BACKGROUND1').findData('black'))
    widget(dialog, 'COLOR_FOREGROUND1').setCurrentIndex(
        widget(dialog, 'COLOR_FOREGROUND1').findData('white'))
    widget(dialog, 'rar_overwrite_iso').setChecked(False)
    widget(dialog, 'rar_preguntar_borrar_iso').setChecked(False)
    widget(dialog, 'rar_preguntar_borrar_rar').setChecked(True)
    widget(dialog, 'proponer_nombre').setChecked(False)

    dialog.accept()

    assert repository.get_preference('WIDTH_COVERS') == '320'
    assert repository.get_preference('HEIGHT_COVERS') == '480'
    assert repository.get_preference('WIDTH_DISCS') == '200'
    assert repository.get_preference('HEIGHT_DISCS') == '200'
    assert repository.get_preference('PROVIDER_COVERS') \
        == 'http://covers.test/%s.png'
    assert repository.get_preference('PROVIDER_DISCS') \
        == 'http://discs.test/%s.png'
    assert repository.get_preference('tipo_caratula') == '1'
    assert repository.get_preference('tipo_disc_art') == '1'
    assert repository.get_preference('URL_ZIP_WIITDB') \
        == 'https://db.test/wiitdb.zip'
    assert repository.get_preference('LANG_PRINCIPAL') == 'ZHCN'
    assert repository.get_preference('LANG_SECUNDARIO') == 'JA'
    assert repository.get_preference('USER_WIITDB') == 'player'
    assert repository.get_preference('PASS_WIITDB') == 'secret'
    assert repository.get_preference('BUSCAR_URL_GOOGLE') \
        == 'https://g.test/?q=%s'
    assert repository.get_preference('COLOR_BACKGROUND1') == 'black'
    assert repository.get_preference('COLOR_FOREGROUND1') == 'white'
    assert repository.get_preference('rar_overwrite_iso') == 'False'
    assert repository.get_preference('rar_preguntar_borrar_iso') == 'False'
    assert repository.get_preference('rar_preguntar_borrar_rar') == 'True'
    assert repository.get_preference('proponer_nombre') == 'False'


def test_unknown_written_preferences_are_loaded_back(qapp, empty_library):
    repository.set_preference('WIDTH_COVERS', '512', 'int')
    repository.set_preference('PROVIDER_DISCS', 'http://x/%s.png', 'memo')
    repository.set_preference('tipo_caratula', '2', 'string')
    repository.set_preference('LANG_PRINCIPAL', 'FR', 'select')

    dialogo = SettingsDialog()
    try:
        assert widget(dialogo, 'WIDTH_COVERS').value() == 512
        assert widget(dialogo, 'PROVIDER_DISCS').toPlainText() \
            == 'http://x/%s.png'
        assert widget(dialogo, 'tipo_caratula').currentData() == '2'
        assert widget(dialogo, 'LANG_PRINCIPAL').currentData() == 'FR'
    finally:
        dialogo.reject()
        dialogo.deleteLater()
