#!/usr/bin/python3
# -*- coding: utf-8 -*-

'''Genera ``.SRCINFO`` a partir de ``PKGBUILD`` sin necesidad de makepkg.

``makepkg --printsrcinfo`` es la fuente de verdad, pero el equipo tambien
empaqueta desde Debian, donde no existe.  Este script reproduce el orden de
campos de ``scripts/libmakepkg/srcinfo.sh.in`` (pacman) para las construcciones
que usa este PKGBUILD: variables simples y arrays, sin paquetes divididos.

Uso:
    python3 packaging/arch/make-srcinfo.py            # imprime en stdout
    python3 packaging/arch/make-srcinfo.py --write    # actualiza .SRCINFO
    python3 packaging/arch/make-srcinfo.py --check    # falla si esta obsoleto
'''

import argparse
import re
import shlex
import sys
from pathlib import Path

ARCH_DIR = Path(__file__).resolve().parent
PKGBUILD = ARCH_DIR / 'PKGBUILD'
SRCINFO = ARCH_DIR / '.SRCINFO'

# Orden exacto de srcinfo_write_global() en pacman.
SINGLEVALUED = ('pkgdesc', 'pkgver', 'pkgrel', 'epoch', 'url', 'install',
                'changelog')
MULTIVALUED = ('arch', 'groups', 'license', 'checkdepends', 'makedepends',
               'depends', 'optdepends', 'provides', 'conflicts', 'replaces',
               'noextract', 'options', 'backup', 'source', 'validpgpkeys',
               'md5sums', 'sha1sums', 'sha224sums', 'sha256sums', 'sha384sums',
               'sha512sums', 'b2sums')

_ASSIGNMENT = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)=(.*)$')


def _is_balanced(text):
    '''Indica si los parentesis de ``text`` estan cerrados fuera de comillas.'''
    depth = 0
    quote = None
    escaped = False
    for char in text:
        if escaped:
            escaped = False
            continue
        if char == '\\' and quote != "'":
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = None
            continue
        if char in '"\'':
            quote = char
        elif char == '(':
            depth += 1
        elif char == ')':
            depth -= 1
    return depth <= 0


def _logical_lines(text):
    r'''Une continuaciones con ``\`` y valores de array repartidos en lineas.'''
    pending = ''
    for raw in text.splitlines():
        line = raw.strip()
        if not pending and (not line or line.startswith('#')):
            continue
        if line.endswith('\\'):
            pending += line[:-1] + ' '
            continue
        pending += line
        if pending.count('(') or pending.count(')'):
            if not _is_balanced(pending):
                pending += ' '
                continue
        yield pending
        pending = ''
    if pending.strip():
        yield pending


def _scalar(value):
    parts = shlex.split(value)
    return ' '.join(parts)


def _array(value):
    inner = value.strip()[1:-1]
    return shlex.split(inner)


_REFERENCE = re.compile(r'\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)')


def _expand(value, data):
    '''Sustituye referencias simples a variables ya declaradas.'''
    def replace(match):
        name = match.group(1) or match.group(2)
        referred = data.get(name)
        if isinstance(referred, str):
            return referred
        if isinstance(referred, list) and referred:
            return referred[0]
        return match.group(0)

    return _REFERENCE.sub(replace, value)


def parse_pkgbuild(text):
    '''Devuelve las variables declaradas en el PKGBUILD, ya expandidas.'''
    data = {}
    for line in _logical_lines(text):
        match = _ASSIGNMENT.match(line)
        if not match:
            continue
        name, value = match.group(1), match.group(2).strip()
        if value.startswith('(') and value.endswith(')'):
            data[name] = _array(value)
        elif value:
            data[name] = _scalar(value)

    for name, value in data.items():
        if isinstance(value, list):
            data[name] = [_expand(item, data) for item in value]
        else:
            data[name] = _expand(value, data)
    return data


def _write_attr(lines, name, values):
    for value in values:
        lines.append('\t%s = %s' % (name, value))


def generate(text):
    '''Devuelve el contenido de ``.SRCINFO`` para el PKGBUILD dado.'''
    data = parse_pkgbuild(text)
    pkgnames = data.get('pkgname') or []
    if isinstance(pkgnames, str):
        pkgnames = [pkgnames]
    pkgbase = data.get('pkgbase') or (pkgnames[0] if pkgnames else '')
    if not pkgbase:
        raise SystemExit('PKGBUILD sin pkgname/pkgbase')

    lines = ['pkgbase = %s' % pkgbase]
    for name in SINGLEVALUED:
        if name in data and not isinstance(data[name], list):
            _write_attr(lines, name, [data[name]])
    for name in MULTIVALUED:
        values = data.get(name)
        if values:
            _write_attr(lines, name, values)

    for pkgname in pkgnames:
        lines.append('')
        lines.append('pkgname = %s' % pkgname)

    return '\n'.join(lines) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--write', action='store_true',
                       help='sobrescribe .SRCINFO con el resultado')
    group.add_argument('--check', action='store_true',
                       help='sale con error si .SRCINFO no coincide')
    args = parser.parse_args(argv)

    generated = generate(PKGBUILD.read_text(encoding='utf-8'))
    if args.write:
        SRCINFO.write_text(generated, encoding='utf-8')
        return 0
    if args.check:
        current = SRCINFO.read_text(encoding='utf-8')
        if current != generated:
            sys.stderr.write('.SRCINFO esta desactualizado; ejecuta '
                             '%s --write\n' % Path(__file__).name)
            return 1
        return 0
    sys.stdout.write(generated)
    return 0


if __name__ == '__main__':
    sys.exit(main())
