#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''UI-facing cover settings and asynchronous loading.

`qt_app.covers` knows how to build URLs, validate images and fill a cache; this
module maps the shared ``preferencias`` rows to a `CoverRequest` and hides the
worker-thread plumbing from the window.  It imports Qt only for signals and the
thread pool, so the HTTP/disk work itself stays in `covers` and can be tested
with a fake fetcher.
'''

import os

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

import config
from qt_app import covers
from qt_app.covers import (
    STATUS_ERROR, STATUS_NOT_FOUND, CoverCache, CoverRequest, CoverResult,
)

CACHE_DIR_PREF = 'ruta_cache_caratulas'
SHOW_THUMBNAILS_PREF = 'mostrar_caratulas'
PROVIDER_PREF = 'COVER_PROVIDER'
LANGUAGE_PREF = 'IDIOMA_CARATULAS'
COVER_TYPE_PREF = 'tipo_caratula'
DISC_TYPE_PREF = 'tipo_disc_art'
COVER_WIDTH_PREF = 'WIDTH_COVERS'
COVER_HEIGHT_PREF = 'HEIGHT_COVERS'
DISC_WIDTH_PREF = 'WIDTH_DISCS'
DISC_HEIGHT_PREF = 'HEIGHT_DISCS'
PROVIDER_COVERS_PREF = 'PROVIDER_COVERS'
PROVIDER_DISCS_PREF = 'PROVIDER_DISCS'

DEFAULT_COVER_CACHE = os.path.join(config.HOME_WIITHON, 'cache', 'covers')
DEFAULT_PROVIDER = 'gametdb'
DEFAULT_LANGUAGE = 'EN'
CUSTOM_PROVIDER = 'custom'

# Legacy cover/disc type values (``util.COVER_*`` / ``util.DISC_*``).
COVER_KINDS = {
    '0': 'front',
    '1': '3d',
    '2': 'back',
}
DISC_KINDS = {
    '0': 'disc',
    '1': 'disc_custom',
}

# URL path fragments used to classify the legacy "one URL per line" settings.
_KIND_HINTS = {
    'front': ('/cover/',),
    '3d': ('/cover3d/',),
    'back': ('/coverfull/',),
    'disc': ('/disc/',),
    'disc_custom': ('/disccustom/',),
}
_ALL_KIND_HINTS = tuple(
    hint for hints in _KIND_HINTS.values() for hint in hints)

STATUS_CACHED = 'cached'
STATUS_MISSING = 'missing'
STATUS_FAILED = 'failed'
STATUS_LOADING = 'loading'


class CoverSettings:
    '''The cover preferences consumed by the window and the model.'''

    def __init__(self, show_thumbnails=True, cache_root='', cover_kind='front',
                 disc_kind='disc', cover_size=(160, 224),
                 disc_size=(160, 160), language=DEFAULT_LANGUAGE,
                 provider=DEFAULT_PROVIDER, provider_label='GameTDB'):
        self.show_thumbnails = bool(show_thumbnails)
        self.cache_root = cache_root or DEFAULT_COVER_CACHE
        self.cover_kind = cover_kind
        self.disc_kind = disc_kind
        self.cover_size = tuple(cover_size)
        self.disc_size = tuple(disc_size)
        self.language = language
        self.provider = provider
        self.provider_label = provider_label

    def size_for(self, kind):
        return self.disc_size if kind in ('disc', 'disc_custom') \
            else self.cover_size

    def __repr__(self):
        return ('CoverSettings(show_thumbnails=%r, cache_root=%r, '
                'cover_kind=%r, disc_kind=%r, cover_size=%r, disc_size=%r, '
                'language=%r, provider=%r, provider_label=%r)') % (
            self.show_thumbnails, self.cache_root, self.cover_kind,
            self.disc_kind, self.cover_size, self.disc_size, self.language,
            self.provider, self.provider_label)


def _int_preference(repository, key, default):
    try:
        return int(repository.get_preference(key, str(default)))
    except (TypeError, ValueError):
        return int(default)


def _preference(repository, key, default=''):
    value = repository.get_preference(key, default)
    return default if value is None else str(value)


def cover_kind_from_preference(value):
    return COVER_KINDS.get(str(value or '0').strip(), 'front')


def disc_kind_from_preference(value):
    return DISC_KINDS.get(str(value or '0').strip(), 'disc')


def _template(line):
    '''Turn a legacy ``%s`` URL into a ``str.format`` template.'''
    return line.strip().replace('%s', '{idgame}')


def _classified(lines, kind):
    '''Pick the first URL matching *kind*, falling back to generic lines.'''
    hints = _KIND_HINTS.get(kind, ())
    specific = []
    generic = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        lower = text.lower()
        if any(hint in lower for hint in hints):
            specific.append(text)
        elif not any(hint in lower for hint in _ALL_KIND_HINTS):
            generic.append(text)
    return (specific or generic or [''])[0]


def custom_provider(cover_lines, disc_lines):
    '''Build a provider mapping from the two legacy URL lists.'''
    mapping = {'name': CUSTOM_PROVIDER}
    for kind in covers.KINDS:
        source = disc_lines if kind.startswith('disc') else cover_lines
        template = _template(_classified(source, kind))
        mapping[kind] = template or covers.PROVIDER_TEMPLATES[
            DEFAULT_PROVIDER][kind]
    return mapping


def load_cover_settings(repository=None):
    '''Read every cover preference into a `CoverSettings` instance.'''
    if repository is None:
        from qt_app import repository as repository_module
        repository = repository_module

    cover_lines = _preference(repository, PROVIDER_COVERS_PREF,
                              '').splitlines()
    disc_lines = _preference(repository, PROVIDER_DISCS_PREF,
                             '').splitlines()
    choice = _preference(repository, PROVIDER_PREF, '').strip()
    if choice == CUSTOM_PROVIDER:
        provider = custom_provider(cover_lines, disc_lines)
        label = 'Custom'
    elif choice in covers.PROVIDERS:
        provider = choice
        label = choice
    elif not choice and any(line.strip() for line in cover_lines):
        # Older configurations save only the URL list; honour it.
        provider = custom_provider(cover_lines, disc_lines)
        label = 'Custom'
    else:
        provider = DEFAULT_PROVIDER
        label = DEFAULT_PROVIDER

    language = _preference(repository, LANGUAGE_PREF, DEFAULT_LANGUAGE).strip()
    try:
        language = covers.normalize_language(language)
    except ValueError:
        language = DEFAULT_LANGUAGE

    return CoverSettings(
        show_thumbnails=_preference(
            repository, SHOW_THUMBNAILS_PREF, 'True') == 'True',
        cache_root=os.path.expanduser(_preference(
            repository, CACHE_DIR_PREF, DEFAULT_COVER_CACHE)),
        cover_kind=cover_kind_from_preference(
            _preference(repository, COVER_TYPE_PREF, '0')),
        disc_kind=disc_kind_from_preference(
            _preference(repository, DISC_TYPE_PREF, '0')),
        cover_size=(
            _int_preference(repository, COVER_WIDTH_PREF, 160),
            _int_preference(repository, COVER_HEIGHT_PREF, 224),
        ),
        disc_size=(
            _int_preference(repository, DISC_WIDTH_PREF, 160),
            _int_preference(repository, DISC_HEIGHT_PREF, 160),
        ),
        language=language,
        provider=provider,
        provider_label=label,
    )


class _FetchSignals(QObject):
    finished = Signal(object)


class _FetchTask(QRunnable):
    '''One cache/download request executed by the service thread pool.'''

    def __init__(self, cache, request, force=False):
        super().__init__()
        self.cache = cache
        self.request = request
        self.force = force
        self.signals = _FetchSignals()

    def run(self):
        try:
            result = self.cache.fetch(self.request, force=self.force)
        except Exception as error:  # noqa: BLE001 - report it to the UI
            result = CoverResult(
                idgame=self.request.idgame, kind=self.request.kind,
                status=STATUS_ERROR, error=str(error))
        self.signals.finished.emit(result)


def _autofetch_default():
    '''Automatic artwork loading can be disabled for offline test/CI runs.'''
    value = os.environ.get('WIITHON_COVER_AUTOFETCH', '1')
    return value.strip().lower() not in ('0', 'false', 'no', 'off', '')


class CoverService(QObject):
    '''Asynchronous façade over `CoverCache` for the window layer.

    `cache` is injectable for tests; when omitted the service builds one from
    the settings (and an optional *fetcher*).  ``request()`` never blocks the
    GUI thread: it queues a `_FetchTask` and emits `coverFetched` with the
    resulting `CoverResult`.
    '''

    coverFetched = Signal(object)

    def __init__(self, cache=None, settings=None, fetcher=None, parent=None,
                 max_threads=4, autofetch=None):
        super().__init__(parent)
        self._external_cache = cache is not None
        self._fetcher = fetcher
        self.settings = settings or load_cover_settings()
        self.cache = cache if cache is not None else self._build_cache()
        self.autofetch = (_autofetch_default() if autofetch is None
                          else bool(autofetch))
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max(1, int(max_threads)))
        self._pending = set()
        self._requested = set()
        self._errors = {}
        self._discarded = set()
        # Keep the QRunnable (and its signal object) alive until the queued
        # signal has been delivered to the GUI thread.
        self._tasks = {}

    # ---------------------------------------------------------------- helpers

    def _build_cache(self):
        return CoverCache(
            root=self.settings.cache_root,
            fetcher=self._fetcher,
            timeout=2.0, retries=0,
        )

    def reload_settings(self):
        '''Re-read preferences; rebuild the cache if its folder changed.'''
        previous = self.settings
        self.settings = load_cover_settings()
        if not self._external_cache \
                and previous.cache_root != self.settings.cache_root:
            self.cache = self._build_cache()
        self._pending.clear()
        self._requested.clear()
        self._errors.clear()
        self._discarded.clear()

    def request_for(self, idgame, kind, force=False):
        size = self.settings.size_for(kind)
        return CoverRequest(
            idgame=idgame, kind=kind, language=self.settings.language,
            size=size, provider=self.settings.provider)

    def cached_path(self, idgame, kind):
        try:
            return self.cache.cached_path(
                idgame, kind, language=self.settings.language,
                size=self.settings.size_for(kind),
                provider=self.settings.provider)
        except ValueError:
            return ''

    def status(self, idgame, kind):
        '''Return cached/missing/failed/loading for one artwork.'''
        key = self._key(idgame, kind)
        if key in self._pending:
            return STATUS_LOADING
        error = self._errors.get(key)
        if error == STATUS_MISSING:
            return STATUS_MISSING
        if error:
            return STATUS_FAILED
        return STATUS_CACHED if self.cached_path(idgame, kind) \
            else STATUS_MISSING

    def error_text(self, idgame, kind):
        return self._errors.get(self._key(idgame, kind), '')

    def is_pending(self, idgame, kind):
        return self._key(idgame, kind) in self._pending

    # --------------------------------------------------------------- requests

    def request(self, idgame, kind='front', force=False, manual=False):
        '''Queue one fetch unless it is cached, pending or already attempted.

        ``manual=False`` respects the "show cover thumbnails" switch; explicit
        detail-panel actions pass ``manual=True`` so they always work.
        '''
        if not self.autofetch and not manual:
            return ''
        if not manual and not self.settings.show_thumbnails:
            return ''
        key = self._key(idgame, kind)
        path = self.cached_path(idgame, kind)
        if path and not force:
            return path
        if key in self._pending:
            return ''
        if key in self._requested and not force:
            # Already attempted; painting must not retry in a loop.  Explicit
            # actions (Download, batch tasks) pass force=True / call the cache
            # directly.
            return ''

        request = self.request_for(idgame, kind, force=force)
        self._requested.add(key)
        self._pending.add(key)
        self._errors.pop(key, None)
        self._discarded.discard(key)

        task = _FetchTask(self.cache, request, force=force)
        task.signals.finished.connect(self._on_finished)
        self._tasks[key] = task
        self._pool.start(task)
        return ''

    def _on_finished(self, result):
        if not isinstance(result, CoverResult):
            return
        key = self._key(result.idgame, result.kind)
        self._pending.discard(key)
        self._tasks.pop(key, None)
        if key in self._discarded:
            self._discarded.discard(key)
            # A delete won the race with an in-flight download: remove the
            # file again instead of resurrecting it in the UI.
            try:
                self.cache.delete(result.idgame, kind=result.kind)
            except (OSError, ValueError):
                pass
            return
        self.record(result)

    def record(self, result):
        '''Remember the outcome of a download performed elsewhere (batch).'''
        if not isinstance(result, CoverResult):
            return
        key = self._key(result.idgame, result.kind)
        self._pending.discard(key)
        self._requested.add(key)
        if result.status == STATUS_NOT_FOUND:
            self._errors[key] = STATUS_MISSING
        elif result.status == STATUS_ERROR:
            self._errors[key] = result.error or STATUS_FAILED
        else:
            self._errors.pop(key, None)
        self.coverFetched.emit(result)

    @staticmethod
    def _key(idgame, kind):
        return ((idgame or '').strip().upper(), kind or 'front')

    # --------------------------------------------------------------- mutations

    def replace(self, idgame, kind, data):
        '''Store local image bytes (the Replace… action) and report them.'''
        request = self.request_for(idgame, kind)
        result = self.cache.store(request, data)
        key = self._key(idgame, kind)
        self._pending.discard(key)
        self._discarded.discard(key)
        if result.status == STATUS_ERROR:
            self._errors[key] = result.error or STATUS_FAILED
        else:
            self._errors.pop(key, None)
            self._requested.add(key)
        self.coverFetched.emit(result)
        return result

    def delete(self, idgame, kind=None):
        '''Delete the cached files for one game (all kinds when *kind* is None).'''
        kinds = list(covers.KINDS) if kind is None else [kind]
        for item_kind in kinds:
            key = self._key(idgame, item_kind)
            self._discarded.add(key)
            self._pending.discard(key)
            # Keep the key marked as attempted: painting the placeholder must
            # not immediately download the file the user just deleted.  The
            # explicit Download action passes force=True.
            self._requested.add(key)
            self._errors.pop(key, None)
        return self.cache.delete(idgame, kind=kind)

    # ---------------------------------------------------------------- shutdown

    def wait_for_idle(self, timeout_ms=5000):
        '''Block for tests/teardown; the GUI never calls this.'''
        return self._pool.waitForDone(int(timeout_ms))

    def shutdown(self, timeout_ms=1000):
        self._pool.clear()
        if not self._pending and not self._tasks:
            # QThreadPool.waitForDone would still block for the full timeout
            # while its idle threads expire, which made every window close
            # cost a second in the headless suite.
            return True
        finished = self._pool.waitForDone(int(timeout_ms))
        if finished:
            self._tasks.clear()
        return finished


__all__ = [
    'CACHE_DIR_PREF', 'COVER_KINDS', 'DEFAULT_COVER_CACHE', 'DISC_KINDS',
    'CoverService', 'CoverSettings', 'LANGUAGE_PREF', 'PROVIDER_PREF',
    'SHOW_THUMBNAILS_PREF', 'STATUS_CACHED', 'STATUS_FAILED', 'STATUS_LOADING',
    'STATUS_MISSING', 'cover_kind_from_preference', 'custom_provider',
    'disc_kind_from_preference', 'load_cover_settings',
]
