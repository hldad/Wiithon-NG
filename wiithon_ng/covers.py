#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Cover and disc-art metadata cache for the PySide6 front-end.

This module is GTK-free and UI-free: it only needs the standard library and
`config` (for the default cache root), so the window layer can call it from a
worker thread and tests can inject a fake HTTP fetcher.

URLs are built from an IDGAME and a provider catalogue.  ``front`` is the flat
cover, ``disc`` the original disc art and ``back`` the full-wrap cover:
GameTDB has no back-panel-only artwork, so ``back`` maps to its ``coverfull``
asset.  ``3d`` (the rendered box) and ``disc_custom`` (custom disc art) mirror
the two extra choices offered by the legacy cover settings.

Downloads are validated by signature (PNG or JPEG) and stored atomically in a
per-game cache directory::

    $XDG_CACHE_HOME/wiithon-ng/covers/<IDGAME>/<kind>-<language>-<size>-<provider>.<ext>
    (default: ~/.cache/wiithon-ng/covers; WIITHON_NG_HOME overrides the root)

Public API:
    CoverRequest    -- one image to fetch (idgame, kind, language, size, provider)
    CoverResult     -- per-item outcome (cached/downloaded/not_found/error)
    CoverCache      -- URL + cache + download + delete + expiry policy
    UrllibFetcher   -- stdlib HTTP transport (proxy, timeout, retries)
    HttpResponse    -- status/body/content-type returned by a fetcher
    FetchError      -- transport failure after all retries
    build_url       -- GameTDB/provider URL for an IDGAME
    detect_image_format -- 'png' / 'jpeg' / '' from the file signature
'''

import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from wiithon_ng.core import config

DEFAULT_PROVIDER = 'gametdb'
DEFAULT_LANGUAGE = 'EN'
KINDS = ('front', 'back', 'disc', '3d', 'disc_custom')

STATUS_CACHED = 'cached'
STATUS_DOWNLOADED = 'downloaded'
STATUS_NOT_FOUND = 'not_found'
STATUS_ERROR = 'error'

PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
JPEG_SIGNATURE = b'\xff\xd8\xff'
_IMAGE_EXTENSIONS = {'png': '.png', 'jpeg': '.jpg'}
_CACHE_EXTENSIONS = ('.png', '.jpg')

# Named sizes are only embedded in URLs by providers that accept dimensions;
# GameTDB serves fixed-size assets, so the name is still part of the cache key.
SIZE_PRESETS = {
    'thumb': (80, 120),
    'normal': (160, 224),
    'large': (320, 448),
    'disc': (160, 160),
}
DEFAULT_SIZES = {
    'front': 'normal', 'back': 'normal', 'disc': 'disc',
    '3d': 'normal', 'disc_custom': 'disc',
}

PROVIDER_TEMPLATES = {
    'gametdb': {
        'front': 'https://art.gametdb.com/wii/cover/{language}/{idgame}.png',
        'back': 'https://art.gametdb.com/wii/coverfull/{language}/{idgame}.png',
        'disc': 'https://art.gametdb.com/wii/disc/{language}/{idgame}.png',
        '3d': 'https://art.gametdb.com/wii/cover3D/{language}/{idgame}.png',
        'disc_custom': 'https://art.gametdb.com/wii/disccustom/'
                        '{language}/{idgame}.png',
    },
    'wiiboxart': {
        'front': 'http://www.wiiboxart.com/pal/{idgame}.png',
        'back': 'http://www.wiiboxart.com/fullcover/{idgame}.png',
        'disc': 'http://www.wiiboxart.com/diskart/{width}/{height}/{idgame3}.png',
        '3d': 'http://www.wiiboxart.com/pal/{idgame}.png',
        'disc_custom': 'http://www.wiiboxart.com/diskart/'
                        '{width}/{height}/{idgame3}.png',
    },
}
PROVIDERS = tuple(PROVIDER_TEMPLATES)

_IDGAME_RE = re.compile(r'^[A-Z0-9]{6}$')
_LANGUAGE_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{1,15}$')
_SIZE_TOKEN_RE = re.compile(r'^(\d+)x(\d+)$')


class FetchError(RuntimeError):
    '''A transport error (DNS, TLS, timeout, ...) survived every retry.'''


@dataclass(frozen=True)
class HttpResponse:
    '''Minimal HTTP result a fetcher must return.'''
    status: int = 0
    body: bytes = b''
    content_type: str = ''
    url: str = ''


@dataclass(frozen=True)
class CoverRequest:
    '''One image to look up or download.

    `size` accepts a preset name (``normal``), a ``"WIDTHxHEIGHT"`` string or a
    ``(width, height)`` pair; `None` selects the per-kind default.  `provider`
    accepts a name from `PROVIDERS` or a kind -> template mapping.
    '''
    idgame: str
    kind: str = 'front'
    language: str = DEFAULT_LANGUAGE
    size: object = None
    provider: object = DEFAULT_PROVIDER


@dataclass(frozen=True)
class CoverResult:
    '''Outcome of a single cache/download request.

    On ``not_found``/``error`` an older cached file is left untouched and
    `path` still points at it when one existed (with `stale` telling whether it
    was already expired), so the UI can keep showing the previous artwork.
    '''
    idgame: str
    kind: str
    status: str
    path: str = ''
    url: str = ''
    http_status: int = 0
    error: str = ''
    stale: bool = False

    @property
    def ok(self):
        return self.status in (STATUS_CACHED, STATUS_DOWNLOADED)


def normalize_idgame(idgame):
    '''Uppercase and validate a six-character IDGAME.'''
    if not isinstance(idgame, str):
        raise ValueError('IDGAME must be a string')
    value = idgame.strip().upper()
    if not _IDGAME_RE.match(value):
        raise ValueError('invalid IDGAME: %r' % (idgame,))
    return value


def normalize_kind(kind):
    value = 'front' if kind is None else str(kind).strip().lower()
    if value not in KINDS:
        raise ValueError('invalid cover kind: %r (expected one of %s)'
                         % (kind, ', '.join(KINDS)))
    return value


def normalize_language(language=None):
    '''Normalize a GameTDB language code (EN, ES, ...; ``other`` stays lower).'''
    value = DEFAULT_LANGUAGE if language is None else str(language).strip()
    if not _LANGUAGE_RE.match(value):
        raise ValueError('invalid cover language: %r' % (language,))
    return 'other' if value.lower() == 'other' else value.upper()


def normalize_size(size=None, kind='front'):
    '''Return ``(token, width, height)`` for a size preset, pair or WxH string.'''
    kind = normalize_kind(kind)
    if size is None:
        size = DEFAULT_SIZES[kind]
    if isinstance(size, str):
        token = size.strip().lower()
        if token in SIZE_PRESETS:
            width, height = SIZE_PRESETS[token]
            return token, width, height
        match = _SIZE_TOKEN_RE.match(token)
        if not match:
            raise ValueError('invalid cover size: %r' % (size,))
        width, height = int(match.group(1)), int(match.group(2))
    else:
        try:
            width, height = int(size[0]), int(size[1])
        except (TypeError, IndexError, ValueError):
            raise ValueError('invalid cover size: %r' % (size,)) from None
    if width <= 0 or height <= 0:
        raise ValueError('cover size must be positive: %r' % (size,))
    return '%dx%d' % (width, height), width, height


def _resolve_provider(provider):
    '''Return ``(name, {kind: template})`` for a provider name or mapping.'''
    if provider is None:
        provider = DEFAULT_PROVIDER
    if isinstance(provider, str):
        name = provider.strip().lower()
        if name not in PROVIDER_TEMPLATES:
            raise ValueError('unknown cover provider: %r (expected one of %s)'
                             % (provider, ', '.join(PROVIDERS)))
        return name, PROVIDER_TEMPLATES[name]
    if isinstance(provider, dict):
        # The original contract only required front/back/disc.  Keep those
        # mandatory, then fill the newer kinds from the closest legacy asset so
        # an old custom mapping keeps working unchanged.
        missing = [kind for kind in ('front', 'back', 'disc')
                   if not provider.get(kind)]
        if missing:
            raise ValueError('cover provider is missing templates for: %s'
                             % ', '.join(missing))
        templates = dict(provider)
        base = PROVIDER_TEMPLATES[DEFAULT_PROVIDER]
        if not templates.get('3d'):
            templates['3d'] = templates.get('front') or base['3d']
        if not templates.get('disc_custom'):
            templates['disc_custom'] = templates.get('disc') \
                or base['disc_custom']
        return str(provider.get('name') or 'custom'), templates
    raise ValueError('invalid cover provider: %r' % (provider,))


def build_url(idgame, kind='front', language=DEFAULT_LANGUAGE, size=None,
              provider=DEFAULT_PROVIDER):
    '''Build the provider URL for one IDGAME and image kind.'''
    idgame = normalize_idgame(idgame)
    kind = normalize_kind(kind)
    language = normalize_language(language)
    _, width, height = normalize_size(size, kind)
    _, templates = _resolve_provider(provider)
    return templates[kind].format(
        idgame=idgame, idgame3=idgame[:3], language=language,
        width=width, height=height)


def detect_image_format(data):
    '''Return ``'png'``, ``'jpeg'`` or ``''`` from the leading signature.'''
    if not data:
        return ''
    if data.startswith(PNG_SIGNATURE):
        return 'png'
    if data.startswith(JPEG_SIGNATURE):
        return 'jpeg'
    return ''


class UrllibFetcher:
    '''Standard-library HTTP fetcher usable as ``fetcher(url) -> HttpResponse``.

    `proxy` is either a proxy URL used for both HTTP and HTTPS or a mapping
    accepted by ``urllib.request.ProxyHandler``; ``None`` keeps urllib's
    environment-based defaults.  ``retries`` counts extra attempts, which are
    used for transport errors and 5xx responses but never for 404/410.
    '''

    def __init__(self, proxy=None, timeout=10.0, retries=2, retry_delay=0.2,
                 user_agent=None):
        if retries < 0:
            raise ValueError('retries must be >= 0')
        self.proxy = proxy
        self.timeout = float(timeout)
        self.retries = int(retries)
        self.retry_delay = float(retry_delay)
        self.user_agent = user_agent or ('wiithon-ng/%s (PySide6)'
                                         % getattr(config, 'VER', '?'))
        handlers = []
        if proxy:
            if isinstance(proxy, str):
                handlers.append(urllib.request.ProxyHandler(
                    {'http': proxy, 'https': proxy}))
            else:
                handlers.append(urllib.request.ProxyHandler(dict(proxy)))
        self._opener = urllib.request.build_opener(*handlers)

    def __call__(self, url):
        request = urllib.request.Request(url, headers={
            'User-Agent': self.user_agent,
            'Accept': 'image/png,image/jpeg,*/*',
        })
        attempts = self.retries + 1
        last_error = None
        for attempt in range(attempts):
            try:
                with self._opener.open(request, timeout=self.timeout) as response:
                    status = getattr(response, 'status', None)
                    if status is None:
                        status = response.getcode()
                    return HttpResponse(
                        status=int(status),
                        body=response.read(),
                        content_type=response.headers.get('Content-Type', ''),
                        url=url)
            except urllib.error.HTTPError as error:
                if error.code in (404, 410):
                    return HttpResponse(status=error.code, url=url)
                if error.code >= 500 and attempt + 1 < attempts:
                    last_error = error
                    if self.retry_delay:
                        time.sleep(self.retry_delay)
                    continue
                return HttpResponse(status=error.code, url=url)
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                last_error = error
                if attempt + 1 < attempts:
                    if self.retry_delay:
                        time.sleep(self.retry_delay)
                    continue
                raise FetchError('%s: %s' % (url, error)) from error
        raise FetchError('%s: %s' % (url, last_error))


def _coerce_request(value):
    if isinstance(value, CoverRequest):
        return value
    if isinstance(value, str):
        return CoverRequest(value)
    raise ValueError('expected a CoverRequest or an IDGAME string')


def _slug(value):
    return re.sub(r'[^A-Za-z0-9_.]+', '-', str(value)).strip('-') or 'default'


def _atomic_write(path, data):
    '''Write `data` next to `path` and rename it into place.'''
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    handle, temp_path = tempfile.mkstemp(
        prefix='.cover-', suffix='.tmp', dir=directory)
    try:
        with os.fdopen(handle, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_path, 0o644)
        os.replace(temp_path, path)
    except BaseException:
        try:
            os.remove(temp_path)
        except OSError:
            pass
        raise


def _file_image_format(path):
    try:
        with open(path, 'rb') as stream:
            return detect_image_format(stream.read(8))
    except OSError:
        return ''


class CoverCache:
    '''Local cover cache with expiry, atomic writes and batch downloads.

    `fetcher` is any callable taking a URL and returning `HttpResponse`; when
    omitted, `UrllibFetcher` is built from `proxy`/`timeout`/`retries`.  A
    fetcher may raise `FetchError` (or `OSError`) for transport failures.
    '''

    def __init__(self, root=None, fetcher=None, proxy=None, timeout=10.0,
                 retries=2, user_agent=None, max_age=None):
        self.root = os.path.abspath(root) if root \
            else config.HOME_WIITHON_COVER_CACHE
        self.fetcher = fetcher if fetcher is not None else UrllibFetcher(
            proxy=proxy, timeout=timeout, retries=retries,
            user_agent=user_agent)
        self.max_age = max_age

    # ------------------------------------------------------------- cache paths
    def game_dir(self, idgame):
        return os.path.join(self.root, normalize_idgame(idgame))

    def _stem(self, idgame, kind, language, size, provider):
        kind = normalize_kind(kind)
        language = normalize_language(language)
        token, _, _ = normalize_size(size, kind)
        provider_name, _ = _resolve_provider(provider)
        name = '%s-%s-%s-%s' % (kind, language, token, _slug(provider_name))
        return os.path.join(self.game_dir(idgame), name)

    def _candidate_paths(self, idgame, kind, language, size, provider):
        stem = self._stem(idgame, kind, language, size, provider)
        return [stem + extension for extension in _CACHE_EXTENSIONS]

    def cache_path(self, idgame, kind='front', language=DEFAULT_LANGUAGE,
                   size=None, provider=DEFAULT_PROVIDER, extension='.png'):
        '''Canonical cache path; `.png` by default, `.jpg` for JPEG art.'''
        return self._stem(idgame, kind, language, size, provider) + extension

    def cached_path(self, idgame, kind='front', language=DEFAULT_LANGUAGE,
                    size=None, provider=DEFAULT_PROVIDER):
        '''Return an existing cached file (PNG or JPEG) or ``''``.'''
        for path in self._candidate_paths(
                idgame, kind, language, size, provider):
            if os.path.isfile(path):
                return path
        return ''

    def is_stale(self, path, max_age=None):
        '''Whether `path` is older than `max_age` seconds.

        ``None`` means "never expire"; ``0`` marks any existing file as stale.
        '''
        limit = self.max_age if max_age is None else max_age
        if limit is None:
            return False
        try:
            return (time.time() - os.path.getmtime(path)) > max(0.0,
                                                                 float(limit))
        except OSError:
            return True

    # ---------------------------------------------------------------- download
    def fetch(self, request, force=False, max_age=None):
        '''Fetch one image, using the cache unless `force` or expired.

        Returns a `CoverResult`; invalid input and network/format failures are
        reported per item instead of raising.
        '''
        try:
            request = _coerce_request(request)
            idgame = normalize_idgame(request.idgame)
            kind = normalize_kind(request.kind)
            language = normalize_language(request.language)
            normalize_size(request.size, kind)
            _resolve_provider(request.provider)
            url = build_url(idgame, kind, language, request.size,
                            request.provider)
        except ValueError as error:
            raw = request.idgame if isinstance(request, CoverRequest) else ''
            return CoverResult(
                idgame=str(raw or ''), kind='', status=STATUS_ERROR,
                error=str(error))

        candidates = self._candidate_paths(
            idgame, kind, language, request.size, request.provider)
        existing = next(
            (path for path in candidates if os.path.isfile(path)), '')
        stale = bool(existing) and self.is_stale(existing, max_age)

        if existing and not force and not stale:
            if _file_image_format(existing):
                return CoverResult(
                    idgame=idgame, kind=kind, status=STATUS_CACHED,
                    path=existing, url=url)
            # A truncated/corrupt cached image must not mask a fresh download.
            try:
                os.remove(existing)
            except OSError:
                pass
            existing = ''

        try:
            response = self.fetcher(url)
        except (FetchError, OSError) as error:
            return CoverResult(
                idgame=idgame, kind=kind, status=STATUS_ERROR,
                path=existing, url=url, error=str(error), stale=stale)

        status_code = int(getattr(response, 'status', 0) or 0)
        body = getattr(response, 'body', b'') or b''

        if status_code in (404, 410):
            return CoverResult(
                idgame=idgame, kind=kind, status=STATUS_NOT_FOUND,
                path=existing, url=url, http_status=status_code,
                error='HTTP %d' % status_code, stale=stale)
        if status_code != 200:
            return CoverResult(
                idgame=idgame, kind=kind, status=STATUS_ERROR,
                path=existing, url=url, http_status=status_code,
                error='HTTP %d' % status_code, stale=stale)

        image_format = detect_image_format(body)
        if not image_format:
            return CoverResult(
                idgame=idgame, kind=kind, status=STATUS_ERROR,
                path=existing, url=url, http_status=status_code,
                error='response is not a PNG or JPEG image', stale=stale)

        target = self._stem(
            idgame, kind, language, request.size,
            request.provider) + _IMAGE_EXTENSIONS[image_format]
        try:
            _atomic_write(target, body)
        except OSError as error:
            return CoverResult(
                idgame=idgame, kind=kind, status=STATUS_ERROR,
                path=existing, url=url, http_status=status_code,
                error=str(error), stale=stale)

        # Do not leave the same artwork cached under the other extension.
        for other in candidates:
            if os.path.abspath(other) != os.path.abspath(target) and \
                    os.path.isfile(other):
                try:
                    os.remove(other)
                except OSError:
                    pass

        return CoverResult(
            idgame=idgame, kind=kind, status=STATUS_DOWNLOADED,
            path=target, url=url, http_status=status_code, stale=stale)

    def fetch_many(self, requests, force=False, max_age=None):
        '''Fetch several requests in order, returning one result per item.'''
        return [self.fetch(request, force=force, max_age=max_age)
                for request in requests]

    def store(self, request, data):
        '''Write already-loaded image bytes into the cache.

        The UI uses this for "Replace…" so a local PNG/JPEG follows the same
        validation and atomic-write rules as a download.  Invalid input is
        reported as a `CoverResult` instead of raising.
        '''
        try:
            request = _coerce_request(request)
            idgame = normalize_idgame(request.idgame)
            kind = normalize_kind(request.kind)
            language = normalize_language(request.language)
            normalize_size(request.size, kind)
            _resolve_provider(request.provider)
        except ValueError as error:
            raw = request.idgame if isinstance(request, CoverRequest) else ''
            return CoverResult(
                idgame=str(raw or ''), kind='', status=STATUS_ERROR,
                error=str(error))

        image_format = detect_image_format(data)
        if not image_format:
            return CoverResult(
                idgame=idgame, kind=kind, status=STATUS_ERROR,
                error='response is not a PNG or JPEG image')

        target = self._stem(
            idgame, kind, language, request.size,
            request.provider) + _IMAGE_EXTENSIONS[image_format]
        try:
            _atomic_write(target, data)
        except OSError as error:
            return CoverResult(
                idgame=idgame, kind=kind, status=STATUS_ERROR,
                error=str(error))

        for other in self._candidate_paths(
                idgame, kind, language, request.size, request.provider):
            if os.path.abspath(other) != os.path.abspath(target) \
                    and os.path.isfile(other):
                try:
                    os.remove(other)
                except OSError:
                    pass
        return CoverResult(
            idgame=idgame, kind=kind, status=STATUS_DOWNLOADED, path=target)

    # ------------------------------------------------------------------ delete
    def delete(self, idgame, kind=None, language=None, size=None,
               provider=None):
        '''Delete cached files matching the filters; returns the count.

        Omitted filters match every variant, so ``delete(idgame)`` removes the
        whole game cache.  Empty per-game directories are removed as well.
        '''
        directory = self.game_dir(idgame)
        if not os.path.isdir(directory):
            return 0
        removed = 0
        for name in os.listdir(directory):
            path = os.path.join(directory, name)
            if not os.path.isfile(path):
                continue
            if not self._matches(name, kind, language, size, provider):
                continue
            try:
                os.remove(path)
            except OSError:
                continue
            removed += 1
        if removed:
            try:
                os.rmdir(directory)
            except OSError:
                pass
        return removed

    def _matches(self, name, kind, language, size, provider):
        stem, extension = os.path.splitext(name)
        if extension.lower() not in _CACHE_EXTENSIONS:
            return False
        parts = stem.split('-', 3)
        if len(parts) != 4:
            return False
        item_kind, item_language, item_size, item_provider = parts
        if kind is not None and item_kind != normalize_kind(kind):
            return False
        if language is not None and \
                item_language != normalize_language(language):
            return False
        if size is not None and \
                item_size != normalize_size(size, item_kind)[0]:
            return False
        if provider is not None:
            provider_name, _ = _resolve_provider(provider)
            if item_provider != _slug(provider_name):
                return False
        return True

    def clear(self):
        '''Remove every cached image; returns the count.'''
        if not os.path.isdir(self.root):
            return 0
        removed = 0
        for current, directories, files in os.walk(self.root, topdown=False):
            for name in files:
                _, extension = os.path.splitext(name)
                if extension.lower() not in _CACHE_EXTENSIONS:
                    continue
                try:
                    os.remove(os.path.join(current, name))
                except OSError:
                    continue
                removed += 1
            for name in directories:
                try:
                    os.rmdir(os.path.join(current, name))
                except OSError:
                    pass
        return removed


__all__ = [
    'CoverCache', 'CoverRequest', 'CoverResult', 'FetchError', 'HttpResponse',
    'PROVIDERS', 'PROVIDER_TEMPLATES', 'SIZE_PRESETS', 'STATUS_CACHED',
    'STATUS_DOWNLOADED', 'STATUS_ERROR', 'STATUS_NOT_FOUND', 'UrllibFetcher',
    'build_url', 'detect_image_format', 'normalize_idgame', 'normalize_kind',
    'normalize_language', 'normalize_size',
]
