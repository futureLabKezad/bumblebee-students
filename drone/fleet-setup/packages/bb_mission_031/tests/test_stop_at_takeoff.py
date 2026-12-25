"""Review 25.11, Н1 (v4): a Stop at the instant of the takeoff command. PC only (WSL).

Before: the broker looked at the Stop when a command came in, then asked the drone a few things, and only
then armed. A Stop in between was not seen: the fake drone armed, showed the whole takeoff and only then
landed (the package's own test was red in 5 runs of 10; the same in the package before all fixes).

Nothing here depends on timing. The Stop is the broker's real signal (SIGINT), sent from an exact place in
the code; the test goes on when the broker's handler has run. What is checked is the ORDER MARK the broker
writes for every stopped run: which came first in the broker, the stop or the decision to arm.

  T1  Stop after the command came in, before the arming: no arming, the mark says "the stop was first".
      The fake drone is BLIND here (it would arm): the layer above must refuse by itself.
  T2  Stop between the broker's check and the arming itself: the fake drone refuses like drone.py does
      (navigate_wait looks at should_land before it sends anything). The mark says "the arming was first",
      and the drone is still never armed.
  T3  Stop while the takeoff leg is being made: the leg is not shown, the drone is never shown armed.
  T4  Stop in the air: the mark says "the arming was first"; no point of the leg after the Stop, then only
      down, landed at the end.
  T5  Stop at the start of a flight command in the air: the leg does not start (like drone.py), the drone
      lands where it is.
  T6  the same order mark through the plain layer (no broker): setdefault decides, one step.
  T7, T8  (review 25.11, Н5) a drone that cannot say whether it is armed does not cost a run its end line.

v5, after the independent review of v4 (26.11, П1-П8) -- what the tests above did not hold:
  T1b the PLACE of the broker's look at the stop: a Stop right after the last question to the drone (the fake
      is blind) still means no arming. (Put back before the questions, all tests of v4 stayed green.)
  T2b, T5b  the fake drone looks at the stop ONCE: a Stop between its look and the making of the leg does not
      show the whole leg (v4 had two readings there, two lines apart).
  T5c the layer above the drone does not start a flight leg after a Stop by itself (the fake is blind).
  T4, T9  how LONG the drone is in the air after the Stop: the order mark line says when the broker got the
      stop, on the clock of the positions; an armed drone is seen no longer than LANDS_WITHIN s after it.
      T9: a Stop between two commands (the main loop of the broker lands, not the command).
  T10, T10b  a run stopped by the broker's own watchdog thread has its order mark too (before and after takeoff).
  T11 a run that drone.py ended on the ground (sys.exit inside a command): the stop was first.
  T12 the words of the two marks.
tests/control_python.py takes each part out again: these tests must fail then.
"""
import json
import math
import os
import re
import signal
import time
import unittest
from unittest import mock

from common import MP, events, run_child

from bb_mission import broker, student_drone
from bb_mission.backends import FakeBackend
from bb_mission.guards import Guard, ProgramStopped

from bbflight.fakedrone import FakeDrone

PROGRAM = '''import drone
drone.require_map('field_real')
try:
    drone.takeoff(height=0.9)
    drone.hover(1.0)
    drone.fly_to_marker(2, speed=0.10)
    drone.hover(1.0)
finally:
    drone.land_on_marker(0)
'''
ARMING = 'arming and takeoff'
REFUSED = 'stopped by STOP before arming — no takeoff'
LANDING = 'stopped by STOP — landing where it is'
NEAR = 0.002                           # m: the fake drone reports its place in millimetres
MARKS = (broker.ORDER_STOP_FIRST, broker.ORDER_ARMING_FIRST)
STOP_AT = re.compile(r'; the broker got the stop at t=(\d+\.\d\d) s$')
# Flight seconds an armed drone may be seen after the broker got the Stop. The longest landing of this flight
# (from 0.9 m, one 0.2 s step of a wait before it) takes 3.4 s; review 26.11: a drone that hung for 60 s before
# it landed, and a takeoff shown whole after the Stop (16.6 s), passed every test of v4.
LANDS_WITHIN = 5.0
MAIN_LOOP_LANDING = 'STOP — landing'


def mark_of(text):
    for m in MARKS:
        if text.startswith(m):
            return m
    return None


class Stop:
    """Sends this process the broker's Stop signal, once, and returns when the broker's handler has run."""

    def __init__(self):
        self.sent = False
        self.seen = False

    def now(self):
        if self.sent:
            return
        self.sent = True
        signal.raise_signal(signal.SIGINT)
        for _ in range(10 ** 6):               # the handler runs between two steps of this loop
            if self.seen:
                return
        raise AssertionError('the Stop handler of the broker did not run')


class ServerGone:
    """Not the app's Stop: the broker's own watchdog thread finds that its mission server is gone (the
    parent process is another one) and stops the run. now() returns when the watchdog has asked for the stop."""

    def __init__(self):
        self.sent = False
        self.seen = False
        self.real = os.getppid

    def getppid(self):
        return self.real() + (1 if self.sent else 0)

    def now(self):
        if self.sent:
            return
        self.sent = True
        t0 = time.monotonic()
        while not self.seen:
            if time.monotonic() - t0 > 10:
                raise AssertionError('the watchdog of the broker did not stop the run')
            time.sleep(0.01)


class Runs:
    """What the test classes below share (no tests in here)."""

    def setUp(self):
        old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
        self.addCleanup(lambda: [signal.signal(s, h) for s, h in old.items()])
        self.stop = Stop()
        real_request_stop = FakeBackend.request_stop

        def request_stop(b):
            real_request_stop(b)
            self.stop.seen = True
        p = mock.patch.object(FakeBackend, 'request_stop', request_stop)
        p.start()
        self.addCleanup(p.stop)

    def run_with(self, target, name, wrapper, quirks='', reason='stopped: STOP'):
        """Run PROGRAM through the real broker with `target.name` wrapped; returns the messages."""
        with mock.patch.object(target, name, wrapper):
            code, msgs = run_child(PROGRAM, extra=(['--fake-quirks', quirks] if quirks else []))
        self.assertTrue(self.stop.sent, 'the place where the Stop is sent was never reached')
        self.assertEqual(code, 1)
        self.assertEqual(msgs[-1]['type'], 'end')
        self.assertEqual((msgs[-1]['reason'], msgs[-1]['ok'], msgs[-1]['armed']), (reason, False, False))
        return msgs

    def marks(self, msgs):
        return [mark_of(m['text']) for m in events(msgs) if mark_of(m['text'])]

    def stop_t(self, msgs):
        """When the broker got the stop, as its order mark line says it (the clock of the positions)."""
        lines = [m['text'] for m in events(msgs) if mark_of(m['text'])]
        self.assertEqual(len(lines), 1, lines)
        at = STOP_AT.search(lines[0])
        self.assertIsNotNone(at, 'the order mark does not say when the stop came: %r' % lines[0])
        return float(at.group(1))

    def flew_on(self, msgs):
        """Flight seconds for which an armed drone is seen after the broker got the stop."""
        t0 = self.stop_t(msgs)
        later = [m['t'] for m in msgs if m['type'] == 'pos' and m.get('armed') and m['t'] > t0]
        return max(later) - t0 if later else 0.0

    def texts(self, msgs, start):
        return [m['text'] for m in events(msgs) if m['text'].startswith(start)]

    def armed_pos(self, msgs):
        return [m for m in msgs if m['type'] == 'pos' and m.get('armed')]


class AtTheTakeoff(Runs, unittest.TestCase):
    def test_T1_a_stop_before_the_arming_means_no_arming(self):
        real = Guard.takeoff

        def takeoff(guard, *a, **kw):          # the first thing the takeoff command does: the Stop comes here
            self.stop.now()
            return real(guard, *a, **kw)
        msgs = self.run_with(Guard, 'takeoff', takeoff, quirks='blind')
        self.assertEqual(self.marks(msgs), [broker.ORDER_STOP_FIRST])
        self.assertEqual(self.armed_pos(msgs), [], 'the drone was armed although the Stop was there first')
        self.assertEqual(self.texts(msgs, ARMING), [])
        self.assertEqual(self.texts(msgs, REFUSED), [REFUSED])
        self.stop_t(msgs)                      # the mark says when (the check before the program took 3 s)

    def test_T1b_a_stop_right_after_the_last_question_to_the_drone_means_no_arming(self):
        # review 26.11, П1: the look at the stop must stand AFTER the questions to the drone (position, markers)
        real = student_drone.StudentDrone.markers_in_view

        def markers_in_view(sd):
            n = real(sd)                       # the last question is answered; the look at the stop comes next
            self.stop.now()
            return n
        msgs = self.run_with(student_drone.StudentDrone, 'markers_in_view', markers_in_view, quirks='blind')
        self.assertEqual(self.marks(msgs), [broker.ORDER_STOP_FIRST])
        self.assertEqual(self.armed_pos(msgs), [], 'the drone was armed: the look at the stop stands too early')
        self.assertEqual(self.texts(msgs, ARMING), [])
        self.assertEqual(self.texts(msgs, REFUSED), [REFUSED])

    def test_T2_a_stop_right_before_the_arming_itself_the_drone_refuses_like_drone_py(self):
        real = FakeBackend.takeoff

        def takeoff(b, *a, **kw):              # the broker has decided to arm; the drone has not started yet
            self.stop.now()
            return real(b, *a, **kw)
        msgs = self.run_with(FakeBackend, 'takeoff', takeoff)
        self.assertEqual(self.marks(msgs), [broker.ORDER_ARMING_FIRST])
        self.assertEqual(len(self.texts(msgs, ARMING)), 1)
        self.assertEqual(self.armed_pos(msgs), [], 'the fake drone armed after the Stop: drone.py does not')
        self.assertEqual(self.texts(msgs, LANDING), [LANDING])

    def stop_inside_the_fake(self, leg):
        """-> a wrapper of FakeBackend._do: the Stop comes after the fake has looked at the stop (none was
        there) and before it makes the leg `leg`."""
        real = FakeBackend._do
        at = {}

        def _do(b, fn, *a, **kw):
            if getattr(fn, '__name__', '') == leg and not self.stop.sent:
                at['pos'], at['t'] = (b.fd.x, b.fd.y, b.fd.z), b.fd.t
                self.stop.now()
            return real(b, fn, *a, **kw)
        return _do, at

    def test_T2b_a_stop_between_the_look_of_the_fake_and_its_takeoff_leg_shows_no_takeoff(self):
        # review 26.11, П3: the fake read the stop flag twice, two lines apart; a Stop between the two readings
        # was taken for "was there before the leg" and the whole takeoff was shown (16.6 s, up to 0.79 m)
        _do, _at = self.stop_inside_the_fake('takeoff')
        msgs = self.run_with(FakeBackend, '_do', _do)
        self.assertEqual(self.marks(msgs), [broker.ORDER_ARMING_FIRST])
        self.assertEqual(self.armed_pos(msgs), [], 'a takeoff was shown after the Stop')
        self.assertEqual(self.texts(msgs, LANDING), [LANDING])
        self.assertEqual(self.flew_on(msgs), 0.0)

    def test_T3_a_stop_while_the_takeoff_leg_is_made_the_leg_is_not_shown(self):
        real = FakeDrone.takeoff

        def takeoff(fd, *a, **kw):
            ok = real(fd, *a, **kw)            # the whole leg is made in no time; the Stop comes before it is shown
            self.stop.now()
            return ok
        msgs = self.run_with(FakeDrone, 'takeoff', takeoff)
        self.assertEqual(self.marks(msgs), [broker.ORDER_ARMING_FIRST])
        self.assertEqual(self.armed_pos(msgs), [], 'a leg made while the Stop came was shown')
        self.assertEqual(self.texts(msgs, LANDING), [LANDING])

    def test_T4_a_stop_in_the_air_no_more_of_the_leg_then_only_down(self):
        real = broker.emit
        at = {}

        def emit(msg):
            real(msg)
            if msg.get('type') == 'pos' and msg.get('armed') and msg['z'] > 0.5 and not self.stop.sent:
                at['pos'] = msg                # climbing, 0.5 m up: the Stop comes with this point
                self.stop.now()
        msgs = self.run_with(broker, 'emit', emit)
        self.assertEqual(self.marks(msgs), [broker.ORDER_ARMING_FIRST])
        k = msgs.index(at['pos'])
        after = msgs[k + 1:]
        said = [i for i, m in enumerate(after) if m.get('text') == LANDING]
        self.assertEqual(len(said), 1, 'the broker did not say that it has the Stop')
        self.assertEqual([m for m in after[:said[0]] if m['type'] == 'pos'], [], 'the leg went on after the Stop')
        down = [at['pos']] + [m for m in after if m['type'] == 'pos']
        self.assertGreater(len(down), 1, 'no landing shown')     # (the fake shows a landing after a cut leg as its last point)
        for a, b in zip(down, down[1:]):
            self.assertLessEqual(b['z'], a['z'] + 1e-9, 'the drone climbed after the Stop')
            self.assertLess(math.hypot(b['x'] - a['x'], b['y'] - a['y']), NEAR, 'the drone flew on after the Stop')
        self.assertFalse(down[-1]['armed'])
        self.assertLess(down[-1]['z'], at['pos']['z'] - 0.3, 'the drone did not come down')
        # review 26.11, П4: the mark says when the broker got the stop (this point was being shown: the clock
        # of the fake stands at the point before it, one step of 0.2 s) ... and how long the drone stayed up
        self.assertLessEqual(self.stop_t(msgs), at['pos']['t'])
        self.assertGreaterEqual(self.stop_t(msgs), at['pos']['t'] - 0.25)
        self.assertLessEqual(self.flew_on(msgs), LANDS_WITHIN, 'the drone stayed in the air too long after the Stop')

    def test_T5_a_stop_at_the_start_of_a_flight_in_the_air_the_leg_does_not_start(self):
        real = FakeBackend.fly_to
        at = {}

        def fly_to(b, *a, **kw):
            at['pos'], at['t'] = (b.fd.x, b.fd.y, b.fd.z), b.fd.t
            self.stop.now()
            return real(b, *a, **kw)
        msgs = self.run_with(FakeBackend, 'fly_to', fly_to)
        self.assertEqual(self.marks(msgs), [broker.ORDER_ARMING_FIRST])
        said = [i for i, m in enumerate(msgs) if m.get('text') == LANDING]
        self.assertEqual(len(said), 1)
        after = [m for m in msgs[said[0]:] if m['type'] == 'pos']
        self.assertGreater(len(after), 0, 'no landing shown')
        x0, y0, z = at['pos']
        self.assertGreater(z, 0.5, 'the drone was not in the air: this test did not test a flight')
        for m in [m for m in msgs if m['type'] == 'pos' and m['t'] >= at['t']]:      # from the Stop on
            self.assertLess(math.hypot(m['x'] - x0, m['y'] - y0), NEAR,
                            'a flight asked for after the Stop was flown: drone.py does not start it')
            self.assertLessEqual(m['z'], z + NEAR)
            z = m['z']
        self.assertFalse(after[-1]['armed'])
        self.assertLessEqual(self.flew_on(msgs), LANDS_WITHIN)

    def test_T5b_a_stop_between_the_look_of_the_fake_and_its_flight_leg_shows_no_flight(self):
        # review 26.11, П3, the same gap in fly_to
        _do, at = self.stop_inside_the_fake('fly_to')
        msgs = self.run_with(FakeBackend, '_do', _do)
        self.assertEqual(self.marks(msgs), [broker.ORDER_ARMING_FIRST])
        x0, y0, z = at['pos']
        self.assertGreater(z, 0.5, 'the drone was not in the air: this test did not test a flight')
        after = [m for m in msgs if m['type'] == 'pos' and m['t'] >= at['t']]
        self.assertGreater(len(after), 0, 'no landing shown')
        for m in after:
            self.assertLess(math.hypot(m['x'] - x0, m['y'] - y0), NEAR, 'a leg was shown after the Stop')
            self.assertLessEqual(m['z'], z + NEAR)
            z = m['z']
        self.assertFalse(after[-1]['armed'])
        self.assertLessEqual(self.flew_on(msgs), LANDS_WITHIN)

    def test_T5c_a_stop_at_the_start_of_a_flight_command_the_layer_above_does_not_ask_the_drone(self):
        # review 26.11, П2: with a blind fake the leg asked for after the Stop was flown whole (29 s): the layer
        # above the drone had no look at the stop of its own in fly_to
        real = Guard.target
        asked = []

        def target(guard, *a, **kw):           # the first thing a flight command does: the Stop comes here
            self.stop.now()
            return real(guard, *a, **kw)
        real_fly_to = FakeBackend.fly_to

        def fly_to(b, *a, **kw):
            asked.append(a)
            return real_fly_to(b, *a, **kw)
        with mock.patch.object(FakeBackend, 'fly_to', fly_to):
            msgs = self.run_with(Guard, 'target', target, quirks='blind')
        self.assertEqual(asked, [], 'the drone was asked to fly a leg after the Stop')
        self.assertEqual(self.marks(msgs), [broker.ORDER_ARMING_FIRST])
        self.assertEqual(self.texts(msgs, LANDING), [LANDING])
        self.assertGreater(len(self.armed_pos(msgs)), 0, 'the drone never flew: this test did not test a flight')
        self.assertFalse([m for m in msgs if m['type'] == 'pos'][-1]['armed'])
        self.assertLessEqual(self.flew_on(msgs), LANDS_WITHIN)

    def test_T9_a_stop_between_two_commands_the_main_loop_lands_at_once(self):
        # review 26.11, П4: a broker whose main loop waited 60 s before it landed passed all 125 tests of v4
        real = broker.handle
        at = {}

        def handle(sd, line, stop):
            reply = real(sd, line, stop)       # the command is done; its reply is not sent yet
            if json.loads(line).get('fn') == 'hover' and sd.b.armed() and not self.stop.sent:
                at['z'] = sd.b.pos()[2]
                self.stop.now()
            return reply
        msgs = self.run_with(broker, 'handle', handle)
        self.assertGreater(at['z'], 0.5, 'the drone was not in the air: this test did not test a landing')
        self.assertEqual(self.marks(msgs), [broker.ORDER_ARMING_FIRST])
        self.assertEqual(self.texts(msgs, LANDING), [], 'a command landed, not the main loop: this test did not test it')
        self.assertEqual([m['text'] for m in events(msgs) if m['text'] == MAIN_LOOP_LANDING], [MAIN_LOOP_LANDING])
        self.assertFalse([m for m in msgs if m['type'] == 'pos'][-1]['armed'])
        self.assertLessEqual(self.flew_on(msgs), LANDS_WITHIN, 'the drone stayed in the air too long after the Stop')


class StoppedNotByTheApp(Runs, unittest.TestCase):
    """Review 26.11, П6 and П8: the order mark of a run that something else than the app's Stop ended."""

    def gone(self):
        self.stop = ServerGone()
        p = mock.patch.object(broker.os, 'getppid', self.stop.getppid)
        p.start()
        self.addCleanup(p.stop)
        return 'stopped: the mission server is gone'

    def test_T10_the_watchdog_stops_before_the_takeoff_the_stop_was_first(self):
        reason = self.gone()
        real = Guard.takeoff

        def takeoff(guard, *a, **kw):
            self.stop.now()
            return real(guard, *a, **kw)
        msgs = self.run_with(Guard, 'takeoff', takeoff, quirks='blind', reason=reason)
        self.assertEqual(self.marks(msgs), [broker.ORDER_STOP_FIRST])
        self.assertEqual(self.armed_pos(msgs), [])
        self.assertEqual(self.texts(msgs, REFUSED), [REFUSED])

    def test_T10b_the_watchdog_stops_in_the_air_one_mark_and_the_drone_lands(self):
        reason = self.gone()
        real = broker.handle

        def handle(sd, line, stop):
            if json.loads(line).get('fn') == 'hover' and sd.b.armed():
                self.stop.now()
            return real(sd, line, stop)
        msgs = self.run_with(broker, 'handle', handle, reason=reason)
        self.assertEqual(self.marks(msgs), [broker.ORDER_ARMING_FIRST])
        self.assertGreater(len(self.armed_pos(msgs)), 0)
        self.assertFalse([m for m in msgs if m['type'] == 'pos'][-1]['armed'])
        self.assertLessEqual(self.flew_on(msgs), LANDS_WITHIN)

    def test_T11_drone_py_gives_up_on_the_ground_the_stop_was_first(self):
        # no stop request at all: drone.py calls sys.exit() inside a command (second review 23.11, N4)
        real = FakeBackend.check_aruco
        calls = []

        def check_aruco(b, *a, **kw):
            calls.append(a)
            if len(calls) == 2:                # the first call is the broker's own check before the program
                raise SystemExit(3)
            return real(b, *a, **kw)
        program = 'import drone\ndrone.check_aruco(timeout=2)\ndrone.takeoff(height=0.9)\ndrone.land()\n'
        with mock.patch.object(FakeBackend, 'check_aruco', check_aruco):
            code, msgs = run_child(program)
        self.assertEqual(len(calls), 2)
        self.assertEqual(code, 1)
        self.assertEqual((msgs[-1]['type'], msgs[-1]['ok'], msgs[-1]['armed']), ('end', False, False))
        self.assertEqual(msgs[-1]['reason'], 'stopped: drone.py gave up inside check_aruco (SystemExit)')
        self.assertEqual(self.marks(msgs), [broker.ORDER_STOP_FIRST])
        self.assertEqual(self.armed_pos(msgs), [])
        self.assertEqual(self.texts(msgs, ARMING), [])
        self.stop_t(msgs)                      # the mark says when


class TheEndLineSurvives(unittest.TestCase):
    """Review 25.11, Н5: a drone that cannot say whether it is armed must not cost the run its end line
    (the two early ends asked it without a guard; the end of a whole run was guarded already)."""

    def setUp(self):
        old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
        self.addCleanup(lambda: [signal.signal(s, h) for s, h in old.items()])
        self.addCleanup(signal.pthread_sigmask, signal.SIG_UNBLOCK, {signal.SIGINT})

        def armed(b):
            raise RuntimeError('made up: the drone does not answer')
        p = mock.patch.object(FakeBackend, 'armed', armed)
        p.start()
        self.addCleanup(p.stop)

    def test_T7_a_stop_that_waited_for_the_broker_and_a_drone_that_does_not_answer(self):
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})   # as the mission server starts the broker
        signal.raise_signal(signal.SIGINT)                          # the Stop waits
        code, msgs = run_child(PROGRAM)
        self.assertEqual(code, 1)
        self.assertEqual(msgs[-1], {'type': 'end', 'ok': False, 'reason': 'stopped: STOP', 'armed': None})
        said = [m['text'] for m in events(msgs)]
        self.assertEqual(said, ['stopped by STOP before the program was started',
                                broker.ORDER_STOP_FIRST + '; the broker got the stop at t=0.00 s'])

    def test_T8_a_failed_check_before_takeoff_and_a_drone_that_does_not_answer(self):
        code, msgs = run_child(PROGRAM, extra=['--fake-detector-sha', 'another map'])
        self.assertEqual(code, 3)
        self.assertEqual(msgs[-1], {'type': 'end', 'ok': False, 'reason': 'the pre-takeoff check failed', 'armed': None})


class TheOrderMark(unittest.TestCase):
    """T6: the plain layer, no broker and no signal."""

    def make(self, quirks=()):
        from bbflight import coverage
        self.msgs = []
        b = FakeBackend(MP, coverage.camera('drone'), speedup=0, report=self.msgs.append)
        b.quirks = set(quirks)
        return b, student_drone.StudentDrone(b, MP, out=self.msgs.append)

    def test_T6_whoever_is_first_writes_the_mark(self):
        b, sd = self.make()
        self.assertTrue(sd.takeoff(0.9))
        self.assertEqual(sd.order, {'first': 'arming'})
        b, sd = self.make(quirks=['blind'])
        sd.order.setdefault('first', 'stop')   # what the broker does at a stop request, before anything else
        with self.assertRaises(ProgramStopped):
            sd.takeoff(0.9)
        self.assertEqual(sd.order, {'first': 'stop'})
        self.assertFalse(b.armed())
        self.assertEqual([m for m in self.msgs if m.get('armed')], [])
        self.assertTrue(sd.guard.stopped)
        self.assertIsNone(sd.guard.t_takeoff)

    def test_T6b_a_stop_flag_of_the_drone_alone_is_enough(self):
        b, sd = self.make(quirks=['blind'])
        b.request_stop()                       # no mark written: the drone's own flag (drone.py's should_land)
        with self.assertRaises(ProgramStopped):
            sd.takeoff(0.9)
        self.assertFalse(b.armed())
        self.assertEqual([m for m in self.msgs if m.get('armed')], [], 'the drone was armed and landed again')
        self.assertEqual([m['text'] for m in events(self.msgs)], [REFUSED])
        self.assertIsNone(sd.guard.t_takeoff)

    def test_T6c_a_takeoff_that_is_refused_for_another_reason_writes_no_mark(self):
        b, sd = self.make()
        self.assertFalse(sd.takeoff(5.0))      # above the tested height
        self.assertEqual(sd.order, {})
        self.assertTrue(sd.takeoff(0.9))

    def test_T12_the_words_of_the_two_marks(self):
        # written out, not imported: the words are the test. Review 26.11, П5: "the arming was accepted" was
        # said of runs the drone never armed in -- the mark is written when the takeoff command DECIDES to arm.
        self.assertEqual(broker.ORDER_STOP_FIRST, 'the stop came before the arming: this run did not arm the drone')
        self.assertEqual(broker.ORDER_ARMING_FIRST, 'the stop came after the takeoff command had decided to arm')


if __name__ == '__main__':
    unittest.main(verbosity=2)
