#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Headless tests for the cover/artwork UI integration.

A fake fetcher feeds `CoverCache`, and `CoverService` is injected into the
window so neither the list nor the detail panel touches the network.  The
tests cover cache hits, placeholders, download/replace/delete, batch failure
and cancellation, and the settings that drive requests/cache paths.
'''

import os
import time
from unittest import mock

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtCore import QBuffer, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QAction, QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QMessageBox  # noqa: E402

from wiithon_ng.services import covers, repository  # noqa: E402
from wiithon_ng.ui import cover_ui  # noqa: E402
from wiithon_ng.ui.cover_ui import CoverService, CoverSettings  # noqa: E402
from wiithon_ng.services.covers import (  # noqa: E402
    CoverCache, CoverRequest, FetchError, HttpResponse,
)
from wiithon_ng.ui.main_window import MainWindow  # noqa: E402
from wiithon_ng.ui.models import GameTableModel  # noqa: E402
from wiithon_ng.ui.settings_dialog import SettingsDialog  # noqa: E402
from wiithon_ng.ui.theme import apply_theme  # noqa: E402

pytestmark = pytest.mark.smoke

PARTITIONS = (
    repository.PartitionInfo('/dev/sdb1', 'wbfs', 20.0, 40.0, 60.0, 'USB'),
)
GAMES = (
    repository.GameInfo('RZDE01', 'The Legend of Zelda', 4.0, '/dev/sdb1'),
    repository.GameInfo('MKWEE9', 'Mario Kart Wii', 3.8, '/dev/sdb1'),
    repository.GameInfo('SMNE01', 'New Super Mario Bros. Wii', 4.5,
                        '/dev/sdb1'),
)


def png_bytes(colour='#cc3344'):
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, 'PNG')
    return bytes(buffer.data())


PNG = png_bytes()
PNG_REPLACED = png_bytes('#2244cc')


class FakeFetcher:
    '''URL -> HttpResponse/exception; a missing entry means HTTP 404.'''

    def __init__(self, responses=None):
        self.responses = dict(responses or {})
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        response = self.responses.get(url)
        if isinstance(response, Exception):
            raise response
        if callable(response):
            return response(url)
        if response is None:
            return HttpResponse(status=404, url=url)
        return response


def ok(body=PNG):
    return HttpResponse(status=200, body=body, content_type='image/png')


def settings_for(root, **overrides):
    values = dict(
        show_thumbnails=True, cache_root=str(root), cover_kind='front',
        disc_kind='disc', cover_size=(80, 120), disc_size=(80, 80),
        language='EN', provider='gametdb')
    values.update(overrides)
    return CoverSettings(**values)


def wait_until(qapp, predicate, timeout=10.0):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


def drain(qapp, service):
    service.wait_for_idle(5000)
    qapp.processEvents()


@pytest.fixture(scope='session', autouse=True)
def _theme(qapp):
    apply_theme(qapp)
    return qapp


@pytest.fixture()
def make_window(qapp, empty_library, tmp_path):
    ventanas = []

    def _make(games=GAMES, partitions=PARTITIONS, fetcher=None, settings=None,
              cache=None):
        root = tmp_path / 'covers'
        fetcher = fetcher if fetcher is not None else FakeFetcher()
        cache = cache or CoverCache(root=str(root), fetcher=fetcher)
        service = CoverService(
            cache=cache, settings=settings or settings_for(root),
            autofetch=True)
        with mock.patch.object(MainWindow, 'refresh_library'):
            ventana = MainWindow(cover_service=service)
            ventana._on_refreshed(True, list(partitions), list(games))
        ventanas.append(ventana)
        qapp.processEvents()
        return ventana

    yield _make

    for ventana in ventanas:
        ventana._cancel_batch()
        wait_until(qapp, lambda: ventana._batch is None, timeout=5)
        ventana.close()
        qapp.processEvents()
        ventana.deleteLater()
    qapp.processEvents()


def row_of(window, idgame):
    for fila in range(window.model.rowCount()):
        if window.model.game_at(fila).idgame == idgame:
            return fila
    raise AssertionError('game %s is not in the model' % idgame)


def select_games(window, *idgames):
    from PySide6.QtCore import QItemSelectionModel
    seleccion = window.table.selectionModel()
    seleccion.clearSelection()
    for idgame in idgames:
        seleccion.select(
            window.model.index(row_of(window, idgame), 0),
            QItemSelectionModel.SelectionFlag.Select
            | QItemSelectionModel.SelectionFlag.Rows)


def cache_path(cache, idgame, kind, settings):
    return cache.cache_path(
        idgame, kind, settings.language, settings.size_for(kind),
        settings.provider)


# ---------------------------------------------------------------- thumbnails

def test_list_prefers_the_cover_cache_without_fetching(qapp, tmp_path):
    root = tmp_path / 'covers'
    fetcher = FakeFetcher()
    cache = CoverCache(root=str(root), fetcher=fetcher)
    settings = settings_for(root)
    cache.store(CoverRequest('RZDE01', 'front', 'EN', (80, 120), 'gametdb'),
                PNG)
    service = CoverService(cache=cache, settings=settings, autofetch=True)
    modelo = GameTableModel(covers=service)
    modelo.set_games([GAMES[0]])

    icono = modelo.data(modelo.index(0, 0), Qt.ItemDataRole.DecorationRole)
    assert icono is not None and not icono.isNull()
    assert fetcher.calls == []


def test_missing_thumbnail_shows_placeholder_then_loads(make_window, tmp_path):
    root = tmp_path / 'covers'
    settings = settings_for(root)
    fetcher = FakeFetcher()
    url = covers.build_url('RZDE01', 'front', 'EN', (80, 120), 'gametdb')
    fetcher.responses[url] = ok()
    window = make_window(fetcher=fetcher, settings=settings)

    indice = window.model.index(row_of(window, 'RZDE01'), 0)
    marcador = window.model.data(indice, Qt.ItemDataRole.DecorationRole)
    assert marcador is not None and not marcador.isNull()
    assert wait_until(
        _app(), lambda: window.covers.status('RZDE01', 'front') == 'cached',
        timeout=5)
    drain(_app(), window.covers)
    assert url in fetcher.calls
    assert os.path.isfile(cache_path(window.covers.cache, 'RZDE01', 'front',
                                    settings))


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance()


def test_thumbnail_switch_disables_background_requests(qapp, tmp_path):
    root = tmp_path / 'covers'
    fetcher = FakeFetcher()
    service = CoverService(
        cache=CoverCache(root=str(root), fetcher=fetcher),
        settings=settings_for(root, show_thumbnails=False),
        autofetch=True)
    modelo = GameTableModel(covers=service)
    modelo.set_games([GAMES[0]])

    icono = modelo.data(modelo.index(0, 0),
                        Qt.ItemDataRole.DecorationRole)

    assert icono is not None and not icono.isNull()
    drain(qapp, service)
    assert fetcher.calls == []


# ------------------------------------------------------------------ details

def test_detail_marks_cached_missing_and_failed(make_window, tmp_path):
    root = tmp_path / 'covers'
    settings = settings_for(root)
    fetcher = FakeFetcher()
    cache = CoverCache(root=str(root), fetcher=fetcher)
    cache.store(CoverRequest('RZDE01', 'front', 'EN', (80, 120), 'gametdb'),
                PNG)
    cache.store(CoverRequest('RZDE01', 'disc', 'EN', (80, 80), 'gametdb'),
                PNG)
    window = make_window(cache=cache, fetcher=fetcher, settings=settings)
    select_games(window, 'RZDE01')
    drain(_app(), window.covers)

    assert window.cover_status.text() == 'Cached'
    assert window.disc_status.text() == 'Cached'

    select_games(window, 'MKWEE9')
    drain(_app(), window.covers)
    assert window.cover_status.text() == 'Missing'
    assert window.disc_status.text() == 'Missing'


def test_detail_reports_a_transport_failure(make_window, tmp_path):
    root = tmp_path / 'covers'
    settings = settings_for(root)
    fetcher = FakeFetcher()
    for kind, size in (('front', (80, 120)), ('disc', (80, 80))):
        fetcher.responses[covers.build_url(
            'SMNE01', kind, 'EN', size, 'gametdb')] = FetchError('offline')
    window = make_window(fetcher=fetcher, settings=settings)
    select_games(window, 'SMNE01')
    drain(_app(), window.covers)

    assert window.cover_status.text() == 'Load failed'
    assert 'offline' in window.cover_status.toolTip()


# ----------------------------------------------------------- single artwork

def test_download_button_fetches_through_the_task_queue(make_window, tmp_path):
    root = tmp_path / 'covers'
    settings = settings_for(root)
    fetcher = FakeFetcher()
    fetcher.responses[covers.build_url(
        'RZDE01', 'front', 'EN', (80, 120), 'gametdb')] = ok()
    window = make_window(fetcher=fetcher, settings=settings)
    select_games(window, 'RZDE01')
    drain(_app(), window.covers)

    window.art_download_button.click()
    assert wait_until(_app(), lambda: window._batch is None, timeout=8)
    drain(_app(), window.covers)

    assert os.path.isfile(cache_path(window.covers.cache, 'RZDE01', 'front',
                                    settings))
    assert window.covers.status('RZDE01', 'front') == 'cached'


def test_replace_copies_a_local_image(make_window, tmp_path):
    root = tmp_path / 'covers'
    settings = settings_for(root)
    window = make_window(settings=settings)
    select_games(window, 'RZDE01')
    drain(_app(), window.covers)

    origen = tmp_path / 'local.png'
    origen.write_bytes(PNG_REPLACED)
    with mock.patch('wiithon_ng.ui.main_window.QFileDialog.getOpenFileName',
                    return_value=(str(origen), '')):
        assert window.replace_current_art() is True

    destino = cache_path(window.covers.cache, 'RZDE01', 'front', settings)
    assert os.path.isfile(destino)
    with open(destino, 'rb') as stream:
        assert stream.read() == PNG_REPLACED
    assert window.cover_status.text() == 'Cached'


def test_delete_removes_the_local_cache(make_window, tmp_path):
    root = tmp_path / 'covers'
    settings = settings_for(root)
    cache = CoverCache(root=str(root), fetcher=FakeFetcher())
    cache.store(CoverRequest('RZDE01', 'front', 'EN', (80, 120), 'gametdb'),
                PNG)
    window = make_window(cache=cache, settings=settings)
    select_games(window, 'RZDE01')
    drain(_app(), window.covers)
    assert window.cover_status.text() == 'Cached'

    with mock.patch.object(QMessageBox, 'question',
                           return_value=QMessageBox.StandardButton.Yes):
        assert window.delete_current_art() is True
    drain(_app(), window.covers)

    assert not os.path.exists(
        cache_path(window.covers.cache, 'RZDE01', 'front', settings))
    assert window.cover_status.text() == 'Missing'


# -------------------------------------------------------------------- batch

def test_batch_download_reports_partial_failures(make_window, tmp_path):
    root = tmp_path / 'covers'
    settings = settings_for(root)
    fetcher = FakeFetcher()
    for idgame in ('RZDE01', 'MKWEE9', 'SMNE01'):
        for kind, size in (('front', (80, 120)), ('disc', (80, 80))):
            url = covers.build_url(idgame, kind, 'EN', size, 'gametdb')
            if idgame == 'MKWEE9' and kind == 'front':
                fetcher.responses[url] = HttpResponse(status=404, url=url)
            elif idgame == 'SMNE01' and kind == 'front':
                fetcher.responses[url] = FetchError('boom')
            else:
                fetcher.responses[url] = ok()
    window = make_window(fetcher=fetcher, settings=settings)
    window.table.selectAll()

    with mock.patch.object(QMessageBox, 'critical') as error:
        assert window.download_selected_covers() is True
        assert wait_until(_app(), lambda: window._batch is None, timeout=10)
        drain(_app(), window.covers)

    error.assert_called_once()
    assert 'MKWEE9' in error.call_args[0][2]
    assert 'SMNE01' in error.call_args[0][2]
    assert '4 succeeded' in window.statusBar().currentMessage()
    assert '2 failed' in window.statusBar().currentMessage()
    assert os.path.isfile(cache_path(window.covers.cache, 'RZDE01', 'front',
                                    settings))
    assert window.covers.status('MKWEE9', 'front') == 'missing'
    assert window.covers.status('SMNE01', 'front') == 'failed'


def test_batch_cancel_stops_the_remaining_downloads(make_window, tmp_path):
    root = tmp_path / 'covers'
    settings = settings_for(root)

    def slow(url):
        time.sleep(0.2)
        return ok()

    fetcher = FakeFetcher({covers.build_url(
        idgame, kind, 'EN', size, 'gametdb'): slow
        for idgame in ('RZDE01', 'MKWEE9', 'SMNE01')
        for kind, size in (('front', (80, 120)), ('disc', (80, 80)))})
    window = make_window(fetcher=fetcher, settings=settings)
    window.table.selectAll()

    assert window.download_selected_covers() is True
    window._cancel_batch()
    assert wait_until(_app(), lambda: window._batch is None, timeout=10)
    drain(_app(), window.covers)

    assert 'cancelled' in window.statusBar().currentMessage()
    assert '6 cancelled' in window.statusBar().currentMessage()


# ----------------------------------------------------------------- settings

def test_settings_drive_provider_language_size_kind_and_cache(
        empty_library, tmp_path):
    cache_root = tmp_path / 'custom-cache'
    repository.set_preference('WIDTH_COVERS', '320', 'int')
    repository.set_preference('HEIGHT_COVERS', '480', 'int')
    repository.set_preference('WIDTH_DISCS', '200', 'int')
    repository.set_preference('HEIGHT_DISCS', '200', 'int')
    repository.set_preference('COVER_PROVIDER', 'wiiboxart', 'select')
    repository.set_preference('IDIOMA_CARATULAS', 'FR', 'select')
    repository.set_preference('tipo_caratula', '1', 'select')
    repository.set_preference('tipo_disc_art', '1', 'select')
    repository.set_preference('mostrar_caratulas', 'False', 'bool')
    repository.set_preference('ruta_cache_caratulas', str(cache_root), 'string')

    settings = cover_ui.load_cover_settings(repository)

    assert settings.show_thumbnails is False
    assert settings.cache_root == str(cache_root)
    assert settings.cover_kind == '3d'
    assert settings.disc_kind == 'disc_custom'
    assert settings.cover_size == (320, 480)
    assert settings.disc_size == (200, 200)
    assert settings.language == 'FR'
    assert settings.provider == 'wiiboxart'
    assert covers.build_url('RZDE01', '3d', 'FR', (320, 480),
                            settings.provider).startswith(
        'http://www.wiiboxart.com/')


def test_settings_dialog_persists_the_cover_fields(qapp, empty_library,
                                                   tmp_path):
    dialogo = SettingsDialog()
    try:
        def campo(clave):
            return dialogo._fields[clave][1]

        campo('mostrar_caratulas').setChecked(False)
        campo('COVER_PROVIDER').setCurrentIndex(
            campo('COVER_PROVIDER').findData('wiiboxart'))
        campo('IDIOMA_CARATULAS').setCurrentIndex(
            campo('IDIOMA_CARATULAS').findData('FR'))
        campo('WIDTH_COVERS').setValue(300)
        campo('HEIGHT_COVERS').setValue(420)
        campo('tipo_caratula').setCurrentIndex(
            campo('tipo_caratula').findData('2'))
        campo('tipo_disc_art').setCurrentIndex(
            campo('tipo_disc_art').findData('1'))
        campo('ruta_cache_caratulas').setText(str(tmp_path / 'covers-cache'))
        dialogo.accept()
    finally:
        dialogo.deleteLater()

    settings = cover_ui.load_cover_settings(repository)
    assert settings.show_thumbnails is False
    assert settings.provider == 'wiiboxart'
    assert settings.language == 'FR'
    assert settings.cover_size == (300, 420)
    assert settings.cover_kind == 'back'
    assert settings.disc_kind == 'disc_custom'
    assert settings.cache_root == str(tmp_path / 'covers-cache')


def test_custom_provider_urls_are_consumed(empty_library, tmp_path):
    repository.set_preference('COVER_PROVIDER', 'custom', 'select')
    repository.set_preference(
        'PROVIDER_COVERS',
        'https://mirror.test/cover/{language}/%s.png\n'
        'https://mirror.test/cover3D/{language}/%s.png\n'
        'https://mirror.test/coverfull/{language}/%s.png', 'memo')
    repository.set_preference(
        'PROVIDER_DISCS',
        'https://mirror.test/disc/{language}/%s.png\n'
        'https://mirror.test/disccustom/{language}/%s.png', 'memo')
    repository.set_preference('IDIOMA_CARATULAS', 'ES', 'select')

    settings = cover_ui.load_cover_settings(repository)

    assert covers.build_url('RZDE01', 'front', settings.language,
                            settings.cover_size, settings.provider) \
        == 'https://mirror.test/cover/ES/RZDE01.png'
    assert covers.build_url('RZDE01', 'disc_custom', settings.language,
                            settings.disc_size, settings.provider) \
        == 'https://mirror.test/disccustom/ES/RZDE01.png'


# ------------------------------------------------------------- context menu

def test_context_menu_offers_download_and_delete(make_window, tmp_path):
    root = tmp_path / 'covers'
    settings = settings_for(root)
    cache = CoverCache(root=str(root), fetcher=FakeFetcher())
    cache.store(CoverRequest('RZDE01', 'front', 'EN', (80, 120), 'gametdb'),
                PNG)
    window = make_window(cache=cache, settings=settings)
    juego = window.model.game_at(row_of(window, 'RZDE01'))
    menu = window._build_context_menu(juego)

    descargar = menu.findChild(QAction, 'contextDownloadCovers')
    borrar = menu.findChild(QAction, 'contextDeleteCover')
    assert descargar is not None
    assert borrar is not None

    with mock.patch.object(window, '_start_cover_batch',
                           return_value=True) as lote:
        descargar.trigger()
    assert lote.called

    borrar.trigger()
    assert window.covers.cached_path('RZDE01', 'front') == ''
