#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Table model backing the game list.

Filtering is done in memory: the full library is loaded once per refresh and
the model narrows it down by partition and search text.
'''

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QIcon, QPixmap

ICON_WIDTH = 32
ICON_HEIGHT = 44


class GameTableModel(QAbstractTableModel):

    HEADERS = ('Title', 'ID', 'Size', 'Partition')

    def __init__(self, parent=None):
        super().__init__(parent)
        self._games = []
        self._rows = []
        self._text = ''
        self._device = ''
        self._icons = {}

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
        self._rows = [
            juego for juego in self._games
            if (not self._device or juego.device == self._device)
            and (not self._text
                 or self._text in juego.title.lower()
                 or self._text in juego.idgame.lower())
        ]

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
            return self._icon(juego.cover_path)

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
            return self.HEADERS[section]
        return None

    # ------------------------------------------------------------- cover cache

    def _icon(self, ruta):
        if not ruta:
            return None
        if ruta not in self._icons:
            pixmap = QPixmap(ruta)
            if pixmap.isNull():
                self._icons[ruta] = None
            else:
                self._icons[ruta] = QIcon(pixmap.scaled(
                    ICON_WIDTH, ICON_HEIGHT,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation))
        return self._icons[ruta]
