#!/usr/bin/env python3
"""Translate the Flight section to English (owner 18.11 18:25: «3» = all in English).

    python -B translate.py <overlay folder>          # apply; refuses if anything does not match

Only text inside string literals changes. Every pair must be found exactly `count` times
(default 1) and keep the same placeholders (%d, %s, %.2f, {x}, ${x}); otherwise nothing
is written. The table below is the review material: Russian on the left, English on the right.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLACEHOLDER = re.compile(r'%[-+ 0-9.]*[sdfr%]|\$\{[^}]*\}|\{[^}]*\}')


def load_tables(only=None):
    tables = {}
    for name in sorted(os.listdir(os.path.join(HERE, 'translation'))):
        if name.endswith('.json') and (only is None or name.startswith(only)):
            with open(os.path.join(HERE, 'translation', name), encoding='utf-8') as f:
                for path, pairs in json.load(f).items():
                    tables.setdefault(path, []).extend(pairs)
    return tables


def apply(root, tables):
    problems, out = [], {}
    for path, pairs in tables.items():
        full = os.path.join(root, *path.split('/'))
        with open(full, encoding='utf-8', newline='') as f:
            text = f.read()
        for pair in pairs:
            ru, en = pair[0], pair[1]
            count = pair[2] if len(pair) > 2 else 1
            found = text.count(ru)
            if found != count:
                problems.append('%s: %r found %d times, expected %d' % (path, ru[:60], found, count))
                continue
            if sorted(PLACEHOLDER.findall(ru)) != sorted(PLACEHOLDER.findall(en)):
                problems.append('%s: placeholders differ: %r -> %r' % (path, ru[:60], en[:60]))
                continue
            text = text.replace(ru, en)
        out[full] = text
    if problems:
        for p in problems:
            print('PROBLEM', p)
        return 1
    for full, text in out.items():
        with open(full, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
    print('translated %d files, %d pairs' % (len(out), sum(len(p) for p in tables.values())))
    return 0


if __name__ == '__main__':
    # python translate.py <overlay> [table prefix, e.g. 2_]: the tables were applied one by one
    sys.exit(apply(sys.argv[1], load_tables(sys.argv[2] if len(sys.argv) > 2 else None)))
