#!/usr/bin/env python3
"""Repeats the translation of the mission server on a clean copy and proves that it changed texts
only (the package's payload has moved on since: sandbox, journals). PC only, writes under work/.

    python -B translation_proof.py
1. work/before_translation (the step 6 code as reviewed 17-18.11, Russian) is copied to
   work/translation_proof_<time>/ in the package layout;
2. tools/translation/5_drone.json is applied to the copy (translate.py: every pair must be found
   exactly as many times as the table says);
3. compare_logic.py: with string literals and comments removed the code of every changed file
   must be identical.
"""
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
BEFORE = os.path.join(PKG, 'work', 'before_translation')


def main():
    out = os.path.join(PKG, 'work', 'translation_proof_' + time.strftime('%H%M%S'))
    after_b = os.path.join(out, 'payload', 'opt', 'bb_mission', 'bb_mission')
    shutil.copytree(os.path.join(BEFORE, 'bb_mission'), after_b)
    shutil.copytree(os.path.join(BEFORE, 'tests'), os.path.join(out, 'tests'))
    env = dict(os.environ, PYTHONIOENCODING='utf-8')
    rc = subprocess.call([sys.executable, '-B', os.path.join(HERE, 'translate.py'), out, '5_'], env=env)
    if rc:
        return rc
    rc = 0
    for before, after in ((os.path.join(BEFORE, 'bb_mission'), after_b), (os.path.join(BEFORE, 'tests'), os.path.join(out, 'tests'))):
        rc |= subprocess.call([sys.executable, '-B', os.path.join(HERE, 'compare_logic.py'), before, after], env=env)
    left = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'list_ru.py'), out], env=env, capture_output=True)
    ru = [line for line in left.stdout.decode('utf-8', 'replace').splitlines()
          if line.startswith('=====') and not any(n in line for n in ('codecheck.py', 'bbmap.py'))]
    print('Russian texts left outside codecheck.py / bbmap.py (those two are the app\'s English copies in the package): %d' % len(ru))
    return rc or (1 if ru else 0)


if __name__ == '__main__':
    sys.exit(main())
