"""Layer 3 on the drone side: the student module, the guards, runner_child (fake backend)."""
import hashlib
import os
import re
import unittest

from common import FLIGHT, MP, ROOT, events, example, run_child

from bb_mission import codecheck, student_drone
from bb_mission.backends import FakeBackend
from bb_mission.guards import ProgramStopped


class SharedCopies(unittest.TestCase):
    def test_bbmap_and_codecheck_are_exact_copies(self):
        for name in ('bbmap.py', 'codecheck.py'):
            with open(os.path.join(ROOT, 'bb_mission', name), 'rb') as f:
                a = f.read()
            with open(os.path.join(FLIGHT, 'bbflight', name), 'rb') as f:
                b = f.read()
            self.assertEqual(hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest(), name)


def flown(msgs):
    """fly targets as the fake drone printed them is not reported; use the pos trace end points instead"""
    return [m for m in msgs if m.get('type') == 'pos']


class StudentModule(unittest.TestCase):
    def setUp(self):
        from bbflight import coverage
        self.b = FakeBackend(MP, coverage.camera('drone'), speedup=0)
        self.sd = student_drone.StudentDrone(self.b, MP)
        self.mod = student_drone.build_module(self.sd)

    def test_only_student_names(self):
        names = {n for n in dir(self.mod) if not n.startswith('_')}
        self.assertEqual(names, set(codecheck.STUDENT_API))
        for bad in ('set_param', 'arming', 'set_mode', 'navigate', 'apply_flight_profile', 'set_servo_angle'):
            self.assertFalse(hasattr(self.mod, bad), bad)
        self.assertFalse(hasattr(self.mod.takeoff, '__self__'))

    def test_refusals_return_false(self):
        d = self.mod
        self.assertFalse(d.fly_to(0, 0.5))                  # not flying yet
        self.assertFalse(d.takeoff(2.0))                    # above the tested 1.3
        self.assertTrue(d.takeoff(0.9))
        self.assertFalse(d.fly_to(0, 0.5, speed=0.2))       # above the tested 0.10
        self.assertFalse(d.fly_to(5.0, 0.0))                # outside the field
        self.assertFalse(d.fly_to(0, 0.5, z=self.sd.guard.floor_z + 2.0))   # too high
        self.assertFalse(d.fly_to(float('nan'), 0.5))
        self.assertTrue(d.fly_to(0.0, 0.5))
        self.assertTrue(d.land_on_marker(0))

    def test_bad_durations_raise(self):
        self.assertTrue(self.mod.takeoff(0.9))
        for bad in (-1, float('nan'), 1e9, 'x'):
            with self.assertRaises(ValueError):
                self.mod.hover(bad)

    def test_move_goes_forward(self):
        self.assertTrue(self.mod.takeoff(0.9))
        x0, y0, _ = self.mod.get_pos()
        self.assertTrue(self.mod.move(x=0.5))
        x1, y1, _ = self.mod.get_pos()
        self.assertGreater(x1 - x0, 0.4)                    # heading -1.5 deg: forward = +x
        self.assertLess(abs(y1 - y0), 0.05)

    def test_vision_guard_works_with_short_waits(self):
        # review #2 item 3: hover(1) in a loop must not reset the vision guard
        self.assertTrue(self.mod.takeoff(0.9))
        self.b.vision_age = lambda: 10.0
        with self.assertRaises(ProgramStopped):
            for _ in range(60):
                self.mod.hover(1)
        self.assertFalse(self.b.armed())

    def test_one_takeoff_per_run(self):
        # review #2 item 4: after a landing (by anyone) no second flight
        self.assertTrue(self.mod.takeoff(0.9))
        self.assertTrue(self.mod.land())
        self.assertFalse(self.mod.takeoff(0.9))
        with self.assertRaises(ProgramStopped):
            self.mod.hover(1)

    def test_safe_land_sends_only_checked_numbers(self):
        # review #2 item 2: the backend gets the floats the guard checked
        calls = []
        orig = self.b.safe_land
        self.b.safe_land = lambda x, y, v: (calls.append((x, y, v)), orig(x, y, v))[1]
        self.assertTrue(self.mod.takeoff(0.9))

        class Flip:
            n = 0

            def __float__(self):
                Flip.n += 1
                return 0.3 if Flip.n == 1 else 12.0
        self.mod.safe_land(Flip(), Flip())
        self.assertTrue(all(isinstance(c, (float, type(None))) for c in calls[-1][:2]), calls)
        x, y, _ = self.mod.get_pos()
        self.assertLess(max(abs(x), abs(y)), 3.0)

    def test_long_lights_and_waits_refused(self):
        with self.assertRaises(ValueError):
            self.sd.dispatch('led_blink', [255, 0, 0, 4.0, 600], {})
        with self.assertRaises(ValueError):
            self.sd.dispatch('check_aruco', [1800], {})
        with self.assertRaises(ValueError):
            self.sd.dispatch('beep', [1000], {})
        with self.assertRaises(ValueError):
            self.sd.dispatch('arming', [True], {})

    def test_stop_request_lands_and_ends(self):
        self.assertTrue(self.mod.takeoff(0.9))
        self.b._should_land = True
        with self.assertRaises(ProgramStopped):
            self.mod.hover(5)
        self.assertFalse(self.b.armed())
        with self.assertRaises(ProgramStopped):            # and nothing flies after that
            self.mod.takeoff(0.9)


class Child(unittest.TestCase):
    def test_flight_marker_like_the_simulation(self):
        code, msgs = run_child(example('flight_marker_student.py'))
        self.assertEqual(code, 0, msgs[-3:])
        self.assertTrue(any(m.get('type') == 'preflight' and m['ok'] for m in msgs))
        self.assertEqual(events(msgs, 'error'), [])
        end = msgs[-1]
        self.assertTrue(end['ok'], end)
        self.assertFalse(end['armed'])
        # the same three legs as flight_marker.py: it ends on marker 0
        last = [m for m in msgs if m.get('type') == 'pos'][-1]
        self.assertLess(abs(last['x']) + abs(last['y']), 0.05)

    def test_loop_flies_whole_route(self):
        code, msgs = run_child(example('flight_marker_loop_student.py'))
        self.assertEqual(code, 0, [m for m in msgs if m.get('type') in ('event', 'end')][-5:])
        pos = [(m['x'], m['y']) for m in msgs if m.get('type') == 'pos']
        for mx, my in ((0.021, 2.921), (-1.191, 2.928), (-1.227, 0.953)):        # markers 3, 13, 11 visited
            self.assertLess(min(((x - mx) ** 2 + (y - my) ** 2) ** 0.5 for x, y in pos), 0.05, (mx, my))

    def test_guard_landing_cannot_be_caught(self):
        src = ('import drone\ndrone.takeoff(0.9)\ntry:\n    drone.hover(400)\nexcept Exception as e:\n    print("caught", e)\n'
               'drone.takeoff(0.9)\ndrone.hover(600)\ndrone.land()\n')
        code, msgs = run_child(src, budget=60)
        self.assertNotEqual(code, 0)
        self.assertIn('guard', msgs[-1]['reason'])
        self.assertEqual(sum(1 for e in events(msgs) if 'arming and takeoff' in e['text']), 1)
        self.assertFalse(any(m.get('type') == 'log' and 'caught' in m['text'] for m in msgs))
        self.assertFalse(msgs[-1]['armed'])

    def test_rejected_by_layer1_never_runs(self):
        code, msgs = run_child('import drone\nm = drone\nm.set_param("X", 1)\n')
        self.assertEqual(code, 2)
        self.assertFalse(any(m.get('type') == 'pos' for m in msgs))

    def test_error_in_program_lands(self):
        code, msgs = run_child('import drone\ndrone.takeoff(0.9)\nx = 1 / 0\n')
        self.assertEqual(code, 1)
        e = [x for x in events(msgs, 'error') if 'ZeroDivisionError' in x['text']]
        self.assertTrue(e and e[0]['line'] == 3)
        self.assertFalse(msgs[-1]['armed'])

    def test_program_ending_in_the_air_is_landed(self):
        code, msgs = run_child('import drone\ndrone.takeoff(0.9)\ndrone.hover(2)\n')
        self.assertTrue(any('in the air' in e['text'] for e in events(msgs)))
        self.assertFalse(msgs[-1]['armed'])
        # third review r5: the app shows ok=false in red as "End: <reason>"; the reason must say what happened
        self.assertEqual((msgs[-1]['ok'], msgs[-1]['reason']), (False, 'the program ended in the air — the broker landed the drone'))

    def test_frame_escape_reaches_nothing(self):
        # review #2 item 1: the generator-frame walk passes layer 1, but in the student's
        # process there is no guard, no backend, no drone.py to reach
        src = ('import drone\n'
               'def peek():\n    yield gen.gi_frame.f_back\n'
               'gen = peek()\nf = next(gen)\nseen = []\n'
               'while f is not None:\n    seen.extend(list(f.f_locals.keys()))\n    seen.extend(list(f.f_globals.keys()))\n    f = f.f_back\n'
               'print("SEEN", sorted(set(seen)))\n'
               'drone.takeoff(0.9)\nprint("FLY", drone.fly_to(15, 15, speed=3))\ndrone.land()\n')
        code, msgs = run_child(src)
        seen = ' '.join(m['text'] for m in msgs if m.get('type') == 'log' and m['text'].startswith('SEEN'))
        for word in ('sd', 'guard', 'backend', 'real_drone', 'StudentDrone'):
            self.assertNotIn("'%s'" % word, seen)
        self.assertTrue(any(m.get('type') == 'log' and m['text'] == 'FLY False' for m in msgs), msgs[-5:])
        pos = [(m['x'], m['y']) for m in msgs if m.get('type') == 'pos']
        self.assertLess(max(max(abs(x), abs(y)) for x, y in pos), 4.0)

    def test_guard_messages_keep_the_program_line(self):
        code, msgs = run_child('import drone\ndrone.takeoff(0.9)\n\ndrone.fly_to(5.0, 0.0)\ndrone.land()\n')
        e = [x for x in events(msgs, 'error') if 'outside the field' in x['text']]
        self.assertTrue(e and e[0]['line'] == 4, msgs[-4:])

    def test_objects_cannot_cross_to_the_broker(self):
        src = ('import drone\nclass F:\n    def __float__(self):\n        return 12.0\n'
               'drone.takeoff(0.9)\ndrone.safe_land(F(), F())\n')
        code, msgs = run_child(src)
        self.assertTrue(any('TypeError' in e['text'] for e in events(msgs, 'error')), msgs[-4:])
        self.assertFalse(msgs[-1]['armed'])

    def test_print_flood_is_capped(self):
        code, msgs = run_child('import drone\nfor i in range(200000):\n    print("x" * 50)\n')
        logs = [m for m in msgs if m.get('type') == 'log']
        self.assertLess(len(logs), 6000)
        self.assertTrue(any('too much' in e['text'] for e in events(msgs)))

    def test_detector_with_another_map_refuses_preflight(self):
        code, msgs = run_child(example('flight_marker_student.py'), extra=['--fake-detector-sha', 'ab' * 32])
        self.assertEqual(code, 3)
        self.assertTrue(any('another map' in e['text'] for e in events(msgs, 'error')))

    def test_preflight_refuses_when_not_on_the_start_marker(self):
        # the drone stands at marker 0; the preflight is told the start is marker 1 (~1 m away):
        # the same check catches "the map does not match the floor"
        code, msgs = run_child(example('flight_marker_student.py'), extra=['--start-marker', '1', '--start-radius', '0.35'])
        self.assertEqual(code, 3)
        self.assertTrue(any('from marker 1' in e['text'] for e in events(msgs, 'error')))


if __name__ == '__main__':
    unittest.main()
