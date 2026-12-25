# -*- coding: utf-8 -*-
"""bb_mission 0.3.1 — тесты на правки по аудиту 15.12.2026 (audit_shmel_code_20261212/ОТЧЁТ.md).
B-01 ожидание ответа детектора, B-02 исключения брокера, B-03 целые числа светодиодов, B-04 своя посадка,
B-05 печать без буфера, B-12 закрытие ROS, B-17 отправка в сокет со сроком, B-18 причина отказа, B-19 бюджет.
Без ROS и без дрона: rclpy/std_msgs подменены заглушками там, где нужен RealBackend."""
import json
import os
import socket
import sys
import threading
import time
import types
import unittest

from common import ROOT, run_child, events  # noqa: F401  (common puts ROOT on sys.path)

PKG = os.path.join(ROOT, 'bb_mission')


def src(name):
    with open(os.path.join(PKG, name), encoding='utf-8') as f:
        return f.read()


# --- stand-ins for rclpy.qos and std_msgs.msg (only what RealBackend.__init__ imports) -------------------------
def install_ros_stubs():
    qos = types.ModuleType('rclpy.qos')

    class _E:
        RELIABLE = TRANSIENT_LOCAL = KEEP_LAST = 0
    qos.QoSDurabilityPolicy = qos.QoSHistoryPolicy = qos.QoSReliabilityPolicy = _E
    qos.QoSProfile = lambda **kw: kw
    rclpy = sys.modules.get('rclpy') or types.ModuleType('rclpy')
    rclpy.qos = qos
    msg = types.ModuleType('std_msgs.msg')
    msg.String = type('String', (), {})
    std = types.ModuleType('std_msgs')
    std.msg = msg
    sys.modules.update({'rclpy': rclpy, 'rclpy.qos': qos, 'std_msgs': std, 'std_msgs.msg': msg})


class FakeNode:
    """create_subscription returns at once; the latched message comes LATER from another thread (as DDS does)."""

    def __init__(self, answer, delay):
        self.answer, self.delay = answer, delay

    def create_subscription(self, typ, topic, cb, qos):
        if self.answer is not None:
            m = types.SimpleNamespace(data=json.dumps(self.answer))
            threading.Timer(self.delay, cb, args=(m,)).start()
        return object()


def drone_module(answer=None, delay=0.3, init_raises=None):
    d = types.SimpleNamespace()

    def _init():
        if init_raises:
            raise init_raises
        d._node = FakeNode(answer, delay)
    d._init = _init
    return d


class B01_DetectorAnswerComesLater(unittest.TestCase):
    def setUp(self):
        install_ros_stubs()
        from bb_mission.backends import RealBackend
        self.RB = RealBackend

    def test_the_answer_is_not_there_at_once_but_comes(self):
        b = self.RB(drone_module({'sha': 'abc', 'accepted': True}, delay=0.3))
        self.assertIsNone(b.detector_sha(), 'right after the subscription there is no answer yet (the audit B-01 race)')
        t = time.monotonic()
        self.assertTrue(b.wait_detector(3.0))
        self.assertLess(time.monotonic() - t, 2.0, 'returns as soon as the answer came')
        self.assertEqual(b.detector_sha(), 'abc')

    def test_a_refusal_is_an_answer_too(self):
        b = self.RB(drone_module({'sha': 'abc', 'accepted': False}, delay=0.1))
        self.assertTrue(b.wait_detector(3.0))
        self.assertIsNone(b.detector_sha(), 'not accepted -> no sha -> the preflight refuses')

    def test_no_detector_waits_at_most_the_timeout(self):
        b = self.RB(drone_module(None))
        t = time.monotonic()
        self.assertFalse(b.wait_detector(0.4))
        self.assertLess(time.monotonic() - t, 1.5)

    def test_B18_an_init_error_is_kept_with_its_reason(self):
        b = self.RB(drone_module(init_raises=RuntimeError('no rclpy context')))
        self.assertIn('no rclpy context', b.init_error)
        self.assertFalse(b.wait_detector(5.0), 'no subscription: nothing to wait for')

    def test_the_wait_is_long_enough_and_says_why(self):
        from bb_mission import broker
        self.assertGreaterEqual(broker.DETECTOR_WAIT_S, 3.0)
        self.assertIn('the detector did not answer about its map', src('broker.py'))

    def test_the_broker_waits_before_it_compares(self):
        s = src('broker.py')
        i_wait, i_cmp = s.find('waited(DETECTOR_WAIT_S)'), s.find("if backend.detector_sha() != expected:\n        if getattr")
        self.assertTrue(0 < i_wait < i_cmp, 'the preflight must wait for the detector before it compares the sha')


class B04_OwnLandingIsNotThePilot(unittest.TestCase):
    def b(self, guard_says, land_asked, fcu):
        return types.SimpleNamespace(pilot_guard=lambda: guard_says, land_asked=land_asked, fcu=lambda: fcu)

    def test_own_auto_land(self):
        from bb_mission.backends import pilot_mode
        self.assertIsNone(pilot_mode(self.b('AUTO.LAND', True, (True, 'AUTO.LAND', True)), fresh=True))

    def test_a_landing_we_did_not_ask_for_is_still_the_pilot_or_a_failsafe(self):
        from bb_mission.backends import pilot_mode
        self.assertEqual(pilot_mode(self.b('AUTO.LAND', False, (True, 'AUTO.LAND', False)), fresh=True), 'AUTO.LAND')

    def test_a_manual_mode_wins_even_after_our_landing_request(self):
        from bb_mission.backends import pilot_mode
        self.assertEqual(pilot_mode(self.b('POSCTL', True, (True, 'POSCTL', True)), fresh=True), 'POSCTL')
        self.assertEqual(pilot_mode(self.b('RC: throttle', True, (True, 'AUTO.LAND', True)), fresh=True), 'RC: throttle')


class B03_LightNumbersStayWhole(unittest.TestCase):
    def call(self, name, args, kw=None):
        from bb_mission.student_drone import StudentDrone
        got = {}

        def light(n, *a, **k):
            got['a'], got['k'] = a, k
            return [v & 0xFF for v in a[:3] if v is not None] if n in ('led_solid', 'led_blink') else None
        fake = types.SimpleNamespace(b=types.SimpleNamespace(light=light),
                                     LIGHT_DURATION_POS=StudentDrone.LIGHT_DURATION_POS)
        StudentDrone.light(fake, name, list(args), dict(kw or {}))
        return got

    def test_led_solid_by_position_reaches_drone_py_as_int(self):
        got = self.call('led_solid', [255, 0, 0])
        self.assertEqual(got['a'], (255, 0, 0))
        self.assertTrue(all(type(v) is int for v in got['a']))

    def test_led_blink_with_a_fraction_keeps_the_fraction(self):
        got = self.call('led_blink', [0, 255, 0, 2.5, 3])
        self.assertEqual([type(v) for v in got['a']], [int, int, int, float, int])

    def test_whole_float_from_the_program_becomes_int(self):
        got = self.call('led_solid', [], {'r': 10.0, 'g': 0, 'b': 0})
        self.assertIs(type(got['k']['r']), int)

    def test_nan_stays_refused_as_before(self):
        got = self.call('led_solid', [float('nan'), 0, 0])
        self.assertIsNone(got['a'][0])


class B02_TheBrokerDoesNotDie(unittest.TestCase):
    """The programs of the audit's repro B21 (fake backend, the program in its own child process)."""

    def end_of(self, program):
        code, msgs = run_child(program)
        ends = [m for m in msgs if m.get('type') == 'end']
        self.assertEqual(len(ends), 1, 'exactly one end record: %r' % msgs[-3:])
        self.assertNotIn('broker error', ends[0]['reason'], 'the main loop itself copes; the last net (crash_landing) is not needed')
        return code, ends[0], msgs

    def test_a_lone_surrogate_in_flight(self):
        code, end, _ = self.end_of('import drone\ndrone.takeoff(height=0.9)\ndrone.hover(1)\ntry:\n'
                                   "    drone.marker_xy('\\ud800')\nexcept Exception:\n    pass\ndrone.land()\n")
        self.assertIsNot(end.get('armed'), True, 'the drone is not left armed')

    def test_a_stderr_line_that_is_json_but_no_object(self):
        code, end, _ = self.end_of("import drone\nclass E(Exception):\n    pass\nclass A:\n    def __del__(self):\n"
                                   "        raise E('x\\n[1]')\ndrone.takeoff(height=0.9)\na = A()\ndel a\n")
        self.assertIsNot(end.get('armed'), True)

    def test_crash_landing_lands_and_reports(self):
        from bb_mission import broker
        calls = []
        fake = types.SimpleNamespace(armed=lambda: True, pilot_guard=lambda: '', fcu=lambda: None,
                                     safe_land=lambda *a: calls.append('safe_land') or True, land=lambda: None)
        out = []
        old_live, old_emit = dict(broker.LIVE), broker.emit
        broker.LIVE.update(backend=fake, child=None, speed=0.5)
        broker.emit = out.append
        try:
            self.assertEqual(broker.crash_landing(UnicodeEncodeError('utf-8', '\ud800', 0, 1, 'surrogates')), 1)
        finally:
            broker.LIVE.clear()
            broker.LIVE.update(old_live)
            broker.emit = old_emit
        self.assertEqual(calls, ['safe_land'])
        self.assertEqual(out[-1]['type'], 'end')
        self.assertIn('broker error: UnicodeEncodeError', out[-1]['reason'])


class B02_TheLastNet(unittest.TestCase):
    def test_an_exception_out_of_run_lands_and_reports(self):
        from bb_mission import broker
        calls, out = [], []
        fake = types.SimpleNamespace(armed=lambda: True, pilot_guard=lambda: '', fcu=lambda: None,
                                     safe_land=lambda *a: calls.append('safe_land') or True, land=lambda: None)

        def boom(argv=None):
            broker.LIVE.update(backend=fake)
            raise KeyError('inside the main loop')
        old_run, old_emit = broker.run, broker.emit
        broker.run, broker.emit = boom, out.append
        try:
            import io
            from contextlib import redirect_stdout
            with redirect_stdout(io.StringIO()):
                self.assertEqual(broker.main(['--x']), 1)
        finally:
            broker.run, broker.emit = old_run, old_emit
            broker.LIVE.update(backend=None, child=None)
        self.assertEqual(calls, ['safe_land'])
        self.assertTrue(out and out[-1]['type'] == 'end' and 'KeyError' in out[-1]['reason'])

    def test_crash_landing_kills_the_program(self):
        import subprocess
        from bb_mission import broker
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True)
        old_emit = broker.emit
        broker.emit = lambda m: None
        broker.LIVE.update(backend=None, child=child)
        try:
            broker.crash_landing(RuntimeError('x'))
            self.assertIsNotNone(child.wait(5.0))
        finally:
            broker.emit = old_emit
            broker.LIVE.update(backend=None, child=None)
            if child.poll() is None:
                child.kill()


class B12_RosCloses(unittest.TestCase):
    def test_close_shuts_ros_down_in_the_order_of_drone_py(self):
        from bb_mission import ros_iface
        calls = []
        ex = types.SimpleNamespace(shutdown=lambda timeout_sec=None: calls.append('executor'))
        fake_rclpy = types.ModuleType('rclpy')
        fake_rclpy.get_global_executor = lambda: ex
        fake_rclpy.ok = lambda: True
        fake_rclpy.shutdown = lambda: calls.append('rclpy.shutdown')
        saved = sys.modules.get('rclpy')
        sys.modules['rclpy'] = fake_rclpy
        try:
            r = object.__new__(ros_iface.RealRos)
            r.node = types.SimpleNamespace(destroy_node=lambda: calls.append('destroy_node'))
            r._spin = types.SimpleNamespace(join=lambda t=None: calls.append('join'))
            r.close()
        finally:
            if saved is None:
                sys.modules.pop('rclpy', None)
            else:
                sys.modules['rclpy'] = saved
        self.assertEqual(calls, ['executor', 'join', 'rclpy.shutdown', 'destroy_node'])


class B05_PrintsAreNotBuffered(unittest.TestCase):
    def test_both_starts_of_the_program_use_u(self):
        self.assertIn("'-I', '-B', '-u', STUDENT_STUB", src('broker.py'))
        self.assertIn("'-I', '-B', '-u', os.path.join(HERE, 'student_stub.py')", src('student_host.py'))


class B17_SendHasADeadline(unittest.TestCase):
    def test_a_side_that_never_reads(self):
        from bb_mission.sandbox import Lines
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        res = {}

        def flood():                      # in a thread: a blind sendall would hang -- the test must FAIL, not hang
            try:
                for _ in range(100000):
                    Lines(a).send({'ch': 'out', 'line': 'x' * 4000}, deadline_s=0.3)
                res['r'] = 'no error'
            except OSError as e:
                res['r'] = e
        th = threading.Thread(target=flood, daemon=True)
        th.start()
        th.join(15.0)
        try:
            self.assertFalse(th.is_alive(), 'send() hangs on a side that never reads')
            self.assertIsInstance(res.get('r'), OSError)
        finally:
            b.close()                     # wakes a hung sendall too (EPIPE)
            a.close()

    def test_a_lone_surrogate_does_not_break_the_link(self):
        from bb_mission.sandbox import Lines
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            Lines(a).send({'ch': 'rpc', 'line': 'x\ud800y'})
            got = Lines(b).feed()
            self.assertEqual(got[0]['line'], 'x\ud800y')
        finally:
            a.close()
            b.close()

    def test_a_side_that_reads_gets_everything(self):
        from bb_mission.sandbox import Lines
        a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        got = []

        def reader():
            other = Lines(b)
            while len(got) < 300 and not other.eof:
                got.extend(other.feed())
        th = threading.Thread(target=reader)
        th.start()
        lines = Lines(a)
        for i in range(300):
            lines.send({'n': i, 'line': 'ü' * 1000})
        th.join(10)
        a.close()
        b.close()
        self.assertEqual([m['n'] for m in got], list(range(300)))
        self.assertEqual(got[0]['line'], 'ü' * 1000, 'non-ASCII text arrives unchanged (sent as \\u escapes)')


class B12_B19_Server(unittest.TestCase):
    def test_the_server_closes_ros_after_serving(self):
        s = src('mission_server.py')
        self.assertLess(s.find('srv.serve_forever()'), s.find("closer = getattr(ros, 'close', None)"))
        self.assertIn('def close(self):', src('ros_iface.py'))

    def test_a_budget_over_the_unit_limit_is_refused(self):
        import io
        from contextlib import redirect_stderr
        from bb_mission import mission_server
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            mission_server.main(['--data', '/nonexistent_bbm', '--fake', '--budget', '400'])
        self.assertIn('RuntimeMaxSec=450', err.getvalue(), 'refused for the budget, not for another argument')


if __name__ == '__main__':
    unittest.main()
