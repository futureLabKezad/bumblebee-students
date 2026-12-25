#!/usr/bin/env python3
"""control_porcha_pg1i.py (17.12.2026, Claude): контроль на порчу test_pg1i.py - каждая порча копии files/drone.py должна уронить НАЗВАННЫЙ тест.
Запуск: /usr/bin/python3 -I -B tests/control_porcha_pg1i.py"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), 'files', 'drone.py')
TEST = os.path.join(HERE, 'test_pg1i.py')
G = "ref_z = z if z_prev is None else max(z, min(z_prev, z_low))"
SPOILS = [
    ('A-02 снова от цели (как pg1h)', G, "ref_z = z", 'test_a02_descents_of_any_size'),
    ('Б1: опора - отсчёт, прошлая цель забыта', G, "ref_z = z if z_prev is None else max(z, z_low)", 'test_b1_command_starts_above_its_target'),
    ('Б1: ошибочный первый отсчёт поднимает предел', G, "ref_z = z if z_prev is None else max(z, min(z_prev, z_low) if z_low < z_prev else z_low)",
     'test_b1_glitch_at_the_first_sample'),
    ('цель забыта (только прошлая цель и отсчёты)', G, "ref_z = z if z_prev is None else min(z_prev, z_low)", 'test_climb_command_overshoot_same_as_pg1h'),
    ('С1: опора не опускается за дроном', "            z_low = t.z if z_low is None else min(z_low, t.z)   # pg1i (A-02)\n",
     "            z_low = t.z if z_low is None else z_low   # pg1i (A-02)\n", 'test_climb_during_descent_lands_above_the_lowest_point'),
    ('запас ослаблен 0,6 -> 0,9', "if frame_id == 'map' and t.z > ref_z + 0.6:", "if frame_id == 'map' and t.z > ref_z + 0.9:",
     'test_level_flight_climb_same_as_pg1h'),
    ('прошлой цели нет - опора по отсчёту', G, "ref_z = max(z, z_low) if z_prev is None else max(z, min(z_prev, z_low))",
     'test_unknown_previous_target_is_pg1h'),
    ('move в body не забывает цель', "    _last_map_target_z = float(z) if frame_id == 'map' and z == z else None\n",
     "    _last_map_target_z = float(z) if z == z else None\n", 'test_body_move_and_disarm_forget_the_target'),
    ('разоружение не забывает цель', "        _last_map_target_z = None   # pg1i (A-02): the next flight starts without a previous target\n", "",
     'test_body_move_and_disarm_forget_the_target'),
    ('отказанная команда стирает прошлую цель',
     "        _node.get_logger().error('Navigate failed: ' + res.message)\n        return False\n    # pg1i (A-02)",
     "        _node.get_logger().error('Navigate failed: ' + res.message)\n        _last_map_target_z = None\n        return False\n    # pg1i (A-02)",
     'test_refused_command_keeps_the_previous_target'),
    ('другой порог задет заодно', 'PILOT_RC_STICK_US = 150 ', 'PILOT_RC_STICK_US = 450 ', 'test_whole_pg1h_suite_on_pg1i'),
]


def main():
    s = open(SRC, encoding='utf-8').read()
    bad = 0
    with tempfile.TemporaryDirectory() as td:
        for k, (name, a, b, want) in enumerate(SPOILS, 1):
            if s.count(a) != 1:
                print('ПОРЧА %d «%s»: строка найдена %d раз (нужно 1) - контроль не годится' % (k, name, s.count(a))); bad += 1; continue
            t = s.replace(a, b)
            p = os.path.join(td, 'd%d.py' % k)
            open(p, 'w', encoding='utf-8').write(t)
            r = subprocess.run([sys.executable, '-I', '-B', TEST, '-k', want], capture_output=True, text=True,
                               env=dict(os.environ, PG1I_DRONE_PY=p), stdin=subprocess.DEVNULL, timeout=900)
            out = r.stdout + r.stderr
            ok = bool(r.returncode) and any(l.startswith(('FAIL: ' + want, 'ERROR: ' + want)) for l in out.split('\n'))
            print('ПОРЧА %d «%s»: %s' % (k, name, 'поймана (%s)' % want if ok else 'НЕ ПОЙМАНА нужным тестом ' + want))
            bad += 0 if ok else 1
    r = subprocess.run([sys.executable, '-I', '-B', TEST], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=900)
    print('БЕЗ ПОРЧИ: ' + ('тесты проходят' if r.returncode == 0 else 'ТЕСТЫ ПАДАЮТ') + ' | ' + ' '.join((r.stdout + r.stderr).strip().split('\n')[-3:]))
    bad += 0 if r.returncode == 0 else 1
    print('ИТОГ: порч %d, не поймано %d' % (len(SPOILS), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
