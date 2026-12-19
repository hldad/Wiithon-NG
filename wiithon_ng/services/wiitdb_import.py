#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''WIITDB (GameTDB) catalogue download, validation and import.

This module replaces the GTK/libxml2 importer in ``legacy/wiitdb_xml.py`` with
a toolkit-free implementation built on ``zipfile`` and ``xml.etree``.  It
writes the existing ``wiitdb_schema`` tables and returns plain dataclasses, so
the Qt front-end (or a CLI) can drive it without importing GTK.

Typical use::

    from wiithon_ng.services import wiitdb_import

    stats = wiitdb_import.update_wiitdb(
        url='https://www.gametdb.com/wiitdb.zip',
        languages=('EN', 'ES'),
        primary_language='EN',
        on_progress=lambda stage, current, total: ...,
        cancel=threading.Event(),
    )

``on_progress`` receives ``(stage, current, total)``.  Stages are
``download``, ``retry``, ``extract``, ``validate``, ``import`` and ``commit``.

The import is a single database transaction: validation happens before any
row is written and any cancellation/fatal error rolls the whole transaction
back, leaving the existing catalogue untouched.  Entries that are malformed
enough to be skipped (missing ``<id>`` for instance) are counted in
``ImportStats.failed`` while the remaining entries are imported.
'''

from __future__ import annotations

import datetime
import inspect
import os
import shutil
import tempfile
import threading
import time
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from sqlalchemy.orm import sessionmaker

from wiithon_ng.core import wiitdb_schema
from wiithon_ng.core.wiitdb_schema import (
    Accesorio, Companie, Genero, JuegoDescripcion, JuegoWIITDB,
    OnlineFeatures, RatingContent, RatingType, RatingValue, Rom,
)

__all__ = [
    'DEFAULT_RETRIES', 'DEFAULT_TIMEOUT', 'DEFAULT_URL', 'ImportStats',
    'WiiTdbCancelled', 'WiiTdbDownloadError', 'WiiTdbError',
    'WiiTdbImportError', 'WiiTdbInfo', 'WiiTdbValidationError',
    'download_wiitdb', 'extract_wiitdb_xml', 'import_wiitdb',
    'update_wiitdb', 'validate_wiitdb',
]

DEFAULT_URL = 'https://www.gametdb.com/wiitdb.zip'
DEFAULT_TIMEOUT = 30.0
DEFAULT_RETRIES = 2
DEFAULT_RETRY_DELAY = 1.0
MIN_VERSION = 1
_CHUNK = 128 * 1024
_MAX_ERRORS = 100
_USER_AGENT = 'wiithon-ng/wiitdb-import'


class WiiTdbError(Exception):
    '''Base class for every WIITDB import error.'''


class WiiTdbDownloadError(WiiTdbError):
    '''The archive could not be downloaded after the configured retries.'''


class WiiTdbValidationError(WiiTdbError):
    '''The archive/XML is corrupt or does not follow the WIITDB layout.'''


class WiiTdbImportError(WiiTdbError):
    '''A non recoverable error aborted the database transaction.'''


class WiiTdbCancelled(WiiTdbError):
    '''The caller cancelled through the injected ``threading.Event``.'''


@dataclass(frozen=True)
class WiiTdbInfo:
    '''Result of validating one archive/XML before importing it.'''

    version: int
    declared_games: int
    game_count: int
    path: str = ''


@dataclass(frozen=True)
class ImportStats:
    '''Counters returned after a finished import.'''

    total: int = 0
    added: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    version: int = 0
    declared_games: int = 0
    companies_added: int = 0
    companies_updated: int = 0
    errors: tuple = ()

    @property
    def changed(self):
        return self.added + self.updated

    def as_dict(self):
        return {
            'total': self.total,
            'added': self.added,
            'updated': self.updated,
            'skipped': self.skipped,
            'failed': self.failed,
            'version': self.version,
            'declared_games': self.declared_games,
            'companies_added': self.companies_added,
            'companies_updated': self.companies_updated,
            'errors': list(self.errors),
        }


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def _is_cancelled(cancel):
    if cancel is None:
        return False
    is_set = getattr(cancel, 'is_set', None)
    if callable(is_set):
        return bool(is_set())
    if callable(cancel):
        return bool(cancel())
    return bool(cancel)


def _check_cancel(cancel):
    if _is_cancelled(cancel):
        raise WiiTdbCancelled('operation cancelled')


def _emit(on_progress, stage, current, total):
    if on_progress is not None:
        on_progress(stage, int(current), int(total))


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass


def _tag(elem):
    tag = elem.tag
    if isinstance(tag, str) and '}' in tag:
        return tag.rsplit('}', 1)[1]
    return tag


def _attr(elem, name):
    return (elem.get(name) or '').strip()


def _child(elem, name):
    for child in elem:
        if _tag(child) == name:
            return child
    return None


def _children(elem, name):
    return [child for child in elem if _tag(child) == name]


def _text(elem, name):
    child = _child(elem, name)
    if child is None or child.text is None:
        return ''
    return child.text.strip()


def _split_values(text):
    return [part.strip() for part in text.split(',') if part.strip()]


def _normalise_language(value):
    return (value or '').strip().upper()


def _normalise_languages(languages):
    if languages is None:
        return None
    if isinstance(languages, str):
        languages = [languages]
    codes = [_normalise_language(code) for code in languages]
    codes = [code for code in codes if code]
    return frozenset(codes) or None


def _normalise_regions(regions):
    if regions is None:
        return None
    if isinstance(regions, str):
        regions = [regions]
    codes = [(region or '').strip().upper() for region in regions]
    codes = [code for code in codes if code]
    return frozenset(codes) or None


def _int_or_default(value, default=0):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _parse_date(elem):
    year = _int_or_default(_attr(elem, 'year'), None)
    month = _int_or_default(_attr(elem, 'month'), None)
    day = _int_or_default(_attr(elem, 'day'), None)
    if year is None or month is None or day is None:
        return None
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return None


# The catalogue uses a few aliases for the same accessory.
_ACCESSORY_ALIASES = {
    'wimmote': 'wiimote',
    'nunchuck': 'nunchuk',
    'gamegube': 'gamecube',
    'gamecube controller': 'gamecube',
    'calssiccontroller': 'classiccontroller',
    'classccontroller': 'classiccontroller',
    'classic controller': 'classiccontroller',
    'classic': 'classiccontroller',
    'wii balance board': 'balanceboard',
    'balance board': 'balanceboard',
    'motion.plus': 'motionplus',
    'wii motionplus': 'motionplus',
    'steering wheel': 'wheel',
    'wii zapper': 'zapper',
    'mic': 'microphone',
}


def _normalise_accessory(name):
    name = (name or '').strip()
    return _ACCESSORY_ALIASES.get(name.lower(), name)


# --------------------------------------------------------------------------
# download
# --------------------------------------------------------------------------

def _invoke_fetcher(fetcher, url, destination, **kwargs):
    '''Call an injected fetcher, passing only the keyword arguments it accepts.

    A fetcher is ``callable(url, destination, **kwargs)``.  The default one
    understands ``proxy``/``timeout``/``on_progress``/``cancel``; test doubles
    can accept a subset (or simply ``url, destination``).
    '''
    try:
        parameters = inspect.signature(fetcher).parameters
    except (TypeError, ValueError):
        parameters = {}
    accepts_any = any(
        param.kind == inspect.Parameter.VAR_KEYWORD
        for param in parameters.values())
    extra = {
        name: value for name, value in kwargs.items()
        if accepts_any or name in parameters
    }
    fetcher(url, destination, **extra)


def _default_fetcher(url, destination, *, proxy=None, timeout=DEFAULT_TIMEOUT,
                     on_progress=None, cancel=None):
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler(
            {'http': proxy, 'https': proxy}))
    opener = urllib.request.build_opener(*handlers) if handlers \
        else urllib.request.build_opener()
    request = urllib.request.Request(
        url, headers={'User-Agent': _USER_AGENT})
    with opener.open(request, timeout=timeout) as response:
        total = _int_or_default(
            response.headers.get('Content-Length', ''), 0)
        written = 0
        _emit(on_progress, 'download', 0, total)
        with open(destination, 'wb') as output:
            while True:
                _check_cancel(cancel)
                chunk = response.read(_CHUNK)
                if not chunk:
                    break
                output.write(chunk)
                written += len(chunk)
                _emit(on_progress, 'download', written, total)
    _emit(on_progress, 'download', written, written or total)


def _wait(seconds, cancel):
    if seconds <= 0:
        return
    if cancel is not None and callable(getattr(cancel, 'wait', None)):
        cancel.wait(seconds)
    else:
        time.sleep(seconds)


def _schedule_retry(on_progress, attempt, attempts, retry_delay, cancel):
    '''Report the failed attempt and wait before the next download try.'''
    _emit(on_progress, 'retry', attempt, attempts - 1)
    _wait(retry_delay, cancel)


def download_wiitdb(url=DEFAULT_URL, destination=None, *, fetcher=None,
                    proxy=None, timeout=DEFAULT_TIMEOUT,
                    retries=DEFAULT_RETRIES,
                    retry_delay=DEFAULT_RETRY_DELAY, cancel=None,
                    on_progress=None):
    '''Download the WIITDB zip and return the local path.

    *destination* defaults to a new temporary file owned by the caller.
    *retries* counts additional attempts after the first one.  A failed or
    empty download is removed so a later attempt never imports a stale file.
    '''
    if destination is None:
        handle, destination = tempfile.mkstemp(prefix='wiitdb-', suffix='.zip')
        os.close(handle)
        _remove(destination)
    destination = os.fspath(destination)
    folder = os.path.dirname(os.path.abspath(destination))
    if folder:
        os.makedirs(folder, exist_ok=True)

    attempts = max(0, int(retries)) + 1
    fetcher = fetcher or _default_fetcher
    last_error = None
    for attempt in range(1, attempts + 1):
        _check_cancel(cancel)
        try:
            _invoke_fetcher(
                fetcher, url, destination, proxy=proxy, timeout=timeout,
                on_progress=on_progress, cancel=cancel)
        except WiiTdbCancelled:
            _remove(destination)
            raise
        except Exception as exc:
            last_error = exc
            _remove(destination)
            if attempt >= attempts:
                break
            _schedule_retry(on_progress, attempt, attempts, retry_delay,
                            cancel)
            continue

        if not os.path.isfile(destination) or os.path.getsize(destination) == 0:
            last_error = WiiTdbDownloadError('downloaded file is empty')
            _remove(destination)
            if attempt >= attempts:
                break
            _schedule_retry(on_progress, attempt, attempts, retry_delay,
                            cancel)
            continue
        _emit(on_progress, 'download', os.path.getsize(destination),
              os.path.getsize(destination))
        return destination

    raise WiiTdbDownloadError(
        'could not download %s after %d attempts: %s'
        % (url, attempts, last_error))


# --------------------------------------------------------------------------
# archive extraction and validation
# --------------------------------------------------------------------------

def extract_wiitdb_xml(archive, destination_dir, *, cancel=None,
                       on_progress=None):
    '''Extract the WIITDB XML member from *archive* and return its path.

    ``wiitdb.xml`` wins when present; otherwise the largest ``.xml`` member is
    used.  Only the member basename is written, so a hostile member path cannot
    escape *destination_dir*.
    '''
    archive = os.fspath(archive)
    try:
        with zipfile.ZipFile(archive) as zipped:
            members = [
                info for info in zipped.infolist() if not info.is_dir()]
            xml_members = [
                info for info in members
                if info.filename.lower().endswith('.xml')]
            if not xml_members:
                raise WiiTdbValidationError(
                    'zip archive does not contain an XML file')
            chosen = next(
                (info for info in xml_members
                 if os.path.basename(info.filename).lower() == 'wiitdb.xml'),
                None)
            if chosen is None:
                chosen = max(xml_members, key=lambda info: info.file_size)

            os.makedirs(destination_dir, exist_ok=True)
            destination = os.path.join(
                destination_dir, os.path.basename(chosen.filename))
            total = chosen.file_size
            _emit(on_progress, 'extract', 0, total)
            written = 0
            with zipped.open(chosen) as source, open(destination, 'wb') as out:
                while True:
                    _check_cancel(cancel)
                    chunk = source.read(_CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    written += len(chunk)
                    _emit(on_progress, 'extract', written, total)
            _emit(on_progress, 'extract', total, total)
            if os.path.getsize(destination) == 0:
                raise WiiTdbValidationError('extracted XML file is empty')
            return destination
    except zipfile.BadZipFile as exc:
        raise WiiTdbValidationError(
            'not a valid zip archive: %s' % exc) from exc
    except RuntimeError as exc:  # encrypted member
        raise WiiTdbValidationError(
            'cannot read zip archive: %s' % exc) from exc
    except OSError as exc:
        raise WiiTdbValidationError(
            'cannot read zip archive: %s' % exc) from exc


def _open_source(source, *, cancel=None, on_progress=None):
    '''Return ``(xml_path, cleanup)`` for a local zip or XML file.'''
    source = os.fspath(source)
    if not os.path.isfile(source):
        raise WiiTdbValidationError('file does not exist: %s' % source)
    is_zip = source.lower().endswith('.zip') or zipfile.is_zipfile(source)
    if not is_zip:
        return source, lambda: None

    folder = tempfile.mkdtemp(prefix='wiithon-ng-wiitdb-')
    try:
        xml_path = extract_wiitdb_xml(
            source, folder, cancel=cancel, on_progress=on_progress)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return xml_path, lambda: shutil.rmtree(folder, ignore_errors=True)


def _validate_xml(path, *, strict_count=True, cancel=None, on_progress=None):
    root_tag = None
    version = None
    declared = None
    count = 0
    try:
        with open(path, 'rb') as handle:
            for event, elem in ET.iterparse(handle, events=('start', 'end')):
                tag = _tag(elem)
                if event == 'start':
                    if root_tag is None:
                        root_tag = tag
                        if tag != 'datafile':
                            raise WiiTdbValidationError(
                                'unexpected root <%s>, expected <datafile>'
                                % tag)
                    if tag == 'WiiTDB':
                        version = _attr(elem, 'version')
                        declared = _attr(elem, 'games')
                    elif tag == 'game':
                        count += 1
                        _check_cancel(cancel)
                        _emit(on_progress, 'validate', count, 0)
                else:
                    elem.clear()
    except ET.ParseError as exc:
        raise WiiTdbValidationError('invalid XML: %s' % exc) from exc
    except OSError as exc:
        raise WiiTdbValidationError('cannot read XML: %s' % exc) from exc

    if root_tag is None:
        raise WiiTdbValidationError('empty XML document')
    if version is None:
        raise WiiTdbValidationError('missing <WiiTDB> element')
    version_number = _int_or_default(version, None)
    if version_number is None:
        raise WiiTdbValidationError('invalid WiiTDB version: %r' % version)
    if version_number < MIN_VERSION:
        raise WiiTdbValidationError(
            'unsupported WiiTDB version: %d' % version_number)
    if count == 0:
        raise WiiTdbValidationError('XML does not contain any <game>')

    if declared:
        head = declared.split('/', 1)[0].strip()
        declared_number = _int_or_default(head, None)
        if declared_number is None or declared_number < 0:
            raise WiiTdbValidationError(
                'invalid games attribute: %r' % declared)
        if strict_count and declared_number != count:
            raise WiiTdbValidationError(
                'game count mismatch: attribute says %d, XML has %d'
                % (declared_number, count))
    else:
        declared_number = count

    _emit(on_progress, 'validate', count, count)
    return WiiTdbInfo(
        version=version_number, declared_games=declared_number,
        game_count=count, path=os.fspath(path))


def validate_wiitdb(source, *, strict_count=True, cancel=None,
                    on_progress=None):
    '''Validate a local zip/XML without touching the database.'''
    xml_path, cleanup = _open_source(
        source, cancel=cancel, on_progress=on_progress)
    try:
        info = _validate_xml(
            xml_path, strict_count=strict_count, cancel=cancel,
            on_progress=on_progress)
    finally:
        cleanup()
    return WiiTdbInfo(
        version=info.version, declared_games=info.declared_games,
        game_count=info.game_count, path=os.fspath(source))


# --------------------------------------------------------------------------
# catalogue row cache
# --------------------------------------------------------------------------

class _Caches:
    '''One lookup cache per session for the shared catalogue tables.'''

    def __init__(self, session):
        self.session = session
        self.genres = {}
        self.accessories = {}
        self.features = {}
        self.rating_types = {}
        self.rating_values = {}
        self.rating_contents = {}
        self.companies = {}

    def genre(self, name):
        key = name.casefold()
        if key in self.genres:
            return self.genres[key], False
        row = self.session.query(Genero)\
            .filter(Genero.nombre == name).first()
        created = row is None
        if created:
            row = Genero(name)
            self.session.add(row)
        self.genres[key] = row
        return row, created

    def accessory(self, name):
        key = name.casefold()
        if key in self.accessories:
            return self.accessories[key], False
        row = self.session.query(Accesorio)\
            .filter(Accesorio.nombre == name).first()
        created = row is None
        if created:
            row = Accesorio(name)
            self.session.add(row)
        self.accessories[key] = row
        return row, created

    def feature(self, value):
        key = value.casefold()
        if key in self.features:
            return self.features[key], False
        row = self.session.query(OnlineFeatures)\
            .filter(OnlineFeatures.valor == value).first()
        created = row is None
        if created:
            row = OnlineFeatures(value)
            self.session.add(row)
        self.features[key] = row
        return row, created

    def rating_type(self, name):
        key = name.casefold()
        if key in self.rating_types:
            return self.rating_types[key], False
        row = self.session.query(RatingType)\
            .filter(RatingType.tipo == name).first()
        created = row is None
        if created:
            row = RatingType(name)
            self.session.add(row)
        self.rating_types[key] = row
        return row, created

    def rating_value(self, rating_type, value):
        key = (rating_type.tipo.casefold(), value.casefold())
        if key in self.rating_values:
            return self.rating_values[key], False
        row = None
        if rating_type.idRatingType is not None:
            row = self.session.query(RatingValue)\
                .filter(RatingValue.idRatingType == rating_type.idRatingType,
                        RatingValue.valor == value).first()
        created = row is None
        if created:
            row = RatingValue(value)
            rating_type.valores.append(row)
        self.rating_values[key] = row
        return row, created

    def rating_content(self, rating_type, value):
        key = (rating_type.tipo.casefold(), value.casefold())
        if key in self.rating_contents:
            return self.rating_contents[key], False
        row = None
        if rating_type.idRatingType is not None:
            row = self.session.query(RatingContent)\
                .filter(RatingContent.idRatingType == rating_type.idRatingType,
                        RatingContent.valor == value).first()
        created = row is None
        if created:
            row = RatingContent(value)
            rating_type.contenidos.append(row)
        self.rating_contents[key] = row
        return row, created

    def company(self, code, name):
        key = code.casefold()
        if key in self.companies:
            return self.companies[key], False
        row = self.session.query(Companie)\
            .filter(Companie.code == code).first()
        created = row is None
        if created:
            row = Companie(code, name)
            self.session.add(row)
        self.companies[key] = row
        return row, created


# --------------------------------------------------------------------------
# import
# --------------------------------------------------------------------------

def _set_text(row, attribute, value):
    if value and getattr(row, attribute) != value:
        setattr(row, attribute, value)
        return True
    return False


def _set_players(row, attribute, value, present):
    if present and getattr(row, attribute) != value:
        setattr(row, attribute, value)
        return True
    return False


def _add_unique(collection, item):
    if item not in collection:
        collection.append(item)
        return True
    return False


def _game_regions(elem):
    regions = []
    for child in _children(elem, 'region'):
        value = (child.text or '').strip()
        if value and value not in regions:
            regions.append(value)
    return regions


def _locale_values(elem):
    '''Return ``{LANG: (title, synopsis)}`` for one game, first value wins.'''
    locales = {}
    for locale in _children(elem, 'locale'):
        lang = _normalise_language(_attr(locale, 'lang'))
        if not lang:
            continue
        title = _text(locale, 'title')
        synopsis = _text(locale, 'synopsis')
        if lang in locales:
            old_title, old_synopsis = locales[lang]
            locales[lang] = (old_title or title, old_synopsis or synopsis)
        else:
            locales[lang] = (title, synopsis)
    return locales


def _upsert_company(caches, elem, stats):
    code = _attr(elem, 'code')
    name = _attr(elem, 'name')
    if not code or not name:
        return
    row, created = caches.company(code, name)
    if created:
        stats['companies_added'] += 1
    elif row.name != name:
        row.name = name
        stats['companies_updated'] += 1


def _upsert_game(session, caches, elem, *, idgame, languages, primary_language):
    '''Insert or update one game.  Returns added/updated/skipped.'''
    source_name = _attr(elem, 'name')
    regions = _game_regions(elem)
    source_locales = _locale_values(elem)
    locales = source_locales
    if languages is not None:
        locales = {
            lang: values for lang, values in locales.items()
            if lang in languages
        }

    game = session.query(JuegoWIITDB)\
        .filter(JuegoWIITDB.idgame == idgame).first()
    created = game is None
    if created:
        game = JuegoWIITDB(idgame, source_name)
        session.add(game)

    changed = created
    changed |= _apply_game_scalars(game, elem, regions)
    changed |= _apply_descriptions(game, locales)
    changed |= _set_text(
        game, 'name',
        _game_title(source_locales, locales, primary_language, source_name,
                    idgame))

    changed |= _apply_genres(game, caches, elem)
    changed |= _apply_rating(game, caches, elem)
    changed |= _apply_features(game, caches, elem)
    changed |= _apply_accessories(game, caches, elem)
    changed |= _apply_roms(game, elem)

    if created:
        return 'added'
    return 'updated' if changed else 'skipped'


def _apply_game_scalars(game, elem, regions):
    '''Update the scalar fields; a missing value never erases a stored one.'''
    changed = False
    if regions:
        changed |= _set_text(game, 'region', regions[0])
    changed |= _set_text(game, 'developer', _text(elem, 'developer'))
    changed |= _set_text(game, 'publisher', _text(elem, 'publisher'))

    date_elem = _child(elem, 'date')
    if date_elem is not None:
        release = _parse_date(date_elem)
        if release is not None and game.fecha_lanzamiento != release:
            game.fecha_lanzamiento = release
            changed = True

    wifi_elem = _child(elem, 'wi-fi')
    if wifi_elem is not None:
        changed |= _set_players(
            game, 'wifi_players',
            _int_or_default(_attr(wifi_elem, 'players'), 0), True)

    input_elem = _child(elem, 'input')
    if input_elem is not None:
        changed |= _set_players(
            game, 'input_players',
            _int_or_default(_attr(input_elem, 'players'), 0), True)
    return changed


def _apply_descriptions(game, locales):
    '''Merge the per-language titles/synopses of one game.'''
    changed = False
    existing = {
        _normalise_language(description.lang): description
        for description in game.descripciones
    }
    for lang, (title, synopsis) in locales.items():
        description = existing.get(lang)
        if description is None:
            description = JuegoDescripcion(
                lang=lang, title=title, synopsis=synopsis)
            game.descripciones.append(description)
            existing[lang] = description
            changed = True
        else:
            if title and description.title != title:
                description.title = title
                changed = True
            if synopsis and description.synopsis != synopsis:
                description.synopsis = synopsis
                changed = True
    return changed


def _game_title(source_locales, locales, primary_language, source_name,
                idgame):
    '''Catalogue title: primary language first, then any stored language.

    The primary language wins even when only a different language subset is
    stored, so filtering ``languages`` never renames the catalogue.
    '''
    if primary_language and primary_language in source_locales:
        title = source_locales[primary_language][0]
        if title:
            return title
    for values in locales.values():
        if values[0]:
            return values[0]
    return source_name or idgame


def _apply_genres(game, caches, elem):
    '''Link the ``<genre>`` rows of one game.'''
    changed = False
    for genre_elem in _children(elem, 'genre'):
        for name in _split_values((genre_elem.text or '')):
            genre, _created = caches.genre(name)
            changed |= _add_unique(game.genero, genre)
    return changed


def _apply_rating(game, caches, elem):
    '''Set the rating type/value and link its descriptors.'''
    rating_elem = _child(elem, 'rating')
    if rating_elem is None:
        return False
    rating_name = _attr(rating_elem, 'type')
    if not rating_name:
        return False

    changed = False
    rating_type, _created = caches.rating_type(rating_name)
    changed |= _set_relation(game, 'rating_type', rating_type)
    rating_value = _attr(rating_elem, 'value')
    if rating_value:
        value_row, _created = caches.rating_value(rating_type, rating_value)
        changed |= _set_relation(game, 'rating_value', value_row)
    for descriptor in _children(rating_elem, 'descriptor'):
        for value in _split_values((descriptor.text or '')):
            content, _created = caches.rating_content(rating_type, value)
            changed |= _add_unique(game.rating_contents, content)
    return changed


def _apply_features(game, caches, elem):
    '''Link the online features declared by ``<wi-fi>``.'''
    wifi_elem = _child(elem, 'wi-fi')
    if wifi_elem is None:
        return False

    changed = False
    for feature_elem in _children(wifi_elem, 'feature'):
        for value in _split_values((feature_elem.text or '')):
            feature, _created = caches.feature(value)
            changed |= _add_unique(game.features, feature)
    return changed


def _apply_accessories(game, caches, elem):
    '''Link the required/optional accessories declared by ``<input>``.'''
    input_elem = _child(elem, 'input')
    if input_elem is None:
        return False

    changed = False
    for control in _children(input_elem, 'control'):
        names = _split_values(_attr(control, 'type'))
        required = _attr(control, 'required').lower() == 'true'
        expanded = []
        for name in names:
            if name in ('wiimotenunchuk', 'wiimote:nunchuk'):
                expanded.extend(['wiimote', 'nunchuk'])
            else:
                expanded.append(_normalise_accessory(name))
        for name in expanded:
            if not name:
                continue
            accessory, _created = caches.accessory(name)
            target = game.obligatorio if required else game.opcional
            changed |= _add_unique(target, accessory)
    return changed


def _apply_roms(game, elem):
    '''Insert/update the ``<rom>`` rows, keyed by version + hashes.'''
    changed = False
    existing = {
        (rom.version or '', rom.crc or '', rom.md5 or '', rom.sha1 or ''): rom
        for rom in game.roms
    }
    for rom_elem in _children(elem, 'rom'):
        version = _attr(rom_elem, 'version')
        name = _attr(rom_elem, 'name')
        size = _attr(rom_elem, 'size')
        crc = _attr(rom_elem, 'crc')
        md5 = _attr(rom_elem, 'md5')
        sha1 = _attr(rom_elem, 'sha1')
        key = (version, crc, md5, sha1)
        rom = existing.get(key)
        if rom is None:
            rom = Rom(version, name, size, crc, md5, sha1)
            game.roms.append(rom)
            existing[key] = rom
            changed = True
        else:
            if name and rom.name != name:
                rom.name = name
                changed = True
            if size and rom.size != _int_or_default(size, rom.size):
                rom.size = _int_or_default(size, rom.size)
                changed = True
    return changed


def _set_relation(game, attribute, value):
    if getattr(game, attribute) is value:
        return False
    setattr(game, attribute, value)
    return True


class _Stats:
    def __init__(self, version, declared_games):
        self.values = {
            'total': 0, 'added': 0, 'updated': 0, 'skipped': 0, 'failed': 0,
            'version': version, 'declared_games': declared_games,
            'companies_added': 0, 'companies_updated': 0,
        }
        self.errors = []
        self.omitted = 0

    def add_error(self, message):
        if len(self.errors) < _MAX_ERRORS:
            self.errors.append(message)
        else:
            self.omitted += 1

    def freeze(self):
        errors = tuple(self.errors)
        if self.omitted:
            errors += ('%d more errors omitted' % self.omitted,)
        return ImportStats(errors=errors, **self.values)


def _import_xml(xml_path, info, *, languages, regions, primary_language,
                session_factory, cancel, on_progress):
    factory = session_factory or default_session_factory
    session = factory()
    stats = _Stats(info.version, info.declared_games)
    caches = _Caches(session)
    seen = set()
    try:
        try:
            with open(xml_path, 'rb') as handle:
                for _event, elem in ET.iterparse(handle, events=('end',)):
                    tag = _tag(elem)
                    if tag == 'game':
                        stats.values['total'] += 1
                        _check_cancel(cancel)
                        _import_game(
                            session, caches, stats, seen, elem,
                            languages=languages, regions=regions,
                            primary_language=primary_language)
                        _emit(on_progress, 'import', stats.values['total'],
                              info.game_count)
                        elem.clear()
                    elif tag == 'company':
                        _upsert_company(caches, elem, stats.values)
                        elem.clear()
                    elif tag == 'WiiTDB':
                        elem.clear()
        except ET.ParseError as exc:
            raise WiiTdbValidationError('invalid XML: %s' % exc) from exc

        _check_cancel(cancel)
        _emit(on_progress, 'commit', 0, 1)
        session.commit()
        _emit(on_progress, 'commit', 1, 1)
        return stats.freeze()
    except WiiTdbError:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        raise WiiTdbImportError('import failed: %s' % exc) from exc
    finally:
        session.close()


def _import_game(session, caches, stats, seen, elem, *, languages, regions,
                 primary_language):
    idgame = _text(elem, 'id').strip().upper()
    if not idgame:
        stats.values['failed'] += 1
        stats.add_error('game without <id> (name=%r)' % _attr(elem, 'name'))
        return
    if idgame in seen:
        stats.values['skipped'] += 1
        return
    seen.add(idgame)

    if regions is not None:
        game_regions = {region.strip().upper()
                        for region in _game_regions(elem)}
        if not game_regions.intersection(regions):
            stats.values['skipped'] += 1
            return

    outcome = _upsert_game(
        session, caches, elem, idgame=idgame,
        languages=languages, primary_language=primary_language)
    stats.values[outcome] += 1


def import_wiitdb(source, *, languages=None, regions=None,
                  primary_language=None, strict_count=True,
                  session_factory=None, cancel=None, on_progress=None):
    '''Import a local ``wiitdb.zip`` or ``wiitdb.xml`` into the database.

    *languages* limits the ``<locale>`` rows that are stored (``None`` keeps
    every language).  *primary_language* chooses the catalogue title.
    *regions* filters games by their ``<region>`` value.  Validation runs
    before the database session is opened, and the whole import is a single
    transaction: cancellation or a fatal error rolls everything back.
    '''
    languages = _normalise_languages(languages)
    regions = _normalise_regions(regions)
    primary_language = (
        _normalise_language(primary_language) if primary_language else None)

    xml_path, cleanup = _open_source(
        source, cancel=cancel, on_progress=on_progress)
    try:
        info = _validate_xml(
            xml_path, strict_count=strict_count, cancel=cancel,
            on_progress=on_progress)
        _check_cancel(cancel)
        return _import_xml(
            xml_path, info, languages=languages, regions=regions,
            primary_language=primary_language,
            session_factory=session_factory, cancel=cancel,
            on_progress=on_progress)
    finally:
        cleanup()


def update_wiitdb(url=DEFAULT_URL, *, destination=None, fetcher=None,
                  proxy=None, timeout=DEFAULT_TIMEOUT,
                  retries=DEFAULT_RETRIES, retry_delay=DEFAULT_RETRY_DELAY,
                  languages=None, regions=None, primary_language=None,
                  strict_count=True, session_factory=None, cancel=None,
                  on_progress=None):
    '''Download then import.

    Without *destination* the archive lives in a temporary directory that is
    removed on exit; with one the downloaded file is kept.
    '''
    if destination is not None:
        path = download_wiitdb(
            url, destination, fetcher=fetcher, proxy=proxy, timeout=timeout,
            retries=retries, retry_delay=retry_delay, cancel=cancel,
            on_progress=on_progress)
        return import_wiitdb(
            path, languages=languages, regions=regions,
            primary_language=primary_language, strict_count=strict_count,
            session_factory=session_factory, cancel=cancel,
            on_progress=on_progress)

    with tempfile.TemporaryDirectory(prefix='wiithon-ng-wiitdb-') as folder:
        path = download_wiitdb(
            url, os.path.join(folder, 'wiitdb.zip'), fetcher=fetcher,
            proxy=proxy, timeout=timeout, retries=retries,
            retry_delay=retry_delay, cancel=cancel, on_progress=on_progress)
        return import_wiitdb(
            path, languages=languages, regions=regions,
            primary_language=primary_language, strict_count=strict_count,
            session_factory=session_factory, cancel=cancel,
            on_progress=on_progress)


# --------------------------------------------------------------------------
# default session
# --------------------------------------------------------------------------

_session_factory = None
_session_factory_lock = threading.Lock()


def reset_default_session_factory():
    """Forget the cached factory after storage reconfiguration."""
    global _session_factory
    with _session_factory_lock:
        _session_factory = None


def default_session_factory():
    '''Return a new session bound to the explicitly configured engine.'''
    global _session_factory
    with _session_factory_lock:
        if _session_factory is None:
            engine = wiitdb_schema.require_engine()
            _session_factory = sessionmaker(
                bind=engine, expire_on_commit=False)
    return _session_factory()
