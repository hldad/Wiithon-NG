#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Main window of the PySide6 front-end.

Layout: partition sidebar on the left, game list with search in the middle and
a details panel on the right. Refresh work runs in a worker thread so the UI
stays responsive while drives are probed.
'''

import os

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QSplitter, QStackedWidget,
    QTableView, QToolBar, QVBoxLayout, QWidget,
)

import config
from qt_app import repository
from qt_app.models import GameTableModel
from qt_app.settings_dialog import SettingsDialog

APP_TITLE = 'Wiithon'

DEVICE_PREF = 'device_seleccionado'
COLUMN_WIDTHS_PREF = 'qt_column_widths'
COLUMN_WIDTHS_COLUMNS = (1, 2, 3)
DEFAULT_COLUMN_WIDTHS = (95, 90, 130)


class RefreshWorker(QObject):
    '''Probe drives and reload the library, away from the GUI thread.'''

    finished = Signal(bool, object, object)
    failed = Signal(str)

    def run(self):
        try:
            refreshed, particiones, juegos = repository.sync_library()
        except Exception as error:  # noqa: BLE001 - report any failure to the UI
            self.failed.emit(str(error))
            return
        self.finished.emit(refreshed, particiones, juegos)


class MainWindow(QMainWindow):

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(980, 620)
        self.resize(1180, 760)
        self.setWindowIcon(self._app_icon())

        self._games = []
        self._partitions = []
        self._thread = None
        self._worker = None
        self._close_pending = False
        self._restoring_columns = False
        self._remembered_device = repository.get_preference(DEVICE_PREF, '')

        self.model = GameTableModel(self)

        self._columns_timer = QTimer(self)
        self._columns_timer.setSingleShot(True)
        self._columns_timer.setInterval(400)
        self._columns_timer.timeout.connect(self._save_column_widths)

        self._build_actions()
        self._build_central()
        self._build_status_bar()
        self._restore_column_widths()

        if repository.get_preference('init_minimize', 'False') == 'True':
            self.setWindowState(
                self.windowState() | Qt.WindowState.WindowMaximized)

        QTimer.singleShot(0, self.refresh_library)

    # ------------------------------------------------------------------ setup

    def _app_icon(self):
        ruta = config.ICONO
        if os.path.exists(ruta):
            from PySide6.QtGui import QIcon
            return QIcon(ruta)
        return self.windowIcon()

    def _build_actions(self):
        self.refresh_action = QAction(self.tr('Refresh'), self)
        self.refresh_action.setShortcut(QKeySequence('F5'))
        self.refresh_action.setToolTip(
            self.tr('Rescan drives and reload the library'))
        self.refresh_action.triggered.connect(self.refresh_library)

        self.add_action = QAction(self.tr('Add ISO…'), self)
        self.add_action.setToolTip(self.tr('Not available yet (milestone M3)'))
        self.add_action.setEnabled(False)

        self.extract_action = QAction(self.tr('Extract'), self)
        self.extract_action.setToolTip(
            self.tr('Not available yet (milestone M3)'))
        self.extract_action.setEnabled(False)

        self.settings_action = QAction(self.tr('Settings…'), self)
        self.settings_action.setToolTip(self.tr('Configure Wiithon'))
        self.settings_action.triggered.connect(self._show_settings)

        about = QAction(self.tr('About'), self)
        about.triggered.connect(self._show_about)

        quit_action = QAction(self.tr('Quit'), self)
        quit_action.setShortcut(QKeySequence('Ctrl+Q'))
        quit_action.triggered.connect(self.close)

        menu_archivo = self.menuBar().addMenu(self.tr('File'))
        menu_archivo.addAction(self.refresh_action)
        menu_archivo.addSeparator()
        menu_archivo.addAction(self.settings_action)
        menu_archivo.addSeparator()
        menu_archivo.addAction(quit_action)

        menu_ayuda = self.menuBar().addMenu(self.tr('Help'))
        menu_ayuda.addAction(about)

    def _build_toolbar(self):
        barra = QToolBar(self.tr('Main'), self)
        barra.setObjectName('mainToolbar')
        barra.setMovable(False)
        barra.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)

        marca = QLabel(APP_TITLE)
        marca.setObjectName('brand')
        barra.addWidget(marca)

        barra.addAction(self.refresh_action)
        barra.addAction(self.add_action)
        barra.addAction(self.extract_action)

        espaciador = QWidget()
        espaciador.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        barra.addWidget(espaciador)

        self.search = QLineEdit()
        self.search.setObjectName('searchBox')
        self.search.setPlaceholderText(self.tr('Search title or ID…'))
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(self._on_search_changed)
        barra.addWidget(self.search)

        self.addToolBar(barra)
        return barra

    def _build_central(self):
        self._build_toolbar()

        central = QWidget()
        central.setObjectName('central')
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        divisor = QSplitter(Qt.Orientation.Horizontal)
        divisor.setObjectName('mainSplitter')
        divisor.setChildrenCollapsible(False)
        divisor.addWidget(self._build_sidebar())
        divisor.addWidget(self._build_content())
        divisor.addWidget(self._build_details())
        divisor.setStretchFactor(0, 0)
        divisor.setStretchFactor(1, 1)
        divisor.setStretchFactor(2, 0)
        divisor.setSizes([250, 620, 320])

        layout.addWidget(divisor)
        self.setCentralWidget(central)

    def _build_sidebar(self):
        panel = QWidget()
        panel.setObjectName('sidebar')
        panel.setMinimumWidth(210)
        panel.setMaximumWidth(320)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 18, 14, 14)
        layout.setSpacing(10)

        titulo = QLabel(self.tr('LIBRARY'))
        titulo.setObjectName('sectionTitle')
        layout.addWidget(titulo)

        self.sidebar_list = QListWidget()
        self.sidebar_list.setObjectName('sidebarList')
        self.sidebar_list.setFrameShape(QFrame.Shape.NoFrame)
        self.sidebar_list.currentRowChanged.connect(self._on_partition_changed)
        layout.addWidget(self.sidebar_list, 1)

        self.sidebar_hint = QLabel(
            self.tr('Connect a WBFS or FAT32 drive and press Refresh.'))
        self.sidebar_hint.setObjectName('sidebarHint')
        self.sidebar_hint.setWordWrap(True)
        layout.addWidget(self.sidebar_hint)

        return panel

    def _build_content(self):
        contenedor = QWidget()
        contenedor.setObjectName('content')
        layout = QVBoxLayout(contenedor)
        layout.setContentsMargins(22, 16, 22, 0)
        layout.setSpacing(12)

        cabecera = QHBoxLayout()
        cabecera.setSpacing(8)
        self.view_title = QLabel(self.tr('All games'))
        self.view_title.setObjectName('viewTitle')
        self.view_count = QLabel(self.count_text(0, 'game'))
        self.view_count.setObjectName('viewCount')
        cabecera.addWidget(self.view_title)
        cabecera.addWidget(self.view_count)
        cabecera.addStretch(1)
        layout.addLayout(cabecera)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_empty_page())
        self.stack.addWidget(self._build_table())
        layout.addWidget(self.stack, 1)

        return contenedor

    def _build_empty_page(self):
        pagina = QWidget()
        layout = QVBoxLayout(pagina)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(10)
        layout.addStretch(1)

        self.empty_title = QLabel(self.tr('No WBFS partition found'))
        self.empty_title.setObjectName('emptyTitle')
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_subtitle = QLabel(
            self.tr('Connect a WBFS or FAT32 drive, then rescan. '
                    'Wiithon stores its library in your home folder.'))
        self.empty_subtitle.setObjectName('emptySubtitle')
        self.empty_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_subtitle.setWordWrap(True)
        self.empty_subtitle.setMaximumWidth(470)

        self.empty_button = QPushButton(self.tr('Scan again'))
        self.empty_button.setObjectName('primary')
        self.empty_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_button.clicked.connect(self._on_empty_action)

        botonera = QHBoxLayout()
        botonera.addStretch(1)
        botonera.addWidget(self.empty_button)
        botonera.addStretch(1)

        layout.addWidget(self.empty_title)
        layout.addWidget(self.empty_subtitle)
        layout.addSpacing(6)
        layout.addLayout(botonera)
        layout.addStretch(2)

        return pagina

    def _build_table(self):
        self.table = QTableView()
        self.table.setObjectName('gameTable')
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(52)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

        cabecera = self.table.horizontalHeader()
        cabecera.setHighlightSections(False)
        cabecera.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        cabecera.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for columna, ancho in zip(COLUMN_WIDTHS_COLUMNS, DEFAULT_COLUMN_WIDTHS):
            cabecera.setSectionResizeMode(
                columna, QHeaderView.ResizeMode.Interactive)
            cabecera.resizeSection(columna, ancho)
        cabecera.sectionResized.connect(self._on_column_resized)

        # The table starts sorted by title A->Z (same default as the model).
        cabecera.setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        self.table.setSortingEnabled(True)
        self.table.selectionModel().selectionChanged.connect(self._on_game_selected)
        return self.table

    def _meta_labels(self):
        '''Translated label for every row of the details grid.'''
        return (
            ('size', self.tr('Size')),
            ('region', self.tr('Region')),
            ('developer', self.tr('Developer')),
            ('publisher', self.tr('Publisher')),
            ('release', self.tr('Released')),
            ('genres', self.tr('Genre')),
            ('players', self.tr('Players')),
        )

    def _build_details(self):
        panel = QWidget()
        panel.setObjectName('details')
        panel.setMinimumWidth(290)
        panel.setMaximumWidth(400)

        exterior = QVBoxLayout(panel)
        exterior.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        contenido = QWidget()
        layout = QVBoxLayout(contenido)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(12)

        self.cover = QLabel(self.tr('No cover'))
        self.cover.setObjectName('cover')
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cover.setFixedSize(200, 280)
        portada = QHBoxLayout()
        portada.addStretch(1)
        portada.addWidget(self.cover)
        portada.addStretch(1)
        layout.addLayout(portada)

        self.detail_title = QLabel(self.tr('No game selected'))
        self.detail_title.setObjectName('detailTitle')
        self.detail_title.setWordWrap(True)
        layout.addWidget(self.detail_title)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.chip_id = QLabel('—')
        self.chip_id.setObjectName('chip')
        self.chip_partition = QLabel('—')
        self.chip_partition.setObjectName('chip')
        chips.addWidget(self.chip_id)
        chips.addWidget(self.chip_partition)
        chips.addStretch(1)
        layout.addLayout(chips)

        self.detail_notice = QLabel('')
        self.detail_notice.setObjectName('detailNotice')
        self.detail_notice.setWordWrap(True)
        self.detail_notice.setVisible(False)
        layout.addWidget(self.detail_notice)

        layout.addWidget(self._separator())

        self.meta_box = QWidget()
        rejilla = QGridLayout(self.meta_box)
        rejilla.setContentsMargins(0, 0, 0, 0)
        rejilla.setHorizontalSpacing(14)
        rejilla.setVerticalSpacing(8)
        rejilla.setColumnStretch(1, 1)
        self.meta_values = {}
        for fila, (clave, etiqueta) in enumerate(self._meta_labels()):
            nombre = QLabel(etiqueta)
            nombre.setObjectName('metaName')
            valor = QLabel('—')
            valor.setObjectName('metaValue')
            valor.setWordWrap(True)
            valor.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            rejilla.addWidget(nombre, fila, 0)
            rejilla.addWidget(valor, fila, 1)
            self.meta_values[clave] = valor
        layout.addWidget(self.meta_box)

        layout.addWidget(self._separator())

        etiqueta_sinopsis = QLabel(self.tr('DESCRIPTION'))
        etiqueta_sinopsis.setObjectName('sectionTitle')
        layout.addWidget(etiqueta_sinopsis)

        self.synopsis = QLabel(self.tr('Select a game to see its details.'))
        self.synopsis.setObjectName('synopsis')
        self.synopsis.setWordWrap(True)
        self.synopsis.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.synopsis)

        layout.addStretch(1)

        scroll.setWidget(contenido)
        exterior.addWidget(scroll, 1)
        exterior.addWidget(self._build_detail_actions())
        return panel

    def _build_detail_actions(self):
        self.actions_bar = QWidget()
        self.actions_bar.setObjectName('actionBar')

        acciones = QHBoxLayout(self.actions_bar)
        acciones.setContentsMargins(16, 10, 16, 12)
        acciones.setSpacing(8)

        self.action_buttons = []
        for texto, tooltip in (
                (self.tr('Extract'), self.tr('Not available yet (milestone M3)')),
                (self.tr('Rename'), self.tr('Not available yet (milestone M3)')),
                (self.tr('Delete'), self.tr('Not available yet (milestone M3)'))):
            boton = QPushButton(texto)
            boton.setEnabled(False)
            boton.setToolTip(tooltip)
            acciones.addWidget(boton)
            self.action_buttons.append(boton)
        acciones.addStretch(1)
        return self.actions_bar

    @staticmethod
    def _separator():
        linea = QFrame()
        linea.setObjectName('hsep')
        linea.setFrameShape(QFrame.Shape.HLine)
        linea.setFixedHeight(1)
        return linea

    def count_text(self, count, kind):
        '''Translated "N games" / "N partitions" label (kind: game/partition).'''
        if kind == 'game':
            plantilla = self.tr('%d game') if count == 1 else self.tr('%d games')
        else:
            plantilla = (self.tr('%d partition') if count == 1
                         else self.tr('%d partitions'))
        return plantilla % count

    def _counts_text(self, partitions, games):
        return self.tr('%(partitions)s · %(games)s · DB v%(version)d') % {
            'partitions': self.count_text(partitions, 'partition'),
            'games': self.count_text(games, 'game'),
            'version': config.VERS_BDD[-1],
        }

    def _build_status_bar(self):
        self.status_busy = QLabel(self.tr('Scanning drives…'))
        self.status_busy.setObjectName('statusBadge')
        self.status_busy.setVisible(False)

        self.status_counts = QLabel(self._counts_text(0, 0))
        self.status_counts.setObjectName('statusBadge')

        barra = self.statusBar()
        barra.addPermanentWidget(self.status_busy)
        barra.addPermanentWidget(self.status_counts)
        barra.showMessage(self.tr('Ready'))

    # ------------------------------------------------------------------- data

    def refresh_library(self):
        if self._thread is not None:
            return
        self._set_busy(True, self.tr('Scanning drives…'))

        self._thread = QThread(self)
        self._worker = RefreshWorker()
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_refreshed)
        self._worker.failed.connect(self._on_refresh_failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup_thread)
        self._thread.start()

    def _cleanup_thread(self):
        hilo = self._thread
        self._thread = None
        self._worker = None
        if hilo is not None:
            hilo.deleteLater()
        if self._close_pending:
            self._close_pending = False
            QTimer.singleShot(0, self.close)

    def _on_refreshed(self, refreshed, particiones, juegos):
        self._partitions = list(particiones)
        self._games = list(juegos)
        self.model.set_games(self._games)
        self._populate_sidebar()
        self._update_center()
        self._set_busy(False)
        self.status_counts.setText(
            self._counts_text(len(self._partitions), len(self._games)))
        if refreshed:
            self.statusBar().showMessage(self.tr('Library refreshed'), 4000)
        else:
            self.statusBar().showMessage(
                self.tr('No WBFS partition detected'), 5000)

    def _on_refresh_failed(self, mensaje):
        self._set_busy(False)
        self.statusBar().showMessage(
            self.tr('Refresh failed: %s') % mensaje, 8000)

    def _set_busy(self, ocupado, mensaje=''):
        self.refresh_action.setEnabled(not ocupado)
        self.status_busy.setVisible(ocupado)
        if ocupado and mensaje:
            self.statusBar().showMessage(mensaje)

    # ---------------------------------------------------------------- sidebar

    def _populate_sidebar(self):
        actual = self._current_device() or self._remembered_device

        self.sidebar_list.blockSignals(True)
        self.sidebar_list.clear()

        item = QListWidgetItem(self.tr('All games'))
        item.setData(Qt.ItemDataRole.UserRole, '')
        item.setToolTip(self.tr('Every game in the library'))
        self.sidebar_list.addItem(item)

        for particion in self._partitions:
            texto = '%s\n%.1f / %.0f GB' % (
                particion.device, particion.used_gb, particion.total_gb)
            item = QListWidgetItem(texto)
            item.setData(Qt.ItemDataRole.UserRole, particion.device)
            item.setToolTip(
                self.tr('%s · %s\n%d games · %.1f GB free') % (
                    particion.device, particion.kind or 'wbfs',
                    particion.games, particion.free_gb))
            self.sidebar_list.addItem(item)

        self.sidebar_list.blockSignals(False)
        self.sidebar_hint.setVisible(not self._partitions)

        fila = 0
        for indice in range(self.sidebar_list.count()):
            if self.sidebar_list.item(indice).data(Qt.ItemDataRole.UserRole) == actual:
                fila = indice
                break
        self.sidebar_list.setCurrentRow(fila)

    def _current_device(self):
        item = self.sidebar_list.currentItem()
        if item is None:
            return ''
        return item.data(Qt.ItemDataRole.UserRole) or ''

    def _on_partition_changed(self, fila):
        if fila < 0:
            return
        dispositivo = self._current_device()
        self.model.set_device_filter(dispositivo)
        if dispositivo != self._remembered_device:
            self._remembered_device = dispositivo
            repository.set_preference(DEVICE_PREF, dispositivo, 'string')
        self._update_center()
        self._update_view_header()
        self._select_first()

    def _update_view_header(self):
        dispositivo = self._current_device()
        if dispositivo:
            self.view_title.setText(dispositivo)
        else:
            self.view_title.setText(self.tr('All games'))
        self.view_count.setText(
            self.count_text(self.model.rowCount(), 'game'))

    # ------------------------------------------------------------------ center

    def _update_center(self):
        filas = self.model.rowCount()
        texto = self.search.text().strip()

        if filas:
            self.stack.setCurrentIndex(1)
            self._update_view_header()
            return

        self.stack.setCurrentIndex(0)
        if not self._partitions:
            self.empty_title.setText(self.tr('No WBFS partition found'))
            self.empty_subtitle.setText(
                self.tr('Connect a WBFS or FAT32 drive, then rescan. '
                        'Wiithon stores its library in your home folder.'))
            self.empty_button.setText(self.tr('Scan again'))
        elif texto:
            self.empty_title.setText(self.tr('No matching games'))
            self.empty_subtitle.setText(
                self.tr('Nothing in this view matches “%s”.') % texto)
            self.empty_button.setText(self.tr('Clear search'))
        elif self._current_device():
            self.empty_title.setText(self.tr('No games on this partition'))
            self.empty_subtitle.setText(
                self.tr('The partition was detected but no games were listed. '
                        'Rescan to refresh it.'))
            self.empty_button.setText(self.tr('Scan again'))
        else:
            self.empty_title.setText(self.tr('Library is empty'))
            self.empty_subtitle.setText(
                self.tr('No games were found on the detected partitions. '
                        'Rescan after adding games.'))
            self.empty_button.setText(self.tr('Scan again'))
        self.empty_button.setVisible(True)
        self._update_view_header()

    def _on_empty_action(self):
        if self.search.text().strip():
            self.search.clear()
            return
        self.refresh_library()

    def _on_search_changed(self, texto):
        self.model.set_text_filter(texto)
        self._update_center()
        self._select_first()

    def _select_first(self):
        if self.model.rowCount():
            self.table.selectRow(0)
        else:
            self._show_game(None)

    # ----------------------------------------------------------------- details

    def _on_game_selected(self, *_):
        indices = self.table.selectionModel().selectedRows()
        juego = self.model.game_at(indices[0].row()) if indices else None
        self._show_game(juego)

    def _show_game(self, juego):
        if juego is None:
            self.cover.clear()
            self.cover.setText(self.tr('No cover'))
            self.cover.setToolTip(self.tr('Select a game to see its cover.'))
            self.detail_notice.setVisible(False)
            self.detail_title.setText(self.tr('No game selected'))
            self.chip_id.setText('—')
            self.chip_partition.setText('—')
            for valor in self.meta_values.values():
                valor.setText('—')
            self.synopsis.setText(self.tr('Select a game to see its details.'))
            return

        detalles = repository.load_details(juego)

        pixmap = QPixmap(juego.cover_path) if juego.cover_path else QPixmap()
        if pixmap.isNull():
            self.cover.clear()
            self.cover.setText(self.tr('No cover'))
            self.cover.setToolTip(
                self.tr('No cover image found for %s.')
                % (juego.idgame or self.tr('this game')))
        else:
            self.cover.setText('')
            self.cover.setToolTip('')
            self.cover.setPixmap(pixmap.scaled(
                196, 276,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))

        self.detail_title.setText(detalles.game.title or detalles.game.idgame)
        self.chip_id.setText(detalles.game.idgame or '—')
        self.chip_partition.setText(detalles.game.device or '—')

        if detalles.has_metadata:
            self.detail_notice.setVisible(False)
        else:
            self.detail_notice.setText(
                self.tr('No WIITDB metadata for this game. Only the local '
                        'library entry is shown.'))
            self.detail_notice.setVisible(True)

        self.meta_values['size'].setText('%.2f GB' % detalles.game.size_gb)
        self.meta_values['region'].setText(detalles.region or '—')
        self.meta_values['developer'].setText(detalles.developer or '—')
        self.meta_values['publisher'].setText(detalles.publisher or '—')
        self.meta_values['release'].setText(detalles.release or '—')
        self.meta_values['genres'].setText(detalles.genres or '—')
        self.meta_values['players'].setText(detalles.players or '—')

        self.synopsis.setText(
            detalles.synopsis
            or self.tr('No description available for this game yet.'))

    # ------------------------------------------------------ column widths

    def _on_column_resized(self, *_):
        if not self._restoring_columns:
            self._columns_timer.start()

    def _save_column_widths(self):
        cabecera = self.table.horizontalHeader()
        valores = ','.join(
            str(cabecera.sectionSize(columna))
            for columna in COLUMN_WIDTHS_COLUMNS)
        repository.set_preference(COLUMN_WIDTHS_PREF, valores, 'string')

    def _restore_column_widths(self):
        crudo = repository.get_preference(COLUMN_WIDTHS_PREF, '')
        partes = [parte.strip() for parte in crudo.split(',') if parte.strip()]
        if len(partes) != len(COLUMN_WIDTHS_COLUMNS):
            return
        try:
            anchos = [int(parte) for parte in partes]
        except ValueError:
            return
        if any(ancho < 40 for ancho in anchos):
            return
        self._restoring_columns = True
        for columna, ancho in zip(COLUMN_WIDTHS_COLUMNS, anchos):
            self.table.horizontalHeader().resizeSection(columna, ancho)
        self._restoring_columns = False

    # -------------------------------------------------------------- misc slots

    def _show_settings(self):
        dialogo = SettingsDialog(self)
        if not dialogo.exec():
            return
        if dialogo.language_changed:
            QMessageBox.information(
                self, self.tr('Restart required'),
                self.tr('Language changes take effect after Wiithon is '
                        'restarted.'))
        self.statusBar().showMessage(self.tr('Settings saved'), 3000)

    def _show_about(self):
        QMessageBox.about(
            self,
            self.tr('About Wiithon'),
            self.tr('<b>Wiithon</b> %s %s<br><br>Wii backup manager rebuilt with PySide6.<br>Database: %s<br>Library folder: %s')
            % (config.VER, config.REV, config.URI_ENGINE.replace('sqlite:///', ''),
               config.HOME_WIITHON))

    def closeEvent(self, evento):
        if self._columns_timer.isActive():
            self._columns_timer.stop()
            self._save_column_widths()
        if self._thread is not None and self._thread.isRunning():
            # Never destroy a running QThread: hide the window and close again
            # once the worker reports back.
            self._close_pending = True
            self.hide()
            evento.ignore()
            return
        super().closeEvent(evento)
