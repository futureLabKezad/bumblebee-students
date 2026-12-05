#!/usr/bin/env python3
"""test_pg1g.py (05.12.2026, Claude, главный чат Мака) - тесты drone.py pg1g (files/drone.py) против pg1f (cead4e98, стоит на e6b1).
pg1g: пульт - из MAVROS /mavros/mavros/in (так запуск дрона перенаправляет /mavros/rc/in), подписки на /uas1/mavlink_source нет ни у кого.
 A. Исходник: pg1g = pg1f + ровно две правки (обратная замена даёт cead4e98).
 B. Настоящий _init() на подставном узле: у любой программы список подписок = pg1f-программы полёта без /uas1/mavlink_source и с
    /mavros/mavros/in вместо /mavros/rc/in (тот же обработчик _on_rc_in, те же QoS); /mavros/rc/in и /uas1/mavlink_source - ни у кого.
 C. Пульт, пришедший через обработчик подписки /mavros/mavros/in, сторож видит: перехват стиком -> не командует; выключенный пульт (нули) ->
    «no valid channels»; пульта нет -> «no fresh RC».
 D. 23 теста сторожа (test_pilot_guard.py) проходят; 87 тестов стенда дают тот же итог по каждому тесту, что на pg1f.
Запуск: /usr/bin/python3 -I -B tests/test_pg1g.py   (ROS не нужен; использует помощники test_pg1f.py из пакета pg1f)"""
import hashlib
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROJ = os.path.dirname(ROOT)
PG1G = os.environ.get('PG1G_DRONE_PY') or os.path.join(ROOT, 'files', 'drone.py')   # PG1G_DRONE_PY - только для контроля на порчу
PG1F = os.path.join(PROJ, 'drone_pkg_pg1f_e6b1_20261204', 'files', 'drone.py')
SHA_PG1F = 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd'
SHA_PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(PROJ, 'drone_pkg_pg1f_e6b1_20261204', 'tests'))
os.environ['BASE_DRONE_PY'] = os.path.join(PROJ, 'drone_pkg_floor_hold_e6b1_20261127', 'files', 'drone.py')
import test_drone_flight_guards as H  # noqa: E402
import test_pilot_guard as PG  # noqa: E402
import test_pg1f as F  # noqa: E402      помощники load / real_init / outcomes

ARGV0 = ('/home/lb/flight.py', '/opt/bb_mission/bb_mission/broker.py', '', F.OFF_FOR[0], F.OFF_FOR[1], 'student.py')


def read(p):
    with open(p, 'rb') as f:
        return f.read()


class A_Source(unittest.TestCase):

    def test_inputs(self):
        self.assertEqual(hashlib.sha256(read(PG1F)).hexdigest(), SHA_PG1F)
        if not os.environ.get('PG1G_DRONE_PY'):
            self.assertEqual(hashlib.sha256(read(PG1G)).hexdigest(), SHA_PG1G)

    def test_pg1g_is_pg1f_plus_two_edits(self):
        g = read(PG1G).decode('utf-8')
        a = ("    # pg1g (05.12.2026): the launch remaps MAVROS /mavros/rc/in -> /mavros/mavros/in (mavros_scoped_config.py), as it does for arming\n"
             "    _node.create_subscription(RCIn, '/mavros/mavros/in', _on_rc_in,")
        b = "    _node.create_subscription(RCIn, '/mavros/rc/in', _on_rc_in,"
        c = ("    # pg1g: no subscription to /uas1/mavlink_source any more (RC comes from /mavros/mavros/in above; ~40 % of a core saved per process).\n"
             "    # _on_mavlink_source and RC_STREAM stay only for reference and tests.\n")
        d = ("    if RC_STREAM:   # pg1f: not in notify_manager.py / wifi_manager.py\n"
             "        _node.create_subscription(Mavlink, '/uas1/mavlink_source', _on_mavlink_source,\n"
             "                                  QoSProfile(depth=100, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE))   # pg1c: RC_CHANNELS\n")
        self.assertEqual(g.count(a), 1)
        self.assertEqual(g.count(c), 1)
        back = g.replace(a, b).replace(c, d)
        self.assertEqual(hashlib.sha256(back.encode('utf-8')).hexdigest(), SHA_PG1F)


class B_Subscriptions(unittest.TestCase):

    def test_every_process_gets_rc_from_mavros_and_no_stream(self):
        flight_f, clients_f = F.real_init(F.load(PG1F, '/home/lb/flight.py'))
        want = []
        for typ, topic, cb, qos in flight_f:
            if topic == '/uas1/mavlink_source':
                continue
            want.append((typ, '/mavros/mavros/in' if topic == '/mavros/rc/in' else topic, cb, qos))
        for argv0 in ARGV0:
            subs, clients = F.real_init(F.load(PG1G, argv0))
            self.assertEqual(subs, want, argv0)
            self.assertEqual(clients, clients_f, argv0)
            topics = [t for _, t, _, _ in subs]
            self.assertNotIn('/uas1/mavlink_source', topics, argv0)
            self.assertNotIn('/mavros/rc/in', topics, argv0)
            rc = [x for x in subs if x[1] == '/mavros/mavros/in']
            self.assertEqual(len(rc), 1, argv0)
            self.assertEqual((rc[0][0], rc[0][2]), ('RCIn', '_on_rc_in'), argv0)

    def test_pg1f_control(self):
        """Контроль: у pg1f программа полёта слушает поток и старое имя - тест видит именно то, что меняет pg1g."""
        subs, _ = F.real_init(F.load(PG1F, '/home/lb/flight.py'))
        topics = [t for _, t, _, _ in subs]
        self.assertIn('/uas1/mavlink_source', topics)
        self.assertIn('/mavros/rc/in', topics)


class C_GuardSeesMavrosRc(PG.Base):
    """Пульт приходит через тот обработчик, который pg1g вешает на /mavros/mavros/in."""
    drone_path = PG1G

    def rc_cb(self):
        subs = {}

        class Node:
            def create_subscription(self, typ, topic, cb, qos):
                subs[topic] = cb
        n = self.d._node
        self.d._node = Node()
        try:
            F.real_init.__globals__  # noqa: B018 (только чтобы явно сослаться на помощника)
            d2 = F.load(PG1G, '/home/lb/flight.py')
            s2, _ = F.real_init(d2)
        finally:
            self.d._node = n
        name = [cb for _, t, cb, _ in s2 if t == '/mavros/mavros/in'][0]
        return getattr(self.d, name)

    def test_stick_takeover_via_mavros_topic(self):
        """Как test_pilot_guard.test_rc_newer_than_state, но пульт - через обработчик подписки /mavros/mavros/in."""
        for name, ch, block in (('roll +60 %', (0, 1800), True), ('CH8 kill', (7, 1999), True), ('roll +10 %', (0, 1550), False)):
            with self.subTest(name):
                d, fcu = self.make(armed=False, mode='OFFBOARD', z=0.0)
                cb = self.rc_cb()
                base = [1499, 1500, 1499, 1497, 1000, 1000, 1500, 1000]
                fcu.publishing = False
                cb(types.SimpleNamespace(channels=list(base)))      # опора в момент взвода
                fcu.armed = True
                fcu.publish_state()
                self.clock.now += 0.01
                c = list(base)
                c[ch[0]] = ch[1]
                cb(types.SimpleNamespace(channels=c))               # пульт новее состояния
                got, why = self.run_quiet(d.pilot_has_control, wait_fresh=False)
                self.assertEqual(got, block, '%s: why=%r' % (name, why))

    def test_transmitter_off_zeros(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.rc_cb()(types.SimpleNamespace(channels=[0] * 16))
        has, why = d.pilot_has_control()
        self.assertFalse(has)
        self.assertIn('no valid channels', why)

    def test_no_rc(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        has, why = d.pilot_has_control()
        self.assertFalse(has)
        self.assertIn('no fresh RC', why)


class D_OldTests(unittest.TestCase):

    def test_pilot_guard_tests_pass(self):
        got, n = F.outcomes(PG, PG1G)
        self.assertEqual(n, 23)
        self.assertEqual(sorted(k for k, v in got.items() if v != 'ok'), [])

    def test_flight_guard_tests_same_as_pg1f(self):
        gf, nf = F.outcomes(H, PG1F)
        gg, ng = F.outcomes(H, PG1G)
        self.assertEqual(nf, ng)
        self.assertEqual(gg, gf)


if __name__ == '__main__':
    unittest.main(verbosity=2)
