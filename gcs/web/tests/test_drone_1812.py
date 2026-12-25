"""Studio 1.6 (25.12.2026): the studio as the drone e6b1 runs since 18.12 -- bb_mission 0.3.1 + drone.py pg1i (sha edc2c854).

What the tests expect was seen on the real chain (broker.py 0.3.1 + drone.py pg1i on a fake ROS, no drone):
proverka/e2e_031_pg1i/v16_checks.out.txt, cases C1-C9. These tests use the DEFAULTS of the studio (no board_* given),
so they also check that the defaults are today's drone."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)
sys.path.insert(0, WEB)
from bbflight import apidoc, bbmap, coverage, fakedrone, hints, preflight, simrun  # noqa: E402

with open(os.path.join(WEB, 'testdata', 'map_final.txt'), encoding='utf-8') as f:
    MP = bbmap.from_map_txt(f.read(), name='field_real')

P = "import drone\ndrone.require_map('field_real')\n"
UP = P + "drone.takeoff(height=0.9)\n"


def run(src, **kw):
    return simrun.run(src, MP, coverage.camera('gazebo'), **kw)


def texts(r, level=None):
    return [e['text'] for e in r['events'] if level is None or e['level'] == level]


def has(r, part, level=None):
    return any(part in t for t in texts(r, level))


class Defaults(unittest.TestCase):
    def test_today_drone(self):
        self.assertEqual(fakedrone.DEFAULTS['board_bb_mission'], '0.3.1')
        self.assertEqual(fakedrone.DEFAULTS['board_drone_py'], 'pg1i')

    def test_version_order(self):
        self.assertTrue(fakedrone._drone_py({'board_drone_py': 'pg1i'}, 'pg1i'))
        self.assertFalse(fakedrone._drone_py({'board_drone_py': 'pg1h'}, 'pg1i'))
        self.assertTrue(fakedrone._board({'board_bb_mission': '0.3.1'}, '0.3.1'))
        self.assertFalse(fakedrone._board({'board_bb_mission': '0.3.0'}, '0.3.1'))


class Lights(unittest.TestCase):
    def test_numbers_in_a_row_work(self):
        """C1: led_solid(0, 255, 0, 1) runs on 0.3.1 (whole numbers stay int)."""
        r = run(UP + "drone.led_solid(0, 255, 0, 1)\ndrone.led_blink(255, 160, 0, 4.0, 1)\ndrone.land_on_marker(0)\n")
        self.assertFalse(has(r, 'colour numbers in a row'), r['events'])
        self.assertTrue(r['ok'], r['events'])

    def test_fractional_number_still_warns(self):
        """C2: led_solid(r=127.5, ...) -> TypeError in drone.py also with 0.3.1."""
        r = run(UP + "drone.led_solid(r=127.5, g=0, b=0, duration=1)\ndrone.land_on_marker(0)\n")
        self.assertTrue(has(r, 'fractional colour number', 'warn'), r['events'])

    def test_positional_fraction_warns_and_whole_float_does_not(self):
        """Review 25.12 (R1, R2 on the stand): led_solid(127.5, 0, 0, 1) fails on the drone; r=255.0 works on 0.3.1."""
        r = run(UP + "drone.led_solid(127.5, 0, 0, 1)\ndrone.land_on_marker(0)\n")
        self.assertTrue(has(r, 'fractional colour number', 'warn'), r['events'])
        r = run(UP + "drone.led_solid(r=255.0, g=0, b=0, duration=1)\ndrone.led_blink(255.0, 0, 0, 4.0, 1)\n"
                     "drone.land_on_marker(0)\n")
        self.assertFalse(has(r, 'fractional'), r['events'])
        self.assertFalse(has(r, 'colour numbers'), r['events'])

    def test_lock_note_stays(self):
        """C3: /tmp/led_busy stays after led_solid without duration + led_off(), with 0.3.1 + pg1i."""
        r = run(P + "drone.led_solid(r=0, g=255, b=0)\ndrone.led_off()\n")
        n = [n for n in r['notes'] if 'stay paused' in n['text']]
        self.assertTrue(n, r['notes'])
        self.assertIn('even after led_off()', n[0]['text'])
        self.assertNotIn('0.3.0', n[0]['text'])                  # not only an old-version note: true on 0.3.1 too

    def test_help_no_longer_says_until_0_3_1(self):
        d = {c['name']: c for c in apidoc.docs()}
        for name in ('led_solid', 'led_blink'):
            self.assertNotIn('until bb_mission 0.3.1', d[name]['help'])


class Descent(unittest.TestCase):
    def test_big_descent_after_takeoff_does_not_warn(self):
        """C4: pg1i -- takeoff 1.3, move(z=-0.8): the drone goes down, no landing."""
        r = run(P + "drone.takeoff(height=1.3)\nprint(drone.move(z=-0.8))\ndrone.fly_to(0.0, 0.5, z=0.30)\n"
                    "drone.land_on_marker(0)\n")
        self.assertFalse(has(r, 'goes down'), r['events'])
        self.assertIn('True', [l['text'] for l in r['log']])

    def test_big_descent_with_fly_to_does_not_warn(self):
        r = run(P + "drone.takeoff(height=1.3)\ndrone.fly_to(0.0, 0.5, z=0.30)\ndrone.land_on_marker(0)\n")
        self.assertFalse(has(r, 'goes down'), r['events'])        # 0.89 m down after the takeoff target: pg1i flies it

    def test_unknown_drone_py_name_keeps_the_old_rule(self):
        for name in ('r2j', 'pg1', 'PG1I', ''):
            self.assertFalse(fakedrone._drone_py({'board_drone_py': name}, 'pg1i'), name)

    def test_old_drone_py_still_warns(self):
        r = run(P + "drone.takeoff(height=1.3)\ndrone.move(z=-0.8)\ndrone.land_on_marker(0)\n", board_drone_py='pg1h')
        self.assertTrue(has(r, 'goes down 0.80 m', 'warn'), r['events'])

    def test_help_no_longer_limits_the_descent(self):
        d = {c['name']: c for c in apidoc.docs()}
        self.assertNotIn('at most 0.5 m', d['move']['help'])


class Landing(unittest.TestCase):
    def test_end_during_land_is_red_with_the_0_3_1_record(self):
        """C5: the program ends right after land(): ok=false, 'the broker landed it'."""
        r = run(UP + "drone.hover(1)\ndrone.land()\n")
        self.assertTrue(has(r, 'the broker landed it', 'error'), r['events'])
        self.assertFalse(has(r, 'pilot or a failsafe'))
        self.assertFalse(r['ok'])
        self.assertTrue(hints.fix_for(texts(r, 'error')[0]))

    def test_land_then_sleep_is_fine(self):
        """C6: land(); time.sleep(8) -> ok."""
        r = run(UP + "import time\ndrone.land()\ntime.sleep(8)\nprint('after the sleep')\n")
        self.assertTrue(r['ok'], r['events'])

    def test_fly_during_landing_false_then_safe_land_true(self):
        """C7: fly_to during the landing of land() -> False; safe_land -> True (drone.py watches the descent)."""
        r = run(UP + "drone.land()\nprint('fly', drone.fly_to(0.0, 0.5))\nprint('safe', drone.safe_land())\n")
        logs = [l['text'] for l in r['log']]
        self.assertIn('fly False', logs)
        self.assertIn('safe True', logs)

    def test_sleep_after_landing_still_ends_the_mission(self):
        """C9: unchanged in 0.3.1."""
        r = run(UP + "import time\ndrone.land_on_marker(0)\ntime.sleep(2)\nprint('done')\n")
        self.assertTrue(has(r, 'has already landed', 'error'))
        self.assertNotIn('done', [l['text'] for l in r['log']])


class Print(unittest.TestCase):
    def test_print_arrives_when_printed(self):
        """C8: 0.3.1 runs the program with -u."""
        r = run(UP + "print('one')\ndrone.hover(5)\nprint('two')\ndrone.land_on_marker(0)\n")
        t = {l['text']: l['t'] for l in r['log'] if l['text'] in ('one', 'two')}
        self.assertGreater(t['two'] - t['one'], 4.9)
        self.assertFalse(any('t_print' in l for l in r['log']))
        self.assertFalse(any(n['code'] == 'D-16' for n in r['notes']))


class StillTheSame(unittest.TestCase):
    """What 0.3.1 + pg1i did not change stays in the studio."""

    def test_explicit_z_still_warns(self):
        r = run(UP + "drone.fly_to(0.0, 0.5, z=0.9)\ndrone.land_on_marker(0)\n")
        w = [t for t in texts(r, 'warn') if 'z is the height in the studio map' in t]
        self.assertTrue(w and 'bb_mission 0.3.1' in w[0], r['events'])

    def test_limits_and_time_module(self):
        for src, part in ((P + "drone.check_aruco(timeout=20)\n", 'at most 15 s'), (P + "drone.beep(12)\n", 'from 1 to 10'),
                          ("import time\nprint(time.strftime('%H'))\n", 'AttributeError')):
            self.assertTrue(has(run(src), part, 'error'), src)

    def test_one_takeoff(self):
        r = run(UP + "drone.land_on_marker(0)\ndrone.takeoff(height=0.9)\n")
        self.assertTrue(has(r, 'only one takeoff per mission', 'error'))

    def test_review_notes(self):
        src = UP + "drone.move(x=0.3)\nx, y, z = drone.get_pos()\ndrone.land_on_marker(0)\n"
        r = run(src)
        codes = {f['code'] for f in preflight.review(src, MP, coverage.camera('gazebo'), r)['findings']}
        self.assertTrue({'D-06', 'D-11', 'D-13'} <= codes, codes)


if __name__ == '__main__':
    unittest.main()
