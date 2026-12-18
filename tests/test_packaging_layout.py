#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''打包布局回归：Arch 包必须把 Qt 翻译目录装到 ``wiithon_ng`` 旁边。

源码树里有 ``.qm`` 并不代表用户装好的程序能加载它；这里解析
``packaging/arch/PKGBUILD`` 的安装规则，并按同样的目录结构做一次模拟安装。
另外校验 0.4 目录整理后的 ``legacy/`` 与 ``scripts/`` 布局：三个打包入口必须
把两者装到 ``config`` 声明的相对位置。
'''

import os
import subprocess
from pathlib import Path

import config

ROOT = Path(__file__).resolve().parents[1]
PKGBUILD = ROOT / 'packaging' / 'arch' / 'PKGBUILD'
MAKEFILE = ROOT / 'Makefile'
DEB_SCRIPT = ROOT / 'packaging' / 'debian' / 'build-deb.sh'
TRANSLATIONS = ROOT / 'wiithon_ng' / 'translations'
QM_MAGIC = bytes.fromhex('3cb86418')


def _catalogues():
    return sorted(TRANSLATIONS.glob('*.qm'))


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


def test_pkgbuild_installs_the_legacy_package_and_the_scripts():
    source = PKGBUILD.read_text(encoding='utf-8')
    assert 'install -dm755 "${pkgdir}/usr/share/${pkgname}/legacy"' in source
    assert 'install -m644 legacy/*.py' in source
    assert 'chmod 755 "${pkgdir}/usr/share/${pkgname}/legacy/loading.py"' in source
    assert 'install -dm755 "${pkgdir}/usr/share/${pkgname}/scripts"' in source
    assert 'scripts/wiithon_autodetectar.sh' in source
    assert 'install -m755 wiithon_extract.sh' in source


def test_makefile_and_deb_layout_match_the_pkgbuild():
    makefile = MAKEFILE.read_text(encoding='utf-8')
    assert 'cp -a legacy $(DESTDIR)$(PREFIX)/share/wiithon-ng/' in makefile
    assert 'cp -a scripts $(DESTDIR)$(PREFIX)/share/wiithon-ng/' in makefile
    assert 'legacy/loading.py' in makefile
    assert 'scripts/wiithon_autodetectar*.sh' in makefile

    deb = DEB_SCRIPT.read_text(encoding='utf-8')
    assert 'cp -a "$REPO_ROOT/legacy" "$ROOT/usr/share/wiithon-ng/"' in deb
    assert '"$REPO_ROOT"/scripts/wiithon_autodetectar*.sh' in deb
    assert '"$ROOT/usr/share/wiithon-ng/legacy/loading.py"' in deb


def test_config_resolves_the_moved_directories():
    '''``config`` 必须指向 legacy/loading.py 与 scripts/ 下的检测脚本。'''
    assert config.LOADING_APP == str(ROOT / 'legacy' / 'loading.py')
    for name in ('DETECTOR_WBFS', 'DETECTOR_WBFS_LECTOR',
                 'DETECTOR_WBFS_FAT32'):
        path = Path(getattr(config, name))
        assert path.parent == ROOT / 'scripts', path
        assert path.is_file(), path
