#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Table model backing the game list.

Filtering is done in memory: the full library is loaded once per refresh and
the model narrows it down by partition and search text.
'''

import os

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap

from wiithon_ng.core import config

ICON_WIDTH = 32
ICON_HEIGHT = 44
PLACEHOLDER_IMAGE = os.path.join(
    config.WIITHON_FILES_RESOURCES_IMAGENES, 'caratula.png')


class GameTableModel(QAbstractTableModel):
    '''Game rows with in-memory filtering, sorting and a cover icon cache.'''

    HEADERS = ('Title', 'ID', 'Size', 'Partition')

    SORT_KEYS = (
        lambda game: (game.title or '').lower(),
        lambda game: (game.idgame or '').lower(),
        lambda game: game.size_gb,
        lambda game: (game.device or '').lower(),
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

    def _matches(self, game):
        '''Whether one game passes the partition and text filters.'''
        if self._device and game.device != self._device:
            return False
        if not self._text:
            return True
        return (self._text in game.title.lower()
                or self._text in game.idgame.lower())

    def _rebuild(self):
        rows = [game for game in self._games if self._matches(game)]
        if self._release_order:
            # Newest release first, games without WIITDB date at the bottom;
            # titles stay alphabetical inside both groups.
            rows.sort(key=lambda game: (
                (game.title or '').lower(), game.idgame))
            rows.sort(
                key=lambda game: (
                    self._release_dates.get(game.idgame, '') != '',
                    self._release_dates.get(game.idgame, '')),
                reverse=True)
        elif 0 <= self._sort_column < len(self.SORT_KEYS):
            rows.sort(
                key=self.SORT_KEYS[self._sort_column],
                reverse=self._sort_order == Qt.SortOrder.DescendingOrder)
        self._rows = rows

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
        game = self._rows[index.row()]
        column = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            return (
                game.title,
                game.idgame,
                '%.2f GB' % game.size_gb,
                game.device,
            )[column]

        if role == Qt.ItemDataRole.DecorationRole and column == 0:
            return self._icon(game)

        if role == Qt.ItemDataRole.TextAlignmentRole and column == 2:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter

        if role == Qt.ItemDataRole.ToolTipRole:
            return '%s\n%s · %.2f GB\n%s' % (
                game.title, game.idgame, game.size_gb, game.device)

        if role == Qt.ItemDataRole.UserRole:
            return game

        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal \
                and role == Qt.ItemDataRole.DisplayRole \
                and 0 <= section < len(self.HEADERS):
            return self._header_label(section)
        return None

    def _header_label(self, section):
        '''Translated column title (explicit tr() calls for lupdate).'''
        labels = (
            self.tr('Title'),
            self.tr('ID'),
            self.tr('Size'),
            self.tr('Partition'),
        )
        return labels[section]

    # ------------------------------------------------------------- cover cache

    def _icon(self, game):
        '''Cached cover first, then the legacy cover folder, else a placeholder.

        A missing image never blocks the paint: the placeholder is returned and
        `CoverService.request()` queues the download for the worker pool.
        '''
        idgame = (game.idgame or '').strip()
        path = ''
        if self._covers is not None and idgame:
            path = self._covers.cached_path(idgame, 'front')
        if not path:
            path = game.cover_path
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
        for row, game in enumerate(self._rows):
            if game.idgame != idgame:
                continue
            index = self.index(row, 0)
            self.dataChanged.emit(
                index, index,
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
