#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_armed_read.py (Claude, chat GCS on the Mac, 04.12.2026). The «armed» read of the Pi scripts pi/bbm_check.sh, pi/bbm_stage.sh,
pi/bbm_rollback.sh on a REAL drone (the branch without BBM_TEST_ROOT). No drone, no ROS: only `timeout` and `ros2` are replaced (and, for the
stage, the stack import check and `ss`, which are not under test here).

Why: 04.12 on e6b1 the 62 (09:55) and the 61 (10:12) refused with armed=amessagewaslost!!!: `ros2 topic echo --once --field armed` printed
"A message was lost!!!" (3 lines, the real form: bench_kit_20261124_r17e_e6b1/out/bench_pi_state_20261125_095749.txt:71-73) BEFORE the value,
and the old `head -1` took that line. Now: the FIRST line that is exactly true|false (any case) counts; anything else is unknown, refused
as before (exit 13 in the stage and the rollback). The blocks are cut out of the scripts themselves, with their own refusal lines.
Lessons of ispravlenie_armed_20261204/ПРОВЕРКА.md: the real 3-line form, True/False as ros2 prints them, true and false in one answer,
the raw line one line without control characters.

    python3 -B tests/test_armed_read.py          (Mac: bash 3.2 + BSD tools; PC/WSL: bash 5 + GNU tools, as on the Pi)
BBM_ARMED_PI_DIR=<folder with the 3 scripts> -- tests/control_armed_read.py runs these tests on spoiled copies.
"""
import os
import subprocess
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PI = os.environ.get('BBM_ARMED_PI_DIR') or os.path.join(os.path.dirname(HERE), 'pi')
BASH = '/bin/bash'
LOST = 'A message was lost!!!\\n\\ttotal count change:1\\n\\ttotal count: 1---\\n'     # the real form, 3 lines
LOST1 = 'A message was lost!!!, total count change: 1, total count: 1\\n'             # in case another ros2 prints it in one line
STUB = ('timeout() { shift; "$@"; }\n'
        'ros2() { case "$*" in *"--field armed "*) printf "%b" "$FA";; esac; }\n'
        'python3() { echo ok; }\n'                     # bbm_stage.sh: the stack imports (not under test)
        'ss() { :; }\n'
        'systemctl() { echo active; }\n'
        'R=\n')


def block(name):
    """The lines of the script from the start of its armed read to its refusal (stage, rollback) or its BBM_ARMED line (check)."""
    with open(os.path.join(PI, name), encoding='utf-8') as f:
        src = f.read().split('\n')
    marks = [k for k, l in enumerate(src) if l.strip().startswith('# BBM_ARMED_READ')]
    assert len(marks) == 1, (name, marks)
    m = marks[0]
    if name == 'bbm_rollback.sh':
        i = max(k for k in range(m) if src[k].startswith('armed_state() {'))
        j = next(k for k in range(m, len(src)) if src[k].startswith('echo "BBM_ARMED $a stack=$stack"'))
    else:
        i = max(k for k in range(m) if src[k] == 'if [ -n "$R" ]; then')
        end = 'echo "BBM_ARMED $a"' if name == 'bbm_check.sh' else '[ "$a" = false ] || { echo "BBM_STOP not_disarmed'
        j = next(k for k in range(m, len(src)) if src[k].startswith(end))
    return '\n'.join(src[i:j + 1])


def run(name, fa):
    body = STUB + block(name) + '\necho BLOCK_PASSED\n'
    r = subprocess.run([BASH, '-c', body], capture_output=True, text=True, env=dict(os.environ, FA=fa), stdin=subprocess.DEVNULL, timeout=30)
    return r.returncode, r.stdout


class Read(unittest.TestCase):
    STOPS = ('bbm_stage.sh', 'bbm_rollback.sh')

    def passes(self, fa):
        for name in ('bbm_check.sh',) + self.STOPS:
            rc, o = run(name, fa)
            lines = o.split('\n')
            self.assertEqual(rc, 0, (name, fa, o))
            self.assertTrue(o.endswith('BLOCK_PASSED\n'), (name, fa, o))
            if name == 'bbm_rollback.sh':
                self.assertIn('BBM_ARMED false stack=active', lines, (name, fa, o))
            if name == 'bbm_check.sh':
                self.assertIn('BBM_ARMED false', lines, (name, fa, o))
            self.assertFalse([l for l in lines if l.startswith('BBM_ARMED_RAW')], (name, fa, o))
            self.assertNotIn('BBM_STOP', o, (name, fa, o))

    def refused(self, fa, want):
        """stage and rollback: refused with their own line and exit 13; check: says BBM_ARMED <want> and the raw answer in one line"""
        outs = {}
        for name in self.STOPS:
            rc, o = run(name, fa)
            lines = o.split('\n')
            self.assertEqual(rc, 13, (name, fa, o))
            self.assertNotIn('BLOCK_PASSED', o, (name, fa))
            self.assertTrue([l for l in lines if l.startswith('BBM_STOP not_disarmed armed=' + want + ' ')], (name, fa, o))
            self.assertFalse([l for l in lines if l.startswith(('BBM_PRECHECK_OK', 'BBM_STAGE_OK', 'BBM_BEGIN_CHANGES'))], (name, fa, o))
            outs[name] = o
        rc, o = run('bbm_check.sh', fa)
        lines = o.split('\n')
        self.assertEqual(rc, 0, (fa, o))
        self.assertIn('BBM_ARMED ' + want, lines, (fa, o))
        raw = [l for l in lines if l.startswith('BBM_ARMED_RAW ')]
        self.assertEqual(len(raw), 1, (fa, o))
        st = [l for l in outs['bbm_stage.sh'].split('\n') if l.startswith('BBM_ARMED_RAW ')]
        self.assertEqual(st, raw, fa)                      # the stage tells the same raw answer before it refuses
        outs['bbm_check.sh'] = o
        return outs

    def test_lost_lines_before_the_value_are_skipped(self):
        for lost in (LOST, LOST1):
            self.passes(lost + 'False\\n---\\n')
            self.passes(lost + lost + 'false\\n---\\n')

    def test_plain_answers_as_ros2_prints_them(self):
        self.passes('False\\n---\\n')
        self.passes('false\\n')
        self.passes(' False \\r\\n---\\n')
        self.passes('WARNING: topic [/mavros/state] does not appear to be published yet\\nFalse\\n---\\n')

    def test_armed_is_refused(self):
        self.refused('True\\n---\\n', 'true')
        self.refused(LOST + 'True\\n---\\n', 'true')
        self.refused('True\\n---\\nFalse\\n---\\n', 'true')          # the FIRST value counts, not the last
        self.refused('TRUE\\n', 'true')

    def test_unclear_answers_are_refused_as_before(self):
        for fa in ('', LOST, LOST + LOST, '---\\n', 'falsey\\n', ' truex\\n', 'armed: False\\n', 'no\\n', 'f\u0430lse\\n',
                   'false\\vx\\n', 'x\\nBBM_PRECHECK_OK armed=false imports=ok port_8766=free systemd=255\\n'):
            self.refused(fa, 'unknown')

    def test_raw_is_one_clean_line(self):
        o = self.refused(LOST, 'unknown')['bbm_check.sh']
        self.assertIn('BBM_ARMED_RAW [amessagewaslost!!!|?totalcountchange:1|?totalcount:1---]', o.split('\n'))
        o = self.refused('x\\033]0;HACKED\\007y\\nBBM_STAGE_OK 1 2 files=23\\n', 'unknown')
        for name, out in o.items():
            self.assertNotIn('\033', out, name)
            self.assertNotIn('\007', out, name)
            self.assertFalse([l for l in out.split('\n') if l.startswith('BBM_STAGE_OK')], (name, out))
        self.assertIn('BBM_ARMED_RAW [x?]0;hacked?y|bbm_stage_ok12files=23]', o['bbm_check.sh'].split('\n'))

    def test_the_test_branch_is_unchanged(self):
        """with BBM_TEST_ROOT (tests on the PC: tests/test_pi_scripts.py) the scripts still read <root>/armed, as before"""
        for name in ('bbm_check.sh', 'bbm_stage.sh', 'bbm_rollback.sh'):
            b = block(name)
            self.assertIn('cat "$R/armed" 2>/dev/null || echo unknown', b, name)
            self.assertEqual(b.count('ros2 topic echo --once --field armed /mavros/state'), 1, name)
            self.assertNotIn('head -1 | tr', b, name)


if __name__ == '__main__':
    unittest.main(verbosity=2)
