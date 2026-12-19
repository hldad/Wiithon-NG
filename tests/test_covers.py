#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Cover cache, URL builder and HTTP fetcher tests (no network, no Qt).'''

import os
import time
import urllib.error
import urllib.request

import pytest

from wiithon_ng.services import covers
from wiithon_ng.services.covers import (
    CoverCache, CoverRequest, FetchError, HttpResponse, STATUS_CACHED,
    STATUS_DOWNLOADED, STATUS_ERROR, STATUS_NOT_FOUND, UrllibFetcher,
    build_url,
)

PNG = b'\x89PNG\r\n\x1a\n' + b'fake-png-payload'
PNG_UPDATED = b'\x89PNG\r\n\x1a\n' + b'updated-png-payload'
JPEG = b'\xff\xd8\xff\xe0' + b'fake-jpeg-payload'
HTML = b'<html><body>not an image</body></html>'


def ok(body=PNG, content_type='image/png'):
    return HttpResponse(status=200, body=body, content_type=content_type)


class FakeFetcher:
    '''Injectable fetcher: maps URL -> HttpResponse, exception or nothing.'''

    def __init__(self, responses=None):
        self.responses = dict(responses or {})
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        response = self.responses.get(url)
        if isinstance(response, Exception):
            raise response
        if response is None:
            raise AssertionError('unexpected URL requested: %s' % url)
        return response


@pytest.fixture()
def cache(tmp_path):
    return CoverCache(root=str(tmp_path / 'covers'), fetcher=FakeFetcher())


# --------------------------------------------------------------- URL builder

def test_build_url_front_defaults():
    assert build_url('rzde01') == \
        'https://art.gametdb.com/wii/cover/EN/RZDE01.png'


def test_build_url_back_uses_full_wrap_cover():
    # GameTDB has no back-only asset; `back` maps to the full-wrap cover.
    assert build_url('RZDE01', 'back', language='es') == \
        'https://art.gametdb.com/wii/coverfull/ES/RZDE01.png'


def test_build_url_disc_and_other_language():
    assert build_url('RZDE01', 'disc', language='other') == \
        'https://art.gametdb.com/wii/disc/other/RZDE01.png'


def test_build_url_wiiboxart_embeds_size_and_short_id():
    assert build_url('RZDE01', 'disc', size=(160, 160),
                     provider='wiiboxart') == \
        'http://www.wiiboxart.com/diskart/160/160/RZD.png'


def test_build_url_accepts_a_custom_provider_mapping():
    templates = {
        'name': 'mirror',
        'front': 'https://mirror.test/{language}/{idgame}.png',
        'back': 'https://mirror.test/{language}/{idgame}-back.png',
        'disc': 'https://mirror.test/{language}/{idgame}-disc.png',
    }
    assert build_url('RZDE01', provider=templates) == \
        'https://mirror.test/EN/RZDE01.png'


@pytest.mark.parametrize('kwargs', [
    {'idgame': 'BAD'},
    {'idgame': 'RZDE01', 'kind': 'side'},
    {'idgame': 'RZDE01', 'provider': 'nope'},
    {'idgame': 'RZDE01', 'language': '!!'},
    {'idgame': 'RZDE01', 'size': 'huge'},
    {'idgame': 'RZDE01', 'size': (0, 10)},
])
def test_build_url_rejects_invalid_input(kwargs):
    with pytest.raises(ValueError):
        build_url(**kwargs)


# ------------------------------------------------------------------- caching

def test_cache_hit_returns_path_without_fetching(tmp_path):
    fetcher = FakeFetcher()
    cache = CoverCache(root=str(tmp_path), fetcher=fetcher)
    path = cache.cache_path('RZDE01', 'front', 'EN')
    os.makedirs(os.path.dirname(path))
    with open(path, 'wb') as stream:
        stream.write(PNG)

    result = cache.fetch('rzde01')

    assert result.status == STATUS_CACHED
    assert result.ok
    assert result.path == path
    assert fetcher.calls == []


def test_miss_downloads_png_atomically(cache, tmp_path):
    url = build_url('RZDE01')
    cache.fetcher.responses[url] = ok()
    result = cache.fetch(CoverRequest('RZDE01'))

    expected = os.path.join(tmp_path, 'covers', 'RZDE01',
                            'front-EN-normal-gametdb.png')
    assert result.status == STATUS_DOWNLOADED
    assert result.path == expected
    assert result.url == url
    assert result.http_status == 200
    with open(expected, 'rb') as stream:
        assert stream.read() == PNG
    # Atomic write leaves no partial/temporary files behind.
    assert [name for name in os.listdir(os.path.dirname(expected))
            if name.startswith('.cover-')] == []


def test_jpeg_is_validated_and_stored_with_jpg_extension(cache):
    url = build_url('RZDE01')
    cache.fetcher.responses[url] = ok(JPEG, 'image/jpeg')
    result = cache.fetch('RZDE01')

    assert result.status == STATUS_DOWNLOADED
    assert result.path.endswith('.jpg')
    assert covers.detect_image_format(JPEG) == 'jpeg'
    assert cache.cached_path('RZDE01') == result.path


def test_corrupt_cached_file_is_replaced(cache):
    path = cache.cache_path('RZDE01')
    os.makedirs(os.path.dirname(path))
    with open(path, 'wb') as stream:
        stream.write(HTML)

    cache.fetcher.responses[build_url('RZDE01')] = ok()
    result = cache.fetch('RZDE01')

    assert result.status == STATUS_DOWNLOADED
    assert result.path == path
    with open(path, 'rb') as stream:
        assert stream.read() == PNG


def test_404_is_reported_without_writing(cache, tmp_path):
    url = build_url('RZDE01')
    cache.fetcher.responses[url] = HttpResponse(status=404, url=url)

    result = cache.fetch('RZDE01')

    assert result.status == STATUS_NOT_FOUND
    assert result.http_status == 404
    assert not result.ok
    assert result.path == ''
    assert not os.path.isdir(os.path.join(str(tmp_path), 'covers', 'RZDE01'))


def test_bad_image_body_is_rejected(cache, tmp_path):
    url = build_url('RZDE01')
    cache.fetcher.responses[url] = ok(HTML, 'image/png')

    result = cache.fetch('RZDE01')

    assert result.status == STATUS_ERROR
    assert 'PNG or JPEG' in result.error
    assert result.path == ''
    assert not os.path.isdir(os.path.join(str(tmp_path), 'covers', 'RZDE01'))


def test_batch_returns_one_result_per_item_in_order(cache):
    cache.fetcher.responses[build_url('RZDE02')] = ok()
    cache.fetcher.responses[build_url('RZDE03')] = HttpResponse(status=404)
    cache.fetcher.responses[build_url('RZDE04')] = ok(HTML, 'text/html')

    cached_path = cache.cache_path('RZDE01')
    os.makedirs(os.path.dirname(cached_path))
    with open(cached_path, 'wb') as stream:
        stream.write(PNG)

    requests = [CoverRequest('RZDE0%d' % index) for index in range(1, 5)]
    results = cache.fetch_many(requests)

    assert [result.idgame for result in results] == \
        ['RZDE01', 'RZDE02', 'RZDE03', 'RZDE04']
    assert [result.status for result in results] == [
        STATUS_CACHED, STATUS_DOWNLOADED, STATUS_NOT_FOUND, STATUS_ERROR]
    assert all(result is not None for result in results)


def test_delete_filters_variants_and_removes_empty_directories(cache, tmp_path):
    for language in ('EN', 'ES'):
        url = build_url('RZDE01', 'front', language)
        cache.fetcher.responses[url] = ok()
        cache.fetch(CoverRequest('RZDE01', 'front', language))
    disc_url = build_url('RZDE01', 'disc')
    cache.fetcher.responses[disc_url] = ok()
    cache.fetch(CoverRequest('RZDE01', 'disc'))
    assert os.path.isdir(cache.game_dir('RZDE01'))

    assert cache.delete('RZDE01', kind='front', language='EN') == 1
    assert cache.cached_path('RZDE01', 'front', 'EN') == ''
    assert cache.cached_path('RZDE01', 'front', 'ES')
    assert cache.cached_path('RZDE01', 'disc')

    assert cache.delete('RZDE01') == 2
    assert not os.path.isdir(os.path.join(str(tmp_path), 'covers', 'RZDE01'))
    assert cache.delete('RZDE01') == 0


# ----------------------------------------------------------- expiry / refresh

def test_stale_entry_is_refreshed_once_then_served_from_cache(tmp_path):
    fetcher = FakeFetcher()
    cache = CoverCache(root=str(tmp_path), fetcher=fetcher, max_age=60)
    url = build_url('RZDE01')
    fetcher.responses[url] = ok()
    first = cache.fetch('RZDE01')
    old = time.time() - 3600
    os.utime(first.path, (old, old))

    fetcher.responses[url] = ok(PNG_UPDATED)
    second = cache.fetch('RZDE01')

    assert second.status == STATUS_DOWNLOADED
    assert second.stale is True
    assert len(fetcher.calls) == 2
    with open(second.path, 'rb') as stream:
        assert stream.read() == PNG_UPDATED

    third = cache.fetch('RZDE01')
    assert third.status == STATUS_CACHED
    assert third.stale is False
    assert len(fetcher.calls) == 2


def test_force_refresh_bypasses_a_fresh_cache(cache):
    url = build_url('RZDE01')
    cache.fetcher.responses[url] = ok()
    cache.fetch('RZDE01')

    cache.fetcher.responses[url] = ok(PNG_UPDATED)
    result = cache.fetch('RZDE01', force=True)

    assert result.status == STATUS_DOWNLOADED
    assert len(cache.fetcher.calls) == 2
    with open(result.path, 'rb') as stream:
        assert stream.read() == PNG_UPDATED


def test_failed_refresh_keeps_the_previous_file(cache):
    url = build_url('RZDE01')
    cache.fetcher.responses[url] = ok()
    first = cache.fetch('RZDE01')
    old = time.time() - 3600
    os.utime(first.path, (old, old))

    cache.fetcher.responses[url] = FetchError('network down')
    result = cache.fetch('RZDE01', max_age=60)

    assert result.status == STATUS_ERROR
    assert result.stale is True
    assert result.path == first.path
    assert 'network down' in result.error
    assert os.path.isfile(first.path)


# --------------------------------------------------------------- HTTP fetcher

class FakeResponse:
    status = 200
    headers = {'Content-Type': 'image/png'}

    def read(self):
        return PNG

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def test_urllib_fetcher_passes_proxy_and_timeout(monkeypatch):
    captured = {}

    class Opener:
        def open(self, request, timeout=None):
            captured['url'] = request.full_url
            captured['user_agent'] = request.get_header('User-agent')
            captured['timeout'] = timeout
            return FakeResponse()

    def build_opener(*handlers):
        captured['handlers'] = handlers
        return Opener()

    monkeypatch.setattr(urllib.request, 'build_opener', build_opener)
    fetcher = UrllibFetcher(proxy='http://proxy.test:3128', timeout=3.5)

    response = fetcher('https://art.gametdb.com/wii/cover/EN/RZDE01.png')

    assert response.status == 200
    assert response.body == PNG
    assert captured['timeout'] == 3.5
    assert captured['url'].endswith('/EN/RZDE01.png')
    assert captured['user_agent']
    proxy_handlers = [handler for handler in captured['handlers']
                      if isinstance(handler, urllib.request.ProxyHandler)]
    assert len(proxy_handlers) == 1
    assert proxy_handlers[0].proxies == {
        'http': 'http://proxy.test:3128', 'https': 'http://proxy.test:3128'}


def test_urllib_fetcher_retries_transport_errors_then_succeeds(monkeypatch):
    attempts = []

    class Opener:
        def open(self, request, timeout=None):
            attempts.append(request.full_url)
            if len(attempts) < 3:
                raise urllib.error.URLError('temporary failure')
            return FakeResponse()

    monkeypatch.setattr(urllib.request, 'build_opener',
                        lambda *handlers: Opener())
    fetcher = UrllibFetcher(retries=2, retry_delay=0)

    response = fetcher('https://example.test/RZDE01.png')

    assert response.status == 200
    assert len(attempts) == 3


def test_urllib_fetcher_does_not_retry_404(monkeypatch):
    attempts = []

    class Opener:
        def open(self, request, timeout=None):
            attempts.append(request.full_url)
            raise urllib.error.HTTPError(
                request.full_url, 404, 'Not Found', {}, None)

    monkeypatch.setattr(urllib.request, 'build_opener',
                        lambda *handlers: Opener())
    fetcher = UrllibFetcher(retries=2, retry_delay=0)

    response = fetcher('https://example.test/missing.png')

    assert response.status == 404
    assert len(attempts) == 1


def test_urllib_fetcher_raises_fetch_error_after_retries(monkeypatch):
    attempts = []

    class Opener:
        def open(self, request, timeout=None):
            attempts.append(request.full_url)
            raise urllib.error.URLError('offline')

    monkeypatch.setattr(urllib.request, 'build_opener',
                        lambda *handlers: Opener())
    fetcher = UrllibFetcher(retries=1, retry_delay=0)

    with pytest.raises(FetchError):
        fetcher('https://example.test/RZDE01.png')
    assert len(attempts) == 2
