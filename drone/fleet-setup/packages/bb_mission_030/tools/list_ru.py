#!/usr/bin/env python3
"""READ ONLY: lists the Russian texts of the Python files given (string literals only, comments
and docstrings are left out) -- the material for a translation table.
    python -B list_ru.py <dir> [<dir>...]"""
import io
import os
import re
import sys
import tokenize

RU = re.compile('[А-Яа-яЁё]')


def literals(path):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    prev = None
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.STRING and RU.search(tok.string):
            doc = prev is None or prev.type in (tokenize.INDENT, tokenize.NEWLINE, tokenize.DEDENT, tokenize.NL) \
                and tok.string.lstrip('rRbBuU').startswith(('"""', "'''"))
            if not doc:
                yield tok.start[0], tok.string
        if tok.type not in (tokenize.COMMENT, tokenize.NL):
            prev = tok


if __name__ == '__main__':
    for root in sys.argv[1:]:
        for dirpath, _, files in os.walk(root):
            for name in sorted(files):
                if name.endswith('.py'):
                    p = os.path.join(dirpath, name)
                    rows = list(literals(p))
                    if rows:
                        print('=====', os.path.relpath(p, root).replace(os.sep, '/'), len(rows))
                        for line, s in rows:
                            print('%4d %s' % (line, s))
