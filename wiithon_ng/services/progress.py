#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Output parsing and progress values for background tasks.

The retired bundled helpers answered with ``;@;`` separated records (the format
the detection scripts still print), while long running commands print
free-form text where a percentage can sometimes be recovered.  Both parsers
live here, free of GTK and SQLAlchemy imports, so task workers and tests can
use them on their own.
'''

import re
from dataclasses import dataclass
from typing import Iterable, List, Optional

# Mirrors config.SEPARADOR.  The literal is repeated because importing config
# pulls in util, which imports GTK through gi_compat.
SEPARATOR = ';@;'

_PERCENT = re.compile(r'(?<![\d.])(\d{1,3}(?:[.,]\d+)?)\s*%')

# Field counts of the ``df``/``ls`` records and of the copy record
# (percent, hours, minutes, seconds).
_POSITIONAL_FIELDS = 3
_PROGRESS_FIELDS = 4


class MalformedOutput(ValueError):
    '''A tool printed a record that does not follow the expected format.'''


@dataclass(frozen=True)
class DiskUsage:
    '''Used, free and total size of one partition, in gigabytes.'''

    used_gb: float
    free_gb: float
    total_gb: float


@dataclass(frozen=True)
class GameRecord:
    '''One game listed by ``<wrapper> -p <device> ls``.'''

    idgame: str
    title: str
    size_gb: float


@dataclass(frozen=True)
class Progress:
    '''Completion percentage, output line and optional byte counters.

    ``bytes_done``/``bytes_total`` are filled by the chunked FAT32 copies so
    the task log can report throughput; percentage-only helpers leave them
    as None.
    '''

    percent: float
    message: str = ''
    bytes_done: Optional[int] = None
    bytes_total: Optional[int] = None


def split_fields(line: str) -> List[str]:
    '''Split one ``;@;`` record into stripped fields.'''
    return [field.strip() for field in line.split(SEPARATOR)]


def _number(text: str) -> float:
    '''Parse one size field, accepting a decimal comma and a trailing ``G``.'''
    number = text.strip().replace(',', '.')
    if number.lower().endswith('g'):
        number = number[:-1]
    return float(number)


def _split_record(line: str, expected: int, label: str) -> List[str]:
    '''Split *line* and require exactly *expected* fields.'''
    fields = split_fields(line)
    if len(fields) != expected:
        raise MalformedOutput('%s expected %d fields, got %d: %r'
                              % (label, expected, len(fields), line))
    return fields


def parse_df(text: str) -> DiskUsage:
    '''Parse the single line printed by ``<wrapper> -p <device> df``.'''
    fields = _split_record(text, _POSITIONAL_FIELDS, 'df')
    try:
        return DiskUsage(*(_number(field) for field in fields))
    except ValueError as error:
        raise MalformedOutput('df field is not a number: %r' % text) from error


def parse_game_line(line: str) -> GameRecord:
    '''Parse one ``<wrapper> -p <device> ls`` record.'''
    fields = _split_record(line, _POSITIONAL_FIELDS, 'ls')
    try:
        size_gb = _number(fields[2])
    except ValueError as error:
        raise MalformedOutput('ls size is not a number: %r' % line) from error
    return GameRecord(idgame=fields[0], title=fields[1], size_gb=size_gb)


def parse_ls(lines: Iterable[str]) -> List[GameRecord]:
    '''Parse a full ``ls`` listing, skipping records with a broken format.

    A listing that succeeds but contains garbage must not abort the refresh;
    the caller keeps whatever could be parsed.  Callers that need to know a
    listing failed should look at the command exit code, not at this list.
    '''
    games = []
    for line in lines:
        if not line.strip():
            continue
        try:
            games.append(parse_game_line(line))
        except MalformedOutput:
            continue
    return games


def _parse_tool_record(text: str) -> Optional[Progress]:
    '''Parse the progress record the bundled copy helpers print.

    ``wiithon_wrapper`` (libwbfs) and ``wiithon_wbfs_file`` write
    ``<percent>;@;<hours>;@;<minutes>;@;<seconds>`` while a copy runs and
    ``FIN;@;<h>;@;<m>;@;<s>`` when it ends.  ``wiithon_wdf2iso`` and
    ``wiithon_iso2wdf`` print the same numeric record with ``-P``.  ``ls``
    and ``df`` records are not 4 fields or do not start with a number, so
    they never match here.
    '''
    fields = split_fields(text)
    if len(fields) != _PROGRESS_FIELDS:
        return None
    first = fields[0]
    if first.upper() == 'FIN':
        return Progress(percent=100.0, message=text)
    try:
        value = float(first.replace(',', '.'))
    except ValueError:
        return None
    if not 0.0 <= value <= 100.0:
        return None
    return Progress(percent=value, message=text)


def parse_progress(line: str) -> Optional[Progress]:
    '''Best-effort extraction of a percentage from one output line.

    Returns ``None`` when the line carries no percentage.  Both a ``NN%``
    token and the ``;@;`` record printed by the bundled helpers are accepted.
    Values are clamped to 0..100 because a few tools print transient values
    above 100 while finishing a copy.
    '''
    text = line.strip()
    if not text:
        return None
    record = _parse_tool_record(text)
    if record is not None:
        return record
    match = _PERCENT.search(text)
    if match is None:
        return None
    try:
        value = float(match.group(1).replace(',', '.'))
    except ValueError:
        return None
    return Progress(percent=max(0.0, min(100.0, value)), message=text)
