"""The `drone` module a student program gets on the drone (layer 3), 17.11.2026.

Only the STUDENT_API names exist in it (review 17.11, item 4): no set_param,
arming, set_mode, navigate, servo, private names. Every flight command goes
through the Guard; landing is never refused; after a guard landing every flight
command stops the program (ProgramStopped is a BaseException).

Same behaviour as the simulation (bbflight.fakedrone): fly_to(z=None) keeps the
height, default speed 0.10 m/s, durations must be finite and 0..1800 s.
"""
import math
import sys
import time
import types

from . import bbmap
from .backends import land_anyway, pilot_mode, who_flies
from .codecheck import STUDENT_API
from .guards import Guard, ProgramStopped, Refused

LIGHTS = ('led_solid', 'led_blink', 'led_off', 'led_rainbow', 'led_breathe')
PROGRAM_FILE = '<program>'


def _student_line():
    f = sys._getframe(1)
    while f is not None:
        if f.f_code.co_filename == PROGRAM_FILE:
            return f.f_lineno
        f = f.f_back
    return 0


class StudentDrone:
    def __init__(self, backend, mp, out=None, limits=None):
        self.b = backend
        self.mp = mp
        self.ids = {m['id']: m for m in mp['markers']}
        self.sha = bbmap.map_sha(mp)
        self.guard = Guard(bbmap.bounds(mp, 0.0), limits)
        self.out = out or (lambda msg: None)
        self.cruise_z = None
        self.should_land_flag = False
        # review 25.11, Н1: the ORDER MARK of a run. Whoever comes first writes its name under 'first', in one
        # step (dict.setdefault): the takeoff command, at the instant it decides to arm ('arming'), or the stop
        # request ('stop', see broker.request_stop). A stop that was first means: no arming at all.
        self.order = {}
        # 0.3.0, pilot wins: the mode PX4 reported when this run first saw that the pilot's RC (or a failsafe)
        # flies the armed drone. From then on the program is over and NOTHING is commanded (pilot_took).
        self.pilot = None
        self.wall0, self.now0 = time.time(), backend.now()

    # --- reporting ---------------------------------------------------------
    def event(self, level, text):
        # in-process: the frame walk; via the broker: the line the student's stub sent
        line = _student_line() or getattr(self, 'cur_line', 0)
        text = str(text)
        if len(text) > 300:                   # review 23.11, M1: a program chooses what gets echoed here
            text = text[:300] + '…'
        self.out({'type': 'event', 't': round(self.b.now(), 2), 'level': level, 'text': text, 'line': line})

    def say(self, text):
        self.out({'type': 'log', 't': round(self.b.now(), 2), 'text': str(text)[:500]})

    # --- pilot wins (0.3.0) ---------------------------------------------------------
    def pilot_took(self, mode, why=''):
        """The pilot's RC or a PX4 failsafe flies the armed drone (backends.pilot_mode said so). Written down
        once; the program is over; nothing is commanded -- no landing, no leg. `why`: what this program was about
        to do (a Stop, a guard, its end). The record carries `pilot`: the mission server and the app read it."""
        self.guard.stopped = True
        if self.pilot is not None:
            return
        self.pilot = str(mode)
        text = pilot_text(mode) + ': the program is stopped and the drone is NOT commanded — no landing by the program'
        if why:
            text += ' (%s)' % str(why)[:120]
        self.out({'type': 'event', 't': round(self.b.now(), 2), 'level': 'warn', 'text': text,
                  'line': getattr(self, 'cur_line', 0), 'pilot': self.pilot})

    def _pilot_check(self, why=''):
        """The pilot flies (the last known state says so): the program is over, here and now."""
        mode = pilot_mode(self.b)
        if mode:
            self.pilot_took(mode, why)
            raise ProgramStopped(pilot_text(mode))

    # --- common guard checks ----------------------------------------------------
    def _after(self):
        """After/inside every command: the pilot, stop request, time budget."""
        self._pilot_check()                   # 0.3.0: first of all -- the pilot flies: nothing below may land
        self._stop_check()
        if self.guard.over_budget(self.b.now()):
            self.event('error', 'flight time over the budget of %.0f s; the time guard lands the drone' % self.guard.lim['time_budget_s'])
            self._guard_land('time guard')

    def _stop_check(self):
        """A stop request that is here: land where the drone is, the program is over."""
        if self.b.should_land() or self.should_land_flag:
            self.event('warn', 'stopped by STOP — landing where it is')
            self._guard_land('STOP: landing where it is')

    def _guard_land(self, why='guard'):
        self.guard.stopped = True
        try:
            mode = land_anyway(self.b, self.guard.lim['speed_max'])
            if mode:                          # 0.3.0: nothing was sent, or the pilot took over during the landing
                self.pilot_took(mode, why)
        finally:
            raise ProgramStopped(why)

    def _refused(self, e):
        self.event('error', 'guard: %s; command refused' % e)
        return False

    def vision_lost(self):
        """Vision silent longer than the limit while armed: the age itself, no counter that
        a short wait could reset (independent review #2, item 3)."""
        return self.b.armed() and self.b.vision_age() > self.guard.lim['vision_timeout_s']

    def _wait(self, seconds, watch_vision=True):
        """Wait in small steps, watching the stop request, the budget and the vision."""
        t_end = self.b.now() + seconds
        while self.b.now() < t_end - 1e-9:
            step = min(0.2, t_end - self.b.now())
            self.b.hold(step)
            self._after()
            if watch_vision and self.vision_lost():
                self.event('error', 'no marker in view for %.0f s; the vision guard lands the drone' % self.guard.lim['vision_timeout_s'])
                self._guard_land('vision guard')

    def _check_flying(self):
        """After the takeoff of this run, a landed drone means the run is over -- whoever
        landed it (pilot, drone.py, a failsafe): no second flight (review #2, item 4)."""
        self.guard.check_running()
        if self.guard.t_takeoff is not None and not self.b.armed():
            self.guard.stopped = True
            if not getattr(self.b, 'land_asked', True):
                # 0.3.0: nobody here asked for a landing, and the drone is disarmed: say so (the kill switch
                # of the RC does not change the mode -- this line is all this program can know about it)
                self.event('warn', 'the drone is disarmed although this program did not land it (the pilot, '
                                   'the kill switch or the flight controller) — the mission is over')
            raise ProgramStopped('the drone has already landed — the mission is over')

    # --- map ------------------------------------------------------------------------
    def active_map_name(self):
        return self.mp.get('name', '')

    def require_map(self, name_or_sha):
        s = str(name_or_sha).strip()
        name = self.mp.get('name', '')
        by_name = bool(s) and bool(name) and s == name
        by_sha = len(s) >= 8 and all(c in '0123456789abcdef' for c in s.lower()) and self.sha.startswith(s.lower())
        if by_name or by_sha:
            self.say('map “%s” accepted (%d markers, sha %s)' % (name, len(self.ids), self.sha[:12]))
            return True
        self.event('error', 'the program expects map “%s” but the drone has “%s” (sha %s)' % (s, name, self.sha[:12]))
        raise RuntimeError('require_map: the drone has another map')

    def marker_xy(self, marker_id):
        try:
            m = self.ids.get(int(marker_id))
        except (TypeError, ValueError):
            m = None
        if m is None:
            self.event('error', 'marker %s is not in the map' % (marker_id,))
            raise RuntimeError('marker_xy: marker %s is not in the map' % (marker_id,))
        return (m['x'], m['y'])

    def markers_in_view(self):
        n, age = self.b.markers()
        return n if age <= 1.0 else 0

    def vision_pose_age(self):
        return self.b.vision_age()

    def check_aruco(self, timeout=10, min_markers=1):
        try:
            timeout = self.guard.duration(timeout, 'check_aruco timeout')
        except Refused as e:
            raise ValueError(str(e))
        if timeout > 15.0:        # a long wait would block Stop and the budget (review #2)
            raise ValueError('check_aruco timeout: at most 15 s')
        if self.b.armed():
            # second review 23.11, N2: drone.py's check_aruco / wait_position_stable sleep to their
            # deadline and never look at a stop. In flight they are done here, in 0.2 s steps
            # that watch STOP, the time and the vision like every other wait.
            ok = self._poll(timeout, lambda: self.markers_in_view() >= int(min_markers))
        else:
            ok = self.b.check_aruco(timeout, int(min_markers))
        if not ok:
            self.event('error', 'at the start the camera does not see %s marker(s); check how the drone stands' % min_markers)
        return ok

    def wait_position_stable(self, stable_secs=3.0, tolerance=0.15, timeout=30.0, **_kw):
        try:
            stable_secs = self.guard.duration(stable_secs, 'stable_secs')
            timeout = self.guard.duration(timeout, 'timeout')
        except Refused as e:
            raise ValueError(str(e))
        if timeout > 30.0 or stable_secs > 30.0:
            raise ValueError('wait_position_stable: at most 30 s')
        tol = finite_or(tolerance, 0.15)
        if not self.b.armed():
            return self.b.wait_stable(stable_secs, tol, timeout)
        ref = {'p': None, 'since': self.b.now()}

        def stable():
            p = self.b.pos()
            if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in p[:3]):
                ref['p'] = None
                return False
            if ref['p'] is None or math.dist(p[:3], ref['p']) > tol:
                ref['p'], ref['since'] = tuple(p[:3]), self.b.now()
                return False
            return self.b.now() - ref['since'] >= stable_secs
        return self._poll(timeout, stable)

    def _poll(self, timeout, cond):
        """True as soon as cond() holds, False at the deadline; waits with _wait (stop, time, vision)."""
        t_end = self.b.now() + timeout
        while True:
            if cond():
                return True
            if self.b.now() >= t_end - 1e-9:
                return False
            self._wait(min(0.2, max(t_end - self.b.now(), 0.01)))

    # --- flight -----------------------------------------------------------------------
    def takeoff(self, height=1.0, speed=0.4, vision_timeout=25.0):
        try:
            h, v = self.guard.takeoff(height, speed)
        except Refused as e:
            return self._refused(e)
        if self.guard.t_takeoff is not None:
            return self._refused('only one takeoff per mission')
        if self.b.armed():
            self.say('takeoff refused: already armed')
            return False
        p = self.b.pos()
        if not (len(p) >= 3 and all(math.isfinite(c) for c in p[:3])):
            return self._refused('no vision position on the ground')
        if self.markers_in_view() < 1:
            return self._refused('no marker in view on the ground')
        # review 25.11, Н1: the stop is looked at after the questions to the drone, not only at the start of the
        # command (the checks above ask the drone and take time). A stop that is already here: no arming.
        # review 26.11, П2: this is the LAST look of this layer. On the drone b.takeoff() is drone.py's takeoff():
        # it may take seconds before it asks for the arming, and a stop in those seconds is seen by drone.py only
        # (navigate_wait and _call_auto_arm look at should_land). Gazebo 26.11, the real drone.py: a stop at any of
        # its 109 lines before the arming request -- no arming; a stop after the request is answered -- armed, and
        # drone.py does not land by itself: _after() below does.
        if self.order.setdefault('first', 'arming') != 'arming' or self.b.should_land() or self.should_land_flag:
            self.event('warn', 'stopped by STOP before arming — no takeoff')
            self.guard.stopped = True
            raise ProgramStopped('STOP: no takeoff')
        self.guard.floor_z = p[2]
        self.guard.t_takeoff = self.b.now()
        self.cruise_z = p[2] + h
        self.event('info', 'arming and takeoff to %.2f m' % h)
        ok = self.b.takeoff(h, v)
        self._after()
        return ok

    def fly_to(self, x, y, z=None, speed=0.10, tolerance=0.2, tolerance_adaptive=False, settle_speed=None):
        if z is None:
            z = self.cruise_z if self.cruise_z is not None else float('nan')
        self._check_flying()
        try:
            x, y, z, v = self.guard.target(x, y, z, speed)
        except Refused as e:
            return self._refused(e)
        if not self.b.armed():
            return self._refused('the drone is not in the air')
        # review 26.11, П2: a stop that is already here -- the leg does not start, the drone lands where it is.
        # Before, this layer left that to drone.py (navigate_wait looks at should_land before it sends anything --
        # once: Gazebo 26.11, a stop in the 52 lines of drone.py after that look still sends the leg; fly_to() then
        # returns False at once and _after() below lands).
        self._stop_check()
        self.cruise_z = z
        ok = self.b.fly_to(x, y, z, v)
        self._after()
        return ok

    def fly_to_marker(self, marker_id, z=None, speed=0.10, quorum=2, quorum_timeout=None):
        self._check_flying()
        x, y = self.marker_xy(marker_id)
        if not self.b.armed():
            return self._refused('the drone is not in the air')
        try:
            t_lim = self.guard.lim['quorum_timeout_s'] if quorum_timeout is None else self.guard.duration(quorum_timeout, 'quorum_timeout')
        except Refused as e:
            raise ValueError(str(e))
        if t_lim > 30.0:
            raise ValueError('quorum_timeout: at most 30 s')
        quorum = finite_or(quorum, 2)
        t_end = self.b.now() + t_lim
        while True:
            n, age = self.b.markers()
            if n >= quorum and age <= 1.0:
                break
            if self.b.now() >= t_end:
                self.event('warn', 'before flying to marker %s fewer than %s markers were in view for %.0f s; command not executed' % (marker_id, quorum, t_lim))
                return False
            self._wait(0.1)
        return self.fly_to(x, y, z, speed)

    def move(self, x=0, y=0, z=0, speed=0.10):
        """Relative to the drone: x forward, y left, z up (drone.py frame_id='body')."""
        self._check_flying()
        p = self.b.pos()
        yaw = self.b.yaw()
        try:
            dx, dy, dz = float(x), float(y), float(z)
        except (TypeError, ValueError):
            return self._refused('move: numbers are needed')
        c, s = math.cos(yaw), math.sin(yaw)
        base_z = self.cruise_z if self.cruise_z is not None else p[2]
        return self.fly_to(p[0] + c * dx - s * dy, p[1] + s * dx + c * dy, base_z + dz, speed)

    def hover(self, seconds=3.0):
        self._check_flying()
        try:
            seconds = self.guard.duration(seconds, 'hover')
        except Refused as e:
            raise ValueError(str(e))
        if not self.b.armed():
            self.say('hover: not in the air')
            return False
        self._wait(seconds)
        return True

    def safe_land(self, x=None, y=None, precision_speed=0.10, precision_tolerance=0.07, timeout=25.0):
        if not self.b.armed():
            return True
        v, clamped = self.guard.landing_speed(precision_speed)
        if clamped:
            self.event('warn', 'landing approach speed limited to %.2f m/s' % v)
        tx = ty = None
        if x is not None and y is not None:
            try:
                tx, ty = float(x), float(y)
            except (TypeError, ValueError, OverflowError):
                tx = ty = float('nan')
            if not (math.isfinite(tx) and math.isfinite(ty) and self.guard.inside(tx, ty)):
                self.event('warn', 'the landing point is outside the field — landing where it is')
                tx = ty = None
        ok = self.b.safe_land(tx, ty, v)        # only the numbers the guard checked (review #2, item 2)
        if not ok:
            # 0.3.0: drone.py gave the landing up (or did not start it: it sends nothing to a drone the pilot
            # flies). The pilot? Then the program is over, and the record says who has the drone.
            self._pilot_check(why='the landing of the program was given up')
            self.event('warn', 'the landing was not completed (the drone software gave it up)')
            return ok
        self.event('info', 'landing')
        return ok

    def land_on_marker(self, marker_id):
        x, y = self.marker_xy(marker_id)
        return self.safe_land(x, y)

    def land(self):
        if self.b.armed():
            if self.b.land() is False:      # 0.3.0: a refused landing is not reported as a landing
                self._pilot_check(why='the landing of the program was given up')
                self.event('warn', 'the landing command was refused by the drone software')
                return False
            self.event('info', 'landing (AUTO.LAND) where it is')
        return True

    # --- telemetry, lights, the rest ---------------------------------------------------
    def get_pos(self, frame_id='map'):
        return tuple(self.b.pos())

    def print_pos(self, phase='INFO'):
        p = self.b.pos()
        self.say('[%s] x=%.2f y=%.2f z=%.2f' % (phase, p[0], p[1], p[2]))

    def enable_safe_interrupt(self):
        return None          # the runner installs the handler before the program starts

    def check_flight_profile(self, profile_name):
        # third review 23.11, R1: drone.py reads PX4 parameters here with retries of up to ~65 s and
        # no look at STOP. Before takeoff that is only slow; in flight it would keep STOP out.
        if self.b.armed():
            raise RuntimeError('check_flight_profile: only before takeoff (it can take a minute and would hold STOP)')
        return self.b.check_flight_profile(str(profile_name))

    def beep(self, count=1, *a, **kw):
        n = int(finite_or(count, 1))
        if not 1 <= n <= 10:
            raise ValueError('beep: from 1 to 10 times')
        return self.b.beep(n)

    def play_sound(self, name, *a, **kw):
        return self.b.play_sound(str(name)[:40])

    # led_* positional index of `duration` in drone.py (r2j): a long effect blocks Stop and the budget
    # drone.py r2j: led_solid(r,g,b,duration), led_blink(r,g,b,freq,duration), led_rainbow(duration,...),
    # led_breathe(r,g,b,period,duration,...)
    LIGHT_DURATION_POS = {'led_solid': 3, 'led_blink': 4, 'led_rainbow': 0, 'led_breathe': 4, 'led_off': None}

    def light(self, name, args, kw):
        if name not in self.LIGHT_DURATION_POS:
            raise ValueError('no such light command')
        # 0.3.1 (audit 15.12, B-03): a whole number stays an int -- drone.py does `r & 0xFF`, a float raised
        # TypeError (led_solid(255, 0, 0) failed on the drone, worked in the studio)
        args = [as_int_if_whole(finite_or(v, None)) if isinstance(v, (int, float)) else v for v in args]
        kw = {k: as_int_if_whole(v) if isinstance(v, float) else v for k, v in kw.items()}
        if any(not isinstance(v, (int, float)) and v is not None for v in args) or \
           any(not isinstance(v, (int, float, bool)) for v in kw.values()):
            raise ValueError('%s: numbers only' % name)
        pos = self.LIGHT_DURATION_POS[name]
        dur = kw.get('duration', args[pos] if pos is not None and len(args) > pos else None)
        if dur is not None and not 0 <= float(dur) <= 5.0:     # drone.py defaults are 3-5 s
            raise ValueError('%s: duration from 0 to 5 s' % name)
        return self.b.light(name, *args, **kw)

    def dispatch(self, fn, args, kw):
        """One request from the student process (JSON values only). Used by broker.py."""
        if fn == 'sleep':
            self._check_flying() if self.guard.t_takeoff is not None else self.guard.check_running()
            try:
                s = self.guard.duration(args[0] if args else kw.get('s'), 'time.sleep')
            except Refused as e:
                raise ValueError(str(e))
            self._wait(s, watch_vision=self.b.armed())
            return None
        if fn == 'now':
            return self.b.now()
        if fn == 'wallclock':
            return self.wall0 + (self.b.now() - self.now0)
        if fn in LIGHTS:
            return self.light(fn, list(args), dict(kw))
        if fn not in STUDENT_API or fn == 'should_land':
            raise ValueError('no such command: %s' % fn)
        return getattr(self, fn)(*args, **kw)


def pilot_text(mode):
    """'the pilot has control (mode=POSCTL)' / 'the pilot or a failsafe has control (mode=AUTO.LAND)'."""
    return '%s has control (mode=%s)' % (who_flies(mode), mode)


def as_int_if_whole(v):
    """0.3.1, B-03: 255.0 -> 255; 0.5 and None stay as they are."""
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e9:
        return int(v)
    return v


def finite_or(v, default):
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):
        return default
    return f if math.isfinite(f) else default


def build_module(sd):
    """A module object with ONLY the student API names, as plain wrapper functions
    (no bound methods: no __self__ leading to the backend)."""
    mod = types.ModuleType('drone')

    def wrap(name):
        if name in LIGHTS:
            def api(*args, **kwargs):
                return sd.b.light(name, *args, **kwargs)
        else:
            target = getattr(sd, name)

            def api(*args, **kwargs):
                return target(*args, **kwargs)
        api.__name__ = api.__qualname__ = name
        return api

    for name in sorted(STUDENT_API):
        if name != 'should_land':
            setattr(mod, name, wrap(name))
    mod.should_land = False
    return mod
