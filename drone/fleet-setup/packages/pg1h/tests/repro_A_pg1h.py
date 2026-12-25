#!/usr/bin/env python3
"""repro_A_pg1h.py (15.12.2026, Claude): воспроизведения аудита audit_shmel_code_20261212/repro/A (и repro/A/verify) - те же скрипты
без изменений сценария, сначала на pg1g (как в аудите), потом на pg1h: в тексте скрипта меняется только путь к drone.py
(и снимается сверка sha pg1g). Скрипты аудита не трогаются, ничего не пишется в их папки (-B, sys.dont_write_bytecode).
Запуск: /usr/bin/python3 -I -B tests/repro_A_pg1h.py > tests/repro_A_pg1h.out.txt"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
REPRO = os.path.join(PROJ, 'audit_shmel_code_20261212', 'repro', 'A')
PG1H = os.path.join(os.path.dirname(HERE), 'files', 'drone.py')
SCRIPTS = ['repro_a_guards.py', 'repro_a_land_own.py', 'repro_a_armed_linkloss.py',
           'verify/v_a05_timeout.py', 'verify/v_a09_throttle.py', 'verify/v_a12_clock.py']
LOADER = r'''
import sys
path, pg1h = sys.argv[1], sys.argv[2]
src = open(path, encoding='utf-8').read()
if pg1h:
    src = src.replace("os.path.join(PKG, 'files', 'drone.py')", repr(pg1h))
    src = src.replace("assert hashlib.sha256(open(PG1G, 'rb').read()).hexdigest() == \\\n    '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11', 'not pg1g'", "pass")
    assert repr(pg1h) in src, 'drone.py path not replaced'
sys.dont_write_bytecode = True
exec(compile(src, path, 'exec'), {'__file__': path, '__name__': '__main__'})
'''


def main():
    for rel in SCRIPTS:
        path = os.path.join(REPRO, rel)
        for label, arg in (('pg1g', ''), ('pg1h', PG1H)):
            r = subprocess.run([sys.executable, '-I', '-B', '-c', LOADER, path, arg], capture_output=True, text=True,
                               stdin=subprocess.DEVNULL, timeout=600)
            print('=== %s на %s (код %d)' % (rel, label, r.returncode))
            print((r.stdout + (('\n' + r.stderr) if r.returncode else '')).rstrip())
        print()


if __name__ == '__main__':
    main()
