#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Tests for the GTK-free WIITDB download/import module.

Everything runs against a throw-away HOME (see ``tests/conftest.py``); no
network access is used because the tests inject their own fetcher.
'''

import threading
import zipfile

import pytest
from sqlalchemy.orm import Session, sessionmaker

from wiithon_ng.services import repository, wiitdb_import
from wiithon_ng.services.wiitdb_import import (
    WiiTdbCancelled, WiiTdbDownloadError, WiiTdbImportError,
    WiiTdbValidationError,
)
from wiithon_ng.core.wiitdb_schema import (
    Accesorio, Companie, Genero, JuegoDescripcion, JuegoWIITDB, OnlineFeatures,
    RatingContent, RatingType, RatingValue, Rom,
)


@pytest.fixture(autouse=True)
def _empty_library(empty_library):
    '''Every test starts from freshly created tables.'''
    return empty_library


# --------------------------------------------------------------------------
# fixtures
# --------------------------------------------------------------------------

FULL_GAME = '''
<game name="Wii Sports">
  <id>RSPE01</id>
  <region>NTSC-U</region>
  <locale lang="EN"><title>Wii Sports</title><synopsis>Play sports.</synopsis></locale>
  <locale lang="ES"><title>Wii Sports ES</title><synopsis>Juega deportes.</synopsis></locale>
  <locale lang="FR"><title>Wii Sports FR</title><synopsis>Jouez.</synopsis></locale>
  <developer>Nintendo</developer>
  <publisher>Nintendo</publisher>
  <date year="2006" month="11" day="19"/>
  <genre>Sports, Party</genre>
  <rating type="ESRB" value="E"><descriptor>Mild Cartoon Violence</descriptor></rating>
  <wi-fi players="2"><feature>Nintendo Wi-Fi Connection</feature></wi-fi>
  <input players="4">
    <control type="wiimote" required="true"/>
    <control type="nunchuk" required="false"/>
  </input>
  <rom version="1" name="Wii Sports" size="1234" crc="ABCDEF12"
       md5="0123456789abcdef0123456789abcdef"
       sha1="0123456789abcdef0123456789abcdef01234567"/>
</game>
'''

PAL_GAME = '''
<game name="Wii Play">
  <id>RPLE01</id>
  <region>PAL</region>
  <locale lang="EN"><title>Wii Play</title><synopsis>Play with friends.</synopsis></locale>
</game>
'''


def _xml(games, *, companies='', version='20240101000000', declared=None):
    if declared is None:
        declared = games.count('<game ')
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<datafile>\n'
        '<WiiTDB version="%s" games="%s"/>\n'
        '%s\n'
        '%s\n'
        '</datafile>\n'
    ) % (version, declared, games, companies)


def _write_xml(path, text):
    path.write_text(text, encoding='utf-8')
    return str(path)


def _write_zip(path, text, member='wiitdb.xml'):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zipped:
        zipped.writestr(member, text)
    return str(path)


def _full_xml(*, include_companies=True):
    companies = ('<companies><company code="01" name="Nintendo"/></companies>'
                 if include_companies else '')
    return _xml(FULL_GAME + PAL_GAME, companies=companies)


def _catalogue(idgame):
    '''Read one catalogue entry and its relationships while the session lives.'''
    with repository._session() as session:
        game = session.query(JuegoWIITDB)\
            .filter(JuegoWIITDB.idgame == idgame).first()
        if game is None:
            return None
        return {
            'name': game.name,
            'region': game.region,
            'developer': game.developer,
            'publisher': game.publisher,
            'release': game.fecha_lanzamiento,
            'wifi': game.wifi_players,
            'input': game.input_players,
            'descriptions': {
                description.lang: (description.title, description.synopsis)
                for description in game.descripciones
            },
            'genres': sorted(genre.nombre for genre in game.genero),
            'roms': sorted(
                (rom.version, rom.crc, rom.size) for rom in game.roms),
            'features': sorted(feature.valor for feature in game.features),
            'required': sorted(row.nombre for row in game.obligatorio),
            'optional': sorted(row.nombre for row in game.opcional),
            'rating': (
                game.rating_type.tipo if game.rating_type else None,
                game.rating_value.valor if game.rating_value else None,
            ),
            'rating_contents': sorted(
                row.valor for row in game.rating_contents),
        }


def _count(model):
    with repository._session() as session:
        return session.query(model).count()


# --------------------------------------------------------------------------
# local import
# --------------------------------------------------------------------------

def test_validate_reports_version_and_counts(tmp_path):
    archive = _write_zip(tmp_path / 'wiitdb.zip', _full_xml())

    info = wiitdb_import.validate_wiitdb(archive)

    assert info.version == 20240101000000
    assert info.declared_games == 2
    assert info.game_count == 2


def test_import_zip_populates_every_catalogue_table(tmp_path):
    archive = _write_zip(tmp_path / 'wiitdb.zip', _full_xml())

    stats = wiitdb_import.import_wiitdb(archive)

    assert (stats.total, stats.added, stats.updated, stats.skipped,
            stats.failed) == (2, 2, 0, 0, 0)
    assert stats.version == 20240101000000
    assert stats.errors == ()

    game = _catalogue('RSPE01')
    assert game['name'] == 'Wii Sports'
    assert game['region'] == 'NTSC-U'
    assert game['developer'] == 'Nintendo'
    assert game['release'].isoformat() == '2006-11-19'
    assert (game['wifi'], game['input']) == (2, 4)
    assert set(game['descriptions']) == {'EN', 'ES', 'FR'}
    assert game['descriptions']['EN'] == ('Wii Sports', 'Play sports.')
    assert game['genres'] == ['Party', 'Sports']
    assert game['roms'] == [('1', 'ABCDEF12', 1234)]
    assert game['features'] == ['Nintendo Wi-Fi Connection']
    assert game['required'] == ['wiimote']
    assert game['optional'] == ['nunchuk']
    assert game['rating'] == ('ESRB', 'E')
    assert game['rating_contents'] == ['Mild Cartoon Violence']
    assert _count(Companie) == 1
    assert _count(JuegoDescripcion) == 4

    assert stats.as_dict()['added'] == 2


def test_import_xml_directly(tmp_path):
    xml = _write_xml(tmp_path / 'wiitdb.xml', _full_xml())

    stats = wiitdb_import.import_wiitdb(xml)

    assert stats.added == 2
    assert _catalogue('RPLE01')['name'] == 'Wii Play'


def test_reimporting_the_same_file_is_idempotent(tmp_path):
    archive = _write_zip(tmp_path / 'wiitdb.zip', _full_xml())
    wiitdb_import.import_wiitdb(archive)
    before = _catalogue('RSPE01')

    stats = wiitdb_import.import_wiitdb(archive)

    assert (stats.added, stats.updated, stats.skipped, stats.failed) == (
        0, 0, 2, 0)
    assert _catalogue('RSPE01') == before
    assert _count(JuegoDescripcion) == 4
    assert _count(Rom) == 1
    assert _count(Genero) == 2
    assert _count(OnlineFeatures) == 1
    assert _count(Accesorio) == 2
    assert _count(RatingType) == 1
    assert _count(RatingValue) == 1
    assert _count(RatingContent) == 1


def test_import_updates_changed_entries_without_duplicates(tmp_path):
    archive = _write_zip(tmp_path / 'wiitdb.zip', _xml(FULL_GAME))
    wiitdb_import.import_wiitdb(archive)

    updated_game = (
        FULL_GAME
        .replace('name="Wii Sports"', 'name="Wii Sports Resort"', 1)
        .replace('<title>Wii Sports</title>',
                 '<title>Wii Sports Resort</title>')
        .replace('<synopsis>Play sports.</synopsis>',
                 '<synopsis>Play sports with friends.</synopsis>')
        .replace('<genre>Sports, Party</genre>',
                 '<genre>Sports, Party, Fitness</genre>')
        .replace('players="2"', 'players="4"')
        .replace('</game>',
                 '  <rom version="2" name="Wii Sports Resort" size="99"'
                 ' crc="99999999" md5="" sha1=""/>\n</game>')
    )
    archive2 = _write_zip(tmp_path / 'wiitdb2.zip', _xml(updated_game))

    stats = wiitdb_import.import_wiitdb(archive2)

    assert (stats.total, stats.added, stats.updated, stats.skipped) == (
        1, 0, 1, 0)
    game = _catalogue('RSPE01')
    assert game['name'] == 'Wii Sports Resort'
    assert game['descriptions']['EN'][0] == 'Wii Sports Resort'
    assert game['descriptions']['EN'][1] == 'Play sports with friends.'
    assert game['wifi'] == 4
    assert game['genres'] == ['Fitness', 'Party', 'Sports']
    assert game['roms'] == [
        ('1', 'ABCDEF12', 1234), ('2', '99999999', 99)]
    assert _count(JuegoDescripcion) == 3
    assert _count(Rom) == 2


def test_duplicate_game_entries_keep_the_first_one(tmp_path):
    duplicate = (
        '<game name="First"><id>RDUP01</id></game>'
        '<game name="Second"><id>RDUP01</id></game>'
    )
    archive = _write_zip(tmp_path / 'wiitdb.zip', _xml(duplicate))

    stats = wiitdb_import.import_wiitdb(archive)

    assert (stats.total, stats.added, stats.skipped) == (2, 1, 1)
    assert _catalogue('RDUP01')['name'] == 'First'
    assert _count(JuegoWIITDB) == 1


def test_language_and_region_selection(tmp_path):
    archive = _write_zip(tmp_path / 'wiitdb.zip', _full_xml())

    stats = wiitdb_import.import_wiitdb(
        archive, languages=('en', 'es'), primary_language='ES',
        regions=('ntsc-u',))

    assert (stats.total, stats.added, stats.skipped) == (2, 1, 1)
    game = _catalogue('RSPE01')
    assert game['name'] == 'Wii Sports ES'
    assert set(game['descriptions']) == {'EN', 'ES'}
    assert _catalogue('RPLE01') is None


def test_primary_language_survives_a_narrower_language_filter(tmp_path):
    archive = _write_zip(tmp_path / 'wiitdb.zip', _xml(FULL_GAME))

    stats = wiitdb_import.import_wiitdb(
        archive, languages=('EN',), primary_language='ES')

    assert stats.added == 1
    game = _catalogue('RSPE01')
    assert game['name'] == 'Wii Sports ES'
    assert set(game['descriptions']) == {'EN'}


def test_missing_fields_are_tolerated_and_reported(tmp_path):
    games = (
        '<game name="No metadata"><id>RMISS1</id></game>'
        '<game name="Without id"><region>PAL</region></game>'
    )
    archive = _write_zip(tmp_path / 'wiitdb.zip', _xml(games))

    stats = wiitdb_import.import_wiitdb(archive)

    assert (stats.total, stats.added, stats.failed, stats.skipped) == (
        2, 1, 1, 0)
    assert stats.errors and 'without <id>' in stats.errors[0]
    game = _catalogue('RMISS1')
    assert game['name'] == 'No metadata'
    assert game['descriptions'] == {}
    assert game['genres'] == []


def test_zip_prefers_wiitdb_xml_member(tmp_path):
    path = tmp_path / 'multi.zip'
    with zipfile.ZipFile(path, 'w') as zipped:
        zipped.writestr('other.xml', _xml(FULL_GAME + PAL_GAME))
        zipped.writestr('wiitdb.xml', _xml(FULL_GAME))

    stats = wiitdb_import.import_wiitdb(str(path))

    assert stats.total == 1
    assert _catalogue('RSPE01') is not None
    assert _catalogue('RPLE01') is None


# --------------------------------------------------------------------------
# invalid input
# --------------------------------------------------------------------------

def test_corrupt_zip_is_rejected(tmp_path):
    path = tmp_path / 'wiitdb.zip'
    path.write_bytes(b'this is not a zip archive')

    with pytest.raises(WiiTdbValidationError):
        wiitdb_import.import_wiitdb(str(path))


def test_zip_without_xml_is_rejected(tmp_path):
    path = tmp_path / 'wiitdb.zip'
    with zipfile.ZipFile(path, 'w') as zipped:
        zipped.writestr('readme.txt', 'nothing here')

    with pytest.raises(WiiTdbValidationError):
        wiitdb_import.validate_wiitdb(str(path))


@pytest.mark.parametrize('content,message', [
    ('<datafile><WiiTDB version="1" games="1"><game></datafile>',
     'invalid XML'),
    ('<notdatafile></notdatafile>', 'unexpected root'),
    ('<datafile></datafile>', 'missing <WiiTDB>'),
    ('<datafile><WiiTDB version="x" games="1"/></datafile>',
     'invalid WiiTDB version'),
    ('<datafile><WiiTDB version="0" games="1"/></datafile>',
     'unsupported WiiTDB version'),
    ('<datafile><WiiTDB version="1" games="0"/></datafile>',
     'does not contain any <game>'),
    ('<datafile><WiiTDB version="1" games="2"/>'
     '<game><id>RONE01</id></game></datafile>', 'game count mismatch'),
])
def test_invalid_xml_is_rejected_before_writing(tmp_path, content, message):
    path = _write_xml(tmp_path / 'bad.xml', content)

    with pytest.raises(WiiTdbValidationError, match=message):
        wiitdb_import.import_wiitdb(path)
    assert _count(JuegoWIITDB) == 0


def test_count_mismatch_can_be_allowed(tmp_path):
    path = _write_xml(
        tmp_path / 'bad.xml',
        '<datafile><WiiTDB version="1" games="2"/>'
        '<game><id>RONE01</id></game></datafile>')

    stats = wiitdb_import.import_wiitdb(path, strict_count=False)

    assert stats.added == 1


def test_missing_file_is_rejected(tmp_path):
    with pytest.raises(WiiTdbValidationError):
        wiitdb_import.import_wiitdb(str(tmp_path / 'nope.zip'))


def test_failed_validation_keeps_the_existing_library(tmp_path):
    wiitdb_import.import_wiitdb(_write_zip(tmp_path / 'ok.zip', _full_xml()))
    before = _catalogue('RSPE01')

    with pytest.raises(WiiTdbValidationError):
        wiitdb_import.import_wiitdb(
            _write_xml(tmp_path / 'bad.xml', '<datafile>'))

    assert _catalogue('RSPE01') == before
    assert _count(JuegoWIITDB) == 2


# --------------------------------------------------------------------------
# download
# --------------------------------------------------------------------------

def test_download_retries_and_reports_network_errors(tmp_path):
    calls = []

    def failing_fetcher(url, destination, **kwargs):
        calls.append(url)
        raise OSError('network down')

    with pytest.raises(WiiTdbDownloadError):
        wiitdb_import.download_wiitdb(
            'http://example.invalid/wiitdb.zip',
            str(tmp_path / 'download.zip'), fetcher=failing_fetcher,
            retries=2, retry_delay=0)

    assert len(calls) == 3
    assert not (tmp_path / 'download.zip').exists()


def test_download_forwards_proxy_and_timeout(tmp_path):
    _write_zip(tmp_path / 'payload.zip', _full_xml())
    payload = (tmp_path / 'payload.zip').read_bytes()
    calls = []

    def fetcher(url, destination, **kwargs):
        calls.append((url, kwargs))
        with open(destination, 'wb') as handle:
            handle.write(payload)

    destination = tmp_path / 'download.zip'
    path = wiitdb_import.download_wiitdb(
        'http://example.invalid/wiitdb.zip', str(destination),
        fetcher=fetcher, proxy='http://127.0.0.1:3128', timeout=4.5)

    assert path == str(destination)
    assert destination.read_bytes() == payload
    assert calls[0][0] == 'http://example.invalid/wiitdb.zip'
    assert calls[0][1]['proxy'] == 'http://127.0.0.1:3128'
    assert calls[0][1]['timeout'] == 4.5
    # the downloaded archive can be imported right away
    assert wiitdb_import.import_wiitdb(path).added == 2


def test_download_can_be_cancelled(tmp_path):
    destination = tmp_path / 'download.zip'
    cancel = threading.Event()
    cancel.set()
    calls = []

    def fetcher(url, destination, **kwargs):
        calls.append(url)

    with pytest.raises(WiiTdbCancelled):
        wiitdb_import.download_wiitdb(
            'http://example.invalid/wiitdb.zip', str(destination),
            fetcher=fetcher, cancel=cancel)

    assert calls == []
    assert not destination.exists()


def test_update_downloads_and_imports(tmp_path):
    _write_zip(tmp_path / 'payload.zip', _full_xml())
    data = (tmp_path / 'payload.zip').read_bytes()

    def fetcher(url, destination, **kwargs):
        with open(destination, 'wb') as handle:
            handle.write(data)

    stats = wiitdb_import.update_wiitdb(
        'http://example.invalid/wiitdb.zip', fetcher=fetcher,
        languages=('EN',), primary_language='EN')

    assert stats.added == 2
    game = _catalogue('RSPE01')
    assert game['name'] == 'Wii Sports'
    assert set(game['descriptions']) == {'EN'}


def test_network_failure_keeps_the_existing_library(tmp_path):
    wiitdb_import.import_wiitdb(_write_zip(tmp_path / 'ok.zip', _full_xml()))

    def failing_fetcher(url, destination, **kwargs):
        raise OSError('offline')

    with pytest.raises(WiiTdbDownloadError):
        wiitdb_import.update_wiitdb(
            'http://example.invalid/wiitdb.zip', fetcher=failing_fetcher,
            retries=0)

    assert _count(JuegoWIITDB) == 2


# --------------------------------------------------------------------------
# progress, cancellation and rollback
# --------------------------------------------------------------------------

def test_progress_reports_every_stage(tmp_path):
    _write_zip(tmp_path / 'payload.zip', _full_xml())
    data = (tmp_path / 'payload.zip').read_bytes()

    def fetcher(url, destination, **kwargs):
        with open(destination, 'wb') as handle:
            handle.write(data)

    events = []
    wiitdb_import.update_wiitdb(
        'http://example.invalid/wiitdb.zip', fetcher=fetcher,
        on_progress=lambda stage, current, total: events.append(
            (stage, current, total)))

    stages = [stage for stage, _current, _total in events]
    assert stages[0] == 'download'
    assert [stages.index(stage) for stage in
            ('extract', 'validate', 'import', 'commit')] == sorted(
                stages.index(stage) for stage in
                ('extract', 'validate', 'import', 'commit'))
    imports = [event for event in events if event[0] == 'import']
    assert imports[-1] == ('import', 2, 2)
    assert events[-1] == ('commit', 1, 1)


def test_cancel_before_import_changes_nothing(tmp_path):
    path = _write_xml(tmp_path / 'wiitdb.xml', _full_xml())
    cancel = threading.Event()
    cancel.set()

    with pytest.raises(WiiTdbCancelled):
        wiitdb_import.import_wiitdb(path, cancel=cancel)

    assert _count(JuegoWIITDB) == 0


def test_cancel_during_import_rolls_the_transaction_back(tmp_path):
    archive = _write_zip(tmp_path / 'wiitdb.zip', _full_xml())
    cancel = threading.Event()

    def on_progress(stage, current, total):
        if stage == 'import' and current >= 1:
            cancel.set()

    with pytest.raises(WiiTdbCancelled):
        wiitdb_import.import_wiitdb(
            archive, cancel=cancel, on_progress=on_progress)

    assert _count(JuegoWIITDB) == 0
    assert _count(JuegoDescripcion) == 0


def test_commit_failure_rolls_the_whole_import_back(tmp_path):
    wiitdb_import.import_wiitdb(_write_zip(tmp_path / 'ok.zip', _full_xml()))
    before = _catalogue('RSPE01')

    class _FailingSession(Session):
        def commit(self):
            raise RuntimeError('commit failed')

    factory = sessionmaker(
        bind=wiitdb_import.wiitdb_schema.db, class_=_FailingSession)
    changed = _write_zip(
        tmp_path / 'changed.zip',
        _xml(FULL_GAME.replace('Wii Sports', 'Changed')))

    with pytest.raises(WiiTdbImportError):
        wiitdb_import.import_wiitdb(changed, session_factory=factory)

    assert _catalogue('RSPE01') == before
    assert _count(JuegoWIITDB) == 2
