#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Application-wide Qt style sheet and font setup.'''

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

STYLESHEET = '''
QMainWindow, QWidget#central { background: #f5f6fa; }

QMenuBar { background: #ffffff; border-bottom: 1px solid #e5e7f0; }
QMenuBar::item { padding: 6px 12px; background: transparent; }
QMenuBar::item:selected { background: #eef2ff; border-radius: 6px; }

QToolBar#mainToolbar {
    background: #ffffff;
    border-bottom: 1px solid #e5e7f0;
    spacing: 8px;
    padding: 8px 14px;
}
QToolBar#mainToolbar QToolButton {
    padding: 7px 14px;
    border: 1px solid transparent;
    border-radius: 8px;
    color: #374151;
}
QToolBar#mainToolbar QToolButton:hover { background: #f3f4f8; }
QToolBar#mainToolbar QToolButton:pressed { background: #e8eaf3; }
QToolBar#mainToolbar QToolButton:disabled { color: #b6bac7; }

QLineEdit#searchBox {
    background: #f7f8fb;
    border: 1px solid #dfe2ec;
    border-radius: 9px;
    padding: 7px 12px;
    selection-background-color: #c7d2fe;
}
QLineEdit#searchBox:focus { border: 1px solid #818cf8; background: #ffffff; }

QWidget#sidebar, QWidget#details {
    background: #ffffff;
}
QWidget#sidebar { border-right: 1px solid #e5e7f0; }
QWidget#details { border-left: 1px solid #e5e7f0; }

QLabel#sectionTitle {
    color: #9aa0b4;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
}

QLabel#brand {
    color: #1f2937;
    font-size: 15px;
    font-weight: 800;
    padding: 0 6px 0 2px;
}

QLabel#viewTitle { color: #1f2937; font-size: 15px; font-weight: 700; }
QLabel#viewCount { color: #9aa0b4; font-size: 12px; padding-top: 2px; }

QListWidget#sidebarList {
    background: transparent;
    border: none;
    outline: none;
}
QListWidget#sidebarList::item {
    padding: 9px 10px;
    border-radius: 8px;
    color: #374151;
    margin-bottom: 2px;
}
QListWidget#sidebarList::item:hover { background: #f4f5fa; }
QListWidget#sidebarList::item:selected {
    background: #eef2ff;
    color: #3730a3;
    font-weight: 600;
}

QLabel#sidebarHint { color: #9aa0b4; font-size: 12px; }

QTableView#gameTable {
    background: #ffffff;
    border: none;
    alternate-background-color: #fbfbfe;
    selection-background-color: #eef2ff;
    selection-color: #1e1b4b;
    outline: none;
}
QTableView#gameTable::item { padding: 6px 10px; border: none; }
QTableView#gameTable::item:selected { border: none; }

QHeaderView::section {
    background: #fafbfe;
    color: #6b7280;
    border: none;
    border-bottom: 1px solid #e5e7f0;
    padding: 9px 10px;
    font-weight: 600;
}

QLabel#emptyTitle { color: #1f2937; font-size: 19px; font-weight: 700; }
QLabel#emptySubtitle { color: #7b8194; font-size: 13px; }

QPushButton {
    background: #ffffff;
    border: 1px solid #dfe2ec;
    border-radius: 8px;
    padding: 7px 14px;
    color: #374151;
}
QPushButton:hover { background: #f5f6fa; }
QPushButton:disabled { color: #b6bac7; border-color: #eceef5; }

QPushButton#primary {
    background: #4f46e5;
    border: 1px solid #4f46e5;
    color: #ffffff;
    font-weight: 600;
    padding: 9px 20px;
}
QPushButton#primary:hover { background: #4338ca; border-color: #4338ca; }

QLabel#detailTitle { color: #111827; font-size: 19px; font-weight: 700; }
QLabel#chip {
    background: #eef2ff;
    color: #4338ca;
    border-radius: 6px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#metaName { color: #9aa0b4; font-size: 12px; }
QLabel#metaValue { color: #374151; font-size: 12px; }
QLabel#synopsis { color: #4b5563; font-size: 12px; }
QLabel#detailNotice {
    background: #fff7ed;
    border: 1px solid #fed7aa;
    border-radius: 8px;
    color: #9a3412;
    font-size: 12px;
    padding: 8px 10px;
}
QLabel#settingsHint { color: #9aa0b4; font-size: 11px; }
QLabel#artStatus { color: #9aa0b4; font-size: 11px; }
QLabel#cover {
    background: #f3f4f8;
    border: 1px solid #e5e7f0;
    border-radius: 10px;
    color: #b6bac7;
    font-size: 12px;
}

QFrame#hsep { background: #eceef5; max-height: 1px; border: none; }

QWidget#actionBar {
    background: #ffffff;
    border-top: 1px solid #eceef5;
}

QStatusBar {
    background: #ffffff;
    border-top: 1px solid #e5e7f0;
    color: #6b7280;
}
QStatusBar::item { border: none; }
QLabel#statusBadge { color: #6b7280; padding: 0 8px; }
'''


def apply_theme(app):
    app.setStyle('Fusion')
    fuente = QFont()
    fuente.setPointSize(10)
    app.setFont(fuente)
    app.setStyleSheet(STYLESHEET)
    return app
