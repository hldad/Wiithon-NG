#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''GTK-free XDG base-directory resolution for Wiithon-NG.

This module deliberately uses only the standard library so packaging and
maintenance commands can resolve user paths without importing the database
stack.  Path resolution is pure: no directory is created or migrated here.
'''

import os
from pathlib import Path

APP_DIR = 'wiithon-ng'

_XDG_DEFAULTS = {
    'config': ('XDG_CONFIG_HOME', '.config'),
    'data': ('XDG_DATA_HOME', '.local', 'share'),
    'cache': ('XDG_CACHE_HOME', '.cache'),
    'state': ('XDG_STATE_HOME', '.local', 'state'),
}


def _valid_xdg_path(value):
    return bool(value) and os.path.isabs(value)


def resolve_home_dir():
    '''Return $HOME or a usable account home when it is unavailable.'''
    home = os.environ.get('HOME')
    if home:
        return home
    if 'HOME' not in os.environ:
        return str(Path.home())

    # With HOME set to an empty string, expanduser('~') treats it as '/'
    # instead of consulting the account database.
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError):
        return str(Path.home())


def resolve_xdg_dir(kind):
    '''Resolve an application directory under an XDG base directory.

    ``kind`` is one of config/data/cache/state/runtime.  Only non-empty
    absolute XDG values are accepted; invalid values use the XDG default under
    the user's home.  WIITHON_NG_HOME is a single-root override containing
    separate config/data/cache/state/runtime directories.  The legacy
    ~/.wiithon-ng location is intentionally neither read nor migrated.
    '''
    override = os.environ.get('WIITHON_NG_HOME')
    if _valid_xdg_path(override):
        return os.path.join(override, kind)

    if kind == 'runtime':
        runtime_home = os.environ.get('XDG_RUNTIME_DIR')
        if _valid_xdg_path(runtime_home):
            return os.path.join(runtime_home, APP_DIR)
        # There is no XDG default for runtime state.  Keep transient locks in
        # the cache tree when XDG_RUNTIME_DIR is absent or invalid.
        return os.path.join(resolve_xdg_dir('cache'), 'runtime')

    try:
        env_name, *default_parts = _XDG_DEFAULTS[kind]
    except KeyError:
        raise ValueError('unknown XDG directory kind: %r' % (kind,)) from None

    xdg_home = os.environ.get(env_name)
    if not _valid_xdg_path(xdg_home):
        xdg_home = os.path.join(resolve_home_dir(), *default_parts)
    return os.path.join(xdg_home, APP_DIR)


def resolve_config_dir():
    return resolve_xdg_dir('config')


def resolve_data_dir():
    return resolve_xdg_dir('data')


def resolve_cache_dir():
    return resolve_xdg_dir('cache')


def resolve_state_dir():
    return resolve_xdg_dir('state')


def resolve_runtime_dir():
    return resolve_xdg_dir('runtime')
