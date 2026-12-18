#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Qt bridge for the WIITDB catalogue download/import.

`qt_app.wiitdb_import` is toolkit-free and blocking, so this module keeps the
two pieces the window needs: a `QObject` worker that runs one download or local
import away from the GUI thread and re-emits its progress as Qt signals, and a
small filter dialog that turns the stored main/auxiliary languages into the
language subset handed to the importer.  Nothing here imports GTK.
'''

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QVBoxLayout,
)

from qt_app import wiitdb_import

UPDATE = 'update'
IMPORT = 'import'

# Preferences consumed by the two actions; they are the same rows the legacy
# GTK front-end edits.
URL_PREF = 'URL_ZIP_WIITDB'
PRIMARY_PREF = 'LANG_PRINCIPAL'
SECONDARY_PREF = 'LANG_SECUNDARIO'
PROXY_PREF = 'PROXY_WIITDB'
DEFAULT_PRIMARY = 'EN'

# Region codes used by the WIITDB catalogue for the optional filter.
REGIONS = ('NTSC-U', 'PAL', 'NTSC-J', 'NTSC-K')


def settings_languages(primary, secondary):
    '''Turn the two stored language codes into one importer language tuple.

    Empty and repeated codes are dropped; when neither is set the importer
    stores every language (``None``).
    '''
    codigos = []
    for codigo in (primary, secondary):
        codigo = (codigo or '').strip().upper()
        if codigo and codigo not in codigos:
            codigos.append(codigo)
    return tuple(codigos) or None


def stats_text(stats):
    '''Human readable summary of one finished import (no Qt widgets needed).'''
    lineas = [
        QCoreApplication.translate('WiiTdb', 'Games processed: %d')
        % stats.total,
        QCoreApplication.translate('WiiTdb', 'Added: %d') % stats.added,
        QCoreApplication.translate('WiiTdb', 'Updated: %d') % stats.updated,
        QCoreApplication.translate('WiiTdb', 'Skipped: %d') % stats.skipped,
        QCoreApplication.translate('WiiTdb', 'Failed: %d') % stats.failed,
    ]
    if getattr(stats, 'version', 0):
        lineas.append(
            QCoreApplication.translate('WiiTdb', 'Catalogue version: %d')
            % stats.version)
    errores = list(getattr(stats, 'errors', ()) or ())
    if errores:
        lineas.append('')
        lineas.extend(errores[:3])
        if len(errores) > 3:
            lineas.append(
                QCoreApplication.translate('WiiTdb', '… and %d more')
                % (len(errores) - 3))
    return '\n'.join(lineas)


def progress_text(stage, current, total):
    '''Label for one ``(stage, current, total)`` progress event.'''
    if stage == 'download':
        if total > 0:
            return QCoreApplication.translate(
                'WiiTdb', 'Downloading WIITDB… %d%%') \
                % int(current * 100 / total)
        return QCoreApplication.translate('WiiTdb', 'Downloading WIITDB…')
    if stage == 'retry':
        return QCoreApplication.translate(
            'WiiTdb', 'Retrying download (%d of %d)…') % (current, total)
    if stage == 'extract':
        if total > 0:
            return QCoreApplication.translate(
                'WiiTdb', 'Extracting WIITDB… %d%%') \
                % int(current * 100 / total)
        return QCoreApplication.translate('WiiTdb', 'Extracting WIITDB…')
    if stage == 'validate':
        if current:
            return QCoreApplication.translate(
                'WiiTdb', 'Validating WIITDB… (%d games)') % current
        return QCoreApplication.translate('WiiTdb', 'Validating WIITDB…')
    if stage == 'import':
        if total:
            return QCoreApplication.translate(
                'WiiTdb', 'Importing games… (%d/%d)') % (current, total)
        return QCoreApplication.translate('WiiTdb', 'Importing games…')
    if stage == 'commit':
        return QCoreApplication.translate('WiiTdb', 'Saving WIITDB…')
    return QCoreApplication.translate('WiiTdb', 'Working…')


class WiiTdbWorker(QObject):
    '''Run one download/import call off the GUI thread.

    The importer receives the window's cancel event and an ``on_progress``
    callback that only emits a signal, so the parsed stage counters cross to
    the GUI thread safely.  A cancellation is reported separately from a real
    error, and any other exception is reported as text for the error dialog.
    '''

    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    progressed = Signal(str, int, int)

    def __init__(self, mode, *, url='', source='', languages=None,
                 regions=None, primary_language=None, proxy=None,
                 fetcher=None, retries=None, retry_delay=None, api=None,
                 cancel_event=None):
        super().__init__()
        self._mode = mode
        self._url = url
        self._source = source
        self._languages = languages
        self._regions = regions
        self._primary_language = primary_language
        self._proxy = proxy
        self._fetcher = fetcher
        self._retries = retries
        self._retry_delay = retry_delay
        self._api = api
        self._cancel_event = cancel_event

    def run(self):
        api = self._api or wiitdb_import
        opciones = {
            'languages': self._languages,
            'regions': self._regions,
            'primary_language': self._primary_language,
            'cancel': self._cancel_event,
            'on_progress': self._emit_progress,
        }
        try:
            if self._mode == UPDATE:
                descarga = {}
                if self._fetcher is not None:
                    descarga['fetcher'] = self._fetcher
                if self._retries is not None:
                    descarga['retries'] = self._retries
                if self._retry_delay is not None:
                    descarga['retry_delay'] = self._retry_delay
                stats = api.update_wiitdb(
                    self._url, proxy=self._proxy, **descarga, **opciones)
            elif self._mode == IMPORT:
                stats = api.import_wiitdb(self._source, **opciones)
            else:
                raise ValueError('unknown WIITDB action: %r' % (self._mode,))
        except wiitdb_import.WiiTdbCancelled:
            self.cancelled.emit()
        except Exception as error:  # noqa: BLE001 - report every failure to the UI
            self.failed.emit(str(error) or error.__class__.__name__)
        else:
            self.finished.emit(stats)

    def _emit_progress(self, stage, current, total):
        self.progressed.emit(str(stage), int(current), int(total))


class WiiTdbFilterDialog(QDialog):
    '''Choose the language subset and the optional region filter.

    The default keeps the behaviour of the settings page: the main and
    auxiliary languages are stored, and the main one drives the title.
    '''

    def __init__(self, primary, secondary, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr('WIITDB filters'))
        self.setModal(True)
        self.setMinimumWidth(420)

        self._settings_languages = settings_languages(primary, secondary)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 12)
        layout.setSpacing(10)

        formulario = QFormLayout()
        formulario.setSpacing(10)

        self.languages = QComboBox()
        self.languages.addItem(
            self.tr('Use the languages from Settings'), 'settings')
        self.languages.addItem(
            self.tr('Store every language in the file'), 'all')
        formulario.addRow(self.tr('Descriptions'), self.languages)

        self.regions = QComboBox()
        self.regions.addItem(self.tr('All regions'), '')
        for codigo in REGIONS:
            self.regions.addItem(codigo, codigo)
        formulario.addRow(self.tr('Regions'), self.regions)
        layout.addLayout(formulario)

        aviso = QLabel(
            self.tr('Titles use the main language from Settings (%s); the '
                    'auxiliary language (%s) is stored as a second '
                    'description.')
            % (primary or '—', secondary or '—'))
        aviso.setWordWrap(True)
        aviso.setObjectName('settingsHint')
        layout.addWidget(aviso)

        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        layout.addWidget(botones)

    def filters(self):
        '''Return ``(languages, regions)`` for the import call.

        ``languages`` is ``None`` when every language in the file is stored;
        ``regions`` is ``None`` for "all regions".
        '''
        if self.languages.currentData() == 'settings':
            languages = self._settings_languages
        else:
            languages = None
        region = self.regions.currentData() or ''
        return languages, ((region,) if region else None)
