#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Application-wide Qt style sheet, palette detection and font setup.

The window follows the desktop light/dark preference at run time.  Qt 6.5+
exposes ``QGuiApplication.styleHints().colorScheme()`` and the
``colorSchemeChanged`` signal; some Linux desktops (GNOME, XFCE, ...) keep
reporting ``Light`` even with a dark theme, so the palette brightness of
``Window`` against ``WindowText`` is kept as a fallback.  Built-in light and
dark style sheets are always applied, whether or not a desktop Qt platform
theme is configured.  Explicit desktop theme files/services (KDE
``kdeglobals``/D-Bus and GNOME D-Bus ``color-scheme``) are only used to
fine-tune colours such as the accent; they never gate custom styling.
'''

import os

from PySide6.QtCore import QSettings, QStandardPaths, Qt
from PySide6.QtGui import QColor, QFont, QPalette

LIGHT_STYLESHEET = '''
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

DARK_STYLESHEET = '''
QMainWindow, QWidget#central { background: #181a20; }

QMenuBar { background: #20222b; border-bottom: 1px solid #303341; }
QMenuBar::item { padding: 6px 12px; background: transparent; }
QMenuBar::item:selected { background: #2e3160; border-radius: 6px; }

QToolBar#mainToolbar {
    background: #20222b;
    border-bottom: 1px solid #303341;
    spacing: 8px;
    padding: 8px 14px;
}
QToolBar#mainToolbar QToolButton {
    padding: 7px 14px;
    border: 1px solid transparent;
    border-radius: 8px;
    color: #d1d5db;
}
QToolBar#mainToolbar QToolButton:hover { background: #2a2d38; }
QToolBar#mainToolbar QToolButton:pressed { background: #333745; }
QToolBar#mainToolbar QToolButton:disabled { color: #5b6070; }

QLineEdit#searchBox {
    background: #1f212a;
    border: 1px solid #353848;
    border-radius: 9px;
    padding: 7px 12px;
    color: #e5e7eb;
    selection-background-color: #4f46e5;
}
QLineEdit#searchBox:focus { border: 1px solid #818cf8; background: #242732; }

QWidget#sidebar, QWidget#details {
    background: #20222b;
}
QWidget#sidebar { border-right: 1px solid #303341; }
QWidget#details { border-left: 1px solid #303341; }

QLabel#sectionTitle {
    color: #8b91a7;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1px;
}

QLabel#brand {
    color: #f3f4f6;
    font-size: 15px;
    font-weight: 800;
    padding: 0 6px 0 2px;
}

QLabel#viewTitle { color: #f3f4f6; font-size: 15px; font-weight: 700; }
QLabel#viewCount { color: #8b91a7; font-size: 12px; padding-top: 2px; }

QListWidget#sidebarList {
    background: transparent;
    border: none;
    outline: none;
    color: #d1d5db;
}
QListWidget#sidebarList::item {
    padding: 9px 10px;
    border-radius: 8px;
    color: #d1d5db;
    margin-bottom: 2px;
}
QListWidget#sidebarList::item:hover { background: #2a2d38; }
QListWidget#sidebarList::item:selected {
    background: #2e3160;
    color: #c7d2fe;
    font-weight: 600;
}

QLabel#sidebarHint { color: #8b91a7; font-size: 12px; }

QTableView#gameTable {
    background: #20222b;
    border: none;
    color: #e5e7eb;
    alternate-background-color: #1c1e25;
    selection-background-color: #2e3160;
    selection-color: #e0e7ff;
    outline: none;
}
QTableView#gameTable::item { padding: 6px 10px; border: none; }
QTableView#gameTable::item:selected { border: none; }

QHeaderView::section {
    background: #1c1e25;
    color: #9ca3af;
    border: none;
    border-bottom: 1px solid #303341;
    padding: 9px 10px;
    font-weight: 600;
}

QLabel#emptyTitle { color: #f3f4f6; font-size: 19px; font-weight: 700; }
QLabel#emptySubtitle { color: #9ca3af; font-size: 13px; }

QPushButton {
    background: #2a2d38;
    border: 1px solid #3a3e50;
    border-radius: 8px;
    padding: 7px 14px;
    color: #e5e7eb;
}
QPushButton:hover { background: #333745; }
QPushButton:disabled { color: #5b6070; border-color: #2b2e3a; }

QPushButton#primary {
    background: #6366f1;
    border: 1px solid #6366f1;
    color: #ffffff;
    font-weight: 600;
    padding: 9px 20px;
}
QPushButton#primary:hover { background: #4f46e5; border-color: #4f46e5; }

QLabel#detailTitle { color: #f9fafb; font-size: 19px; font-weight: 700; }
QLabel#chip {
    background: #312e81;
    color: #c7d2fe;
    border-radius: 6px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#metaName { color: #8b91a7; font-size: 12px; }
QLabel#metaValue { color: #d1d5db; font-size: 12px; }
QLabel#synopsis { color: #c2c7d4; font-size: 12px; }
QLabel#detailNotice {
    background: #3b2a1a;
    border: 1px solid #7c4a1e;
    border-radius: 8px;
    color: #fdba74;
    font-size: 12px;
    padding: 8px 10px;
}
QLabel#settingsHint { color: #8b91a7; font-size: 11px; }
QLabel#artStatus { color: #8b91a7; font-size: 11px; }
QLabel#cover {
    background: #2a2d38;
    border: 1px solid #3a3e50;
    border-radius: 10px;
    color: #6b7280;
    font-size: 12px;
}

QFrame#hsep { background: #303341; max-height: 1px; border: none; }

QWidget#actionBar {
    background: #20222b;
    border-top: 1px solid #303341;
}

QStatusBar {
    background: #20222b;
    border-top: 1px solid #303341;
    color: #9ca3af;
}
QStatusBar::item { border: none; }
QLabel#statusBadge { color: #9ca3af; padding: 0 8px; }
'''

# Kept for callers that only want the default (light) style sheet.
STYLESHEET = LIGHT_STYLESHEET

_LIGHT_ACCENT = '#4f46e5'
_LIGHT_ACCENT_HOVER = '#4338ca'
_DARK_ACCENT = '#818cf8'
_DARK_ACCENT_HOVER = '#6366f1'

GNOME_SCHEMA = 'org.gnome.desktop.interface'
GNOME_COLOR_SCHEME_PROPERTY = 'color-scheme'


def _brightness(color):
    '''Perceived brightness (0..255) of a QColor.'''
    return (color.red() * 299 + color.green() * 587 + color.blue() * 114) / 1000.0


def palette_is_dark(palette):
    '''True when the palette Window is darker than its WindowText.

    Some Linux desktops always report ``Light`` from ``colorScheme()`` even
    with a dark theme; comparing the two palette roles is a reliable fallback
    in GNOME/XFCE and other platforms.
    '''
    if palette is None:
        return False
    window = palette.color(QPalette.ColorRole.Window)
    text = palette.color(QPalette.ColorRole.WindowText)
    return _brightness(window) < _brightness(text)


def color_scheme_dark(app):
    '''Whether the application should use the dark style sheet.

    ``colorScheme() == Dark`` always wins; ``Light``/``Unknown`` fall back to
    the palette check so a desktop that always reports ``Light`` still gets
    its dark theme honoured.
    '''
    hints = app.styleHints() if hasattr(app, 'styleHints') else None
    scheme = Qt.ColorScheme.Unknown
    if hints is not None:
        try:
            scheme = hints.colorScheme()
        except (AttributeError, RuntimeError):
            scheme = Qt.ColorScheme.Unknown
    if scheme == Qt.ColorScheme.Dark:
        return True
    return palette_is_dark(app.palette() if hasattr(app, 'palette') else None)


def _config_location():
    try:
        location = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.ConfigLocation)
    except (AttributeError, RuntimeError):
        return ''
    return location or ''


def _parse_color(value):
    '''Return a ``#rrggbb`` string for a hex or ``r,g,b`` colour value.'''
    text = str(value or '').strip()
    if not text:
        return ''
    if ',' in text:
        parts = [part.strip() for part in text.split(',')]
        if len(parts) == 3 and all(part.isdigit() for part in parts):
            channels = [int(part) for part in parts]
            if all(0 <= channel <= 255 for channel in channels):
                return QColor(*channels).name()
        return ''
    color = QColor(text)
    return color.name() if color.isValid() else ''


def kde_color_scheme(config_dir=None):
    '''``[General] ColorScheme`` from ``kdeglobals`` (empty when absent).'''
    base = _config_location() if config_dir is None else str(config_dir)
    if not base:
        return ''
    path = os.path.join(base, 'kdeglobals')
    if not os.path.isfile(path):
        return ''
    try:
        settings = QSettings(path, QSettings.Format.IniFormat)
        # Qt maps the KDE ``[General]`` section to the INI root group.
        value = settings.value('General/ColorScheme', '')
        if not value:
            value = settings.value('ColorScheme', '')
    except (OSError, TypeError, ValueError):
        return ''
    return str(value or '').strip()


def kde_accent_color(config_dir=None):
    '''Accent colour declared by KDE ``kdeglobals``, or ``''``.'''
    base = _config_location() if config_dir is None else str(config_dir)
    if not base:
        return ''
    path = os.path.join(base, 'kdeglobals')
    if not os.path.isfile(path):
        return ''
    try:
        settings = QSettings(path, QSettings.Format.IniFormat)
        for key in ('General/AccentColor', 'AccentColor',
                    'Colors:Selection/BackgroundNormal'):
            value = settings.value(key, '')
            if isinstance(value, (list, tuple)):
                value = ','.join(str(part) for part in value)
            accent = _parse_color(value)
            if accent:
                return accent
    except (OSError, TypeError, ValueError):
        return ''
    return ''


def _dbus_session():
    try:
        from PySide6.QtDBus import QDBusConnection
    except (ImportError, AttributeError):
        return None
    try:
        bus = QDBusConnection.sessionBus()
    except (AttributeError, RuntimeError):
        return None
    if bus is None or not bus.isConnected():
        return None
    return bus


def _dbus_call(service, path, interface, method, args=()):
    '''Call one D-Bus method and return its reply arguments, or None.'''
    bus = _dbus_session()
    if bus is None:
        return None
    try:
        from PySide6.QtDBus import QDBusMessage
        message = QDBusMessage.createMethodCall(
            service, path, interface, method)
        message.setArguments(list(args))
        reply = bus.call(message, 300)
    except (ImportError, AttributeError, RuntimeError, TypeError):
        return None
    if reply is None:
        return None
    try:
        if reply.type() != QDBusMessage.MessageType.ReplyMessage:
            return None
        return reply.arguments()
    except (AttributeError, RuntimeError):
        return None


def _unwrap_dbus_value(value):
    '''Unwrap nested QtDBus variants and one-element tuples.'''
    seen = 0
    while seen < 5:
        seen += 1
        inner = getattr(value, 'value', None)
        if callable(inner):
            try:
                value = inner()
                continue
            except Exception:  # noqa: BLE001 - malformed variant
                return value
        if isinstance(value, tuple) and len(value) == 1:
            value = value[0]
            continue
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
            continue
        break
    return value


def kde_dbus_color_scheme():
    '''KDE ``org.kde.GlobalSettings.readEntry`` colour scheme name.'''
    args = _dbus_call(
        'org.kde.GlobalSettings', '/GlobalSettings',
        'org.kde.GlobalSettings', 'readEntry',
        ('kdeglobals', 'General', 'ColorScheme'))
    if not args:
        return ''
    value = _unwrap_dbus_value(args[0])
    return str(value or '').strip()


def gnome_dbus_color_scheme():
    '''GNOME ``color-scheme`` value read over D-Bus.

    Prefers the ``org.gnome.desktop.interface`` property lookup and falls back
    to the freedesktop portal appearance setting (1 = prefer dark,
    2 = prefer light), which is what modern GNOME exposes.
    '''
    args = _dbus_call(
        'org.freedesktop.DBus', '/org/freedesktop/DBus',
        'org.freedesktop.DBus.Properties', 'Get',
        (GNOME_SCHEMA, GNOME_COLOR_SCHEME_PROPERTY))
    if args:
        value = _unwrap_dbus_value(args[0])
        if isinstance(value, str) and value.strip():
            return value.strip()
    args = _dbus_call(
        'org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop',
        'org.freedesktop.portal.Settings', 'ReadOne',
        ('org.freedesktop.appearance', 'color-scheme'))
    if args:
        value = _unwrap_dbus_value(args[0])
        if value in (1, '1'):
            return 'prefer-dark'
        if value in (2, '2'):
            return 'prefer-light'
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ''


def desktop_theme_hint():
    '''Explicit desktop theme value: ``dark``, ``light`` or ``''``.

    ``QT_QPA_PLATFORMTHEME`` only says which platform theme plugin is loaded
    (and a GTK plugin says nothing about a Qt desktop theme), so it is not
    required for styling and cannot select the built-in variant on its own.
    '''
    scheme = kde_color_scheme()
    if not scheme:
        scheme = kde_dbus_color_scheme()
    if scheme:
        return 'dark' if 'dark' in scheme.lower() else 'light'

    gnome = gnome_dbus_color_scheme()
    if gnome:
        value = gnome.strip().lower()
        if value in ('prefer-dark', 'dark', '1'):
            return 'dark'
        if value in ('prefer-light', 'light', 'default', '0', '2'):
            return 'light'
    return ''


def build_stylesheet(dark, accent=''):
    '''Return the built-in light/dark sheet, optionally using *accent*.'''
    sheet = DARK_STYLESHEET if dark else LIGHT_STYLESHEET
    accent = _parse_color(accent)
    if not accent:
        return sheet
    hover = QColor(accent).darker(115).name()
    if dark:
        sheet = sheet.replace(_DARK_ACCENT, accent)
        sheet = sheet.replace(_DARK_ACCENT_HOVER, hover)
    else:
        sheet = sheet.replace(_LIGHT_ACCENT, accent)
        sheet = sheet.replace(_LIGHT_ACCENT_HOVER, hover)
    return sheet


def refresh_theme(app):
    '''Apply the light/dark sheet matching the current desktop preference.'''
    dark = color_scheme_dark(app)
    hint = desktop_theme_hint()
    accent = kde_accent_color() if hint else ''
    app.setProperty('wiithonDarkMode', dark)
    app.setStyleSheet(build_stylesheet(dark, accent))
    return dark


def _connect_color_scheme(app):
    '''Re-apply the style sheet whenever the system colour scheme changes.'''
    hints = app.styleHints() if hasattr(app, 'styleHints') else None
    if hints is None:
        return
    signal = getattr(hints, 'colorSchemeChanged', None)
    if signal is None:
        return
    previous = getattr(app, '_wiithon_color_scheme_handler', None)
    if previous is not None:
        try:
            signal.disconnect(previous)
        except (RuntimeError, TypeError, ValueError):
            pass

    def _on_color_scheme_changed(_scheme=None):
        refresh_theme(app)

    signal.connect(_on_color_scheme_changed)
    app._wiithon_color_scheme_handler = _on_color_scheme_changed


def apply_theme(app):
    '''Set Fusion/font, apply the current sheet and follow scheme changes.'''
    app.setStyle('Fusion')
    font = QFont()
    font.setPointSize(10)
    app.setFont(font)
    refresh_theme(app)
    _connect_color_scheme(app)
    return app
