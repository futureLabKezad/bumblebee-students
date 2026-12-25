#!/usr/bin/env python3
"""test_pilot_guard.py (30.11.2026, Claude, chat jd2) - tests of the pilot guard of drone.py pg1 (owner 30.11: «"Стоп" не должен командовать,
если управление у пилота»). Uses the harness of test_drone_flight_guards.py (FakeFCU, FakeTime: virtual clock, no ROS graph).
The hazard is modelled exactly as in Gazebo q_s1: PX4 is already in POSCTL (the pilot took over), but MAVROS has not reported it yet
(no /mavros/state until the next HEARTBEAT). CONTROL tests run the same on the original drone.py 61e9bd87 (BASE_DRONE_PY): it DOES
send /land or DO_SET_MODE there -- so the tests see the hazard, and pg1 must not.
Run: python3 -B test_pilot_guard.py   (BASE_DRONE_PY env: path of drone.py 61e9bd87; default the image fl3f)"""
import importlib.util
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_drone_flight_guards as H  # noqa: E402

BASE = os.environ.get('BASE_DRONE_PY', '/work/floor_hold_v3_20261125/image_r2jv11m3fl3f/src/bumblebee/examples/drone.py')


class Base(H.GuardTestBase):
    drone_path = None

    def make(self, **kw):
        if self.drone_path:
            old = H.DRONE_PY
            H.DRONE_PY = self.drone_path
            try:
                return super().make(**kw)
            finally:
                H.DRONE_PY = old
        return super().make(**kw)

    def takeover_unreported(self, mode='POSCTL', report_after=0.25):
        """PX4 switched to `mode` now; MAVROS reports it `report_after` s later (one HEARTBEAT period at 4 Hz)."""
        self.fcu.publishing = False
        self.fcu.mode = mode
        self.fcu.at(report_after, lambda f: setattr(f, 'publishing', True))

    def rc(self, **ch):
        c = [1499, 1500, 1499, 1497, 1000, 1000, 1500, 1000]
        for k, v in ch.items():
            c[int(k[2:]) - 1] = v
        self.d._on_rc_in(types.SimpleNamespace(channels=c))


class PilotGuard(Base):

    def test_land_after_unreported_takeover_is_not_commanded(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.takeover_unreported('POSCTL', 0.25)
        res = self.run_quiet(d.land)
        self.assertFalse(res.success)
        self.assertIn('has control', res.message)
        self.assertEqual(self.calls('land'), [])
        self.assertEqual(fcu.mode, 'POSCTL')
        self.assertIn('pilot guard', self.text())

    def test_land_waits_at_most_one_report_period(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.takeover_unreported('STABILIZED', 0.25)
        t0 = self.clock.now
        self.run_quiet(d.land)
        self.assertLess(self.clock.now - t0, 0.3)

    def test_set_mode_after_unreported_takeover_is_not_sent(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.takeover_unreported('POSCTL', 0.25)
        res = self.run_quiet(d.set_mode, 'AUTO.LAND')
        self.assertFalse(res.mode_sent)
        self.assertEqual(self.calls('set_mode'), [])
        self.assertEqual(fcu.mode, 'POSCTL')

    def test_guard_landing_after_unreported_takeover_sends_nothing(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.takeover_unreported('POSCTL', 0.25)
        self.run_quiet(d._land_if_offboard)
        self.assertEqual(self.calls('land') + self.calls('set_mode'), [])
        self.assertEqual(fcu.mode, 'POSCTL')

    def test_safe_land_after_unreported_takeover_sends_no_mode_command(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        d.should_land = True   # the Stop (bb_mission request_stop / Ctrl+C)
        self.takeover_unreported('POSCTL', 0.25)
        self.run_quiet(d.safe_land, 0.0, 0.0)
        self.assertEqual(self.calls('land') + self.calls('set_mode'), [])
        self.assertEqual(fcu.mode, 'POSCTL')

    def test_no_fresh_state_nothing_commanded(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        fcu.publishing = False
        t0 = self.clock.now
        res = self.run_quiet(d.land)
        self.assertFalse(res.success)
        self.assertIn('no fresh FCU state', res.message)
        self.assertEqual(self.calls('land'), [])
        self.assertAlmostEqual(self.clock.now - t0, d.PILOT_GUARD_WAIT_S, delta=0.05)

    def test_own_flight_still_lands(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        res = self.run_quiet(d.land)
        self.assertTrue(res.success, res.message)
        self.assertEqual(len(self.calls('land')), 1)
        self.assertEqual(fcu.mode, 'AUTO.LAND')

    def test_own_auto_land_is_not_the_pilot(self):
        d, fcu = self.make(armed=True, mode='AUTO.LAND', z=1.0)
        d._own_auto_land = True
        self.assertEqual(self.run_quiet(d.pilot_has_control), (False, ''))

    def test_disarmed_is_not_blocked(self):
        d, fcu = self.make(armed=False, mode='POSCTL', z=0.0)
        self.rc(ch1=1900)
        self.assertEqual(self.run_quiet(d.pilot_has_control), (False, ''))

    def test_rc_newer_than_state(self):
        for name, ch, block in (('roll +60 %', dict(ch1=1800), True), ('pitch -50 %', dict(ch2=1250), True), ('yaw +40 %', dict(ch4=1700), True),
                                ('roll +10 %', dict(ch1=1550), False), ('throttle -40 %', dict(ch3=1200), True), ('throttle +6 %', dict(ch3=1530), False),
                                ('CH6 Position', dict(ch6=1999), True), ('CH6 Stabilized slot 2', dict(ch6=1250), True), ('CH8 kill', dict(ch8=1999), True)):
            with self.subTest(name):
                d, fcu = self.make(armed=False, mode='OFFBOARD', z=0.0)
                fcu.publishing = False
                self.rc()                       # sticks centred, switch 1000, throttle 1499: the arming reference
                fcu.armed = True
                fcu.publish_state()             # the arming edge
                self.clock.now += 0.01
                self.rc(**ch)                   # RC newer than the state
                got, why = self.run_quiet(d.pilot_has_control, wait_fresh=False)
                self.assertEqual(got, block, '%s: why=%r' % (name, why))
                self.assertEqual(bool(why), block, why)

    def test_rc_older_than_state_is_ignored(self):
        d, fcu = self.make(armed=False, mode='OFFBOARD', z=0.0)
        fcu.publishing = False
        self.rc()
        fcu.armed = True
        fcu.publish_state()
        self.clock.now += 0.01
        self.rc(ch1=1800)
        self.clock.now += 0.01
        fcu.publish_state()                     # a state AFTER the stick, still OFFBOARD: PX4 saw it and kept OFFBOARD
        self.assertEqual(self.run_quiet(d.pilot_has_control, wait_fresh=False), (False, ''))


def rc_channels_mavlink(ch, sysid=1, compid=1, framing=1, msgid=65):
    """a mavros_msgs/Mavlink like MAVROS puts RC_CHANNELS into /uas1/mavlink_source (payload64 words, MAVLink 2 truncation)"""
    import struct
    c = list(ch) + [0] * (18 - len(ch))
    raw = struct.pack('<I18HBB', 123456, *c, len(ch), 255).rstrip(b'\0')
    pad = raw + bytes((-len(raw)) % 8)
    words = list(struct.unpack('<%dQ' % (len(pad) // 8), pad))
    return types.SimpleNamespace(msgid=msgid, framing_status=framing, sysid=sysid, compid=compid, len=len(raw), payload64=words)


class PilotGuardMavlinkSource(Base):
    """pg1c: e6b1 has no /mavros/rc/in; RC_CHANNELS come in /uas1/mavlink_source (27.11)."""

    def arm_with_rc(self, d, fcu, base):
        fcu.publishing = False
        d._on_mavlink_source(rc_channels_mavlink(base))
        fcu.armed = True
        fcu.publish_state()
        self.clock.now += 0.01

    def test_rc_from_mavlink_source_blocks(self):
        d, fcu = self.make(armed=False, mode='OFFBOARD', z=0.0)
        base = [1499, 1500, 1499, 1497, 1000, 1000, 1500, 1000] + [1500] * 8
        self.arm_with_rc(d, fcu, base)
        sw = list(base)
        sw[5] = 1999
        d._on_mavlink_source(rc_channels_mavlink(sw))
        block, why = self.run_quiet(d.pilot_has_control, wait_fresh=False)
        self.assertTrue(block, why)
        self.assertIn('mode switch CH6', why)

    def test_foreign_sysid_and_bad_framing_ignored(self):
        d, fcu = self.make(armed=False, mode='OFFBOARD', z=0.0)
        base = [1499, 1500, 1499, 1497, 1000, 1000, 1500, 1000] + [1500] * 8
        self.arm_with_rc(d, fcu, base)
        stick = list(base)
        stick[0] = 1900
        d._on_mavlink_source(rc_channels_mavlink(stick, sysid=255))
        d._on_mavlink_source(rc_channels_mavlink(stick, framing=2))
        d._on_mavlink_source(rc_channels_mavlink(stick, msgid=35))
        block, why = self.run_quiet(d.pilot_has_control, wait_fresh=False)
        self.assertFalse(block, why)

    def test_no_rc_is_said_explicitly(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        block, why = self.run_quiet(d.pilot_has_control)
        self.assertFalse(block)
        self.assertIn('no fresh RC_CHANNELS', why)
        res = self.run_quiet(d.land)
        self.assertTrue(res.success)
        self.assertIn('decided by the fresh FCU state only', self.text())

    def test_stale_rc_is_said_explicitly(self):
        d, fcu = self.make(armed=False, mode='OFFBOARD', z=0.0)
        self.arm_with_rc(d, fcu, [1499, 1500, 1499, 1497, 1000, 1000, 1500, 1000])
        fcu.publishing = True
        self.clock.now += 1.0
        block, why = self.run_quiet(d.pilot_has_control)
        self.assertFalse(block)
        self.assertIn('no fresh RC_CHANNELS (age', why)


class PilotGuardReviewGaps(Base):
    """pg1e: gaps the independent review 30.11 found by spoiling a copy (the tests did not notice)."""

    def test_own_landing_at_1hz_with_one_lost_heartbeat(self):
        # 1 Hz and one HEARTBEAT lost: the next State comes 2 s after the call -- the Pi's own landing must still go
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        fcu.publishing = False
        fcu.at(2.0, lambda f: setattr(f, 'publishing', True))
        res = self.run_quiet(d.land)
        self.assertTrue(res.success, res.message)
        self.assertEqual(len(self.calls('land')), 1)

    def test_takeover_reported_after_one_second_is_still_seen(self):
        # 1 Hz: the takeover is reported 1.0 s later; a guard that waits less (e.g. 0.2 s) would not see it
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.takeover_unreported('POSCTL', 1.0)
        res = self.run_quiet(d.land)
        self.assertFalse(res.success)
        self.assertEqual(self.calls('land'), [])

    def test_ground_hold_land_after_unreported_takeover_sends_nothing(self):
        # the guard path inside the takeoff's ground hold (/land that disarms on the ground)
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=0.0)
        d._in_takeoff_hold = lambda: True
        self.takeover_unreported('POSCTL', 0.25)
        self.run_quiet(d._land_if_offboard)
        self.assertEqual(self.calls('land') + self.calls('set_mode') + self.calls('arming'), [])


class PilotGuardTransmitterOff(Base):
    """pg1d: e6b1 30.11 10:3x - transmitter off: RC_CHANNELS still come (9.6 Hz), chancount 16, rssi 255, ch1-8 = 0.
    Zeros are NOT a stick/throttle/switch deflection: the Pi's Stop must still land; it is said explicitly."""
    ZEROS = [0] * 16

    def test_zeros_from_the_start_stop_still_lands(self):
        d, fcu = self.make(armed=False, mode='OFFBOARD', z=0.0)
        fcu.publishing = False
        d._on_mavlink_source(rc_channels_mavlink(self.ZEROS))
        fcu.armed = True
        fcu.publish_state()                       # arming edge with zeros as the reference
        fcu.publishing = True
        d._on_mavlink_source(rc_channels_mavlink(self.ZEROS))
        block, why = self.run_quiet(d.pilot_has_control)
        self.assertFalse(block, why)
        self.assertIn('no valid channels', why)
        res = self.run_quiet(d.land)
        self.assertTrue(res.success, res.message)
        self.assertEqual(len(self.calls('land')), 1)
        self.assertIn('transmitter off?', self.text())

    def test_transmitter_switched_off_in_flight_is_not_the_pilot(self):
        d, fcu = self.make(armed=False, mode='OFFBOARD', z=0.0)
        fcu.publishing = False
        d._on_mavlink_source(rc_channels_mavlink([1499, 1500, 1499, 1497, 1000, 1000, 1500, 1000] + [1500] * 8))
        fcu.armed = True
        fcu.publish_state()
        fcu.publishing = True
        self.clock.now += 0.01
        d._on_mavlink_source(rc_channels_mavlink(self.ZEROS))   # newer than the state, all zero
        block, why = self.run_quiet(d.pilot_has_control, wait_fresh=False)
        self.assertFalse(block, why)
        self.assertIn('no valid channels', why)

    def test_out_of_range_values_are_not_a_deflection(self):
        d, fcu = self.make(armed=False, mode='OFFBOARD', z=0.0)
        fcu.publishing = False
        d._on_mavlink_source(rc_channels_mavlink([1499, 1500, 1499, 1497, 1000, 1000, 1500, 1000]))
        fcu.armed = True
        fcu.publish_state()
        self.clock.now += 0.01
        d._on_mavlink_source(rc_channels_mavlink([65535, 700, 3000, 0, 1000, 1000, 1500, 1000]))
        block, why = self.run_quiet(d.pilot_has_control, wait_fresh=False)
        self.assertFalse(block, why)


class Control61e9bd87(Base):
    """The same hazard on the original drone.py: it DOES command -- so the tests above can see the hazard."""
    drone_path = BASE

    def test_base_lands_after_unreported_takeover(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.takeover_unreported('POSCTL', 0.25)
        self.run_quiet(d.land)
        self.assertEqual(len(self.calls('land')), 1)

    def test_base_set_mode_after_unreported_takeover(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.takeover_unreported('POSCTL', 0.25)
        self.run_quiet(d.set_mode, 'AUTO.LAND')
        self.assertEqual(len(self.calls('set_mode')), 1)


if __name__ == '__main__':
    unittest.main(verbosity=1)
