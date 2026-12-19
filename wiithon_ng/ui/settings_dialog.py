#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Settings dialog for the PySide6 front-end.

It mirrors the most used entries of the legacy `legacy/preferencias.py` and
stores everything in the shared SQLite `preferencias` table (through
`wiithon_ng.services.repository`), so both front-ends read the same values.  No GTK
modules are imported here.
'''

import os

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox,
    QTabWidget, QVBoxLayout, QWidget,
)

from wiithon_ng.services import repository
from wiithon_ng.ui.cover_ui import DEFAULT_COVER_CACHE
from wiithon_ng.ui.i18n import SYSTEM_LANGUAGE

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

# Cover providers understood by `wiithon_ng.services.covers`; "custom" reuses the URL lists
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
    'http://art.gametdb.com/wii/%s/%s/%%s.png' % (kind, idioma)
    for kind in ('cover', 'cover3D', 'coverfull')
    for idioma in ('ES', 'EN', 'US'))
DEFAULT_DISC_PROVIDERS = '\n'.join(
    'http://art.gametdb.com/wii/%s/%s/%%s.png' % (kind, idioma)
    for kind in ('disc', 'disccustom')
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
    '''Tabbed editor for the preferences shared with the GTK front-end.'''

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

        tabs = QTabWidget()
        tabs.addTab(self._build_general(), self.tr('General'))
        tabs.addTab(self._build_paths(), self.tr('Paths'))
        tabs.addTab(self._build_covers(), self.tr('Covers'))
        tabs.addTab(self._build_wiitdb(), self.tr('WiiTDB'))
        tabs.addTab(self._build_search(), self.tr('Search'))
        tabs.addTab(self._build_colours(), self.tr('Colors'))
        layout.addWidget(tabs)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ------------------------------------------------------------------ pages

    def _build_general(self):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(14, 16, 14, 14)
        form.setSpacing(10)

        choices = [(SYSTEM_LANGUAGE, self.tr('Follow system'))]
        choices.extend(LANGUAGES)
        combo = self._add_combo(
            form, self.tr('Language'), 'APPLICATION_LANGUAGE',
            choices, 'en')
        self._initial_language = combo.currentData()

        threads = QSpinBox()
        threads.setRange(1, 64)
        threads.setValue(self._int_value('NUM_HILOS', 16))
        form.addRow(self.tr('Background threads'), threads)
        self._fields['NUM_HILOS'] = ('int', threads)

        self._add_combo(
            form, self.tr('Initial order'), 'ORDEN_INICIAL',
            self._initial_orders(), 'F')

        self._add_line(
            form, self.tr('Open folders command'),
            'COMANDO_ABRIR_CARPETA', 'xdg-open')
        self._add_line(
            form, self.tr('Open web command'), 'COMANDO_ABRIR_WEB',
            'xdg-open')

        self._add_check(
            form, self.tr('Warn when no WBFS partition is found'),
            'ADVERTENCIA_NO_WBFS', True)
        self._add_check(
            form, self.tr('Warn when a game has no WIITDB information'),
            'ADVERTENCIA_ACTUALIZAR_WIITDB', True)
        self._add_check(
            form, self.tr('Start maximized'), 'init_minimize', False)

        self._add_check(
            form,
            self.tr('Replace extracted ISO images without asking'),
            'rar_overwrite_iso', True)
        self._add_check(
            form, self.tr('Ask before deleting the .iso after an add'),
            'rar_preguntar_borrar_iso', True)
        self._add_check(
            form, self.tr('Ask before deleting the .rar after an add'),
            'rar_preguntar_borrar_rar', False)
        self._add_check(
            form, self.tr('Propose a WIITDB title after adding a game'),
            'proponer_nombre', True)

        notice = QLabel(
            self.tr('Language changes take effect after Wiithon-NG restarts. '
                    'This interface ships English and Simplified Chinese '
                    'translations.'))
        notice.setWordWrap(True)
        notice.setObjectName('settingsHint')
        form.addRow('', notice)
        return page

    def _initial_orders(self):
        '''Translated choices for the initial sort order (explicit tr calls).'''
        return (
            ('F', self.tr('By date')),
            ('N', self.tr('By name')),
        )

    def _build_paths(self):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(14, 16, 14, 14)
        form.setSpacing(10)

        self._add_line(
            form, self.tr('Add games from'), 'ruta_anadir', os.getcwd())
        self._add_line(
            form, self.tr('Extract ISO to'), 'ruta_extraer_iso',
            os.getcwd())
        self._add_line(
            form, self.tr('Extract RAR to'), 'ruta_extraer_rar', '/tmp')
        self._add_line(
            form, self.tr('Copy covers to'), 'ruta_copiar_caratulas',
            os.getcwd())
        self._add_line(
            form, self.tr('Copy disc art to'), 'ruta_copiar_discos',
            os.getcwd())
        self._add_combo(
            form, self.tr('WBFS extraction format'),
            'FORMATO_WBFS_SALIDA', WBFS_OUTPUT_FORMATS, '-l f1')
        return page

    def _build_covers(self):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(14, 16, 14, 14)
        form.setSpacing(10)

        self._add_check(
            form, self.tr('Show cover thumbnails'),
            'mostrar_caratulas', True)
        self._add_combo(
            form, self.tr('Cover provider'), 'COVER_PROVIDER',
            COVER_PROVIDERS, 'gametdb')
        self._add_combo(
            form, self.tr('Cover language'), 'IDIOMA_CARATULAS',
            self._cover_languages(), 'EN')

        self._add_int(
            form, self.tr('Cover width'), 'WIDTH_COVERS', 160,
            16, 1024)
        self._add_int(
            form, self.tr('Cover height'), 'HEIGHT_COVERS', 224,
            16, 1024)
        self._add_int(
            form, self.tr('Disc art width'), 'WIDTH_DISCS', 160,
            16, 1024)
        self._add_int(
            form, self.tr('Disc art height'), 'HEIGHT_DISCS', 160,
            16, 1024)

        self._add_path(
            form, self.tr('Cover cache folder'),
            'ruta_cache_caratulas', DEFAULT_COVER_CACHE)

        self._add_memo(
            form, self.tr('Cover providers'), 'PROVIDER_COVERS',
            DEFAULT_COVER_PROVIDERS,
            self.tr('One URL per line; %s is replaced by the IDGAME. '
                    'Used by the “Custom URLs” provider.'))
        self._add_memo(
            form, self.tr('Disc art providers'), 'PROVIDER_DISCS',
            DEFAULT_DISC_PROVIDERS,
            self.tr('One URL per line; %s is replaced by the IDGAME. '
                    'Used by the “Custom URLs” provider.'))

        self._add_combo(
            form, self.tr('Default cover type'), 'tipo_caratula',
            self._cover_types(), '0')
        self._add_combo(
            form, self.tr('Default disc art type'), 'tipo_disc_art',
            self._disc_types(), '0')
        return page

    def _build_wiitdb(self):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(14, 16, 14, 14)
        form.setSpacing(10)

        self._add_line(
            form, self.tr('WIITDB download URL'), 'URL_ZIP_WIITDB',
            'https://www.gametdb.com/wiitdb.zip')
        self._add_line(
            form, self.tr('HTTP proxy (optional)'), 'PROXY_WIITDB', '')
        self._add_combo(
            form, self.tr('Main synopsis language'), 'LANG_PRINCIPAL',
            self._wiitdb_languages(), 'EN')
        self._add_combo(
            form, self.tr('Auxiliary synopsis language'),
            'LANG_SECUNDARIO', self._wiitdb_languages(), 'ES')
        self._add_line(
            form, self.tr('WIITDB account'), 'USER_WIITDB', '')
        key = self._add_line(
            form, self.tr('WIITDB password'), 'PASS_WIITDB', '')
        key.setEchoMode(QLineEdit.EchoMode.Password)

        notice = QLabel(
            self.tr('The URL, proxy and languages above drive “Update WIITDB '
                    'from GameTDB” and local imports: the main language '
                    'provides the title and the auxiliary language is stored '
                    'too. No account is needed to download or import the '
                    'catalogue; the user and password are kept for the '
                    'legacy WiiTDB editor.'))
        notice.setWordWrap(True)
        notice.setObjectName('settingsHint')
        form.addRow('', notice)
        return page

    def _build_search(self):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(14, 16, 14, 14)
        form.setSpacing(10)

        for label, key, default in SEARCH_ENGINES:
            self._add_line(
                form, self.tr('%s search URL') % label, key,
                default)
        notice = QLabel(
            self.tr('Search templates take the URL-encoded game title where '
                    'the template contains %s.'))
        notice.setWordWrap(True)
        notice.setObjectName('settingsHint')
        form.addRow('', notice)
        return page

    def _build_colours(self):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(14, 16, 14, 14)
        form.setSpacing(10)

        choices = self._colour_choices()
        for number in (1, 2, 3):
            self._add_combo(
                form, self.tr('Partition %d background') % number,
                'COLOR_BACKGROUND%d' % number, choices, 'white')
            self._add_combo(
                form, self.tr('Partition %d text') % number,
                'COLOR_FOREGROUND%d' % number, choices,
                ('black', 'darkgreen', 'darkblue')[number - 1])
        return page

    def _translated_choices(self, options):
        '''Translate the display text of every ``(value, label)`` pair.'''
        return tuple((value, self.tr(label)) for value, label in options)

    def _wiitdb_languages(self):
        return self._translated_choices(WIITDB_LANGUAGES)

    def _colour_choices(self):
        return self._translated_choices(COLOURS)

    def _cover_languages(self):
        return self._translated_choices(COVER_LANGUAGES)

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

    def _add_combo(self, form, label, key, choices, default):
        combo = QComboBox()
        for code, text in choices:
            combo.addItem(text, code)
        index = combo.findData(self._value(key, default))
        combo.setCurrentIndex(index if index >= 0 else 0)
        form.addRow(label, combo)
        self._fields[key] = ('select', combo)
        return combo

    def _add_line(self, form, label, key, default):
        editor = QLineEdit(self._value(key, default))
        form.addRow(label, editor)
        self._fields[key] = ('string', editor)
        return editor

    def _add_int(self, form, label, key, default, minimum, maximum):
        editor = QSpinBox()
        editor.setRange(minimum, maximum)
        editor.setValue(self._int_value(key, default))
        form.addRow(label, editor)
        self._fields[key] = ('int', editor)
        return editor

    def _add_path(self, form, label, key, default):
        container = QWidget()
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        editor = QLineEdit(self._value(key, default))
        button = QPushButton(self.tr('Browse…'))
        button.clicked.connect(lambda: self._pick_folder(editor))
        row.addWidget(editor, 1)
        row.addWidget(button)
        form.addRow(label, container)
        self._fields[key] = ('string', editor)
        return editor

    def _pick_folder(self, editor):
        folder = QFileDialog.getExistingDirectory(
            self, self.tr('Select folder'), editor.text().strip())
        if folder:
            editor.setText(folder)

    def _add_memo(self, form, label, key, default, help_text=''):
        editor = QPlainTextEdit()
        editor.setPlainText(self._value(key, default))
        editor.setFixedHeight(96)
        if help_text:
            editor.setToolTip(help_text)
        form.addRow(label, editor)
        self._fields[key] = ('memo', editor)
        return editor

    def _add_check(self, form, label, key, default):
        checkbox = QCheckBox(label)
        checkbox.setChecked(
            self._value(key, 'True' if default else 'False') == 'True')
        form.addRow('', checkbox)
        self._fields[key] = ('bool', checkbox)
        return checkbox

    @staticmethod
    def _value(key, default):
        return repository.get_preference(key, str(default))

    def _int_value(self, key, default):
        try:
            return int(self._value(key, default))
        except ValueError:
            return default

    # ---------------------------------------------------------------- persist

    def accept(self):
        combo = self._fields['APPLICATION_LANGUAGE'][1]
        self.language_changed = combo.currentData() != self._initial_language
        for key, (kind, widget) in self._fields.items():
            if kind == 'bool':
                value = 'True' if widget.isChecked() else 'False'
            elif kind == 'int':
                value = str(widget.value())
            elif kind == 'select':
                value = widget.currentData()
            elif kind == 'memo':
                value = widget.toPlainText().strip()
            else:
                value = widget.text().strip()
            repository.set_preference(key, value, kind)
        super().accept()
