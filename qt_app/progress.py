#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Output parsing and progress values for background tasks.

The bundled helpers (``wiithon_wrapper``, ``wiithon_wbfs_file`` and
``wiithon_wwt``) answer with ``;@;`` separated records, while long running
commands print free-form text where a percentage can sometimes be recovered.
Both parsers live here, free of GTK and SQLAlchemy imports, so task workers
and tests can use them on their own.
'''

import re
from dataclasses import dataclass

# Mirrors config.SEPARADOR.  The literal is repeated because importing config
# pulls in util, which imports GTK through gi_compat.
SEPARATOR = ';@;'

_PERCENT = re.compile(r'(?<![\d.])(\d{1,3}(?:[.,]\d+)?)\s*%')


class MalformedOutput(ValueError):
    '''A tool printed a record that does not follow the expected format.'''


@dataclass(frozen=True)
class DiskUsage:
    used_gb: float
    free_gb: float
    total_gb: float


@dataclass(frozen=True)
class GameRecord:
    idgame: str
    title: str
    size_gb: float


@dataclass(frozen=True)
class Progress:
    percent: float
    message: str = ''


def split_fields(line):
    '''Split one ``;@;`` record into stripped fields.'''
    return [field.strip() for field in line.split(SEPARATOR)]


def _number(text):
    limpio = text.strip().replace(',', '.')
    if limpio.lower().endswith('g'):
        limpio = limpio[:-1]
    return float(limpio)


def parse_df(text):
    '''Parse the single line printed by ``<wrapper> -p <device> df``.'''
    campos = split_fields(text)
    if len(campos) != 3:
        raise MalformedOutput('df expected 3 fields, got %d: %r'
                              % (len(campos), text))
    try:
        return DiskUsage(*(_number(campo) for campo in campos))
    except ValueError as error:
        raise MalformedOutput('df field is not a number: %r' % text) from error


def parse_game_line(line):
    '''Parse one ``<wrapper> -p <device> ls`` record.'''
    campos = split_fields(line)
    if len(campos) != 3:
        raise MalformedOutput('ls expected 3 fields, got %d: %r'
                              % (len(campos), line))
    try:
        tamano = _number(campos[2])
    except ValueError as error:
        raise MalformedOutput('ls size is not a number: %r' % line) from error
    return GameRecord(idgame=campos[0], title=campos[1], size_gb=tamano)


def parse_ls(lines):
    '''Parse a full ``ls`` listing, skipping records with a broken format.

    A listing that succeeds but contains garbage must not abort the refresh;
    the caller keeps whatever could be parsed.  Callers that need to know a
    listing failed should look at the command exit code, not at this list.
    '''
    juegos = []
    for linea in lines:
        if not linea.strip():
            continue
        try:
            juegos.append(parse_game_line(linea))
        except MalformedOutput:
            continue
    return juegos


def _parse_tool_record(texto):
    '''Parse the progress record the bundled copy helpers print.

    ``wiithon_wrapper`` (libwbfs) and ``wiithon_wbfs_file`` write
    ``<percent>;@;<hours>;@;<minutes>;@;<seconds>`` while a copy runs and
    ``FIN;@;<h>;@;<m>;@;<s>`` when it ends.  ``wiithon_wdf2iso`` and
    ``wiithon_iso2wdf`` print the same numeric record with ``-P``.  ``ls``
    and ``df`` records are not 4 fields or do not start with a number, so
    they never match here.
    '''
    campos = split_fields(texto)
    if len(campos) != 4:
        return None
    primero = campos[0]
    if primero.upper() == 'FIN':
        return Progress(percent=100.0, message=texto)
    try:
        valor = float(primero.replace(',', '.'))
    except ValueError:
        return None
    if not 0.0 <= valor <= 100.0:
        return None
    return Progress(percent=valor, message=texto)


def parse_progress(line):
    '''Best-effort extraction of a percentage from one output line.

    Returns ``None`` when the line carries no percentage.  Both a ``NN%``
    token and the ``;@;`` record printed by the bundled helpers are accepted.
    Values are clamped to 0..100 because a few tools print transient values
    above 100 while finishing a copy.
    '''
    texto = line.strip()
    if not texto:
        return None
    registro = _parse_tool_record(texto)
    if registro is not None:
        return registro
    encontrado = _PERCENT.search(texto)
    if encontrado is None:
        return None
    try:
        valor = float(encontrado.group(1).replace(',', '.'))
    except ValueError:
        return None
    return Progress(percent=max(0.0, min(100.0, valor)), message=texto)
