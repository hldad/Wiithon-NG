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
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
    QLineEdit, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from qt_app import repository

LANGUAGES = (
    ('en', 'English'),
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

INITIAL_ORDER = (
    ('F', 'By date'),
    ('N', 'By name'),
)


class SettingsDialog(QDialog):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Settings')
        self.setModal(True)
        self.setMinimumWidth(560)

        self._fields = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(12)

        pestañas = QTabWidget()
        pestañas.addTab(self._build_general(), 'General')
        pestañas.addTab(self._build_paths(), 'Paths')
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

        self._add_combo(
            formulario, 'Language', 'APPLICATION_LANGUAGE',
            LANGUAGES, 'en')

        hilos = QSpinBox()
        hilos.setRange(1, 64)
        hilos.setValue(self._int_value('NUM_HILOS', 16))
        formulario.addRow('Background threads', hilos)
        self._fields['NUM_HILOS'] = ('int', hilos)

        self._add_combo(
            formulario, 'Initial order', 'ORDEN_INICIAL',
            INITIAL_ORDER, 'F')

        self._add_line(
            formulario, 'Open folders command', 'COMANDO_ABRIR_CARPETA',
            'xdg-open')
        self._add_line(
            formulario, 'Open web command', 'COMANDO_ABRIR_WEB',
            'xdg-open')

        self._add_check(
            formulario, 'Warn when no WBFS partition is found',
            'ADVERTENCIA_NO_WBFS', True)
        self._add_check(
            formulario, 'Warn when a game has no WIITDB information',
            'ADVERTENCIA_ACTUALIZAR_WIITDB', True)
        self._add_check(
            formulario, 'Start maximized', 'init_minimize', False)

        aviso = QLabel(
            'Language changes apply to translated text once i18n lands; '
            'the value is stored for the GTK front-end too.')
        aviso.setWordWrap(True)
        aviso.setObjectName('settingsHint')
        formulario.addRow('', aviso)
        return pagina

    def _build_paths(self):
        pagina = QWidget()
        formulario = QFormLayout(pagina)
        formulario.setContentsMargins(14, 16, 14, 14)
        formulario.setSpacing(10)

        self._add_line(
            formulario, 'Add games from', 'ruta_anadir', os.getcwd())
        self._add_line(
            formulario, 'Extract ISO to', 'ruta_extraer_iso', os.getcwd())
        self._add_line(
            formulario, 'Extract RAR to', 'ruta_extraer_rar', '/tmp')
        self._add_line(
            formulario, 'Copy covers to', 'ruta_copiar_caratulas',
            os.getcwd())
        self._add_line(
            formulario, 'Copy disc art to', 'ruta_copiar_discos',
            os.getcwd())
        return pagina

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
        for clave, (tipo, widget) in self._fields.items():
            if tipo == 'bool':
                valor = 'True' if widget.isChecked() else 'False'
            elif tipo == 'int':
                valor = str(widget.value())
            elif tipo == 'select':
                valor = widget.currentData()
            else:
                valor = widget.text().strip()
            repository.set_preference(clave, valor, tipo)
        super().accept()
