#!/usr/bin/env python3
"""Writes payload/MANIFEST: "<sha256>  <name>" for every file of payload/ (sha256sum format, LF,
sorted). That list IS the package for the drone: the launcher sends exactly these files, the Pi
scripts compare every one, and the approval names the sha256 of this file.
Refuses CRLF line ends (the files run on Linux) and stray files (__pycache__, .pyc).

    python -B make_manifest.py            write payload/MANIFEST and print its sha256
    python -B make_manifest.py --check    only compare with the MANIFEST that is there
"""
import hashlib
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'payload')


def build():
    rows = []
    for dirpath, dirs, files in os.walk(ROOT):
        if '__pycache__' in dirs or any(f.endswith('.pyc') for f in files):
            sys.exit('stray Python cache under %s: remove it first' % dirpath)
        for name in files:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, ROOT).replace(os.sep, '/')
            if rel == 'MANIFEST':
                continue
            with open(full, 'rb') as f:
                raw = f.read()
            if b'\r' in raw:
                sys.exit('%s has CR line ends: it runs on Linux, save it with LF' % rel)
            if ' ' in rel:
                sys.exit('%s: no spaces in names' % rel)
            rows.append((rel, hashlib.sha256(raw).hexdigest()))
    rows.sort()
    return ''.join('%s  %s\n' % (sha, rel) for rel, sha in rows).encode('ascii')


if __name__ == '__main__':
    text = build()
    path = os.path.join(ROOT, 'MANIFEST')
    if '--check' in sys.argv:
        with open(path, 'rb') as f:
            same = f.read() == text
        print('MANIFEST %s, sha256 %s, %d files' % ('matches the files' if same else 'DIFFERS from the files',
                                                    hashlib.sha256(text).hexdigest(), text.count(b'\n')))
        sys.exit(0 if same else 1)
    with open(path, 'wb') as f:
        f.write(text)
    print('MANIFEST written: sha256 %s, %d files' % (hashlib.sha256(text).hexdigest(), text.count(b'\n')))
