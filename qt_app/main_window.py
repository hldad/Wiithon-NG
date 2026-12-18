#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Main window of the PySide6 front-end.

Layout: partition sidebar on the left, game list with search in the middle and
a details panel on the right. Refresh work runs in a worker thread so the UI
stays responsive while drives are probed.

Write operations use two paths: add/extract go through the shared task queue
(``qt_app.tasks``) so they can report progress and be cancelled, while rename,
delete, format, 1:1 clone and image conversion call the transactional helpers
of ``qt_app.repository`` in a worker thread, also behind a progress dialog
whose Cancel button stops the bundled tool. Clone and conversion report the
percentages printed by the helper; the other helpers keep an indeterminate
dialog. The window allows only one write operation at a time and keeps
the game selection across the refresh that follows a successful write; a
cancelled write reloads the library because the partition may hold a partial
change.

The game list supports extended selection.  With several games selected the
details panel shows an aggregate summary (Rename stays single-game) and Extract
and Delete become batch actions: one confirmation, one task per game in the
shared queue, a current/total progress dialog, whole-batch cancellation and a
succeeded/failed/cancelled summary.
'''

import os
import shlex
import subprocess
import threading
import urllib.parse
from datetime import datetime

from PySide6.QtCore import (
    QItemSelection, QItemSelectionModel, QObject, QRegularExpression, Qt,
    QThread, QTimer, Signal,
)
from PySide6.QtGui import (
    QAction, QGuiApplication, QKeySequence, QPixmap, QRegularExpressionValidator,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QMessageBox, QProgressDialog, QPushButton, QScrollArea, QSizePolicy,
    QSplitter, QStackedWidget, QTableView, QToolBar, QVBoxLayout, QWidget,
)

import config
from qt_app import cover_ui, repository, wiitdb_import, wiitdb_ui
from qt_app.models import GameTableModel
from qt_app.settings_dialog import SEARCH_ENGINES, SettingsDialog
from qt_app.task_qt import TaskBridge
from qt_app.tasks import (
    JobKind, Priority, Task, TaskManager, TaskStatus, Toolchain,
    ToolUnavailable, require_tool, tool_available,
)

APP_TITLE = 'Wiithon'

DEVICE_PREF = 'device_seleccionado'
IDGAME_PREF = 'idgame_seleccionado'
ORDER_PREF = 'ORDEN_INICIAL'
LAST_SYNC_PREF = 'qt_last_sync'
COLUMN_WIDTHS_PREF = 'qt_column_widths'
COLUMN_WIDTHS_COLUMNS = (1, 2, 3)
DEFAULT_COLUMN_WIDTHS = (95, 90, 130)

OPEN_DIR_PREF = 'COMANDO_ABRIR_CARPETA'
OPEN_WEB_PREF = 'COMANDO_ABRIR_WEB'
WII_TDB_GAME_URL = 'http://wiitdb.com/Game/%s'

ADD_DIR_PREF = 'ruta_anadir'
EXTRACT_DIR_PREF = 'ruta_extraer_iso'
CONVERT_DIR_PREF = 'ruta_convertir'
WBFS_OUTPUT_PREF = 'FORMATO_WBFS_SALIDA'

EXTRACT_FORMATS = ('iso', 'wbfs', 'wdf')

# Pairs implemented by the bundled converters; anything else is refused before
# a dialog is offered, mirroring `repository.convert_target()`.
CONVERT_FORMATS = {
    'iso': ('wbfs', 'wdf'),
    'wbfs': ('iso',),
    'wdf': ('iso',),
}
FORMAT_LABELS = {
    'iso': 'ISO image',
    'wbfs': 'WBFS image',
    'wdf': 'WDF image',
}


class RenameDialog(QDialog):
    '''Ask for a new title and/or IDGAME for one game.'''

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr('Rename game'))
        self.setModal(True)
        self.setMinimumWidth(420)

        formulario = QFormLayout(self)
        formulario.setContentsMargins(18, 16, 18, 12)
        formulario.setSpacing(10)

        self.title_edit = QLineEdit(game.title)
        self.title_edit.setMaxLength(config.TITULO_LONGITUD_MAX - 1)
        formulario.addRow(self.tr('Title'), self.title_edit)

        self.id_edit = QLineEdit(game.idgame)
        self.id_edit.setMaxLength(6)
        self.id_edit.setValidator(
            QRegularExpressionValidator(QRegularExpression('[A-Za-z0-9]{6}'), self))
        formulario.addRow(self.tr('IDGAME'), self.id_edit)

        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        formulario.addRow(botones)

    def values(self):
        '''Return the trimmed title and the upper-cased IDGAME.'''
        return self.title_edit.text().strip(), self.id_edit.text().strip().upper()

    def accept(self):
        titulo, idgame = self.values()
        if not titulo:
            QMessageBox.warning(
                self, self.tr('Rename game'),
                self.tr('The title cannot be empty.'))
            return
        if len(idgame) != 6:
            QMessageBox.warning(
                self, self.tr('Rename game'),
                self.tr('The IDGAME must be 6 letters or digits.'))
            return
        super().accept()


class WriteWorker(QObject):
    '''Run one repository write helper away from the GUI thread.

    The helper receives the window's ``cancel_event`` so the Cancel button can
    stop the bundled tool; a stopped helper raises
    `repository.RepositoryCancelled`, which has its own signal so the window
    does not show it as an error.  With ``report_progress`` the helper also
    receives ``on_progress``; the callback only emits a signal, so the parsed
    percentages cross to the GUI thread safely.
    '''

    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    progressed = Signal(object)

    def __init__(self, funcion, *args, cancel_event=None,
                 report_progress=False):
        super().__init__()
        self._funcion = funcion
        self._args = args
        self._cancel_event = cancel_event
        self._report_progress = report_progress

    def run(self):
        opciones = {'cancel_event': self._cancel_event}
        if self._report_progress:
            opciones['on_progress'] = self.progressed.emit
        try:
            resultado = self._funcion(*self._args, **opciones)
        except repository.RepositoryCancelled:
            self.cancelled.emit()
            return
        except Exception as error:  # noqa: BLE001 - report every failure to the UI
            self.failed.emit(str(error) or error.__class__.__name__)
            return
        self.finished.emit(resultado)


def _apply_rename(game, title, new_idgame, cancel_event=None):
    '''Rename the title and/or the IDGAME, in that order.'''
    resultado = game
    if title != game.title:
        resultado = repository.rename_title(
            game, title, cancel_event=cancel_event)
    if new_idgame != game.idgame:
        resultado = repository.rename_idgame(
            resultado, new_idgame, cancel_event=cancel_event)
    return resultado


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

    def __init__(self, parent=None, cover_service=None):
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
        self._remembered_idgame = repository.get_preference(IDGAME_PREF, '')
        self._refreshing = False
        self._start_order_applied = False
        self._context_menu = None

        self._write_thread = None
        self._write_worker = None
        self._write_ok = None
        self._write_result = None
        self._write_error = ''
        self._write_after = None
        self._write_cancel = None
        self._write_cancelled = False
        self._write_selection = None
        self._write_progress = None
        self._write_cancel_button = None
        self._write_label = ''
        self._pending_selection = None
        self._batch = None
        self._progress = None
        self._tasks_shutdown = False

        self._wiitdb_thread = None
        self._wiitdb_worker = None
        self._wiitdb_cancel = None
        self._wiitdb_progress = None
        self._wiitdb_cancel_button = None
        self._wiitdb_label = ''
        self._wiitdb_mode = wiitdb_ui.UPDATE
        self._wiitdb_ok = None
        self._wiitdb_result = None
        self._wiitdb_error = ''
        self._wiitdb_cancelled = False

        # Artwork lives in a local cache and is fetched on a worker pool, so a
        # slow provider can never block painting the list or the details panel.
        self.covers = cover_service or cover_ui.CoverService(parent=self)
        self.covers.coverFetched.connect(self._on_cover_fetched)

        self.model = GameTableModel(self, covers=self.covers)

        # One worker keeps hardware writes strictly sequential; progress and
        # cancel events are re-emitted as Qt signals by the bridge.
        self.tasks = TaskBridge(
            TaskManager(Toolchain.from_config(), max_workers=1), self)
        self.tasks.taskStarted.connect(self._on_task_started)
        self.tasks.taskProgress.connect(self._on_task_progress)
        self.tasks.taskFinished.connect(self._on_task_finished)
        self.tasks.taskCancelled.connect(self._on_task_cancelled)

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

        self._update_actions()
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
        self.add_action.setToolTip(
            self.tr('Add ISO, WBFS or WDF images to the selected partition'))
        self.add_action.triggered.connect(self.add_games)

        self.add_archive_action = QAction(self.tr('Add archive…'), self)
        self.add_archive_action.setToolTip(
            self.tr('Unpack a RAR/7z archive and add its Wii images'))
        self.add_archive_action.triggered.connect(self.add_archives)

        self.add_folder_action = QAction(self.tr('Add folder…'), self)
        self.add_folder_action.setToolTip(
            self.tr('Scan a folder recursively and add its Wii images and '
                    'RAR/7z archives'))
        self.add_folder_action.triggered.connect(self.add_folder)

        self.extract_action = QAction(self.tr('Extract…'), self)
        self.extract_action.setToolTip(
            self.tr('Extract the selected game as ISO, WBFS or WDF'))
        self.extract_action.triggered.connect(self.extract_game)

        self.clone_action = QAction(self.tr('Clone 1:1…'), self)
        self.clone_action.setToolTip(
            self.tr('Clone the selected game to another WBFS partition'))
        self.clone_action.triggered.connect(self.clone_game)

        self.clone_all_action = QAction(self.tr('Clone all games…'), self)
        self.clone_all_action.setToolTip(
            self.tr('Clone every game of the current WBFS partition to '
                    'another WBFS partition'))
        self.clone_all_action.triggered.connect(self.clone_all_games)

        self.convert_action = QAction(self.tr('Convert image…'), self)
        self.convert_action.setToolTip(
            self.tr('Convert an ISO, WBFS or WDF image to another format'))
        self.convert_action.triggered.connect(self.convert_image)

        self.rename_action = QAction(self.tr('Rename…'), self)
        self.rename_action.setToolTip(
            self.tr('Change the title or the IDGAME of the selected game'))
        self.rename_action.triggered.connect(self.rename_game)

        self.delete_action = QAction(self.tr('Delete'), self)
        self.delete_action.setToolTip(
            self.tr('Delete the selected game from its partition'))
        self.delete_action.triggered.connect(self.delete_game)

        self.format_action = QAction(self.tr('Format as WBFS…'), self)
        self.format_action.setToolTip(
            self.tr('Format the selected FAT32 partition as WBFS'))
        self.format_action.triggered.connect(self.format_partition)

        self.wiitdb_update_action = QAction(
            self.tr('Update WIITDB from GameTDB'), self)
        self.wiitdb_update_action.setToolTip(
            self.tr('Download the latest WIITDB catalogue using the URL, '
                    'languages and proxy from Settings'))
        self.wiitdb_update_action.triggered.connect(
            self.update_wiitdb_from_gametdb)

        self.wiitdb_import_action = QAction(
            self.tr('Import WIITDB zip/XML…'), self)
        self.wiitdb_import_action.setToolTip(
            self.tr('Import a local WIITDB archive or XML file'))
        self.wiitdb_import_action.triggered.connect(self.import_wiitdb_file)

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
        menu_archivo.addAction(self.add_action)
        menu_archivo.addAction(self.add_archive_action)
        menu_archivo.addAction(self.add_folder_action)
        menu_archivo.addAction(self.extract_action)
        menu_archivo.addAction(self.clone_action)
        menu_archivo.addAction(self.clone_all_action)
        menu_archivo.addAction(self.convert_action)
        menu_archivo.addAction(self.rename_action)
        menu_archivo.addAction(self.delete_action)
        menu_archivo.addSeparator()
        menu_archivo.addAction(self.format_action)
        menu_archivo.addSeparator()
        menu_archivo.addAction(self.settings_action)
        menu_archivo.addSeparator()
        menu_archivo.addAction(quit_action)

        menu_wiitdb = self.menuBar().addMenu(self.tr('WiiTDB'))
        menu_wiitdb.addAction(self.wiitdb_update_action)
        menu_wiitdb.addAction(self.wiitdb_import_action)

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
        barra.addAction(self.add_archive_action)
        barra.addAction(self.add_folder_action)
        barra.addAction(self.extract_action)
        barra.addAction(self.clone_action)
        barra.addAction(self.convert_action)
        barra.addAction(self.rename_action)
        barra.addAction(self.delete_action)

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
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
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
        self.table.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(
            self._show_game_context_menu)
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
        self.cover_status = QLabel('')
        self.cover_status.setObjectName('artStatus')
        self.cover_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        portada = QHBoxLayout()
        portada.addStretch(1)
        columna_portada = QVBoxLayout()
        columna_portada.setSpacing(4)
        columna_portada.addWidget(self.cover)
        columna_portada.addWidget(self.cover_status)
        portada.addLayout(columna_portada)
        portada.addStretch(1)
        layout.addLayout(portada)

        self.disc = QLabel(self.tr('No disc art'))
        self.disc.setObjectName('cover')
        self.disc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.disc.setFixedSize(120, 120)
        self.disc_status = QLabel('')
        self.disc_status.setObjectName('artStatus')
        self.disc_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        disco = QHBoxLayout()
        disco.addStretch(1)
        columna_disco = QVBoxLayout()
        columna_disco.setSpacing(4)
        columna_disco.addWidget(self.disc)
        columna_disco.addWidget(self.disc_status)
        disco.addLayout(columna_disco)
        disco.addStretch(1)
        layout.addLayout(disco)

        arte = QHBoxLayout()
        arte.setSpacing(6)
        self.art_target = QComboBox()
        self.art_target.addItem(self.tr('Cover'), 'cover')
        self.art_target.addItem(self.tr('Disc art'), 'disc')
        arte.addWidget(self.art_target, 1)
        self.art_download_button = QPushButton(self.tr('Download'))
        self.art_download_button.setObjectName('artDownload')
        self.art_download_button.clicked.connect(self.download_current_art)
        arte.addWidget(self.art_download_button)
        self.art_replace_button = QPushButton(self.tr('Replace…'))
        self.art_replace_button.setObjectName('artReplace')
        self.art_replace_button.clicked.connect(self.replace_current_art)
        arte.addWidget(self.art_replace_button)
        self.art_delete_button = QPushButton(self.tr('Delete'))
        self.art_delete_button.setObjectName('artDelete')
        self.art_delete_button.setToolTip(
            self.tr('Delete the cached artwork from the local cover cache'))
        self.art_delete_button.clicked.connect(self.delete_current_art)
        arte.addWidget(self.art_delete_button)
        layout.addLayout(arte)

        lote = QHBoxLayout()
        lote.setSpacing(6)
        self.covers_selected_button = QPushButton(
            self.tr('Download selected'))
        self.covers_selected_button.setObjectName('coversSelected')
        self.covers_selected_button.clicked.connect(
            self.download_selected_covers)
        lote.addWidget(self.covers_selected_button)
        self.covers_all_button = QPushButton(self.tr('Download all'))
        self.covers_all_button.setObjectName('coversAll')
        self.covers_all_button.clicked.connect(self.download_all_covers)
        lote.addWidget(self.covers_all_button)
        layout.addLayout(lote)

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

        self.extract_button = QPushButton(self.tr('Extract'))
        self.extract_button.clicked.connect(self.extract_game)
        acciones.addWidget(self.extract_button)

        self.rename_button = QPushButton(self.tr('Rename'))
        self.rename_button.clicked.connect(self.rename_game)
        acciones.addWidget(self.rename_button)

        self.delete_button = QPushButton(self.tr('Delete'))
        self.delete_button.clicked.connect(self.delete_game)
        acciones.addWidget(self.delete_button)

        self.action_buttons = [
            self.extract_button, self.rename_button, self.delete_button]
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

        self.status_selection = QLabel('')
        self.status_selection.setObjectName('statusBadge')
        self.status_selection.setVisible(False)

        self.status_space = QLabel(self.tr('No partition detected'))
        self.status_space.setObjectName('statusBadge')

        self.status_sync = QLabel(self._sync_text())
        self.status_sync.setObjectName('statusBadge')
        self.status_sync.setToolTip(self.tr('Time of the last library sync'))

        self.status_counts = QLabel(self._counts_text(0, 0))
        self.status_counts.setObjectName('statusBadge')

        barra = self.statusBar()
        barra.addPermanentWidget(self.status_busy)
        barra.addPermanentWidget(self.status_selection)
        barra.addPermanentWidget(self.status_space)
        barra.addPermanentWidget(self.status_sync)
        barra.addPermanentWidget(self.status_counts)
        barra.showMessage(self.tr('Ready'))

    # ------------------------------------------------------------ status text

    def _sync_text(self):
        '''Label for the last library sync stored in the preferences table.'''
        crudo = repository.get_preference(LAST_SYNC_PREF, '')
        if not crudo:
            return self.tr('Not synced yet')
        try:
            momento = datetime.fromisoformat(crudo)
        except ValueError:
            return self.tr('Last sync: %s') % crudo
        return self.tr('Last sync: %s') % momento.strftime('%Y-%m-%d %H:%M')

    def _record_sync_time(self):
        momento = datetime.now().replace(microsecond=0).isoformat()
        repository.set_preference(LAST_SYNC_PREF, momento, 'string')
        self.status_sync.setText(self._sync_text())

    def _space_text(self, usado, total, libre):
        return self.tr(
            '%(used).1f / %(total).1f GB · %(free).1f GB free') % {
                'used': usado, 'total': total, 'free': libre}

    def _update_status_summary(self):
        '''Per-partition space, aggregate, last sync and multi-select summary.'''
        particion = self._current_partition()
        if particion is not None:
            self.status_space.setText(self._space_text(
                particion.used_gb, particion.total_gb, particion.free_gb))
            self.status_space.setToolTip('%s · %s' % (
                particion.device, particion.title))
        elif self._partitions:
            usado = sum(item.used_gb for item in self._partitions)
            total = sum(item.total_gb for item in self._partitions)
            libre = sum(item.free_gb for item in self._partitions)
            self.status_space.setText(self._space_text(usado, total, libre))
            self.status_space.setToolTip(
                self.tr('Total across %d partitions') % len(self._partitions))
        else:
            self.status_space.setText(self.tr('No partition detected'))
            self.status_space.setToolTip('')

        juegos = self._selected_games()
        if len(juegos) > 1:
            self.status_selection.setText(
                self.tr('%d games selected · %.2f GB')
                % (len(juegos), sum(juego.size_gb for juego in juegos)))
            self.status_selection.setVisible(True)
        else:
            self.status_selection.setVisible(False)
            self.status_selection.setText('')

    # ------------------------------------------------------------------- data

    def refresh_library(self):
        if self._thread is not None:
            return
        if self._write_thread is not None or self._batch is not None \
                or self._wiitdb_thread is not None:
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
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
        self._update_actions()
        if self._close_pending and self._batch is None \
                and self._write_thread is None \
                and self._wiitdb_thread is None:
            self._close_pending = False
            QTimer.singleShot(0, self.close)

    def _on_refreshed(self, refreshed, particiones, juegos):
        self._partitions = list(particiones)
        self._games = list(juegos)
        self._refreshing = True
        try:
            self.model.set_games(self._games)
            if not self._start_order_applied:
                self._apply_start_order(self._games)
                self._start_order_applied = True
            self._populate_sidebar()
            self._update_center()
            self._restore_selection()
        finally:
            self._refreshing = False
        self._set_busy(False)
        self.status_counts.setText(
            self._counts_text(len(self._partitions), len(self._games)))
        if refreshed:
            self._record_sync_time()
        self._update_status_summary()
        if refreshed:
            self.statusBar().showMessage(self.tr('Library refreshed'), 4000)
        else:
            self.statusBar().showMessage(
                self.tr('No WBFS partition detected'), 5000)

    def _apply_start_order(self, juegos):
        '''Sort the first refresh by the ``ORDEN_INICIAL`` preference.

        ``F`` means newest WiiTDB release first (dates are read through
        `repository.load_details()`, games without metadata go last); ``N``
        keeps the alphabetical title order.
        '''
        if repository.get_preference(ORDER_PREF, 'F') == 'F':
            fechas = {}
            for juego in juegos:
                try:
                    fecha = repository.load_details(juego).release
                except Exception:  # noqa: BLE001 - one bad row must not block the list
                    fecha = ''
                if fecha:
                    fechas[juego.idgame] = fecha
            self.model.set_release_dates(fechas)
            self.model.set_start_order('date')
            orden = Qt.SortOrder.DescendingOrder
        else:
            self.model.set_start_order('name')
            orden = Qt.SortOrder.AscendingOrder
        cabecera = self.table.horizontalHeader()
        anterior = cabecera.blockSignals(True)
        cabecera.setSortIndicator(0, orden)
        cabecera.blockSignals(anterior)

    def _on_refresh_failed(self, mensaje):
        self._set_busy(False)
        self.statusBar().showMessage(
            self.tr('Refresh failed: %s') % mensaje, 8000)

    def _set_busy(self, ocupado, mensaje=''):
        self.status_busy.setVisible(ocupado)
        self._update_actions()
        if ocupado and mensaje:
            self.statusBar().showMessage(mensaje)

    # ------------------------------------------------------------- write state

    def _write_busy(self):
        return (self._thread is not None or self._write_thread is not None
                or self._batch is not None
                or self._wiitdb_thread is not None)

    def _selected_rows(self):
        filas = [indice.row()
                 for indice in self.table.selectionModel().selectedRows()]
        return sorted(filas)

    def _selected_games(self):
        return [self.model.game_at(fila) for fila in self._selected_rows()]

    def _selected_game(self):
        filas = self._selected_rows()
        return self.model.game_at(filas[0]) if filas else None

    def _selected_row(self):
        filas = self._selected_rows()
        return filas[0] if filas else -1

    def _current_partition(self):
        dispositivo = self._current_device()
        for particion in self._partitions:
            if particion.device == dispositivo:
                return particion
        return None

    def _partition_writable(self, device):
        '''A WBFS partition accepts writes; FAT32 ``wbfs`` folders do not.'''
        for particion in self._partitions:
            if particion.device == device:
                return particion.kind == 'wbfs' and not particion.library_path
        return True

    def _partition_for(self, device):
        for particion in self._partitions:
            if particion.device == device:
                return particion
        return None

    def _fat32_state(self, particion):
        '''Classify a FAT32 row from the fields reported by the data layer.

        ``library`` drives already keep games in a ``wbfs/`` folder and stay
        read-only; ``empty`` drives are mounted and can be formatted; a drive
        without a mount point is ``unmounted`` until the user mounts it.
        '''
        if particion.kind != 'fat32':
            return 'wbfs'
        if particion.has_wbfs_library or particion.library_path \
                or particion.games:
            # A drive with a `wbfs/` folder, or with known games, stays a
            # read-only FAT32 library instead of being offered for formatting.
            return 'library'
        if particion.mount_point:
            return 'empty'
        return 'unmounted'

    def _clone_targets(self, source):
        '''WBFS partitions a clone of *source* can be written to.'''
        origen = source.device if source is not None else ''
        return [particion for particion in self._partitions
                if particion.kind == 'wbfs' and not particion.library_path
                and particion.device != origen]

    def _can_clone(self, juego):
        '''A clone needs a WBFS source, a second WBFS partition and the tool.'''
        if juego is None or not tool_available(config.WBFS_APP):
            return False
        origen = self._partition_for(juego.device)
        if origen is None or origen.kind != 'wbfs' or origen.library_path:
            return False
        return bool(self._clone_targets(origen))

    def _convert_tools_available(self):
        return any(tool_available(ruta) for ruta in (
            config.WBFS_FILE, config.ISO_TO_WDF, config.WDF_TO_ISO))

    def _update_actions(self):
        ocupado = self._write_busy()
        juegos = [] if ocupado else self._selected_games()
        particion = None if ocupado else self._current_partition()
        puede_lote = bool(juegos) and all(
            self._partition_writable(juego.device) for juego in juegos)
        puede_uno = puede_lote and len(juegos) == 1
        escribible = bool(
            particion and particion.kind == 'wbfs'
            and not particion.library_path and not ocupado)
        puede_clonar_todo = bool(
            escribible and tool_available(config.WBFS_APP)
            and self._clone_targets(particion))

        self.refresh_action.setEnabled(not ocupado)
        self.add_action.setEnabled(escribible)
        self.add_archive_action.setEnabled(escribible)
        self.add_folder_action.setEnabled(escribible)
        self.extract_action.setEnabled(puede_lote)
        self.clone_action.setEnabled(
            puede_uno and self._can_clone(juegos[0]))
        self.clone_all_action.setEnabled(puede_clonar_todo)
        self.convert_action.setEnabled(
            not ocupado and self._convert_tools_available())
        self.rename_action.setEnabled(puede_uno)
        self.delete_action.setEnabled(puede_lote)
        self.format_action.setEnabled(
            bool(particion and particion.kind == 'fat32'
                 and self._fat32_state(particion) != 'unmounted'
                 and not ocupado))
        self.wiitdb_update_action.setEnabled(not ocupado)
        self.wiitdb_import_action.setEnabled(not ocupado)
        self.extract_button.setEnabled(puede_lote)
        self.delete_button.setEnabled(puede_lote)
        self.rename_button.setEnabled(puede_uno)
        self.art_target.setEnabled(puede_uno)
        self.art_download_button.setEnabled(puede_uno)
        self.art_replace_button.setEnabled(puede_uno)
        self.art_delete_button.setEnabled(puede_uno)
        self.covers_selected_button.setEnabled(bool(juegos) and not ocupado)
        self.covers_all_button.setEnabled(bool(self._games) and not ocupado)

    def _remember_selection(self):
        juegos = self._selected_games()
        if len(juegos) > 1:
            self._pending_selection = (
                'games',
                tuple((juego.device, juego.idgame) for juego in juegos))
        elif juegos:
            self._pending_selection = (
                'game', juegos[0].device, juegos[0].idgame)
        else:
            self._pending_selection = ('row', self._selected_row())

    def _restore_selection(self):
        '''Re-select the games remembered before the refresh, if they exist.'''
        spec = self._pending_selection
        self._pending_selection = None
        if spec is None:
            recordada = self._row_for_idgame(self._remembered_idgame)
            if recordada is not None:
                self.table.selectRow(recordada)
                return
            spec = ('row', -1)
        if spec[0] == 'row':
            fila = spec[1]
            if self.model.rowCount():
                self.table.selectRow(
                    min(max(fila, 0), self.model.rowCount() - 1))
            else:
                self._show_game(None)
            return
        if spec[0] == 'games':
            filas = [
                fila for fila in range(self.model.rowCount())
                if any((not device or self.model.game_at(fila).device == device)
                       and self.model.game_at(fila).idgame == idgame
                       for device, idgame in spec[1])
            ]
            if filas:
                self._select_rows(filas)
            else:
                self._select_first()
            return
        _, device, idgame = spec
        fila = self._row_for_idgame(idgame, device)
        if fila is not None:
            self.table.selectRow(fila)
            return
        self._select_first()

    def _row_for_idgame(self, idgame, device=''):
        '''First visible row for *idgame* (optionally limited to *device*).'''
        if not idgame:
            return None
        for fila in range(self.model.rowCount()):
            juego = self.model.game_at(fila)
            if juego.idgame == idgame and (not device or juego.device == device):
                return fila
        return None

    def _select_rows(self, filas):
        '''Select several rows at once without dropping the existing flags.'''
        seleccion = QItemSelection()
        columnas = self.model.columnCount()
        for fila in filas:
            seleccion.select(self.model.index(fila, 0),
                             self.model.index(fila, columnas - 1))
        self.table.selectionModel().select(
            seleccion,
            QItemSelectionModel.SelectionFlag.ClearAndSelect
            | QItemSelectionModel.SelectionFlag.Rows)

    def _refresh_after_write(self, spec=None):
        self._pending_selection = spec
        self.refresh_library()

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
            estado = self._fat32_state(particion)
            if estado == 'library':
                etiqueta = self.tr('FAT32 (wbfs library, read-only)')
                detalle = '%.1f / %.0f GB' % (
                    particion.used_gb, particion.total_gb)
            elif estado == 'empty':
                etiqueta = self.tr('Empty FAT32')
                detalle = '%.1f / %.0f GB' % (
                    particion.used_gb, particion.total_gb)
            elif estado == 'unmounted':
                etiqueta = self.tr('FAT32 (not mounted)')
                detalle = ''
            else:
                etiqueta = ''
                detalle = '%.1f / %.0f GB' % (
                    particion.used_gb, particion.total_gb)

            partes = [parte for parte in (etiqueta, detalle) if parte]
            item = QListWidgetItem(
                '%s\n%s' % (particion.device, ' · '.join(partes)))
            item.setData(Qt.ItemDataRole.UserRole, particion.device)
            if estado == 'unmounted':
                item.setFlags(item.flags() & ~(
                    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable))
                item.setToolTip(
                    self.tr('%s is not mounted. Mount it to use it.')
                    % particion.device)
            else:
                item.setToolTip(
                    self.tr('%s · %s\n%d games · %.1f GB free') % (
                        particion.device, etiqueta or 'wbfs',
                        particion.games, particion.free_gb))
            self.sidebar_list.addItem(item)

        self.sidebar_list.blockSignals(False)
        self.sidebar_hint.setVisible(not self._partitions)

        fila = 0
        for indice in range(self.sidebar_list.count()):
            item = self.sidebar_list.item(indice)
            if item.data(Qt.ItemDataRole.UserRole) == actual \
                    and item.flags() & Qt.ItemFlag.ItemIsSelectable:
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
        item = self.sidebar_list.currentItem()
        if item is not None \
                and not item.flags() & Qt.ItemFlag.ItemIsSelectable:
            # An unmounted FAT32 row is shown but cannot become the active
            # partition; keep "All games" selected instead.
            self.sidebar_list.setCurrentRow(0)
            return
        dispositivo = self._current_device()
        self.model.set_device_filter(dispositivo)
        if dispositivo != self._remembered_device:
            self._remembered_device = dispositivo
            repository.set_preference(DEVICE_PREF, dispositivo, 'string')
        self._update_center()
        self._update_view_header()
        self._select_first()
        self._update_actions()
        self._update_status_summary()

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
        juegos = self._selected_games()
        if len(juegos) > 1:
            self._show_summary(juegos)
        elif juegos:
            self._show_game(juegos[0])
            self._remember_game(juegos[0])
        else:
            self._show_game(None)
        self._update_actions()
        self._update_status_summary()

    def _remember_game(self, juego):
        '''Keep the selected IDGAME so the next start re-selects it.'''
        if self._refreshing or not juego.idgame:
            return
        if juego.idgame == self._remembered_idgame:
            return
        self._remembered_idgame = juego.idgame
        repository.set_preference(IDGAME_PREF, juego.idgame, 'string')

    def _show_summary(self, juegos):
        '''Show an aggregated panel while several games are selected.

        Rename stays a single-game action, so the panel explains that batch
        Extract/Delete apply to every selected game.
        '''
        dispositivos = []
        for juego in juegos:
            if juego.device and juego.device not in dispositivos:
                dispositivos.append(juego.device)
        total = sum(juego.size_gb for juego in juegos)

        self.cover.clear()
        self.cover.setText(self.count_text(len(juegos), 'game'))
        self.cover.setToolTip(self.tr('Multiple games are selected.'))
        self.cover_status.setText('')
        self.disc.clear()
        self.disc.setText(self.tr('No disc art'))
        self.disc.setToolTip('')
        self.disc_status.setText('')
        self.detail_title.setText(
            self.tr('%d games selected') % len(juegos))
        self.chip_id.setText(self.count_text(len(juegos), 'game'))
        self.chip_partition.setText(', '.join(dispositivos) or '—')
        self.detail_notice.setText(self.tr(
            'Batch actions apply to every selected game. Rename is only '
            'available for one game at a time.'))
        self.detail_notice.setVisible(True)
        for clave, valor in self.meta_values.items():
            valor.setText('%.2f GB' % total if clave == 'size' else '—')
        self.synopsis.setText(self.tr(
            'Use Extract or Delete to act on every selected game.'))

    def _show_game(self, juego):
        if juego is None:
            self._clear_art()
            self.detail_notice.setVisible(False)
            self.detail_title.setText(self.tr('No game selected'))
            self.chip_id.setText('—')
            self.chip_partition.setText('—')
            for valor in self.meta_values.values():
                valor.setText('—')
            self.synopsis.setText(self.tr('Select a game to see its details.'))
            return

        detalles = repository.load_details(juego)
        self._render_game_art(juego)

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

    # -------------------------------------------------------------------- art

    def _clear_art(self):
        self.cover.clear()
        self.cover.setText(self.tr('No cover'))
        self.cover.setToolTip(self.tr('Select a game to see its cover.'))
        self.cover_status.setText('')
        self.disc.clear()
        self.disc.setText(self.tr('No disc art'))
        self.disc.setToolTip('')
        self.disc_status.setText('')

    def _render_game_art(self, juego, request=True):
        '''Show the configured cover kind plus the configured disc kind.'''
        self._render_artwork(
            juego, self.covers.settings.cover_kind, self.cover,
            self.cover_status, self.tr('No cover'), request=request)
        self._render_artwork(
            juego, self.covers.settings.disc_kind, self.disc,
            self.disc_status, self.tr('No disc art'), request=request)

    def _render_artwork(self, juego, kind, label, status_label, placeholder,
                        request=True):
        idgame = juego.idgame or ''
        cached = self.covers.cached_path(idgame, kind) if idgame else ''
        path = cached
        if not path and kind in ('front', '3d', 'back'):
            # Keep showing artwork copied by the legacy GTK front-end while
            # the new cache fills in.
            path = juego.cover_path or ''
        pixmap = QPixmap(path) if path else QPixmap()
        if pixmap.isNull():
            label.clear()
            label.setText(placeholder)
            label.setToolTip(
                self.tr('No cover image found for %s.')
                % (idgame or self.tr('this game')))
        else:
            label.setText('')
            label.setToolTip(path)
            label.setPixmap(pixmap.scaled(
                max(1, label.width() - 4), max(1, label.height() - 4),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))

        if request and idgame and not cached:
            # Automatic loading follows the thumbnail switch and the offline
            # autofetch gate; the Download buttons bypass both.
            self.covers.request(idgame, kind)
        estado = 'cached' if not pixmap.isNull() \
            else self.covers.status(idgame, kind)
        self._set_art_status(
            status_label, estado, self.covers.error_text(idgame, kind))

    def _set_art_status(self, label, estado, error=''):
        textos = {
            cover_ui.STATUS_CACHED: self.tr('Cached'),
            cover_ui.STATUS_MISSING: self.tr('Missing'),
            cover_ui.STATUS_FAILED: self.tr('Load failed'),
            cover_ui.STATUS_LOADING: self.tr('Loading…'),
        }
        label.setText(textos.get(estado, self.tr('Missing')))
        label.setToolTip(error or '')

    def _on_cover_fetched(self, result):
        '''Refresh the row and the details panel when artwork arrives.'''
        if result is None:
            return
        self.model.refresh_cover(result.idgame)
        juego = self._selected_game()
        if juego is not None and juego.idgame == result.idgame:
            self._render_game_art(juego)

    def _current_art_kind(self):
        objetivo = self.art_target.currentData()
        if objetivo == 'disc':
            return self.covers.settings.disc_kind
        return self.covers.settings.cover_kind

    # ---------------------------------------------------------- context menu

    def _partition_path(self, device):
        '''Folder that represents the partition on disk, or ``''``.

        FAT32 ``wbfs`` folders open at their mount root; WBFS partitions have
        no kernel filesystem, so they are only openable while mounted.
        '''
        particion = self._partition_for(device)
        if particion is not None and particion.library_path:
            return (os.path.dirname(particion.library_path)
                    or particion.library_path)
        return self._mount_point(device)

    @staticmethod
    def _mount_point(device):
        if not device:
            return ''
        desescapar = getattr(repository, '_unescape_mount', lambda texto: texto)
        try:
            with open('/proc/mounts', encoding='utf-8', errors='replace') as tabla:
                for linea in tabla:
                    campos = linea.split()
                    if len(campos) >= 2 and desescapar(campos[0]) == device:
                        return desescapar(campos[1])
        except OSError:
            return ''
        return ''

    def _build_context_menu(self, juego):
        '''Context menu for one game (empty when nothing is selected).'''
        menu = QMenu(self)
        menu.setObjectName('gameContextMenu')
        if juego is None:
            return menu
        titulo = juego.title or juego.idgame

        copiar_titulo = menu.addAction(self.tr('Copy title'))
        copiar_titulo.setObjectName('contextCopyTitle')
        copiar_titulo.triggered.connect(lambda: self._copy_text(titulo))

        copiar_id = menu.addAction(self.tr('Copy IDGAME'))
        copiar_id.setObjectName('contextCopyIdgame')
        copiar_id.triggered.connect(lambda: self._copy_text(juego.idgame))

        menu.addSeparator()

        descargar = menu.addAction(self.tr('Download cover/disc art'))
        descargar.setObjectName('contextDownloadCovers')
        descargar.triggered.connect(
            lambda: self._download_covers_for_game(juego))
        borrar_arte = menu.addAction(self.tr('Delete local cover'))
        borrar_arte.setObjectName('contextDeleteCover')
        borrar_arte.triggered.connect(
            lambda: self._delete_local_cover(juego))

        menu.addSeparator()

        ruta = self._partition_path(juego.device)
        abrir = menu.addAction(self.tr('Open partition'))
        abrir.setObjectName('contextOpenPartition')
        abrir.setEnabled(bool(ruta))
        if ruta:
            abrir.triggered.connect(lambda: self._launch(
                repository.get_preference(OPEN_DIR_PREF, 'xdg-open'), ruta,
                self.tr('Open partition')))
        else:
            abrir.setToolTip(self.tr('The partition is not mounted.'))

        wiitdb = menu.addAction(self.tr('View on WiiTDB'))
        wiitdb.setObjectName('contextViewWiitdb')
        wiitdb.setEnabled(repository.load_details(juego).has_metadata)
        if wiitdb.isEnabled():
            wiitdb.triggered.connect(lambda: self._open_url(
                WII_TDB_GAME_URL % juego.idgame, self.tr('View on WiiTDB')))

        buscar = menu.addMenu(self.tr('Search the web'))
        buscar.setObjectName('contextSearch')
        for etiqueta, clave, defecto in SEARCH_ENGINES:
            accion = buscar.addAction(etiqueta)
            accion.setObjectName('contextSearch%s' % etiqueta)
            accion.triggered.connect(
                lambda _=False, c=clave, d=defecto, j=juego:
                self._open_url(self._search_url(c, d, j),
                               self.tr('Search the web')))
        return menu

    def _show_game_context_menu(self, posicion):
        fila = self.table.indexAt(posicion).row()
        juego = self.model.game_at(fila) if fila >= 0 else None
        if juego is None:
            juego = self._selected_game()
        menu = self._build_context_menu(juego)
        self._context_menu = menu
        if menu.actions():
            menu.exec(self.table.viewport().mapToGlobal(posicion))
        menu.deleteLater()
        self._context_menu = None

    def _copy_text(self, texto):
        QGuiApplication.clipboard().setText(texto or '')
        self.statusBar().showMessage(
            self.tr('Copied to the clipboard'), 2000)

    def _search_url(self, clave, defecto, juego):
        '''Fill a search template from the preferences with the game title.'''
        plantilla = repository.get_preference(clave, defecto)
        titulo = urllib.parse.quote(juego.title or juego.idgame, safe='')
        if '%s' not in plantilla:
            return plantilla
        try:
            return plantilla % titulo
        except (TypeError, ValueError):
            return plantilla

    def _open_url(self, url, titulo):
        self._launch(
            repository.get_preference(OPEN_WEB_PREF, 'xdg-open'), url, titulo)

    def _launch(self, comando, destino, titulo):
        argumentos = shlex.split(comando) or ['xdg-open']
        try:
            subprocess.Popen(
                argumentos + [destino], stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, close_fds=True)
        except OSError as error:
            QMessageBox.warning(self, titulo, str(error))

    # --------------------------------------------------------------- artwork

    def _art_kind_label(self, kind):
        if kind in ('disc', 'disc_custom'):
            return self.tr('Disc art')
        return self.tr('Cover')

    def _cover_task(self, idgame, kind, force=False):
        '''One cover download as a task-queue job (no partition lock needed).'''
        solicitud = self.covers.request_for(idgame, kind)
        cache = self.covers.cache

        def _run(cancel_event, _on_progress=None):
            if cancel_event is not None and cancel_event.is_set():
                return None
            resultado = cache.fetch(solicitud, force=force)
            if cancel_event is not None and cancel_event.is_set():
                return None
            self.covers.record(resultado)
            return resultado

        return Task(JobKind.COVER, handler=_run)

    def _start_cover_batch(self, pares, title=None):
        tareas = []
        for juego, kind in pares:
            etiqueta = '%s · %s' % (
                juego.idgame or juego.title, self._art_kind_label(kind))
            tareas.append((self._cover_task(juego.idgame, kind), etiqueta))
        if not tareas:
            self.statusBar().showMessage(
                self.tr('Select at least one game'), 4000)
            return False
        return self._start_batch(
            'cover', tareas, title or self.tr('Downloading covers…'),
            grouped=True)

    def download_selected_covers(self):
        juegos = self._selected_games()
        if not juegos:
            self.statusBar().showMessage(
                self.tr('Select at least one game'), 4000)
            return False
        pares = [(juego, kind) for juego in juegos
                 for kind in (self.covers.settings.cover_kind,
                              self.covers.settings.disc_kind)]
        return self._start_cover_batch(pares)

    def download_all_covers(self):
        if not self._games:
            self.statusBar().showMessage(
                self.tr('The library is empty'), 4000)
            return False
        pares = [(juego, kind) for juego in self._games
                 for kind in (self.covers.settings.cover_kind,
                              self.covers.settings.disc_kind)]
        return self._start_cover_batch(
            pares, self.tr('Downloading all covers…'))

    def _download_covers_for_game(self, juego):
        return self._start_cover_batch(
            [(juego, kind) for kind in (self.covers.settings.cover_kind,
                                        self.covers.settings.disc_kind)],
            self.tr('Downloading cover/disc art…'))

    def download_current_art(self):
        juego = self._selected_game()
        if juego is None:
            return False
        kind = self._current_art_kind()
        etiqueta = '%s · %s' % (
            juego.idgame or juego.title, self._art_kind_label(kind))
        return self._start_batch(
            'cover', [(self._cover_task(juego.idgame, kind, force=True),
                       etiqueta)],
            self.tr('Downloading %s…') % self._art_kind_label(kind),
            grouped=True)

    def replace_current_art(self):
        '''Replace the selected cached image with a local PNG/JPEG.'''
        juego = self._selected_game()
        if juego is None:
            return False
        kind = self._current_art_kind()
        ruta, _filtro = QFileDialog.getOpenFileName(
            self, self.tr('Replace artwork'),
            '', self.tr('Images (*.png *.jpg *.jpeg)'))
        if not ruta:
            return False
        try:
            with open(ruta, 'rb') as stream:
                datos = stream.read()
        except OSError as error:
            QMessageBox.warning(self, self.tr('Replace artwork'), str(error))
            return False
        resultado = self.covers.replace(juego.idgame, kind, datos)
        if not resultado.ok:
            QMessageBox.warning(
                self, self.tr('Replace artwork'),
                resultado.error or self.tr('Unknown error'))
            return False
        self.model.refresh_cover(juego.idgame)
        self._render_game_art(juego, request=False)
        self.statusBar().showMessage(
            self.tr('Artwork replaced from %s') % os.path.basename(ruta), 5000)
        return True

    def delete_current_art(self):
        juego = self._selected_game()
        if juego is None:
            return False
        kind = self._current_art_kind()
        etiqueta = self._art_kind_label(kind)
        if QMessageBox.question(
                self, self.tr('Delete cached artwork'),
                self.tr('Delete the cached %(kind)s for %(game)s?') % {
                    'kind': etiqueta,
                    'game': juego.title or juego.idgame},
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return False
        eliminados = self.covers.delete(juego.idgame, kind)
        self.model.refresh_cover(juego.idgame)
        self._render_game_art(juego, request=False)
        self.statusBar().showMessage(
            self.tr('Deleted %d cached file(s)') % eliminados, 5000)
        return True

    def _delete_local_cover(self, juego):
        '''Delete every cached front/3D/full cover of one game.'''
        eliminados = 0
        for kind in ('front', '3d', 'back'):
            eliminados += self.covers.delete(juego.idgame, kind)
        self.model.refresh_cover(juego.idgame)
        if self._selected_game() is not None \
                and self._selected_game().idgame == juego.idgame:
            self._render_game_art(self._selected_game(), request=False)
        self.statusBar().showMessage(
            self.tr('Deleted %d cached cover file(s)') % eliminados, 5000)
        return eliminados

    def _refresh_cover_ui(self, request=True):
        self.model.refresh_all_covers()
        juego = self._selected_game()
        if juego is not None:
            self._render_game_art(juego, request=request)

    # ---------------------------------------------------------------- writes

    def _precheck_add_images(self, device, ficheros, rejected=None):
        '''Validate picked images and skip the rejected ones.

        `repository.check_add_image()` reports missing files, unsupported or
        non-Wii images and games/files already present, so the window groups
        those reasons and queues only the accepted paths instead of relying on
        the external helper to fail later.  `seen_paths` makes repeated picks
        (same path or inode) fail as duplicates inside one batch.  *rejected*
        receives ``(name, reason, duplicate)`` tuples for folder summaries.
        '''
        validos = []
        problemas = []
        vistos = []
        for ruta in ficheros:
            comprobacion = repository.check_add_image(
                device, ruta, seen_paths=vistos)
            if comprobacion.ok:
                validos.append(comprobacion.image_path)
                vistos.append(comprobacion.image_path)
                continue
            motivo = comprobacion.message.replace('\n', ' ')
            nombre = os.path.basename(ruta)
            problemas.append('%s: %s' % (nombre, motivo))
            if rejected is not None:
                rejected.append((nombre, motivo, bool(comprobacion.duplicate)))
        return validos, problemas

    def add_games(self):
        '''Pick images and queue one ADD task per file for the current partition.'''
        particion = self._current_partition()
        if particion is None:
            QMessageBox.information(
                self, self.tr('Add games'),
                self.tr('Select a WBFS partition first.'))
            return
        if particion.kind != 'wbfs' or particion.library_path:
            QMessageBox.information(
                self, self.tr('Add games'),
                self.tr('Adding games is only available on WBFS partitions.'))
            return

        inicio = repository.get_preference(ADD_DIR_PREF, os.getcwd())
        ficheros, _ = QFileDialog.getOpenFileNames(
            self, self.tr('Add games'), inicio,
            self.tr('Wii images (*.iso *.wbfs *.wdf)'))
        if not ficheros:
            return
        repository.set_preference(
            ADD_DIR_PREF, os.path.dirname(ficheros[0]), 'string')

        validos, problemas = self._precheck_add_images(
            particion.device, ficheros)
        if problemas:
            QMessageBox.warning(
                self, self.tr('Add games'),
                self.tr('Some files were skipped:\n%s')
                % '\n'.join(problemas))
        if not validos:
            return

        tareas = [
            (Task(JobKind.ADD, (particion.device, ruta),
                  priority=Priority.HIGH), os.path.basename(ruta))
            for ruta in validos
        ]
        self._start_batch('add', tareas, self.tr('Adding games…'))

    def add_archives(self):
        '''Unpack picked RAR/7z archives and add their images.

        Each archive is a queue job (`repository.rar_add_task`), so unpacking
        and the per-image add report progress and can be cancelled.  The
        summary counts added, skipped (game already stored) and failed images.
        '''
        particion = self._current_partition()
        if particion is None or particion.kind != 'wbfs' \
                or particion.library_path:
            QMessageBox.information(
                self, self.tr('Add archive'),
                self.tr('Select a WBFS partition first.'))
            return
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return
        if not repository.archive_tools():
            QMessageBox.critical(
                self, self.tr('Add archive'),
                self.tr('No RAR/7z extractor was found; install unrar or 7z.'))
            return

        inicio = repository.get_preference(ADD_DIR_PREF, os.getcwd())
        ficheros, _ = QFileDialog.getOpenFileNames(
            self, self.tr('Add archive'), inicio,
            self.tr('RAR/7z archives (*.rar *.7z)'))
        if not ficheros:
            return
        repository.set_preference(
            ADD_DIR_PREF, os.path.dirname(ficheros[0]), 'string')

        tareas = [
            (repository.rar_add_task(particion.device, ruta,
                                     priority=Priority.HIGH),
             os.path.basename(ruta))
            for ruta in ficheros
        ]
        self._start_batch(
            'add_archive', tareas, self.tr('Adding archives…'),
            collect=self._collect_archive)

    def add_folder(self):
        '''Scan a folder recursively and queue its images and archives.

        The scan is the data-layer `repository.scan_add_directory()`, images
        go through the usual `check_add_image()` pre-check and archives become
        `rar_add_task()` jobs.  The batch shows current/total progress, can be
        cancelled and ends with duplicate/bad-image/failure counts.
        '''
        particion = self._current_partition()
        if particion is None or particion.kind != 'wbfs' \
                or particion.library_path:
            QMessageBox.information(
                self, self.tr('Add folder'),
                self.tr('Select a WBFS partition first.'))
            return
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return

        inicio = repository.get_preference(ADD_DIR_PREF, os.getcwd())
        carpeta = QFileDialog.getExistingDirectory(
            self, self.tr('Add folder'), inicio)
        if not carpeta:
            return
        repository.set_preference(ADD_DIR_PREF, carpeta, 'string')

        escaneo = repository.scan_add_directory(carpeta)
        if escaneo.errors:
            QMessageBox.warning(
                self, self.tr('Add folder'),
                self.tr('Some folders could not be read:\n%s')
                % '\n'.join(escaneo.errors))
        if not escaneo.images and not escaneo.archives:
            QMessageBox.information(
                self, self.tr('Add folder'),
                self.tr('No ISO/WBFS/WDF image or RAR/7z archive was found '
                        'in %s.') % carpeta)
            return

        rechazados = []
        validos, problemas = self._precheck_add_images(
            particion.device, escaneo.images, rejected=rechazados)
        if not validos and not escaneo.archives:
            QMessageBox.warning(
                self, self.tr('Add folder'),
                self.tr('No game can be added from %s:\n%s')
                % (carpeta, '\n'.join(problemas)
                   or self.tr('No supported image was found.')))
            return

        tareas = [
            (Task(JobKind.ADD, (particion.device, ruta),
                  priority=Priority.HIGH), os.path.basename(ruta))
            for ruta in validos
        ]
        tareas.extend(
            (repository.rar_add_task(particion.device, ruta,
                                     priority=Priority.HIGH),
             os.path.basename(ruta))
            for ruta in escaneo.archives)
        duplicados = sum(1 for _nombre, _motivo, copia in rechazados if copia)
        preset = {
            'skipped': duplicados,
            'duplicates': duplicados,
            'invalid': len(rechazados) - duplicados,
            'failures': ['%s: %s' % (nombre, motivo)
                         for nombre, motivo, copia in rechazados if not copia],
        }
        self._start_batch(
            'add_folder', tareas, self.tr('Adding folder…'),
            collect=self._collect_directory_task, preset=preset)

    def extract_game(self):
        '''Extract the selection through the task queue.

        One game keeps the single-file flow; several games share one target
        directory and one output format and run sequentially in the queue.
        '''
        juegos = self._selected_games()
        if not juegos:
            return
        if len(juegos) > 1:
            self._extract_games_batch(juegos)
            return
        juego = juegos[0]

        inicio = repository.get_preference(EXTRACT_DIR_PREF, os.getcwd())
        destino = QFileDialog.getExistingDirectory(
            self, self.tr('Extract game'), inicio)
        if not destino:
            return

        etiquetas = [self.tr('ISO image'), self.tr('WBFS image'),
                     self.tr('WDF image')]
        etiqueta, aceptado = QInputDialog.getItem(
            self, self.tr('Extract game'), self.tr('Output format'),
            etiquetas, 0, False)
        if not aceptado or not etiqueta:
            return
        formato = EXTRACT_FORMATS[etiquetas.index(etiqueta)]

        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return

        destino = os.path.abspath(destino)
        formato_salida = repository.get_preference(
            WBFS_OUTPUT_PREF, repository.DEFAULT_WBFS_OUTPUT)
        objetivo = repository.extract_target(
            juego, destino, formato, wbfs_format=formato_salida)
        if objetivo.existing:
            respuesta = QMessageBox.question(
                self, self.tr('Extract game'),
                self.tr('%s already exists. Overwrite it?') % objetivo.path,
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if respuesta != QMessageBox.StandardButton.Yes:
                return
            objetivo = repository.extract_target(
                juego, destino, formato, wbfs_format=formato_salida,
                overwrite=True)
        if not objetivo.ok:
            QMessageBox.critical(
                self, self.tr('Extract game'),
                self.tr('The game cannot be extracted to %s:\n%s')
                % (destino, objetivo.message))
            return

        salida = objetivo.path
        if objetivo.existing:
            try:
                os.remove(salida)
            except OSError as error:
                QMessageBox.critical(
                    self, self.tr('Extract game'), str(error))
                return

        repository.set_preference(EXTRACT_DIR_PREF, destino, 'string')
        tarea = Task(
            JobKind.EXTRACT,
            (juego.device, juego.idgame, formato, destino, formato_salida),
            priority=Priority.HIGH)

        def _verify(_tarea):
            if formato == 'wbfs':
                # The tool names the file after the on-disc title, which may
                # differ from the stored one; the exit code is authoritative.
                return None
            if not os.path.exists(salida):
                return self.tr('%s was not created') % salida
            return None

        if self._start_batch(
                'extract', [(tarea, juego.title or juego.idgame)],
                self.tr('Extracting game…'), verify=_verify) \
                and self._batch is not None:
            self._batch['output'] = salida

    def _extract_games_batch(self, juegos):
        '''Extract several games into one directory, sequentially.

        Targets are validated up front with `repository.extract_target()` so
        unwritable folders, missing titles or the FAT 4 GiB limit are reported
        before the queue starts.  Existing files are confirmed once, then every
        accepted game becomes one task; the queue serialises them and the
        progress dialog reports the current position over the total.
        '''
        inicio = repository.get_preference(EXTRACT_DIR_PREF, os.getcwd())
        destino = QFileDialog.getExistingDirectory(
            self, self.tr('Extract games'), inicio)
        if not destino:
            return

        etiquetas = [self.tr('ISO image'), self.tr('WBFS image'),
                     self.tr('WDF image')]
        etiqueta, aceptado = QInputDialog.getItem(
            self, self.tr('Extract games'), self.tr('Output format'),
            etiquetas, 0, False)
        if not aceptado or not etiqueta:
            return
        formato = EXTRACT_FORMATS[etiquetas.index(etiqueta)]

        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return

        destino = os.path.abspath(destino)
        formato_salida = repository.get_preference(
            WBFS_OUTPUT_PREF, repository.DEFAULT_WBFS_OUTPUT)

        preparados = []
        existentes = []
        problemas = []
        for juego in juegos:
            etiqueta_juego = juego.title or juego.idgame
            objetivo = repository.extract_target(
                juego, destino, formato, wbfs_format=formato_salida)
            if objetivo.existing:
                # The probe flags existing files when overwrite is false; ask
                # once for the whole batch and validate the remaining limits.
                objetivo = repository.extract_target(
                    juego, destino, formato, wbfs_format=formato_salida,
                    overwrite=True)
                if objetivo.ok:
                    existentes.append(objetivo.path)
            if not objetivo.ok:
                problemas.append('%s: %s' % (
                    etiqueta_juego, objetivo.message.replace('\n', ' ')))
                continue
            preparados.append((juego, etiqueta_juego, objetivo.path))

        if problemas:
            QMessageBox.warning(
                self, self.tr('Extract games'),
                self.tr('Some games were skipped:\n%s')
                % '\n'.join(problemas))
        if not preparados:
            return

        if existentes:
            respuesta = QMessageBox.question(
                self, self.tr('Extract games'),
                self.tr('%d files already exist. Overwrite them?')
                % len(existentes),
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if respuesta != QMessageBox.StandardButton.Yes:
                return
            for ruta in existentes:
                try:
                    os.remove(ruta)
                except OSError as error:
                    QMessageBox.critical(
                        self, self.tr('Extract games'), str(error))
                    return

        repository.set_preference(EXTRACT_DIR_PREF, destino, 'string')
        salidas = {}
        tareas = []
        for juego, etiqueta_juego, salida in preparados:
            tarea = Task(
                JobKind.EXTRACT,
                (juego.device, juego.idgame, formato, destino, formato_salida),
                priority=Priority.HIGH)
            salidas[tarea.id] = salida
            tareas.append((tarea, etiqueta_juego))

        def _verify(tarea):
            if formato == 'wbfs':
                # The on-disc title may differ from the stored one; the exit
                # code of the helper is authoritative.
                return None
            salida = salidas.get(tarea.id)
            if salida and not os.path.exists(salida):
                return self.tr('%s was not created') % salida
            return None

        self._start_batch(
            'extract', tareas, self.tr('Extracting games…'), verify=_verify,
            selection=(
                'games',
                tuple((juego.device, juego.idgame) for juego in juegos)))

    # ------------------------------------------------------- clone / convert

    def clone_game(self):
        '''Clone the selected game 1:1 into another WBFS partition.

        `repository.clone_target()` validates the pair before the confirmation
        (WBFS source and target, a different partition, no duplicate IDGAME,
        enough free space), so the wrapper only runs once every blocking
        problem has been reported.  The target library is reloaded afterwards.
        '''
        juego = self._selected_game()
        if juego is None:
            return
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return
        try:
            require_tool(config.WBFS_APP, 'wiithon_wrapper')
        except ToolUnavailable as error:
            QMessageBox.critical(self, self.tr('Clone game'), str(error))
            return
        origen = self._partition_for(juego.device)
        candidatos = self._clone_targets(origen)
        if not candidatos:
            QMessageBox.information(
                self, self.tr('Clone game'),
                self.tr('No other WBFS partition is available as the clone '
                        'target.'))
            return

        etiquetas = ['%s · %s (%.1f GB free)'
                     % (particion.device, particion.title, particion.free_gb)
                     for particion in candidatos]
        etiqueta, aceptado = QInputDialog.getItem(
            self, self.tr('Clone game'), self.tr('Target partition'),
            etiquetas, 0, False)
        if not aceptado or not etiqueta:
            return
        destino = candidatos[etiquetas.index(etiqueta)].device

        objetivo = repository.clone_target(juego, destino)
        if not objetivo.ok:
            QMessageBox.critical(
                self, self.tr('Clone game'),
                self.tr('The game cannot be cloned to %s:\n%s')
                % (destino, objetivo.message))
            return

        if objetivo.required_bytes <= 0:
            pregunta = self.tr('Clone “%s” from %s to %s?') % (
                juego.title or juego.idgame, objetivo.source, objetivo.target)
        elif objetivo.free_bytes >= 0:
            pregunta = self.tr(
                'Clone “%s” from %s to %s?\n\n%.2f GiB will be copied and '
                '%.2f GiB is free on the target.') % (
                    juego.title or juego.idgame, objetivo.source,
                    objetivo.target, objetivo.required_bytes / 1024 ** 3,
                    objetivo.free_bytes / 1024 ** 3)
        else:
            pregunta = self.tr(
                'Clone “%s” from %s to %s?\n\n%.2f GiB will be copied; the '
                'free space of the target is unknown.') % (
                    juego.title or juego.idgame, objetivo.source,
                    objetivo.target, objetivo.required_bytes / 1024 ** 3)
        if objetivo.warnings:
            pregunta += '\n\n' + '\n'.join(objetivo.warnings)
        if QMessageBox.question(
                self, self.tr('Clone game'), pregunta,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return

        self._start_write(
            repository.clone_game, juego, destino,
            on_success=self._clone_succeeded,
            busy=self.tr('Cloning %s…') % (juego.title or juego.idgame),
            progress=True)

    def _clone_succeeded(self, resultado):
        '''Announce the clone and refresh the target partition.'''
        destino = resultado.refresh_device or resultado.target_device
        self.statusBar().showMessage(
            self.tr('%s was cloned to %s')
            % (resultado.game.title or resultado.game.idgame, destino), 8000)
        # Move the sidebar to the target before syncing, so the reloaded list
        # shows the clone instead of the source partition.
        self._remembered_device = destino
        self.sidebar_list.setCurrentRow(-1)
        self._refresh_after_write(
            ('game', resultado.target_device, resultado.game.idgame))

    def clone_all_games(self):
        '''Clone every game of the current WBFS partition into another one.

        The source is the partition selected in the sidebar; the target is
        picked from the other WBFS partitions.  `repository.clone_all_target()`
        validates both sides and predicts the copied size before the
        confirmation, then `clone_all_task()` runs the batch in the queue with
        current/total progress and cancellation.  The window switches to the
        target partition and reloads it when the batch ends.
        '''
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return
        origen = self._current_partition()
        if origen is None or origen.kind != 'wbfs' or origen.library_path:
            QMessageBox.information(
                self, self.tr('Clone all games'),
                self.tr('Select a WBFS partition first.'))
            return
        try:
            require_tool(config.WBFS_APP, 'wiithon_wrapper')
        except ToolUnavailable as error:
            QMessageBox.critical(
                self, self.tr('Clone all games'), str(error))
            return

        candidatos = self._clone_targets(origen)
        if not candidatos:
            QMessageBox.information(
                self, self.tr('Clone all games'),
                self.tr('No other WBFS partition is available as the clone '
                        'target.'))
            return

        etiquetas = ['%s · %s (%.1f GB free)'
                     % (particion.device, particion.title, particion.free_gb)
                     for particion in candidatos]
        etiqueta, aceptado = QInputDialog.getItem(
            self, self.tr('Clone all games'), self.tr('Target partition'),
            etiquetas, 0, False)
        if not aceptado or not etiqueta:
            return
        destino = candidatos[etiquetas.index(etiqueta)].device

        plan = repository.clone_all_target(origen.device, destino)
        if not plan.ok:
            QMessageBox.critical(
                self, self.tr('Clone all games'),
                self.tr('The games cannot be cloned to %s:\n%s')
                % (destino, plan.message))
            return
        if plan.total_games == 0:
            QMessageBox.information(
                self, self.tr('Clone all games'),
                '\n'.join(plan.warnings)
                or self.tr('The source partition %s has no games to clone.')
                % origen.device)
            return

        if plan.to_clone:
            pregunta = self.tr(
                'Clone %d game(s) from %s to %s?\n\n%.2f GiB will be copied '
                'and %.2f GiB is free on the target.') % (
                    len(plan.to_clone), plan.source, plan.target,
                    plan.required_bytes / 1024 ** 3,
                    max(plan.free_bytes, 0) / 1024 ** 3)
        else:
            pregunta = self.tr(
                'Every game of %s is already in %s. Switch to the target '
                'partition?') % (plan.source, plan.target)
        if plan.skip_idgames:
            pregunta += '\n\n' + self.tr(
                '%d game(s) already in the target will be skipped.') \
                % len(plan.skip_idgames)
        if plan.warnings:
            pregunta += '\n\n' + '\n'.join(plan.warnings)
        if QMessageBox.question(
                self, self.tr('Clone all games'), pregunta,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return

        tarea = repository.clone_all_task(origen.device, destino)
        self._start_batch(
            'clone_all', [(tarea, destino)],
            self.tr('Cloning all games…'),
            collect=self._collect_clone_all, switch_to=destino)

    def convert_image(self):
        '''Convert one ISO/WBFS/WDF image to another format.

        `repository.convert_target()` predicts the output name and checks the
        supported pair, the bundled tool, an existing file, the FAT 4 GiB
        limit and the free space before the tool runs; the success dialog
        shows the path the helper actually created.
        '''
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return
        inicio = repository.get_preference(CONVERT_DIR_PREF, os.getcwd())
        origen, _ = QFileDialog.getOpenFileName(
            self, self.tr('Convert image'), inicio,
            self.tr('Wii images (*.iso *.wbfs *.wdf)'))
        if not origen:
            return
        origen = os.path.abspath(origen)
        formato_origen = repository.detect_format(origen)
        formatos = CONVERT_FORMATS.get(formato_origen, ())
        if not formatos:
            QMessageBox.critical(
                self, self.tr('Convert image'),
                self.tr('Unsupported image format: %s') % origen)
            return

        etiquetas = [self.tr(FORMAT_LABELS[formato]) for formato in formatos]
        etiqueta, aceptado = QInputDialog.getItem(
            self, self.tr('Convert image'), self.tr('Output format'),
            etiquetas, 0, False)
        if not aceptado or not etiqueta:
            return
        formato = formatos[etiquetas.index(etiqueta)]

        directorio = QFileDialog.getExistingDirectory(
            self, self.tr('Convert image'), os.path.dirname(origen))
        if not directorio:
            return
        directorio = os.path.abspath(directorio)

        objetivo = repository.convert_target(origen, formato, directorio)
        if objetivo.existing and objetivo.ok:
            if QMessageBox.question(
                    self, self.tr('Convert image'),
                    self.tr('%s already exists. Overwrite it?') % objetivo.path,
                    QMessageBox.StandardButton.Yes
                    | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) \
                    != QMessageBox.StandardButton.Yes:
                return
            objetivo = repository.convert_target(
                origen, formato, directorio, overwrite=True)
        if not objetivo.ok:
            QMessageBox.critical(
                self, self.tr('Convert image'),
                self.tr('The image cannot be converted to %s:\n%s')
                % (directorio, objetivo.message))
            return

        repository.set_preference(CONVERT_DIR_PREF, directorio, 'string')
        self._start_write(
            repository.convert_image, objetivo.origin, formato, directorio,
            objetivo.overwrite,
            on_success=self._conversion_succeeded,
            busy=self.tr('Converting %s…') % os.path.basename(origen),
            progress=True)

    def _conversion_succeeded(self, resultado):
        '''Show the path the helper actually wrote.'''
        self.statusBar().showMessage(
            self.tr('Conversion finished: %s') % resultado.path, 10000)
        QMessageBox.information(
            self, self.tr('Conversion finished'),
            self.tr('The image was written to:\n%s') % resultado.path)

    def rename_game(self):
        '''Edit the title and/or IDGAME of the selected game.'''
        juego = self._selected_game()
        if juego is None:
            return
        dialogo = RenameDialog(juego, self)
        if not dialogo.exec():
            return
        titulo, nuevo_id = dialogo.values()
        if titulo == juego.title and nuevo_id == juego.idgame:
            self.statusBar().showMessage(self.tr('Nothing to rename'), 3000)
            return
        self._start_write(
            _apply_rename, juego, titulo, nuevo_id,
            on_success=lambda _resultado: self._refresh_after_write(
                ('game', juego.device, nuevo_id)),
            busy=self.tr('Renaming %s…') % (juego.title or juego.idgame))

    def delete_game(self):
        '''Delete the selection: one confirmation for the whole batch.'''
        juegos = self._selected_games()
        if not juegos:
            return
        if len(juegos) > 1:
            self._delete_games_batch(juegos)
            return
        juego = juegos[0]
        pregunta = self.tr(
            'Delete “%s” from %s?\n\nThe game is removed from the '
            'partition and from the library.') % (
                juego.title or juego.idgame, juego.device)
        if QMessageBox.question(
                self, self.tr('Delete game'), pregunta,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        fila = self._selected_row()
        self._start_write(
            repository.delete_game, juego,
            on_success=lambda _resultado: self._refresh_after_write(
                ('row', fila)),
            busy=self.tr('Deleting %s…') % (juego.title or juego.idgame))

    def _delete_games_batch(self, juegos):
        '''Delete several games after one confirmation.

        The games are queued as individual DELETE tasks, so the existing task
        queue serialises them and holds the partition write lock; after the
        batch the library is reloaded and the first original row is restored.
        '''
        filas = self._selected_rows()
        fila = filas[0] if filas else 0

        nombres = '\n'.join(
            '• %s — %s' % (juego.title or juego.idgame, juego.device)
            for juego in juegos[:5])
        if len(juegos) > 5:
            nombres += '\n' + self.tr('… and %d more') % (len(juegos) - 5)
        pregunta = self.tr('Delete %d games from their partitions?') \
            % len(juegos)
        if nombres:
            pregunta += '\n\n' + nombres
        pregunta += '\n\n' + self.tr(
            'The games are removed from the partitions and from the library.')

        if QMessageBox.question(
                self, self.tr('Delete games'), pregunta,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return

        tareas = [
            (Task(JobKind.DELETE, (juego.device, juego.idgame),
                  priority=Priority.HIGH), juego.title or juego.idgame)
            for juego in juegos
        ]
        self._start_batch(
            'delete', tareas, self.tr('Deleting games…'),
            selection=('row', fila))

    def format_partition(self):
        '''Format the selected FAT32 partition after two confirmations.'''
        particion = self._current_partition()
        if particion is None or particion.kind != 'fat32' \
                or self._fat32_state(particion) == 'unmounted':
            return
        aviso = self.tr(
            'Format %s as WBFS?\n\nThis erases the whole partition and every '
            'file on it, including games that are not in the library. This '
            'cannot be undone.') % particion.device
        if QMessageBox.warning(
                self, self.tr('Format as WBFS'), aviso,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        seguro = self.tr('This cannot be undone. Format %s now?') \
            % particion.device
        if QMessageBox.warning(
                self, self.tr('Confirm format'), seguro,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        self._start_write(
            repository.format_partition, particion,
            on_success=lambda resultado: self._format_succeeded(
                particion.device, resultado),
            busy=self.tr('Formatting %s…') % particion.device)

    def _format_succeeded(self, device, resultado):
        '''Move the sidebar to the device that just became a WBFS partition.'''
        actual = getattr(resultado, 'device', '')
        if isinstance(actual, str) and actual:
            device = actual
        self.statusBar().showMessage(
            self.tr('%s was formatted as WBFS') % device, 8000)
        # Select the formatted device before syncing so the reloaded sidebar
        # keeps it as the active partition instead of falling back to "All".
        self._remembered_device = device
        repository.set_preference(DEVICE_PREF, device, 'string')
        self.sidebar_list.setCurrentRow(-1)
        self._refresh_after_write(('row', 0))

    # ---------------------------------------------------------- WIITDB import

    def _wiitdb_settings(self):
        '''Read the URL, languages and proxy shared with the GTK front-end.'''
        url = repository.get_preference(
            wiitdb_ui.URL_PREF, wiitdb_import.DEFAULT_URL).strip() \
            or wiitdb_import.DEFAULT_URL
        primary = repository.get_preference(
            wiitdb_ui.PRIMARY_PREF,
            wiitdb_ui.DEFAULT_PRIMARY).strip().upper()
        secondary = repository.get_preference(
            wiitdb_ui.SECONDARY_PREF, '').strip().upper()
        proxy = repository.get_preference(
            wiitdb_ui.PROXY_PREF, '').strip() or None
        return url, primary, secondary, proxy

    def _wiitdb_ready(self):
        if not self._write_busy():
            return True
        self.statusBar().showMessage(
            self.tr('Wait for the current operation to finish'), 3000)
        return False

    def _wiitdb_filters(self, primary, secondary):
        dialogo = wiitdb_ui.WiiTdbFilterDialog(primary, secondary, self)
        aceptado = dialogo.exec()
        filtros = dialogo.filters() if aceptado else None
        dialogo.deleteLater()
        return filtros

    def update_wiitdb_from_gametdb(self):
        '''Download the catalogue from the URL stored in Settings.'''
        if not self._wiitdb_ready():
            return False
        url, primary, secondary, proxy = self._wiitdb_settings()
        filtros = self._wiitdb_filters(primary, secondary)
        if filtros is None:
            return False
        languages, regions = filtros
        return self._start_wiitdb_job(
            wiitdb_ui.UPDATE, title=self.tr('Updating WIITDB…'), url=url,
            languages=languages, regions=regions,
            primary_language=primary or None, proxy=proxy)

    def import_wiitdb_file(self):
        '''Import a local ``wiitdb.zip``/``wiitdb.xml`` chosen by the user.'''
        if not self._wiitdb_ready():
            return False
        archivo, _filtro = QFileDialog.getOpenFileName(
            self, self.tr('Import WIITDB'), os.path.expanduser('~'),
            self.tr('WIITDB archives (*.zip *.xml);;All files (*)'))
        if not archivo:
            return False
        _url, primary, secondary, _proxy = self._wiitdb_settings()
        filtros = self._wiitdb_filters(primary, secondary)
        if filtros is None:
            return False
        languages, regions = filtros
        return self._start_wiitdb_job(
            wiitdb_ui.IMPORT, title=self.tr('Importing WIITDB…'),
            source=archivo, languages=languages, regions=regions,
            primary_language=primary or None)

    def _start_wiitdb_job(self, mode, *, title='', fetcher=None, **options):
        '''Run one download/import in a worker thread with a cancel button.'''
        if not self._wiitdb_ready():
            return False
        default_title = (self.tr('Updating WIITDB…')
                         if mode == wiitdb_ui.UPDATE
                         else self.tr('Importing WIITDB…'))
        self._wiitdb_mode = mode
        self._wiitdb_ok = None
        self._wiitdb_result = None
        self._wiitdb_error = ''
        self._wiitdb_cancelled = False
        self._wiitdb_label = title or default_title
        self._wiitdb_cancel = threading.Event()
        self._wiitdb_thread = QThread(self)
        self._wiitdb_worker = wiitdb_ui.WiiTdbWorker(
            mode, cancel_event=self._wiitdb_cancel, fetcher=fetcher,
            **options)
        self._wiitdb_worker.moveToThread(self._wiitdb_thread)
        self._wiitdb_thread.started.connect(self._wiitdb_worker.run)
        self._wiitdb_worker.progressed.connect(self._on_wiitdb_progress)
        self._wiitdb_worker.finished.connect(self._on_wiitdb_succeeded)
        self._wiitdb_worker.failed.connect(self._on_wiitdb_failed)
        self._wiitdb_worker.cancelled.connect(self._on_wiitdb_cancelled)
        self._wiitdb_worker.finished.connect(self._wiitdb_thread.quit)
        self._wiitdb_worker.failed.connect(self._wiitdb_thread.quit)
        self._wiitdb_worker.cancelled.connect(self._wiitdb_thread.quit)
        self._wiitdb_thread.finished.connect(self._on_wiitdb_thread_finished)

        self._show_wiitdb_progress(self._wiitdb_label)
        self._update_actions()
        self._wiitdb_thread.start()
        return True

    def _show_wiitdb_progress(self, titulo):
        self._wiitdb_progress = QProgressDialog(self)
        self._wiitdb_progress.setLabelText(titulo)
        self._wiitdb_progress.setRange(0, 0)
        self._wiitdb_progress.setWindowTitle(self.tr('Wiithon'))
        self._wiitdb_progress.setWindowModality(
            Qt.WindowModality.WindowModal)
        self._wiitdb_progress.setMinimumDuration(0)
        self._wiitdb_progress.setAutoClose(False)
        self._wiitdb_progress.setAutoReset(False)
        self._wiitdb_cancel_button = QPushButton(
            self.tr('Cancel'), self._wiitdb_progress)
        self._wiitdb_progress.setCancelButton(self._wiitdb_cancel_button)
        self._wiitdb_progress.canceled.connect(self._cancel_wiitdb)
        self._wiitdb_progress.show()

    def _cancel_wiitdb(self):
        evento = self._wiitdb_cancel
        if evento is None or evento.is_set():
            return
        evento.set()
        dialogo = self._wiitdb_progress
        if dialogo is not None:
            dialogo.setLabelText(self.tr('Cancelling…'))
        boton = self._wiitdb_cancel_button
        if boton is not None:
            boton.setEnabled(False)

    def _close_wiitdb_progress(self):
        dialogo = self._wiitdb_progress
        self._wiitdb_progress = None
        self._wiitdb_cancel_button = None
        self._wiitdb_label = ''
        if dialogo is not None:
            dialogo.close()
            dialogo.deleteLater()

    def _on_wiitdb_progress(self, stage, current, total):
        '''Show the stage label and, when available, a bounded progress bar.'''
        dialogo = self._wiitdb_progress
        if dialogo is None:
            return
        dialogo.setLabelText(
            wiitdb_ui.progress_text(stage, current, total))
        if self._wiitdb_progress is not dialogo:
            return
        if stage in ('download', 'extract') and total > 0:
            if dialogo.maximum() != 100:
                dialogo.setRange(0, 100)
            if self._wiitdb_progress is not dialogo:
                return
            dialogo.setValue(int(current * 100 / total))
        elif stage == 'import' and total > 0:
            if dialogo.maximum() != total:
                dialogo.setRange(0, total)
            if self._wiitdb_progress is not dialogo:
                return
            dialogo.setValue(current)
        else:
            dialogo.setRange(0, 0)

    def _on_wiitdb_succeeded(self, resultado):
        self._wiitdb_ok = True
        self._wiitdb_result = resultado

    def _on_wiitdb_failed(self, mensaje):
        self._wiitdb_ok = False
        self._wiitdb_error = mensaje

    def _on_wiitdb_cancelled(self):
        self._wiitdb_ok = False
        self._wiitdb_cancelled = True

    def _on_wiitdb_thread_finished(self):
        hilo = self._wiitdb_thread
        self._wiitdb_thread = None
        self._wiitdb_worker = None
        self._wiitdb_cancel = None
        self._close_wiitdb_progress()
        if hilo is not None:
            hilo.deleteLater()

        modo = self._wiitdb_mode
        correcto = self._wiitdb_ok
        resultado = self._wiitdb_result
        cancelado = self._wiitdb_cancelled
        mensaje = self._wiitdb_error
        self._wiitdb_ok = None
        self._wiitdb_result = None
        self._wiitdb_cancelled = False
        self._wiitdb_error = ''
        self._update_actions()

        if self._close_pending:
            self._close_pending = False
            QTimer.singleShot(0, self.close)
            return
        if cancelado:
            self.statusBar().showMessage(
                self.tr('WIITDB update cancelled')
                if modo == wiitdb_ui.UPDATE
                else self.tr('WIITDB import cancelled'), 5000)
            return
        if correcto:
            self._refresh_detail_metadata()
            titulo = (self.tr('WIITDB updated')
                      if modo == wiitdb_ui.UPDATE
                      else self.tr('WIITDB imported'))
            QMessageBox.information(
                self, titulo, wiitdb_ui.stats_text(resultado))
            return
        QMessageBox.critical(
            self,
            self.tr('WIITDB update failed') if modo == wiitdb_ui.UPDATE
            else self.tr('WIITDB import failed'),
            mensaje or self.tr('Unknown error'))

    def _refresh_detail_metadata(self):
        '''Reload the details panel so imported metadata appears at once.'''
        juegos = self._selected_games()
        if len(juegos) == 1:
            self._show_game(juegos[0])

    # ----------------------------------------------------- write thread glue

    def _start_write(self, funcion, *args, on_success=None, busy='',
                     progress=False):
        '''Run a repository write helper in a worker thread.

        The helper receives a fresh ``threading.Event``; the Cancel button of
        the progress dialog sets it, which stops the bundled tool and makes the
        helper raise `repository.RepositoryCancelled`.  With *progress* the
        helper also receives ``on_progress`` and the dialog switches from
        indeterminate to the percentages printed by the tool.
        '''
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return False
        self._remember_selection()
        self._write_selection = self._pending_selection
        self._pending_selection = None
        self._write_cancel = threading.Event()
        self._write_thread = QThread(self)
        self._write_worker = WriteWorker(
            funcion, *args, cancel_event=self._write_cancel,
            report_progress=progress)
        self._write_worker.moveToThread(self._write_thread)
        self._write_thread.started.connect(self._write_worker.run)
        self._write_worker.finished.connect(self._on_write_succeeded)
        self._write_worker.failed.connect(self._on_write_failed)
        self._write_worker.cancelled.connect(self._on_write_cancelled)
        self._write_worker.progressed.connect(self._on_write_progress)
        self._write_worker.finished.connect(self._write_thread.quit)
        self._write_worker.failed.connect(self._write_thread.quit)
        self._write_worker.cancelled.connect(self._write_thread.quit)
        self._write_thread.finished.connect(self._on_write_thread_finished)

        self._write_ok = None
        self._write_result = None
        self._write_error = ''
        self._write_cancelled = False
        self._write_after = on_success
        self._write_label = busy
        if busy:
            self._show_write_progress(busy)
        self._update_actions()
        self._write_thread.start()
        return True

    def _show_write_progress(self, titulo):
        '''Cancelable progress dialog for one write helper.

        It starts indeterminate; `_on_write_progress` turns it into a
        percentage bar once the helper prints one.
        '''
        self._write_progress = QProgressDialog(self)
        self._write_progress.setLabelText(titulo)
        self._write_progress.setRange(0, 0)
        self._write_progress.setWindowTitle(self.tr('Wiithon'))
        self._write_progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._write_progress.setMinimumDuration(0)
        self._write_progress.setAutoClose(False)
        self._write_progress.setAutoReset(False)
        self._write_cancel_button = QPushButton(
            self.tr('Cancel'), self._write_progress)
        self._write_progress.setCancelButton(self._write_cancel_button)
        self._write_progress.canceled.connect(self._cancel_write)
        self._write_progress.show()

    def _cancel_write(self):
        '''Ask the running helper to stop; the worker reports back later.'''
        evento = self._write_cancel
        if evento is None or evento.is_set():
            return
        evento.set()
        dialogo = self._write_progress
        if dialogo is not None:
            dialogo.setLabelText(self.tr('Cancelling…'))
        boton = self._write_cancel_button
        if boton is not None:
            boton.setEnabled(False)

    def _close_write_progress(self):
        dialogo = self._write_progress
        self._write_progress = None
        self._write_cancel_button = None
        self._write_label = ''
        if dialogo is not None:
            dialogo.close()
            dialogo.deleteLater()

    def _on_write_progress(self, progreso):
        '''Switch the write dialog to the percentage printed by the helper.

        ``QProgressDialog.setValue`` pumps the event loop, so the dialog may be
        gone by the time it returns; re-check after every Qt call.
        '''
        dialogo = self._write_progress
        if dialogo is None or (self._write_cancel is not None
                               and self._write_cancel.is_set()):
            return
        if dialogo.maximum() == 0:
            dialogo.setRange(0, 100)
        dialogo.setValue(int(progreso.percent))
        if self._write_progress is not dialogo:
            return
        etiqueta = self._write_label
        if etiqueta:
            dialogo.setLabelText(
                self.tr('%s (%d%%)') % (etiqueta, int(progreso.percent)))

    def _on_write_succeeded(self, resultado):
        self._write_ok = True
        self._write_result = resultado

    def _on_write_failed(self, mensaje):
        self._write_ok = False
        self._write_error = mensaje

    def _on_write_cancelled(self):
        self._write_ok = False
        self._write_cancelled = True

    def _on_write_thread_finished(self):
        hilo = self._write_thread
        self._write_thread = None
        self._write_worker = None
        self._write_cancel = None
        self._close_write_progress()
        if hilo is not None:
            hilo.deleteLater()
        despues = self._write_after
        self._write_after = None
        seleccion = self._write_selection
        self._write_selection = None
        correcto = self._write_ok
        cancelado = self._write_cancelled
        mensaje = self._write_error
        self._write_ok = None
        self._write_cancelled = False
        self._write_error = ''
        self._update_actions()

        if self._close_pending:
            self._close_pending = False
            QTimer.singleShot(0, self.close)
            return
        if cancelado:
            # Not a failure: the user asked to stop. The helper may have
            # touched the partition before stopping, so reload the library;
            # ``sync_library`` also re-detects the partition type, which
            # matters when a format was cancelled.
            self.statusBar().showMessage(self.tr('Operation cancelled'), 5000)
            self._refresh_after_write(seleccion)
            return
        if correcto:
            if despues is not None:
                despues(self._write_result)
        else:
            QMessageBox.critical(
                self, self.tr('Operation failed'),
                mensaje or self.tr('Unknown error'))

    # ------------------------------------------------------------ task queue

    def _collect_archive(self, tarea, lote):
        '''Replace one-task-one-success counting with an archive result.

        `repository.add_archive()` reports every image it added, skipped
        (already stored) or failed, and a cancelled unpack keeps the images
        added before the stop, so the task status alone cannot describe the
        batch.  Returns True when the result was consumed.
        '''
        resultado = getattr(tarea, 'result', None)
        if not isinstance(resultado, repository.ArchiveAddResult):
            return False
        lote['added'] += len(resultado.added)
        lote['skipped'] += len(resultado.skipped)
        lote['duplicates'] = lote.get('duplicates', 0) + len(resultado.skipped)
        nombre = os.path.basename(resultado.archive)
        lote['failures'].extend(
            '%s: %s' % (nombre, error) for error in resultado.errors)
        if resultado.cancelled:
            lote['cancelled'] += 1
        return True

    def _collect_directory_task(self, tarea, lote):
        '''Count one folder job: an archive result or a single added image.'''
        if tarea.kind is JobKind.RAR_ADD:
            return self._collect_archive(tarea, lote)
        return False

    def _collect_clone_all(self, tarea, lote):
        '''Read the clone-all result so the summary shows per-game counts.'''
        resultado = getattr(tarea, 'result', None)
        if not isinstance(resultado, repository.CloneAllResult):
            return False
        lote['added'] += len(resultado.cloned)
        lote['skipped'] += len(resultado.skipped)
        lote['duplicates'] = lote.get('duplicates', 0) + len(resultado.skipped)
        for idgame, detalle in resultado.failures:
            if detalle == 'cancelled':
                continue
            lote['failures'].append('%s: %s' % (idgame, detalle))
        if resultado.cancelled:
            lote['cancelled'] += 1
        return True

    def _start_batch(self, kind, tareas, titulo, verify=None, selection=None,
                     grouped=False, collect=None, preset=None, switch_to=''):
        '''Submit a list of (Task, label) pairs and show one progress dialog.

        *selection* overrides the remembered Qt selection; batch delete uses it
        to restore the first original row.  ``grouped`` marks batches whose
        status line reports succeeded/failed/cancelled counts.  *collect* lets
        a batch read a task's handler result (archive/clone-all) and replace
        the default one-task-one-success counting; *preset* seeds those counts
        with the images the pre-check rejected.  *switch_to* selects a
        partition in the sidebar after the batch (clone all).
        '''
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return False
        self._remember_selection()
        recordada = self._pending_selection
        self._batch = {
            'kind': kind,
            'tasks': {tarea.id: (tarea, etiqueta)
                      for tarea, etiqueta in tareas},
            'order': {tarea.id: indice + 1
                      for indice, (tarea, _etiqueta) in enumerate(tareas)},
            'total': len(tareas),
            'done': 0,
            'added': 0,
            'skipped': 0,
            'duplicates': 0,
            'invalid': 0,
            'cancelled': 0,
            'failures': [],
            'percent': 0.0,
            'output': '',
            'verify': verify,
            'collect': collect,
            'switch_to': switch_to,
            'cancelling': False,
            'grouped': grouped or selection is not None,
            'selection': recordada if selection is None else selection,
        }
        if preset:
            for clave, valor in preset.items():
                if clave == 'failures':
                    self._batch['failures'].extend(valor)
                elif clave in self._batch:
                    self._batch[clave] = valor
        self._pending_selection = None
        self._show_progress(titulo)
        self._update_actions()
        for tarea, _etiqueta in tareas:
            self.tasks.submit(tarea)
        return True

    def _show_progress(self, titulo):
        self._progress = QProgressDialog(
            titulo, self.tr('Cancel'), 0, 0, self)
        self._progress.setWindowTitle(self.tr('Wiithon'))
        self._progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._progress.setMinimumDuration(0)
        self._progress.setAutoClose(False)
        self._progress.setAutoReset(False)
        self._progress.canceled.connect(self._cancel_batch)
        self._progress.show()

    def _on_task_started(self, tarea):
        lote = self._batch
        entrada = lote['tasks'].get(tarea.id) if lote is not None else None
        dialogo = self._progress
        if entrada is None or dialogo is None:
            return
        posicion = lote.get('order', {}).get(tarea.id, lote['done'] + 1)
        if lote['kind'] == 'add':
            dialogo.setLabelText(self.tr('Adding %s…') % entrada[1])
        elif lote['kind'] == 'add_archive':
            dialogo.setLabelText(
                self.tr('Unpacking %s… (%d/%d)')
                % (entrada[1], posicion, lote['total']))
        elif lote['kind'] == 'add_folder':
            plantilla = (self.tr('Unpacking %s… (%d/%d)')
                         if tarea.kind is JobKind.RAR_ADD
                         else self.tr('Adding %s… (%d/%d)'))
            dialogo.setLabelText(
                plantilla % (entrada[1], posicion, lote['total']))
        elif lote['kind'] == 'clone_all':
            dialogo.setLabelText(self.tr('Cloning all games…'))
        elif lote['kind'] == 'cover':
            dialogo.setLabelText(
                self.tr('Downloading %s… (%d/%d)')
                % (entrada[1], posicion, lote['total']))
        elif lote.get('grouped'):
            plantilla = (self.tr('Extracting %s… (%d/%d)')
                         if lote['kind'] == 'extract'
                         else self.tr('Deleting %s… (%d/%d)'))
            dialogo.setLabelText(
                plantilla % (entrada[1], posicion, lote['total']))
        else:
            dialogo.setLabelText(
                self.tr('Extracting %s…') % entrada[1])

    def _on_task_progress(self, tarea, progreso):
        # ``QProgressDialog.setValue`` pumps the event loop, so a FINISHED
        # event may arrive re-entrantly and close/clear the batch: always use
        # local references and re-check the state after every Qt call.
        lote = self._batch
        entrada = lote['tasks'].get(tarea.id) if lote is not None else None
        dialogo = self._progress
        if entrada is None or dialogo is None:
            return
        lote['percent'] = progreso.percent
        posicion = lote.get('order', {}).get(tarea.id, lote['done'] + 1)
        if lote['kind'] == 'clone_all':
            # Clone-all reports one step per game: index/total plus the helper
            # percentage of the current copy, so the bar spans the whole batch.
            total = max(int(getattr(progreso, 'total', 0) or 0), 1)
            indice = max(int(getattr(progreso, 'index', 0) or 0), 1)
            if dialogo.maximum() != total * 100:
                dialogo.setRange(0, total * 100)
                if self._batch is not lote:
                    return
            valor = min(total * 100, (indice - 1) * 100
                        + int(progreso.percent))
            dialogo.setValue(valor)
            if self._batch is not lote or self._progress is not dialogo:
                return
            etapa = getattr(progreso, 'stage', 'clone')
            idgame = getattr(progreso, 'idgame', '') or entrada[1]
            if etapa == 'skipped':
                dialogo.setLabelText(
                    self.tr('Skipped %s (%d/%d)')
                    % (idgame, indice, total))
            elif etapa == 'failed':
                dialogo.setLabelText(
                    self.tr('Failed %s (%d/%d)')
                    % (idgame, indice, total))
            else:
                dialogo.setLabelText(
                    self.tr('Cloning %s… (%d/%d · %d%%)')
                    % (idgame, indice, total, int(progreso.percent)))
            return
        if dialogo.maximum() == 0:
            dialogo.setRange(0, lote['total'] * 100)
            if self._batch is not lote:
                return
        dialogo.setValue(int(lote['done'] * 100 + progreso.percent))
        if self._batch is not lote or self._progress is not dialogo:
            return
        if lote['kind'] in ('add_archive', 'add_folder'):
            texto = progreso.message or entrada[1]
            dialogo.setLabelText(
                self.tr('%s (%d/%d · %d%%)')
                % (texto, posicion, lote['total'], int(progreso.percent)))
        elif lote.get('grouped'):
            dialogo.setLabelText(
                self.tr('%s (%d/%d · %d%%)')
                % (entrada[1], posicion, lote['total'],
                   int(progreso.percent)))
        else:
            dialogo.setLabelText(
                self.tr('%s (%d%%)') % (entrada[1], int(progreso.percent)))

    def _on_task_finished(self, tarea):
        self._complete_batch_task(tarea)

    def _on_task_cancelled(self, tarea):
        self._complete_batch_task(tarea)

    def _complete_batch_task(self, tarea):
        lote = self._batch
        entrada = lote['tasks'].get(tarea.id) if lote is not None else None
        if entrada is None:
            return
        etiqueta = entrada[1]
        lote['done'] += 1
        manejado = False
        collect = lote.get('collect')
        if collect is not None:
            manejado = bool(collect(tarea, lote))
        if not manejado:
            if tarea.status is TaskStatus.DONE:
                error = None
                if lote['verify'] is not None:
                    error = lote['verify'](tarea)
                if error:
                    lote['failures'].append('%s: %s' % (etiqueta, error))
                else:
                    lote['added'] += 1
            elif tarea.status is TaskStatus.CANCELLED:
                lote['cancelled'] += 1
            else:
                lote['failures'].append(
                    '%s: %s' % (etiqueta,
                                tarea.error or self.tr('Unknown error')))
        dialogo = self._progress
        if dialogo is not None:
            if dialogo.maximum() == 0:
                dialogo.setRange(0, lote['total'] * 100)
            dialogo.setValue(lote['done'] * 100)
            if self._batch is not lote:
                return
        if lote['done'] >= lote['total']:
            self._finish_batch(lote)

    def _batch_summary(self, lote):
        '''Title and text of the final dialog for archive/clone-all batches.'''
        kind = lote.get('kind')
        added = lote.get('added', 0)
        skipped = lote.get('skipped', 0)
        failed = len(lote.get('failures', ()))
        if kind == 'clone_all':
            titulo = self.tr('Clone all games')
            resumen = self.tr(
                'Clone all: %d succeeded, %d skipped, %d failed') % (
                    added, skipped, failed)
        elif kind == 'add_folder':
            titulo = self.tr('Add folder')
            resumen = self.tr(
                'Folder add: %d added, %d skipped, %d failed') % (
                    added, skipped, failed)
        else:
            titulo = self.tr('Add archive')
            resumen = self.tr(
                'Archive add: %d added, %d skipped, %d failed') % (
                    added, skipped, failed)

        if lote.get('duplicates'):
            resumen += '\n' + self.tr('Duplicates: %d') % lote['duplicates']
        if lote.get('invalid'):
            resumen += '\n' + self.tr('Invalid or missing images: %d') \
                % lote['invalid']
        if lote.get('cancelled'):
            resumen += '\n' + self.tr('Cancelled before finishing.')
        fallos = lote.get('failures') or ()
        if fallos:
            resumen += '\n\n' + '\n'.join(fallos[:8])
            if len(fallos) > 8:
                resumen += '\n' + self.tr('… and %d more') % (len(fallos) - 8)
        return titulo, resumen, failed

    def _finish_batch(self, lote):
        if self._batch is not lote:
            return
        self._batch = None
        if self._progress is not None:
            self._progress.close()
            self._progress.deleteLater()
            self._progress = None
        self._update_actions()

        resumen_kinds = ('add_archive', 'add_folder', 'clone_all')
        if lote.get('kind') in resumen_kinds:
            titulo, resumen, fallos = self._batch_summary(lote)
            if not self._close_pending:
                if fallos:
                    QMessageBox.warning(self, titulo, resumen)
                else:
                    QMessageBox.information(self, titulo, resumen)
            self.statusBar().showMessage(
                resumen.split('\n', 1)[0], 8000)
        elif lote['failures'] and not self._close_pending:
            detalle = '\n'.join(lote['failures'][:5])
            if len(lote['failures']) > 5:
                detalle += '\n' + self.tr('… and %d more') \
                    % (len(lote['failures']) - 5)
            QMessageBox.critical(
                self, self.tr('Operation failed'), detalle)

        if lote.get('kind') not in resumen_kinds:
            if lote['kind'] == 'add':
                if lote['added'] == 1:
                    self.statusBar().showMessage(
                        self.tr('Added %d game') % lote['added'], 5000)
                elif lote['added'] > 1:
                    self.statusBar().showMessage(
                        self.tr('Added %d games') % lote['added'], 5000)
                elif lote['cancelled']:
                    self.statusBar().showMessage(
                        self.tr('Operation cancelled'), 5000)
            elif lote.get('grouped'):
                if lote['kind'] == 'cover':
                    resumen = self.tr(
                        'Batch covers: %d succeeded, %d failed, %d cancelled')
                elif lote['kind'] == 'delete':
                    resumen = self.tr(
                        'Batch delete: %d succeeded, %d failed, %d cancelled')
                else:
                    resumen = self.tr(
                        'Batch extraction: %d succeeded, %d failed, %d cancelled')
                self.statusBar().showMessage(
                    resumen % (lote['added'], len(lote['failures']),
                               lote['cancelled']), 8000)
            elif lote['added']:
                salida = lote.get('output')
                if salida:
                    self.statusBar().showMessage(
                        self.tr('Extraction finished: %s') % salida, 5000)
                else:
                    self.statusBar().showMessage(
                        self.tr('Extraction finished'), 5000)
            elif lote['cancelled']:
                self.statusBar().showMessage(
                    self.tr('Operation cancelled'), 5000)

        if self._close_pending:
            self._close_pending = False
            QTimer.singleShot(0, self.close)
            return
        destinos = lote.get('switch_to')
        if destinos:
            # Clone all: show the target partition so its new games are
            # visible instead of leaving the sidebar on the source.
            self._remembered_device = destinos
            self.sidebar_list.setCurrentRow(-1)
        if lote['kind'] == 'cover':
            self._refresh_cover_ui(request=False)
        elif destinos or lote['added'] or lote['cancelled']:
            self._refresh_after_write(
                ('row', -1) if destinos else lote['selection'])

    def _cancel_batch(self):
        if self._batch is None or self._batch['cancelling']:
            return
        self._batch['cancelling'] = True
        if self._progress is not None:
            self._progress.setLabelText(self.tr('Cancelling…'))
        for tarea, _etiqueta in self._batch['tasks'].values():
            if not tarea.finish():
                self.tasks.cancel(tarea.id)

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
        # Provider, language, sizes, default kinds, the thumbnail switch and
        # the cache folder all live in the same preferences table; reload them
        # so the next paint/request uses the new values.
        self.covers.reload_settings()
        self._refresh_cover_ui()
        self.statusBar().showMessage(self.tr('Settings saved'), 3000)

    def _show_about(self):
        QMessageBox.about(
            self,
            self.tr('About Wiithon'),
            self.tr('<b>Wiithon</b> %s %s<br><br>Wii backup manager rebuilt with PySide6.<br>Database: %s<br>Library folder: %s')
            % (config.VER, config.REV, config.URI_ENGINE.replace('sqlite:///', ''),
               config.HOME_WIITHON))

    def _shutdown_tasks(self):
        if self._tasks_shutdown:
            return
        self._tasks_shutdown = True
        if self._progress is not None:
            self._progress.close()
            self._progress.deleteLater()
            self._progress = None
        self.covers.shutdown()
        self.tasks.shutdown(timeout=5)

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
        if self._write_thread is not None or self._batch is not None:
            # Stop queued tasks / running helpers, then close once the worker
            # reports back: a hardware write cannot be torn down safely.
            self._cancel_batch()
            self._cancel_write()
            self._close_pending = True
            self.hide()
            evento.ignore()
            return
        if self._wiitdb_thread is not None:
            # The catalogue import may already hold the database transaction;
            # let it cancel and report back before destroying the window.
            self._cancel_wiitdb()
            self._close_pending = True
            self.hide()
            evento.ignore()
            return
        self._shutdown_tasks()
        super().closeEvent(evento)
