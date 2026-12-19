#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Tests for the light/dark application style adaptation.

They drive the theme helpers with a tiny fake QApplication so the assertions
are deterministic without a desktop session: ``colorScheme()`` priority, the
QPalette brightness fallback, the ``colorSchemeChanged`` listener, the KDE
``kdeglobals`` and GNOME D-Bus detection helpers, the GTK-platform-theme edge
case and the built-in stylesheets.
'''

import os

import pytest

pytest.importorskip('PySide6', reason='PySide6 is not installed')

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QPalette  # noqa: E402

from wiithon_ng.ui import theme  # noqa: E402


class FakeSignal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def disconnect(self, slot):
        if slot in self.slots:
            self.slots.remove(slot)
        else:
            raise TypeError('not connected')

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


class FakeHints:
    def __init__(self, scheme=Qt.ColorScheme.Unknown):
        self.scheme = scheme
        self.colorSchemeChanged = FakeSignal()

    def colorScheme(self):
        return self.scheme


class FakeApp:
    def __init__(self, scheme=Qt.ColorScheme.Light, palette=None):
        self._palette = palette or light_palette()
        self._hints = FakeHints(scheme)
        self._style = ''
        self._font = None
        self._sheet = ''
        self._properties = {}

    def styleHints(self):
        return self._hints

    def palette(self):
        return self._palette

    def setPalette(self, palette):
        self._palette = palette

    def setStyle(self, name):
        self._style = name

    def setFont(self, font):
        self._font = font

    def setStyleSheet(self, sheet):
        self._sheet = sheet

    def styleSheet(self):
        return self._sheet

    def setProperty(self, name, value):
        self._properties[name] = value

    def property(self, name):
        return self._properties.get(name)


def light_palette():
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor('#f5f6fa'))
    palette.setColor(QPalette.ColorRole.WindowText, QColor('#1f2937'))
    return palette


def dark_palette():
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor('#181a20'))
    palette.setColor(QPalette.ColorRole.WindowText, QColor('#f3f4f6'))
    return palette


@pytest.fixture(autouse=True)
def _no_desktop_config(monkeypatch):
    '''Isolate the desktop probes; individual tests opt back in.'''
    monkeypatch.delenv('QT_QPA_PLATFORMTHEME', raising=False)
    monkeypatch.setattr(theme, '_config_location', lambda: '')
    monkeypatch.setattr(theme, '_dbus_call', lambda *args, **kwargs: None)


# ----------------------------------------------------------------- detection

def test_dark_color_scheme_selects_the_dark_stylesheet():
    app = FakeApp(scheme=Qt.ColorScheme.Dark, palette=light_palette())
    theme.apply_theme(app)

    assert app.styleSheet() == theme.DARK_STYLESHEET
    assert app.property('wiithonDarkMode') is True
    assert app._style == 'Fusion'


def test_light_color_scheme_selects_the_light_stylesheet():
    app = FakeApp(scheme=Qt.ColorScheme.Light, palette=light_palette())
    theme.apply_theme(app)

    assert app.styleSheet() == theme.LIGHT_STYLESHEET
    assert app.property('wiithonDarkMode') is False
    assert app.styleSheet() != theme.DARK_STYLESHEET


def test_palette_fallback_detects_dark_when_scheme_reports_light():
    '''GNOME/XFCE may always report Light; the palette comparison wins.'''
    app = FakeApp(scheme=Qt.ColorScheme.Light, palette=dark_palette())
    theme.apply_theme(app)

    assert app.styleSheet() == theme.DARK_STYLESHEET
    assert app.property('wiithonDarkMode') is True


def test_palette_fallback_detects_dark_when_scheme_is_unknown():
    app = FakeApp(scheme=Qt.ColorScheme.Unknown, palette=dark_palette())
    theme.apply_theme(app)

    assert app.property('wiithonDarkMode') is True


def test_dark_scheme_wins_even_when_the_palette_is_light():
    app = FakeApp(scheme=Qt.ColorScheme.Dark, palette=light_palette())
    theme.apply_theme(app)

    assert app.property('wiithonDarkMode') is True


def test_palette_is_dark_compares_window_and_window_text():
    assert theme.palette_is_dark(dark_palette()) is True
    assert theme.palette_is_dark(light_palette()) is False
    same = QPalette()
    same.setColor(QPalette.ColorRole.Window, QColor('#808080'))
    same.setColor(QPalette.ColorRole.WindowText, QColor('#808080'))
    assert theme.palette_is_dark(same) is False


# ------------------------------------------------------------------ listener

def test_apply_theme_listens_to_color_scheme_changes():
    app = FakeApp(scheme=Qt.ColorScheme.Light, palette=light_palette())
    theme.apply_theme(app)
    assert app.styleSheet() == theme.LIGHT_STYLESHEET

    app.styleHints().scheme = Qt.ColorScheme.Dark
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Dark)

    assert app.styleSheet() == theme.DARK_STYLESHEET
    assert app.property('wiithonDarkMode') is True

    app.styleHints().scheme = Qt.ColorScheme.Light
    app.styleHints().colorSchemeChanged.emit(Qt.ColorScheme.Light)
    assert app.styleSheet() == theme.LIGHT_STYLESHEET


def test_repeated_apply_theme_keeps_a_single_listener():
    app = FakeApp(scheme=Qt.ColorScheme.Light)
    theme.apply_theme(app)
    theme.apply_theme(app)
    theme.apply_theme(app)

    assert len(app.styleHints().colorSchemeChanged.slots) == 1


# ------------------------------------------------------- desktop theme hints

def test_kdeglobals_color_scheme_is_detected(tmp_path):
    config = tmp_path / 'config'
    config.mkdir()
    (config / 'kdeglobals').write_text(
        '[General]\nColorScheme=BreezeDark\n', encoding='utf-8')

    assert theme.kde_color_scheme(str(config)) == 'BreezeDark'
    assert theme.kde_color_scheme(str(tmp_path / 'missing')) == ''


def test_kde_accent_color_reads_hex_and_rgb_values(tmp_path):
    config = tmp_path / 'config'
    config.mkdir()
    (config / 'kdeglobals').write_text(
        '[General]\nAccentColor=255,0,0\n', encoding='utf-8')
    assert theme.kde_accent_color(str(config)) == '#ff0000'

    (config / 'kdeglobals').write_text(
        '[Colors:Selection]\nBackgroundNormal=#00aa55\n', encoding='utf-8')
    assert theme.kde_accent_color(str(config)) == '#00aa55'


def test_kde_theme_hint_uses_kdeglobals_and_fine_tunes_the_accent(
        monkeypatch, tmp_path):
    config = tmp_path / 'config'
    config.mkdir()
    (config / 'kdeglobals').write_text(
        '[General]\nColorScheme=BreezeDark\nAccentColor=#ff0000\n',
        encoding='utf-8')
    monkeypatch.setattr(
        theme, 'kde_color_scheme',
        lambda config_dir=None: 'BreezeDark' if config_dir is None else '')
    monkeypatch.setattr(
        theme, 'kde_accent_color',
        lambda config_dir=None: '#ff0000' if config_dir is None else '')

    assert theme.desktop_theme_hint() == 'dark'
    app = FakeApp(scheme=Qt.ColorScheme.Dark, palette=dark_palette())
    theme.apply_theme(app)
    assert '#ff0000' in app.styleSheet()
    assert theme._DARK_ACCENT not in app.styleSheet()


def test_gnome_dbus_color_scheme_reads_the_property(monkeypatch):
    calls = []

    def _call(service, path, interface, method, args=()):
        calls.append((service, path, interface, method, args))
        return ('prefer-dark',)

    monkeypatch.setattr(theme, '_dbus_call', _call)
    assert theme.gnome_dbus_color_scheme() == 'prefer-dark'
    assert calls[0][0] == 'org.freedesktop.DBus'
    assert calls[0][2] == 'org.freedesktop.DBus.Properties'
    assert calls[0][4] == (
        'org.gnome.desktop.interface', 'color-scheme')


def test_gnome_dbus_falls_back_to_the_portal_value(monkeypatch):
    def _call(service, path, interface, method, args=()):
        if service == 'org.freedesktop.portal.Desktop':
            return (1,)
        return None

    monkeypatch.setattr(theme, '_dbus_call', _call)
    assert theme.gnome_dbus_color_scheme() == 'prefer-dark'


def test_gnome_theme_hint_maps_prefer_dark(monkeypatch):
    monkeypatch.setattr(
        theme, 'gnome_dbus_color_scheme', lambda: 'prefer-dark')
    assert theme.desktop_theme_hint() == 'dark'

    monkeypatch.setattr(
        theme, 'gnome_dbus_color_scheme', lambda: 'default')
    assert theme.desktop_theme_hint() == 'light'


def test_desktop_hint_is_not_gated_on_qt_platform_theme(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORMTHEME', 'gtk3')
    assert theme.desktop_theme_hint() == ''

    app = FakeApp(scheme=Qt.ColorScheme.Dark, palette=dark_palette())
    theme.apply_theme(app)
    assert app.styleSheet() == theme.DARK_STYLESHEET


def test_qt_and_gtk_theme_configs_coexist_with_a_gtk_platform_theme(
        monkeypatch, tmp_path):
    '''A GTK platform-theme plugin does not disable custom styling.'''
    monkeypatch.setenv('QT_QPA_PLATFORMTHEME', 'gtk3')
    config = tmp_path / 'config'
    (config / 'gtk-3.0').mkdir(parents=True)
    (config / 'gtk-3.0' / 'settings.ini').write_text(
        '[Settings]\ngtk-application-prefer-dark-theme=1\n',
        encoding='utf-8')
    # Also present a Qt-side configuration; neither may gate the stylesheet.
    (config / 'qt5ct').mkdir()
    (config / 'qt5ct' / 'qt5ct.conf').write_text(
        'color_scheme=dark\n', encoding='utf-8')

    app = FakeApp(scheme=Qt.ColorScheme.Light, palette=dark_palette())
    theme.apply_theme(app)
    assert app.styleSheet() == theme.DARK_STYLESHEET

    app = FakeApp(scheme=Qt.ColorScheme.Dark, palette=light_palette())
    theme.apply_theme(app)
    assert app.styleSheet() == theme.DARK_STYLESHEET


# ----------------------------------------------------------------- stylesheet

def test_light_and_dark_stylesheets_are_both_built_in():
    assert theme.STYLESHEET == theme.LIGHT_STYLESHEET
    assert theme.LIGHT_STYLESHEET != theme.DARK_STYLESHEET
    for selector in ('QMainWindow', 'QTableView#gameTable',
                     'QPushButton#primary', 'QStatusBar'):
        assert selector in theme.LIGHT_STYLESHEET
        assert selector in theme.DARK_STYLESHEET


def test_build_stylesheet_ignores_invalid_accent():
    assert theme.build_stylesheet(False, 'not-a-color') \
        == theme.LIGHT_STYLESHEET
    assert theme.build_stylesheet(True, '') == theme.DARK_STYLESHEET
    custom = theme.build_stylesheet(False, '#00aa55')
    assert '#00aa55' in custom
    assert theme._LIGHT_ACCENT not in custom
