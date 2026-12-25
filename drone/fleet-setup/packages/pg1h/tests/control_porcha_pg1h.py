#!/usr/bin/env python3
"""control_porcha_pg1h.py (15.12.2026, Claude): контроль на порчу test_pg1h.py - каждая порча копии files/drone.py должна уронить
НАЗВАННЫЙ тест (не только сверку исходника). Запуск: /usr/bin/python3 -I -B tests/control_porcha_pg1h.py"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), 'files', 'drone.py')
TEST = os.path.join(HERE, 'test_pg1h.py')
SPOILS = [
    ('A-03 флаг «посадка начата» до попытки', "        _floor_land_busy = True\n        _floor_land_try_t = now\n",
     "        _floor_land_busy = True\n        _floor_landing = True\n        _floor_land_try_t = now\n", 'test_a03_refused_attempt_is_retried'),
    ('A-03 новая цель при потерянном поле', "        why = _floor_land_reason()\n        if why is not None:\n            res = srv.Navigate.Response()\n",
     "        why = None\n        if why is not None:\n            res = srv.Navigate.Response()\n", 'test_a03_no_new_target_while_floor_lost'),
    ('A-03 повтора нет', '_FLOOR_LAND_RETRY_S = 2.0 ', '_FLOOR_LAND_RETRY_S = 1e9 ', 'test_a03_watcher_retries_every_2s_until_confirmed'),
    ('A-03 пол вернулся - посадка отменена', 'if why is None and _floor_land_pending is not None and not _floor_landing:', 'if False:',
     'test_a03_floor_back_does_not_cancel_the_landing'),
    ('Н1 подтверждение разоружением ставит флаг', "                return True           # nothing is marked, or the mark would leak into the next flight of this process\n",
     "                _floor_landing = True\n                return True\n", 'test_a03_landing_by_disarm_does_not_leak_into_next_flight'),
    ('Н1 флаг чужого полёта', '                    if _flight_seq == seq:   # still the same flight', '                    if True:',
     'test_a03_disarm_during_confirmation_not_marked'),
    ('Н2 нет проверки перед запросом', "    if _kill_poll() is not None:\n        res = srv.Navigate.Response()\n",
     "    if False:\n        res = srv.Navigate.Response()\n", 'test_a06_kill_race_with_navigate'),
    ('Н2 нет /release после запроса', "    res = _call(_navigate_client, req, timeout=5.0)\n    if _kill_seen is not None:\n        _kill_release()\n",
     "    res = _call(_navigate_client, req, timeout=5.0)\n", 'test_a06_kill_race_with_navigate'),
    ('A-06 тумблер не замечается', '    if k is None or k <= PILOT_RC_KILL_US or', '    if True or k is None or k <= PILOT_RC_KILL_US or',
     'test_a06_kill_in_fly_to_releases_and_ends'),
    ('A-06 /release не зовётся', '        res = _call(_release_client, Trigger.Request(), timeout=3.0, wait=1.0)\n',
     '        res = Trigger.Response()\n', 'test_a06_kill_in_fly_to_releases_and_ends'),
    ('A-06 программа не кончается', '    raise KillSwitchStop(4, text)\n', '    return\n', 'test_a06_kill_in_fly_to_releases_and_ends'),
    ('A-06 после тумблера Pi командует', "    if _kill_poll() is not None:   # pg1h (A-06): seen in this flight -> the pilot's until the disarm\n"
     "        return True, 'RC: ' + _kill_seen\n", '', 'test_a06_bb_mission_broker_sends_nothing'),
    ('A-06 не видно, пока программа спит', '    _kill_poll()   # pg1h (A-06): the kill switch is acted on at once, also while the program sleeps\n', '',
     'test_a06_release_also_while_the_program_sleeps'),
    ('A-06 тумблер, включённый при взводе, считается', '(kb is not None and kb > PILOT_RC_KILL_US)', '(False)',
     'test_a06_switch_on_at_arm_not_counted'),
    ('A-04 land() не помечает', '    _own_auto_land = True\n    try:\n        res = _call(_land_client, Trigger.Request(), timeout=15.0)\n',
     '    try:\n        res = _call(_land_client, Trigger.Request(), timeout=15.0)\n', 'test_a04_land_marks_own'),
    ('A-04 отказ не возвращает прежнее', '    if not res.success:\n        _own_auto_land = before\n    return res\n', '    return res\n',
     'test_a04_refused_land_restores'),
    ('A-12 срок navigate_wait по стене', '    deadline = time.monotonic() + timeout\n    # Catastrophic', '    deadline = time.time() + timeout\n    # Catastrophic',
     'test_a12_navigate_timeout_kept'),
    ('A-12 сторож скачка по стене', '            now = time.monotonic()\n            if last_pos is not None and last_t is not None:',
     '            now = time.time()\n            if last_pos is not None and last_t is not None:', 'test_a12_wall_clock_steps_change_nothing'),
    ('A-14 «упал» без высоты взвода', 'if disarmed and ref_z is not None and (z == z) and z > 0.50', 'if disarmed and (z == z) and z > 0.50',
     'test_a14_no_arm_height_no_false_fall'),
    ('М2 касание ниже 0,20 без высоты взвода = False', 'if disarmed and ref_z is None and not (z == z and z < 0.20):', 'if disarmed and ref_z is None:',
     'test_a14_landed_low_without_arm_height_still_true'),
    ('A-14 снова sys.exit', '            raise LandingNotConfirmed(2, text)\n', '            sys.exit(2)\n', 'test_a14_raises_landing_not_confirmed'),
    ('A-08 обрыв связи = не взведён', '    return bool(_fcu_armed_link_up)\n',
     "    m = _fcu_state_msg\n    return bool(m is not None and getattr(m, 'armed', False))\n", 'test_a08_link_loss_not_disarmed'),
    ('A-08 без связи = известно', "    if not (s['ok'] and s['connected']):\n        return None\n    return bool(s['armed'])\n",
     "    return bool(s['armed'])\n", 'test_a08_tristate'),
    ('A-01 аренда не проверяется', '        why = _lease_listener_missing()\n', '        why = None\n', 'test_a01_no_lease_listener_refuses_takeoff'),
    ('A-01 ошибка графа = подписчик есть', "            err = ' (%s)' % e\n", '            return None\n', 'test_a01_graph_error_fails_closed'),
    ('A-10 снова повтор на любое position', "        if 'No local position' in res.message:\n",
     "        if 'No local position' in res.message or 'position' in res.message.lower():\n", 'test_a10_arming_failure_not_retried'),
    ('A-15 flock без тайм-аута', 'fcntl.flock(_i2c_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)', 'fcntl.flock(_i2c_lock_fd, fcntl.LOCK_EX)', 'test_a15_lock_timeout'),
    ('порог «убегания» ослаблен', 't.z > z + 0.6', 't.z > z + 0.9', 'test_thresholds_unchanged'),
    ('порог стика ослаблен', 'PILOT_RC_STICK_US = 150 ', 'PILOT_RC_STICK_US = 450 ', 'test_thresholds_unchanged'),
    ('пульт снова со старого имени', "    _node.create_subscription(RCIn, '/mavros/mavros/in', _on_rc_in,", "    _node.create_subscription(RCIn, '/mavros/rc/in', _on_rc_in,",
     'test_subscriptions_same_clients_plus_release'),
    ('сторож пилота пропускает чужой режим', "    if s.mode != 'OFFBOARD':\n        return True, 'armed in %s' % (s.mode or '?')\n",
     "    if s.mode != 'OFFBOARD':\n        return False, ''\n", 'test_pilot_guard_tests_pass'),
]


def main():
    s = open(SRC, encoding='utf-8').read()
    bad = 0
    with tempfile.TemporaryDirectory() as td:
        for k, (name, a, b, want) in enumerate(SPOILS, 1):
            if s.count(a) != 1:
                print('ПОРЧА %d «%s»: строка найдена %d раз (нужно 1) - контроль не годится' % (k, name, s.count(a))); bad += 1; continue
            p = os.path.join(td, 'd%d.py' % k)
            open(p, 'w', encoding='utf-8').write(s.replace(a, b))
            try:
                r = subprocess.run([sys.executable, '-I', '-B', TEST, '-k', want], capture_output=True, text=True,
                                   env=dict(os.environ, PG1H_DRONE_PY=p), stdin=subprocess.DEVNULL, timeout=300)
                out, code = r.stdout + r.stderr, r.returncode
            except subprocess.TimeoutExpired:
                out, code = 'TIMEOUT', 1
            hit = any(l.startswith(('FAIL: ' + want, 'ERROR: ' + want)) for l in out.split('\n'))
            ok = bool(code) and hit
            print('ПОРЧА %d «%s»: %s' % (k, name, 'поймана (%s)' % want if ok else 'НЕ ПОЙМАНА нужным тестом ' + want))
            bad += 0 if ok else 1
    r = subprocess.run([sys.executable, '-I', '-B', TEST], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=600)
    tail = (r.stdout + r.stderr).strip().split('\n')[-3:]
    print('БЕЗ ПОРЧИ: ' + ('тесты проходят' if r.returncode == 0 else 'ТЕСТЫ ПАДАЮТ') + ' | ' + ' '.join(tail))
    bad += 0 if r.returncode == 0 else 1
    print('ИТОГ: порч %d, не поймано %d' % (len(SPOILS), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
