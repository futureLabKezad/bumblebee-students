#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""control_armed_read.py (Claude, chat GCS on the Mac, 04.12.2026): CONTROL of tests/test_armed_read.py (rule 10: a test proves something only if
it fails when the thing is broken). Each spoil: one edit in a COPY of pi/ (the package is not touched), then test_armed_read.py on that copy
(BBM_ARMED_PI_DIR) -- it must fail; the unspoiled copy must pass.
    python3 -B tests/control_armed_read.py       ->  "SPOILS CAUGHT n of m"
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PI = os.path.join(os.path.dirname(HERE), 'pi')
GREP = "a=$(printf '%s\\n' \"$ra\" | grep -m1 -xE 'true|false')"
RAW_TR = "| LC_ALL=C tr -c '[:print:]\\n' '?' | tr '\\n' '|')]\""
# (file, was, becomes, what it means); every 'was' must be found exactly once in that file
SPOILS = [
    ('bbm_stage.sh', GREP, "a=$(printf '%s\\n' \"$ra\" | head -1)", 'stage: the old head -1 again (the line «A message was lost!!!» is taken)'),
    ('bbm_stage.sh', GREP, "a=$(printf '%s\\n' \"$ra\" | grep -m1 -E 'true|false')", 'stage: without -x (a line that only contains true/false counts)'),
    ('bbm_stage.sh', GREP, "a=$(printf '%s\\n' \"$ra\" | grep -xE 'true|false' | tail -1)", 'stage: the LAST value counts, not the first'),
    ('bbm_stage.sh', GREP, "a=$(printf '%s\\n' \"$ra\" | grep -xE 'true|false' | sort | head -1)", 'stage: false wins over true in one answer'),
    ('bbm_stage.sh', '    [ -n "$a" ] || a=unknown\n', '    [ -n "$a" ] || a=false\n', 'stage: an unclear answer counts as NOT armed'),
    ('bbm_stage.sh', "| tr -d ' \\r' | tr 'A-Z' 'a-z')\n    a=", "| tr -d ' \\r')\n    a=", 'stage: False/True as ros2 prints them are not understood'),
    ('bbm_stage.sh', RAW_TR, "| LC_ALL=C tr -c '[:print:]\\n' '?')]\"", 'stage: the raw answer goes out in several lines (a line could look like BBM_STAGE_OK)'),
    ('bbm_stage.sh', RAW_TR, "| tr '\\n' '|')]\"", 'stage: control characters of the raw answer go to the window and the log'),
    ('bbm_stage.sh', "nothing changed\"; exit 13; }", "nothing changed\"; exit 0; }", 'stage: the refusal does not stop the script'),
    ('bbm_check.sh', GREP, "a=$(printf '%s\\n' \"$ra\" | head -1)", 'check: the old head -1 again'),
    ('bbm_check.sh', '    [ -n "$a" ] || a=unknown\n', '    [ -n "$a" ] || a=false\n', 'check: an unclear answer is shown as NOT armed'),
    ('bbm_check.sh', '    [ "$a" = false ] || echo "BBM_ARMED_RAW', '    [ "$a" = true ] || echo "BBM_ARMED_RAW', 'check: no raw answer when it is unclear'),
    ('bbm_rollback.sh', GREP, "a=$(printf '%s\\n' \"$ra\" | head -1)", 'rollback: the old head -1 again'),
    # rollback without -x is no spoil: its own case turns anything but exactly true/false into unknown (two guards)
    ('bbm_rollback.sh', GREP, "a=$(printf '%s\\n' \"$ra\" | grep -xE 'true|false' | tail -1)", 'rollback: the LAST value counts, not the first'),
    ('bbm_rollback.sh', "    case \"$a\" in false | true) echo \"$a\" ;; *) echo unknown ;; esac\n", "    echo \"${a:-false}\"\n",
     'rollback: an unclear answer counts as NOT armed'),
    ('bbm_rollback.sh', "the flight stack must run for that), nothing changed\"\n    exit 13", "the flight stack must run for that), nothing changed\"\n    exit 0",
     'rollback: the refusal does not stop the script'),
]


def run(pi_dir):
    r = subprocess.run([sys.executable, '-B', os.path.join(HERE, 'test_armed_read.py')], capture_output=True, text=True,
                       env=dict(os.environ, BBM_ARMED_PI_DIR=pi_dir, PYTHONDONTWRITEBYTECODE='1'), timeout=600)
    v = [x for x in r.stderr.splitlines() if x.startswith('OK') or x.startswith('FAILED')]
    return r.returncode, (v[-1] if v else r.stderr.strip()[-200:])


def main():
    base = tempfile.mkdtemp(prefix='bbm_armed_control_')
    caught = bad = 0
    for i, (fn, was, becomes, what) in enumerate(SPOILS):
        d = os.path.join(base, '%02d' % i)
        shutil.copytree(PI, d)
        p = os.path.join(d, fn)
        with open(p, encoding='utf-8') as f:
            s = f.read()
        if s.count(was) != 1:
            print('NOT APPLIED %02d %s (found %d times)' % (i, what, s.count(was)), flush=True)
            bad += 1
            continue
        with open(p, 'w', encoding='utf-8', newline='\n') as f:
            f.write(s.replace(was, becomes))
        code, tail = run(d)
        ok = code != 0 and tail.startswith('FAILED')
        caught += ok
        print(('CAUGHT     %02d %s' if ok else 'NOT CAUGHT %02d %s   [' + tail + ']') % (i, what), flush=True)
    d = os.path.join(base, 'clean')
    shutil.copytree(PI, d)
    code, tail = run(d)
    print('control: the unspoiled copy - ' + ('passes' if code == 0 else 'FAILS: ' + tail))
    print('SPOILS CAUGHT %d of %d (copies in %s, kept)' % (caught, len(SPOILS), base))
    return 0 if caught == len(SPOILS) and not bad and code == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
