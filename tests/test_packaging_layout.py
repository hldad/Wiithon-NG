#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''打包布局回归：纯 Qt 布局（0.5 起不再有 GTK/CLI 文件）。

源码树里有 ``.qm`` 并不代表用户装好的程序能加载它；这里解析
``packaging/arch/PKGBUILD`` 的安装规则，并按同样的目录结构做一次模拟安装。
另外校验三个打包入口（``Makefile``、``PKGBUILD``、``build-deb.sh``）都只安装
Qt 应用、``scripts/`` 与共享层，原生 Wii 工具改由发行版包（``wit``、
``libarchive``）提供，且与 ``config`` 声明的路径一致。
'''

import os
import subprocess
from pathlib import Path

import pytest

from wiithon_ng.core import config

ROOT = Path(__file__).resolve().parents[1]
PKGBUILD = ROOT / 'packaging' / 'arch' / 'PKGBUILD'
SRCINFO = ROOT / 'packaging' / 'arch' / '.SRCINFO'
MAKEFILE = ROOT / 'Makefile'
DEB_SCRIPT = ROOT / 'packaging' / 'debian' / 'build-deb.sh'
DESKTOP = ROOT / 'wiithon-ng.desktop'
TRANSLATIONS = ROOT / 'wiithon_ng' / 'translations'
QM_MAGIC = bytes.fromhex('3cb86418')


def _catalogues():
    return sorted(TRANSLATIONS.glob('*.qm'))


def test_pyproject_builds_core_only_distribution_with_gui_extra():
    try:
        import tomllib
    except ImportError:  # pragma: no cover
        pytest.skip('tomllib requires Python 3.11')
    metadata = tomllib.loads(
        (ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
    project = metadata['project']
    assert project['name'] == 'wiithon-ng-core'
    assert project['dependencies'] == ['SQLAlchemy>=1.4']
    assert 'PySide6' in project['optional-dependencies']['gui']
    assert metadata['tool']['setuptools']['packages'] == [
        'wiithon_ng', 'wiithon_ng.services', 'wiithon_ng.core']
    assert 'package-data' not in metadata['tool']['setuptools']



def test_pkgbuild_installs_the_compiled_qt_catalogues():
    source = PKGBUILD.read_text(encoding='utf-8')
    assert ('install -dm755 '
            '"${pkgdir}/usr/share/${pkgname}/wiithon_ng/translations"') in source
    assert 'install -m644 wiithon_ng/translations/*.qm' in source
    assert ('"${pkgdir}/usr/share/${pkgname}/wiithon_ng/translations/"') in source


def test_translation_catalogues_are_non_empty_qm_files():
    catalogues = _catalogues()
    assert catalogues, 'wiithon_ng/translations does not ship any .qm catalogue'
    assert 'wiithon_ng_zh_CN.qm' in {path.name for path in catalogues}
    for path in catalogues:
        data = path.read_bytes()
        assert data, '%s is empty' % path.name
        assert data[:4] == QM_MAGIC, '%s is not a compiled Qt catalogue' % path.name


def test_package_layout_keeps_catalogues_below_wiithon_ng(tmp_path):
    '''模拟 package() 的 install 规则，确认运行时的相对路径不变。'''
    pkgdir = tmp_path / 'pkg'
    destination = pkgdir / 'usr' / 'share' / 'wiithon-ng' / 'wiithon_ng' / 'translations'
    subprocess.run(['install', '-dm755', str(destination)], check=True)
    sources = [str(path) for path in _catalogues()]
    subprocess.run(
        ['install', '-m644'] + sources + [str(destination) + os.sep],
        check=True)

    installed = sorted(path.name for path in destination.glob('*.qm'))
    assert installed == [path.name for path in _catalogues()]
    for path in _catalogues():
        assert (destination / path.name).read_bytes() == path.read_bytes()
    assert destination.parent.name == 'wiithon_ng'
    assert destination.parent.parent.name == 'wiithon-ng'


def test_pkgbuild_ships_the_qt_entry_point_and_the_scripts():
    source = PKGBUILD.read_text(encoding='utf-8')
    assert 'exec python3 /usr/share/wiithon-ng/wiithon_ng.py' in source
    assert ('install -m755 wiithon_ng.py '
            '"${pkgdir}/usr/share/${pkgname}/"') in source
    assert 'install -m644 wiithon_ng/ui/*.py' in source
    assert 'install -dm755 "${pkgdir}/usr/share/${pkgname}/wiithon_ng/ui"' in source
    assert 'install -m644 wiithon_ng/services/*.py' in source
    assert 'install -dm755 "${pkgdir}/usr/share/${pkgname}/wiithon_ng/services"' in source
    assert 'install -m644 wiithon_ng/core/*.py' in source
    assert 'install -dm755 "${pkgdir}/usr/share/${pkgname}/wiithon_ng/core"' in source
    assert 'install -dm755 "${pkgdir}/usr/share/${pkgname}/scripts"' in source
    assert 'scripts/wiithon_autodetectar.sh' in source
    for retired in ('legacy', 'wiithon_ng_gtk', 'wiithon_extract.sh',
                    'python2_pkgs', 'po/', 'python-gobject', 'gtk3'):
        assert retired not in source, 'PKGBUILD still ships %s' % retired
    assert 'wiithon-ng-gtk' not in source


def test_pkgbuild_metadata_matches_the_qt_only_layout():
    srcinfo = SRCINFO.read_text(encoding='utf-8')
    pkgbuild = PKGBUILD.read_text(encoding='utf-8')
    for retired in ('python-gobject', 'gtk3', 'python-cairo', 'libxml2',
                    'gettext'):
        assert retired not in srcinfo, '.SRCINFO still depends on %s' % retired
        assert retired not in pkgbuild.split('build()')[0], (
            'PKGBUILD still declares %s' % retired)
    assert 'pyside6' in srcinfo
    assert 'python-sqlalchemy' in srcinfo


def test_packaging_ships_the_translators_file_from_docs():
    '''``doc/`` 只保留版本元数据，译者 credit 的安装来源是 docs/TRANSLATORS。'''
    for path in (MAKEFILE, PKGBUILD, DEB_SCRIPT):
        source = path.read_text(encoding='utf-8')
        assert 'docs/TRANSLATORS' in source, path
        assert 'docs/history' not in source, path
        assert 'doc/TRANSLATORS' not in source, path
    assert (ROOT / 'docs' / 'TRANSLATORS').is_file()
    assert not (ROOT / 'doc' / 'TRANSLATORS').exists()
    assert not (ROOT / 'docs' / 'history').exists()


def test_makefile_and_deb_layout_match_the_pkgbuild():
    makefile = MAKEFILE.read_text(encoding='utf-8')
    assert 'cp -a wiithon_ng $(DESTDIR)$(PREFIX)/share/wiithon-ng/' in makefile
    assert 'install -m755 wiithon_ng.py $(DESTDIR)$(PREFIX)/share/wiithon-ng/' in makefile
    assert 'cp *.py $(DESTDIR)$(PREFIX)/share/wiithon-ng' not in makefile
    for name in ('config.py', 'util.py', 'wiitdb_schema.py', 'xdg_paths.py'):
        assert '$(PREFIX)/share/wiithon-ng/%s' % name in makefile
    assert 'cp -a scripts $(DESTDIR)$(PREFIX)/share/wiithon-ng/' in makefile
    assert 'scripts/wiithon_autodetectar*.sh' in makefile
    assert '$(PYTHON) wiithon_ng.py' in makefile
    for retired in ('legacy', 'wiithon_ng_gtk', 'wiithon_extract.sh',
                    'python2_pkgs', 'resources/glade', 'po/locale', 'po/man'):
        assert retired not in makefile, 'Makefile still ships %s' % retired

    deb = DEB_SCRIPT.read_text(encoding='utf-8')
    assert 'cp -a "$REPO_ROOT/wiithon_ng" "$ROOT/usr/share/wiithon-ng/"' in deb
    assert 'install -m755 "$REPO_ROOT/wiithon_ng.py" "$ROOT/usr/share/wiithon-ng/"' in deb
    assert 'cp -a "$REPO_ROOT"/*.py' not in deb
    assert '"$REPO_ROOT"/scripts/wiithon_autodetectar*.sh' in deb
    assert 'exec python3 /usr/share/wiithon-ng/wiithon_ng.py' in deb
    for retired in ('legacy', 'wiithon_ng_gtk', 'wiithon-ng-gtk',
                    'wiithon_extract.sh', 'python3-gi', 'gir1.2-gtk-3.0'):
        assert retired not in deb, 'build-deb.sh still ships %s' % retired


def test_packagers_install_the_renamed_resources_tree():
    '''``recursos/`` -> ``resources/`` (0.9.2) in all three packagers.'''
    makefile = MAKEFILE.read_text(encoding='utf-8')
    pkgbuild = PKGBUILD.read_text(encoding='utf-8')
    deb = DEB_SCRIPT.read_text(encoding='utf-8')
    for path, source in ((MAKEFILE, makefile), (PKGBUILD, pkgbuild),
                         (DEB_SCRIPT, deb)):
        assert 'recursos' not in source, (
            '%s still installs the old recursos/ tree' % path.name)
        assert 'resources' in source, path.name

    assert 'cp -a resources "${pkgdir}/usr/share/${pkgname}/"' in pkgbuild
    assert 'find "${pkgdir}/usr/share/${pkgname}/resources"' in pkgbuild
    assert 'resources/icons/wiithon-ng.png' in pkgbuild
    assert 'cp -a "$REPO_ROOT/resources" "$ROOT/usr/share/wiithon-ng/"' in deb
    assert 'find "$ROOT/usr/share/wiithon-ng/resources"' in deb
    assert '"$REPO_ROOT/resources/icons/wiithon-ng.png"' in deb
    assert '$(PREFIX)/share/wiithon-ng/resources/imagenes' in makefile
    assert 'cp resources/icons/wiithon-ng.png' in makefile
    # config.ICONO reads <root>/resources/icons, so the Makefile install has to
    # ship the icons inside the resource root as well (PKGBUILD/deb copy -a).
    assert ('cp -a resources/icons '
            '$(DESTDIR)$(PREFIX)/share/wiithon-ng/resources/') in makefile


def test_config_resolves_the_detector_scripts():
    '''``config`` 必须把检测脚本解析到 ``scripts/`` 目录。'''
    assert not hasattr(config, 'LOADING_APP'), (
        'config.LOADING_APP belonged to the retired GTK splash window')
    assert not hasattr(config, 'DETECTOR_WBFS_LECTOR'), (
        'DETECTOR_WBFS_LECTOR retired with the legacy CLI in 0.12.1')
    for name in ('DETECTOR_WBFS', 'DETECTOR_WBFS_FAT32'):
        path = Path(getattr(config, name))
        assert path.parent == ROOT / 'scripts', path
        assert path.is_file(), path


def test_desktop_entry_has_no_unsupported_file_association():
    '''Desktop entry: no ``MimeType`` without ``%f`` in ``Exec`` and only
    English plus the zh_CN localisation are declared.'''
    entries = {}
    for line in DESKTOP.read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('[') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        entries[key] = value

    assert entries['Exec'] == '/usr/bin/wiithon-ng'
    assert '%f' not in entries['Exec']
    assert 'MimeType' not in entries
    localized = sorted(key for key in entries if key.endswith(']'))
    assert localized == ['Comment[zh_CN]', 'GenericName[zh_CN]'], localized
    for key in ('Name', 'GenericName', 'Comment'):
        assert entries.get(key), key


def test_packagers_drop_the_retired_desktop_assets():
    '''0.12.1 删除的辅助脚本/图标不再出现在三个打包入口里。'''
    for path in (MAKEFILE, PKGBUILD, DEB_SCRIPT):
        source = path.read_text(encoding='utf-8')
        for retired in ('wiithon_debug.sh', 'wiithon_autodetectar_lector.sh',
                        'wiithon-ng.xpm', 'donate.html', 'doc/LICENCIA',
                        'docs/history', 'benchmark.py'):
            assert retired not in source, '%s still ships %s' % (
                path.relative_to(ROOT).as_posix(), retired)
        assert 'docs/TRANSLATORS' in source, path
        assert 'LICENSE' in source, path
        assert 'resources/imagenes/accesorio' in source or \
            'cp -a resources' in source or 'cp -a "$REPO_ROOT/resources"' in source


def test_packages_depend_on_the_system_wii_tooling():
    '''0.9.0 起由发行版提供 wwt/wit/wdf/bsdtar，打包入口必须声明依赖。'''
    pkgbuild = PKGBUILD.read_text(encoding='utf-8')
    srcinfo = SRCINFO.read_text(encoding='utf-8')
    for package in ('wit', 'libarchive'):
        assert "'%s'" % package in pkgbuild.split('install=')[0], (
            'PKGBUILD does not depend on %s' % package)
        assert 'depends = %s' % package in srcinfo

    deb = DEB_SCRIPT.read_text(encoding='utf-8')
    for package in ('wit', 'libarchive-tools'):
        assert package in deb, 'build-deb.sh does not depend on %s' % package


def test_packaging_no_longer_builds_or_installs_the_vendored_helpers():
    '''四个 vendored 目录已删除，三个打包入口都不能再引用它们。'''
    retired = ('libwbfs_binding', 'wbfs_file_2.9', 'unrar-nonfree',
               'wiimms-wbfs-tool')
    for directory in retired:
        assert not (ROOT / directory).exists(), (
            '%s must not be shipped any more' % directory)

    pkgbuild = PKGBUILD.read_text(encoding='utf-8')
    makefile = MAKEFILE.read_text(encoding='utf-8')
    deb = DEB_SCRIPT.read_text(encoding='utf-8')
    for source in (pkgbuild, makefile, deb):
        for directory in retired:
            assert directory not in source, (
                'still references the removed helper sources: %s' % directory)
    for helper in ('wiithon_wrapper', 'wiithon_unrar', 'wiithon_wbfs_file',
                   'wiithon_wwt', 'wiithon_wdf2iso', 'wiithon_iso2wdf'):
        assert helper not in pkgbuild, 'PKGBUILD still installs %s' % helper
        assert helper not in deb, 'build-deb.sh still installs %s' % helper
