#!/usr/bin/env python3
"""repro_A_pg1i.py (17.12.2026, Claude): то же, что ../drone_pkg_pg1h_e6b1_20261215/tests/repro_A_pg1h.py (скрипты аудита repro/A без
изменения сценария), но вместо pg1g/pg1h - pg1h и pg1i. Запуск: /usr/bin/python3 -I -B tests/repro_A_pg1i.py > tests/repro_A_pg1i.out.txt"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(HERE))
REPRO = os.path.join(PROJ, 'audit_shmel_code_20261212', 'repro', 'A')
PG1H = os.path.join(PROJ, 'drone_pkg_pg1h_e6b1_20261215', 'files', 'drone.py')
PG1I = os.path.join(os.path.dirname(HERE), 'files', 'drone.py')
SCRIPTS = ['repro_a_guards.py', 'repro_a_land_own.py', 'repro_a_armed_linkloss.py',
           'verify/v_a05_timeout.py', 'verify/v_a09_throttle.py', 'verify/v_a12_clock.py']
LOADER = r'''
import sys
path, drone = sys.argv[1], sys.argv[2]
src = open(path, encoding='utf-8').read()
src = src.replace("os.path.join(PKG, 'files', 'drone.py')", repr(drone))
src = src.replace("assert hashlib.sha256(open(PG1G, 'rb').read()).hexdigest() == \\\n    '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11', 'not pg1g'", "pass")
assert repr(drone) in src, 'drone.py path not replaced'
sys.dont_write_bytecode = True
exec(compile(src, path, 'exec'), {'__file__': path, '__name__': '__main__'})
'''

for rel in SCRIPTS:
    for label, drone in (('pg1h', PG1H), ('pg1i', PG1I)):
        r = subprocess.run([sys.executable, '-I', '-B', '-c', LOADER, os.path.join(REPRO, rel), drone], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=600)
        print('=== %s на %s (код %d)' % (rel, label, r.returncode))
        print((r.stdout + (('\n' + r.stderr) if r.returncode else '')).rstrip())
    print()
