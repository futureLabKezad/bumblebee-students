#!/usr/bin/env python3
"""controls.py (Claude, 26.11.2026): the tests must notice a spoiled package. Each control copies the package (with the tests) to a scratch folder,
spoils ONE thing, and runs the named tests: they must FAIL (a control that passes means the tests do not guard that thing).
Run in WSL:  nice -n 19 python3 -B tests/controls.py"""
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
BASE = '/mnt/c/Users/User/AppData/Local/Temp/floor_pkg_ctl_%d' % int(time.time())

CONTROLS = [
    # (name, file, old text, new text, tests that must fail)
    ('install: no service check', 'pi/floor_install.sh', 'inactive|failed) ;; *) stop "служба bumblebee запущена', 'inactive|failed|active) ;; *) stop "служба bumblebee запущена', ['D_Install.test_refusals_before_any_change']),
    ('install: running stack allowed', 'pi/floor_install.sh', '*mavros_node*|*aruco_detect*|*vpe_fix*|*floor_frame*) run=', '*nothing_here*) run=', ['D_Install.test_refusals_before_any_change']),
    ('install: foreign "before" allowed', 'pi/floor_install.sh', '[ "$nold" -eq "$n" ] && [ "$nbad" -eq 0 ] || stop', 'true || stop', ['D_Install.test_refusals_before_any_change']),
    ('install: no backup copy of the old file', 'pi/floor_install.sh', 'cp -p "$f" "$BK/old/$rel"', 'true', ['D_Install.test_install_ok_and_idempotent', 'D_Install.test_refusals_before_any_change', 'E_Rollback.test_rollback_restores_and_moves_aside']),
    ('install: new file gets the old mode', 'pi/floor_install.sh', 'if [ "$old" = "-" ]; then chmod "$mode" "$tmp"', 'if [ "$old" = "-" ]; then chmod 600 "$tmp"', ['D_Install.test_install_ok_and_idempotent']),
    ('install: no check after the replacement', 'pi/floor_install.sh', 'echo "PF_CHECK $key $rel OK"; else', 'echo "PF_CHECK $key $rel OK"; bad=0; else', ['D_Install.test_partial_then_rollback']),
    ('rollback: deletes instead of moving aside', 'pi/floor_rollback.sh', 'mv "$f" "$RB/moved_$key" || partial "не перенести $rel."', 'rm -f "$f" || partial "не перенести $rel."', ['E_Rollback.test_rollback_restores_and_moves_aside']),
    ('rollback: corrupt backup accepted', 'pi/floor_rollback.sh', '!= "$old" ]; then ok=0; fi', '!= "$old" ]; then ok=1; fi', ['E_Rollback.test_rollback_refusals', 'E_Rollback.test_rollback_takes_the_newest_good_backup']),
    ('rollback: foreign file overwritten', 'pi/floor_rollback.sh', '[ "$nbad" -eq 0 ] || stop "есть файлы ни', 'true || stop "есть файлы ни', ['E_Rollback.test_rollback_refusals']),
    ('check: not read-only (touches a file)', 'pi/floor_check.sh', 'echo "PF_HOST $(hostname)"', 'echo "PF_HOST $(hostname)"; touch "$HOME/.ros/oops"', ['A_Static.test_read_only_scripts_have_no_write_commands', 'F_ReadOnly.test_check_reads_and_changes_nothing']),
    ('node: no armed check', 'pi/floor_node.sh', '[ "$a" = false ] || stop', 'true || stop', ['F_ReadOnly.test_node_refuses_when_armed_or_foreign']),
    ('node: no set +u around ROS setup', 'pi/floor_node.sh', 'set +u   # setup.bash', ':       # setup.bash', ['F_ReadOnly.test_real_ros_setup_sourcing_survives_the_scripts_pattern']),
    ('gate: the owner residual is not required', 'run_floor.ps1', "if ($acRaw.Count -ne 1 -or $acRaw[0] -cne ('ОСТАТОК=' + $ACC) -or $g['ОСТАТОК'] -cne $ACC)", "if ($false)", ['B_Gate.test_gate_ok_and_refusals']),
    ('gate: wrong drone sha accepted', 'run_floor.ps1', "if ($g['DRONE_PY_SHA256'] -cne $SHA.drone_new)", "if ($false)", ['B_Gate.test_gate_ok_and_refusals']),
    ('runner: ground not required in the node verdict', 'run_floor.ps1', "if ($ff['ground'] -cne 'true')", "if ($false)", ['F_ReadOnly.test_node_each_failure_is_reported']),
    ('runner: land_now not required in the node verdict', 'run_floor.ps1', "if ($ff['land_now'] -cne 'false')", "if ($false)", ['F_ReadOnly.test_node_each_failure_is_reported']),
    ('runner: DONE without six OK checks', 'run_floor.ps1', "([regex]::Matches($raw, '(?m)^PF_CHECK .* OK\\s*$')).Count -eq $rows.Count", '$true', ['G_Verdicts.test_refused_partial_and_unknown_verdicts']),
    ('runner: table without the CMakeLists row', 'run_floor.ps1', "    @('cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', $SHA.cmake_old, $SHA.cmake_new, 'cmake', '-')\n", '', ['C_Substitution.test_generated_scripts']),
    ('cmd: a parenthesis in the final echo of 71', '71_ustanovka_floor_e6b1.cmd', 'перезагрузить дрон, он не взведён и винты сняты, потом 73.', 'перезагрузить дрон (не взведён, винты сняты), потом 73.', ['H_Cmd.test_every_final_block_parses_and_returns_the_code']),
    ('node: status parsed as YAML only', 'pi/floor_node.sh', 'body = raw.split("\\n---")[0].strip()', 'body = raw.strip()', ['F_ReadOnly.test_node_good']),
    ('node: connection not required', 'pi/floor_node.sh', '[ "$c" = true ] && [ "$a" = false ] || stop', '[ "$a" = false ] || stop', ['F_ReadOnly.test_node_refuses_without_connection']),
    ('runner: install allowed on any target', 'run_floor.ps1', "if ($TGT.Name -cne 'bumblebee-e6b1' -or $TGT.Ip -cne '192.0.2.21')", "if ($false)", []),   # no test can change target.conf: documented, not a control
]


def run_tests(root, tests, sb, homes):
    env = dict(os.environ, FLOOR_TEST_SB=sb, FLOOR_TEST_HOMES=homes, PYTHONDONTWRITEBYTECODE='1')
    r = subprocess.run(['python3', '-B', '-W', 'ignore', os.path.join(root, 'tests', 'test_floor_package.py')] + tests, capture_output=True, text=True, env=env)
    return r.returncode, (r.stdout + r.stderr)


def main():
    os.makedirs(BASE)
    only = sys.argv[1:]
    bad = 0
    for i, (name, rel, old, new, tests) in enumerate(CONTROLS):
        if only and not any(o in name for o in only):
            continue
        if not tests:
            print('SKIP  %s (no test can reach it)' % name)
            continue
        root = os.path.join(BASE, 'c%02d' % i)
        shutil.copytree(PKG, root, ignore=shutil.ignore_patterns('out', '__pycache__'))
        os.makedirs(os.path.join(root, 'out'), exist_ok=True)
        p = os.path.join(root, rel)
        raw = open(p, 'rb').read()
        crlf = b'\r\n' in raw
        text = raw.decode('utf-8-sig')
        t = text.replace('\r\n', '\n') if crlf else text
        if t.count(old) < 1:
            print('BAD   %s: the text to spoil is not in %s' % (name, rel)); bad += 1; continue
        t = t.replace(old, new, 1)
        if crlf:
            t = t.replace('\n', '\r\n')
        open(p, 'wb').write((b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b'') + t.encode('utf-8'))
        rc, out = run_tests(root, tests, os.path.join(BASE, 'sb%02d' % i), os.path.join(BASE, 'homes%02d' % i))
        failed = re.findall(r'(?m)^(?:FAIL|ERROR): (\S+)', out)
        if rc != 0 and failed:
            print('OK    %-48s caught by %s' % (name, ', '.join(sorted(set(failed)))))
        else:
            print('MISS  %-48s the tests did NOT fail' % name); bad += 1
    print('controls missed: %d' % bad)
    print('scratch kept (nothing deleted): ' + BASE)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
