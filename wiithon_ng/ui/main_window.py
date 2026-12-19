#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Main window of the PySide6 front-end.

Layout: partition sidebar on the left, game list with search in the middle and
a details panel on the right. Refresh work runs in a worker thread so the UI
stays responsive while drives are probed.

Write operations use two paths: add/extract go through the shared task queue
(``wiithon_ng.services.tasks``) so they can report progress and be cancelled, while rename,
delete, format, 1:1 clone and image conversion call the transactional helpers
of ``wiithon_ng.services.repository`` in a worker thread, also behind a progress dialog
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
    QEvent, QItemSelection, QItemSelectionModel, QObject, QRegularExpression,
    Qt, QThread, QTimer, Signal,
)
from PySide6.QtGui import (
    QAction, QGuiApplication, QKeySequence, QPixmap, QRegularExpressionValidator,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QMessageBox, QProgressDialog, QPushButton, QScrollArea, QSizePolicy,
    QSplitter, QStackedWidget, QTableView, QToolBar, QVBoxLayout, QWidget,
)

from wiithon_ng.core import config
from wiithon_ng.services import repository, wiitdb_import
from wiithon_ng.services.tasks import (
    JobKind, Priority, Task, TaskManager, TaskStatus, Toolchain,
    ToolUnavailable, require_tool, tool_available,
)
from wiithon_ng.ui import cover_ui, wiitdb_ui
from wiithon_ng.ui.models import GameTableModel
from wiithon_ng.ui.settings_dialog import SEARCH_ENGINES, SettingsDialog
from wiithon_ng.ui.task_qt import TaskBridge

APP_TITLE = 'Wiithon-NG'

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

        form = QFormLayout(self)
        form.setContentsMargins(18, 16, 18, 12)
        form.setSpacing(10)

        self.title_edit = QLineEdit(game.title)
        self.title_edit.setMaxLength(config.TITULO_LONGITUD_MAX - 1)
        form.addRow(self.tr('Title'), self.title_edit)

        self.id_edit = QLineEdit(game.idgame)
        self.id_edit.setMaxLength(6)
        self.id_edit.setValidator(
            QRegularExpressionValidator(QRegularExpression('[A-Za-z0-9]{6}'), self))
        form.addRow(self.tr('IDGAME'), self.id_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):
        '''Return the trimmed title and the upper-cased IDGAME.'''
        return self.title_edit.text().strip(), self.id_edit.text().strip().upper()

    def accept(self):
        title, idgame = self.values()
        if not title:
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

    def __init__(self, function, *args, cancel_event=None,
                 report_progress=False):
        super().__init__()
        self._function = function
        self._args = args
        self._cancel_event = cancel_event
        self._report_progress = report_progress

    def run(self):
        options = {'cancel_event': self._cancel_event}
        if self._report_progress:
            options['on_progress'] = self.progressed.emit
        try:
            result = self._function(*self._args, **options)
        except repository.RepositoryCancelled:
            self.cancelled.emit()
            return
        except Exception as error:  # noqa: BLE001 - report every failure to the UI
            self.failed.emit(str(error) or error.__class__.__name__)
            return
        self.finished.emit(result)


def _precheck_add_images(device, files, rejected=None, cancel_event=None,
                         on_progress=None):
    '''Validate picked images and skip the rejected ones.

    `repository.check_add_image()` reports missing files, unsupported or
    non-Wii images and games/files already present, so callers group those
    reasons and queue only the accepted paths instead of relying on the
    external helper to fail later.  ``seen`` makes repeated picks (same path or
    inode) fail as duplicates inside one batch.  *rejected* receives
    ``(name, reason, duplicate)`` tuples for folder summaries.  *cancel_event*
    stops a long pre-check and *on_progress* receives a status string.
    '''
    fat32 = repository.stored_partition_kind(device) == 'fat32'
    valid = []
    problems = []
    seen = []
    total = len(files)
    for index, path in enumerate(files, 1):
        if cancel_event is not None and cancel_event.is_set():
            raise repository.RepositoryCancelled(
                'The add pre-check was cancelled')
        if fat32:
            check = repository.fat32_add_target(
                device, path, seen_paths=seen)
        else:
            check = repository.check_add_image(
                device, path, seen_paths=seen)
        if check.ok:
            valid.append(check.image_path)
            seen.append(check.image_path)
        else:
            reason = check.message.replace('\n', ' ')
            name = os.path.basename(path)
            problems.append('%s: %s' % (name, reason))
            if rejected is not None:
                rejected.append((name, reason, bool(check.duplicate)))
        if on_progress is not None and (index % 25 == 0 or index == total):
            on_progress('Validated %d of %d images' % (index, total))
    return valid, problems


class ScanWorker(QObject):
    '''Scan an add folder and run the per-image pre-check off the GUI thread.

    `repository.scan_add_directory()` and the pre-check read the filesystem and
    may walk a deep tree, so they run here instead of in the slot.  The worker
    owns its cancel event; `cancel()` only sets it and the scan stops at the
    next folder.
    '''

    finished = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    progressed = Signal(str)

    def __init__(self, directory, device):
        super().__init__()
        self._directory = directory
        self._device = device
        self.cancel_event = threading.Event()

    def cancel(self):
        '''Ask the scan to stop at its next folder.'''
        self.cancel_event.set()

    def _progress(self, progress):
        text = getattr(progress, 'message', None) or str(progress)
        if text:
            self.progressed.emit(text)

    def run(self):
        try:
            scan = repository.scan_add_directory(
                self._directory, cancel_event=self.cancel_event,
                on_progress=self._progress)
            rejected = []
            valid, problems = _precheck_add_images(
                self._device, scan.images, rejected=rejected,
                cancel_event=self.cancel_event, on_progress=self._progress)
        except repository.RepositoryCancelled:
            self.cancelled.emit()
            return
        except Exception as error:  # noqa: BLE001 - report every failure to the UI
            self.failed.emit(str(error) or error.__class__.__name__)
            return
        self.finished.emit((scan, valid, problems, rejected))


def _apply_rename(game, title, new_idgame, cancel_event=None):
    '''Rename the title and/or the IDGAME, in that order.'''
    result = game
    if title != game.title:
        result = repository.rename_title(
            game, title, cancel_event=cancel_event)
    if new_idgame != game.idgame:
        result = repository.rename_idgame(
            result, new_idgame, cancel_event=cancel_event)
    return result


class RefreshWorker(QObject):
    '''Probe drives and reload the library, away from the GUI thread.'''

    finished = Signal(bool, object, object)
    failed = Signal(str)

    def run(self):
        try:
            refreshed, partitions, games = repository.sync_library()
        except Exception as error:  # noqa: BLE001 - report any failure to the UI
            self.failed.emit(str(error))
            return
        self.finished.emit(refreshed, partitions, games)


class MainWindow(QMainWindow):
    '''Three-pane window: partitions, game list and details.'''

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

        # Folder scan + add pre-check run in a worker while the window stays
        # responsive; the outcome is applied once the thread has finished.
        self._scan_thread = None
        self._scan_worker = None
        self._scan_progress = None
        self._scan_cancel_button = None
        self._scan_partition = None
        self._scan_folder = ''
        self._scan_outcome = None
        self._scan_label = ''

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
        # cancel events are re-emitted as Qt signals by the bridge.  Cross-
        # device parallelism is opt-in (WIITHON_NG_PARALLEL_DEVICES=1) until
        # the two-drive hardware acceptance (HW-70) passes; same-partition
        # jobs stay serialised either way.
        paralelo = os.environ.get(
            'WIITHON_NG_PARALLEL_DEVICES', '').strip().lower() in (
                '1', 'true', 'yes', 'on')
        self.tasks = TaskBridge(
            TaskManager(Toolchain.from_config(),
                        parallel_devices=paralelo), self)
        self.tasks.taskStarted.connect(self._on_task_started)
        self.tasks.taskProgress.connect(self._on_task_progress)
        self.tasks.taskFinished.connect(self._complete_batch_task)
        self.tasks.taskCancelled.connect(self._complete_batch_task)

        self._columns_timer = QTimer(self)
        self._columns_timer.setSingleShot(True)
        self._columns_timer.setInterval(400)
        self._columns_timer.timeout.connect(self._save_column_widths)

        self._build_actions()
        self._build_central()
        self._build_status_bar()
        self._restore_column_widths()
        self.setAcceptDrops(True)
        self._search_shortcut = QShortcut(QKeySequence('Ctrl+F'), self)
        self._search_shortcut.activated.connect(self._focus_search)

        if repository.get_preference('init_minimize', 'False') == 'True':
            self.setWindowState(
                self.windowState() | Qt.WindowState.WindowMaximized)

        self._update_actions()
        QTimer.singleShot(0, self.refresh_library)

    # ------------------------------------------------------------------ setup

    def _app_icon(self):
        path = config.ICONO
        if os.path.exists(path):
            from PySide6.QtGui import QIcon
            return QIcon(path)
        return self.windowIcon()

    def _build_actions(self):
        self.refresh_action = QAction(self.tr('Refresh'), self)
        self.refresh_action.setShortcut(QKeySequence('F5'))
        self.refresh_action.setToolTip(
            self.tr('Rescan drives and reload the library'))
        self.refresh_action.triggered.connect(self.refresh_library)

        self.add_action = QAction(self.tr('Add ISO…'), self)
        self.add_action.setShortcut(QKeySequence('Ctrl+O'))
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
        self.extract_action.setShortcut(QKeySequence('Ctrl+E'))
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
        self.rename_action.setShortcut(QKeySequence('F2'))
        self.rename_action.setToolTip(
            self.tr('Change the title or the IDGAME of the selected game'))
        self.rename_action.triggered.connect(self.rename_game)

        self.delete_action = QAction(self.tr('Delete'), self)
        self.delete_action.setShortcut(QKeySequence('Delete'))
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
        self.settings_action.setToolTip(self.tr('Configure Wiithon-NG'))
        self.settings_action.triggered.connect(self._show_settings)

        about = QAction(self.tr('About'), self)
        about.triggered.connect(self._show_about)

        quit_action = QAction(self.tr('Quit'), self)
        quit_action.setShortcut(QKeySequence('Ctrl+Q'))
        quit_action.triggered.connect(self.close)

        self._build_menus(about, quit_action)

    def _build_menus(self, about, quit_action):
        '''Wire the File/WiiTDB/Help menus to the actions built above.'''
        file_menu = self.menuBar().addMenu(self.tr('File'))
        file_menu.addAction(self.refresh_action)
        file_menu.addSeparator()
        file_menu.addAction(self.add_action)
        file_menu.addAction(self.add_archive_action)
        file_menu.addAction(self.add_folder_action)
        file_menu.addAction(self.extract_action)
        file_menu.addAction(self.clone_action)
        file_menu.addAction(self.clone_all_action)
        file_menu.addAction(self.convert_action)
        file_menu.addAction(self.rename_action)
        file_menu.addAction(self.delete_action)
        file_menu.addSeparator()
        file_menu.addAction(self.format_action)
        file_menu.addSeparator()
        file_menu.addAction(self.settings_action)
        file_menu.addSeparator()
        file_menu.addAction(quit_action)

        wiitdb_menu = self.menuBar().addMenu(self.tr('WiiTDB'))
        wiitdb_menu.addAction(self.wiitdb_update_action)
        wiitdb_menu.addAction(self.wiitdb_import_action)

        help_menu = self.menuBar().addMenu(self.tr('Help'))
        help_menu.addAction(about)

    def _build_toolbar(self):
        toolbar = QToolBar(self.tr('Main'), self)
        toolbar.setObjectName('mainToolbar')
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)

        brand = QLabel(APP_TITLE)
        brand.setObjectName('brand')
        toolbar.addWidget(brand)

        toolbar.addAction(self.refresh_action)
        toolbar.addAction(self.add_action)
        toolbar.addAction(self.add_archive_action)
        toolbar.addAction(self.add_folder_action)
        toolbar.addAction(self.extract_action)
        toolbar.addAction(self.clone_action)
        toolbar.addAction(self.convert_action)
        toolbar.addAction(self.rename_action)
        toolbar.addAction(self.delete_action)

        self.addToolBar(toolbar)
        return toolbar

    def _build_central(self):
        self._build_toolbar()

        central = QWidget()
        central.setObjectName('central')
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName('mainSplitter')
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_sidebar())
        splitter.addWidget(self._build_content())
        splitter.addWidget(self._build_details())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([250, 620, 320])

        layout.addWidget(splitter)
        self.setCentralWidget(central)

    def _build_sidebar(self):
        panel = QWidget()
        panel.setObjectName('sidebar')
        panel.setMinimumWidth(210)
        panel.setMaximumWidth(320)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(14, 18, 14, 14)
        layout.setSpacing(10)

        title = QLabel(self.tr('LIBRARY'))
        title.setObjectName('sectionTitle')
        layout.addWidget(title)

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
        container = QWidget()
        container.setObjectName('content')
        layout = QVBoxLayout(container)
        layout.setContentsMargins(22, 16, 22, 0)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.view_title = QLabel(self.tr('All games'))
        self.view_title.setObjectName('viewTitle')
        self.view_count = QLabel(self.count_text(0, 'game'))
        self.view_count.setObjectName('viewCount')
        header.addWidget(self.view_title)
        header.addWidget(self.view_count)
        header.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName('searchBox')
        self.search.setPlaceholderText(self.tr('Search title or ID…'))
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(self._on_search_changed)
        header.addWidget(self.search)
        layout.addLayout(header)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_empty_page())
        self.stack.addWidget(self._build_table())
        layout.addWidget(self.stack, 1)

        return container

    def _build_empty_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(10)
        layout.addStretch(1)

        self.empty_title = QLabel(self.tr('No WBFS partition found'))
        self.empty_title.setObjectName('emptyTitle')
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_subtitle = QLabel(
            self.tr('Connect a WBFS or FAT32 drive, then rescan. '
                    'Wiithon-NG stores its library in your home folder.'))
        self.empty_subtitle.setObjectName('emptySubtitle')
        self.empty_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_subtitle.setWordWrap(True)
        self.empty_subtitle.setMaximumWidth(470)

        self.empty_button = QPushButton(self.tr('Scan again'))
        self.empty_button.setObjectName('primary')
        self.empty_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.empty_button.clicked.connect(self._on_empty_action)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button_row.addWidget(self.empty_button)
        button_row.addStretch(1)

        layout.addWidget(self.empty_title)
        layout.addWidget(self.empty_subtitle)
        layout.addSpacing(6)
        layout.addLayout(button_row)
        layout.addStretch(2)

        return page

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
        self.table.setAcceptDrops(True)
        self.table.viewport().setAcceptDrops(True)
        self.table.installEventFilter(self)
        self.table.viewport().installEventFilter(self)

        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in zip(COLUMN_WIDTHS_COLUMNS, DEFAULT_COLUMN_WIDTHS):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.Interactive)
            header.resizeSection(column, width)
        header.sectionResized.connect(self._on_column_resized)

        # The table starts sorted by title A->Z (same default as the model).
        header.setSortIndicator(0, Qt.SortOrder.AscendingOrder)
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

        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(12)

        self._build_art_section(layout)
        self._build_detail_header(layout)
        self._build_meta_section(layout)
        self._build_synopsis_section(layout)

        layout.addStretch(1)

        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        outer.addWidget(self._build_detail_actions())
        return panel

    def _build_art_preview(self, placeholder, width, height):
        '''Cover/disc preview label plus its status line and centred row.'''
        label = QLabel(placeholder)
        label.setObjectName('cover')
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setFixedSize(width, height)

        status = QLabel('')
        status.setObjectName('artStatus')
        status.setAlignment(Qt.AlignmentFlag.AlignCenter)

        row = QHBoxLayout()
        row.addStretch(1)
        column = QVBoxLayout()
        column.setSpacing(4)
        column.addWidget(label)
        column.addWidget(status)
        row.addLayout(column)
        row.addStretch(1)
        return label, status, row

    def _build_art_section(self, layout):
        '''Artwork previews and the download/replace/delete controls.'''
        self.cover, self.cover_status, cover_row = self._build_art_preview(
            self.tr('No cover'), 200, 280)
        layout.addLayout(cover_row)

        self.disc, self.disc_status, disc_row = self._build_art_preview(
            self.tr('No disc art'), 120, 120)
        layout.addLayout(disc_row)

        art_row = QHBoxLayout()
        art_row.setSpacing(6)
        self.art_target = QComboBox()
        self.art_target.addItem(self.tr('Cover'), 'cover')
        self.art_target.addItem(self.tr('Disc art'), 'disc')
        art_row.addWidget(self.art_target, 1)
        self.art_download_button = QPushButton(self.tr('Download'))
        self.art_download_button.setObjectName('artDownload')
        self.art_download_button.clicked.connect(self.download_current_art)
        art_row.addWidget(self.art_download_button)
        self.art_replace_button = QPushButton(self.tr('Replace…'))
        self.art_replace_button.setObjectName('artReplace')
        self.art_replace_button.clicked.connect(self.replace_current_art)
        art_row.addWidget(self.art_replace_button)
        self.art_delete_button = QPushButton(self.tr('Delete'))
        self.art_delete_button.setObjectName('artDelete')
        self.art_delete_button.setToolTip(
            self.tr('Delete the cached artwork from the local cover cache'))
        self.art_delete_button.clicked.connect(self.delete_current_art)
        art_row.addWidget(self.art_delete_button)
        layout.addLayout(art_row)

        batch_row = QHBoxLayout()
        batch_row.setSpacing(6)
        self.covers_selected_button = QPushButton(
            self.tr('Download selected'))
        self.covers_selected_button.setObjectName('coversSelected')
        self.covers_selected_button.clicked.connect(
            self.download_selected_covers)
        batch_row.addWidget(self.covers_selected_button)
        self.covers_all_button = QPushButton(self.tr('Download all'))
        self.covers_all_button.setObjectName('coversAll')
        self.covers_all_button.clicked.connect(self.download_all_covers)
        batch_row.addWidget(self.covers_all_button)
        layout.addLayout(batch_row)

    def _build_detail_header(self, layout):
        '''Game title, ID/partition chips and the metadata notice.'''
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

    def _build_meta_section(self, layout):
        '''Separator, metadata grid and trailing separator.'''
        layout.addWidget(self._separator())

        self.meta_box = QWidget()
        grid = QGridLayout(self.meta_box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        self.meta_values = {}
        for row, (key, label) in enumerate(self._meta_labels()):
            name = QLabel(label)
            name.setObjectName('metaName')
            value = QLabel('—')
            value.setObjectName('metaValue')
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(name, row, 0)
            grid.addWidget(value, row, 1)
            self.meta_values[key] = value
        layout.addWidget(self.meta_box)

        layout.addWidget(self._separator())

    def _build_synopsis_section(self, layout):
        '''Description heading and body.'''
        synopsis_title = QLabel(self.tr('DESCRIPTION'))
        synopsis_title.setObjectName('sectionTitle')
        layout.addWidget(synopsis_title)

        self.synopsis = QLabel(self.tr('Select a game to see its details.'))
        self.synopsis.setObjectName('synopsis')
        self.synopsis.setWordWrap(True)
        self.synopsis.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.synopsis)

    def _build_detail_actions(self):
        self.actions_bar = QWidget()
        self.actions_bar.setObjectName('actionBar')

        actions = QHBoxLayout(self.actions_bar)
        actions.setContentsMargins(16, 10, 16, 12)
        actions.setSpacing(8)

        self.extract_button = QPushButton(self.tr('Extract'))
        self.extract_button.clicked.connect(self.extract_game)
        actions.addWidget(self.extract_button)

        self.rename_button = QPushButton(self.tr('Rename'))
        self.rename_button.clicked.connect(self.rename_game)
        actions.addWidget(self.rename_button)

        self.delete_button = QPushButton(self.tr('Delete'))
        self.delete_button.clicked.connect(self.delete_game)
        actions.addWidget(self.delete_button)

        actions.addStretch(1)
        return self.actions_bar

    @staticmethod
    def _separator():
        line = QFrame()
        line.setObjectName('hsep')
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFixedHeight(1)
        return line

    def count_text(self, count, kind):
        '''Translated "N games" / "N partitions" label (kind: game/partition).'''
        if kind == 'game':
            template = self.tr('%d game') if count == 1 else self.tr('%d games')
        else:
            template = (self.tr('%d partition') if count == 1
                         else self.tr('%d partitions'))
        return template % count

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

        status_bar = self.statusBar()
        status_bar.addPermanentWidget(self.status_busy)
        status_bar.addPermanentWidget(self.status_selection)
        status_bar.addPermanentWidget(self.status_space)
        status_bar.addPermanentWidget(self.status_sync)
        status_bar.addPermanentWidget(self.status_counts)
        status_bar.showMessage(self.tr('Ready'))

    # ------------------------------------------------------------ status text

    def _sync_text(self):
        '''Label for the last library sync stored in the preferences table.'''
        raw = repository.get_preference(LAST_SYNC_PREF, '')
        if not raw:
            return self.tr('Not synced yet')
        try:
            moment = datetime.fromisoformat(raw)
        except ValueError:
            return self.tr('Last sync: %s') % raw
        return self.tr('Last sync: %s') % moment.strftime('%Y-%m-%d %H:%M')

    def _record_sync_time(self):
        moment = datetime.now().replace(microsecond=0).isoformat()
        repository.set_preference(LAST_SYNC_PREF, moment, 'string')
        self.status_sync.setText(self._sync_text())

    def _space_text(self, used, total, free):
        return self.tr(
            '%(used).1f / %(total).1f GB · %(free).1f GB free') % {
                'used': used, 'total': total, 'free': free}

    def _update_status_summary(self):
        '''Per-partition space, aggregate, last sync and multi-select summary.'''
        partition = self._current_partition()
        if partition is not None:
            self.status_space.setText(self._space_text(
                partition.used_gb, partition.total_gb, partition.free_gb))
            self.status_space.setToolTip('%s · %s' % (
                partition.device, partition.title))
        elif self._partitions:
            used = sum(item.used_gb for item in self._partitions)
            total = sum(item.total_gb for item in self._partitions)
            free = sum(item.free_gb for item in self._partitions)
            self.status_space.setText(self._space_text(used, total, free))
            self.status_space.setToolTip(
                self.tr('Total across %d partitions') % len(self._partitions))
        else:
            self.status_space.setText(self.tr('No partition detected'))
            self.status_space.setToolTip('')

        games = self._selected_games()
        if len(games) > 1:
            self.status_selection.setText(
                self.tr('%d games selected · %.2f GB')
                % (len(games), sum(game.size_gb for game in games)))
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
        thread = self._thread
        self._thread = None
        self._worker = None
        if thread is not None:
            thread.deleteLater()
        self._update_actions()
        if self._close_pending and self._batch is None \
                and self._write_thread is None \
                and self._wiitdb_thread is None:
            self._close_pending = False
            QTimer.singleShot(0, self.close)

    def _on_refreshed(self, refreshed, partitions, games):
        self._partitions = list(partitions)
        self._games = list(games)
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

    def _apply_start_order(self, games):
        '''Sort the first refresh by the ``ORDEN_INICIAL`` preference.

        ``F`` means newest WiiTDB release first (dates are read through
        `repository.load_details()`, games without metadata go last); ``N``
        keeps the alphabetical title order.
        '''
        if repository.get_preference(ORDER_PREF, 'F') == 'F':
            dates = {}
            for game in games:
                try:
                    date = repository.load_details(game).release
                except Exception:  # noqa: BLE001 - one bad row must not block the list
                    date = ''
                if date:
                    dates[game.idgame] = date
            self.model.set_release_dates(dates)
            self.model.set_start_order('date')
            order = Qt.SortOrder.DescendingOrder
        else:
            self.model.set_start_order('name')
            order = Qt.SortOrder.AscendingOrder
        header = self.table.horizontalHeader()
        previous = header.blockSignals(True)
        header.setSortIndicator(0, order)
        header.blockSignals(previous)

    def _on_refresh_failed(self, message):
        self._set_busy(False)
        self.statusBar().showMessage(
            self.tr('Refresh failed: %s') % message, 8000)

    def _set_busy(self, busy, message=''):
        self.status_busy.setVisible(busy)
        self._update_actions()
        if busy and message:
            self.statusBar().showMessage(message)

    # ------------------------------------------------------------- write state

    def _write_busy(self):
        return (self._thread is not None or self._write_thread is not None
                or self._batch is not None
                or self._scan_thread is not None
                or self._wiitdb_thread is not None)

    def _selected_rows(self):
        rows = [index.row()
                 for index in self.table.selectionModel().selectedRows()]
        return sorted(rows)

    def _selected_games(self):
        return [self.model.game_at(row) for row in self._selected_rows()]

    def _selected_game(self):
        rows = self._selected_rows()
        return self.model.game_at(rows[0]) if rows else None

    def _selected_row(self):
        rows = self._selected_rows()
        return rows[0] if rows else -1

    def _current_partition(self):
        return self._partition_for(self._current_device())

    def _partition_writable(self, device):
        '''WBFS partitions and FAT32 ``wbfs/`` libraries accept writes.'''
        partition = self._partition_for(device)
        if partition is None:
            return True
        if partition.kind == 'wbfs' and not partition.library_path:
            return True
        return self._fat32_state(partition) == 'library'

    def _is_fat32_device(self, device):
        '''True when *device* is stored as a FAT32 partition.'''
        partition = self._partition_for(device)
        if partition is not None:
            return partition.kind == 'fat32'
        return repository.stored_partition_kind(device) == 'fat32'

    def _partition_for(self, device):
        for partition in self._partitions:
            if partition.device == device:
                return partition
        return None

    def _fat32_state(self, partition):
        '''Classify a FAT32 row from the fields reported by the data layer.

        ``library`` drives already keep games in a ``wbfs/`` folder and accept
        library writes; ``empty`` drives are mounted and can be formatted; a
        drive without a mount point is ``unmounted`` until the user mounts it.
        '''
        if partition.kind != 'fat32':
            return 'wbfs'
        if partition.has_wbfs_library or partition.library_path \
                or partition.games:
            # A drive with a `wbfs/` folder, or with known games, is a FAT32
            # library instead of an empty drive offered for formatting.
            return 'library'
        if partition.mount_point:
            return 'empty'
        return 'unmounted'

    def _clone_targets(self, source):
        '''WBFS partitions a clone of *source* can be written to.'''
        source_device = source.device if source is not None else ''
        return [partition for partition in self._partitions
                if partition.kind == 'wbfs' and not partition.library_path
                and partition.device != source_device]

    def _can_clone(self, game):
        '''A clone needs a WBFS source, a second WBFS partition and the tool.'''
        if game is None or not tool_available(Toolchain.from_config().wwt):
            return False
        source = self._partition_for(game.device)
        if source is None or source.kind != 'wbfs' or source.library_path:
            return False
        return bool(self._clone_targets(source))

    def _convert_tools_available(self):
        return tool_available(Toolchain.from_config().wit)

    def _update_actions(self):
        busy = self._write_busy()
        games = [] if busy else self._selected_games()
        partition = None if busy else self._current_partition()
        can_batch = bool(games) and all(
            self._partition_writable(game.device) for game in games)
        can_single = can_batch and len(games) == 1
        writable = bool(
            partition and self._partition_writable(partition.device)
            and not busy)
        wbfs_source = bool(
            partition and partition.kind == 'wbfs'
            and not partition.library_path and not busy)
        can_clone_all = bool(
            wbfs_source and tool_available(Toolchain.from_config().wwt)
            and self._clone_targets(partition))

        self.refresh_action.setEnabled(not busy)
        self.add_action.setEnabled(writable)
        self.add_archive_action.setEnabled(writable)
        self.add_folder_action.setEnabled(writable)
        self.extract_action.setEnabled(can_batch)
        self.clone_action.setEnabled(
            can_single and self._can_clone(games[0]))
        self.clone_all_action.setEnabled(can_clone_all)
        self.convert_action.setEnabled(
            not busy and self._convert_tools_available())
        self.rename_action.setEnabled(can_single)
        self.delete_action.setEnabled(can_batch)
        self.format_action.setEnabled(
            bool(partition and partition.kind == 'fat32'
                 and self._fat32_state(partition) != 'unmounted'
                 and not busy))
        self.wiitdb_update_action.setEnabled(not busy)
        self.wiitdb_import_action.setEnabled(not busy)
        self.extract_button.setEnabled(can_batch)
        self.delete_button.setEnabled(can_batch)
        self.rename_button.setEnabled(can_single)
        self.art_target.setEnabled(can_single)
        self.art_download_button.setEnabled(can_single)
        self.art_replace_button.setEnabled(can_single)
        self.art_delete_button.setEnabled(can_single)
        self.covers_selected_button.setEnabled(bool(games) and not busy)
        self.covers_all_button.setEnabled(bool(self._games) and not busy)

    def _remember_selection(self):
        games = self._selected_games()
        if len(games) > 1:
            self._pending_selection = (
                'games',
                tuple((game.device, game.idgame) for game in games))
        elif games:
            self._pending_selection = (
                'game', games[0].device, games[0].idgame)
        else:
            self._pending_selection = ('row', self._selected_row())

    def _restore_selection(self):
        '''Re-select the games remembered before the refresh, if they exist.'''
        spec = self._pending_selection
        self._pending_selection = None
        if spec is None:
            remembered = self._row_for_idgame(self._remembered_idgame)
            if remembered is not None:
                self.table.selectRow(remembered)
                return
            spec = ('row', -1)
        if spec[0] == 'row':
            row = spec[1]
            if self.model.rowCount():
                self.table.selectRow(
                    min(max(row, 0), self.model.rowCount() - 1))
            else:
                self._show_game(None)
            return
        if spec[0] == 'games':
            rows = [
                row for row in range(self.model.rowCount())
                if any((not device or self.model.game_at(row).device == device)
                       and self.model.game_at(row).idgame == idgame
                       for device, idgame in spec[1])
            ]
            if rows:
                self._select_rows(rows)
            else:
                self._select_first()
            return
        _, device, idgame = spec
        row = self._row_for_idgame(idgame, device)
        if row is not None:
            self.table.selectRow(row)
            return
        self._select_first()

    def _row_for_idgame(self, idgame, device=''):
        '''First visible row for *idgame* (optionally limited to *device*).'''
        if not idgame:
            return None
        for row in range(self.model.rowCount()):
            game = self.model.game_at(row)
            if game.idgame == idgame and (not device or game.device == device):
                return row
        return None

    def _select_rows(self, rows):
        '''Select several rows at once without dropping the existing flags.'''
        selection = QItemSelection()
        columns = self.model.columnCount()
        for row in rows:
            selection.select(self.model.index(row, 0),
                             self.model.index(row, columns - 1))
        self.table.selectionModel().select(
            selection,
            QItemSelectionModel.SelectionFlag.ClearAndSelect
            | QItemSelectionModel.SelectionFlag.Rows)

    def _refresh_after_write(self, spec=None):
        self._pending_selection = spec
        self.refresh_library()

    # ---------------------------------------------------------------- sidebar

    def _populate_sidebar(self):
        current = self._current_device() or self._remembered_device

        self.sidebar_list.blockSignals(True)
        self.sidebar_list.clear()

        item = QListWidgetItem(self.tr('All games'))
        item.setData(Qt.ItemDataRole.UserRole, '')
        item.setToolTip(self.tr('Every game in the library'))
        self.sidebar_list.addItem(item)

        for partition in self._partitions:
            state = self._fat32_state(partition)
            if state == 'library':
                label = self.tr('FAT32 (wbfs library)')
                detail = '%.1f / %.0f GB' % (
                    partition.used_gb, partition.total_gb)
            elif state == 'empty':
                label = self.tr('Empty FAT32')
                detail = '%.1f / %.0f GB' % (
                    partition.used_gb, partition.total_gb)
            elif state == 'unmounted':
                label = self.tr('FAT32 (not mounted)')
                detail = ''
            else:
                label = ''
                detail = '%.1f / %.0f GB' % (
                    partition.used_gb, partition.total_gb)

            parts = [part for part in (label, detail) if part]
            item = QListWidgetItem(
                '%s\n%s' % (partition.device, ' · '.join(parts)))
            item.setData(Qt.ItemDataRole.UserRole, partition.device)
            if state == 'unmounted':
                item.setFlags(item.flags() & ~(
                    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable))
                item.setToolTip(
                    self.tr('%s is not mounted. Mount it to use it.')
                    % partition.device)
            else:
                item.setToolTip(
                    self.tr('%s · %s\n%d games · %.1f GB free') % (
                        partition.device, label or 'wbfs',
                        partition.games, partition.free_gb))
            self.sidebar_list.addItem(item)

        self.sidebar_list.blockSignals(False)
        self.sidebar_hint.setVisible(not self._partitions)

        row = 0
        for index in range(self.sidebar_list.count()):
            item = self.sidebar_list.item(index)
            if item.data(Qt.ItemDataRole.UserRole) == current \
                    and item.flags() & Qt.ItemFlag.ItemIsSelectable:
                row = index
                break
        self.sidebar_list.setCurrentRow(row)

    def _current_device(self):
        item = self.sidebar_list.currentItem()
        if item is None:
            return ''
        return item.data(Qt.ItemDataRole.UserRole) or ''

    def _on_partition_changed(self, row):
        if row < 0:
            return
        item = self.sidebar_list.currentItem()
        if item is not None \
                and not item.flags() & Qt.ItemFlag.ItemIsSelectable:
            # An unmounted FAT32 row is shown but cannot become the active
            # partition; keep "All games" selected instead.
            self.sidebar_list.setCurrentRow(0)
            return
        device = self._current_device()
        self.model.set_device_filter(device)
        if device != self._remembered_device:
            self._remembered_device = device
            repository.set_preference(DEVICE_PREF, device, 'string')
        self._update_center()
        self._update_view_header()
        self._select_first()
        self._update_actions()
        self._update_status_summary()

    def _update_view_header(self):
        device = self._current_device()
        if device:
            self.view_title.setText(device)
        else:
            self.view_title.setText(self.tr('All games'))
        self.view_count.setText(
            self.count_text(self.model.rowCount(), 'game'))

    # ------------------------------------------------------------------ center

    def _update_center(self):
        rows = self.model.rowCount()
        text = self.search.text().strip()

        if rows:
            self.stack.setCurrentIndex(1)
            self._update_view_header()
            return

        self.stack.setCurrentIndex(0)
        if not self._partitions:
            self.empty_title.setText(self.tr('No WBFS partition found'))
            self.empty_subtitle.setText(
                self.tr('Connect a WBFS or FAT32 drive, then rescan. '
                        'Wiithon-NG stores its library in your home folder.'))
            self.empty_button.setText(self.tr('Scan again'))
        elif text:
            self.empty_title.setText(self.tr('No matching games'))
            self.empty_subtitle.setText(
                self.tr('Nothing in this view matches “%s”.') % text)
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

    def _on_search_changed(self, text):
        self.model.set_text_filter(text)
        self._update_center()
        self._select_first()

    def _focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def _select_first(self):
        if self.model.rowCount():
            self.table.selectRow(0)
        else:
            self._show_game(None)

    # ----------------------------------------------------------------- details

    def _on_game_selected(self, *_):
        games = self._selected_games()
        if len(games) > 1:
            self._show_summary(games)
        elif games:
            self._show_game(games[0])
            self._remember_game(games[0])
        else:
            self._show_game(None)
        self._update_actions()
        self._update_status_summary()

    def _remember_game(self, game):
        '''Keep the selected IDGAME so the next start re-selects it.'''
        if self._refreshing or not game.idgame:
            return
        if game.idgame == self._remembered_idgame:
            return
        self._remembered_idgame = game.idgame
        repository.set_preference(IDGAME_PREF, game.idgame, 'string')

    def _show_summary(self, games):
        '''Show an aggregated panel while several games are selected.

        Rename stays a single-game action, so the panel explains that batch
        Extract/Delete apply to every selected game.
        '''
        devices = []
        for game in games:
            if game.device and game.device not in devices:
                devices.append(game.device)
        total = sum(game.size_gb for game in games)

        self.cover.clear()
        self.cover.setText(self.count_text(len(games), 'game'))
        self.cover.setToolTip(self.tr('Multiple games are selected.'))
        self.cover_status.setText('')
        self.disc.clear()
        self.disc.setText(self.tr('No disc art'))
        self.disc.setToolTip('')
        self.disc_status.setText('')
        self.detail_title.setText(
            self.tr('%d games selected') % len(games))
        self.chip_id.setText(self.count_text(len(games), 'game'))
        self.chip_partition.setText(', '.join(devices) or '—')
        self.detail_notice.setText(self.tr(
            'Batch actions apply to every selected game. Rename is only '
            'available for one game at a time.'))
        self.detail_notice.setVisible(True)
        for key, value in self.meta_values.items():
            value.setText('%.2f GB' % total if key == 'size' else '—')
        self.synopsis.setText(self.tr(
            'Use Extract or Delete to act on every selected game.'))

    def _show_empty_details(self):
        '''Reset the panel when the selection is empty.'''
        self._clear_art()
        self.detail_notice.setVisible(False)
        self.detail_title.setText(self.tr('No game selected'))
        self.chip_id.setText('—')
        self.chip_partition.setText('—')
        for value in self.meta_values.values():
            value.setText('—')
        self.synopsis.setText(self.tr('Select a game to see its details.'))

    def _show_game(self, game):
        if game is None:
            self._show_empty_details()
            return

        details = repository.load_details(game)
        self._render_game_art(game)

        self.detail_title.setText(details.game.title or details.game.idgame)
        self.chip_id.setText(details.game.idgame or '—')
        self.chip_partition.setText(details.game.device or '—')

        if details.has_metadata:
            self.detail_notice.setVisible(False)
        else:
            self.detail_notice.setText(
                self.tr('No WIITDB metadata for this game. Only the local '
                        'library entry is shown.'))
            self.detail_notice.setVisible(True)

        self.meta_values['size'].setText('%.2f GB' % details.game.size_gb)
        self.meta_values['region'].setText(details.region or '—')
        self.meta_values['developer'].setText(details.developer or '—')
        self.meta_values['publisher'].setText(details.publisher or '—')
        self.meta_values['release'].setText(details.release or '—')
        self.meta_values['genres'].setText(details.genres or '—')
        self.meta_values['players'].setText(details.players or '—')

        self.synopsis.setText(
            details.synopsis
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

    def _render_game_art(self, game, request=True):
        '''Show the configured cover kind plus the configured disc kind.'''
        self._render_artwork(
            game, self.covers.settings.cover_kind, self.cover,
            self.cover_status, self.tr('No cover'), request=request)
        self._render_artwork(
            game, self.covers.settings.disc_kind, self.disc,
            self.disc_status, self.tr('No disc art'), request=request)

    def _render_artwork(self, game, kind, label, status_label, placeholder,
                        request=True):
        idgame = game.idgame or ''
        cached = self.covers.cached_path(idgame, kind) if idgame else ''
        path = cached
        if not path and kind in ('front', '3d', 'back'):
            # Keep showing artwork copied by the legacy GTK front-end while
            # the new cache fills in.
            path = game.cover_path or ''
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
        state = 'cached' if not pixmap.isNull() \
            else self.covers.status(idgame, kind)
        self._set_art_status(
            status_label, state, self.covers.error_text(idgame, kind))

    def _set_art_status(self, label, state, error=''):
        texts = {
            cover_ui.STATUS_CACHED: self.tr('Cached'),
            cover_ui.STATUS_MISSING: self.tr('Missing'),
            cover_ui.STATUS_FAILED: self.tr('Load failed'),
            cover_ui.STATUS_LOADING: self.tr('Loading…'),
        }
        label.setText(texts.get(state, self.tr('Missing')))
        label.setToolTip(error or '')

    def _on_cover_fetched(self, result):
        '''Refresh the row and the details panel when artwork arrives.'''
        if result is None:
            return
        self.model.refresh_cover(result.idgame)
        game = self._selected_game()
        if game is not None and game.idgame == result.idgame:
            self._render_game_art(game)

    def _current_art_kind(self):
        target = self.art_target.currentData()
        if target == 'disc':
            return self.covers.settings.disc_kind
        return self.covers.settings.cover_kind

    # ---------------------------------------------------------- context menu

    def _partition_path(self, device):
        '''Folder that represents the partition on disk, or ``''``.

        FAT32 ``wbfs`` folders open at their mount root; WBFS partitions have
        no kernel filesystem, so they are only openable while mounted.
        '''
        partition = self._partition_for(device)
        if partition is not None and partition.library_path:
            return (os.path.dirname(partition.library_path)
                    or partition.library_path)
        return self._mount_point(device)

    @staticmethod
    def _mount_point(device):
        if not device:
            return ''
        unescape = getattr(repository, '_unescape_mount', lambda text: text)
        try:
            with open('/proc/mounts', encoding='utf-8', errors='replace') as table:
                for line in table:
                    fields = line.split()
                    if len(fields) >= 2 and unescape(fields[0]) == device:
                        return unescape(fields[1])
        except OSError:
            return ''
        return ''

    def _build_context_menu(self, game):
        '''Context menu for one game (empty when nothing is selected).'''
        menu = QMenu(self)
        menu.setObjectName('gameContextMenu')
        if game is None:
            return menu
        title = game.title or game.idgame

        copy_title = menu.addAction(self.tr('Copy title'))
        copy_title.setObjectName('contextCopyTitle')
        copy_title.triggered.connect(lambda: self._copy_text(title))

        copy_id = menu.addAction(self.tr('Copy IDGAME'))
        copy_id.setObjectName('contextCopyIdgame')
        copy_id.triggered.connect(lambda: self._copy_text(game.idgame))

        menu.addSeparator()

        download = menu.addAction(self.tr('Download cover/disc art'))
        download.setObjectName('contextDownloadCovers')
        download.triggered.connect(
            lambda: self._download_covers_for_game(game))
        delete_art = menu.addAction(self.tr('Delete local cover'))
        delete_art.setObjectName('contextDeleteCover')
        delete_art.triggered.connect(
            lambda: self._delete_local_cover(game))

        menu.addSeparator()

        path = self._partition_path(game.device)
        open_partition = menu.addAction(self.tr('Open partition'))
        open_partition.setObjectName('contextOpenPartition')
        open_partition.setEnabled(bool(path))
        if path:
            open_partition.triggered.connect(lambda: self._launch(
                repository.get_preference(OPEN_DIR_PREF, 'xdg-open'), path,
                self.tr('Open partition')))
        else:
            open_partition.setToolTip(self.tr('The partition is not mounted.'))

        wiitdb = menu.addAction(self.tr('View on WiiTDB'))
        wiitdb.setObjectName('contextViewWiitdb')
        wiitdb.setEnabled(repository.load_details(game).has_metadata)
        if wiitdb.isEnabled():
            wiitdb.triggered.connect(lambda: self._open_url(
                WII_TDB_GAME_URL % game.idgame, self.tr('View on WiiTDB')))

        search = menu.addMenu(self.tr('Search the web'))
        search.setObjectName('contextSearch')
        for label, key, default in SEARCH_ENGINES:
            action = search.addAction(label)
            action.setObjectName('contextSearch%s' % label)
            action.triggered.connect(
                lambda _=False, c=key, d=default, j=game:
                self._open_url(self._search_url(c, d, j),
                               self.tr('Search the web')))
        return menu

    def _show_game_context_menu(self, position):
        row = self.table.indexAt(position).row()
        game = self.model.game_at(row) if row >= 0 else None
        if game is None:
            game = self._selected_game()
        menu = self._build_context_menu(game)
        if menu.actions():
            menu.exec(self.table.viewport().mapToGlobal(position))
        menu.deleteLater()

    def _copy_text(self, text):
        QGuiApplication.clipboard().setText(text or '')
        self.statusBar().showMessage(
            self.tr('Copied to the clipboard'), 2000)

    def _search_url(self, key, default, game):
        '''Fill a search template from the preferences with the game title.'''
        template = repository.get_preference(key, default)
        title = urllib.parse.quote(game.title or game.idgame, safe='')
        if '%s' not in template:
            return template
        try:
            return template % title
        except (TypeError, ValueError):
            return template

    def _open_url(self, url, title):
        self._launch(
            repository.get_preference(OPEN_WEB_PREF, 'xdg-open'), url, title)

    def _launch(self, command, destination, title):
        arguments = shlex.split(command) or ['xdg-open']
        try:
            subprocess.Popen(
                arguments + [destination], stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, close_fds=True)
        except OSError as error:
            QMessageBox.warning(self, title, str(error))

    # --------------------------------------------------------------- artwork

    def _art_kind_label(self, kind):
        if kind in ('disc', 'disc_custom'):
            return self.tr('Disc art')
        return self.tr('Cover')

    def _cover_task(self, idgame, kind, force=False):
        '''One cover download as a task-queue job (no partition lock needed).'''
        request = self.covers.request_for(idgame, kind)
        cache = self.covers.cache

        def _run(cancel_event, _on_progress=None):
            if cancel_event is not None and cancel_event.is_set():
                return None
            result = cache.fetch(request, force=force)
            if cancel_event is not None and cancel_event.is_set():
                return None
            self.covers.record(result)
            return result

        return Task(JobKind.COVER, handler=_run)

    def _start_cover_batch(self, pairs, title=None):
        tasks = []
        for game, kind in pairs:
            label = '%s · %s' % (
                game.idgame or game.title, self._art_kind_label(kind))
            tasks.append((self._cover_task(game.idgame, kind), label))
        if not tasks:
            self.statusBar().showMessage(
                self.tr('Select at least one game'), 4000)
            return False
        return self._start_batch(
            'cover', tasks, title or self.tr('Downloading covers…'),
            grouped=True)

    def download_selected_covers(self):
        games = self._selected_games()
        if not games:
            self.statusBar().showMessage(
                self.tr('Select at least one game'), 4000)
            return False
        pairs = [(game, kind) for game in games
                 for kind in (self.covers.settings.cover_kind,
                              self.covers.settings.disc_kind)]
        return self._start_cover_batch(pairs)

    def download_all_covers(self):
        if not self._games:
            self.statusBar().showMessage(
                self.tr('The library is empty'), 4000)
            return False
        pairs = [(game, kind) for game in self._games
                 for kind in (self.covers.settings.cover_kind,
                              self.covers.settings.disc_kind)]
        return self._start_cover_batch(
            pairs, self.tr('Downloading all covers…'))

    def _download_covers_for_game(self, game):
        return self._start_cover_batch(
            [(game, kind) for kind in (self.covers.settings.cover_kind,
                                        self.covers.settings.disc_kind)],
            self.tr('Downloading cover/disc art…'))

    def download_current_art(self):
        game = self._selected_game()
        if game is None:
            return False
        kind = self._current_art_kind()
        label = '%s · %s' % (
            game.idgame or game.title, self._art_kind_label(kind))
        return self._start_batch(
            'cover', [(self._cover_task(game.idgame, kind, force=True),
                       label)],
            self.tr('Downloading %s…') % self._art_kind_label(kind),
            grouped=True)

    def replace_current_art(self):
        '''Replace the selected cached image with a local PNG/JPEG.'''
        game = self._selected_game()
        if game is None:
            return False
        kind = self._current_art_kind()
        path, _filtro = QFileDialog.getOpenFileName(
            self, self.tr('Replace artwork'),
            '', self.tr('Images (*.png *.jpg *.jpeg)'))
        if not path:
            return False
        try:
            with open(path, 'rb') as stream:
                data = stream.read()
        except OSError as error:
            QMessageBox.warning(self, self.tr('Replace artwork'), str(error))
            return False
        result = self.covers.replace(game.idgame, kind, data)
        if not result.ok:
            QMessageBox.warning(
                self, self.tr('Replace artwork'),
                result.error or self.tr('Unknown error'))
            return False
        self.model.refresh_cover(game.idgame)
        self._render_game_art(game, request=False)
        self.statusBar().showMessage(
            self.tr('Artwork replaced from %s') % os.path.basename(path), 5000)
        return True

    def delete_current_art(self):
        game = self._selected_game()
        if game is None:
            return False
        kind = self._current_art_kind()
        label = self._art_kind_label(kind)
        if QMessageBox.question(
                self, self.tr('Delete cached artwork'),
                self.tr('Delete the cached %(kind)s for %(game)s?') % {
                    'kind': label,
                    'game': game.title or game.idgame},
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return False
        deleted = self.covers.delete(game.idgame, kind)
        self.model.refresh_cover(game.idgame)
        self._render_game_art(game, request=False)
        self.statusBar().showMessage(
            self.tr('Deleted %d cached file(s)') % deleted, 5000)
        return True

    def _delete_local_cover(self, game):
        '''Delete every cached front/3D/full cover of one game.'''
        deleted = 0
        for kind in ('front', '3d', 'back'):
            deleted += self.covers.delete(game.idgame, kind)
        self.model.refresh_cover(game.idgame)
        if self._selected_game() is not None \
                and self._selected_game().idgame == game.idgame:
            self._render_game_art(self._selected_game(), request=False)
        self.statusBar().showMessage(
            self.tr('Deleted %d cached cover file(s)') % deleted, 5000)
        return deleted

    def _refresh_cover_ui(self, request=True):
        self.model.refresh_all_covers()
        game = self._selected_game()
        if game is not None:
            self._render_game_art(game, request=request)

    # ---------------------------------------------------------------- writes

    def _require_add_target(self, title):
        '''Current partition when it accepts adds, else show why and return None.'''
        partition = self._current_partition()
        if partition is None:
            QMessageBox.information(
                self, title,
                self.tr('Select a WBFS or FAT32 library partition first.'))
            return None
        if not self._partition_writable(partition.device):
            QMessageBox.information(
                self, title,
                self.tr('Adding games is only available on WBFS partitions '
                        'or FAT32 wbfs libraries.'))
            return None
        return partition

    def _check_add_image(self, device, path, seen=None):
        '''Validate one add with the FAT32 or WBFS data-layer pre-check.'''
        if self._is_fat32_device(device):
            return repository.fat32_add_target(
                device, path, seen_paths=seen)
        return repository.check_add_image(device, path, seen_paths=seen)

    def _add_task(self, device, path):
        '''Queueable add job; FAT32 libraries run repository.add_game().'''
        if not self._is_fat32_device(device):
            return Task(JobKind.ADD, (device, path), priority=Priority.HIGH)

        def _handler(cancel_event, on_progress):
            try:
                repository.add_game(
                    device, path, cancel_event=cancel_event,
                    on_progress=on_progress)
            except repository.RepositoryCancelled:
                if not cancel_event.is_set():
                    raise
            return None

        return Task(JobKind.ADD, (device, path), handler=_handler,
                    priority=Priority.HIGH)

    def _delete_task(self, game):
        '''Queueable delete job; FAT32 libraries run repository.delete_game().'''
        if not self._is_fat32_device(game.device):
            return Task(
                JobKind.DELETE, (game.device, game.idgame),
                priority=Priority.HIGH)

        def _handler(cancel_event, on_progress):
            try:
                repository.delete_game(game, cancel_event=cancel_event)
            except repository.RepositoryCancelled:
                if not cancel_event.is_set():
                    raise
            return None

        return Task(JobKind.DELETE, (game.device, game.idgame),
                    handler=_handler, priority=Priority.HIGH)

    def _extract_task(self, game, format, destination, output_format):
        '''Queueable extract job; FAT32 libraries run repository.extract_game().'''
        try:
            relative = repository.extract_relative_path(
                game, format, output_format)
        except repository.RepositoryError:
            # The pre-check already reported the unpredictable name; leave the
            # argument empty so wwt names the file itself.
            relative = ''
        args = (game.device, game.idgame, format, destination, output_format,
                relative)
        if not self._is_fat32_device(game.device):
            return Task(JobKind.EXTRACT, args, priority=Priority.HIGH)

        def _handler(cancel_event, on_progress):
            try:
                repository.extract_game(
                    game, destination, format, wbfs_format=output_format,
                    overwrite=True, cancel_event=cancel_event,
                    on_progress=on_progress)
            except repository.RepositoryCancelled:
                if not cancel_event.is_set():
                    raise
            return None

        return Task(JobKind.EXTRACT, args, handler=_handler,
                    priority=Priority.HIGH)

    def _precheck_add_images(self, device, files, rejected=None):
        '''Validate picked images and skip the rejected ones.

        Thin wrapper over the module-level pre-check so the synchronous pick
        paths and the background folder scan share one rule set.
        '''
        return _precheck_add_images(device, files, rejected=rejected)

    # ------------------------------------------------------------ drag & drop

    @staticmethod
    def _local_drop_paths(mime):
        '''Local file paths carried by a drag-and-drop payload.'''
        if mime is None or not mime.hasUrls():
            return []
        paths = []
        for url in mime.urls():
            if not url.isLocalFile():
                continue
            path = url.toLocalFile()
            if path:
                paths.append(path)
        return paths

    def _select_row_for_keyboard(self, row):
        '''Select and scroll to *row* from a keyboard navigation key.'''
        count = self.model.rowCount()
        if count <= 0:
            return False
        row = max(0, min(row, count - 1))
        index = self.model.index(row, 0)
        self.table.setCurrentIndex(index)
        self.table.selectionModel().select(
            index,
            QItemSelectionModel.SelectionFlag.ClearAndSelect
            | QItemSelectionModel.SelectionFlag.Rows)
        self.table.scrollTo(index)
        return True

    def eventFilter(self, obj, event):
        table = getattr(self, 'table', None)
        if table is not None and (obj is table or obj is table.viewport()):
            if event.type() == QEvent.Type.KeyPress \
                    and obj is table \
                    and event.key() in (Qt.Key.Key_Home, Qt.Key.Key_End) \
                    and not (event.modifiers()
                             & Qt.KeyboardModifier.ShiftModifier):
                row = 0 if event.key() == Qt.Key.Key_Home \
                    else self.model.rowCount() - 1
                if self._select_row_for_keyboard(row):
                    return True
            if event.type() in (QEvent.Type.DragEnter, QEvent.Type.DragMove):
                if self._local_drop_paths(event.mimeData()):
                    event.acceptProposedAction()
                else:
                    event.ignore()
                return True
            if event.type() == QEvent.Type.Drop:
                paths = self._local_drop_paths(event.mimeData())
                if paths:
                    event.acceptProposedAction()
                    self.handle_dropped_paths(paths)
                else:
                    event.ignore()
                return True
        return super().eventFilter(obj, event)

    def dragEnterEvent(self, event):
        if self._local_drop_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._local_drop_paths(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = self._local_drop_paths(event.mimeData())
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        self.handle_dropped_paths(paths)

    def handle_dropped_paths(self, paths):
        '''Add dropped images, RAR/7z archives and folders to the current library.

        Reuses the normal add flow: target validation, one confirmation, the
        FAT32/WBFS add pre-check, archive/folder scanning, the shared task
        queue and the usual summary/error dialogs.
        '''
        title = self.tr('Add dropped items')
        clean = []
        for path in paths or ():
            if path and path not in clean:
                clean.append(path)
        if not clean:
            return False
        partition = self._require_add_target(title)
        if partition is None:
            return False
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return False

        images = []
        archives = []
        folders = []
        unsupported = []
        for path in clean:
            if os.path.isdir(path):
                folders.append(path)
            elif os.path.isfile(path):
                if repository.detect_format(path):
                    images.append(path)
                elif os.path.splitext(path)[1].lower() in ('.rar', '.7z'):
                    archives.append(path)
                else:
                    unsupported.append(path)
            else:
                unsupported.append(path)

        if not images and not archives and not folders:
            QMessageBox.warning(
                self, title,
                self.tr('No supported ISO/WBFS/WDF image, RAR/7z archive or '
                        'folder was found in the dropped items.'))
            return False

        names = [os.path.basename(path.rstrip(os.sep)) or path
                 for path in images + archives + folders]
        preview = '\n'.join(names[:5])
        if len(names) > 5:
            preview += '\n' + self.tr('… and %d more') % (len(names) - 5)
        question = self.tr('Add %d item(s) to %s?') % (
            len(names), partition.device)
        if preview:
            question += '\n\n' + preview
        if unsupported:
            question += '\n\n' + self.tr(
                '%d unsupported file(s) will be skipped.') % len(unsupported)
        if QMessageBox.question(
                self, title, question,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return False

        scan_errors = []
        all_images = list(images)
        all_archives = list(archives)
        for folder in folders:
            scan = repository.scan_add_directory(folder)
            scan_errors.extend(scan.errors)
            all_images.extend(scan.images)
            all_archives.extend(scan.archives)

        if all_archives and not repository.archive_tools():
            QMessageBox.critical(
                self, title,
                self.tr('No RAR/7z extractor was found; install unrar or 7z.'))
            return False

        rejected = []
        valid, problems = self._precheck_add_images(
            partition.device, all_images, rejected=rejected)
        for path in unsupported:
            name = os.path.basename(path)
            reason = (self.tr('Unsupported file type: %s') % name
                      if os.path.exists(path)
                      else self.tr('File not found: %s') % name)
            problems.append('%s: %s' % (name, reason))
            rejected.append((name, reason, False))
        if scan_errors:
            QMessageBox.warning(
                self, title,
                self.tr('Some folders could not be read:\n%s')
                % '\n'.join(scan_errors))
        if problems:
            QMessageBox.warning(
                self, title,
                self.tr('Some files were skipped:\n%s')
                % '\n'.join(problems))
        if not valid and not all_archives:
            return False
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return False

        tasks = [
            (self._add_task(partition.device, path), os.path.basename(path))
            for path in valid
        ]
        tasks.extend(
            (repository.rar_add_task(partition.device, path,
                                     priority=Priority.HIGH),
             os.path.basename(path))
            for path in all_archives)
        duplicates = sum(1 for _name, _reason, copy in rejected if copy)
        preset = {
            'skipped': duplicates,
            'duplicates': duplicates,
            'invalid': len(rejected) - duplicates,
            'failures': ['%s: %s' % (name, reason)
                         for name, reason, copy in rejected if not copy],
        }
        return self._start_batch(
            'add_drop', tasks, self.tr('Adding dropped items…'),
            collect=self._collect_directory_task, preset=preset)

    def add_games(self):
        '''Pick images and queue one ADD task per file for the current partition.'''
        partition = self._require_add_target(self.tr('Add games'))
        if partition is None:
            return

        start_dir = repository.get_preference(ADD_DIR_PREF, os.getcwd())
        files, _ = QFileDialog.getOpenFileNames(
            self, self.tr('Add games'), start_dir,
            self.tr('Wii images (*.iso *.wbfs *.wdf)'))
        if not files:
            return
        repository.set_preference(
            ADD_DIR_PREF, os.path.dirname(files[0]), 'string')

        valid, problems = self._precheck_add_images(
            partition.device, files)
        if problems:
            QMessageBox.warning(
                self, self.tr('Add games'),
                self.tr('Some files were skipped:\n%s')
                % '\n'.join(problems))
        if not valid:
            return

        tasks = [
            (self._add_task(partition.device, path), os.path.basename(path))
            for path in valid
        ]
        self._start_batch('add', tasks, self.tr('Adding games…'))

    def add_archives(self):
        '''Unpack picked RAR/7z archives and add their images.

        Each archive is a queue job (`repository.rar_add_task`), so unpacking
        and the per-image add report progress and can be cancelled.  The
        summary counts added, skipped (game already stored) and failed images.
        '''
        partition = self._require_add_target(self.tr('Add archive'))
        if partition is None:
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

        start_dir = repository.get_preference(ADD_DIR_PREF, os.getcwd())
        files, _ = QFileDialog.getOpenFileNames(
            self, self.tr('Add archive'), start_dir,
            self.tr('RAR/7z archives (*.rar *.7z)'))
        if not files:
            return
        repository.set_preference(
            ADD_DIR_PREF, os.path.dirname(files[0]), 'string')

        tasks = [
            (repository.rar_add_task(partition.device, path,
                                     priority=Priority.HIGH),
             os.path.basename(path))
            for path in files
        ]
        self._start_batch(
            'add_archive', tasks, self.tr('Adding archives…'),
            collect=self._collect_archive)

    def add_folder(self):
        '''Scan a folder recursively and queue its images and archives.

        The scan and the per-image pre-check run in `ScanWorker`, so a deep or
        slow tree never blocks the window; the batch itself starts from the
        worker's result.  The dialog can be cancelled while scanning, and the
        batch can still be cancelled afterwards.
        '''
        partition = self._require_add_target(self.tr('Add folder'))
        if partition is None:
            return
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return

        start_dir = repository.get_preference(ADD_DIR_PREF, os.getcwd())
        folder = QFileDialog.getExistingDirectory(
            self, self.tr('Add folder'), start_dir)
        if not folder:
            return
        repository.set_preference(ADD_DIR_PREF, folder, 'string')
        self._start_folder_scan(partition, folder)

    def _start_folder_scan(self, partition, folder):
        '''Run the scan + pre-check in a worker thread.'''
        self._scan_partition = partition
        self._scan_folder = folder
        self._scan_outcome = None
        self._scan_label = self.tr('Scanning %s…') % folder
        (self._scan_progress,
         self._scan_cancel_button) = self._new_progress_dialog(
            self._scan_label, self._cancel_scan, True)
        worker = ScanWorker(folder, partition.device)
        thread = QThread(self)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progressed.connect(self._on_scan_progress)
        worker.finished.connect(self._on_scan_finished)
        worker.failed.connect(self._on_scan_failed)
        worker.cancelled.connect(self._on_scan_cancelled)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.cancelled.connect(thread.quit)
        thread.finished.connect(self._on_scan_thread_finished)
        self._scan_worker = worker
        self._scan_thread = thread
        self._update_actions()
        thread.start()

    def _cancel_scan(self):
        '''Ask the background scan to stop at its next folder.'''
        worker = self._scan_worker
        if worker is not None:
            worker.cancel()
        if self._scan_progress is not None:
            self._scan_progress.setLabelText(self.tr('Cancelling…'))
        if self._scan_cancel_button is not None:
            self._scan_cancel_button.setEnabled(False)

    def _on_scan_progress(self, message):
        dialog = self._scan_progress
        if dialog is not None and message:
            dialog.setLabelText('%s\n%s' % (self._scan_label, message))

    def _on_scan_finished(self, result):
        self._scan_outcome = ('finished', result)

    def _on_scan_failed(self, message):
        self._scan_outcome = ('failed', message)

    def _on_scan_cancelled(self):
        self._scan_outcome = ('cancelled', None)

    def _on_scan_thread_finished(self):
        thread = self._scan_thread
        worker = self._scan_worker
        self._scan_thread = None
        self._scan_worker = None
        self._scan_cancel_button = None
        self._scan_label = ''
        dialog = self._scan_progress
        self._scan_progress = None
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()
        if thread is not None:
            thread.deleteLater()
        # The worker has no parent: dropping the last Python reference after
        # its thread stopped frees it; `deleteLater` would target a stopped
        # event loop.
        worker = None
        partition = self._scan_partition
        folder = self._scan_folder
        self._scan_partition = None
        self._scan_folder = ''
        outcome, payload = self._scan_outcome or ('cancelled', None)
        self._scan_outcome = None
        self._update_actions()
        if self._close_pending:
            self._close_pending = False
            QTimer.singleShot(0, self.close)
            return
        if outcome == 'failed':
            QMessageBox.critical(
                self, self.tr('Add folder'),
                self.tr('The folder could not be scanned:\n%s') % payload)
            return
        if outcome == 'cancelled':
            self.statusBar().showMessage(
                self.tr('Operation cancelled'), 5000)
            return
        self._queue_folder_batch(partition, folder, *payload)

    def _queue_folder_batch(self, partition, folder, scan, valid, problems,
                            rejected):
        '''Show the scan warnings and queue the accepted images/archives.'''
        if scan.errors:
            QMessageBox.warning(
                self, self.tr('Add folder'),
                self.tr('Some folders could not be read:\n%s')
                % '\n'.join(scan.errors))
        if not scan.images and not scan.archives:
            QMessageBox.information(
                self, self.tr('Add folder'),
                self.tr('No ISO/WBFS/WDF image or RAR/7z archive was found '
                        'in %s.') % folder)
            return
        if not valid and not scan.archives:
            QMessageBox.warning(
                self, self.tr('Add folder'),
                self.tr('No game can be added from %s:\n%s')
                % (folder, '\n'.join(problems)
                   or self.tr('No supported image was found.')))
            return

        tasks = [
            (self._add_task(partition.device, path), os.path.basename(path))
            for path in valid
        ]
        tasks.extend(
            (repository.rar_add_task(partition.device, path,
                                     priority=Priority.HIGH),
             os.path.basename(path))
            for path in scan.archives)
        duplicates = sum(1 for _name, _motivo, copia in rejected if copia)
        preset = {
            'skipped': duplicates,
            'duplicates': duplicates,
            'invalid': len(rejected) - duplicates,
            'failures': ['%s: %s' % (name, reason)
                         for name, reason, copia in rejected if not copia],
        }
        self.statusBar().showMessage(
            self.tr('Scanned %d image(s) and %d archive(s)')
            % (len(scan.images), len(scan.archives)), 5000)
        self._start_batch(
            'add_folder', tasks, self.tr('Adding folder…'),
            collect=self._collect_directory_task, preset=preset)

    def _prompt_extract_options(self, title):
        '''Ask for the target folder and format shared by one/many extracts.

        Returns ``(folder, format, wbfs_format)`` or ``None`` when the user
        cancels or another write is already running.
        '''
        start_dir = repository.get_preference(EXTRACT_DIR_PREF, os.getcwd())
        destination = QFileDialog.getExistingDirectory(self, title, start_dir)
        if not destination:
            return None

        labels = [self.tr('ISO image'), self.tr('WBFS image'),
                  self.tr('WDF image')]
        label, accepted = QInputDialog.getItem(
            self, title, self.tr('Output format'), labels, 0, False)
        if not accepted or not label:
            return None
        format = EXTRACT_FORMATS[labels.index(label)]

        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return None

        destination = os.path.abspath(destination)
        output_format = repository.get_preference(
            WBFS_OUTPUT_PREF, repository.DEFAULT_WBFS_OUTPUT)
        return destination, format, output_format

    def extract_game(self):
        '''Extract the selection through the task queue.

        One game keeps the single-file flow; several games share one target
        directory and one output format and run sequentially in the queue.
        '''
        games = self._selected_games()
        if not games:
            return
        if len(games) > 1:
            self._extract_games_batch(games)
            return
        game = games[0]

        options = self._prompt_extract_options(self.tr('Extract game'))
        if options is None:
            return
        destination, format, output_format = options

        target = repository.extract_target(
            game, destination, format, wbfs_format=output_format)
        if target.existing:
            answer = QMessageBox.question(
                self, self.tr('Extract game'),
                self.tr('%s already exists. Overwrite it?') % target.path,
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
            target = repository.extract_target(
                game, destination, format, wbfs_format=output_format,
                overwrite=True)
        if not target.ok:
            QMessageBox.critical(
                self, self.tr('Extract game'),
                self.tr('The game cannot be extracted to %s:\n%s')
                % (destination, target.message))
            return

        output = target.path
        if target.existing:
            try:
                os.remove(output)
            except OSError as error:
                QMessageBox.critical(
                    self, self.tr('Extract game'), str(error))
                return

        repository.set_preference(EXTRACT_DIR_PREF, destination, 'string')
        task = self._extract_task(
            game, format, destination, output_format)

        def _verify(_task):
            if format == 'wbfs':
                # The tool names the file after the on-disc title, which may
                # differ from the stored one; the exit code is authoritative.
                return None
            if not os.path.exists(output):
                return self.tr('%s was not created') % output
            return None

        if self._start_batch(
                'extract', [(task, game.title or game.idgame)],
                self.tr('Extracting game…'), verify=_verify) \
                and self._batch is not None:
            self._batch['output'] = output

    def _extract_games_batch(self, games):
        '''Extract several games into one directory, sequentially.

        Targets are validated up front with `repository.extract_target()` so
        unwritable folders, missing titles or the FAT 4 GiB limit are reported
        before the queue starts.  Existing files are confirmed once, then every
        accepted game becomes one task; the queue serialises them and the
        progress dialog reports the current position over the total.
        '''
        options = self._prompt_extract_options(self.tr('Extract games'))
        if options is None:
            return
        destination, format, output_format = options

        prepared = []
        existing = []
        problems = []
        for game in games:
            game_label = game.title or game.idgame
            target = repository.extract_target(
                game, destination, format, wbfs_format=output_format)
            if target.existing:
                # The probe flags existing files when overwrite is false; ask
                # once for the whole batch and validate the remaining limits.
                target = repository.extract_target(
                    game, destination, format, wbfs_format=output_format,
                    overwrite=True)
                if target.ok:
                    existing.append(target.path)
            if not target.ok:
                problems.append('%s: %s' % (
                    game_label, target.message.replace('\n', ' ')))
                continue
            prepared.append((game, game_label, target.path))

        if problems:
            QMessageBox.warning(
                self, self.tr('Extract games'),
                self.tr('Some games were skipped:\n%s')
                % '\n'.join(problems))
        if not prepared:
            return

        if existing:
            answer = QMessageBox.question(
                self, self.tr('Extract games'),
                self.tr('%d files already exist. Overwrite them?')
                % len(existing),
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
            for path in existing:
                try:
                    os.remove(path)
                except OSError as error:
                    QMessageBox.critical(
                        self, self.tr('Extract games'), str(error))
                    return

        repository.set_preference(EXTRACT_DIR_PREF, destination, 'string')
        outputs = {}
        tasks = []
        for game, game_label, output in prepared:
            task = self._extract_task(
                game, format, destination, output_format)
            outputs[task.id] = output
            tasks.append((task, game_label))

        def _verify(task):
            if format == 'wbfs':
                # The on-disc title may differ from the stored one; the exit
                # code of the helper is authoritative.
                return None
            output = outputs.get(task.id)
            if output and not os.path.exists(output):
                return self.tr('%s was not created') % output
            return None

        self._start_batch(
            'extract', tasks, self.tr('Extracting games…'), verify=_verify,
            selection=(
                'games',
                tuple((game.device, game.idgame) for game in games)))

    # ------------------------------------------------------- clone / convert

    def _choose_clone_target(self, title, source):
        '''Ask for one of the other WBFS partitions, or return ``''``.'''
        candidates = self._clone_targets(source)
        if not candidates:
            QMessageBox.information(
                self, title,
                self.tr('No other WBFS partition is available as the clone '
                        'target.'))
            return ''

        labels = ['%s · %s (%.1f GB free)'
                  % (partition.device, partition.title, partition.free_gb)
                  for partition in candidates]
        label, accepted = QInputDialog.getItem(
            self, title, self.tr('Target partition'), labels, 0, False)
        if not accepted or not label:
            return ''
        return candidates[labels.index(label)].device

    def clone_game(self):
        '''Clone the selected game 1:1 into another WBFS partition.

        `repository.clone_target()` validates the pair before the confirmation
        (WBFS source and target, a different partition, no duplicate IDGAME,
        enough free space), so the wrapper only runs once every blocking
        problem has been reported.  The target library is reloaded afterwards.
        '''
        game = self._selected_game()
        if game is None:
            return
        if self._write_busy():
            self.statusBar().showMessage(
                self.tr('Wait for the current operation to finish'), 3000)
            return
        try:
            require_tool(Toolchain.from_config().wwt, tool='wwt')
        except ToolUnavailable as error:
            QMessageBox.critical(self, self.tr('Clone game'), str(error))
            return
        source = self._partition_for(game.device)
        destination = self._choose_clone_target(
            self.tr('Clone game'), source)
        if not destination:
            return

        target = repository.clone_target(game, destination)
        if not target.ok:
            QMessageBox.critical(
                self, self.tr('Clone game'),
                self.tr('The game cannot be cloned to %s:\n%s')
                % (destination, target.message))
            return

        if target.required_bytes <= 0:
            question = self.tr('Clone “%s” from %s to %s?') % (
                game.title or game.idgame, target.source, target.target)
        elif target.free_bytes >= 0:
            question = self.tr(
                'Clone “%s” from %s to %s?\n\n%.2f GiB will be copied and '
                '%.2f GiB is free on the target.') % (
                    game.title or game.idgame, target.source,
                    target.target, target.required_bytes / 1024 ** 3,
                    target.free_bytes / 1024 ** 3)
        else:
            question = self.tr(
                'Clone “%s” from %s to %s?\n\n%.2f GiB will be copied; the '
                'free space of the target is unknown.') % (
                    game.title or game.idgame, target.source,
                    target.target, target.required_bytes / 1024 ** 3)
        if target.warnings:
            question += '\n\n' + '\n'.join(target.warnings)
        if QMessageBox.question(
                self, self.tr('Clone game'), question,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return

        self._start_write(
            repository.clone_game, game, destination,
            on_success=self._clone_succeeded,
            busy=self.tr('Cloning %s…') % (game.title or game.idgame),
            progress=True)

    def _clone_succeeded(self, result):
        '''Announce the clone and refresh the target partition.'''
        destination = result.refresh_device or result.target_device
        self.statusBar().showMessage(
            self.tr('%s was cloned to %s')
            % (result.game.title or result.game.idgame, destination), 8000)
        # Move the sidebar to the target before syncing, so the reloaded list
        # shows the clone instead of the source partition.
        self._remembered_device = destination
        self.sidebar_list.setCurrentRow(-1)
        self._refresh_after_write(
            ('game', result.target_device, result.game.idgame))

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
        source = self._current_partition()
        if source is None or source.kind != 'wbfs' or source.library_path:
            QMessageBox.information(
                self, self.tr('Clone all games'),
                self.tr('Select a WBFS partition first.'))
            return
        try:
            require_tool(Toolchain.from_config().wwt, tool='wwt')
        except ToolUnavailable as error:
            QMessageBox.critical(
                self, self.tr('Clone all games'), str(error))
            return

        destination = self._choose_clone_target(
            self.tr('Clone all games'), source)
        if not destination:
            return

        plan = repository.clone_all_target(source.device, destination)
        if not plan.ok:
            QMessageBox.critical(
                self, self.tr('Clone all games'),
                self.tr('The games cannot be cloned to %s:\n%s')
                % (destination, plan.message))
            return
        if plan.total_games == 0:
            QMessageBox.information(
                self, self.tr('Clone all games'),
                '\n'.join(plan.warnings)
                or self.tr('The source partition %s has no games to clone.')
                % source.device)
            return

        if plan.to_clone:
            question = self.tr(
                'Clone %d game(s) from %s to %s?\n\n%.2f GiB will be copied '
                'and %.2f GiB is free on the target.') % (
                    len(plan.to_clone), plan.source, plan.target,
                    plan.required_bytes / 1024 ** 3,
                    max(plan.free_bytes, 0) / 1024 ** 3)
        else:
            question = self.tr(
                'Every game of %s is already in %s. Switch to the target '
                'partition?') % (plan.source, plan.target)
        if plan.skip_idgames:
            question += '\n\n' + self.tr(
                '%d game(s) already in the target will be skipped.') \
                % len(plan.skip_idgames)
        if plan.warnings:
            question += '\n\n' + '\n'.join(plan.warnings)
        if QMessageBox.question(
                self, self.tr('Clone all games'), question,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return

        task = repository.clone_all_task(source.device, destination)
        self._start_batch(
            'clone_all', [(task, destination)],
            self.tr('Cloning all games…'),
            collect=self._collect_clone_all, switch_to=destination)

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
        start_dir = repository.get_preference(CONVERT_DIR_PREF, os.getcwd())
        source, _ = QFileDialog.getOpenFileName(
            self, self.tr('Convert image'), start_dir,
            self.tr('Wii images (*.iso *.wbfs *.wdf)'))
        if not source:
            return
        source = os.path.abspath(source)
        source_format = repository.detect_format(source)
        formats = CONVERT_FORMATS.get(source_format, ())
        if not formats:
            QMessageBox.critical(
                self, self.tr('Convert image'),
                self.tr('Unsupported image format: %s') % source)
            return

        labels = [self.tr(FORMAT_LABELS[format]) for format in formats]
        label, accepted = QInputDialog.getItem(
            self, self.tr('Convert image'), self.tr('Output format'),
            labels, 0, False)
        if not accepted or not label:
            return
        format = formats[labels.index(label)]

        directory = QFileDialog.getExistingDirectory(
            self, self.tr('Convert image'), os.path.dirname(source))
        if not directory:
            return
        directory = os.path.abspath(directory)

        target = repository.convert_target(source, format, directory)
        if target.existing and target.ok:
            if QMessageBox.question(
                    self, self.tr('Convert image'),
                    self.tr('%s already exists. Overwrite it?') % target.path,
                    QMessageBox.StandardButton.Yes
                    | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) \
                    != QMessageBox.StandardButton.Yes:
                return
            target = repository.convert_target(
                source, format, directory, overwrite=True)
        if not target.ok:
            QMessageBox.critical(
                self, self.tr('Convert image'),
                self.tr('The image cannot be converted to %s:\n%s')
                % (directory, target.message))
            return

        repository.set_preference(CONVERT_DIR_PREF, directory, 'string')
        self._start_write(
            repository.convert_image, target.origin, format, directory,
            target.overwrite,
            on_success=self._conversion_succeeded,
            busy=self.tr('Converting %s…') % os.path.basename(source),
            progress=True)

    def _conversion_succeeded(self, result):
        '''Show the path the helper actually wrote.'''
        self.statusBar().showMessage(
            self.tr('Conversion finished: %s') % result.path, 10000)
        QMessageBox.information(
            self, self.tr('Conversion finished'),
            self.tr('The image was written to:\n%s') % result.path)

    def rename_game(self):
        '''Edit the title and/or IDGAME of the selected game.'''
        game = self._selected_game()
        if game is None:
            return
        dialog = RenameDialog(game, self)
        if not dialog.exec():
            return
        title, new_id = dialog.values()
        if title == game.title and new_id == game.idgame:
            self.statusBar().showMessage(self.tr('Nothing to rename'), 3000)
            return
        self._start_write(
            _apply_rename, game, title, new_id,
            on_success=lambda _resultado: self._refresh_after_write(
                ('game', game.device, new_id)),
            busy=self.tr('Renaming %s…') % (game.title or game.idgame))

    def delete_game(self):
        '''Delete the selection: one confirmation for the whole batch.'''
        games = self._selected_games()
        if not games:
            return
        if len(games) > 1:
            self._delete_games_batch(games)
            return
        game = games[0]
        question = self.tr(
            'Delete “%s” from %s?\n\nThe game is removed from the '
            'partition and from the library.') % (
                game.title or game.idgame, game.device)
        if QMessageBox.question(
                self, self.tr('Delete game'), question,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        row = self._selected_row()
        self._start_write(
            repository.delete_game, game,
            on_success=lambda _resultado: self._refresh_after_write(
                ('row', row)),
            busy=self.tr('Deleting %s…') % (game.title or game.idgame))

    def _delete_games_batch(self, games):
        '''Delete several games after one confirmation.

        The games are queued as individual DELETE tasks, so the existing task
        queue serialises them and holds the partition write lock; after the
        batch the library is reloaded and the first original row is restored.
        '''
        rows = self._selected_rows()
        row = rows[0] if rows else 0

        names = '\n'.join(
            '• %s — %s' % (game.title or game.idgame, game.device)
            for game in games[:5])
        if len(games) > 5:
            names += '\n' + self.tr('… and %d more') % (len(games) - 5)
        question = self.tr('Delete %d games from their partitions?') \
            % len(games)
        if names:
            question += '\n\n' + names
        question += '\n\n' + self.tr(
            'The games are removed from the partitions and from the library.')

        if QMessageBox.question(
                self, self.tr('Delete games'), question,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return

        tasks = [
            (self._delete_task(game), game.title or game.idgame)
            for game in games
        ]
        self._start_batch(
            'delete', tasks, self.tr('Deleting games…'),
            selection=('row', row))

    def format_partition(self):
        '''Format the selected FAT32 partition after two confirmations.'''
        partition = self._current_partition()
        if partition is None or partition.kind != 'fat32' \
                or self._fat32_state(partition) == 'unmounted':
            return
        notice = self.tr(
            'Format %s as WBFS?\n\nThis erases the whole partition and every '
            'file on it, including games that are not in the library. This '
            'cannot be undone.') % partition.device
        if QMessageBox.warning(
                self, self.tr('Format as WBFS'), notice,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        confirm = self.tr('This cannot be undone. Format %s now?') \
            % partition.device
        if QMessageBox.warning(
                self, self.tr('Confirm format'), confirm,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) \
                != QMessageBox.StandardButton.Yes:
            return
        self._start_write(
            repository.format_partition, partition,
            on_success=lambda result: self._format_succeeded(
                partition.device, result),
            busy=self.tr('Formatting %s…') % partition.device)

    def _format_succeeded(self, device, result):
        '''Move the sidebar to the device that just became a WBFS partition.'''
        current = getattr(result, 'device', '')
        if isinstance(current, str) and current:
            device = current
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
        dialog = wiitdb_ui.WiiTdbFilterDialog(primary, secondary, self)
        accepted = dialog.exec()
        filters = dialog.filters() if accepted else None
        dialog.deleteLater()
        return filters

    def update_wiitdb_from_gametdb(self):
        '''Download the catalogue from the URL stored in Settings.'''
        if not self._wiitdb_ready():
            return False
        url, primary, secondary, proxy = self._wiitdb_settings()
        filters = self._wiitdb_filters(primary, secondary)
        if filters is None:
            return False
        languages, regions = filters
        return self._start_wiitdb_job(
            wiitdb_ui.UPDATE, title=self.tr('Updating WIITDB…'), url=url,
            languages=languages, regions=regions,
            primary_language=primary or None, proxy=proxy)

    def import_wiitdb_file(self):
        '''Import a local ``wiitdb.zip``/``wiitdb.xml`` chosen by the user.'''
        if not self._wiitdb_ready():
            return False
        path, _filter = QFileDialog.getOpenFileName(
            self, self.tr('Import WIITDB'), os.path.expanduser('~'),
            self.tr('WIITDB archives (*.zip *.xml);;All files (*)'))
        if not path:
            return False
        _url, primary, secondary, _proxy = self._wiitdb_settings()
        filters = self._wiitdb_filters(primary, secondary)
        if filters is None:
            return False
        languages, regions = filters
        return self._start_wiitdb_job(
            wiitdb_ui.IMPORT, title=self.tr('Importing WIITDB…'),
            source=path, languages=languages, regions=regions,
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

    def _show_wiitdb_progress(self, title):
        (self._wiitdb_progress,
         self._wiitdb_cancel_button) = self._new_progress_dialog(
            title, self._cancel_wiitdb, True)

    def _cancel_wiitdb(self):
        self._cancel_progress(
            self._wiitdb_cancel, self._wiitdb_progress,
            self._wiitdb_cancel_button)

    def _close_wiitdb_progress(self):
        dialog = self._wiitdb_progress
        self._wiitdb_progress = None
        self._wiitdb_cancel_button = None
        self._wiitdb_label = ''
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()

    def _on_wiitdb_progress(self, stage, current, total):
        '''Show the stage label and, when available, a bounded progress bar.'''
        dialog = self._wiitdb_progress
        if dialog is None:
            return
        dialog.setLabelText(
            wiitdb_ui.progress_text(stage, current, total))
        if self._wiitdb_progress is not dialog:
            return
        if stage in ('download', 'extract') and total > 0:
            if dialog.maximum() != 100:
                dialog.setRange(0, 100)
            if self._wiitdb_progress is not dialog:
                return
            dialog.setValue(int(current * 100 / total))
        elif stage == 'import' and total > 0:
            if dialog.maximum() != total:
                dialog.setRange(0, total)
            if self._wiitdb_progress is not dialog:
                return
            dialog.setValue(current)
        else:
            dialog.setRange(0, 0)

    def _on_wiitdb_succeeded(self, result):
        self._wiitdb_ok = True
        self._wiitdb_result = result

    def _on_wiitdb_failed(self, message):
        self._wiitdb_ok = False
        self._wiitdb_error = message

    def _on_wiitdb_cancelled(self):
        self._wiitdb_ok = False
        self._wiitdb_cancelled = True

    def _on_wiitdb_thread_finished(self):
        thread = self._wiitdb_thread
        self._wiitdb_thread = None
        self._wiitdb_worker = None
        self._wiitdb_cancel = None
        self._close_wiitdb_progress()
        if thread is not None:
            thread.deleteLater()

        mode = self._wiitdb_mode
        succeeded = self._wiitdb_ok
        result = self._wiitdb_result
        cancelled = self._wiitdb_cancelled
        message = self._wiitdb_error
        self._wiitdb_ok = None
        self._wiitdb_result = None
        self._wiitdb_cancelled = False
        self._wiitdb_error = ''
        self._update_actions()

        if self._close_pending:
            self._close_pending = False
            QTimer.singleShot(0, self.close)
            return
        if cancelled:
            self.statusBar().showMessage(
                self.tr('WIITDB update cancelled')
                if mode == wiitdb_ui.UPDATE
                else self.tr('WIITDB import cancelled'), 5000)
            return
        if succeeded:
            self._refresh_detail_metadata()
            title = (self.tr('WIITDB updated')
                      if mode == wiitdb_ui.UPDATE
                      else self.tr('WIITDB imported'))
            QMessageBox.information(
                self, title, wiitdb_ui.stats_text(result))
            return
        QMessageBox.critical(
            self,
            self.tr('WIITDB update failed') if mode == wiitdb_ui.UPDATE
            else self.tr('WIITDB import failed'),
            message or self.tr('Unknown error'))

    def _refresh_detail_metadata(self):
        '''Reload the details panel so imported metadata appears at once.'''
        games = self._selected_games()
        if len(games) == 1:
            self._show_game(games[0])

    # ----------------------------------------------------- write thread glue

    def _start_write(self, function, *args, on_success=None, busy='',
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
            function, *args, cancel_event=self._write_cancel,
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

    def _new_progress_dialog(self, title, cancel_slot, with_cancel_button=False):
        '''Create, wire and show a modal progress dialog.

        Returns ``(dialog, cancel_button)``; the button is ``None`` unless
        *with_cancel_button* is set, in which case it is also the dialog's
        cancel button.
        '''
        dialog = QProgressDialog(self)
        dialog.setLabelText(title)
        dialog.setRange(0, 0)
        dialog.setWindowTitle(self.tr('Wiithon-NG'))
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        button = None
        if with_cancel_button:
            button = QPushButton(self.tr('Cancel'), dialog)
            dialog.setCancelButton(button)
        dialog.canceled.connect(cancel_slot)
        dialog.show()
        return dialog, button

    def _cancel_progress(self, event, dialog, button):
        '''Set the cancel event and disable the button, once.'''
        if event is None or event.is_set():
            return
        event.set()
        if dialog is not None:
            dialog.setLabelText(self.tr('Cancelling…'))
        if button is not None:
            button.setEnabled(False)

    def _show_write_progress(self, title):
        '''Cancelable progress dialog for one write helper.

        It starts indeterminate; `_on_write_progress` turns it into a
        percentage bar once the helper prints one.
        '''
        (self._write_progress,
         self._write_cancel_button) = self._new_progress_dialog(
            title, self._cancel_write, True)

    def _cancel_write(self):
        '''Ask the running helper to stop; the worker reports back later.'''
        self._cancel_progress(
            self._write_cancel, self._write_progress,
            self._write_cancel_button)

    def _close_write_progress(self):
        dialog = self._write_progress
        self._write_progress = None
        self._write_cancel_button = None
        self._write_label = ''
        if dialog is not None:
            dialog.close()
            dialog.deleteLater()

    def _on_write_progress(self, progress):
        '''Switch the write dialog to the percentage printed by the helper.

        ``QProgressDialog.setValue`` pumps the event loop, so the dialog may be
        gone by the time it returns; re-check after every Qt call.
        '''
        dialog = self._write_progress
        if dialog is None or (self._write_cancel is not None
                               and self._write_cancel.is_set()):
            return
        if dialog.maximum() == 0:
            dialog.setRange(0, 100)
        dialog.setValue(int(progress.percent))
        if self._write_progress is not dialog:
            return
        label = self._write_label
        if label:
            dialog.setLabelText(
                self.tr('%s (%d%%)') % (label, int(progress.percent)))

    def _on_write_succeeded(self, result):
        self._write_ok = True
        self._write_result = result

    def _on_write_failed(self, message):
        self._write_ok = False
        self._write_error = message

    def _on_write_cancelled(self):
        self._write_ok = False
        self._write_cancelled = True

    def _on_write_thread_finished(self):
        thread = self._write_thread
        self._write_thread = None
        self._write_worker = None
        self._write_cancel = None
        self._close_write_progress()
        if thread is not None:
            thread.deleteLater()
        after = self._write_after
        self._write_after = None
        selection = self._write_selection
        self._write_selection = None
        succeeded = self._write_ok
        cancelled = self._write_cancelled
        message = self._write_error
        self._write_ok = None
        self._write_cancelled = False
        self._write_error = ''
        self._update_actions()

        if self._close_pending:
            self._close_pending = False
            QTimer.singleShot(0, self.close)
            return
        if cancelled:
            # Not a failure: the user asked to stop. The helper may have
            # touched the partition before stopping, so reload the library;
            # ``sync_library`` also re-detects the partition type, which
            # matters when a format was cancelled.
            self.statusBar().showMessage(self.tr('Operation cancelled'), 5000)
            self._refresh_after_write(selection)
            return
        if succeeded:
            if after is not None:
                after(self._write_result)
        else:
            QMessageBox.critical(
                self, self.tr('Operation failed'),
                message or self.tr('Unknown error'))

    # ------------------------------------------------------------ task queue

    def _collect_archive(self, task, batch):
        '''Replace one-task-one-success counting with an archive result.

        `repository.add_archive()` reports every image it added, skipped
        (already stored) or failed, and a cancelled unpack keeps the images
        added before the stop, so the task status alone cannot describe the
        batch.  Returns True when the result was consumed.
        '''
        result = getattr(task, 'result', None)
        if not isinstance(result, repository.ArchiveAddResult):
            return False
        batch['added'] += len(result.added)
        batch['skipped'] += len(result.skipped)
        batch['duplicates'] = batch.get('duplicates', 0) + len(result.skipped)
        name = os.path.basename(result.archive)
        batch['failures'].extend(
            '%s: %s' % (name, error) for error in result.errors)
        if result.cancelled:
            batch['cancelled'] += 1
        return True

    def _collect_directory_task(self, task, batch):
        '''Count one folder job: an archive result or a single added image.'''
        if task.kind is JobKind.RAR_ADD:
            return self._collect_archive(task, batch)
        return False

    def _collect_clone_all(self, task, batch):
        '''Read the clone-all result so the summary shows per-game counts.'''
        result = getattr(task, 'result', None)
        if not isinstance(result, repository.CloneAllResult):
            return False
        batch['added'] += len(result.cloned)
        batch['skipped'] += len(result.skipped)
        batch['duplicates'] = batch.get('duplicates', 0) + len(result.skipped)
        for idgame, detail in result.failures:
            if detail == 'cancelled':
                continue
            batch['failures'].append('%s: %s' % (idgame, detail))
        if result.cancelled:
            batch['cancelled'] += 1
        return True

    def _start_batch(self, kind, tasks, title, verify=None, selection=None,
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
        remembered = self._pending_selection
        self._batch = {
            'kind': kind,
            'tasks': {task.id: (task, label)
                      for task, label in tasks},
            'order': {task.id: index + 1
                      for index, (task, _label) in enumerate(tasks)},
            'total': len(tasks),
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
            'selection': remembered if selection is None else selection,
        }
        if preset:
            for key, value in preset.items():
                if key == 'failures':
                    self._batch['failures'].extend(value)
                elif key in self._batch:
                    self._batch[key] = value
        self._pending_selection = None
        self._show_progress(title)
        self._update_actions()
        for task, _label in tasks:
            self.tasks.submit(task)
        return True

    def _show_progress(self, title):
        self._progress, _ = self._new_progress_dialog(
            title, self._cancel_batch, True)

    def _on_task_started(self, task):
        batch = self._batch
        entry = batch['tasks'].get(task.id) if batch is not None else None
        dialog = self._progress
        if entry is None or dialog is None:
            return
        position = batch.get('order', {}).get(task.id, batch['done'] + 1)
        if batch['kind'] == 'add':
            dialog.setLabelText(self.tr('Adding %s…') % entry[1])
        elif batch['kind'] == 'add_archive':
            dialog.setLabelText(
                self.tr('Unpacking %s… (%d/%d)')
                % (entry[1], position, batch['total']))
        elif batch['kind'] in ('add_folder', 'add_drop'):
            template = (self.tr('Unpacking %s… (%d/%d)')
                         if task.kind is JobKind.RAR_ADD
                         else self.tr('Adding %s… (%d/%d)'))
            dialog.setLabelText(
                template % (entry[1], position, batch['total']))
        elif batch['kind'] == 'clone_all':
            dialog.setLabelText(self.tr('Cloning all games…'))
        elif batch['kind'] == 'cover':
            dialog.setLabelText(
                self.tr('Downloading %s… (%d/%d)')
                % (entry[1], position, batch['total']))
        elif batch.get('grouped'):
            template = (self.tr('Extracting %s… (%d/%d)')
                         if batch['kind'] == 'extract'
                         else self.tr('Deleting %s… (%d/%d)'))
            dialog.setLabelText(
                template % (entry[1], position, batch['total']))
        else:
            dialog.setLabelText(
                self.tr('Extracting %s…') % entry[1])

    def _on_task_progress(self, task, progress):
        # ``QProgressDialog.setValue`` pumps the event loop, so a FINISHED
        # event may arrive re-entrantly and close/clear the batch: always use
        # local references and re-check the state after every Qt call.
        batch = self._batch
        entry = batch['tasks'].get(task.id) if batch is not None else None
        dialog = self._progress
        if entry is None or dialog is None:
            return
        batch['percent'] = progress.percent
        position = batch.get('order', {}).get(task.id, batch['done'] + 1)
        if batch['kind'] == 'clone_all':
            # Clone-all reports one step per game: index/total plus the helper
            # percentage of the current copy, so the bar spans the whole batch.
            total = max(int(getattr(progress, 'total', 0) or 0), 1)
            index = max(int(getattr(progress, 'index', 0) or 0), 1)
            if dialog.maximum() != total * 100:
                dialog.setRange(0, total * 100)
                if self._batch is not batch:
                    return
            value = min(total * 100, (index - 1) * 100
                        + int(progress.percent))
            dialog.setValue(value)
            if self._batch is not batch or self._progress is not dialog:
                return
            etapa = getattr(progress, 'stage', 'clone')
            idgame = getattr(progress, 'idgame', '') or entry[1]
            if etapa == 'skipped':
                dialog.setLabelText(
                    self.tr('Skipped %s (%d/%d)')
                    % (idgame, index, total))
            elif etapa == 'failed':
                dialog.setLabelText(
                    self.tr('Failed %s (%d/%d)')
                    % (idgame, index, total))
            else:
                dialog.setLabelText(
                    self.tr('Cloning %s… (%d/%d · %d%%)')
                    % (idgame, index, total, int(progress.percent)))
            return
        if dialog.maximum() == 0:
            dialog.setRange(0, batch['total'] * 100)
            if self._batch is not batch:
                return
        dialog.setValue(int(batch['done'] * 100 + progress.percent))
        if self._batch is not batch or self._progress is not dialog:
            return
        if batch['kind'] in ('add_archive', 'add_folder', 'add_drop'):
            text = progress.message or entry[1]
            dialog.setLabelText(
                self.tr('%s (%d/%d · %d%%)')
                % (text, position, batch['total'], int(progress.percent)))
        elif batch.get('grouped'):
            dialog.setLabelText(
                self.tr('%s (%d/%d · %d%%)')
                % (entry[1], position, batch['total'],
                   int(progress.percent)))
        else:
            dialog.setLabelText(
                self.tr('%s (%d%%)') % (entry[1], int(progress.percent)))

    def _complete_batch_task(self, task):
        batch = self._batch
        entry = batch['tasks'].get(task.id) if batch is not None else None
        if entry is None:
            return
        label = entry[1]
        batch['done'] += 1
        handled = False
        collect = batch.get('collect')
        if collect is not None:
            handled = bool(collect(task, batch))
        if not handled:
            if task.status is TaskStatus.DONE:
                error = None
                if batch['verify'] is not None:
                    error = batch['verify'](task)
                if error:
                    batch['failures'].append('%s: %s' % (label, error))
                else:
                    batch['added'] += 1
            elif task.status is TaskStatus.CANCELLED:
                batch['cancelled'] += 1
            else:
                batch['failures'].append(
                    '%s: %s' % (label,
                                task.error or self.tr('Unknown error')))
        dialog = self._progress
        if dialog is not None:
            if dialog.maximum() == 0:
                dialog.setRange(0, batch['total'] * 100)
            dialog.setValue(batch['done'] * 100)
            if self._batch is not batch:
                return
        if batch['done'] >= batch['total']:
            self._finish_batch(batch)

    def _batch_summary(self, batch):
        '''Title and text of the final dialog for archive/clone-all batches.'''
        kind = batch.get('kind')
        added = batch.get('added', 0)
        skipped = batch.get('skipped', 0)
        failed = len(batch.get('failures', ()))
        if kind == 'clone_all':
            title = self.tr('Clone all games')
            summary = self.tr(
                'Clone all: %d succeeded, %d skipped, %d failed') % (
                    added, skipped, failed)
        elif kind == 'add_folder':
            title = self.tr('Add folder')
            summary = self.tr(
                'Folder add: %d added, %d skipped, %d failed') % (
                    added, skipped, failed)
        elif kind == 'add_drop':
            title = self.tr('Add dropped items')
            summary = self.tr(
                'Dropped add: %d added, %d skipped, %d failed') % (
                    added, skipped, failed)
        else:
            title = self.tr('Add archive')
            summary = self.tr(
                'Archive add: %d added, %d skipped, %d failed') % (
                    added, skipped, failed)

        if batch.get('duplicates'):
            summary += '\n' + self.tr('Duplicates: %d') % batch['duplicates']
        if batch.get('invalid'):
            summary += '\n' + self.tr('Invalid or missing images: %d') \
                % batch['invalid']
        if batch.get('cancelled'):
            summary += '\n' + self.tr('Cancelled before finishing.')
        failures = batch.get('failures') or ()
        if failures:
            summary += '\n\n' + '\n'.join(failures[:8])
            if len(failures) > 8:
                summary += '\n' + self.tr('… and %d more') % (len(failures) - 8)
        return title, summary, failed

    def _finish_batch(self, batch):
        if self._batch is not batch:
            return
        self._batch = None
        if self._progress is not None:
            self._progress.close()
            self._progress.deleteLater()
            self._progress = None
        self._update_actions()
        self._report_batch_result(batch)

        if self._close_pending:
            self._close_pending = False
            QTimer.singleShot(0, self.close)
            return
        targets = batch.get('switch_to')
        if targets:
            # Clone all: show the target partition so its new games are
            # visible instead of leaving the sidebar on the source.
            self._remembered_device = targets
            self.sidebar_list.setCurrentRow(-1)
        if batch['kind'] == 'cover':
            self._refresh_cover_ui(request=False)
        elif targets or batch['added'] or batch['cancelled']:
            self._refresh_after_write(
                ('row', -1) if targets else batch['selection'])

    def _report_batch_result(self, batch):
        '''Show the batch dialogs and the matching status-bar message.'''
        summary_kinds = ('add_archive', 'add_folder', 'add_drop', 'clone_all')
        if batch.get('kind') in summary_kinds:
            title, summary, failures = self._batch_summary(batch)
            if not self._close_pending:
                if failures:
                    QMessageBox.warning(self, title, summary)
                else:
                    QMessageBox.information(self, title, summary)
            self.statusBar().showMessage(
                summary.split('\n', 1)[0], 8000)
        elif batch['failures'] and not self._close_pending:
            detail = '\n'.join(batch['failures'][:5])
            if len(batch['failures']) > 5:
                detail += '\n' + self.tr('… and %d more') \
                    % (len(batch['failures']) - 5)
            QMessageBox.critical(
                self, self.tr('Operation failed'), detail)

        if batch.get('kind') not in summary_kinds:
            if batch['kind'] == 'add':
                if batch['added'] == 1:
                    self.statusBar().showMessage(
                        self.tr('Added %d game') % batch['added'], 5000)
                elif batch['added'] > 1:
                    self.statusBar().showMessage(
                        self.tr('Added %d games') % batch['added'], 5000)
                elif batch['cancelled']:
                    self.statusBar().showMessage(
                        self.tr('Operation cancelled'), 5000)
            elif batch.get('grouped'):
                if batch['kind'] == 'cover':
                    summary = self.tr(
                        'Batch covers: %d succeeded, %d failed, %d cancelled')
                elif batch['kind'] == 'delete':
                    summary = self.tr(
                        'Batch delete: %d succeeded, %d failed, %d cancelled')
                else:
                    summary = self.tr(
                        'Batch extraction: %d succeeded, %d failed, %d cancelled')
                self.statusBar().showMessage(
                    summary % (batch['added'], len(batch['failures']),
                               batch['cancelled']), 8000)
            elif batch['added']:
                output = batch.get('output')
                if output:
                    self.statusBar().showMessage(
                        self.tr('Extraction finished: %s') % output, 5000)
                else:
                    self.statusBar().showMessage(
                        self.tr('Extraction finished'), 5000)
            elif batch['cancelled']:
                self.statusBar().showMessage(
                    self.tr('Operation cancelled'), 5000)

    def _cancel_batch(self):
        if self._batch is None or self._batch['cancelling']:
            return
        self._batch['cancelling'] = True
        if self._progress is not None:
            self._progress.setLabelText(self.tr('Cancelling…'))
        for task, _label in self._batch['tasks'].values():
            if not task.finish():
                self.tasks.cancel(task.id)

    # ------------------------------------------------------ column widths

    def _on_column_resized(self, *_):
        if not self._restoring_columns:
            self._columns_timer.start()

    def _save_column_widths(self):
        header = self.table.horizontalHeader()
        values = ','.join(
            str(header.sectionSize(column))
            for column in COLUMN_WIDTHS_COLUMNS)
        repository.set_preference(COLUMN_WIDTHS_PREF, values, 'string')

    def _restore_column_widths(self):
        raw = repository.get_preference(COLUMN_WIDTHS_PREF, '')
        parts = [part.strip() for part in raw.split(',') if part.strip()]
        if len(parts) != len(COLUMN_WIDTHS_COLUMNS):
            return
        try:
            widths = [int(part) for part in parts]
        except ValueError:
            return
        if any(width < 40 for width in widths):
            return
        self._restoring_columns = True
        for column, width in zip(COLUMN_WIDTHS_COLUMNS, widths):
            self.table.horizontalHeader().resizeSection(column, width)
        self._restoring_columns = False

    # -------------------------------------------------------------- misc slots

    def _show_settings(self):
        dialog = SettingsDialog(self)
        if not dialog.exec():
            return
        if dialog.language_changed:
            QMessageBox.information(
                self, self.tr('Restart required'),
                self.tr('Language changes take effect after Wiithon-NG is '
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
            self.tr('About Wiithon-NG'),
            self.tr('<b>Wiithon-NG</b> %s %s<br><br>Wii backup manager rebuilt with PySide6.<br>Database: %s<br>Library folder: %s')
            % (config.VER, config.REV, config.URI_ENGINE.replace('sqlite:///', ''),
               config.DATA_DIR))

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

    def closeEvent(self, event):
        if self._columns_timer.isActive():
            self._columns_timer.stop()
            self._save_column_widths()
        if self._thread is not None and self._thread.isRunning():
            # Never destroy a running QThread: hide the window and close again
            # once the worker reports back.
            self._close_pending = True
            self.hide()
            event.ignore()
            return
        if self._scan_thread is not None:
            # The scan only reads the filesystem, but its QThread must not be
            # destroyed while running: cancel it and close once it reports.
            self._cancel_scan()
            self._close_pending = True
            self.hide()
            event.ignore()
            return
        if self._write_thread is not None or self._batch is not None:
            # Stop queued tasks / running helpers, then close once the worker
            # reports back: a hardware write cannot be torn down safely.
            self._cancel_batch()
            self._cancel_write()
            self._close_pending = True
            self.hide()
            event.ignore()
            return
        if self._wiitdb_thread is not None:
            # The catalogue import may already hold the database transaction;
            # let it cancel and report back before destroying the window.
            self._cancel_wiitdb()
            self._close_pending = True
            self.hide()
            event.ignore()
            return
        self._shutdown_tasks()
        super().closeEvent(event)
