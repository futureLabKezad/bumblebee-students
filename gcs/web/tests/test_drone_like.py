"""Studio 1.5 (15.12.2026): the studio does what the drone does (audit audit_shmel_code_20261212, D-01...D-18).

Reference: bb_mission 0.3.0 (student_drone.py, guards.py, student_stub.py, broker.py) and drone.py pg1g.
Each test names the finding. The numbers of the drone that the tests use come from those files.
1.6 (25.12.2026): these tests keep checking the studio in the mode of the drone BEFORE 18.12 (OLD below: bb_mission 0.3.0,
drone.py pg1g) -- a test may still give board_bb_mission itself. The drone of today: tests/test_drone_1812.py."""
import hashlib
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)
sys.path.insert(0, WEB)
from bbflight import apidoc, bbmap, coverage, fakedrone, hints, preflight, simrun, webapi  # noqa: E402

with open(os.path.join(WEB, 'testdata', 'map_final.txt'), encoding='utf-8') as f:
    MP = bbmap.from_map_txt(f.read(), name='field_real')

P = "import drone\ndrone.require_map('field_real')\n"
UP = P + "drone.takeoff(height=0.9)\n"          # line 3 is the takeoff


OLD = {'board_bb_mission': '0.3.0', 'board_drone_py': 'pg1g'}


def run(src, **kw):
    return simrun.run(src, MP, coverage.camera('gazebo'), **dict(OLD, **kw))


def review(src, **kw):
    r = run(src, **kw)
    return r, preflight.review(src, MP, coverage.camera('gazebo'), r)


def texts(r, level=None):
    return [e['text'] for e in r['events'] if level is None or e['level'] == level]


def has(r, part, level=None):
    return any(part in t for t in texts(r, level))


def logs(r):
    return [l['text'] for l in r['log']]


class Lights(unittest.TestCase):
    """D-01, D-12, D-14 (lights)."""

    def test_numbers_in_a_row_warn_until_0_3_1(self):
        r = run(UP + "drone.led_solid(0, 255, 0, duration=1)\ndrone.land_on_marker(0)\n")
        self.assertTrue(has(r, 'colour numbers in a row', 'warn'), r['events'])
        self.assertIn('TypeError', ' '.join(texts(r, 'warn')))
        r = run(UP + "drone.led_blink(255, 160, 0)\ndrone.land_on_marker(0)\n")
        self.assertTrue(has(r, 'colour numbers in a row', 'warn'))
        r = run(UP + "drone.led_solid(0, 255, 0, duration=1)\ndrone.land_on_marker(0)\n", board_bb_mission='0.3.1')
        self.assertFalse(has(r, 'colour numbers in a row'))

    def test_names_do_not_warn_and_other_effects_work(self):
        for call in ("led_solid(r=0, g=255, b=0, duration=1)", "led_blink(r=255, g=160, b=0, duration=1)",
                     "led_breathe(0, 120, 255, 2.0, 1.0)", "led_rainbow(1.0)", "led_off()"):
            r = run(UP + "drone.%s\ndrone.land_on_marker(0)\n" % call)
            self.assertFalse(has(r, 'colour numbers'), call)
            self.assertTrue(r['ok'], (call, r['events']))

    def test_float_colour_by_name_also_warns(self):
        for board in ('0.3.0', '0.3.1'):                 # drone.py set_led needs whole numbers whatever bb_mission does
            r = run(UP + "drone.led_solid(r=127.5, g=0, b=0, duration=1)\ndrone.land_on_marker(0)\n", board_bb_mission=board)
            self.assertTrue(has(r, 'fractional colour number', 'warn'), board)
            self.assertFalse(has(r, 'colour numbers in a row'), board)

    def test_lock_note_without_duration(self):
        r, pf = review(UP + "drone.led_solid(r=0, g=255, b=0)\ndrone.led_off()\ndrone.land_on_marker(0)\n")
        lock = [n for n in r['notes'] if 'stay paused' in n['text']]
        self.assertTrue(lock and lock[0]['line'] == 4 and lock[0]['code'] == 'D-01', r['notes'])
        self.assertTrue(any(f['code'] == 'D-01' and f['level'] == 'info' for f in pf['findings']))
        # 0.3.1: led_off() releases the lock, but a led_solid without a duration still keeps it until then (likely)
        r = run(UP + "drone.led_solid(r=0, g=255, b=0)\ndrone.land_on_marker(0)\n", board_bb_mission='0.3.1')
        self.assertTrue(any('stay paused' in n['text'] for n in r['notes']))
        r = run(UP + "drone.led_solid(r=0, g=255, b=0, duration=2)\ndrone.land_on_marker(0)\n")
        self.assertFalse(any('stay paused' in n['text'] for n in r['notes']))

    def test_effects_take_their_time(self):
        """D-12: blink 3 s, breathe 4 s, rainbow 5 s hold the program (measured on drone.py: 3.48 / 4.46 / 5.50 s)."""
        base = run(UP + "drone.land_on_marker(0)\n")['duration_s']
        for call, want in (('led_blink(r=1, g=1, b=1)', 3.45), ('led_breathe(r=1, g=1, b=1)', 4.45),
                           ('led_rainbow()', 5.45), ('led_solid(r=1, g=1, b=1)', 0.4)):
            d = run(UP + "drone.%s\ndrone.land_on_marker(0)\n" % call)['duration_s'] - base
            self.assertAlmostEqual(d, want, delta=0.11, msg=call)

    def test_limits_and_wrong_calls_fail_like_the_drone(self):
        for call, part in (("led_rainbow(duration=8)", 'duration from 0 to 5 s'), ("led_solid('red')", 'numbers only'),
                           ("led_blink(1, 2, 3, 4.0, 6)", 'duration from 0 to 5 s'), ("led_solid()", 'TypeError')):
            r = run(P + "drone.%s\n" % call)
            self.assertTrue(has(r, part, 'error'), (call, r['events']))


class Height(unittest.TestCase):
    """D-02 (explicit z), D-03 (descent > 0.6 m in one command)."""

    def test_explicit_z_warns(self):
        r = run(UP + "drone.fly_to(0.0, 0.5, z=0.9)\ndrone.land_on_marker(0)\n")
        w = [e for e in r['events'] if 'z is the height in the studio map' in e['text']]
        self.assertTrue(w and w[0]['line'] == 4 and w[0]['level'] == 'warn', r['events'])
        r = run(UP + "drone.fly_to_marker(1, z=0.9)\ndrone.land_on_marker(0)\n")
        self.assertTrue(has(r, 'z is the height in the studio map'))

    def test_no_z_and_move_do_not_warn(self):
        r = run(UP + "drone.fly_to(0.0, 0.5)\ndrone.move(z=0.3)\ndrone.move(z=-0.3)\ndrone.land_on_marker(0)\n")
        self.assertFalse(has(r, 'studio map'))
        self.assertTrue(r['ok'], r['events'])

    def test_descent_over_0_6_warns_landing(self):
        src = P + "drone.takeoff(height=1.3)\ndrone.move(z=-0.8)\ndrone.land_on_marker(0)\n"
        r = run(src)
        w = [e for e in r['events'] if 'goes down 0.80 m' in e['text']]
        self.assertTrue(w and w[0]['line'] == 4, r['events'])
        self.assertIn('LANDS', w[0]['text'])
        self.assertIn('0.5', hints.fix_for(w[0]['text']))
        r = run(P + "drone.takeoff(height=1.3)\ndrone.move(z=-0.5)\ndrone.land_on_marker(0)\n")
        self.assertFalse(has(r, 'goes down'))

    def test_descent_threshold_is_0_6_as_drone_py(self):
        # drone.py pg1g:2782 lands when z > target + 0.6 (audit w03: 0.61 lands, 0.59 does not)
        r = run(P + "drone.takeoff(height=1.3)\ndrone.move(z=-0.61)\ndrone.land_on_marker(0)\n")
        self.assertTrue(has(r, 'goes down 0.61 m'), r['events'])
        r = run(P + "drone.takeoff(height=1.3)\ndrone.move(z=-0.59)\ndrone.land_on_marker(0)\n")
        self.assertFalse(has(r, 'goes down'), r['events'])

    def test_move_keeps_the_commanded_height(self):
        r = run(UP + "drone.move(z=0.3)\nprint(round(drone.get_pos()[2], 2))\ndrone.land_on_marker(0)\n",
                board_bb_mission='0.3.1')
        self.assertIn('1.09', logs(r))         # floor -0.11 + 0.9 + 0.3


class Landing(unittest.TestCase):
    """D-09 (land() does not wait), D-10 (one takeoff, the mission ends with the landing)."""

    def test_land_returns_at_once(self):
        r = run(UP + "drone.land()\nprint('after land')\ntime_left = 1\n", board_bb_mission='0.3.1')
        land_t = next(e['t'] for e in r['events'] if 'AUTO.LAND' in e['text'])
        after = next(l['t'] for l in r['log'] if l['text'] == 'after land')
        self.assertLess(after - land_t, 0.5)
        self.assertEqual(r['trace'][-1][5], 0)                    # still lands in the end

    def test_program_ending_while_landing_says_how_the_drone_records_it(self):
        r = run(UP + "drone.land()\n")
        self.assertTrue(has(r, 'still landing after land()', 'error'), r['events'])
        self.assertFalse(r['ok'])                                  # broker.py:465-484: ok=false on the drone
        self.assertIn('pilot or a failsafe', ' '.join(texts(r)))
        self.assertFalse(has(r, 'ended with the drone in the air'))
        r = run(UP + "import time\ndrone.land()\ntime.sleep(8)\n")
        self.assertFalse(has(r, 'still landing'), r['events'])
        self.assertEqual(r['trace'][-1][5], 0)
        # 1.6: 0.3.1 + pg1i still end red, with another record (chain run proverka/e2e_031_pg1i, C5)
        r = run(UP + "drone.land()\n", board_bb_mission='0.3.1')
        self.assertTrue(has(r, 'the broker landed it', 'error'), r['events'])
        self.assertFalse(r['ok'])

    def test_flight_command_while_landing_is_not_executed(self):
        r = run(UP + "drone.land()\nok = drone.fly_to(0.0, 0.5)\nprint(ok)\nimport time\ntime.sleep(8)\n")
        self.assertTrue(has(r, 'landing after land()', 'warn'))
        self.assertIn('False', logs(r))

    def test_safe_land_after_land_waits_for_the_touchdown(self):
        r = run(UP + "drone.land()\ndrone.land_on_marker(0)\nprint('down')\n")
        self.assertTrue(r['ok'], r['events'])
        self.assertEqual(r['trace'][-1][5], 0)

    def test_one_takeoff_per_mission(self):
        r = run(UP + "drone.land_on_marker(0)\nprint(drone.takeoff(height=0.9))\n")
        self.assertTrue(has(r, 'only one takeoff per mission', 'error'), r['events'])
        self.assertIn('False', logs(r))
        self.assertEqual(sum(1 for e in r['events'] if 'arming and takeoff' in e['text']), 1)

    def test_sleep_or_flight_after_the_landing_ends_the_mission(self):
        for tail in ("import time\ntime.sleep(2)\n", "drone.hover(1)\n", "drone.fly_to(0, 0.5)\n", "drone.move(x=0.3)\n"):
            r = run(UP + "drone.land_on_marker(0)\n" + tail + "print('done')\n", board_bb_mission='0.3.1')
            self.assertTrue(has(r, 'has already landed — the mission is over', 'error'), (tail, r['events']))
            self.assertEqual(r['end_reason'], 'the drone stopped the program', tail)
            self.assertNotIn('done', logs(r), tail)

    def test_print_beep_lights_after_the_landing_work(self):
        r = run(UP + "drone.land_on_marker(0)\ndrone.beep(1)\ndrone.led_off()\nprint('done')\n", board_bb_mission='0.3.1')
        self.assertTrue(r['ok'], r['events'])
        self.assertIn('done', logs(r))


class Values(unittest.TestCase):
    """D-11 (None), D-16 (print at the end), D-14 (time module and limits)."""

    def test_get_pos_gives_none_in_every_7th_call(self):
        src = P + "for i in range(14):\n    p = drone.get_pos()\n    print(i + 1, p[0] is None)\n"
        out = logs(run(src))
        self.assertIn('7 True', out)
        self.assertIn('14 True', out)
        self.assertIn('6 False', out)
        out = logs(run(src, none_every=0))
        self.assertNotIn('7 True', out)

    def test_vision_pose_age_is_none_only_before_the_first_pose(self):
        # drone.py:2217 gives inf (-> None) only before the first vpe_fix pose; the studio always has a pose
        src = P + "a = [drone.vision_pose_age() for i in range(14)]\nprint(any(v is None for v in a))\n"
        self.assertIn('False', logs(run(src)))

    def test_none_in_arithmetic_is_an_error_with_advice(self):
        src = P + "for i in range(7):\n    x, y, z = drone.get_pos()\n    d = x - 1.0\n"
        r = run(src)
        e = [x for x in r['events'] if 'NoneType' in x['text']]
        self.assertTrue(e and e[0]['line'] == 5, r['events'])
        self.assertIn('is None', hints.fix_for(e[0]['text']))

    def test_print_arrives_at_the_end(self):
        r = run(UP + "print('one')\ndrone.hover(5)\nprint('two')\ndrone.land_on_marker(0)\n")
        lines = [l for l in r['log'] if l['text'] in ('one', 'two')]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]['t'], lines[1]['t'])            # both at the end of the program
        self.assertLess(lines[0]['t_print'], lines[1]['t_print'])
        self.assertTrue(any(n['code'] == 'D-16' for n in r['notes']))
        r = run(UP + "print('one')\ndrone.hover(5)\nprint('two')\ndrone.land_on_marker(0)\n", board_bb_mission='0.3.1')
        t = [l['t'] for l in r['log'] if l['text'] in ('one', 'two')]
        self.assertGreater(t[1] - t[0], 4.9)
        self.assertFalse(any(n['code'] == 'D-16' for n in r['notes']))

    def test_time_module_has_the_four_names_of_the_drone(self):
        for name in ('strftime', 'localtime', 'gmtime'):
            r = run("import time\nprint(time.%s('%%H'))\n" % name if name == 'strftime' else "import time\nprint(time.%s())\n" % name)
            self.assertTrue(has(r, 'AttributeError', 'error'), (name, r['events']))
            self.assertIn('only sleep, time, monotonic', hints.fix_for(texts(r, 'error')[0]))
        r = run("import time\nt = time.time()\nt2 = time.monotonic() + time.perf_counter()\ntime.sleep(1)\nprint('ok')\n")
        self.assertTrue(r['ok'], r['events'])

    def test_limits_of_the_drone_module(self):
        cases = [(P + "drone.check_aruco(timeout=20)\n", 'at most 15 s'),
                 (P + "drone.wait_position_stable(timeout=40)\n", 'at most 30 s'),
                 (UP + "drone.fly_to_marker(1, quorum_timeout=40)\ndrone.land_on_marker(0)\n", 'at most 30 s'),
                 (P + "drone.beep(0)\n", 'from 1 to 10 times'), (P + "drone.beep(12)\n", 'from 1 to 10 times'),
                 (UP + "drone.check_flight_profile('INDOOR_ARUCO_SLOW')\ndrone.land_on_marker(0)\n", 'only before takeoff'),
                 (P + "drone.check_flight_profile('name')\n", 'unknown profile')]
        for src, part in cases:
            r = run(src)
            self.assertTrue(has(r, part, 'error'), (src, r['events']))
            self.assertTrue(hints.fix_for(texts(r, 'error')[0]), src)
        r = run(P + "print(drone.check_flight_profile('INDOOR_ARUCO_SLOW'))\ndrone.beep(10)\n")
        self.assertTrue(r['ok'], r['events'])


class Takeoff(unittest.TestCase):
    """D-06 (one frame), D-07 (start place), D-15(3) (climb speed)."""

    def test_one_empty_frame_refuses_the_takeoff_and_it_is_said(self):
        r = run(P + "ok = drone.takeoff(height=0.9)\nprint(ok)\n", ground_read_p=0.0)
        self.assertTrue(has(r, 'one camera frame without the marker', 'error'), r['events'])
        self.assertFalse(r['ok'])
        self.assertIn('False', logs(r))
        r = run(P + "a = drone.takeoff(height=0.9)\nb = a or drone.takeoff(height=0.9)\nprint(a, b)\ndrone.land_on_marker(0)\n",
                ground_read_p=0.5, seed=10)            # seed 10: the first frame is empty, the second is not
        self.assertIn('False True', logs(r))     # a refused takeoff does not count: a second try is allowed
        self.assertEqual(sum(1 for e in r['events'] if 'arming and takeoff' in e['text']), 1)

    def test_unchecked_takeoff_is_a_note(self):
        _r, pf = review(UP + "drone.land_on_marker(0)\n")
        f = [f for f in pf['findings'] if f['code'] == 'D-06']
        self.assertTrue(f and f[0]['level'] == 'info' and f[0]['line'] == 3)
        _r, pf = review(P + "if not drone.takeoff(height=0.9):\n    exit(1)\ndrone.land_on_marker(0)\n")
        self.assertFalse([f for f in pf['findings'] if f['code'] == 'D-06'])

    def test_start_advice_says_behind_marker_0(self):
        self.assertIn('11 cm behind', hints.fix_for('guard: no marker in view on the ground; takeoff refused'))
        self.assertIn('11 cm behind', hints.fix_for('at the start the camera does not see 1 marker(s); check how the drone stands'))

    def test_slow_climb_takes_its_time_and_warns(self):
        a = run(P + "drone.takeoff(height=1.3)\ndrone.land_on_marker(0)\n")['duration_s']
        r = run(P + "drone.takeoff(height=1.3, speed=0.04)\ndrone.land_on_marker(0)\n")
        self.assertGreater(r['duration_s'] - a, 1.3 / 0.04 - 1.3 / 0.15 - 0.5)
        self.assertTrue(has(r, 'may return False', 'warn'), r['events'])
        self.assertFalse(has(run(UP + "drone.land_on_marker(0)\n"), 'may return False'))


class Times(unittest.TestCase):
    """D-15 (1) a given-up leg goes on, (2) slow landing approach, (4) budget from the takeoff + the wall clock."""

    def test_given_up_leg_goes_on(self):
        src = UP + ("ok = drone.fly_to(0.06, 2.9, speed=0.02)\np1 = drone.get_pos()\ndrone.hover(60)\np2 = drone.get_pos()\n"
                    "print(ok, round(p1[1], 1), round(p2[1], 2))\ndrone.land_on_marker(0)\n")
        r = run(src, none_every=0)
        ok, y1, y2 = logs(r)[-1].split() if logs(r)[-1].startswith('False') else ('?', 0, 0)
        self.assertEqual(ok, 'False', r['log'])
        self.assertGreater(float(y2), float(y1) + 0.5)
        self.assertTrue(has(r, 'keeps flying to the point', 'warn'))

    def test_slow_landing_approach_lands_short_and_says_so(self):
        r = run(UP + "drone.fly_to(0.06, 2.9)\ndrone.safe_land(0, 0, precision_speed=0.03)\n")
        w = [e for e in r['events'] if 'approach did not finish' in e['text']]
        self.assertTrue(w, r['events'])
        self.assertGreater(abs(r['trace'][-1][2]), 0.5)          # landed far from (0, 0)

    def test_budget_counts_from_the_takeoff(self):
        src = P + "import time\ntime.sleep(40)\ndrone.takeoff(height=0.9)\ndrone.hover(270)\ndrone.land_on_marker(0)\n"
        r = run(src, time_budget_s=300)
        self.assertFalse(has(r, 'budget'), r['events'])

    def test_wall_clock_budget_plus_90(self):
        r = run(P + "import time\ntime.sleep(400)\nprint('late')\n", time_budget_s=300)
        self.assertTrue(has(r, 'longer than 390 s', 'error'), r['events'])
        self.assertNotIn('late', logs(r))


class TextsAndHelp(unittest.TestCase):
    """D-08, D-13, D-14 (snippet), D-17, D-18."""

    def test_edge_text_does_not_promise_a_position_guard(self):
        x0, y0, x1, y1 = bbmap.bounds(MP, 0.0)
        _r, pf = review(UP + "drone.fly_to(%.3f, 0.5)\ndrone.land_on_marker(0)\n" % (x1 + 0.25))
        edge = [f for f in pf['findings'] if f['code'] == 'EDGE']
        self.assertTrue(edge)
        self.assertIn('refuses targets', edge[0]['why'])
        self.assertNotIn('The guard lands the drone outside the map', edge[0]['why'])

    def test_move_heading_and_get_pos_notes(self):
        _r, pf = review(UP + "drone.move(x=0.3)\nx, y, z = drone.get_pos()\ndrone.land_on_marker(0)\n")
        c = {f['code']: f for f in pf['findings']}
        self.assertEqual(c['D-13']['line'], 4)
        self.assertEqual(c['D-11']['line'], 5)

    def test_help_tells_the_drone_truth(self):
        d = {c['name']: c for c in apidoc.docs()}
        self.assertNotIn('True when STOP', d['should_land']['help'])
        self.assertIn('INDOOR_ARUCO_SLOW', d['check_flight_profile']['snippet'])
        self.assertIn('r=', d['led_solid']['snippet'])
        self.assertIn('r=', d['led_blink']['snippet'])
        self.assertIn('return at once', d['land']['help'])
        self.assertIn('None', d['get_pos']['help'])
        self.assertNotIn('should_land', hints.fix_for('"while True" loop without break'))

    def test_disarmed_text_points_at_stderr(self):
        self.assertIn('stderr.txt', hints.fix_for('the drone is disarmed although this program did not land it (the pilot, '
                                                  'the kill switch or the flight controller) — the mission is over'))

    def test_unknown_tune_is_a_note(self):
        r = run(P + "drone.play_sound('xyz')\ndrone.play_sound('ok')\n")
        n = [n for n in r['notes'] if n['code'] == 'D-18']
        self.assertEqual(len(n), 1)
        self.assertEqual(n[0]['line'], 3)

    def test_studio_page_result_is_plain_json(self):
        out = webapi.studio(UP + "drone.led_solid(0, 255, 0)\nprint(drone.get_pos())\ndrone.land()\n", bbmap.to_json(MP),
                            'gazebo', '{}')        # the page: today's defaults (0.3.1 + pg1i)
        self.assertNotIn('NaN', out)
        r = json.loads(out)
        self.assertTrue(r['notes'])
        self.assertTrue(all(f['fix'] for f in r['preflight']['findings'] if f['level'] != 'info'))


class SameFilesAsTheDrone(unittest.TestCase):
    """codecheck.py and bbmap.py are byte copies of bb_mission 0.3.0 (the audit pinned these hashes)."""
    PINS = {'codecheck.py': '88a64688c3b2365c2553eaee45033c4964c36e33b4b7c5a070d2d17d99ddce35',
            'bbmap.py': '0d503806ae4a5aca9c11fe6b870bb108f3adf8c95b85088317d6051e885978bf'}
    BOARDS = [os.path.join(WEB, '..', '..', pkg, 'payload', 'opt', 'bb_mission', 'bb_mission')
              for pkg in ('drone_pkg_bb_mission_030_e6b1_mac_20261204', 'drone_pkg_bb_mission_031_e6b1_20261215')]

    def test_pinned(self):
        for name, sha in self.PINS.items():
            with open(os.path.join(WEB, 'bbflight', name), 'rb') as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), sha, name)

    def test_same_as_the_package_when_it_is_here(self):
        here = [b for b in self.BOARDS if os.path.isdir(b)]
        if not here:
            self.skipTest('the bb_mission packages (0.3.0, 0.3.1) are not next to this folder')
        for board in here:
            for name in self.PINS:
                with open(os.path.join(WEB, 'bbflight', name), 'rb') as a, open(os.path.join(board, name), 'rb') as b:
                    self.assertEqual(a.read(), b.read(), (board, name))


class Defaults(unittest.TestCase):
    def test_board_version_and_drone_numbers(self):
        d = fakedrone.DEFAULTS
        self.assertEqual(d['board_bb_mission'], '0.3.1')    # e6b1 since 18.12 (1.6)
        self.assertEqual(d['board_drone_py'], 'pg1i')
        self.assertEqual(d['descent_land_m'], 0.6)          # drone.py pg1g:2782
        self.assertEqual(d['wall_extra_s'], 90.0)           # mission_runner.py:245
        self.assertEqual(d['takeoff_timeout_s'], 30.0)      # drone.py pg1g takeoff -> navigate_wait(timeout=30.0)
        self.assertEqual(d['ground_read_p'], 1.0)


if __name__ == '__main__':
    unittest.main()
