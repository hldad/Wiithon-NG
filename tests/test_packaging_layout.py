#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''打包布局回归：Arch 包必须把 Qt 翻译目录装到 ``wiithon_ng`` 旁边。

源码树里有 ``.qm`` 并不代表用户装好的程序能加载它；这里解析
``packaging/arch/PKGBUILD`` 的安装规则，并按同样的目录结构做一次模拟安装。
'''

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKGBUILD = ROOT / 'packaging' / 'arch' / 'PKGBUILD'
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
