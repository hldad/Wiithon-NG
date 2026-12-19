#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for the WIITDB download/import UI.

The worker is driven both directly (fake fetcher, no Qt thread) and through
`MainWindow` with the real background thread, so the download/import stages,
cancellation, statistics dialog, error dialog and the details refresh after an
import are exercised without network access.
'''

import threading
import time
import zipfile
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtWidgets import QFileDialog, QMessageBox  # noqa: E402

from wiithon_ng.services import repository, wiitdb_import  # noqa: E402
from wiithon_ng.ui import wiitdb_ui  # noqa: E402
from wiithon_ng.ui.main_window import MainWindow  # noqa: E402
from wiithon_ng.ui.settings_dialog import SettingsDialog  # noqa: E402
from wiithon_ng.ui.theme import apply_theme  # noqa: E402
from wiithon_ng.core.wiitdb_schema import JuegoWIITDB  # noqa: E402

pytestmark = pytest.mark.smoke

URL = 'http://example.invalid/wiitdb.zip'

PARTITIONS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 12.0, 40.0, 52.0, 'USB'),
)
GAMES = (
    repository.GameInfo('RSPE01', 'Wii Sports', 4.5, '/dev/sdb1'),
)

FULL_GAME = '''
<game name="Wii Sports">
  <id>RSPE01</id>
  <region>NTSC-U</region>
  <locale lang="EN"><title>Wii Sports</title><synopsis>Play sports.</synopsis></locale>
  <locale lang="ES"><title>Wii Sports ES</title><synopsis>Juega.</synopsis></locale>
  <developer>Nintendo</developer>
  <publisher>Nintendo</publisher>
  <date year="2006" month="11" day="19"/>
</game>
'''
PAL_GAME = '''
<game name="Wii Play">
  <id>RPLE01</id>
  <region>PAL</region>
  <locale lang="EN"><title>Wii Play</title><synopsis>Play with friends.</synopsis></locale>
</game>
'''


def catalogue_xml(games=FULL_GAME + PAL_GAME):
    count = games.count('<game ')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<datafile>\n'
        '<WiiTDB version="20240101000000" games="%d"/>\n'
        '%s\n'
        '</datafile>\n'
    ) % (count, games)


def write_zip(path, text=catalogue_xml()):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr('wiitdb.xml', text)
    return str(path)


def catalogue_count():
    with repository._session() as session:
        return session.query(JuegoWIITDB).count()


class PayloadFetcher:
    '''Write a prepared archive, fail, or block until cancelled.'''

    def __init__(self, payload=b'', error=None, wait_for_cancel=False):
        self.payload = payload
        self.error = error
        self.wait_for_cancel = wait_for_cancel
        self.calls = []
        self.started = threading.Event()

    def __call__(self, url, destination, **kwargs):
        self.calls.append((url, kwargs))
        self.started.set()
        if self.wait_for_cancel:
            cancel = kwargs.get('cancel')
            assert cancel is not None and cancel.wait(5)
            raise wiitdb_import.WiiTdbCancelled('cancelled by test')
        if self.error is not None:
            raise self.error
        with open(destination, 'wb') as handle:
            handle.write(self.payload)


def wait_until(qapp, predicate, timeout=10.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture(scope='session', autouse=True)
def _theme(qapp):
    apply_theme(qapp)
    return qapp


@pytest.fixture()
def make_window(qapp, empty_library):
    ventanas = []

    def _make(partitions=PARTITIONS, games=GAMES):
        with mock.patch.object(MainWindow, 'refresh_library'):
            ventana = MainWindow()
            ventana._on_refreshed(True, list(partitions), list(games))
        ventanas.append(ventana)
        qapp.processEvents()
        return ventana

    yield _make

    for ventana in ventanas:
        ventana._cancel_wiitdb()
        wait_until(qapp, lambda: ventana._wiitdb_thread is None, timeout=5)
        ventana.close()
        qapp.processEvents()
        ventana.deleteLater()
    qapp.processEvents()


# --------------------------------------------------------------------------
# pure helpers
# --------------------------------------------------------------------------

def test_settings_languages_drops_empty_and_duplicate_codes():
    assert wiitdb_ui.settings_languages('en', 'es') == ('EN', 'ES')
    assert wiitdb_ui.settings_languages('ZHCN', 'zhcn') == ('ZHCN',)
    assert wiitdb_ui.settings_languages('', '') is None


def test_stats_text_lists_every_counter():
    stats = wiitdb_import.ImportStats(
        total=10, added=4, updated=3, skipped=2, failed=1, version=42,
        errors=('game without <id>',))

    texto = wiitdb_ui.stats_text(stats)

    assert 'Games processed: 10' in texto
    assert 'Added: 4' in texto
    assert 'Updated: 3' in texto
    assert 'Skipped: 2' in texto
    assert 'Failed: 1' in texto
    assert 'Catalogue version: 42' in texto
    assert 'game without <id>' in texto


def test_progress_text_describes_the_import_stages():
    assert wiitdb_ui.progress_text(
        'download', 50, 200) == 'Downloading WIITDB… 25%'
    assert wiitdb_ui.progress_text(
        'retry', 1, 2) == 'Retrying download (1 of 2)…'
    assert wiitdb_ui.progress_text(
        'extract', 100, 100) == 'Extracting WIITDB… 100%'
    assert wiitdb_ui.progress_text(
        'validate', 7, 0) == 'Validating WIITDB… (7 games)'
    assert wiitdb_ui.progress_text(
        'import', 3, 9) == 'Importing games… (3/9)'
    assert wiitdb_ui.progress_text('commit', 1, 1) == 'Saving WIITDB…'


# --------------------------------------------------------------------------
# worker without a Qt thread
# --------------------------------------------------------------------------

def test_worker_update_downloads_imports_and_reports_progress(
        empty_library, tmp_path):
    write_zip(tmp_path / 'payload.zip')
    fetcher = PayloadFetcher(payload=(tmp_path / 'payload.zip').read_bytes())
    worker = wiitdb_ui.WiiTdbWorker(
        wiitdb_ui.UPDATE, url=URL, languages=('EN',),
        primary_language='EN', fetcher=fetcher,
        cancel_event=threading.Event())
    eventos = []
    resultados = []
    errores = []
    worker.progressed.connect(
        lambda stage, current, total: eventos.append((stage, current, total)))
    worker.finished.connect(resultados.append)
    worker.failed.connect(errores.append)

    worker.run()

    assert errores == []
    stats = resultados[0]
    assert (stats.total, stats.added, stats.failed) == (2, 2, 0)
    assert fetcher.calls[0][0] == URL
    assert fetcher.calls[0][1]['proxy'] is None
    etapas = [etapa for etapa, _actual, _total in eventos]
    for etapa in ('download', 'extract', 'validate', 'import', 'commit'):
        assert etapa in etapas
    assert eventos[-1] == ('commit', 1, 1)
    assert catalogue_count() == 2


def test_worker_cancel_before_download_reports_cancelled(empty_library):
    cancel = threading.Event()
    cancel.set()
    fetcher = PayloadFetcher(payload=b'unused')
    worker = wiitdb_ui.WiiTdbWorker(
        wiitdb_ui.UPDATE, url=URL, fetcher=fetcher, cancel_event=cancel)
    cancelados = []
    resultados = []
    worker.cancelled.connect(lambda: cancelados.append(True))
    worker.finished.connect(resultados.append)

    worker.run()

    assert cancelados == [True]
    assert resultados == []
    assert fetcher.calls == []
    assert catalogue_count() == 0


def test_worker_failure_reports_the_download_error(empty_library):
    fetcher = PayloadFetcher(error=OSError('offline'))
    worker = wiitdb_ui.WiiTdbWorker(
        wiitdb_ui.UPDATE, url=URL, fetcher=fetcher, retries=0,
        cancel_event=threading.Event())
    errores = []
    resultados = []
    worker.failed.connect(errores.append)
    worker.finished.connect(resultados.append)

    worker.run()

    assert resultados == []
    assert errores and 'could not download' in errores[0]


def test_worker_imports_a_local_zip(empty_library, tmp_path):
    archivo = write_zip(tmp_path / 'wiitdb.zip')
    worker = wiitdb_ui.WiiTdbWorker(
        wiitdb_ui.IMPORT, source=archivo, languages=('EN',),
        primary_language='EN', cancel_event=threading.Event())
    resultados = []
    worker.finished.connect(resultados.append)

    worker.run()

    assert resultados[0].added == 2
    assert catalogue_count() == 2


# --------------------------------------------------------------------------
# main window integration
# --------------------------------------------------------------------------

def test_window_shows_stats_and_refreshes_the_details(
        qapp, make_window, tmp_path):
    ventana = make_window()
    ventana.table.selectRow(0)
    qapp.processEvents()
    assert not ventana.detail_notice.isHidden()

    with mock.patch.object(QMessageBox, 'information') as informacion:
        assert ventana._start_wiitdb_job(
            wiitdb_ui.IMPORT, source=write_zip(tmp_path / 'wiitdb.zip'),
            languages=('EN',), primary_language='EN')
        assert wait_until(qapp, lambda: ventana._wiitdb_thread is None)

    informacion.assert_called_once()
    _parent, titulo, texto = informacion.call_args[0]
    assert titulo == 'WIITDB imported'
    assert 'Added: 2' in texto
    assert 'Failed: 0' in texto
    assert ventana.meta_values['region'].text() == 'NTSC-U'
    assert ventana.meta_values['developer'].text() == 'Nintendo'
    assert ventana.detail_notice.isHidden()
    assert ventana._wiitdb_progress is None


def test_window_failure_shows_the_error_dialog(qapp, make_window, tmp_path):
    ventana = make_window()
    missing = str(tmp_path / 'missing.zip')

    with mock.patch.object(QMessageBox, 'critical') as error, \
            mock.patch.object(QMessageBox, 'information') as informacion:
        assert ventana._start_wiitdb_job(
            wiitdb_ui.IMPORT, source=missing, languages=None,
            primary_language='EN')
        assert wait_until(qapp, lambda: ventana._wiitdb_thread is None)

    informacion.assert_not_called()
    error.assert_called_once()
    _parent, titulo, mensaje = error.call_args[0]
    assert titulo == 'WIITDB import failed'
    assert 'file does not exist' in mensaje
    assert ventana._wiitdb_progress is None


def test_window_cancel_stops_the_download(qapp, make_window):
    ventana = make_window()
    fetcher = PayloadFetcher(wait_for_cancel=True)

    with mock.patch.object(QMessageBox, 'critical') as error, \
            mock.patch.object(QMessageBox, 'information') as informacion:
        assert ventana._start_wiitdb_job(
            wiitdb_ui.UPDATE, url=URL, fetcher=fetcher,
            languages=None, primary_language='EN')
        assert wait_until(qapp, fetcher.started.is_set)
        ventana._cancel_wiitdb()
        assert wait_until(qapp, lambda: ventana._wiitdb_thread is None)

    error.assert_not_called()
    informacion.assert_not_called()
    assert 'WIITDB update cancelled' in ventana.statusBar().currentMessage()
    assert ventana._wiitdb_progress is None


def test_update_consumes_the_settings_and_filters(qapp, make_window):
    ventana = make_window()
    repository.set_preference('URL_ZIP_WIITDB', 'https://db.test/wiitdb.zip')
    repository.set_preference('LANG_PRINCIPAL', 'ZHCN')
    repository.set_preference('LANG_SECUNDARIO', 'EN')
    repository.set_preference('PROXY_WIITDB', 'http://proxy.test:3128')
    capturado = {}

    class FakeFilter:
        def __init__(self, primary, secondary, parent=None):
            capturado['languages_in_dialog'] = (primary, secondary)

        def exec(self):
            return True

        def filters(self):
            return ('ZHCN', 'EN'), ('PAL',)

        def deleteLater(self):
            pass

    ventana._start_wiitdb_job = mock.Mock(return_value=True)
    with mock.patch.object(wiitdb_ui, 'WiiTdbFilterDialog', FakeFilter):
        assert ventana.update_wiitdb_from_gametdb()

    assert capturado['languages_in_dialog'] == ('ZHCN', 'EN')
    ventana._start_wiitdb_job.assert_called_once_with(
        wiitdb_ui.UPDATE, title='Updating WIITDB…',
        url='https://db.test/wiitdb.zip', languages=('ZHCN', 'EN'),
        regions=('PAL',), primary_language='ZHCN',
        proxy='http://proxy.test:3128')


def test_local_import_uses_the_file_picker_and_settings_languages(
        qapp, make_window, tmp_path):
    ventana = make_window()
    repository.set_preference('LANG_PRINCIPAL', 'ZHCN')
    repository.set_preference('LANG_SECUNDARIO', '')
    archivo = write_zip(tmp_path / 'wiitdb.zip')

    class FakeFilter:
        def __init__(self, primary, secondary, parent=None):
            self.primary = primary
            self.secondary = secondary

        def exec(self):
            return True

        def filters(self):
            return ('ZHCN',), None

        def deleteLater(self):
            pass

    ventana._start_wiitdb_job = mock.Mock(return_value=True)
    with mock.patch.object(
            QFileDialog, 'getOpenFileName', return_value=(archivo, '')), \
            mock.patch.object(wiitdb_ui, 'WiiTdbFilterDialog', FakeFilter):
        assert ventana.import_wiitdb_file()

    ventana._start_wiitdb_job.assert_called_once_with(
        wiitdb_ui.IMPORT, title='Importing WIITDB…', source=archivo,
        languages=('ZHCN',), regions=None, primary_language='ZHCN')


def test_menu_actions_are_available(qapp, make_window):
    ventana = make_window()

    assert ventana.wiitdb_update_action.text() == 'Update WIITDB from GameTDB'
    assert ventana.wiitdb_import_action.text() == 'Import WIITDB zip/XML…'
    menus = [accion.text() for accion in ventana.menuBar().actions()]
    assert 'WiiTDB' in menus


def test_settings_dialog_stores_the_wiitdb_proxy(qapp, empty_library):
    dialogo = SettingsDialog()
    try:
        dialogo._fields['PROXY_WIITDB'][1].setText('http://proxy.test:3128')
        dialogo.accept()
    finally:
        dialogo.deleteLater()

    assert repository.get_preference('PROXY_WIITDB') \
        == 'http://proxy.test:3128'


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__]))
