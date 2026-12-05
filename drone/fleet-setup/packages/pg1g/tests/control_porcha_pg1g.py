#!/usr/bin/env python3
"""control_porcha_pg1g.py (05.12.2026, Claude): контроль на порчу test_pg1g.py - каждая порча копии files/drone.py должна уронить названный тест."""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), 'files', 'drone.py')
SUB = "    _node.create_subscription(RCIn, '/mavros/mavros/in', _on_rc_in,"
SPOILS = [
    ('старое имя топика пульта', SUB, "    _node.create_subscription(RCIn, '/mavros/rc/in', _on_rc_in,", 'test_every_process_gets_rc_from_mavros_and_no_stream'),
    ('подписка на пульт убрана', SUB, "    (lambda *a, **k: None)(RCIn, '/mavros/mavros/in', _on_rc_in,", 'test_every_process_gets_rc_from_mavros_and_no_stream'),
    ('поток снова слушается', "    # _on_mavlink_source and RC_STREAM stay only for reference and tests.\n",
     "    # _on_mavlink_source and RC_STREAM stay only for reference and tests.\n    _node.create_subscription(Mavlink, '/uas1/mavlink_source', _on_mavlink_source, QoSProfile(depth=100, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE))\n",
     'test_every_process_gets_rc_from_mavros_and_no_stream'),
    ('пульт в другой обработчик', SUB, "    _node.create_subscription(RCIn, '/mavros/mavros/in', _on_fcu_state,", 'test_every_process_gets_rc_from_mavros_and_no_stream'),
    ('другая QoS пульта', "'/mavros/mavros/in', _on_rc_in, QoSProfile(depth=1,", "'/mavros/mavros/in', _on_rc_in, QoSProfile(depth=5,", 'test_every_process_gets_rc_from_mavros_and_no_stream'),
    ('обработчик пульта не запоминает', 'def _on_rc_in(msg):\n', 'def _on_rc_in(msg):\n    return\n', 'test_stick_takeover_via_mavros_topic'),
    ('заодно изменён порог стика', 'PILOT_RC_STICK_US = 150 ', 'PILOT_RC_STICK_US = 450 ', 'test_pg1g_is_pg1f_plus_two_edits'),
]


def main():
    s = open(SRC, encoding='utf-8').read()
    bad = 0
    with tempfile.TemporaryDirectory() as td:
        for k, (name, a, b, want) in enumerate(SPOILS, 1):
            if s.count(a) != 1:
                print('ПОРЧА %d «%s»: строка не найдена ровно 1 раз - контроль не годится' % (k, name)); bad += 1; continue
            p = os.path.join(td, 'd%d.py' % k)
            open(p, 'w', encoding='utf-8').write(s.replace(a, b))
            r = subprocess.run([sys.executable, '-I', '-B', os.path.join(HERE, 'test_pg1g.py')], capture_output=True, text=True,
                               env=dict(os.environ, PG1G_DRONE_PY=p), stdin=subprocess.DEVNULL, timeout=300)
            hit = any(l.startswith(('FAIL: ' + want, 'ERROR: ' + want)) for l in (r.stdout + r.stderr).split('\n'))
            print('ПОРЧА %d «%s»: %s' % (k, name, 'поймана (%s)' % want if (r.returncode and hit) else 'НЕ ПОЙМАНА нужным тестом ' + want))
            bad += 0 if (r.returncode and hit) else 1
    r = subprocess.run([sys.executable, '-I', '-B', os.path.join(HERE, 'test_pg1g.py')], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)
    print('БЕЗ ПОРЧИ: ' + ('тесты проходят' if r.returncode == 0 else 'ТЕСТЫ ПАДАЮТ')); bad += 0 if r.returncode == 0 else 1
    print('ИТОГ: порч %d, не поймано %d' % (len(SPOILS), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
