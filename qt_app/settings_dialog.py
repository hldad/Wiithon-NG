#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Settings dialog for the PySide6 front-end.

It mirrors the most used entries of the legacy `preferencias.py` and stores
everything in the shared SQLite `preferencias` table (through
`qt_app.repository`), so both front-ends read the same values.  No GTK
modules are imported here.
'''

import os

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox,
    QTabWidget, QVBoxLayout, QWidget,
)

from qt_app import repository
from qt_app.cover_ui import DEFAULT_COVER_CACHE
from qt_app.i18n import SYSTEM_LANGUAGE

# "Follow the desktop locale" plus every language code the legacy front-end
# already stores.  Only English and Simplified Chinese ship a Qt catalogue;
# the rest fall back to English instead of being silently rewritten.
LANGUAGES = (
    ('en', 'English'),
    ('zh_CN', '简体中文'),
    ('es', 'Spanish'),
    ('it', 'Italian'),
    ('fr', 'French'),
    ('de', 'German'),
    ('nl_NL', 'Dutch'),
    ('ca_ES', 'Catalan'),
    ('pt_BR', 'Brazilian Portuguese'),
    ('pt_PT', 'Portuguese'),
    ('sv_SE', 'Swedish'),
    ('gl_ES', 'Galician'),
    ('eu_ES', 'Euskera'),
    ('da_DK', 'Danish'),
)

# synopsis languages understood by the WIITDB catalogue.
WIITDB_LANGUAGES = (
    ('EN', 'English'),
    ('JA', 'Japanese'),
    ('FR', 'French'),
    ('DE', 'German'),
    ('ES', 'Spanish'),
    ('IT', 'Italian'),
    ('NL', 'Dutch'),
    ('PT', 'Portuguese'),
    ('ZHTW', 'Chinese-Taiwan'),
    ('ZHCN', 'Chinese'),
    ('KO', 'Korean'),
)

# Cover providers understood by `qt_app.covers`; "custom" reuses the URL lists
# below so older configurations keep working unchanged.
COVER_PROVIDERS = (
    ('gametdb', 'GameTDB'),
    ('wiiboxart', 'WiiBoxArt'),
    ('custom', 'Custom URLs'),
)

# Languages accepted by the GameTDB artwork catalogue.
COVER_LANGUAGES = (
    ('EN', 'English'),
    ('ES', 'Spanish'),
    ('FR', 'French'),
    ('DE', 'German'),
    ('IT', 'Italian'),
    ('NL', 'Dutch'),
    ('PT', 'Portuguese'),
    ('JA', 'Japanese'),
    ('ZHCN', 'Chinese'),
    ('ZHTW', 'Chinese-Taiwan'),
    ('KO', 'Korean'),
    ('other', 'Other'),
)

COLOURS = (
    ('darkred', 'Dark Red'),
    ('darkgreen', 'Dark Green'),
    ('darkblue', 'Dark Blue'),
    ('#FF0000', 'Red'),
    ('#00FF00', 'Green'),
    ('#0000FF', 'Blue'),
    ('white', 'White'),
    ('black', 'Black'),
)

# One URL per line; ``%s`` is replaced by the IDGAME by the downloader.
DEFAULT_COVER_PROVIDERS = '\n'.join(
    'http://art.gametdb.com/wii/%s/%s/%%s.png' % (tipo, idioma)
    for tipo in ('cover', 'cover3D', 'coverfull')
    for idioma in ('ES', 'EN', 'US'))
DEFAULT_DISC_PROVIDERS = '\n'.join(
    'http://art.gametdb.com/wii/%s/%s/%%s.png' % (tipo, idioma)
    for tipo in ('disc', 'disccustom')
    for idioma in ('ES', 'EN', 'US'))

# Search templates shared with the game list context menu; the defaults mirror
# `preferencias.py`.
SEARCH_ENGINES = (
    ('Google', 'BUSCAR_URL_GOOGLE',
     'http://www.google.es/#hl=es&q=wii %s&meta=&aq=f&oq=&fp=5251967318b7af98'),
    ('Wikipedia', 'BUSCAR_URL_WIKIPEDIA',
     'http://es.wikipedia.org/w/index.php?title=Especial:Buscar&search=wii %s&fulltext=Buscar'),
    ('YouTube', 'BUSCAR_URL_YOUTUBE',
     'http://www.youtube.com/results?search_query=wii %s&search_type=&aq=f'),
    ('IGN', 'BUSCAR_URL_IGN',
     'https://es.ign.com/se/?model=article&video&order_by=-date&q=wii %s'),
    ('GameSpot', 'BUSCAR_URL_GAMESPOT',
     'https://www.gamespot.com/search/?i=site&q=wii %s'),
    ('VGChartz', 'BUSCAR_URL_VGCHARTZ',
     'https://www.vgchartz.com/games/games.php?name=%s&console=Wii&region=All&boxart=Both'),
)

WBFS_OUTPUT_FORMATS = (
    ('-l f0', 'IDGAME.wbfs'),
    ('-l f1', 'IDGAME_TITLE.wbfs'),
    ('-l f2', 'TITLE [IDGAME].wbfs'),
    ('-l d0', 'IDGAME/IDGAME.wbfs'),
    ('-l d1', 'IDGAME_TITLE/IDGAME.wbfs'),
    ('-l d2', 'TITLE [IDGAME]/IDGAME.wbfs'),
)


class SettingsDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr('Settings'))
        self.setModal(True)
        self.setMinimumWidth(560)

        self._fields = {}
        self.language_changed = False
        self._initial_language = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)

        pestañas = QTabWidget()
        pestañas.addTab(self._build_general(), self.tr('General'))
        pestañas.addTab(self._build_paths(), self.tr('Paths'))
        pestañas.addTab(self._build_covers(), self.tr('Covers'))
        pestañas.addTab(self._build_wiitdb(), self.tr('WiiTDB'))
        pestañas.addTab(self._build_search(), self.tr('Search'))
        pestañas.addTab(self._build_colours(), self.tr('Colors'))
        layout.addWidget(pestañas)

        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        layout.addWidget(botones)

    # ------------------------------------------------------------------ pages

    def _build_general(self):
        pagina = QWidget()
        formulario = QFormLayout(pagina)
        formulario.setContentsMargins(14, 16, 14, 14)
        formulario.setSpacing(10)

        opciones = [(SYSTEM_LANGUAGE, self.tr('Follow system'))]
        opciones.extend(LANGUAGES)
        combo = self._add_combo(
            formulario, self.tr('Language'), 'APPLICATION_LANGUAGE',
            opciones, 'en')
        self._initial_language = combo.currentData()

        hilos = QSpinBox()
        hilos.setRange(1, 64)
        hilos.setValue(self._int_value('NUM_HILOS', 16))
        formulario.addRow(self.tr('Background threads'), hilos)
        self._fields['NUM_HILOS'] = ('int', hilos)

        self._add_combo(
            formulario, self.tr('Initial order'), 'ORDEN_INICIAL',
            self._initial_orders(), 'F')

        self._add_line(
            formulario, self.tr('Open folders command'),
            'COMANDO_ABRIR_CARPETA', 'xdg-open')
        self._add_line(
            formulario, self.tr('Open web command'), 'COMANDO_ABRIR_WEB',
            'xdg-open')

        self._add_check(
            formulario, self.tr('Warn when no WBFS partition is found'),
            'ADVERTENCIA_NO_WBFS', True)
        self._add_check(
            formulario, self.tr('Warn when a game has no WIITDB information'),
            'ADVERTENCIA_ACTUALIZAR_WIITDB', True)
        self._add_check(
            formulario, self.tr('Start maximized'), 'init_minimize', False)

        self._add_check(
            formulario,
            self.tr('Replace extracted ISO images without asking'),
            'rar_overwrite_iso', True)
        self._add_check(
            formulario, self.tr('Ask before deleting the .iso after an add'),
            'rar_preguntar_borrar_iso', True)
        self._add_check(
            formulario, self.tr('Ask before deleting the .rar after an add'),
            'rar_preguntar_borrar_rar', False)
        self._add_check(
            formulario, self.tr('Propose a WIITDB title after adding a game'),
            'proponer_nombre', True)

        aviso = QLabel(
            self.tr('Language changes take effect after Wiithon restarts. '
                    'This interface ships English and Simplified Chinese '
                    'translations.'))
        aviso.setWordWrap(True)
        aviso.setObjectName('settingsHint')
        formulario.addRow('', aviso)
        return pagina

    def _initial_orders(self):
        '''Translated choices for the initial sort order (explicit tr calls).'''
        return (
            ('F', self.tr('By date')),
            ('N', self.tr('By name')),
        )

    def _build_paths(self):
        pagina = QWidget()
        formulario = QFormLayout(pagina)
        formulario.setContentsMargins(14, 16, 14, 14)
        formulario.setSpacing(10)

        self._add_line(
            formulario, self.tr('Add games from'), 'ruta_anadir', os.getcwd())
        self._add_line(
            formulario, self.tr('Extract ISO to'), 'ruta_extraer_iso',
            os.getcwd())
        self._add_line(
            formulario, self.tr('Extract RAR to'), 'ruta_extraer_rar', '/tmp')
        self._add_line(
            formulario, self.tr('Copy covers to'), 'ruta_copiar_caratulas',
            os.getcwd())
        self._add_line(
            formulario, self.tr('Copy disc art to'), 'ruta_copiar_discos',
            os.getcwd())
        self._add_combo(
            formulario, self.tr('WBFS extraction format'),
            'FORMATO_WBFS_SALIDA', WBFS_OUTPUT_FORMATS, '-l f1')
        return pagina

    def _build_covers(self):
        pagina = QWidget()
        formulario = QFormLayout(pagina)
        formulario.setContentsMargins(14, 16, 14, 14)
        formulario.setSpacing(10)

        self._add_check(
            formulario, self.tr('Show cover thumbnails'),
            'mostrar_caratulas', True)
        self._add_combo(
            formulario, self.tr('Cover provider'), 'COVER_PROVIDER',
            COVER_PROVIDERS, 'gametdb')
        self._add_combo(
            formulario, self.tr('Cover language'), 'IDIOMA_CARATULAS',
            self._cover_languages(), 'EN')

        self._add_int(
            formulario, self.tr('Cover width'), 'WIDTH_COVERS', 160,
            16, 1024)
        self._add_int(
            formulario, self.tr('Cover height'), 'HEIGHT_COVERS', 224,
            16, 1024)
        self._add_int(
            formulario, self.tr('Disc art width'), 'WIDTH_DISCS', 160,
            16, 1024)
        self._add_int(
            formulario, self.tr('Disc art height'), 'HEIGHT_DISCS', 160,
            16, 1024)

        self._add_path(
            formulario, self.tr('Cover cache folder'),
            'ruta_cache_caratulas', DEFAULT_COVER_CACHE)

        self._add_memo(
            formulario, self.tr('Cover providers'), 'PROVIDER_COVERS',
            DEFAULT_COVER_PROVIDERS,
            self.tr('One URL per line; %s is replaced by the IDGAME. '
                    'Used by the “Custom URLs” provider.'))
        self._add_memo(
            formulario, self.tr('Disc art providers'), 'PROVIDER_DISCS',
            DEFAULT_DISC_PROVIDERS,
            self.tr('One URL per line; %s is replaced by the IDGAME. '
                    'Used by the “Custom URLs” provider.'))

        self._add_combo(
            formulario, self.tr('Default cover type'), 'tipo_caratula',
            self._cover_types(), '0')
        self._add_combo(
            formulario, self.tr('Default disc art type'), 'tipo_disc_art',
            self._disc_types(), '0')
        return pagina

    def _build_wiitdb(self):
        pagina = QWidget()
        formulario = QFormLayout(pagina)
        formulario.setContentsMargins(14, 16, 14, 14)
        formulario.setSpacing(10)

        self._add_line(
            formulario, self.tr('WIITDB download URL'), 'URL_ZIP_WIITDB',
            'https://www.gametdb.com/wiitdb.zip')
        self._add_line(
            formulario, self.tr('HTTP proxy (optional)'), 'PROXY_WIITDB', '')
        self._add_combo(
            formulario, self.tr('Main synopsis language'), 'LANG_PRINCIPAL',
            self._wiitdb_languages(), 'EN')
        self._add_combo(
            formulario, self.tr('Auxiliary synopsis language'),
            'LANG_SECUNDARIO', self._wiitdb_languages(), 'ES')
        self._add_line(
            formulario, self.tr('WIITDB account'), 'USER_WIITDB', '')
        clave = self._add_line(
            formulario, self.tr('WIITDB password'), 'PASS_WIITDB', '')
        clave.setEchoMode(QLineEdit.EchoMode.Password)

        aviso = QLabel(
            self.tr('The URL, proxy and languages above drive “Update WIITDB '
                    'from GameTDB” and local imports: the main language '
                    'provides the title and the auxiliary language is stored '
                    'too. No account is needed to download or import the '
                    'catalogue; the user and password are kept for the '
                    'legacy WiiTDB editor.'))
        aviso.setWordWrap(True)
        aviso.setObjectName('settingsHint')
        formulario.addRow('', aviso)
        return pagina

    def _build_search(self):
        pagina = QWidget()
        formulario = QFormLayout(pagina)
        formulario.setContentsMargins(14, 16, 14, 14)
        formulario.setSpacing(10)

        for etiqueta, clave, defecto in SEARCH_ENGINES:
            self._add_line(
                formulario, self.tr('%s search URL') % etiqueta, clave,
                defecto)
        aviso = QLabel(
            self.tr('Search templates take the URL-encoded game title where '
                    'the template contains %s.'))
        aviso.setWordWrap(True)
        aviso.setObjectName('settingsHint')
        formulario.addRow('', aviso)
        return pagina

    def _build_colours(self):
        pagina = QWidget()
        formulario = QFormLayout(pagina)
        formulario.setContentsMargins(14, 16, 14, 14)
        formulario.setSpacing(10)

        opciones = self._colour_choices()
        for numero in (1, 2, 3):
            self._add_combo(
                formulario, self.tr('Partition %d background') % numero,
                'COLOR_BACKGROUND%d' % numero, opciones, 'white')
            self._add_combo(
                formulario, self.tr('Partition %d text') % numero,
                'COLOR_FOREGROUND%d' % numero, opciones,
                ('black', 'darkgreen', 'darkblue')[numero - 1])
        return pagina

    def _wiitdb_languages(self):
        return tuple((codigo, self.tr(texto))
                     for codigo, texto in WIITDB_LANGUAGES)

    def _colour_choices(self):
        return tuple((codigo, self.tr(texto)) for codigo, texto in COLOURS)

    def _cover_languages(self):
        return tuple((codigo, self.tr(texto))
                     for codigo, texto in COVER_LANGUAGES)

    def _cover_types(self):
        return (
            ('0', self.tr('Normal cover')),
            ('1', self.tr('3D cover')),
            ('2', self.tr('Full cover')),
        )

    def _disc_types(self):
        return (
            ('0', self.tr('Original disc')),
            ('1', self.tr('Custom disc')),
        )

    # ---------------------------------------------------------------- helpers

    def _add_combo(self, formulario, etiqueta, clave, opciones, defecto):
        combo = QComboBox()
        for codigo, texto in opciones:
            combo.addItem(texto, codigo)
        indice = combo.findData(self._value(clave, defecto))
        combo.setCurrentIndex(indice if indice >= 0 else 0)
        formulario.addRow(etiqueta, combo)
        self._fields[clave] = ('select', combo)
        return combo

    def _add_line(self, formulario, etiqueta, clave, defecto):
        editor = QLineEdit(self._value(clave, defecto))
        formulario.addRow(etiqueta, editor)
        self._fields[clave] = ('string', editor)
        return editor

    def _add_int(self, formulario, etiqueta, clave, defecto, minimo, maximo):
        editor = QSpinBox()
        editor.setRange(minimo, maximo)
        editor.setValue(self._int_value(clave, defecto))
        formulario.addRow(etiqueta, editor)
        self._fields[clave] = ('int', editor)
        return editor

    def _add_path(self, formulario, etiqueta, clave, defecto):
        contenedor = QWidget()
        fila = QHBoxLayout(contenedor)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(6)
        editor = QLineEdit(self._value(clave, defecto))
        boton = QPushButton(self.tr('Browse…'))
        boton.clicked.connect(lambda: self._pick_folder(editor))
        fila.addWidget(editor, 1)
        fila.addWidget(boton)
        formulario.addRow(etiqueta, contenedor)
        self._fields[clave] = ('string', editor)
        return editor

    def _pick_folder(self, editor):
        carpeta = QFileDialog.getExistingDirectory(
            self, self.tr('Select folder'), editor.text().strip())
        if carpeta:
            editor.setText(carpeta)

    def _add_memo(self, formulario, etiqueta, clave, defecto, ayuda=''):
        editor = QPlainTextEdit()
        editor.setPlainText(self._value(clave, defecto))
        editor.setFixedHeight(96)
        if ayuda:
            editor.setToolTip(ayuda)
        formulario.addRow(etiqueta, editor)
        self._fields[clave] = ('memo', editor)
        return editor

    def _add_check(self, formulario, etiqueta, clave, defecto):
        casilla = QCheckBox(etiqueta)
        casilla.setChecked(
            self._value(clave, 'True' if defecto else 'False') == 'True')
        formulario.addRow('', casilla)
        self._fields[clave] = ('bool', casilla)
        return casilla

    @staticmethod
    def _value(clave, defecto):
        return repository.get_preference(clave, str(defecto))

    def _int_value(self, clave, defecto):
        try:
            return int(self._value(clave, defecto))
        except ValueError:
            return defecto

    # ---------------------------------------------------------------- persist

    def accept(self):
        combo = self._fields['APPLICATION_LANGUAGE'][1]
        self.language_changed = combo.currentData() != self._initial_language
        for clave, (tipo, widget) in self._fields.items():
            if tipo == 'bool':
                valor = 'True' if widget.isChecked() else 'False'
            elif tipo == 'int':
                valor = str(widget.value())
            elif tipo == 'select':
                valor = widget.currentData()
            elif tipo == 'memo':
                valor = widget.toPlainText().strip()
            else:
                valor = widget.text().strip()
            repository.set_preference(clave, valor, tipo)
        super().accept()
