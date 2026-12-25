#!/usr/bin/env python3
"""make_pg1i.py (17.12.2026, Claude, сессия «шаг 3 плана исправлений»): drone.py pg1i = pg1h (ebf11068, проверен: ГОДЕН К ШАГУ УСТАНОВКИ)
+ ОДНА правка A-02 (аудит 12-15.12, audit_shmel_code_20261212/ОТЧЁТ.md). Решение владельца 17.12: «Да, исправить»
(через рабочий чат).

A-02: сторож «убегание вверх» в navigate_wait сравнивал высоту с ЦЕЛЬЮ команды: t.z > z + 0.6. Спуск больше 0,6 м одной командой
(fly_to вниз на 0,8 м) поэтому сразу считался «убеганием» и сажал дрон. Доказано: аудит repro/A (A1), Gazebo на ПК 17.12, прогон 3,
a02 три из трёх («Altitude overshoot: z=1.16 > target 0.37 +0.6», z=1.20/0.42, z=1.15/0.38).
Правило pg1i (ред. 2, после независимой проверки: Б1 ред. 1 - на одной высоте после ухода оценки вверх предел поднимался):
предел - 0,6 м над БОЛЬШЕЙ из двух высот: цель команды и МЕНЬШЕЕ из (цель прошлой команды в 'map'; самая низкая свежая высота этой
команды). Цель прошлой команды неизвестна (первая команда полёта в этом процессе, или после move в 'body') - как pg1h. Подъём и полёт
на одной высоте - ровно pg1h; спуск проходит; набор высоты на 0,6 м над самой низкой точкой спуска сажает. Запас 0,6 м тот же.

Пишет files/drone.py рядом (новый файл; существующий не перезаписывает). build(text) используют тесты."""
import hashlib
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', '..', 'drone_pkg_pg1h_e6b1_20261215', 'files', 'drone.py')
OUT = os.path.join(HERE, 'drone.py')
SHA_PG1H = 'ebf1106831a3c5a4389c564278499b0bcb29e11c735d6bf7fd43a98855306608'

EDITS = [
    ('A-02 global',
     "_LEASE_SUB_WAIT_S = 3.0        # pg1h (A-01): how long a takeoff waits for simple_offboard's script-lease subscription\n",
     "_LEASE_SUB_WAIT_S = 3.0        # pg1h (A-01): how long a takeoff waits for simple_offboard's script-lease subscription\n"
     "_last_map_target_z = None      # pg1i (A-02): z of the last accepted navigate_wait target in 'map' (None: unknown; cleared on disarm)\n"),
    ('A-02 disarm clears',
     "    global _floor_land_pending, _floor_land_try_t, _kill_seen, _fcu_armed_link_up, _flight_seq   # pg1h\n",
     "    global _floor_land_pending, _floor_land_try_t, _kill_seen, _fcu_armed_link_up, _flight_seq   # pg1h\n"
     "    global _last_map_target_z   # pg1i\n"),
    ('A-02 disarm clears 2',
     "        _auto_arm_ok_t = None\n        _vision_arm_t = None   # r2g (S4)\n",
     "        _auto_arm_ok_t = None\n        _last_map_target_z = None   # pg1i (A-02): the next flight starts without a previous target\n"
     "        _vision_arm_t = None   # r2g (S4)\n"),
    ('A-02 navigate_wait global',
     "    global _vision_abort\n    _init()\n    _raise_if_killed(phase)   # pg1h (A-06)\n",
     "    global _vision_abort, _last_map_target_z\n    _init()\n    _raise_if_killed(phase)   # pg1h (A-06)\n"),
    ('A-02 previous target',
     "    if not res.success:\n"
     "        _node.get_logger().error('Navigate failed: ' + res.message)\n"
     "        return False\n"
     "\n"
     "    # r2jv11m3fl3b:",
     "    if not res.success:\n"
     "        _node.get_logger().error('Navigate failed: ' + res.message)\n"
     "        return False\n"
     "    # pg1i (A-02): the setpoint before this command (None: unknown -- the first command of a flight in this process, or one\n"
     "    # after a 'body' move); from now on this command's target is the setpoint\n"
     "    z_prev = _last_map_target_z\n"
     "    _last_map_target_z = float(z) if frame_id == 'map' and z == z else None\n"
     "\n"
     "    # r2jv11m3fl3b:"),
    ('A-02 lowest height variable',
     "    settled = 0        # F7: successive samples within tolerance below settle_speed\n",
     "    settled = 0        # F7: successive samples within tolerance below settle_speed\n"
     "    z_low = None       # pg1i (A-02): the lowest fresh z of this command\n"),
    ('A-02 lowest height sample',
     "        if telem_stale < 0.2 and not (math.isnan(t.x) or math.isnan(t.y) or math.isnan(t.z)):\n",
     "        if telem_stale < 0.2 and not (math.isnan(t.x) or math.isnan(t.y) or math.isnan(t.z)):\n"
     "            z_low = t.z if z_low is None else min(z_low, t.z)   # pg1i (A-02)\n"),
    ('A-02 guard',
     "            # Upper-altitude runaway guard (symmetric to the below-ground check\n"
     "            # above): a slow upward EKF drift never trips the 3 m/s jump guard.\n"
     "            if frame_id == 'map' and t.z > z + 0.6:\n"
     "                _vision_abort = True\n"
     "                _node.get_logger().error(\n"
     "                    'Altitude overshoot: z=%.2f > target %.2f +0.6 -- runaway '\n"
     "                    'climb, landing' % (t.z, z))\n",
     "            # Upper-altitude runaway guard (symmetric to the below-ground check\n"
     "            # above): a slow upward EKF drift never trips the 3 m/s jump guard.\n"
     "            # pg1i (A-02, owner 17.12 «Да, исправить»): pg1h compared with the target only, so a descent of more than 0.6 m in\n"
     "            # one command was a \"runaway climb\" from its first sample (Gazebo PC 17.12, a02 3/3). Now the reference is the\n"
     "            # HIGHER of the target and the LOWER of (the previous setpoint, the lowest fresh z of this command): a descent\n"
     "            # passes; it is never below the target (never stricter than pg1h); for a climb or level flight it is the target\n"
     "            # (the previous setpoint is not higher), so exactly pg1h; a measured z above the setpoint (EKF drift, a glitch, NaN\n"
     "            # at the start) never raises it. Previous setpoint unknown: the target, as pg1h. The margin 0.6 m is the same.\n"
     "            ref_z = z if z_prev is None else max(z, min(z_prev, z_low))\n"
     "            if frame_id == 'map' and t.z > ref_z + 0.6:\n"
     "                _vision_abort = True\n"
     "                _node.get_logger().error(\n"
     "                    'Altitude overshoot: z=%.2f > %.2f +0.6 (target %.2f, previous target %s) -- runaway '\n"
     "                    'climb, landing' % (t.z, ref_z, z, 'unknown' if z_prev is None else '%.2f' % z_prev))\n"),
]


def build(text):
    """pg1h text -> pg1i text. Every replaced string occurs exactly once at its turn."""
    for name, old, new in EDITS:
        n = text.count(old)
        assert n == 1, '%s: found %d times' % (name, n)
        text = text.replace(old, new)
    return text


def main():
    raw = open(SRC, 'rb').read()
    assert hashlib.sha256(raw).hexdigest() == SHA_PG1H, 'base is not pg1h ebf11068'
    s = build(raw.decode('utf-8'))
    assert not os.path.lexists(OUT), 'files/drone.py already exists - not overwriting'
    with open(OUT, 'xb') as f:
        f.write(s.encode('utf-8'))
    print('pg1i drone.py', hashlib.sha256(s.encode('utf-8')).hexdigest())


if __name__ == '__main__':
    main()
