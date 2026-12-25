#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_sums.py (Claude, чат GCS на Маке, 01.12.2026) - то же, что tools/make_sums.ps1 ПК, на Python Мака (3.9).
Writes SHA256SUMS.txt: the SHA-256 of every file of this package, in the sha256sum format, UTF-8, LF.
Left out (as make_sums.ps1): work/ and out/, the two files chat 1 writes later (gates/BB_MISSION_PACKAGE.txt,
gates/BB_MISSION_APPROVED.txt), Python caches, SHA256SUMS.txt itself; on the Mac also .DS_Store (Finder) outside payload/.
Order: as Sort-Object FullName of Windows PowerShell (word sort: case and '-' ignored, punctuation before digits before
letters), so that the PC's make_sums.ps1 -Check accepts the same file.
    /usr/bin/python3 -I tools/make_sums.py            write the file (the old one goes to work/, not deleted), print its sha256
    /usr/bin/python3 -I tools/make_sums.py --check    only compare; exit 1 if the package differs
"""
import datetime
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'SHA256SUMS.txt')
SKIP_FILES = ('SHA256SUMS.txt', 'gates/BB_MISSION_APPROVED.txt', 'gates/BB_MISSION_PACKAGE.txt')
# punctuation in the order of the Windows word sort (NLS); '-' and "'" are ignored there
PUNCT = " !\"#$%&()*,./:;?@[\\]^_`{|}~+<=>"


def sort_key(rel):
    """Sort-Object FullName (Windows PowerShell 5.1, culture compare) on 'C:\\...\\<rel with backslashes>'."""
    key = []
    for c in rel.replace('/', '\\').lower():
        if c in "-'":
            continue
        if c in PUNCT:
            key.append((0, PUNCT.index(c), ''))
        elif c.isdigit():
            key.append((1, 0, c))
        else:
            key.append((2, 0, c))
    return key


def listed():
    rows = []
    for dirpath, dirs, files in os.walk(ROOT):
        for f in files:
            rel = os.path.relpath(os.path.join(dirpath, f), ROOT).replace(os.sep, '/')
            low = rel.lower()
            if low.startswith('work/') or low.startswith('out/') or rel in SKIP_FILES or '/__pycache__/' in '/' + low:
                continue
            if f == '.DS_Store' and not rel.startswith('payload/'):
                continue
            rows.append(rel)
    rows.sort(key=sort_key)
    return rows


def text():
    lines = []
    for rel in listed():
        with open(os.path.join(ROOT, rel), 'rb') as f:
            lines.append(hashlib.sha256(f.read()).hexdigest() + '  ' + rel)
    return ('\n'.join(lines) + '\n').encode('utf-8'), len(lines)


if __name__ == '__main__':
    t, n = text()
    if '--check' in sys.argv:
        have = open(OUT, 'rb').read() if os.path.exists(OUT) else b''
        if have.startswith(b'\xef\xbb\xbf'):
            have = have[3:]
        if have == t:
            print('SHA256SUMS.txt matches the package: %d files, its sha256 %s' % (n, hashlib.sha256(open(OUT, 'rb').read()).hexdigest()))
            sys.exit(0)
        print('SHA256SUMS.txt DIFFERS from the package (run tools/make_sums.py after the last edit)')
        sys.exit(1)
    if os.path.exists(OUT):
        aside = os.path.join(ROOT, 'work', 'mac_20261201')
        os.makedirs(aside, exist_ok=True)
        os.replace(OUT, os.path.join(aside, 'SHA256SUMS.txt.before_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S')))
    with open(OUT, 'xb') as f:
        f.write(t)
    print('SHA256SUMS.txt: %d files, its sha256 %s' % (n, hashlib.sha256(t).hexdigest()))
