#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Data access layer for the PySide6 front-end.

Only the GTK-free business modules are imported, so this module can be used
without PyGObject installed. Every public function opens its own SQLAlchemy
session (sessions are not shared between the UI and worker threads) and
returns plain dataclasses, keeping ORM objects out of the Qt layer.
'''

import os
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy.orm import sessionmaker

import config
import util
from wiitdb_schema import Juego, JuegoDescripcion, JuegoWIITDB, Particion

_engine = util.getBDD()
_Session = sessionmaker(bind=_engine, expire_on_commit=False)

COVER_DIRS = (
    config.HOME_WIITHON_CARATULAS_3D,
    config.HOME_WIITHON_CARATULAS,
    config.HOME_WIITHON_CARATULAS_TOTAL,
)


@dataclass(frozen=True)
class PartitionInfo:
    device: str
    kind: str
    used_gb: float
    free_gb: float
    total_gb: float
    vendor: str
    games: int = 0

    @property
    def title(self):
        return self.vendor.strip() or self.device

    @property
    def usage(self):
        return 0.0 if self.total_gb <= 0 else self.used_gb / self.total_gb


@dataclass(frozen=True)
class GameInfo:
    idgame: str
    title: str
    size_gb: float
    device: str
    cover_path: str = ''


@dataclass(frozen=True)
class GameDetails:
    game: GameInfo
    region: str = ''
    developer: str = ''
    publisher: str = ''
    release: str = ''
    genres: str = ''
    players: str = ''
    synopsis: str = ''


@contextmanager
def _session():
    session = _Session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _run(command, timeout=60):
    '''Run a shell command, returning (returncode, output lines).'''
    try:
        proceso = subprocess.run(command, shell=True, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, timeout=timeout,
                                 universal_newlines=True, errors='replace')
    except (OSError, subprocess.SubprocessError):
        return 1, []
    lineas = [linea.strip() for linea in proceso.stdout.splitlines() if linea.strip()]
    return proceso.returncode, lineas


def _to_gb(valor):
    texto = util.decode(str(valor)).replace(',', '.').replace('G', '').strip()
    try:
        return float(texto)
    except ValueError:
        return 0.0


def _cachos(linea):
    return [cacho.strip() for cacho in linea.split(config.SEPARADOR)]


def _cover_path(idgame):
    for carpeta in COVER_DIRS:
        ruta = os.path.join(carpeta, '%s.png' % idgame)
        if os.path.exists(ruta):
            return ruta
    return ''


def detect_partitions():
    '''Ask the bundled detector script which WBFS/FAT32 partitions exist.'''
    _, lineas = _run(config.DETECTOR_WBFS, timeout=30)
    detectadas = []
    for linea in lineas:
        if '/dev/' not in linea:
            continue
        cachos = _cachos(linea)
        if len(cachos) < 6:
            continue
        detectadas.append(PartitionInfo(
            device=cachos[0],
            kind=cachos[1],
            used_gb=_to_gb(cachos[2]),
            free_gb=_to_gb(cachos[3]),
            total_gb=_to_gb(cachos[4]),
            vendor=cachos[5],
        ))
    return detectadas


def load_partitions():
    with _session() as session:
        particiones = session.query(Particion).order_by(Particion.device).all()
        return [
            PartitionInfo(
                device=p.device,
                kind=p.tipo or '',
                used_gb=p.usado or 0.0,
                free_gb=p.libre or 0.0,
                total_gb=p.total or 0.0,
                vendor=p.fabricante or '',
                games=session.query(Juego).filter(Juego.idParticion == p.idParticion).count(),
            )
            for p in particiones
        ]


def load_games(device=None):
    with _session() as session:
        consulta = session.query(Juego)
        if device:
            consulta = consulta.join(Particion).filter(Particion.device == device)
        return [
            GameInfo(
                idgame=juego.idgame or '',
                title=juego.title or '',
                size_gb=juego.size or 0.0,
                device=juego.particion.device if juego.particion else '',
                cover_path=_cover_path(juego.idgame),
            )
            for juego in consulta.order_by(Juego.title).all()
        ]


def load_details(game):
    '''Combine database metadata and the matching WIITDB entry for one game.'''
    with _session() as session:
        info = session.query(JuegoWIITDB).filter(JuegoWIITDB.idgame == game.idgame).first()
        if info is None:
            return GameDetails(game=game)

        generos = ', '.join(g.nombre for g in info.genero) if info.genero else ''
        jugadores = ''
        if info.input_players:
            jugadores = '%d' % info.input_players
            if info.wifi_players:
                jugadores += ' (+%d online)' % info.wifi_players

        sinopsis = ''
        descripcion = session.query(JuegoDescripcion)\
            .filter_by(idJuegoWIITDB=info.idJuegoWIITDB).first()
        if descripcion is not None:
            sinopsis = descripcion.synopsis or ''

        return GameDetails(
            game=game,
            region=info.region or '',
            developer=info.developer or '',
            publisher=info.publisher or '',
            release=info.fecha_lanzamiento.strftime('%Y-%m-%d') if info.fecha_lanzamiento else '',
            genres=generos,
            players=jugadores,
            synopsis=sinopsis,
        )


def sync_library():
    '''Refresh partitions and their game lists from the detected hardware.

    The database is only pruned when at least one partition was detected, so
    running on a machine without WBFS hardware never wipes an existing library.
    Returns (refreshed, partitions, games).
    '''
    detectadas = detect_partitions()
    if not detectadas:
        return False, load_partitions(), load_games()

    with _session() as session:
        dispositivos = {info.device for info in detectadas}

        for particion in session.query(Particion).all():
            if particion.device not in dispositivos:
                session.query(Juego).filter(Juego.idParticion == particion.idParticion).delete()
                session.delete(particion)

        for info in detectadas:
            particion = session.query(Particion).filter(Particion.device == info.device).first()
            if particion is None:
                particion = Particion([
                    info.device, info.kind or 'wbfs',
                    '%sG' % info.used_gb, '%sG' % info.free_gb,
                    '%sG' % info.total_gb, info.vendor, '',
                ])
                session.add(particion)
            else:
                particion.tipo = info.kind or 'wbfs'
                particion.usado = info.used_gb
                particion.libre = info.free_gb
                particion.total = info.total_gb
                particion.fabricante = info.vendor
            session.flush()

            codigo, lineas = _run('%s -p %s ls' % (config.WBFS_APP, info.device))
            if codigo != 0:
                continue

            session.query(Juego).filter(Juego.idParticion == particion.idParticion).delete()
            for linea in lineas:
                try:
                    juego = Juego(_cachos(linea))
                except (util.SintaxisInvalida, ValueError):
                    continue
                juego.particion = particion
                session.add(juego)
            session.flush()

    return True, load_partitions(), load_games()
