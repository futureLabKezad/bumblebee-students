#!/usr/bin/env python3
"""test_pg1h.py (15.12.2026, Claude, сессия «шаг 3 плана исправлений») - тесты drone.py pg1h (files/drone.py) против pg1g (6972e3c1,
стоит на e6b1). ROS не нужен: стенд пакета pg1g (test_drone_flight_guards.py: FakeFCU, виртуальные часы) и помощники test_pg1f.py.
К каждой правке - тест на pg1h и КОНТРОЛЬ на pg1g (тот же сценарий показывает ошибку pg1g: тест видит именно то, что правится).
 A. Исходник: pg1h = make_pg1h.build(pg1g); time.time() нет; пороги сторожей (числа в коде и константы модуля) как у pg1g.
 B. Настоящий _init(): подписки как у pg1g; клиенты - те же плюс /release (A-06).
 C. По правкам: A-03, A-06, A-04, A-12, A-14, A-08, A-01, A-10, A-15.
 D. Старые тесты: 23 теста сторожа пилота проходят; 87 тестов стенда - тот же итог по каждому тесту, что у pg1g (без пола все 85
    проходят; с полом на стенде у pg1g 23 падения и 2 ошибки - стенд без узла пола; отличие одно и ожидаемое, A-14); тесты пульта
    из test_pg1g.py (класс C) проходят на pg1h.
Запуск: /usr/bin/python3 -I -B tests/test_pg1h.py   (PG1H_DRONE_PY - только для контроля на порчу)"""
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import os
import sys
import tempfile
import threading
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROJ = os.path.dirname(ROOT)
PG1H = os.environ.get('PG1H_DRONE_PY') or os.path.join(ROOT, 'files', 'drone.py')
PG1G = os.path.join(PROJ, 'drone_pkg_pg1g_e6b1_20261205', 'files', 'drone.py')
MAKE = os.path.join(ROOT, 'files', 'make_pg1h.py')
BBM = os.path.join(PROJ, 'drone_pkg_bb_mission_030_e6b1_mac_20261204', 'payload', 'opt', 'bb_mission')
SHA_PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'
SHA_PG1H = 'ebf1106831a3c5a4389c564278499b0bcb29e11c735d6bf7fd43a98855306608'
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(PROJ, 'drone_pkg_pg1f_e6b1_20261204', 'tests'))
sys.path.insert(2, os.path.join(PROJ, 'drone_pkg_pg1g_e6b1_20261205', 'tests'))
sys.path.insert(3, BBM)
os.environ['BASE_DRONE_PY'] = os.path.join(PROJ, 'drone_pkg_floor_hold_e6b1_20261127', 'files', 'drone.py')
os.environ['BB_FLOOR_HOLD'] = '0'    # по умолчанию без пола; тесты A-03 включают его сами (mk(floor_hold=True))
import test_drone_flight_guards as H  # noqa: E402
import test_pilot_guard as PG  # noqa: E402
import test_pg1f as F  # noqa: E402
os.environ['PG1G_DRONE_PY'] = PG1H   # класс C из test_pg1g.py гоняется на pg1h
import test_pg1g as G  # noqa: E402
del os.environ['PG1G_DRONE_PY']
from bb_mission import backends, broker  # noqa: E402

# Стенд pg1g не знает графа ROS. pg1h перед взлётом спрашивает _node.count_subscribers (A-01): у образа r2j аренду слушает
# simple_offboard - на подставном узле это «1 подписчик». pg1g этот вызов не делает, на его итоги заплатка не влияет.
H.FakeNode.count_subscribers = lambda self, topic: 1
BASE_RC = [1499, 1500, 1499, 1497, 1000, 1000, 1500, 1000]


def read(p):
    with open(p, 'rb') as f:
        return f.read()


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class T(PG.Base):
    """Стенд pg1g + помощники pg1h. mk(path=...) - для контроля на pg1g."""
    drone_path = PG1H

    def mk(self, floor_hold=False, lease=1, path=None, **kw):
        old_env, old_path = os.environ.get('BB_FLOOR_HOLD'), self.drone_path
        os.environ['BB_FLOOR_HOLD'] = '1' if floor_hold else '0'
        self.drone_path = path or self.drone_path
        try:
            d, fcu = self.make(**kw)
        finally:
            os.environ['BB_FLOOR_HOLD'] = old_env
            self.drone_path = old_path
        d._node.count_subscribers = lease if callable(lease) else (lambda topic: lease)

        def release(req):   # simple_offboard /release: поток уставок остановлен -> PX4 через 1 с уходит в свою посадку
            fcu.calls.append(('release', None))
            fcu.at(1.0, lambda f: (f.armed and f.mode == 'OFFBOARD') and (setattr(f, 'target', None) or setattr(f, 'mode', 'AUTO.LAND')))
            res = H.TRIGGER.Response()
            res.success = True
            return res
        d._release_client = H.FakeClient('/release', release)
        return d, fcu

    def floor_lost(self, d, gap=9.0):
        """Удержание пола включено (как после взлёта), дальномер негоден gap с, статус узла пола свежий."""
        d._floor_ref = 0.0
        d._floor_status = {'valid': False, 'floor': 0.0, 'gap_s': gap, 'reason': 'range outside'}
        d._floor_status_time = self.clock.now
        self.clock.on_advance.append(lambda dt: setattr(d, '_floor_status_time', self.clock.now))

    def floor_ok(self, d):
        d._floor_status = {'valid': True, 'floor': 0.0, 'gap_s': 0.0, 'reason': ''}

    def names(self):
        return [c[0] for c in self.fcu.calls]


# ===================================================================================================================== A
class A_Source(unittest.TestCase):

    def test_inputs(self):
        self.assertEqual(hashlib.sha256(read(PG1G)).hexdigest(), SHA_PG1G)
        if not os.environ.get('PG1H_DRONE_PY'):
            self.assertEqual(hashlib.sha256(read(PG1H)).hexdigest(), SHA_PG1H)

    def test_pg1h_is_make_of_pg1g(self):
        mk = load_module(MAKE, 'make_pg1h_under_test')
        self.assertEqual(mk.build(read(PG1G).decode('utf-8')), read(PG1H).decode('utf-8'))

    def test_no_wall_clock_left(self):
        s = read(PG1H).decode('utf-8')
        self.assertNotIn('time.time(', s)
        self.assertEqual(s.count('time.monotonic()') - read(PG1G).decode('utf-8').count('time.monotonic()') >= 19, True)

    def test_thresholds_unchanged(self):
        """Ни один порог сторожей не ослаблен: те же числа в коде и те же значения констант модуля."""
        g, h = read(PG1G).decode('utf-8'), read(PG1H).decode('utf-8')
        snippets = ['t.z > z + 0.6', 'jump / dt > 3.0', 't.z < floor_z - 0.5', 'telem_stale > 5.0', 'telem_stale < 0.2',
                    'silence > vision_timeout', 'silence > 3.0', "timeout=60.0,", 'vision_timeout=6.0', 'vision_timeout=25.0',
                    "tolerance=0.15, timeout=30.0", 'dist < tolerance', 'settled >= 2', 'v_xy < settle_speed',
                    '(z < 0.20 or on_takeoff_level)', 'z > 0.50 and not on_takeoff_level', 'abs(vz) < 0.10',
                    'abs(z - ref_z) < 0.20', 'now - descent_ok_since >= 0.5', 'k > 1700', 'abs(v - 1500) > PILOT_RC_STICK_US',
                    'abs(t - tb) > PILOT_RC_STICK_US', 'abs(m - mb) > PILOT_RC_SWITCH_US', 'abs(z - ref) > _LANDED_DZ',
                    'mu >= 2', 'tolerance = 0.15', 'tolerance = 0.25', 'not gap <= _FLOOR_GAP_MAX',
                    'not 0.0 <= age <= _FLOOR_STATUS_MAX_AGE', 'timeout=25.0', 'timeout=45.0']
        for sn in snippets:
            with self.subTest(sn):
                self.assertGreater(g.count(sn), 0)
                self.assertEqual(h.count(sn), g.count(sn))
        old = H.DRONE_PY
        try:
            H.DRONE_PY = PG1G
            dg = H.load_drone()
            H.DRONE_PY = PG1H
            dh = H.load_drone()
        finally:
            H.DRONE_PY = old
        n = 0
        for name in dir(dg):
            v = getattr(dg, name)
            if name.lstrip('_')[:1].isupper() and isinstance(v, (int, float)) and not isinstance(v, bool):
                n += 1
                with self.subTest(name):
                    self.assertEqual(getattr(dh, name), v)
        self.assertGreater(n, 25)


# ===================================================================================================================== B
class B_Init(unittest.TestCase):

    def test_subscriptions_same_clients_plus_release(self):
        for argv0 in G.ARGV0:
            with self.subTest(argv0):
                sg, cg = F.real_init(F.load(PG1G, argv0))
                sh, ch = F.real_init(F.load(PG1H, argv0))
                self.assertEqual(sh, sg)
                want = list(cg)
                want.insert(want.index(('Trigger', '/land')) + 1, ('Trigger', '/release'))
                self.assertEqual(ch, want)


# ===================================================================================================================== C: A-03
def a3_scenario(t, path):
    """repro_a_guards.a3_floor_lost_once: пол потерян, MAVROS молчит 3 с (сторож пилота отказывает первой попытке), потом три fly_to."""
    d, fcu = t.mk(floor_hold=True, path=path, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
    t.floor_lost(d)
    fcu.publishing = False
    fcu.at(3.0, lambda f: setattr(f, 'publishing', True))
    r1 = t.run_quiet(d.fly_to, 1.0, 0.0, 1.0, 0.10)
    after1 = (list(fcu.calls), fcu.mode, d._floor_landing)
    r2 = t.run_quiet(d.fly_to, 2.0, 0.0, 1.0, 0.10)
    r3 = t.run_quiet(d.fly_to, 3.0, 0.0, 1.0, 0.10)
    return (r1, r2, r3), after1, list(fcu.calls), fcu.mode, d._floor_landing


class C_A03_FloorLanding(T):

    def test_a03_refused_attempt_is_retried(self):
        rs, after1, calls, mode, landing = a3_scenario(self, PG1H)
        self.assertEqual(rs, (False, False, False))
        self.assertEqual(after1[0], [])               # первая попытка отказана сторожем пилота: ничего не ушло
        self.assertFalse(after1[2])                   # и флаг «посадка начата» НЕ поставлен
        self.assertEqual(mode, 'AUTO.LAND')           # повтор прошёл
        self.assertTrue(landing)
        self.assertEqual([c for c in calls if c[0] == 'set_mode'], [('set_mode', 'AUTO.LAND')])
        self.assertNotIn('navigate', [c[0] for c in calls])   # новой цели при потерянном поле не было
        self.assertIn('not confirmed', self.text())

    def test_a03_control_pg1g_single_attempt(self):
        rs, after1, calls, mode, landing = a3_scenario(self, PG1G)
        self.assertTrue(after1[2])                    # pg1g: флаг до попытки
        self.assertEqual(mode, 'OFFBOARD')            # посадки нет
        self.assertIn('navigate', [c[0] for c in calls])

    def test_a03_no_new_target_while_floor_lost(self):
        d, fcu = self.mk(floor_hold=True, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
        self.floor_lost(d)
        self.assertFalse(self.run_quiet(d.fly_to, 1.0, 0.0, 1.0, 0.10))
        self.assertEqual(self.names(), ['set_mode'])
        self.assertEqual(fcu.mode, 'AUTO.LAND')
        self.assertTrue(d._floor_landing)
        self.assertIn('floor hold lost', self.text())

    def test_a03_watcher_retries_every_2s_until_confirmed(self):
        d, fcu = self.mk(floor_hold=True, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
        self.floor_lost(d)
        tries = []
        real = d._land_if_offboard
        d._land_if_offboard = lambda: tries.append(self.clock.now)        # посадку отклоняют
        for _ in range(60):                                               # 12 с часов стенда, тик наблюдателя 0,2 с
            why = d._floor_watch_tick()
            if why is not None:
                self.run_quiet(d._floor_lost, why, 'floor watcher')
            self.clock.sleep(0.2)
        self.assertGreaterEqual(len(tries), 4)
        gaps = [b - a for a, b in zip(tries, tries[1:])]
        self.assertTrue(all(g >= d._FLOOR_LAND_RETRY_S - 1e-6 for g in gaps), gaps)
        self.assertFalse(d._floor_landing)
        d._land_if_offboard = real                                        # теперь посадка проходит
        for _ in range(20):
            why = d._floor_watch_tick()
            if why is not None:
                self.run_quiet(d._floor_lost, why, 'floor watcher')
            if fcu.mode == 'AUTO.LAND':
                break
            self.clock.sleep(0.2)
        self.assertEqual(fcu.mode, 'AUTO.LAND')
        self.assertTrue(fcu.armed)
        self.assertTrue(d._floor_landing)                                 # подтверждено -> попыток больше нет
        self.assertIsNone(d._floor_watch_tick())
        self.assertEqual(self.names(), ['set_mode'])

    def test_a03_floor_back_does_not_cancel_the_landing(self):
        d, fcu = self.mk(floor_hold=True, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
        self.floor_lost(d)
        real = d._land_if_offboard
        d._land_if_offboard = lambda: None
        self.run_quiet(d._floor_lost, 'test', 'test')
        self.floor_ok(d)                                                  # дальномер снова годен
        d._land_if_offboard = real
        self.clock.sleep(2.0)
        self.assertFalse(self.run_quiet(d.fly_to, 1.0, 0.0, 1.0, 0.10))
        self.assertNotIn('navigate', self.names())
        self.assertEqual(fcu.mode, 'AUTO.LAND')

    def test_a03_pilot_takeover_gets_no_commands(self):
        d, fcu = self.mk(floor_hold=True, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
        self.floor_lost(d)
        real = d._land_if_offboard
        d._land_if_offboard = lambda: None                                # первая попытка отклонена
        self.run_quiet(d._floor_lost, 'test', 'test')
        d._land_if_offboard = real
        fcu.mode = 'POSCTL'                                               # пилот взял управление
        fcu.publish_state()
        for _ in range(30):
            why = d._floor_watch_tick()
            self.assertIsNone(why)
            self.clock.sleep(0.2)
        self.assertFalse(self.run_quiet(d.fly_to, 1.0, 0.0, 1.0, 0.10))
        self.assertEqual(self.names(), [])
        self.assertEqual(fcu.mode, 'POSCTL')

    def two_flights(self, path):
        """Проверка 15.12 (Н1, сценарий R1): пол потерян в удержании на земле, /land разоружает; второй полёт того же процесса."""
        d, fcu = self.mk(path=path, floor_hold=True, armed=True, mode='OFFBOARD', z=0.0, floor=0.0, ground_hold_s=5.0)
        fcu.hold_until = self.clock.now + 5.0
        d._auto_arm_ok_t = d._hold_now()
        d._arm_ref_z = 0.0
        self.floor_lost(d)
        self.run_quiet(d._floor_lost, 'rangefinder floor invalid', 'TAKEOFF')
        first = (fcu.armed, d._floor_landing)
        fcu.armed, fcu.mode, fcu.pos, fcu.target, fcu.hold_until = True, 'OFFBOARD', [0.0, 0.0, 1.0], [0.0, 0.0, 1.0], None
        d._auto_arm_ok_t = None
        fcu.publish_state()
        self.clock.sleep(0.5)
        tick = d._floor_watch_tick()
        n = len(fcu.calls)
        self.run_quiet(d._floor_lost, 'rangefinder floor invalid', 'flight 2')
        return first, tick, fcu.calls[n:], fcu.mode

    def test_a03_landing_by_disarm_does_not_leak_into_next_flight(self):
        first, tick, calls, mode = self.two_flights(PG1H)
        self.assertEqual(first, (False, False))
        self.assertIsNotNone(tick)
        self.assertEqual(calls, [('set_mode', 'AUTO.LAND')])
        self.assertEqual(mode, 'AUTO.LAND')

    def test_a03_disarm_during_confirmation_not_marked(self):
        """Состояние «AUTO.LAND» прочитано, и сразу за ним пришло разоружение (край полёта): флаг этого полёта не ставится."""
        d, fcu = self.mk(floor_hold=True, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
        self.floor_lost(d)
        d._land_if_offboard = lambda: None

        def state(wait=0.0):
            fcu.armed, fcu.mode = False, 'AUTO.LAND'
            fcu.publish_state()                               # край разоружения уже обработан
            return True, True, 'AUTO.LAND'                    # а прочитано было «взведён, AUTO.LAND»
        d._fcu_mode_state = state
        self.run_quiet(d._floor_lost, 'test', 'test')
        self.assertFalse(d._floor_landing)

    def test_a03_two_flights_control_pg1g(self):
        first, tick, calls, mode = self.two_flights(PG1G)
        self.assertEqual(mode, 'AUTO.LAND')                 # pg1g здесь садился: pg1h не должен быть хуже

    def test_a03_disarm_clears_for_the_next_flight(self):
        d, fcu = self.mk(floor_hold=True, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
        self.floor_lost(d)
        d._land_if_offboard = lambda: None
        self.run_quiet(d._floor_lost, 'test', 'test')
        self.assertIsNotNone(d._floor_land_pending)
        fcu.armed = False
        fcu.publish_state()
        self.assertIsNone(d._floor_land_pending)
        self.assertIsNone(d._floor_land_try_t)


# ===================================================================================================================== C: A-06
def kill_in_fly_to(t, path):
    d, fcu = t.mk(path=path, armed=True, mode='OFFBOARD', z=1.0)
    d._rc_arm_base = list(BASE_RC)                     # опора пульта при взводе: CH8 = 1000
    t.clock.on_advance.append(lambda dt: setattr(d, '_vpe_pose_time', t.clock.now))   # зрение живо
    fcu.at(2.0, lambda f: t.rc(ch8=1999))              # пилот включил стоп-тумблер на 2-й секунде полёта
    try:
        r = t.run_quiet(d.fly_to, 1.0, 0.0, 1.0, 0.10)
    except SystemExit as e:
        r = e
    return d, fcu, r


class C_A06_KillSwitch(T):

    def test_a06_kill_in_fly_to_releases_and_ends(self):
        d, fcu, r = kill_in_fly_to(self, PG1H)
        self.assertIsInstance(r, d.KillSwitchStop)
        self.assertIsInstance(r, SystemExit)
        self.assertEqual(r.code, 4)
        self.assertIn('kill switch CH8=1999', str(r))
        self.assertEqual(self.names(), ['navigate', 'release'])
        n = len(fcu.calls)
        self.assertEqual(self.run_quiet(d.pilot_has_control), (True, 'RC: kill switch CH8=1999'))
        res = self.run_quiet(d.land)
        self.assertFalse(res.success)
        self.assertIn('has control', res.message)
        self.assertFalse(self.run_quiet(d.safe_land, 0.0, 0.0))
        with self.assertRaises(d.KillSwitchStop):
            self.run_quiet(d.fly_to, 0.0, 0.0, 1.0, 0.10)
        with self.assertRaises(d.KillSwitchStop):
            self.run_quiet(d.hover, 1.0)
        self.assertEqual(fcu.calls[n:], [])                # после стоп-тумблера Pi ничем не командует
        self.clock.sleep(1.5)
        self.assertEqual(fcu.mode, 'AUTO.LAND')            # стенд: PX4 без потока уставок садится сам

    def test_a06_control_pg1g_flies_on(self):
        d, fcu, r = kill_in_fly_to(self, PG1G)
        self.assertIs(r, True)                             # pg1g: долетел до старой цели, поток не остановлен
        self.assertNotIn('release', self.names())

    def test_a06_release_also_while_the_program_sleeps(self):
        d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.0)
        d._rc_arm_base = list(BASE_RC)
        self.assertTrue(self.run_quiet(d.fly_to, 0.5, 0.0, 1.0, 0.5))
        self.clock.sleep(1.0)                              # программа «спит» (hold брокера = time.sleep)
        self.rc(ch8=1999)                                  # пришёл только пульт
        d._kill_thread.join(5.0)
        self.assertEqual(self.names(), ['navigate', 'release'])
        with self.assertRaises(d.KillSwitchStop):
            self.run_quiet(d.hover, 1.0)

    def test_a06_switch_on_at_arm_not_counted(self):
        d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.0)
        base = list(BASE_RC)
        base[7] = 1999
        d._rc_arm_base = base
        self.run_quiet(d.fly_to, 0.5, 0.0, 1.0, 0.5)
        self.rc(ch8=1999)
        self.assertIsNone(d._kill_seen)
        self.assertNotIn('release', self.names())

    def test_a06_service_process_never_releases(self):
        d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.0)   # notify_manager / wifi_manager: navigate() не зовут
        d._rc_arm_base = list(BASE_RC)
        self.rc(ch8=1999)
        self.assertIsNone(d._kill_seen)
        self.assertEqual(self.names(), [])

    def test_a06_disarmed_or_stale_rc_not_counted(self):
        d, fcu = self.mk(armed=False, mode='POSCTL', z=0.0)
        d._commanded = True
        self.rc(ch8=1999)
        self.assertIsNone(d._kill_seen)                    # не взведён
        d2, fcu2 = self.mk(armed=True, mode='OFFBOARD', z=1.0)
        d2._commanded = True
        d2._rc_arm_base = list(BASE_RC)
        c = list(BASE_RC)
        c[7] = 1999
        d2._rc_msg, d2._rc_time = types.SimpleNamespace(channels=c), self.clock.now - 1.0   # пульт старше 0,6 с
        self.assertIsNone(d2._kill_poll())

    def race(self, when):
        """Проверка 15.12 (Н2, сценарий R12): стоп-тумблер пришёл уже после проверки в navigate(), до или во время запроса."""
        d, fcu = self.mk(floor_hold=True, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
        d._rc_arm_base = list(BASE_RC)
        d._commanded = True
        d._floor_ref = 0.0
        self.floor_ok(d)
        d._floor_status_time = self.clock.now
        self.clock.on_advance.append(lambda dt: setattr(d, '_floor_status_time', self.clock.now))
        fired = []

        def kill():
            if not fired:
                fired.append(1)
                self.rc(ch8=1999)
                d._kill_thread.join(5.0)
        real_t, real_n = fcu.get_telemetry, fcu.navigate

        def telem(req):
            if req.frame_id == 'floor' and when == 'before':
                kill()
            r = real_t(req)
            r.yaw = 0.0
            return r

        def nav(req):
            r = real_n(req)
            if when == 'during':
                kill()
            return r
        d._get_telemetry_client = H.FakeClient('/get_telemetry', telem)
        d._navigate_client = H.FakeClient('/navigate', nav)
        res = self.run_quiet(d.navigate, x=0.5, y=0.0, z=0.0, frame_id='body', auto_arm=False)
        return res, self.names()

    def test_a06_kill_race_with_navigate(self):
        res, names = self.race('before')
        self.assertFalse(res.success)
        self.assertEqual(names, ['release'])                # запрос не ушёл
        res, names = self.race('during')
        self.assertEqual(names, ['navigate', 'release', 'release'])   # тумблер во время запроса: после него ещё раз /release

    def test_a06_disarm_clears(self):
        d, fcu, r = kill_in_fly_to(self, PG1H)
        fcu.armed = False
        fcu.publish_state()
        self.assertIsNone(d._kill_seen)

    def test_a06_bb_mission_broker_sends_nothing(self):
        d, fcu, r = kill_in_fly_to(self, PG1H)
        b = backends.RealBackend.__new__(backends.RealBackend)
        b.d, b._det, b.land_asked = d, None, False
        n = len(fcu.calls)
        said = self.run_quiet(backends.land_anyway, b, 0.1)
        self.assertEqual(said, 'RC: kill switch CH8=1999')
        self.assertEqual(fcu.calls[n:], [])


# ===================================================================================================================== C: A-04
class C_A04_OwnLanding(T):

    def own_land(self, path):
        d, fcu = self.mk(path=path, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
        res = self.run_quiet(d.land)
        own = d._own_auto_land
        b = backends.RealBackend.__new__(backends.RealBackend)
        b.d, b._det, b.land_asked = d, None, True
        return own, res, self.run_quiet(d.pilot_has_control), self.run_quiet(backends.pilot_mode, b, True), \
            self.run_quiet(backends.land_anyway, b, 0.1)

    def test_a04_land_marks_own(self):
        own, res, phc, pm, la = self.own_land(PG1H)
        self.assertTrue(res.success)
        self.assertIs(own, True)
        self.assertEqual(phc, (False, ''))
        self.assertIsNone(pm)
        self.assertIsNone(la)                              # брокер не пишет «пилот или защита»

    def test_a04_control_pg1g(self):
        own, res, phc, pm, la = self.own_land(PG1G)
        self.assertIs(own, False)
        self.assertEqual(phc, (True, 'armed in AUTO.LAND'))
        self.assertEqual(la, 'AUTO.LAND')

    def test_a04_refused_land_restores(self):
        for before, msg in ((False, 'Copter is not in OFFBOARD mode'), (True, 'Already landing (AUTO.LAND)')):
            with self.subTest(msg):
                d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.0)
                d._own_auto_land = before
                fcu.land_result = msg
                self.assertFalse(self.run_quiet(d.land).success)
                self.assertIs(d._own_auto_land, before)

    def test_a04_failed_call(self):
        for text, to_land, want in (('Service /land timed out', True, True), ('Service /land timed out', False, False),
                                    ('Service /land not available', True, False)):
            with self.subTest((text, to_land)):
                d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.0)

                def h(req, text=text, to_land=to_land, fcu=fcu):
                    if to_land:
                        fcu.mode = 'AUTO.LAND'
                        fcu.publish_state()
                    raise Exception(text)
                d._land_client = H.FakeClient('/land', h)
                with self.assertRaises(Exception):
                    self.run_quiet(d.land)
                self.assertIs(bool(d._own_auto_land), want)


# ===================================================================================================================== C: A-12
def clock_step(t, path, step_s):
    """v_a12_clock.py: шаг часов стены (time.time) на 2-й секунде fly_to; монотонные часы идут как обычно."""
    d, fcu = t.mk(path=path, armed=True, mode='OFFBOARD', z=1.0)
    fcu.speed = 0.1
    t.clock.on_advance.append(lambda dt: setattr(d, '_vpe_pose_time', t.clock.now))
    off = [0.0]
    base = t.clock.time
    t.clock.time = lambda: base() + off[0]
    fcu.at(2.0, lambda f: off.__setitem__(0, off[0] + step_s))
    t0 = t.clock.now
    ok = t.run_quiet(d.fly_to, 1.0, 0.0, 1.0, 0.1)
    return ok, round(t.clock.now - t0, 2), fcu.mode


class C_A12_Monotonic(T):

    def test_a12_wall_clock_steps_change_nothing(self):
        for s in (0.0, -0.49, -0.45, -0.30, +3600.0, -5.0):
            with self.subTest(s):
                self.assertEqual(clock_step(self, PG1H, s), (True, 8.5, 'OFFBOARD'))

    def test_a12_control_pg1g(self):
        self.assertEqual(clock_step(self, PG1G, -0.49)[2], 'AUTO.LAND')    # ложный «скачок позиции»
        self.assertEqual(clock_step(self, PG1G, +3600.0)[:2], (False, 2.0))  # ложный тайм-аут

    def test_a12_navigate_timeout_kept(self):
        """v_a05_timeout.py: тайм-аут fly_to 60 с остался (6,5 м при 0,10 м/с - False на 60,5 с; 5,5 м - долетел)."""
        for dist, want in ((6.5, (False, 60.5)), (5.5, (True, 54.5))):
            with self.subTest(dist):
                d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
                fcu.speed = 0.10
                self.clock.on_advance.append(lambda dt, d=d: setattr(d, '_vpe_pose_time', self.clock.now))
                t0 = self.clock.now
                ok = self.run_quiet(d.fly_to, dist, 0.0, 1.0, 0.10, 0.12, False, 0.05)
                self.assertEqual((ok, round(self.clock.now - t0, 1)), want)

    def test_a12_hover_and_takeoff_waits(self):
        d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.0)
        base = self.clock.time
        self.clock.time = lambda: base() + 3600.0 * (self.clock.now > 1000.5)
        t0 = self.clock.now
        self.assertTrue(self.run_quiet(d.hover, 3.0))
        self.assertAlmostEqual(self.clock.now - t0, 3.0, delta=0.15)


# ===================================================================================================================== C: A-14
class C_A14_Descent(T):

    def test_a14_no_arm_height_no_false_fall(self):
        d, fcu = self.mk(armed=False, mode='OFFBOARD', z=1.27, floor=1.27)    # на земле, EKF z 1,27 (e6b1 26.11)
        t0 = self.clock.now
        self.assertIs(self.run_quiet(d._watch_descent, 25.0, None), False)
        self.assertLess(self.clock.now - t0, 1.0)
        self.assertNotIn('CRITICAL', self.text())
        self.assertIn('height at arm is unknown', self.text())

    def test_a14_control_pg1g_false_fall(self):
        d, fcu = self.mk(path=PG1G, armed=False, mode='OFFBOARD', z=1.27, floor=1.27)
        with self.assertRaises(SystemExit) as c:
            self.run_quiet(d._watch_descent, 25.0, None)
        self.assertEqual(c.exception.code, 2)

    def test_a14_raises_landing_not_confirmed(self):
        d, fcu = self.mk(armed=False, mode='OFFBOARD', z=1.0, floor=1.0)      # разоружён на 1 м над высотой взвода 0
        with self.assertRaises(d.LandingNotConfirmed) as c:
            self.run_quiet(d._watch_descent, 25.0, 0.0)
        self.assertIsInstance(c.exception, SystemExit)
        self.assertEqual(c.exception.code, 2)
        self.assertIn('fell', str(c.exception))
        d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.0)                  # висит и не садится
        with self.assertRaises(d.LandingNotConfirmed) as c:
            self.run_quiet(d._watch_descent, 2.0, 0.0)
        self.assertEqual(c.exception.code, 3)
        self.assertIn('LAND TIMEOUT', str(c.exception))

    def test_a14_landed_low_without_arm_height_still_true(self):
        d, fcu = self.mk(armed=False, mode='OFFBOARD', z=0.05, floor=0.05)
        self.assertIs(self.run_quiet(d._watch_descent, 25.0, None), True)
        d, fcu = self.mk(armed=False, mode='OFFBOARD', z=0.05, floor=0.05)   # проверка М2: vz гаснет медленнее 0,5 с
        vz = [0.3]

        def tel(req, real=fcu.get_telemetry):
            r = real(req)
            r.vz = vz[0]
            return r
        d._get_telemetry_client = H.FakeClient('/get_telemetry', tel)
        fcu.at(1.0, lambda f: vz.__setitem__(0, 0.0))
        self.assertIs(self.run_quiet(d._watch_descent, 25.0, None), True)


# ===================================================================================================================== C: A-08
class C_A08_Armed(T):

    def test_a08_tristate(self):
        d, fcu = self.mk(armed=True, mode='OFFBOARD', z=1.0)
        self.assertIs(d.fcu_armed(), True)
        d._on_fcu_state(types.SimpleNamespace(connected=False, armed=False, mode=''))   # MAVROS: связь потеряна
        self.assertIsNone(d.fcu_armed())
        self.assertIs(d._fcu_is_armed(), True)
        d2, fcu2 = self.mk(armed=True, mode='OFFBOARD', z=1.0)
        fcu2.publishing = False
        self.clock.sleep(4.0)
        self.assertIsNone(d2.fcu_armed())                                              # состояние старше 3 с
        fcu2.publishing = True
        fcu2.armed = False
        fcu2.publish_state()
        self.assertIs(d2.fcu_armed(), False)
        self.assertIs(d2._fcu_is_armed(), False)

    def linkloss(self, path):
        d, fcu = self.mk(path=path, armed=True, mode='OFFBOARD', z=1.0, floor=0.0)
        b = backends.RealBackend.__new__(backends.RealBackend)
        b.d, b._det, b.land_asked = d, None, False
        fcu.publishing = False
        fcu.telemetry_state = False
        d._on_fcu_state(types.SimpleNamespace(connected=False, armed=False, mode=''))
        n = len(fcu.calls)
        return b.armed(), broker.armed_or_none(b), self.run_quiet(backends.land_anyway, b, 0.1), fcu.calls[n:]

    def test_a08_link_loss_not_disarmed(self):
        armed, rec, said, calls = self.linkloss(PG1H)
        self.assertIs(armed, True)
        self.assertIs(rec, True)
        self.assertIn('no fresh FCU state', said)      # брокер пробует посадку, сторож пилота: состояния нет -> ничего не шлёт
        self.assertEqual(calls, [])

    def test_a08_control_pg1g(self):
        armed, rec, said, calls = self.linkloss(PG1G)
        self.assertIs(armed, False)
        self.assertIs(rec, False)
        self.assertIsNone(said)


# ===================================================================================================================== C: A-01
class C_A01_Lease(T):

    def takeoff(self, lease, path=None):
        d, fcu = self.mk(path=path, lease=lease, armed=False, mode='POSCTL', z=0.0)
        t0 = self.clock.now
        ok = self.run_quiet(d.takeoff, 1.0)
        return ok, [c for c in fcu.calls if c[0] == 'navigate'], round(self.clock.now - t0, 1)

    def test_a01_no_lease_listener_refuses_takeoff(self):
        ok, navs, dt = self.takeoff(0)
        self.assertFalse(ok)
        self.assertEqual(navs, [])
        self.assertEqual(self.fcu.armed, False)
        self.assertIn('nobody listens to the script lease', self.text())
        self.assertGreaterEqual(dt, 3.0)

    def test_a01_control_pg1g_takes_off(self):
        ok, navs, dt = self.takeoff(0, path=PG1G)
        self.assertTrue(ok)
        self.assertTrue(navs and navs[0][1][4])

    def test_a01_listener_present_or_late(self):
        ok, navs, dt = self.takeoff(1)
        self.assertTrue(ok)
        self.assertTrue(navs[0][1][4])
        t0 = [None]

        def late(topic):
            if t0[0] is None:
                t0[0] = self.clock.now
            return 1 if self.clock.now - t0[0] >= 1.0 else 0
        ok, navs, dt = self.takeoff(late)
        self.assertTrue(ok)

    def test_a01_graph_error_fails_closed(self):
        def boom(topic):
            raise RuntimeError('graph not ready')
        ok, navs, dt = self.takeoff(boom)
        self.assertFalse(ok)
        self.assertEqual(navs, [])
        self.assertIn('graph not ready', self.text())


# ===================================================================================================================== C: A-10
class C_A10_Retry(T):

    def attempts(self, message, path=None):
        d, fcu = self.mk(path=path, armed=False, mode='POSCTL', z=0.0)
        n = []

        def h(req):
            n.append(req.auto_arm)
            res = H.NAVIGATE.Response()
            res.message = message
            return res
        d._navigate_client = H.FakeClient('/navigate', h)
        self.run_quiet(d.navigate_wait, z=1.0, frame_id='map', auto_arm=True, phase='TAKEOFF')
        return len(n)

    def test_a10_arming_failure_not_retried(self):
        self.assertEqual(self.attempts('Arming timed out: Preflight Fail: horizontal position unstable'), 1)
        self.assertEqual(self.attempts('No local position, check settings'), 5)

    def test_a10_control_pg1g(self):
        self.assertEqual(self.attempts('Arming timed out: Preflight Fail: horizontal position unstable', path=PG1G), 5)


# ===================================================================================================================== C: A-15
class C_A15_I2cLock(unittest.TestCase):

    def run_lock(self, path, timeout_s):
        old = H.DRONE_PY
        H.DRONE_PY = path
        try:
            d = H.load_drone()
        finally:
            H.DRONE_PY = old
        with tempfile.TemporaryDirectory() as td:
            d._I2C_LOCK_FILE = os.path.join(td, 'i2c_bus.lock')
            d._I2C_LOCK_TIMEOUT_S = 0.3
            holder = os.open(d._I2C_LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o666)
            fcntl.flock(holder, fcntl.LOCK_EX)                 # другой «процесс» завис с замком
            got = {}

            def run():
                t0 = time.monotonic()
                try:
                    with d._i2c_lock():
                        got['entered'] = True
                except Exception as e:
                    got['err'] = e
                got['dt'] = time.monotonic() - t0
            th = threading.Thread(target=run, daemon=True)
            th.start()
            th.join(timeout_s)
            alive = th.is_alive()
            fcntl.flock(holder, fcntl.LOCK_UN)                  # отпускаем (контроль pg1g иначе висит вечно)
            th.join(5.0)
            os.close(holder)
            with d._i2c_lock():                                 # свободный замок берётся сразу
                pass
            return alive, got

    def test_a15_lock_timeout(self):
        alive, got = self.run_lock(PG1H, 3.0)
        self.assertFalse(alive)
        self.assertIsInstance(got.get('err'), TimeoutError)
        self.assertIsInstance(got.get('err'), OSError)
        self.assertLess(got['dt'], 2.0)

    def test_a15_control_pg1g_hangs(self):
        alive, got = self.run_lock(PG1G, 1.0)
        self.assertTrue(alive)                                  # pg1g ждал, пока замок не отпустили


# ===================================================================================================================== D
class D_OldTests(unittest.TestCase):

    def test_pilot_guard_tests_pass(self):
        for fh in ('0', '1'):
            with self.subTest(BB_FLOOR_HOLD=fh):
                os.environ['BB_FLOOR_HOLD'] = fh
                try:
                    got, n = F.outcomes(PG, PG1H)
                finally:
                    os.environ['BB_FLOOR_HOLD'] = '0'
                self.assertEqual(n, 23)
                self.assertEqual(sorted(k for k, v in got.items() if v != 'ok'), [])

    def test_flight_guard_tests_same_as_pg1g(self):
        expected = {'1': {'test_guard_on_platform_hold_then_safe_land_is_not_a_fall': ('error', 'fail')}, '0': {}}
        for fh in ('0', '1'):
            with self.subTest(BB_FLOOR_HOLD=fh):
                os.environ['BB_FLOOR_HOLD'] = fh
                try:
                    gg, ng = F.outcomes(H, PG1G)
                    gh, nh = F.outcomes(H, PG1H)
                finally:
                    os.environ['BB_FLOOR_HOLD'] = '0'
                self.assertEqual((ng, nh), (87, 87))
                diff = {}
                for k in set(gg) | set(gh):
                    if gg.get(k) != gh.get(k):
                        diff[k.split(' ')[0].split('.')[-1]] = (gg.get(k), gh.get(k))
                self.assertEqual(diff, expected[fh])
                if fh == '0':
                    self.assertEqual(sorted(set(gh.values())), ['ok', 'skip'])

    def test_pg1g_rc_tests_on_pg1h(self):
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(G.C_GuardSeesMavrosRc)
        res = unittest.TestResult()
        with contextlib.redirect_stdout(io.StringIO()):
            suite.run(res)
        self.assertEqual((res.testsRun, len(res.failures), len(res.errors)), (3, 0, 0), res.failures + res.errors)


if __name__ == '__main__':
    unittest.main(verbosity=2)
