"""What the student module calls underneath (17.11.2026).

RealBackend  -- over the r2j drone.py module (on the drone; NOT run on the PC).
FakeBackend  -- over bbflight.fakedrone.FakeDrone (PC tests and the local demo):
                plays the fake trace back in real time (x `speedup`) and
                reports positions, so a page can watch a "flight".

A backend has no limits of its own: the Guard (guards.py) decides. The names
below are the only things the student layer uses.
"""
import math
import time


# --- Pilot wins (0.3.0, 30.11.2026) ------------------------------------------------------------------------
# An ARMED drone whose flight controller is not in OFFBOARD (and not in an AUTO.LAND this program asked for) is
# flown by the pilot's RC or by a PX4 failsafe. The broker then commands NOTHING: no landing, no leg. v5 called
# the landing in any case (Stop, a guard, the end of the program) and left the refusal to drone.py and
# simple_offboard; the record then said "the broker landed the drone" about a drone the pilot was flying.
# WHAT THIS DOES NOT CLOSE: PX4 tells its mode with the HEARTBEAT (1 per second; 4 with the hb4 package), and that
# is the only source here, in drone.py and in simple_offboard alike. A landing that goes out in the time between
# a takeover and the next HEARTBEAT is not known to be wrong by anybody on the companion computer, and PX4 obeys
# it (Gazebo 30.11, run q_s1 of the hb4 package). The test P7 shows exactly that edge on the fake drone.
MANUAL_MODES = ('MANUAL', 'ACRO', 'ALTCTL', 'POSCTL', 'STABILIZED', 'RATTITUDE')    # only an RC switch gives these
OUR_MODE = 'OFFBOARD'
OUR_LANDING = 'AUTO.LAND'
FCU_MAX_AGE_S = 3.0       # an older state says nothing (drone.py get_fcu_status: the same 3 s)


def who_flies(mode):
    """For the texts: a manual mode (or an RC takeover seen by drone.py pg1) is the pilot; an automatic one may be a
    failsafe of PX4 as well."""
    return 'the pilot' if mode in MANUAL_MODES or str(mode).startswith('RC') else 'the pilot or a failsafe'


def pilot_mode(b, fresh=False):
    """The mode of an ARMED drone that this program does not fly, or None. NEVER raises, sends nothing.
    fresh=False: what the last known state says, no waiting. No fresh state (b.fcu() is None) = not known = None.
    fresh=True (right before a landing of the broker): when the drone software has drone.py pg1's
    pilot_has_control(wait_fresh=True), ITS answer counts -- it waits for one new HEARTBEAT (closes the second
    after a takeover) and looks at the RC sticks too; its "no fresh state" or "link down" also means: send nothing.
    Without pg1 (drone.py 61e9bd87, the fake drone): as fresh=False."""
    if fresh:
        try:
            guard = getattr(b, 'pilot_guard', None)
            said = guard() if guard is not None else None
            # 0.3.1 (audit 15.12, B-04): an AUTO.LAND this process asked for (drone.land(), safe_land) is ours, not
            # the pilot's -- the cached state below decides with land_asked, as for fresh=False
            if said and not (said == OUR_LANDING and getattr(b, 'land_asked', False)):
                return said
        except BaseException:
            pass
    try:
        st = b.fcu()
        if st is not None:
            armed, mode, ours = st
            if armed and mode != OUR_MODE and not (mode == OUR_LANDING and ours):
                return str(mode) or '?'
    except BaseException:
        pass
    return None


def land_anyway(b, speed):
    """Land with whatever still works. NEVER raises (second review 23.11, N1 and N4): drone.py's
    safe_land prints before it lands (a print to a dead pipe raises) and calls sys.exit() when
    it cannot confirm the descent; neither may skip the plain AUTO.LAND fallback.
    0.3.0, pilot wins: when the last known state says the pilot (or a failsafe) flies the drone, NOTHING is sent
    and that mode is returned; else None."""
    try:
        armed = bool(b.armed())
    except BaseException:
        armed = True                      # unknown = land
    if not armed:
        return None
    mode = pilot_mode(b, fresh=True)      # 0.3.0 + drone.py pg1: one fresh HEARTBEAT before the landing
    if mode:
        return mode
    ok = False
    try:
        ok = bool(b.safe_land(None, None, speed))
    except BaseException:
        ok = False
    if not ok:
        mode = pilot_mode(b)              # drone.py gave the landing up: because the pilot took over during it?
        if mode:
            return mode
        try:
            b.land()
        except BaseException:
            pass
    return None


class RealBackend:
    """Thin adapter over drone.py (r2j). Positions in the map frame."""

    def __init__(self, drone_module):
        self.d = drone_module
        self._det = None
        self._det_seen = False     # 0.3.1: any answer of the detector came (accepted or not)
        self.init_error = ''       # 0.3.1 (audit B-18): why drone._init() or the subscription failed
        self.land_asked = False    # 0.3.0: this process asked for a landing -> an AUTO.LAND after that is ours
        try:                      # the detector's answer /aruco_detect/map_status (patched detector)
            import json as _json
            from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
            from std_msgs.msg import String
            self.d._init()
            qos = QoSProfile(reliability=QoSReliabilityPolicy.RELIABLE, history=QoSHistoryPolicy.KEEP_LAST,
                             depth=1, durability=QoSDurabilityPolicy.TRANSIENT_LOCAL)

            def _cb(msg):
                try:
                    st = _json.loads(msg.data)
                    self._det = st.get('sha') if st.get('accepted') else None
                except (ValueError, AttributeError):
                    self._det = None
                self._det_seen = True
            self._det_sub = self.d._node.create_subscription(String, '/aruco_detect/map_status', _cb, qos)
        except Exception as e:
            self._det_sub = None   # unknown -> detector_sha() None -> the preflight refuses
            self.init_error = ('%s: %s' % (type(e).__name__, e))[:200]

    def detector_sha(self):
        return self._det

    def wait_detector(self, timeout):
        """0.3.1 (audit 15.12, B-01): the latched answer on /aruco_detect/map_status does NOT come inside
        create_subscription -- DDS matches the new reader and delivers it later, in drone.py's spin thread. The
        preflight read it at once and refused every start ("another map"). Wait for the first answer, at most
        `timeout` s. Returns True when an answer came. Read only; never raises."""
        if self._det_sub is None:
            return False
        end = time.monotonic() + max(0.0, float(timeout))
        while not self._det_seen and time.monotonic() < end:
            time.sleep(0.05)
        return self._det_seen

    def voltage(self):
        """PX4 battery voltage (overstated, see guards.LIMITS); None if unknown."""
        try:
            v = float(self.d.get_telemetry(frame_id='map').voltage)
            return v if math.isfinite(v) and v > 0 else None
        except Exception:
            return None

    def request_stop(self):
        self.d.should_land = True  # drone.py: navigate_wait gives up, the next guard call lands

    def now(self):
        return time.monotonic()

    def stop_clock(self):
        """The clock of the `pos` records, read when a stop request comes (review 26.11, П4)."""
        return time.monotonic()

    def hold(self, seconds):
        # like the examples' hover_vw: the last setpoint holds, we only wait
        time.sleep(seconds)

    def takeoff(self, height, speed):
        return bool(self.d.takeoff(height=height, speed=speed))

    def fly_to(self, x, y, z, speed):
        # tolerance 0.12 / settle 0.05: the values of the C7 examples (F7, r2d)
        return bool(self.d.fly_to(x, y, z, speed=speed, tolerance=0.12, settle_speed=0.05))

    def safe_land(self, x, y, speed):
        self.land_asked = True
        return bool(self.d.safe_land(x=x, y=y, precision_speed=speed))

    def land(self):
        self.land_asked = True
        try:
            return bool(self.d.land().success)
        except Exception:
            return False

    def pilot_guard(self):
        """drone.py pg1 (30.11, chat jd2): pilot_has_control(wait_fresh=True) -> (block, why). Returns None when this
        drone.py has no such function (61e9bd87), '' when the Pi may command, else a short label for the texts:
        the mode ('POSCTL'), 'RC: <why>', or what is not known ('no fresh FCU state …', 'FCU link down')."""
        fn = getattr(self.d, 'pilot_has_control', None)
        if fn is None:
            return None
        block, why = fn(wait_fresh=True)
        if not block:
            return ''
        why = str(why or '?').strip()
        return (why[len('armed in '):] if why.startswith('armed in ') else why)[:40] or '?'

    def fcu(self):
        """(armed, mode, is an AUTO.LAND ours) of the last /mavros/state drone.py holds, or None when there is
        none, the link to the flight controller is down or the state is older than FCU_MAX_AGE_S. Only reads
        what drone.py has cached (its own subscription, its own thread): no service call, safe from any
        thread. The same facts drone.py's own "pilot wins" checks use (_fcu_mode_state, first source). (0.3.0)"""
        m, t = self.d._fcu_state_msg, self.d._fcu_state_time
        if m is None or t is None or not m.connected or not 0.0 <= time.monotonic() - t < FCU_MAX_AGE_S:
            return None
        ours = self.land_asked or bool(getattr(self.d, '_own_auto_land', False))
        return (bool(m.armed), str(m.mode), ours)

    def pos(self):
        return tuple(self.d.get_pos())

    def yaw(self):
        return float(self.d.get_telemetry(frame_id='map').yaw)

    def check_aruco(self, timeout, min_markers):
        return bool(self.d.check_aruco(timeout=timeout, min_markers=min_markers))

    def wait_stable(self, stable_secs, tolerance, timeout):
        return bool(self.d.wait_position_stable(stable_secs=stable_secs, tolerance=tolerance, timeout=timeout))

    def vision_age(self):
        return float(self.d.vision_pose_age())

    def markers(self):
        """(markers used in the last pose, age of that number in s)."""
        return int(self.d._aruco_markers_used), float(self.d._markers_used_age())

    def armed(self):
        return bool(self.d._fcu_is_armed())

    def should_land(self):
        return bool(self.d.should_land)

    def interrupt_handler(self):
        self.d.enable_safe_interrupt()      # Ctrl+C / SIGINT -> drone.should_land = True

    def check_flight_profile(self, name):
        return self.d.check_flight_profile(name)

    def light(self, name, *a, **kw):
        return getattr(self.d, name)(*a, **kw)

    def beep(self, count=1):
        return self.d.beep(count)

    def play_sound(self, name):
        return self.d.play_sound(name)


class FakeBackend:
    """Over FakeDrone, with the fake's own guards switched off (the Guard decides)."""

    WIDE = {'z_min': -10.0, 'z_max': 10.0, 'takeoff_min': 0.0, 'takeoff_max': 10.0, 'climb_speed_max': 10.0,
            'speed_max': 10.0, 'field_margin': 100.0, 'time_budget_s': 1e9, 'vision_timeout_s': 1e9,
            'hard_limit_s': 1e9}

    def __init__(self, mp, cam, speedup=5.0, report=None, **cfg):
        from bbflight.fakedrone import FakeDrone       # dev-only import (flight_module on sys.path)
        c = dict(self.WIDE)
        c.update(cfg)
        self.fd = FakeDrone(mp, cam, **c)
        from bbflight import bbmap as _bbmap
        self.fake_detector_sha = _bbmap.map_sha(mp)      # tests may change it
        self.fake_voltage = None
        self.speedup = float(speedup)
        self.report = report or (lambda *_: None)
        self._played = 0
        self._should_land = False
        self._cut = False
        # tests only: what the real drone.py does and a polite fake does not (second review 23.11)
        #   print        safe_land prints before it lands, like drone.py ("=== LANDING ===")
        #   exit         safe_land calls sys.exit(), like drone.py's _watch_descent
        #   slow_stable  wait_stable in flight sleeps to its deadline and ignores a stop, like drone.py's loop
        #   blind        takeoff and fly_to do NOT look at a stop before they start (NOT like drone.py: it is
        #                there to test the layers above without the help of this one; review 25.11, Н1)
        self.quirks = set()
        # 0.3.0, tests only: the flight controller's state as the drone software gets it -- with the HEARTBEAT,
        # once per second of FLIGHT time (ticks at hb_phase + k * hb_period) -- and a pilot who takes over.
        self.hb_period, self.hb_phase = 1.0, 0.0
        self.land_asked = False
        self.pilot_plan = None             # set_pilot()
        self.pilot_t = None                # the flight time of the takeover, once it has happened
        self._stop_at = None
        self._known_wall = None
        self._pilot_done = False           # the pilot takes over once per run
        self.play()

    # --- tests only: the pilot (0.3.0) ------------------------------------------------------------------------
    def set_pilot(self, spec):
        """spec: 'at=12.5;mode=POSCTL;hb=0.95;stop=0.3' (the quirk 'pilot:<spec>').
        at    flight time (s) of the takeover; it happens only while the drone is armed
        mode  what PX4 reports from then on (POSCTL, ALTCTL, STABILIZED, AUTO.LAND, ...); KILL = the kill switch:
              disarmed at once, the mode stays as it was
        hb    how long after the takeover the next HEARTBEAT comes, 0 < hb <= 1: until then nobody on the
              companion computer knows (the drone software, simple_offboard, this broker)
        stop  optional: a Stop (SIGINT to this process, as the mission server sends it) that many seconds of
              flight time after the takeover
        wall  instead of `at`: the takeover comes that many WALL seconds after the takeoff, whatever the program
              does -- also while it flies nothing (the fake's time stands still then); hb and stop are wall
              seconds in this case
        After the takeover the drone stays where it is, armed: the pilot holds it. The fake reports every command
        that reaches the flight controller as a record {'type': 'fake_fc', 'cmd', 't', 'pilot'}: pilot=true is a
        command sent while the pilot flew. A landing sent then is OBEYED, like PX4 does: the drone is taken from
        the pilot and lands."""
        plan = {'mode': 'POSCTL', 'hb': 1.0, 'stop': None, 'at': float('inf'), 'wall': None}
        for part in str(spec).split(';'):
            k, _, v = part.partition('=')
            plan[k.strip()] = v.strip() if k.strip() == 'mode' else float(v)
        self.pilot_plan = plan
        self._known_wall = None
        if math.isfinite(plan['at']):
            self.hb_phase = (plan['at'] + plan['hb']) % self.hb_period

    def _pilot_by_the_clock(self):
        import os
        import signal
        import threading
        plan = self.pilot_plan
        if self._pilot_done or not self.fd.armed:
            return
        self._pilot_done = True
        self.pilot_t = self._shown()
        self._known_wall = time.monotonic() + plan['hb']
        self.report({'type': 'fake_fc', 'cmd': 'PILOT ' + plan['mode'], 't': round(self.pilot_t, 2), 'pilot': True})
        if plan['stop'] is not None:
            t = threading.Timer(plan['stop'], lambda: os.kill(os.getpid(), signal.SIGINT))
            t.daemon = True
            t.start()

    def _shown(self):
        tr = self.fd.trace
        return tr[self._played - 1][0] if 0 < self._played <= len(tr) else self.fd.t

    def _tick_before(self, t):
        return self.hb_phase + math.floor((t - self.hb_phase) / self.hb_period + 1e-9) * self.hb_period

    def fcu(self):
        """Like RealBackend.fcu(): what the last HEARTBEAT said."""
        tick = self._tick_before(self._shown())
        # a HEARTBEAT at the very instant of the takeover still carries the old mode
        theirs = self.pilot_t is not None and self.pilot_plan['mode'] != 'KILL' and (
            self.pilot_t < tick - 1e-9 or (self._known_wall is not None and time.monotonic() >= self._known_wall))
        mode = self.pilot_plan['mode'] if theirs else ('AUTO.LAND' if self.land_asked else 'OFFBOARD')
        return (bool(self.fd.armed), mode, self.land_asked)

    def _idle(self, seconds, a_stop_ends_it=True):
        """The drone stays where it is for that long -- or until a Stop comes: drone.py's waits of a flight give
        up at once then (`while ... and not should_land`); its watch of a landing does not (a_stop_ends_it=False).
        A point every 0.05 s, so a planned Stop comes on time."""
        t_end = self.fd.t + max(seconds, 0.0)
        while self.fd.t < t_end - 1e-9 and not (a_stop_ends_it and self._should_land):
            try:
                self.fd._wait(min(0.05, t_end - self.fd.t))
                self.fd._sample(force=True)
            except BaseException:
                break
            self.play(stop_before=True)        # shown whole: the Stop is looked at by this loop, not by a cut

    def _known(self):
        """Does the drone software know by now that the pilot flies? (a HEARTBEAT came after the takeover)"""
        return self.pilot_t is not None and self.fcu()[1] == self.pilot_plan['mode']

    def _fc(self, cmd):
        """A command that reaches the flight controller. -> True when the pilot was flying at that moment."""
        theirs = self.pilot_t is not None and self.pilot_plan['mode'] != 'KILL'
        if self.pilot_plan:
            self.report({'type': 'fake_fc', 'cmd': cmd, 't': round(self._shown(), 2), 'pilot': theirs})
        return theirs

    def _took_over(self, before, landing=False):
        """After a command: did the pilot take over inside it? Then, like drone.py, the command gives up when
        the next HEARTBEAT tells it (a kill: at once) -- a flight command earlier, when a Stop comes."""
        if self.pilot_t is None or before is not None:
            return False
        if self.pilot_plan['mode'] != 'KILL':
            self._idle(self._tick_before(self.pilot_t) + self.hb_period + 0.011 - self.fd.t, a_stop_ends_it=not landing)
        return True

    def detector_sha(self):
        return self.fake_detector_sha

    def voltage(self):
        return self.fake_voltage           # None: the fake drone has no battery (tests may set a number)

    def request_stop(self):
        self._should_land = True

    def play(self, stop_before=None):
        """Report the new trace points, sleeping (dt / speedup) between them. On a stop
        request the rest of the leg is cut: the fake drone stays where it was shown.
        stop_before: was the stop there BEFORE this trace was made (_do says it)."""
        tr = self.fd.trace
        # 18.11: a trace made AFTER the stop (the landing) is shown whole. Review 25.11, Н1: "after" is asked
        # before the trace is made -- a stop that came while it was being made cuts it like any other leg
        stop_at_entry = self._should_land if stop_before is None else stop_before
        while self._played < len(tr):
            if self._should_land and not stop_at_entry and not self._cut and self._played:
                self._cut = True                       # cut only the leg that was flying when the stop arrived
                last = tr[self._played - 1]
                self.fd.t, self.fd.x, self.fd.y, self.fd.z = last[0], last[1], last[2], last[3]
                self.fd.armed = bool(last[5])          # a stop during a landing leg: the drone is still in the air
                del tr[self._played:]
                break
            p = tr[self._played]
            plan = self.pilot_plan
            if plan and not self._pilot_done and self._played and p[0] >= plan['at'] and tr[self._played - 1][5]:
                # tests only (0.3.0): the pilot takes over HERE. The rest of what was being flown is not flown:
                # the drone stays at the last point shown, armed, in the pilot's hands (KILL: motors off, disarmed)
                last = tr[self._played - 1]
                self._pilot_done = True
                self.pilot_t = max(plan['at'], last[0])
                self.fd.t, self.fd.x, self.fd.y, self.fd.z = self.pilot_t, last[1], last[2], last[3]
                self.fd.armed = plan['mode'] != 'KILL'
                del tr[self._played:]
                self.fd._sample(force=True)
                if plan['stop'] is not None:
                    self._stop_at = self.pilot_t + plan['stop']
                self.report({'type': 'fake_fc', 'cmd': 'PILOT ' + plan['mode'], 't': round(self.pilot_t, 2), 'pilot': True})
                continue
            if self._played and self.speedup > 0:
                dt = (p[0] - tr[self._played - 1][0]) / self.speedup
                if dt > 0:
                    time.sleep(min(dt, 1.0))
            self.report({'type': 'pos', 't': p[0], 'x': p[1], 'y': p[2], 'z': p[3], 'markers': p[4], 'armed': p[5]})
            self._played += 1
            if self._stop_at is not None and p[0] >= self._stop_at - 1e-9:
                self._stop_at = None
                import os
                import signal
                os.kill(os.getpid(), signal.SIGINT)    # what the mission server sends for a Stop

    def _do(self, fn, *a, stop_before=None):
        """stop_before: what the caller saw when IT looked at the stop (takeoff, fly_to); else looked at here."""
        if stop_before is None:
            stop_before = self._should_land
        before = self.pilot_t
        try:
            res = fn(*a)
        finally:
            self.play(stop_before)
        return False if self._took_over(before, landing=fn in (self.fd.safe_land, self.fd.land)) else res

    def _start_leg(self, fn, *a):
        """Like drone.py (review 25.11, Н1): navigate_wait looks at should_land before it calls navigate
        (r2j drone.py: `if should_land: ... return False`), and for a takeoff once more right before the arming
        request (_call_auto_arm). So a takeoff or a flight asked for after the stop does not start: no arming, no leg.
        NOT like drone.py in one thing (Gazebo 26.11, the real drone.py): for a flight leg that look is its only
        one, and a stop in the 52 lines after it still sends the leg (fly_to() then returns False at once and the
        layer above lands). This fake never sends such a leg: it cuts it at its first point.
        Review 26.11, П3: the stop is looked at ONCE. Before, it was read here and read again in _do: a stop
        between the two readings was taken for "was there before the leg", and the whole leg was shown."""
        stop = self._should_land
        if stop and 'blind' not in self.quirks:
            return False
        if self._known():
            return False                   # like drone.py: "pilot/failsafe has control", nothing is sent
        if self._fc('leg'):                # sent in the second nobody knew: PX4 does not fly it, drone.py gives up
            self._idle(self._tick_before(self.pilot_t) + self.hb_period + 0.011 - self.fd.t)
            return False
        return self._do(fn, *a, stop_before=stop)

    def now(self):
        return self.fd.t

    def stop_clock(self):
        """The time of the last point SHOWN: now() runs ahead (a leg is made in no time and shown after)."""
        tr = self.fd.trace
        return tr[self._played - 1][0] if 0 < self._played <= len(tr) else self.fd.t

    def hold(self, seconds):
        self._do(self.fd._wait, seconds)

    def takeoff(self, height, speed):
        ok = self._start_leg(self.fd.takeoff, height, speed)
        if ok and self.pilot_plan and self.pilot_plan['wall'] is not None:
            import threading
            t = threading.Timer(self.pilot_plan['wall'], self._pilot_by_the_clock)
            t.daemon = True
            t.start()
        return ok

    def fly_to(self, x, y, z, speed):
        return self._start_leg(self.fd.fly_to, x, y, z, speed)

    def safe_land(self, x, y, speed):
        if 'print' in self.quirks:
            print('=== LANDING ===', flush=True)
        if 'exit' in self.quirks:
            raise SystemExit(3)
        if not self._land_goes_out('safe_land'):
            return False
        return self._do(self.fd.safe_land, x, y, speed)

    def land(self):
        if not self._land_goes_out('land'):
            return False
        return self._do(self.fd.land)

    def _land_goes_out(self, cmd):
        """0.3.0. The pilot flies and the drone software knows it: refused, nothing sent (drone.py, simple_offboard).
        The pilot flies and nobody knows yet: the landing goes out and PX4 OBEYS -- the pilot has lost the drone."""
        if not self.fd.armed:
            return True
        if self._known():
            return False
        if self._fc(cmd):
            self.pilot_t = None            # taken from the pilot: from here on it is a landing like any other
            self._stop_at = None
        self.land_asked = True
        return True

    def pos(self):
        return self.fd.get_pos()

    def yaw(self):
        return self.fd.yaw

    def check_aruco(self, timeout, min_markers):
        return self._do(self.fd.check_aruco, timeout, min_markers)

    def wait_stable(self, stable_secs, tolerance, timeout):
        if 'slow_stable' in self.quirks and self.fd.armed:
            time.sleep(timeout)
            return False
        return self._do(self.fd.wait_position_stable, stable_secs, tolerance, timeout)

    def vision_age(self):
        return float(self.fd.vision_pose_age())

    def markers(self):
        return int(round(self.fd.count())), 0.05

    def armed(self):
        return bool(self.fd.armed)

    def should_land(self):
        return self._should_land

    def interrupt_handler(self):
        import signal

        def _h(sig, frame):
            self._should_land = True
        signal.signal(signal.SIGINT, _h)

    def check_flight_profile(self, name):
        return (1, 1, [])

    def light(self, name, *a, **kw):
        return None

    def beep(self, count=1):
        return None

    def play_sound(self, name):
        return None


def finite_pos(p):
    return p is not None and len(p) >= 3 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in p[:3])
