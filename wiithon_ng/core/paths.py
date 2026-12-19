#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Read-only resource-root resolution shared by the core modules.

The historical ``config.WIITHON_FILES`` was the directory containing
``config.py``.  That stopped being a valid anchor when the module moved into
``wiithon_ng/core/``: bundled images, scripts and ``doc/`` still live at the
source/install root.  This module uses only the standard library so packaging
and maintenance commands can resolve the root without SQLAlchemy.
'''

import os
import subprocess
import sys

APP_DIR = 'wiithon-ng'
# Read-only bundled assets (icons, images, default covers, GNOME Files
# extension).  User data stays in the XDG directories handled by xdg_paths.
RESOURCES_DIR = 'resources'


def _is_resource_root(path):
    '''Accept a source/install root, not the core package directory itself.'''
    return bool(path) and os.path.isdir(os.path.join(path, RESOURCES_DIR))


def _prefix_candidates(prefix):
    yield os.path.join(prefix, 'share', APP_DIR)
    if prefix != '/usr':
        yield os.path.join('/usr', 'share', APP_DIR)


def resolve_resource_root(environ=None, prefix=None, core_dir=None):
    '''Return the directory containing ``resources/``, scripts and ``doc/``.

    Resolution order:

    1. a non-empty ``WIITHON_NG_FILES`` override;
    2. the directory above ``wiithon_ng`` (source tree or the traditional
       ``/usr/share/wiithon-ng`` application-layout install);
    3. ``<sys.prefix>/share/wiithon-ng`` and ``/usr/share/wiithon-ng`` for a
       site-packages installation.

    If no candidate contains ``resources/``, the package-adjacent root is
    returned.  This keeps path constants deterministic in partial test/staging
    trees; callers that need a specific external layout can set the env var.
    '''
    env = os.environ if environ is None else environ
    override = (env.get('WIITHON_NG_FILES') or '').strip()
    if override:
        return os.path.abspath(os.path.expanduser(override))

    if core_dir is None:
        core_dir = os.path.dirname(os.path.abspath(__file__))
    adjacent = os.path.dirname(os.path.dirname(os.path.abspath(core_dir)))
    if _is_resource_root(adjacent):
        return adjacent

    prefix = sys.prefix if prefix is None else prefix
    for candidate in _prefix_candidates(prefix):
        if _is_resource_root(candidate):
            return candidate
    return adjacent


def resolve_doc_dir(resource_root):
    '''Directory containing runtime ``VERSION``/``REVISION`` files.'''
    return os.path.join(resource_root, 'doc')


def _installed_version(package_name='wiithon-ng-core'):
    """Return the installed distribution version, or ``''`` in a checkout."""
    try:
        from importlib.metadata import PackageNotFoundError, version
    except ImportError:  # pragma: no cover - Python 3.7 compatibility only
        return ''
    try:
        return version(package_name)
    except PackageNotFoundError:
        if package_name != 'wiithon-ng':
            try:
                return version('wiithon-ng')
            except PackageNotFoundError:
                return ''
        return ''
    except (OSError, ValueError):
        return ''


def get_version_revision(resource_root=None):
    """Return ``(version, revision)`` with installed metadata first.

    ``importlib.metadata`` is authoritative for wheel installs.  The legacy
    ``doc/VERSION`` + ``doc/REVISION`` lookup remains a source/application-tree
    fallback; it is never required inside a core wheel.
    """
    installed = _installed_version()
    if installed:
        return installed, ''
    root = resolve_resource_root() if resource_root is None else resource_root
    return read_version_revision(root)


def get_version(resource_root=None):
    """Public distribution/source version string, or ``'?'`` if unavailable."""
    return get_version_revision(resource_root)[0]


def read_version_revision(resource_root):
    '''Return ``(version, revision)`` using the resource root's ``doc/``.

    The system documentation directory is a fallback for package layouts that
    install only ``VERSION``/``REVISION`` under ``/usr/share/doc``.  Unlike the
    historical helper this checks the bundled source root first, so running a
    checkout never reports the version of an older system installation.
    '''
    candidates = [resolve_doc_dir(resource_root)]
    share_dir = os.path.dirname(os.path.abspath(resource_root))
    if os.path.basename(share_dir) == 'share':
        candidates.append(os.path.join(share_dir, 'doc', APP_DIR))
    candidates.append(os.path.join(sys.prefix, 'share', 'doc', APP_DIR))
    if sys.prefix != '/usr':
        candidates.append('/usr/share/doc/wiithon-ng')
    for directory in candidates:
        version_script = os.path.join(directory, 'VERSION')
        revision_file = os.path.join(directory, 'REVISION')
        if not (os.path.isfile(version_script)
                and os.path.isfile(revision_file)):
            continue
        try:
            with open(revision_file, encoding='utf-8') as handle:
                revision = handle.read().strip()
            version_output = subprocess.check_output(
                [sys.executable, version_script, revision],
                stderr=subprocess.DEVNULL, text=True, timeout=10).strip()
        except (OSError, subprocess.SubprocessError):
            continue
        parts = version_output.split('-', 1)
        if len(parts) == 2:
            return parts[0], parts[1]
        return version_output, ''
    return '?', ''
