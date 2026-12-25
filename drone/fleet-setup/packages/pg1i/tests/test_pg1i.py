#!/usr/bin/env python3
"""test_pg1i.py (17.12.2026, Claude; ред. 2 после независимой проверки) - тесты drone.py pg1i (files/drone.py) против pg1h (ebf11068).
ROS не нужен: стенд пакета pg1h (test_pg1h.py: T = стенд pg1g FakeFCU + виртуальные часы + помощники). К каждому случаю - контроль на pg1h.
 A. Исходник: pg1i = make_pg1i.build(pg1h); обратная замена правок даёт pg1h; все пороги и числовые константы pg1h на месте.
 B. A-02: спуск 0,8 / 1,0 / 1,5 м одной командой после прошлой команды проходит без посадки (pg1h: посадка); сценарий a02 (1,2 -> 0,4).
 C. Набор высоты по-прежнему сажает: на одной высоте и после подъёма - в тот же момент и на той же высоте, что pg1h, в том числе когда
    команда начинается ВЫШЕ цели (уход оценки вверх, ошибочный первый отсчёт: Б1 проверки ред. 1); во время спуска - на 0,6 над самой
    низкой точкой спуска (С1). Цель прошлой команды неизвестна (первая команда полёта в процессе, после move в 'body', после
    разоружения) - ровно pg1h.
 D. Весь набор pg1h на pg1i: падают ровно 2 теста, и оба ждут исходник pg1h (сборка из pg1g и строка «t.z > z + 0.6»).
Запуск: /usr/bin/python3 -I -B tests/test_pg1i.py   (PG1I_DRONE_PY - только для контроля на порчу)"""
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROJ = os.path.dirname(ROOT)
PG1I = os.environ.get('PG1I_DRONE_PY') or os.path.join(ROOT, 'files', 'drone.py')
PKG_H = os.path.join(PROJ, 'drone_pkg_pg1h_e6b1_20261215')
PG1H = os.path.join(PKG_H, 'files', 'drone.py')
MAKE = os.path.join(ROOT, 'files', 'make_pg1i.py')
SHA_PG1H = 'ebf1106831a3c5a4389c564278499b0bcb29e11c735d6bf7fd43a98855306608'
SHA_PG1I = 'edc2c854693e397ced47e8a09f73d1269c0a883e3abe45a831a4da7692c8a88f'
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(PKG_H, 'tests'))
import test_pg1h as P  # noqa: E402     стенд и помощники pg1h (сам ставит BB_FLOOR_HOLD=0, стенд pg1g, «1 подписчик аренды»)

H = P.H


def read(p):
    with open(p, 'rb') as f:
        return f.read()


def load_make():
    spec = importlib.util.spec_from_file_location('make_pg1i_under_test', MAKE)
    mk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mk)
    return mk


class T(P.T):
    drone_path = PG1I

    def fly(self, path, z0, z1, prev='same', climb_to=None, at=1.0, speed=0.1, dx=0.0, glitch=0.0):
        """Дрон висит на z0. prev: цель прошлой команды программы ('same' = z0, число, None = прошлой команды не было).
        Команда fly_to(dx, 0, z1). climb_to: через `at` с дрон сам уходит вверх к climb_to (убегание). glitch: первый отсчёт 'map'
        этой команды ошибочный, на glitch м выше. dx: длинный отрезок, чтобы «долетел» не наступил раньше убегания.
        -> (ok, режим, z, время, строки overshoot)"""
        d, fcu = self.mk(path=path, armed=True, mode='OFFBOARD', z=z0, floor=0.0)
        fcu.speed = speed
        self.clock.on_advance.append(lambda dt: setattr(d, '_vpe_pose_time', self.clock.now))   # зрение живо
        prev = z0 if prev == 'same' else prev
        if prev is not None:
            fcu.pos = [0.0, 0.0, prev]
            self.assertTrue(self.run_quiet(d.fly_to, 0.0, 0.0, prev, 0.5))   # прошлая команда: цель prev
            fcu.pos = [0.0, 0.0, z0]                                         # а дрон оказался на z0 (уход оценки и т.п.)
        state = {'on': False, 'done': False}
        if glitch:
            real = fcu.get_telemetry

            def tel(req):
                r = real(req)
                if state['on'] and not state['done'] and req.frame_id == 'map':
                    state['done'] = True
                    r.z = r.z + glitch
                return r
            d._get_telemetry_client = H.FakeClient('/get_telemetry', tel)
        if climb_to is not None:
            fcu.at(at, lambda f: setattr(f, 'target', [dx, 0.0, climb_to]))
        state['on'] = True
        t0 = self.clock.now
        ok = self.run_quiet(d.fly_to, dx, 0.0, z1, speed)
        hit = [ln for ln in d._node.log if 'overshoot' in ln.lower()]
        return ok, fcu.mode, round(fcu.pos[2], 2), round(self.clock.now - t0, 1), hit

    def same_as_pg1h(self, **kw):
        a, b = self.fly(PG1I, **kw), self.fly(PG1H, **kw)
        self.assertEqual(a[:4], b[:4])
        return a


# ===================================================================================================================== A
class A_Source(unittest.TestCase):

    def test_inputs(self):
        self.assertEqual(hashlib.sha256(read(PG1H)).hexdigest(), SHA_PG1H)
        if not os.environ.get('PG1I_DRONE_PY'):
            self.assertEqual(hashlib.sha256(read(PG1I)).hexdigest(), SHA_PG1I)

    def test_pg1i_is_make_of_pg1h(self):
        self.assertEqual(load_make().build(read(PG1H).decode('utf-8')), read(PG1I).decode('utf-8'))

    def test_only_the_runaway_guard_changed(self):
        h, i = read(PG1H).decode('utf-8'), read(PG1I).decode('utf-8')
        self.assertEqual((h.count('t.z > z + 0.6'), i.count('t.z > z + 0.6')), (1, 0))
        self.assertEqual(i.count("if frame_id == 'map' and t.z > ref_z + 0.6:"), 1)
        self.assertEqual(i.count("ref_z = z if z_prev is None else max(z, min(z_prev, z_low))"), 1)
        back = i
        for name, old, new in reversed(load_make().EDITS):       # обратная замена каждой правки -> pg1h байт в байт
            self.assertEqual(back.count(new), 1, name)
            back = back.replace(new, old)
        self.assertEqual(back, h)
        for sn in ['jump / dt > 3.0', 't.z < floor_z - 0.5', 'telem_stale > 5.0', 'telem_stale < 0.2', 'silence > vision_timeout',
                   'silence > 3.0', "timeout=60.0,", 'vision_timeout=6.0', 'vision_timeout=25.0', "tolerance=0.15, timeout=30.0",
                   'dist < tolerance', 'settled >= 2', 'v_xy < settle_speed', '(z < 0.20 or on_takeoff_level)', 'z > 0.50 and not on_takeoff_level',
                   'abs(vz) < 0.10', 'abs(z - ref_z) < 0.20', 'now - descent_ok_since >= 0.5', 'k > 1700', 'abs(v - 1500) > PILOT_RC_STICK_US',
                   'abs(t - tb) > PILOT_RC_STICK_US', 'abs(m - mb) > PILOT_RC_SWITCH_US', 'abs(z - ref) > _LANDED_DZ', 'mu >= 2',
                   'tolerance = 0.15', 'tolerance = 0.25', 'not gap <= _FLOOR_GAP_MAX', 'not 0.0 <= age <= _FLOOR_STATUS_MAX_AGE',
                   'timeout=25.0', 'timeout=45.0', 'k <= PILOT_RC_KILL_US', '_FLOOR_LAND_RETRY_S', '_LEASE_SUB_WAIT_S']:
            with self.subTest(sn):
                self.assertGreater(h.count(sn), 0)
                self.assertEqual(i.count(sn), h.count(sn))
        old = H.DRONE_PY
        try:
            H.DRONE_PY = PG1H
            dh = H.load_drone()
            H.DRONE_PY = PG1I
            di = H.load_drone()
        finally:
            H.DRONE_PY = old
        n = 0
        for name in dir(dh):
            v = getattr(dh, name)
            if name.lstrip('_')[:1].isupper() and isinstance(v, (int, float)) and not isinstance(v, bool):
                n += 1
                with self.subTest(name):
                    self.assertEqual(getattr(di, name), v)
        self.assertGreater(n, 30)


# ===================================================================================================================== B
class B_Descent(T):

    def test_a02_descents_of_any_size(self):
        for z0, z1 in ((1.30, 0.50), (1.20, 0.40), (1.30, 0.30), (2.00, 0.50)):
            with self.subTest((z0, z1)):
                ok, mode, z, dt, hit = self.fly(PG1I, z0, z1)
                self.assertEqual((ok, mode, hit), (True, 'OFFBOARD', []))
                self.assertAlmostEqual(z, z1, delta=0.21)      # «долетел» = 0,2 м (fly_to)

    def test_a02_control_pg1h_lands(self):
        ok, mode, z, dt, hit = self.fly(PG1H, 1.20, 0.40)
        self.assertEqual((ok, mode), (False, 'AUTO.LAND'))
        self.assertIn('target 0.40 +0.6', hit[0])
        self.assertLess(dt, 1.0)                              # сразу, на первом отсчёте

    def test_descent_chain_like_bb_mission(self):
        d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.5, floor=0.0)
        fcu.speed = 0.3
        self.clock.on_advance.append(lambda dt: setattr(d, '_vpe_pose_time', self.clock.now))
        for z1 in (1.5, 0.6, 1.4, 0.4, 1.3, 0.5):
            self.assertTrue(self.run_quiet(d.fly_to, 0.0, 0.0, z1, 0.3), z1)
        self.assertEqual(fcu.mode, 'OFFBOARD')

    def test_small_descent_same_as_pg1h(self):
        self.same_as_pg1h(z0=1.30, z1=0.80)


# ===================================================================================================================== C
class C_Climb(T):

    def test_level_flight_climb_same_as_pg1h(self):
        a = self.same_as_pg1h(z0=1.00, z1=1.00, climb_to=3.0, at=1.0, speed=0.3, dx=4.0)
        self.assertEqual((a[0], a[1]), (False, 'AUTO.LAND'))

    def test_climb_command_overshoot_same_as_pg1h(self):
        a = self.same_as_pg1h(z0=1.00, z1=1.50, prev=1.00, climb_to=3.0, at=3.0, speed=0.3, dx=4.0)
        self.assertEqual((a[0], a[1]), (False, 'AUTO.LAND'))
        self.assertGreater(a[2], 2.10)

    def test_b1_command_starts_above_its_target(self):
        """Б1 (проверка ред. 1): оценка ушла вверх, дрон на 1,5 при цели 1,0, программа снова зовёт fly_to на 1,0, дрон лезет вверх:
        посадка выше 1,6 - как pg1h (ред. 1 сажала только выше 2,1)"""
        a = self.same_as_pg1h(z0=1.50, z1=1.00, prev=1.00, climb_to=3.0, at=0.5, speed=0.3, dx=4.0)
        self.assertEqual((a[0], a[1]), (False, 'AUTO.LAND'))
        self.assertLess(a[2], 1.60 + 0.3 * 0.5 + 0.01)

    def test_b1_glitch_at_the_first_sample(self):
        """Б1: первый отсчёт команды ошибочно на 1 м выше - предел не поднимается"""
        a = self.same_as_pg1h(z0=1.00, z1=1.00, prev=1.00, climb_to=3.0, at=1.0, speed=0.3, dx=4.0, glitch=1.0)
        self.assertEqual(a[1], 'AUTO.LAND')
        self.assertLess(a[2], 1.80)

    def test_climb_during_descent_lands_above_the_lowest_point(self):
        """С1: спуск 1,2 -> 0,4, через 1 с дрон пошёл вверх: посадка на 0,6 выше самой низкой точки (~0,96 -> ~1,56)"""
        ok, mode, z, dt, hit = self.fly(PG1I, 1.20, 0.40, climb_to=3.0, at=1.0, speed=0.3)
        self.assertEqual((ok, mode), (False, 'AUTO.LAND'))
        self.assertTrue(hit and 'previous target 1.20' in hit[0], hit)
        low = float(re.search(r'> ([0-9.]+) \+0\.6', hit[0]).group(1))
        self.assertLess(low, 1.0)                              # опора опустилась вместе с дроном
        self.assertLess(z, low + 0.6 + 0.3 * 0.5 + 0.01)       # не позже одного шага проверки (0,5 с)
        self.assertLess(z, 1.80)                               # ред. 1 сажала выше 1,8 (опора - место старта)

    def test_unknown_previous_target_is_pg1h(self):
        """первая команда полёта в этом процессе: цели прошлой команды нет - всё как pg1h (спуск > 0,6 сажает)"""
        a = self.same_as_pg1h(z0=1.20, z1=0.40, prev=None)
        self.assertEqual(a[1], 'AUTO.LAND')

    def test_body_move_and_disarm_forget_the_target(self):
        d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.2, floor=0.0)
        self.clock.on_advance.append(lambda dt: setattr(d, '_vpe_pose_time', self.clock.now))
        self.run_quiet(d.fly_to, 0.0, 0.0, 1.2, 0.5)
        self.assertEqual(d._last_map_target_z, 1.2)
        self.run_quiet(d.move, 0.1, 0.0, 0.0, 0.5)
        self.assertIsNone(d._last_map_target_z)
        self.run_quiet(d.fly_to, 0.0, 0.0, 1.2, 0.5)
        self.assertEqual(d._last_map_target_z, 1.2)
        fcu.armed = False
        fcu.publish_state()
        self.assertIsNone(d._last_map_target_z)

    def test_refused_command_keeps_the_previous_target(self):
        d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.2, floor=0.0)
        self.clock.on_advance.append(lambda dt: setattr(d, '_vpe_pose_time', self.clock.now))
        self.run_quiet(d.fly_to, 0.0, 0.0, 1.2, 0.5)
        fcu.telemetry_state = False                      # simple_offboard откажет
        self.assertFalse(self.run_quiet(d.fly_to, 0.0, 0.0, 0.3, 0.5))
        self.assertEqual(d._last_map_target_z, 1.2)


# ===================================================================================================================== D
class D_Pg1hSuite(unittest.TestCase):

    def test_whole_pg1h_suite_on_pg1i(self):
        r = subprocess.run([sys.executable, '-I', '-B', os.path.join(PKG_H, 'tests', 'test_pg1h.py')], capture_output=True, text=True,
                           env=dict(os.environ, PG1H_DRONE_PY=PG1I), stdin=subprocess.DEVNULL, timeout=600)
        out = r.stdout + r.stderr
        bad = sorted(set(re.findall(r'(?m)^(?:FAIL|ERROR): (\w+)', out)))
        self.assertEqual(bad, ['test_pg1h_is_make_of_pg1g', 'test_thresholds_unchanged'], out[-3000:])
        self.assertIn("t.z > z + 0.6", out)                   # порог упал ровно на этой строке
        self.assertRegex(out, r'Ran 50 tests')


if __name__ == '__main__':
    unittest.main(verbosity=2)
