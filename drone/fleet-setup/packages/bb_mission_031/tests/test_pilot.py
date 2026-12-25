"""Pilot wins (bb_mission 0.3.0, 30.11.2026). PC only (WSL), fake drone.

What v5 did (chat jd2, 30.11, bb_mission_pilot_check_20261130): after the pilot took the drone over with the RC,
the broker still called its landings (Stop, a guard, the end of the program) and wrote "the program ended in the
air -- the broker landed the drone" about a drone the pilot was flying.
The rule of 0.3.0: an ARMED drone whose flight controller is not in OFFBOARD (and not in an AUTO.LAND this run
asked for) is flown by the pilot's RC or by a PX4 failsafe. Then the broker commands NOTHING, the program is over,
the result is "stopped by the pilot (mode=...)", and a Stop of the app only ends the program.

The fake drone here (backends.FakeBackend.set_pilot) knows what the real one knows: the mode comes with PX4's
HEARTBEAT, so the companion computer learns of a takeover `hb` seconds late (up to 1 s; 0.25 s with the hb4
package). It reports every command that reaches the flight controller ('fake_fc'); a landing that goes out while
the pilot flies is OBEYED, as PX4 does it: the drone is taken from the pilot.

  P1  the truth table of "who flies" (pilot_mode): armed and mode, our own landing, no state, a state that fails
  P2  the real backend reads only what drone.py has cached: stale, link down, our AUTO.LAND, drone.py's AUTO.LAND
  P3  a takeover in EVERY phase of a flight (motors spinning on the floor, climb, hover, leg, second hover,
      approach of the landing, descent), for two delays of the HEARTBEAT: nothing reaches the flight controller
      after the takeover, the drone stays where the pilot has it, one record says who flies, the result is
      "stopped by the pilot (mode=POSCTL)" -- and none of the v5 texts that would be false
  P3c the same for a program that lands with the plain drone.land()
  P4  the same for other modes: ALTCTL, STABILIZED; AUTO.LAND and AUTO.RTL that nobody here asked for (a failsafe
      or the pilot): "stopped by the pilot or a failsafe (mode=...)"
  P5  a Stop of the app AFTER the companion computer knows (0 .. 1.5 s after the takeover, whenever the HEARTBEAT
      came before the Stop): nothing is commanded, the record says "the pilot has control", the result names both
  P5b the pilot takes over DURING the landing a Stop has started (through the command that was running, and
      through the broker's main loop): one landing was sent, to a drone nobody else was flying; no second one
  P6  the same when the program flies nothing (busy with itself): the broker's watchdog finds the pilot and ends
      the program; a Stop then finds the pilot through the broker's main loop -- nothing is commanded
  P7  THE EDGE THAT STAYS (not a wish, a fact written down): a Stop that comes BEFORE the next HEARTBEAT after the
      takeover -- nobody on the companion computer knows yet, the landing goes out, PX4 obeys. For every Stop from
      0 to 1.5 s after the takeover the test says on which side of the HEARTBEAT it fell and what happened then.
  P8  the kill switch (disarmed in the air, the mode does not change): no landing, no "landed" text; a record says
      that the drone is disarmed although the program did not land it
  P9  a flight without a pilot is as in v5: its own landing (AUTO.LAND) is never taken for a pilot
  P10 the end of a program in the air: "the broker landed it" only about a drone that IS disarmed afterwards;
      a run that has seen the pilot never asks for a landing again, whatever the state says later
  P11 the mission server: `control` in the status for every state; a Stop with the pilot flying says so and its
      record says so; the run's record and the flight folder keep the pilot's record and the result
tests/control_python.py takes each part out again: these tests must fail then.
"""
import json
import os
import signal
import tempfile
import time
import unittest
from unittest import mock

from common import FLIGHT, MAP_JSON, MP, events, run_child

from bb_mission import backends, broker
from bb_mission import flights as F
from bb_mission.backends import FakeBackend, RealBackend, land_anyway, pilot_mode
from bb_mission.map_store import MapStore
from bb_mission.mission_runner import MissionRunner
from bb_mission.mission_server import Mission
from bb_mission.ros_iface import FakeRos

PROGRAM = '''import drone
drone.require_map('field_real')
try:
    drone.takeoff(height=0.9)
    drone.print_pos('P1')
    drone.hover(3.0)
    drone.print_pos('P2')
    drone.fly_to_marker(2, speed=0.10)
    drone.print_pos('P3')
    drone.hover(3.0)
    drone.print_pos('P4')
finally:
    drone.land_on_marker(0)
'''
BUSY = '''import drone
drone.require_map('field_real')
drone.takeoff(height=0.9)
while True:
    pass
'''
ENDS_IN_THE_AIR = "import drone\ndrone.require_map('field_real')\ndrone.takeoff(height=0.9)\n"
PLAIN_LAND = '''import drone
drone.require_map('field_real')
drone.takeoff(height=0.9)
drone.hover(1.0)
drone.print_pos('L1')
drone.land()
drone.print_pos('L2')
'''
NOT_LANDED_TEXTS = ('the landing was not completed', 'the landing command was refused', 'asked for a landing')
LANDINGS = ('land', 'safe_land')
V5_LANDED = 'the program ended but the drone was in the air — the broker landed it'
V5_STOP_LANDING = 'stopped by STOP — landing where it is'
NEAR = 0.002


def fc(msgs, pilot=None):
    return [m for m in msgs if m.get('type') == 'fake_fc' and not m['cmd'].startswith('PILOT')
            and (pilot is None or m['pilot'] is pilot)]


def took(msgs):
    """The record of the fake: the pilot took over (its time is the flight time of the takeover)."""
    return [m for m in msgs if m.get('type') == 'fake_fc' and m['cmd'].startswith('PILOT')]


def pilot_records(msgs):
    return [m for m in msgs if m.get('type') == 'event' and m.get('pilot')]


def run(program, pilot=None, quirks='', extra=()):
    q = ','.join(x for x in (quirks, 'pilot:' + pilot if pilot else '') if x)
    return run_child(program, extra=(['--fake-quirks', q] if q else []) + list(extra))


class Phases:
    """The times of one flight of PROGRAM without a pilot: where each phase is."""
    _at = None

    @classmethod
    def at(cls):
        if cls._at is None:
            code, msgs = run(PROGRAM)
            assert code == 0 and msgs[-1]['ok'], msgs[-1]
            marks = {m['text'][1:3]: m['t'] for m in msgs if m['type'] == 'log' and m['text'][:2] == '[P'}
            armed = [m['t'] for m in msgs if m['type'] == 'pos' and m.get('armed')]
            arming = [m['t'] for m in events(msgs) if m['text'].startswith('arming and takeoff')][0]
            cls._at = {
                'motors on, on the floor': round(arming + 3.0, 2),
                'climb': round(marks['P1'] - 3.0, 2),
                'first hover': round(marks['P1'] + 1.5, 2),
                'leg': round((marks['P2'] + marks['P3']) / 2, 2),
                'second hover': round(marks['P3'] + 1.5, 2),
                'approach of the landing': round(marks['P4'] + 2.0, 2),
                'descent': round(max(armed) - 1.5, 2),
            }
            cls.baseline = msgs
        return cls._at


class Checks:
    def setUp(self):
        old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
        self.addCleanup(lambda: [signal.signal(s, h) for s, h in old.items()])

    def nothing_was_commanded(self, msgs, where, mode='POSCTL', who='the pilot', stop=None):
        """The whole promise of 0.3.0 for a run in which the pilot took over and the software came to know it."""
        end = msgs[-1]
        self.assertEqual(end['type'], 'end', where)
        t = took(msgs)
        self.assertEqual(len(t), 1, '%s: the pilot did not take over: this run tested nothing' % where)
        t0 = t[0]['t']
        reason = 'stopped by %s (mode=%s)' % (who, mode) + ('; stop request: %s' % stop if stop else '')
        self.assertEqual((end['reason'], end['ok'], end.get('pilot'), end['armed']), (reason, False, mode, True), where)
        # nothing reached the flight controller while the pilot flew -- no landing above all
        self.assertEqual([m for m in fc(msgs, pilot=True) if m['cmd'] in LANDINGS], [],
                         '%s: a landing was sent to a drone the pilot was flying' % where)
        # ... and nothing at all once the companion computer knew
        rec = pilot_records(msgs)
        self.assertEqual(len(rec), 1, '%s: %d records say who flies' % (where, len(rec)))
        self.assertTrue(rec[0]['text'].startswith('%s has control (mode=%s): the program is stopped and the drone is NOT '
                                                  'commanded' % (who, mode)), '%s: %r' % (where, rec[0]['text']))
        self.assertEqual((rec[0]['level'], rec[0]['pilot']), ('warn', mode), where)
        self.assertEqual([m for m in msgs[msgs.index(rec[0]):] if m.get('type') == 'fake_fc'], [],
                         '%s: a command went out after the broker knew that the pilot flies' % where)
        # the drone is where the pilot took it, and armed: nobody here moved or landed it
        after = [m for m in msgs if m['type'] == 'pos' and m['t'] >= t0]
        self.assertGreater(len(after), 0, where)
        for a, b in zip(after, after[1:]):
            self.assertLess(abs(b['x'] - a['x']) + abs(b['y'] - a['y']) + abs(b['z'] - a['z']), NEAR,
                            '%s: the drone moved after the takeover' % where)
        self.assertTrue(all(m['armed'] for m in after), '%s: the drone was shown disarmed' % where)
        # none of the texts of v5 that would be false now
        texts = [m['text'] for m in events(msgs)]
        for false_text in (V5_LANDED, V5_STOP_LANDING):
            self.assertNotIn(false_text, texts, where)
        self.assertEqual([x for x in texts if x.endswith('— landing')], [], where)
        late = [m['text'] for m in events(msgs) if m['t'] > t0 and m['text'].startswith('landing')]
        self.assertEqual(late, [], '%s: a landing was reported after the takeover' % where)
        # ... and nothing about a landing that failed: no landing of this program is the pilot's business
        self.assertEqual([x for x in texts if any(n in x for n in NOT_LANDED_TEXTS)], [], where)
        return t0, rec[0]


class WhoFlies(unittest.TestCase):
    class B:
        def __init__(self, st):
            self.st = st
            self.sent = []

        def fcu(self):
            if isinstance(self.st, Exception):
                raise self.st
            return self.st

        def armed(self):
            return True

        def safe_land(self, x, y, speed):
            self.sent.append('safe_land')
            return True

        def land(self):
            self.sent.append('land')
            return True

    def test_P1_the_truth_table(self):
        rows = [
            ((True, 'OFFBOARD', False), None), ((True, 'OFFBOARD', True), None),
            ((True, 'POSCTL', False), 'POSCTL'), ((True, 'POSCTL', True), 'POSCTL'),
            ((True, 'ALTCTL', False), 'ALTCTL'), ((True, 'STABILIZED', False), 'STABILIZED'),
            ((True, 'MANUAL', False), 'MANUAL'), ((True, 'AUTO.RTL', False), 'AUTO.RTL'),
            ((True, 'AUTO.LOITER', True), 'AUTO.LOITER'),
            ((True, 'AUTO.LAND', False), 'AUTO.LAND'),        # a landing nobody here asked for: a failsafe, the pilot
            ((True, 'AUTO.LAND', True), None),                # our own landing
            ((True, '', False), '?'),                         # armed in a mode without a name: not ours (as drone.py)
            ((False, 'POSCTL', False), None), ((False, 'AUTO.LAND', False), None), ((False, 'OFFBOARD', False), None),
            (None, None),                                     # no fresh state: not known
            (RuntimeError('boom'), None), (('too', 'short'), None),
        ]
        for st, want in rows:
            b = self.B(st)
            self.assertEqual(pilot_mode(b), want, st)
            # ... and the landing of the broker follows it: sent only when the pilot does not fly
            self.assertEqual(land_anyway(b, 0.1), want, st)
            armed_ours = want is None
            self.assertEqual(b.sent, ['safe_land'] if armed_ours else [], st)
        self.assertIsNone(pilot_mode(object()))               # a backend of v5 (no fcu at all): as in v5
        self.assertEqual(backends.who_flies('POSCTL'), 'the pilot')
        self.assertEqual(backends.who_flies('AUTO.LAND'), 'the pilot or a failsafe')

    def test_P1b_the_pilot_takes_over_during_our_landing(self):
        class B(self.B):
            def safe_land(self, x, y, speed):
                self.sent.append('safe_land')
                self.st = (True, 'POSCTL', True)              # drone.py gives up: the pilot has it now
                return False
        b = B((True, 'OFFBOARD', False))
        self.assertEqual(land_anyway(b, 0.1), 'POSCTL')
        self.assertEqual(b.sent, ['safe_land'], 'the plain landing was sent after the pilot took over')
        b = self.B((True, 'OFFBOARD', False))                 # control of this test: no pilot -> the fallback goes out
        b.safe_land = lambda x, y, speed: b.sent.append('safe_land') or False
        self.assertIsNone(land_anyway(b, 0.1))
        self.assertEqual(b.sent, ['safe_land', 'land'])

    def test_P2_the_real_backend_reads_what_drone_py_has_cached(self):
        class State:
            def __init__(self, armed, mode, connected=True):
                self.armed, self.mode, self.connected = armed, mode, connected

        class Drone:                                          # the names of drone.py 61e9bd87 that are read
            _fcu_state_msg, _fcu_state_time, _own_auto_land = None, None, False
            calls = []

            def _init(self):
                raise RuntimeError('no ROS on the PC')        # the real one starts rclpy here

            def safe_land(self, **kw):
                self.calls.append('safe_land')
                return True

            def land(self):
                self.calls.append('land')
                raise RuntimeError('no service')

        d = Drone()
        b = RealBackend(d)
        self.assertIsNone(b.fcu())                            # no state yet
        self.assertIsNone(pilot_mode(b))
        now = time.monotonic()
        d._fcu_state_msg, d._fcu_state_time = State(True, 'POSCTL'), now
        self.assertEqual(b.fcu(), (True, 'POSCTL', False))
        self.assertEqual(pilot_mode(b), 'POSCTL')
        d._fcu_state_time = now - backends.FCU_MAX_AGE_S - 0.5
        self.assertIsNone(b.fcu(), 'a stale state was believed')
        d._fcu_state_time = now + 5.0
        self.assertIsNone(b.fcu(), 'a state from the future was believed')
        d._fcu_state_msg, d._fcu_state_time = State(True, 'POSCTL', connected=False), time.monotonic()
        self.assertIsNone(b.fcu(), 'a state with the link to the flight controller down was believed')
        d._fcu_state_msg = State(True, 'AUTO.LAND')
        self.assertEqual(pilot_mode(b), 'AUTO.LAND')          # nobody here asked for it
        d._own_auto_land = True                               # drone.py's own guard switched to it
        self.assertIsNone(pilot_mode(b))
        d._own_auto_land = False
        self.assertFalse(b.land_asked)
        b.safe_land(None, None, 0.1)                          # the broker asked for a landing
        self.assertTrue(b.land_asked)
        self.assertIsNone(pilot_mode(b))
        b.land_asked = False
        self.assertFalse(b.land())                            # a failing service is "not landed", and it was asked
        self.assertTrue(b.land_asked)
        d._fcu_state_msg = State(False, 'POSCTL')
        self.assertIsNone(pilot_mode(b))                      # not armed: nobody flies

    def test_P2b_drone_py_pg1_decides_before_every_landing(self):
        """drone.py pg1 (jd2, /work/pilot_guard_20261130) has pilot_has_control(wait_fresh=True) -> (block, why). Before
        a landing of the broker ITS answer counts (it waits for one fresh HEARTBEAT and looks at the RC); without it
        (61e9bd87) the cached state counts, as in P2. The watchdog's look (fresh=False) never waits for it."""
        class State:
            def __init__(self, armed, mode):
                self.armed, self.mode, self.connected = armed, mode, True

        class Drone:
            _fcu_state_msg, _fcu_state_time, _own_auto_land = State(True, 'OFFBOARD'), time.monotonic(), False
            answer = (False, '')

            def __init__(self):
                self.asked, self.sent = [], []

            def _init(self):
                raise RuntimeError('no ROS on the PC')

            def pilot_has_control(self, wait_fresh=True, timeout=None):
                self.asked.append(wait_fresh)
                return self.answer

            def safe_land(self, **kw):
                self.sent.append('safe_land')
                return True

        rows = [((False, ''), None, ['safe_land']),
                ((False, 'note: no fresh RC_CHANNELS (never) - decided by the fresh FCU state only'), None, ['safe_land']),
                ((True, 'armed in POSCTL'), 'POSCTL', []),
                ((True, 'armed in AUTO.RTL'), 'AUTO.RTL', []),
                ((True, 'RC: roll stick 45 %'), 'RC: roll stick 45 %', []),
                ((True, 'no fresh FCU state within 1.5 s'), 'no fresh FCU state within 1.5 s', []),
                ((True, 'FCU link down'), 'FCU link down', []),
                ((True, ''), '?', [])]
        for answer, want, sent in rows:
            d = Drone()
            d.answer = answer
            b = RealBackend(d)
            self.assertEqual(land_anyway(b, 0.1), want, answer)
            self.assertEqual(d.sent, sent, answer)
            self.assertEqual(d.asked, [True], answer)          # asked once, with a fresh HEARTBEAT
            d.asked = []
            self.assertIsNone(pilot_mode(b))                   # the cache says OFFBOARD; no waiting here
            self.assertEqual(d.asked, [], 'the watchdog look waited for pg1')
        self.assertEqual(backends.who_flies('RC: roll stick 45 %'), 'the pilot')
        # pg1 says "may land" although the cache already shows the pilot: the cache wins (nothing is sent)
        d = Drone()
        d._fcu_state_msg = State(True, 'POSCTL')
        self.assertEqual(land_anyway(RealBackend(d), 0.1), 'POSCTL')
        self.assertEqual(d.sent, [])
        # drone.py 61e9bd87 (no pilot_has_control): the cache alone, as before
        d = Drone()
        del Drone.pilot_has_control
        self.assertIsNone(land_anyway(RealBackend(d), 0.1))
        self.assertEqual(d.sent, ['safe_land'])


class Takeover(Checks, unittest.TestCase):
    def test_P3_in_every_phase(self):
        seen = {}
        for phase, at in Phases.at().items():
            for hb in (0.25, 1.0):
                where = 'takeover in "%s" at t=%.2f, HEARTBEAT %.2f s later' % (phase, at, hb)
                code, msgs = run(PROGRAM, 'at=%.2f;hb=%.2f' % (at, hb))
                self.assertEqual(code, 1, where)
                t0, rec = self.nothing_was_commanded(msgs, where)
                self.assertAlmostEqual(t0, at, delta=0.21, msg=where)
                # the program was told within one HEARTBEAT (and one step of a wait)
                self.assertLessEqual(rec['t'] - t0, hb + 0.3, '%s: the broker learned of the pilot too late' % where)
                # what the program was doing is named: its own landing, or nothing (a flight command)
                own_landing = phase in ('approach of the landing', 'descent')
                self.assertEqual(rec['text'].endswith('(the landing of the program was given up)'), own_landing, where)
                self.assertEqual(rec['text'].endswith('no landing by the program'), not own_landing, where)
                seen[phase] = rec['t'] - t0
        self.assertEqual(sorted(seen), sorted(Phases.at()))
        z = {m['t']: m['z'] for m in Phases.baseline if m['type'] == 'pos'}
        self.assertLess(min(z.values()) + 0.05, max(z.values()))
        print('\nP3: takeover in %d phases x 2 HEARTBEAT delays; seconds from the takeover to the broker\'s record '
              '(delay 1.0 s): %s' % (len(seen), ', '.join('%s %.2f' % kv for kv in seen.items())))

    def test_P3b_the_phases_are_what_their_names_say(self):
        at = Phases.at()
        pos = [m for m in Phases.baseline if m['type'] == 'pos']

        def near(t):
            return min(pos, key=lambda m: abs(m['t'] - t))
        floor = pos[0]['z']
        self.assertLess(near(at['motors on, on the floor'])['z'], floor + 0.01)
        self.assertEqual(near(at['motors on, on the floor'])['armed'], 1)
        self.assertTrue(floor + 0.1 < near(at['climb'])['z'] < floor + 0.85)
        for name in ('first hover', 'leg', 'second hover', 'approach of the landing'):
            self.assertAlmostEqual(near(at[name])['z'], floor + 0.9, delta=0.02, msg=name)
        a, b = near(at['leg'] - 1.0), near(at['leg'] + 1.0)
        self.assertGreater(abs(a['x'] - b['x']) + abs(a['y'] - b['y']), 0.1, 'the leg does not move there')
        a, b = near(at['approach of the landing'] - 0.5), near(at['approach of the landing'] + 0.5)
        self.assertGreater(abs(a['x'] - b['x']) + abs(a['y'] - b['y']), 0.05, 'the approach does not move there')
        d = near(at['descent'])
        self.assertTrue(floor + 0.1 < d['z'] < floor + 0.8 and d['armed'] == 1, d)

    def test_P3c_a_program_that_lands_with_the_plain_land(self):
        code, msgs = run(PLAIN_LAND)
        self.assertEqual((code, msgs[-1]['ok'], msgs[-1]['armed']), (0, True, False))
        marks = {m['text'][1:3]: m['t'] for m in msgs if m['type'] == 'log' and m['text'][:2] == '[L'}
        self.assertGreater(marks['L2'] - marks['L1'], 4.0)     # the descent and the wait for the disarming
        for hb in (0.25, 1.0):
            where = 'takeover in the descent of drone.land(), HEARTBEAT %.2f s later' % hb
            code, msgs = run(PLAIN_LAND, 'at=%.2f;hb=%.2f' % (marks['L1'] + 1.5, hb))
            self.assertEqual(code, 1, where)
            t0, rec = self.nothing_was_commanded(msgs, where)
            self.assertTrue(rec['text'].endswith('(the landing of the program was given up)'), rec['text'])
            self.assertEqual([m for m in msgs if m['type'] == 'log' and m['text'].startswith('[L2]')], [],
                             '%s: the program went on after the pilot took over' % where)

    def test_P4_other_modes(self):
        at = Phases.at()['leg']
        for mode, who in (('ALTCTL', 'the pilot'), ('STABILIZED', 'the pilot'),
                          ('AUTO.LAND', 'the pilot or a failsafe'), ('AUTO.RTL', 'the pilot or a failsafe')):
            code, msgs = run(PROGRAM, 'at=%.2f;hb=0.5;mode=%s' % (at, mode))
            self.assertEqual(code, 1, mode)
            self.nothing_was_commanded(msgs, 'mode ' + mode, mode=mode, who=who)


class StopAndPilot(Checks, unittest.TestCase):
    STOPS = (0.0, 0.1, 0.3, 0.5, 0.7, 0.9, 1.1, 1.3, 1.5)

    def test_P5_a_stop_after_the_broker_knows(self):
        """The Stop of the app comes with the broker's own record "the pilot has control" (the earliest moment at
        which the companion computer can know) -- for a HEARTBEAT 0.05 .. 1.0 s after the takeover."""
        at = Phases.at()
        n = 0
        for phase in ('climb', 'first hover', 'leg', 'descent'):
            for hb in (0.05, 0.25, 0.6, 1.0):
                where = 'takeover in "%s", HEARTBEAT %.2f s later, then Stop' % (phase, hb)
                real = broker.emit
                sent = []

                def emit(msg):
                    real(msg)
                    if msg.get('pilot') and msg.get('type') == 'event' and not sent:
                        sent.append(msg['t'])
                        signal.raise_signal(signal.SIGINT)
                with mock.patch.object(broker, 'emit', emit):
                    code, msgs = run(PROGRAM, 'at=%.2f;hb=%.2f' % (at[phase], hb))
                self.assertEqual(len(sent), 1, where)
                self.assertEqual(code, 1, where)
                self.nothing_was_commanded(msgs, where, stop='STOP')
                n += 1
        self.assertEqual(n, 16)

    def test_P5b_the_pilot_takes_over_during_the_landing_of_a_stop(self):
        at = Phases.at()
        p2 = [m['t'] for m in Phases.baseline if m['type'] == 'log' and m['text'].startswith('[P2]')][0]
        for path, when in (('the command that was running', lambda m: m.get('type') == 'pos' and m['t'] >= at['first hover']),
                           ('the main loop', lambda m: m.get('type') == 'log' and m['text'].startswith('[P2]'))):
            for hb in (0.25, 1.0):
                where = 'Stop through %s, the pilot takes over 1.5 s into its landing, HEARTBEAT %.2f s later' % (path, hb)
                real = broker.emit
                sent = []

                def emit(msg):
                    real(msg)
                    if not sent and when(msg):
                        sent.append(msg['t'])
                        signal.raise_signal(signal.SIGINT)
                with mock.patch.object(broker, 'emit', emit):
                    t_stop = at['first hover'] if path.startswith('the command') else p2
                    code, msgs = run(PROGRAM, 'at=%.2f;hb=%.2f' % (t_stop + 1.5, hb))
                self.assertEqual((len(sent), code), (1, 1), where)
                end = msgs[-1]
                self.assertEqual((end['reason'], end['ok'], end.get('pilot'), end['armed']),
                                 ('stopped by the pilot (mode=POSCTL); stop request: STOP', False, 'POSCTL', True), where)
                # one landing went out -- before the pilot took over; nothing after
                self.assertEqual([(m['cmd'], m['pilot']) for m in fc(msgs) if m['cmd'] in LANDINGS], [('safe_land', False)], where)
                rec = pilot_records(msgs)
                self.assertEqual(len(rec), 1, where)
                self.assertEqual([m for m in msgs[msgs.index(rec[0]):] if m.get('type') == 'fake_fc'], [], where)
                self.assertIn('STOP', rec[0]['text'], where)
                self.assertNotIn('the program ended', rec[0]['text'], where)
                t0 = took(msgs)[0]['t']
                self.assertGreater(t0, sent[0] + 1.0, where)
                after = [m for m in msgs if m['type'] == 'pos' and m['t'] >= t0]
                self.assertTrue(all(m['armed'] and abs(m['z'] - after[0]['z']) < NEAR for m in after),
                                '%s: the drone went on down after the pilot took it' % where)
                self.assertNotIn(V5_LANDED, [m['text'] for m in events(msgs)], where)

    def test_P6_the_program_flies_nothing_the_watchdog_finds_the_pilot(self):
        t_wall = time.monotonic()
        code, msgs = run(BUSY, 'wall=0.3;hb=0.3', extra=['--speedup', '50', '--student-cpu', '20'])
        t_wall = time.monotonic() - t_wall
        self.assertEqual(code, 1)
        t0, rec = self.nothing_was_commanded(msgs, 'busy program, no Stop')
        self.assertNotIn('stop request', msgs[-1]['reason'])
        # it was the watchdog that ended the program (0.2 s steps), not the CPU limit of the program (20 s)
        self.assertTrue(rec['text'].endswith('no landing by the program'), rec['text'])
        self.assertLess(t_wall, 12.0, 'the program was not ended by the watchdog')

    def test_P6b_a_stop_through_the_main_loop_after_the_heartbeat(self):
        """The watchdog is blinded here, so the Stop itself has to find the pilot (broker.land_and_kill)."""
        for stop in (0.4, 0.8, 1.5):
            where = 'busy program, HEARTBEAT 0.2 s after the takeover, Stop %.1f s after it' % stop
            with mock.patch.object(broker, 'pilot_mode', lambda b: None):
                code, msgs = run(BUSY, 'wall=0.3;hb=0.2;stop=%.1f' % stop, extra=['--speedup', '50'])
            self.assertEqual(code, 1, where)
            t0, rec = self.nothing_was_commanded(msgs, where, stop='STOP')
            self.assertIn('(STOP)', rec['text'], where)

    def test_P6c_a_stop_of_a_person_is_named_also_when_the_watchdog_was_first(self):
        real = broker.emit
        sent = []

        def emit(msg):
            real(msg)
            if msg.get('pilot') and msg.get('type') == 'event' and not sent:
                sent.append(msg['t'])                          # the watchdog has stopped the run for the pilot;
                signal.raise_signal(signal.SIGINT)             # the person's Stop comes right after it
        with mock.patch.object(broker, 'emit', emit):
            code, msgs = run(BUSY, 'wall=0.3;hb=0.2', extra=['--speedup', '50', '--student-cpu', '20'])
        self.assertEqual((len(sent), code), (1, 1))
        self.nothing_was_commanded(msgs, 'the watchdog first, then a Stop', stop='STOP')

    def test_P7_the_edge_a_stop_before_the_next_heartbeat(self):
        """NOT a wish. Between a takeover and the next HEARTBEAT of PX4 nobody on the companion computer knows
        (not drone.py, not simple_offboard, not this broker): a Stop in that time is a landing that goes out,
        and PX4 obeys. For every Stop from 0 to 1.5 s after the takeover: which side of the HEARTBEAT it fell on,
        and that the outcome is exactly the one of that side -- never a third one."""
        at = Phases.at()['first hover']
        table = []
        for hb in (0.25, 1.0):                                # with the hb4 package / as PX4 does it by itself
            for stop in self.STOPS:
                where = 'HEARTBEAT %.2f s after the takeover, Stop %.1f s after it' % (hb, stop)
                code, msgs = run(PROGRAM, 'at=%.2f;hb=%.2f;stop=%.1f' % (at, hb, stop))
                self.assertEqual(code, 1, where)
                end = msgs[-1]
                sent = [m for m in fc(msgs, pilot=True) if m['cmd'] in LANDINGS]
                if stop < hb - 0.03:                          # (a point of the fake every 0.05 s)
                    # before the HEARTBEAT: the landing went out, the drone was taken from the pilot and landed
                    self.assertEqual(len(sent), 1, where)
                    self.assertEqual((end['reason'], end['ok'], end['armed'], end.get('pilot')),
                                     ('stopped: STOP', False, False, None), where)
                    self.assertEqual(pilot_records(msgs), [], where)
                    table.append('%.2f/%.1f sent' % (hb, stop))
                elif stop > hb + 0.03:
                    # after it: the program was over already, nothing was sent, the Stop found nothing to stop
                    self.nothing_was_commanded(msgs, where)
                    table.append('%.2f/%.1f not sent' % (hb, stop))
                else:
                    self.assertIn(len(sent), (0, 1), where)   # on the HEARTBEAT itself: either side, nothing else
                    self.assertEqual(end['ok'], False, where)
        self.assertEqual(sum(x.endswith(' sent') for x in table) > 0, True)
        self.assertEqual(sum(x.endswith('not sent') for x in table) > 0, True)
        # with a HEARTBEAT 4 times a second the edge is 4 times shorter: Stops from 0.3 s on are all "not sent"
        self.assertTrue(all(x.endswith('not sent') for x in table if x.startswith('0.25/') and float(x[5:8]) >= 0.3), table)
        print('\nP7 (HEARTBEAT delay / Stop after the takeover, s): ' + '; '.join(table))


class KillAndPlain(Checks, unittest.TestCase):
    def test_P8_the_kill_switch(self):
        code, msgs = run(PROGRAM, 'at=%.2f;mode=KILL' % Phases.at()['leg'])
        self.assertEqual(code, 1)
        end = msgs[-1]
        self.assertEqual((end['ok'], end['armed'], end.get('pilot')), (False, False, None))
        self.assertEqual(end['reason'], 'stopped by a guard')
        self.assertEqual([m for m in fc(msgs) if m['cmd'] in LANDINGS], [], 'a landing was sent to a drone that is off')
        texts = [m['text'] for m in events(msgs)]
        said = [x for x in texts if x.startswith('the drone is disarmed although this program did not land it')]
        self.assertEqual(len(said), 1, texts)
        self.assertNotIn(V5_LANDED, texts)
        self.assertEqual([x for x in texts if x.startswith('landing')], [], 'a landing was reported')
        # a program that landed by itself and then asks for a flight: over as in v5, and nobody says "the kill switch"
        code, msgs = run(PLAIN_LAND + 'drone.hover(1.0)\n')
        texts = [m['text'] for m in events(msgs)]
        self.assertEqual((msgs[-1]['reason'], msgs[-1]['armed']), ('stopped by a guard', False))
        self.assertEqual([x for x in texts if 'disarmed although' in x], [], texts)
        self.assertIn('landing (AUTO.LAND) where it is', texts)

    def test_P9_a_flight_without_a_pilot_is_as_before(self):
        Phases.at()
        msgs = Phases.baseline
        self.assertEqual((msgs[-1]['reason'], msgs[-1]['ok'], msgs[-1]['armed']), ('end of the program', True, False))
        self.assertNotIn('pilot', msgs[-1])
        self.assertEqual(pilot_records(msgs), [])
        self.assertEqual([m for m in msgs if m.get('type') == 'fake_fc'], [], 'the fake reported without a plan')
        # with a plan that never comes true the commands are reported: the fake's report itself works
        code, msgs = run(PROGRAM, 'at=100000')
        self.assertEqual((code, msgs[-1]['ok']), (0, True))
        cmds = [m['cmd'] for m in fc(msgs)]
        self.assertEqual(cmds, ['leg', 'leg', 'safe_land'], cmds)      # the takeoff, the leg, the landing
        self.assertEqual(fc(msgs, pilot=True), [])
        # a Stop in a flight without a pilot lands as in v5 (the texts of v5, a landing that goes out)
        real = broker.emit
        sent = []

        def emit(msg):
            real(msg)
            if msg.get('type') == 'log' and msg['text'].startswith('[P2]') and not sent:
                sent.append(1)
                signal.raise_signal(signal.SIGINT)
        with mock.patch.object(broker, 'emit', emit):
            code, msgs = run(PROGRAM, 'at=100000')
        self.assertEqual((msgs[-1]['reason'], msgs[-1]['armed']), ('stopped: STOP', False))
        said = [m['text'] for m in events(msgs) if m['text'] in (V5_STOP_LANDING, 'STOP — landing')]
        self.assertEqual(len(said), 1, 'the broker did not say that it lands after the Stop')
        self.assertEqual([m['cmd'] for m in fc(msgs) if m['cmd'] in LANDINGS], ['safe_land'])
        self.assertEqual(pilot_records(msgs), [])

    def test_P10_the_end_of_a_program_in_the_air(self):
        code, msgs = run(ENDS_IN_THE_AIR)
        self.assertEqual((msgs[-1]['reason'], msgs[-1]['ok'], msgs[-1]['armed']),
                         ('the program ended in the air — the broker landed the drone', False, False))
        self.assertIn(V5_LANDED, [m['text'] for m in events(msgs)])
        # the landing is asked for and the drone stays armed: never "landed it"
        with mock.patch.object(FakeBackend, 'safe_land', lambda b, x, y, speed: False), \
                mock.patch.object(FakeBackend, 'land', lambda b: False):
            code, msgs = run(ENDS_IN_THE_AIR)
        texts = [m['text'] for m in events(msgs)]
        self.assertNotIn(V5_LANDED, texts)
        self.assertEqual((msgs[-1]['reason'], msgs[-1]['ok'], msgs[-1]['armed']),
                         ('the program ended in the air — the landing is not confirmed', False, True))
        self.assertEqual(len([x for x in texts if 'the drone is still armed' in x]), 1, texts)
        # a run that has seen the pilot does not ask for a landing again -- also when the state of the flight
        # controller is not known any more at the end (land_anyway is blinded here: it sees no pilot)
        with mock.patch.object(backends, 'pilot_mode', lambda b: None):
            code, msgs = run(PROGRAM, 'at=%.2f;hb=0.5' % Phases.at()['leg'])
        Checks.nothing_was_commanded(self, msgs, 'the state is lost after the pilot was seen')
        # the pilot takes over while the program ends: no landing, the result says who has the drone
        code, msgs = run(ENDS_IN_THE_AIR, 'wall=0.0;hb=0.0', extra=['--speedup', '50'])
        if took(msgs):                                         # (the timer and the end of the program race)
            self.assertEqual(msgs[-1].get('pilot'), 'POSCTL')
            self.assertEqual([m for m in fc(msgs, pilot=True) if m['cmd'] in LANDINGS and pilot_records(msgs)
                              and msgs.index(m) > msgs.index(pilot_records(msgs)[0])], [])


CONFIRM = {'battery_multimeter': True, 'rc_in_hand_ch8': True, 'people_clear': True, 'takeoff_clicked': True}


class Server(unittest.TestCase):
    class Runner:
        def __init__(self):
            self.is_running, self.pilot, self.ended_at, self.notes = False, None, None, []

        def running(self):
            return self.is_running

        def stop(self, note=None):
            self.notes.append(note)
            self.is_running = False

        def status(self, since=0):
            return {'running': self.is_running, 'events': [], 'last_seq': 0, 'pos': None, 'end': None, 'pilot': self.pilot}

    def mission(self):
        ros, runner = FakeRos(), self.Runner()
        return ros, runner, Mission(MapStore(tempfile.mkdtemp(prefix='bbp_')), ros, runner, detector_wait_s=0.3)

    def test_P11_who_flies_in_the_status(self):
        ros, runner, m = self.mission()

        def control(**fcu):
            ros.set_fcu(**fcu)
            st = m.status(0)[1]
            self.assertEqual(st['control'], m.control())
            return st['control']
        self.assertEqual(control(armed=False, mode='POSCTL'), {'who': 'nobody', 'mode': 'POSCTL'})
        self.assertEqual(control(armed=True, mode='OFFBOARD'), {'who': 'program', 'mode': 'OFFBOARD'})
        self.assertEqual(control(armed=True, mode='POSCTL'), {'who': 'pilot', 'mode': 'POSCTL', 'manual': True})
        self.assertEqual(control(armed=True, mode='STABILIZED'), {'who': 'pilot', 'mode': 'STABILIZED', 'manual': True})
        self.assertEqual(control(armed=True, mode='AUTO.RTL'), {'who': 'pilot', 'mode': 'AUTO.RTL', 'manual': False})
        # AUTO.LAND: ours only during a run of this server or shortly after it, and only if its broker has not
        # said that the pilot flies
        self.assertEqual(control(armed=True, mode='AUTO.LAND'), {'who': 'pilot', 'mode': 'AUTO.LAND', 'manual': False})
        runner.is_running = True
        self.assertEqual(control(), {'who': 'program', 'mode': 'AUTO.LAND', 'landing': True})
        runner.pilot = 'POSCTL'
        self.assertEqual(control(), {'who': 'pilot', 'mode': 'AUTO.LAND', 'manual': False})
        runner.is_running, runner.pilot, runner.ended_at = False, None, time.monotonic() - 5.0
        self.assertEqual(control()['who'], 'program')
        runner.ended_at = time.monotonic() - 3600.0
        self.assertEqual(control()['who'], 'pilot')
        ros.stale = True
        self.assertEqual(control(), {'who': 'unknown', 'mode': ''})
        ros.stale = False
        ros.set_fcu(connected=False)
        self.assertEqual(m.control(), {'who': 'unknown', 'mode': ''})
        ros.set_fcu(connected=True, armed=None)
        self.assertEqual(m.control()['who'], 'nobody')

    def test_P11b_a_stop_while_the_pilot_flies_says_so(self):
        ros, runner, m = self.mission()
        ros.set_fcu(armed=True, mode='OFFBOARD')
        runner.is_running = True
        self.assertEqual(m.stop(), (200, {'result': 'stopping: landing'}))
        m.stopper.join(5)
        self.assertEqual(runner.notes, [None])                 # the record of v5: "STOP: landing"
        ros.set_fcu(armed=True, mode='POSCTL')
        runner.is_running = True
        code, reply = m.stop()
        m.stopper.join(5)
        self.assertEqual(code, 200)
        self.assertEqual(reply, {'result': 'stopping the program: the pilot has control (mode=POSCTL) — the drone is not commanded',
                                 'pilot': 'POSCTL'})
        self.assertEqual(runner.notes[1], 'STOP: the pilot has control (mode=POSCTL) — the program is stopped, the drone is not commanded')
        self.assertFalse(runner.is_running, 'the Stop did not end the program')
        code, reply = m.stop()                                 # no mission, the pilot flies
        self.assertEqual((reply['result'], reply['pilot']), ('nothing to stop', 'POSCTL'))
        ros.set_fcu(armed=False)
        self.assertEqual(m.stop(), (200, {'result': 'nothing to stop'}))

    def test_P11c_the_record_of_the_run_and_the_flight_folder_keep_it(self):
        data = tempfile.mkdtemp(prefix='bbpf_')
        runs = os.path.join(data, 'runs')
        os.makedirs(runs)
        ros = FakeRos()
        at = Phases.at()['leg']
        runner = MissionRunner(runs, backend='fake', dev_path=FLIGHT, speedup=200.0,
                               fake_quirks='pilot:at=%.2f;hb=0.5' % at)
        fl = F.Flights(data, runs, ros, running=runner.running, drone='e6b1', settings=dict(F.DEFAULTS, ulog_fetch=0))
        runner.flights = fl
        self.addCleanup(runner.stop)
        runner.start(PROGRAM, MAP_JSON)
        t0 = time.monotonic()
        while runner.running() and time.monotonic() - t0 < 60:
            time.sleep(0.05)
        st = runner.status()
        self.assertEqual(st['pilot'], 'POSCTL')
        self.assertEqual((st['end']['reason'], st['end']['pilot'], st['end']['ok']),
                         ('stopped by the pilot (mode=POSCTL)', 'POSCTL', False))
        while not fl.idle() and time.monotonic() - t0 < 90:
            time.sleep(0.05)
        rows = fl.listing()['flights']
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['state'], rows[0]['end']['reason']), ('closed', 'stopped by the pilot (mode=POSCTL)'))
        with open(os.path.join(runs, rows[0]['id'], 'events.jsonl'), encoding='utf-8') as f:
            recs = [json.loads(x) for x in f if x.strip()]
        said = [r for r in recs if r.get('type') == 'event' and r.get('pilot') == 'POSCTL']
        self.assertEqual(len(said), 1, 'the flight record does not keep the pilot\'s record')
        self.assertEqual(recs[-1].get('pilot'), 'POSCTL')
        man = json.loads(fl.manifest_bytes(rows[0]['id']))
        self.assertIn('events.jsonl', [x['path'] for x in man['files']])
        # the next run of the same runner starts clean
        runner.fake_quirks = ''
        runner.start(PLAIN_LAND, MAP_JSON)
        self.assertIsNone(runner.status()['pilot'])
        while runner.running() and time.monotonic() - t0 < 150:
            time.sleep(0.05)
        self.assertIsNone(runner.status()['pilot'])
        self.assertTrue(runner.status()['end']['ok'])

    def test_P11d_the_stop_record_of_the_runner_takes_the_note(self):
        note = 'STOP: the pilot has control (mode=POSCTL) — the program is stopped, the drone is not commanded'
        for given, want in ((note, note), (None, 'STOP: landing')):
            runner = MissionRunner(tempfile.mkdtemp(prefix='bbpn_'), backend='fake', dev_path=FLIGHT, speedup=50.0)
            self.addCleanup(runner.stop)
            runner.start(PROGRAM, MAP_JSON)
            t0 = time.monotonic()
            while not (runner.status()['pos'] or {}).get('armed') and time.monotonic() - t0 < 60:
                time.sleep(0.02)
            runner.stop(note=given)
            while runner.running() and time.monotonic() - t0 < 90:
                time.sleep(0.05)
            texts = [e['text'] for e in runner.status()['events'] if e.get('type') == 'event' and e['text'].startswith('STOP')]
            self.assertEqual(texts, [want])


if __name__ == '__main__':
    unittest.main()
