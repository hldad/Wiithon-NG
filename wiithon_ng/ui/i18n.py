#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Translation loading for the PySide6 front-end.

The Qt interface ships its own ``.ts`` sources and compiled ``.qm`` catalogues
under ``wiithon_ng/translations/``.  This module only uses Qt's built-in
``QTranslator`` machinery: no gettext and no extra dependency is involved, so
the legacy GTK translations in ``po/`` stay untouched.

The language preference is the same ``APPLICATION_LANGUAGE`` value the GTK
front-end stores in the shared ``preferencias`` table.  ``system`` (or an empty
value) means "follow the desktop locale".
'''

import os

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

TRANSLATIONS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'translations')

LANGUAGE_PREF = 'APPLICATION_LANGUAGE'
SYSTEM_LANGUAGE = 'system'
DEFAULT_LANGUAGE = 'en'
CATALOGUE_PREFIX = 'wiithon_ng'

# Translators must outlive this call, otherwise Qt uninstalls them as soon as
# the Python wrappers are collected.
_installed = []


def catalogue_path(locale):
    '''Path of the compiled catalogue for one locale (it may not exist).'''
    return os.path.join(
        TRANSLATIONS_DIR, '%s_%s.qm' % (CATALOGUE_PREFIX, locale))


def available_locales():
    '''Locales that ship a compiled catalogue, sorted alphabetically.'''
    if not os.path.isdir(TRANSLATIONS_DIR):
        return []
    prefix = CATALOGUE_PREFIX + '_'
    return [
        name[len(prefix):-len('.qm')]
        for name in sorted(os.listdir(TRANSLATIONS_DIR))
        if name.startswith(prefix) and name.endswith('.qm')
    ]


def resolve_locale(preference):
    '''Map a saved preference to the locale to load.

    Returns ``''`` when the source (English) strings should be used: an
    explicit English choice, an unknown language, or a system locale without a
    catalogue.
    '''
    value = (preference or '').strip()
    if not value or value == SYSTEM_LANGUAGE:
        value = QLocale.system().name()

    if value in ('', 'C', DEFAULT_LANGUAGE):
        return ''
    if os.path.isfile(catalogue_path(value)):
        return value

    # Fall back to any catalogue sharing the language part ("zh_TW" -> "zh_CN").
    language = value.split('_')[0]
    if language in ('', DEFAULT_LANGUAGE):
        return ''
    for candidate in available_locales():
        if candidate.split('_')[0] == language:
            return candidate
    return ''


def install_translators(app, preference=None):
    '''Install the application (and Qt base) translators on *app*.

    *preference* is the stored language code; when ``None`` it is read from the
    shared preferences table.  Returns the locale that was loaded, or ``''``
    for the English source strings.
    '''
    remove_translators(app)

    if preference is None:
        preference = _saved_preference()

    locale = resolve_locale(preference)
    if not locale:
        return ''

    translator = QTranslator(app)
    if not translator.load(catalogue_path(locale)):
        return ''
    app.installTranslator(translator)
    _installed.append(translator)

    # Standard Qt strings (dialog buttons, context menus) come from Qt itself.
    base = QTranslator(app)
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if base.load('qtbase_%s' % locale, folder) \
            or base.load('qt_%s' % locale, folder):
        app.installTranslator(base)
        _installed.append(base)
    return locale


def remove_translators(app):
    '''Uninstall every translator added by :func:`install_translators`.'''
    while _installed:
        app.removeTranslator(_installed.pop())


def _saved_preference():
    # Imported lazily: this module must stay importable without a database.
    from wiithon_ng.services import repository
    return repository.get_preference(LANGUAGE_PREF, DEFAULT_LANGUAGE)
