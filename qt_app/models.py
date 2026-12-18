#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Table model backing the game list.

Filtering is done in memory: the full library is loaded once per refresh and
the model narrows it down by partition and search text.
'''

import os

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap

import config

ICON_WIDTH = 32
ICON_HEIGHT = 44
PLACEHOLDER_IMAGE = os.path.join(
    config.WIITHON_FILES_RECURSOS_IMAGENES, 'caratula.png')


class GameTableModel(QAbstractTableModel):

    HEADERS = ('Title', 'ID', 'Size', 'Partition')

    SORT_KEYS = (
        lambda juego: (juego.title or '').lower(),
        lambda juego: (juego.idgame or '').lower(),
        lambda juego: juego.size_gb,
        lambda juego: (juego.device or '').lower(),
    )

    def __init__(self, parent=None, covers=None):
        super().__init__(parent)
        self._games = []
        self._rows = []
        self._text = ''
        self._device = ''
        self._icons = {}
        self._covers = covers
        self._placeholder = None
        self._sort_column = 0
        self._sort_order = Qt.SortOrder.AscendingOrder
        self._release_dates = {}
        self._release_order = False

    # ---------------------------------------------------------------- filters

    def set_games(self, games):
        self.beginResetModel()
        self._games = list(games)
        self._rebuild()
        self.endResetModel()

    def set_text_filter(self, text):
        self.beginResetModel()
        self._text = (text or '').strip().lower()
        self._rebuild()
        self.endResetModel()

    def set_device_filter(self, device):
        self.beginResetModel()
        self._device = device or ''
        self._rebuild()
        self.endResetModel()

    def game_at(self, row):
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def _rebuild(self):
        filas = [
            juego for juego in self._games
            if (not self._device or juego.device == self._device)
            and (not self._text
                 or self._text in juego.title.lower()
                 or self._text in juego.idgame.lower())
        ]
        if self._release_order:
            # Newest release first, games without WIITDB date at the bottom;
            # titles stay alphabetical inside both groups.
            filas.sort(key=lambda juego: (
                (juego.title or '').lower(), juego.idgame))
            filas.sort(
                key=lambda juego: (
                    self._release_dates.get(juego.idgame, '') != '',
                    self._release_dates.get(juego.idgame, '')),
                reverse=True)
        elif 0 <= self._sort_column < len(self.SORT_KEYS):
            filas.sort(
                key=self.SORT_KEYS[self._sort_column],
                reverse=self._sort_order == Qt.SortOrder.DescendingOrder)
        self._rows = filas

    def set_release_dates(self, dates):
        '''Release dates (IDGAME -> ``YYYY-MM-DD``) used by the date order.'''
        self.beginResetModel()
        self._release_dates = dict(dates or {})
        self._rebuild()
        self.endResetModel()

    def set_start_order(self, mode):
        '''Apply the ``ORDEN_INICIAL`` preference: ``date`` or ``name``.

        A header click always falls back to plain column sorting through
        `sort()`, so this only controls the startup order.
        '''
        self.beginResetModel()
        self._release_order = mode == 'date'
        self._sort_column = 0
        self._sort_order = (Qt.SortOrder.DescendingOrder
                            if self._release_order
                            else Qt.SortOrder.AscendingOrder)
        self._rebuild()
        self.endResetModel()

    def sort(self, column, order=Qt.SortOrder.AscendingOrder):
        if not 0 <= column < len(self.HEADERS):
            return
        self.beginResetModel()
        self._release_order = False
        self._sort_column = column
        self._sort_order = order
        self._rebuild()
        self.endResetModel()

    # ------------------------------------------------------- Qt model plumbing

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        juego = self._rows[index.row()]
        columna = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            return (
                juego.title,
                juego.idgame,
                '%.2f GB' % juego.size_gb,
                juego.device,
            )[columna]

        if role == Qt.ItemDataRole.DecorationRole and columna == 0:
            return self._icon(juego)

        if role == Qt.ItemDataRole.TextAlignmentRole and columna == 2:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

        if role == Qt.ItemDataRole.ToolTipRole:
            return '%s\n%s · %.2f GB\n%s' % (
                juego.title, juego.idgame, juego.size_gb, juego.device)

        if role == Qt.ItemDataRole.UserRole:
            return juego

        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal \
                and role == Qt.ItemDataRole.DisplayRole \
                and 0 <= section < len(self.HEADERS):
            return self._header_label(section)
        return None

    def _header_label(self, section):
        '''Translated column title (explicit tr() calls for lupdate).'''
        etiquetas = (
            self.tr('Title'),
            self.tr('ID'),
            self.tr('Size'),
            self.tr('Partition'),
        )
        return etiquetas[section]

    # ------------------------------------------------------------- cover cache

    def _icon(self, juego):
        '''Cached cover first, then the legacy cover folder, else a placeholder.

        A missing image never blocks the paint: the placeholder is returned and
        `CoverService.request()` queues the download for the worker pool.
        '''
        idgame = (juego.idgame or '').strip()
        path = ''
        if self._covers is not None and idgame:
            path = self._covers.cached_path(idgame, 'front')
        if not path:
            path = juego.cover_path
        if path:
            icon = self._load_icon(path)
            if icon is not None:
                return icon
        if self._covers is not None and idgame:
            self._covers.request(idgame, 'front')
        return self._placeholder_icon()

    def _load_icon(self, path):
        if path not in self._icons:
            pixmap = QPixmap(path)
            if pixmap.isNull():
                self._icons[path] = None
            else:
                self._icons[path] = QIcon(pixmap.scaled(
                    ICON_WIDTH, ICON_HEIGHT,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation))
        return self._icons[path]

    def _placeholder_icon(self):
        if self._placeholder is None:
            pixmap = QPixmap(PLACEHOLDER_IMAGE)
            if pixmap.isNull():
                pixmap = QPixmap(ICON_WIDTH, ICON_HEIGHT)
                pixmap.fill(QColor('#eceef5'))
            self._placeholder = QIcon(pixmap.scaled(
                ICON_WIDTH, ICON_HEIGHT,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        return self._placeholder

    def refresh_cover(self, idgame):
        '''Repaint one row after its cached artwork changed.'''
        self._icons.clear()
        for fila, juego in enumerate(self._rows):
            if juego.idgame != idgame:
                continue
            indice = self.index(fila, 0)
            self.dataChanged.emit(
                indice, indice,
                [Qt.ItemDataRole.DecorationRole,
                 Qt.ItemDataRole.ToolTipRole])

    def refresh_all_covers(self):
        '''Drop every cached icon (e.g. after the cover settings changed).'''
        self._icons.clear()
        if not self._rows:
            return
        self.dataChanged.emit(
            self.index(0, 0), self.index(len(self._rows) - 1, 0),
            [Qt.ItemDataRole.DecorationRole, Qt.ItemDataRole.ToolTipRole])
