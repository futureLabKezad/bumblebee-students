"""A "not real" drone with the student drone API, for the 2D simulation (17.11.2026).

Kinematic model on a virtual clock (time.sleep does not wait). Same function
names and return values as drone.py (r2j) where they exist, plus the new map
helpers (require_map, marker_xy, fly_to_marker, land_on_marker, markers_in_view).
Differences on purpose (the student module on the drone will do the same):
  * fly_to(x, y, z=None): z=None keeps the current height (drone.py: z=1.0 map).
  * Guards of layer 3 are modelled: outside the field, height or speed outside
    the tested range, time over budget, no markers for 6 s -> the command is
    refused or the drone lands, as the guarded module on the drone will do.

Studio 1.5 (15.12.2026, audit D-01...D-18): the studio does what the drone does, and says so
where the drone would fail. Reference: bb_mission 0.3.0 (student_drone.py, guards.py, student_stub.py)
and drone.py pg1g.
Studio 1.6 (25.12.2026): e6b1 runs bb_mission 0.3.1 and drone.py pg1i since 18.12 -- the defaults now. What a version
changed is tied to cfg 'board_bb_mission' and 'board_drone_py' (older values keep the 1.5 behaviour):
  0.3.1: whole colour numbers stay int (D-01 numbers in a row work), print arrives at once (-u, D-16), the end of a
         program during the landing of land() is recorded as 'the broker landed it' (still ok=false, D-09);
  pg1i:  a descent of any size after an earlier command no longer lands (A-02 / D-03).
Checked against the real chain (broker 0.3.1 + drone.py pg1i on a fake ROS): proverka/e2e_031_pg1i/.

What it does NOT model: wind, EKF and vision errors, PX4 failsafes, the pilot.
Times are fitted to 19 Gazebo runs of flight_marker.py on the real-field map
(calib/timing_gazebo.py): takeoff 15.1 s, legs of ~1 m at 0.10 m/s 14-28 s.
"""
import inspect
import math
import random
import re
import sys

from . import bbmap, coverage

DEFAULTS = {
    'z_rest': -0.11,            # height of base_link on the floor in map z (model.sdf: legs at -0.217, markers at 0.004)
    'start': None,              # None -> the Gazebo stand: 0.111 m behind marker 0 along the heading
    'start_back_m': 0.111,
    'start_yaw': None,          # None -> rot_z(marker 0) - pi/2 (Gazebo spawn yaw offset -0.0264 rad; detector yaw_world ~1.1 deg)
    # tested range (plan R1: outside it the guard REFUSES the command; numbers are the owner’s to approve)
    # flight_marker takeoff 0.9 (cruise z 0.79), flight_marker_loop takeoff 1.3 (cruise z 1.19), both run in Gazebo
    'z_min': 0.30, 'z_max': 1.20,
    'takeoff_min': 0.5, 'takeoff_max': 1.3, 'climb_speed_max': 0.4,
    'speed_tested': 0.10, 'speed_max': 0.10,
    'field_margin': 0.30,
    'time_budget_s': 300.0,
    # timing: FITTED on the 19 Gazebo runs fB_c7marker (not a check; checked on other routes, README)
    # takeoff segment 15.1 s = 7.4 arm + 0.9/0.15 climb + 0.2 + the script’s 1.5 s hover;
    # legs: 2.06 m in 25.6 s, 0.98 m in 13.1 s, 0.97 m in 21.1 s at 0.10 m/s -> overhead 6.6 s per leg;
    # landing 6.5 s = approach + descent at 0.30 m/s + ~3 s until "Disarmed by landing"
    'arm_delay_s': 7.4, 'climb_mps': 0.15, 'climb_hold_s': 0.2,
    'leg_overhead_s': 6.6, 'nav_timeout_s': 60.0,
    'land_mps': 0.30, 'land_extra_s': 3.0,
    'quorum_timeout_s': 15.0, 'vision_timeout_s': 6.0,
    'dt': 0.1, 'trace_every_s': 0.2,
    'hard_limit_s': 1800.0,
    # --- 1.5 (audit 15.12): the drone's rules ---
    'board_bb_mission': '0.3.1',  # what is on the drone (e6b1 since 18.12); '0.3.0' -> the warnings of studio 1.5
    'board_drone_py': 'pg1i',     # drone.py on the drone (sha edc2c854); 'pg1g' -> the old descent rule (D-03)
    'wall_extra_s': 90.0,       # D-15(4): mission_runner stops a program budget + 90 s after its start
    'takeoff_timeout_s': 30.0,  # D-15(3): drone.py takeoff -> navigate_wait(timeout=30)
    'descent_land_m': 0.6,      # D-03: drone.py navigate_wait lands when z > reference + 0.6 (pg1g:2782, pg1i: other reference)
    'none_every': 7,            # D-11: every N-th get_pos()/vision_pose_age() gives None (not measured on the drone)
    'ground_read_p': 1.0,       # D-06: share of camera frames on the floor with the marker read (20EC: 0.469)
    'seed': 0,                  # random numbers of D-06 (the same run gives the same result)
}

# drone.py pg1g: the named tunes (_TUNES) and the flight profiles of flight_profile.py (r2j)
TUNES = ('beep', 'ok', 'error', 'notify', 'arming', 'victory', 'fail', 'takeoff', 'land', 'warn', 'countdown',
         'startup', 'imperial', 'mario', 'tetris')
PROFILES = ('INDOOR_ARUCO', 'INDOOR_ARUCO_SLOW')

# drone.py pg1g LED functions (the student may pass only these parameters; a wrong call is a TypeError there too)
def _led_solid(r, g, b, duration=None, strip=255, manage_control=True): pass          # noqa: E301,E704
def _led_blink(r, g, b, freq=4.0, duration=3.0, strip=255, manage_control=True): pass  # noqa: E704
def _led_breathe(r, g, b, period=2.0, duration=4.0, min_b=0.1, max_b=1.0, strip=255, manage_control=True): pass  # noqa: E704
def _led_rainbow(duration=5.0, step=6, brightness=0.4, strip=255, manage_control=True): pass  # noqa: E704
def _led_off(): pass  # noqa: E704


LIGHTS = {'led_solid': _led_solid, 'led_blink': _led_blink, 'led_breathe': _led_breathe,
          'led_rainbow': _led_rainbow, 'led_off': _led_off}
# student_drone.py LIGHT_DURATION_POS: where `duration` is among the positional values
LIGHT_DURATION_POS = {'led_solid': 3, 'led_blink': 4, 'led_rainbow': 0, 'led_breathe': 4, 'led_off': None}
LED_TAKE_S = 0.4            # drone.py led_take_control sleeps 0.4 s; effects measured 3.48 / 4.46 / 5.50 s (audit w12)
LED_EFFECT_EXTRA_S = 0.45


def _board(cfg, version):
    """True when the bb_mission on the drone is `version` or newer."""
    def t(v):
        return tuple(int(x) for x in re.findall(r'\d+', str(v)))
    return t(cfg.get('board_bb_mission', '0.3.0')) >= t(version)


def _drone_py(cfg, version):
    """True when drone.py on the drone is `version` or newer ('pg1g' < 'pg1h' < 'pg1i'). A name that is not
    pg1<letter> (r2j, a typo) counts as older: the studio then keeps the stricter old rules (review 25.12)."""
    m, v = re.fullmatch(r'pg1([a-z])', str(cfg.get('board_drone_py', ''))), re.fullmatch(r'pg1([a-z])', str(version))
    return bool(m and v and m.group(1) >= v.group(1))


# PX4 limits of the G2 profile (the same on 20EC, 2503 and e6b1 after G1-G6): the simulated drone
# never moves faster than these. The guards (0.10 m/s) are stricter, so normally they do not bite.
PX4_PROFILE = {'xy_mps': 0.25, 'up_mps': 1.0, 'down_mps': 0.4, 'takeoff_mps': 0.8, 'jerk': 1.5}


def leg_fractions(d, T, speed, dt, steps):
    """Fraction of a straight leg of length d done after each of `steps` steps of dt (index 0..steps).

    Velocity: a smooth ramp up to the cruise speed (jerk-limited: ramp time 2*sqrt(v/jerk)),
    cruise, a ramp down; then the drone holds the point until T. Without `speed` the leg is
    spread over the whole T (as in 1.3, but with soft ends)."""
    if d < 1e-9 or steps <= 0:
        return [1.0] * (steps + 1)
    v = float(speed) if speed and speed > 0 else d / T
    tr = 2.0 * math.sqrt(v / PX4_PROFILE['jerk'])
    tm = min(T, d / v + tr)
    if tm < 2 * tr:
        tr = tm / 2.0
    vc = d / max(1e-9, tm - tr)

    def vel(t):
        if t >= tm:
            return 0.0
        u = min(1.0, t / tr, (tm - t) / tr) if tr > 0 else 1.0
        return vc * u * u * (3 - 2 * u)

    out, s = [0.0], 0.0
    for k in range(1, steps + 1):
        s += vel((k - 0.5) * dt) * dt
        out.append(s)
    total = out[-1] or 1.0
    return [min(1.0, f / total) for f in out]


class ProgramStopped(BaseException):
    """The simulated drone ended the program (guard landing, time limit).
    BaseException on purpose: "except Exception" in the student’s program must
    not swallow it (review 17.11, item 2); bare except is refused by codecheck."""


def start_heading(mp):
    """Heading of the drone on the stand in map frame: rot_z(marker 0) - pi/2 (Gazebo spawn)."""
    m0 = next((m for m in mp['markers'] if m['id'] == 0), None)
    return (m0['rot_z'] - math.pi / 2) if m0 else 0.0


def _student_line():
    f = sys._getframe(1)
    while f is not None:
        if f.f_code.co_filename == '<program>':
            return f.f_lineno
        f = f.f_back
    return 0


class FakeDrone:
    def __init__(self, mp, cam, **cfg):
        self.mp = mp
        self.cam = cam
        self.cfg = dict(DEFAULTS)
        self.cfg.update(cfg)
        self.ids = {m['id']: m for m in mp['markers']}
        m0 = self.ids.get(0)
        yaw = self.cfg['start_yaw']
        if yaw is None:
            yaw = start_heading(mp)
        if self.cfg['start'] is not None:
            self.x, self.y = self.cfg['start']
        elif m0:
            b = self.cfg['start_back_m']
            self.x, self.y = m0['x'] - b * math.cos(yaw), m0['y'] - b * math.sin(yaw)
        else:
            self.x, self.y = 0.0, 0.0
        self.z = self.cfg['z_rest']
        self.yaw = yaw
        self.t = 0.0
        self.armed = False
        self.landed_by_guard = False
        self.stopped = False       # after a guard landing: no more flight commands
        self.trace = []
        self.events = []
        self.log = []
        self.notes = []            # 1.5: what the drone does differently and is not an event of the run (info)
        self._noted = set()
        self._last_trace = -1e9
        self._last_seen = 0.0
        self._silent_since = None
        self._budget_warned = False
        self._in_red = False
        self._red_run = 0.0
        self._green_run = 0.0
        self.red_s = 0.0           # time in the air with a mean count < RED_BELOW
        self._field = bbmap.bounds(mp, self.cfg['field_margin'])
        self.should_land = False
        # 1.5 (audit D-xx): the rules of the drone
        self.t_takeoff = None      # D-10/D-15(4): the clock at the first takeoff (guards.py t_takeoff)
        self.cruise_z = None       # student_drone.py cruise_z: the height fly_to(z=None) and move() keep
        self.landing = False       # D-09: land() started AUTO.LAND and returned; the drone comes down by itself
        self._touch_t = None
        self._pending = None       # D-15(1): a leg drone.py gave up keeps its setpoint: the drone goes on to it
        self._calls = {'get_pos': 0}
        self._rng = random.Random(self.cfg['seed'])
        self._sample(force=True)

    # --- bookkeeping ----------------------------------------------------
    def event(self, level, text, line=None):
        self.events.append({'t': round(self.t, 2), 'x': round(self.x, 3), 'y': round(self.y, 3),
                            'z': round(self.z, 3), 'level': level, 'text': text,
                            'line': _student_line() if line is None else line})

    def warn_once(self, code, text, level='warn', key=None):
        """A difference from the drone, once per program line: level 'warn' -> an event of the run,
        level 'info' -> a note (the pre-flight review shows it). code: the audit finding, e.g. 'D-03'."""
        line = _student_line()
        k = (key or code, line)
        if k in self._noted:
            return
        self._noted.add(k)
        if level == 'info':
            self.notes.append({'code': code, 't': round(self.t, 2), 'x': round(self.x, 3), 'y': round(self.y, 3),
                               'line': line, 'text': text})
        else:
            self.event(level, text, line=line)

    def say(self, text):
        self.log.append({'t': round(self.t, 2), 'text': str(text)})

    def count(self):
        """Mean markers in view (coverage.expected_count). On the floor: the full frame,
        one point (the start check; Gazebo stand saw marker 0 from -0.111 m)."""
        if self.z < self.cfg['z_rest'] + 0.1:
            cam = dict(self.cam, max_tan=None)
            return float(len(coverage.visible_ids(self.mp, self.x, self.y, self.z, self.yaw, cam)))
        return coverage.expected_count(self.mp, self.x, self.y, self.z, self.yaw, self.cam)

    def _sample(self, force=False):
        if force or self.t - self._last_trace >= self.cfg['trace_every_s'] - 1e-9:
            n = self.count()
            self.trace.append([round(self.t, 2), round(self.x, 3), round(self.y, 3), round(self.z, 3), round(n, 1),
                               1 if self.armed else 0])
            self._last_trace = self.t

    def _inside(self, x, y):
        x0, y0, x1, y1 = self._field
        return x0 <= x <= x1 and y0 <= y <= y1

    def _tick(self, dt):
        """Advance the clock by dt, run the guards. Raises ProgramStopped."""
        self.t += dt
        if self.t > self.cfg['hard_limit_s']:
            if not self.stopped:
                self.event('error', 'the program runs longer than %.0f s; simulation stopped' % self.cfg['hard_limit_s'])
            self.stopped = True
            raise ProgramStopped('hard limit')
        wall = self.cfg['time_budget_s'] + self.cfg['wall_extra_s']
        if self.t > wall:
            # D-15(4): mission_runner._wall -- budget + 90 s from the start of the program, then Stop
            if not self.stopped:
                self.event('error', 'the program has run longer than %.0f s — stopping (the mission server limit: '
                                    'the budget + %.0f s from the start)' % (wall, self.cfg['wall_extra_s']))
            if self.armed:
                self._descend()
                self.landed_by_guard = True
            self.stopped = True
            raise ProgramStopped('wall clock')
        if not self.armed:
            self._sample()
            return
        if self.landing:
            self._land_step(dt)
            self._sample()
            return
        if self._pending is not None:
            self._pending_step(dt)
        n = self.count()
        if n >= 0.5:
            self._last_seen = self.t
            self._silent_since = None
        else:
            if self._silent_since is None:
                self._silent_since = self.t
            if self.t - self._silent_since > self.cfg['vision_timeout_s']:
                self.event('error', 'no marker in view for %.0f s; the vision guard lands the drone' % self.cfg['vision_timeout_s'])
                self._guard_land()
        # red zone with 2 s hysteresis: one warning per stretch, not per wobble
        red = n < coverage.RED_BELOW and self.z > self.cfg['z_rest'] + 0.3
        if red:
            self.red_s += dt
            self._red_run += dt
            self._green_run = 0.0
            if not self._in_red and self._red_run >= 2.0:
                self._in_red = True
                self.event('warn', '%.1f markers in view on average for 2 s: red zone, vision unreliable' % n)
        else:
            self._green_run += dt
            self._red_run = 0.0
            if self._green_run >= 2.0:
                self._in_red = False
        # D-15(4): the budget counts from the takeoff, as guards.over_budget on the drone
        if self.t_takeoff is not None and self.t - self.t_takeoff > self.cfg['time_budget_s']:
            if not self._budget_warned:
                self._budget_warned = True
                self.event('error', 'flight time over the budget of %.0f s; the time guard lands the drone' % self.cfg['time_budget_s'])
            self._guard_land()
        self._sample()

    def _land_step(self, dt):
        """D-09: AUTO.LAND after land(): down at the landing speed, then ~3 s until PX4 disarms."""
        zr = self.cfg['z_rest']
        if self.z > zr + 1e-6:
            self.z -= min(self.cfg['land_mps'] * dt, self.z - zr)
            return
        self.z = zr
        if self._touch_t is None:
            self._touch_t = self.t
        elif self.t - self._touch_t >= self.cfg['land_extra_s'] - 1e-9:
            self.armed = False
            self.landing = False
            self._touch_t = None
            self._sample(force=True)

    def _pending_step(self, dt):
        """D-15(1): drone.py's fly_to returned False after 60 s, but its setpoint stays: the drone flies on."""
        x, y, z, v = self._pending
        d = math.dist((self.x, self.y, self.z), (x, y, z))
        step = v * dt
        if d <= step:
            self.x, self.y, self.z = x, y, z
            self._pending = None
            return
        a = step / d
        self.x, self.y, self.z = self.x + a * (x - self.x), self.y + a * (y - self.y), self.z + a * (z - self.z)

    def _guard_land(self):
        """Guard landing: land, and refuse every later flight command (review 17.11, item 2)."""
        if self.armed:
            self._descend()
        self.landed_by_guard = True
        self.stopped = True
        raise ProgramStopped('guard landing')

    def _check_stopped(self):
        if self.stopped:
            raise ProgramStopped('stopped by a guard')

    def _check_flying(self):
        """D-10 (student_drone._check_flying): after the takeoff of this run a landed drone means the
        mission is over -- a flight command, hover or time.sleep stops the program."""
        self._check_stopped()
        if self.t_takeoff is not None and not self.armed:
            self.stopped = True
            self.event('error', 'the drone has already landed — the mission is over: on the drone a flight command, '
                                'hover or time.sleep after the landing stops the program, and the run is marked '
                                '"stopped by a guard"')
            raise ProgramStopped('the drone has already landed — the mission is over')

    def _dur(self, v, what):
        """A duration from the student: a finite number, >= 0, <= the hard limit (guards.py duration)."""
        try:
            f = float(v)
        except (TypeError, ValueError, OverflowError):
            raise ValueError('%s: a number is needed, not %r' % (what, v))
        if not math.isfinite(f):
            raise ValueError('%s: the number %r is not valid' % (what, v))
        if f < 0 or f > self.cfg['hard_limit_s']:
            raise ValueError('%s = %r: a number from 0 to %.0f s is needed' % (what, v, self.cfg['hard_limit_s']))
        return f

    def _wait(self, seconds):
        t_end = self.t + seconds
        while self.t < t_end - 1e-9:
            self._tick(min(self.cfg['dt'], t_end - self.t))

    def _descend(self):
        self.landing = False
        self._pending = None
        self._touch_t = None
        while self.z > self.cfg['z_rest'] + 1e-6:
            step = min(self.cfg['land_mps'] * self.cfg['dt'], self.z - self.cfg['z_rest'])
            self.z -= step
            self.t += self.cfg['dt']
            self._sample()
        self.z = self.cfg['z_rest']
        self.t += self.cfg['land_extra_s']
        self.armed = False
        self._sample(force=True)

    def _wait_touchdown(self):
        """The rest of an AUTO.LAND started by land() (D-09)."""
        while self.armed and self.landing:
            self._tick(self.cfg['dt'])

    def _move_to(self, x, y, z, duration, speed=None):
        """Move along the straight line in `duration` s (the fitted leg time). 1.4 (24.11): the
        drone no longer slides at an even pace -- it speeds up to `speed`, cruises, slows down
        and waits at the point for the rest of the time. The shape follows the PX4 G2 profile; it was
        NOT compared with Gazebo positions (review 2, 24.11, m8) -- only the total leg time is fitted.
        Same path and the same total time as 1.3; only where the drone is inside the leg changed."""
        x0, y0, z0 = self.x, self.y, self.z
        steps = max(1, int(round(duration / self.cfg['dt'])))
        frac = leg_fractions(math.dist((x0, y0, z0), (x, y, z)), steps * self.cfg['dt'], speed, self.cfg['dt'], steps)
        for k in range(1, steps + 1):
            a = frac[k]
            self.x, self.y, self.z = x0 + a * (x - x0), y0 + a * (y - y0), z0 + a * (z - z0)
            if not self._inside(self.x, self.y):
                self.event('error', 'the drone is leaving the field (%.2f, %.2f); the guard lands the drone' % (self.x, self.y))
                self._guard_land()
            self._tick(self.cfg['dt'])

    def _airborne(self):
        return self.armed and self.z > self.cfg['z_rest'] + 0.2

    # --- student API: map ---------------------------------------------------
    def active_map_name(self):
        return self.mp.get('name', '')

    def require_map(self, name_or_sha):
        sha = bbmap.map_sha(self.mp)
        s = str(name_or_sha).strip()
        name = self.mp.get('name', '')
        by_name = bool(s) and bool(name) and s == name
        by_sha = len(s) >= 8 and all(c in '0123456789abcdef' for c in s.lower()) and sha.startswith(s.lower())
        if by_name or by_sha:
            self.say('map "%s" accepted (%d markers, sha %s)' % (self.mp.get('name'), len(self.ids), sha[:12]))
            return True
        self.event('error', 'the program expects map "%s", the drone has "%s" (sha %s)' % (s, self.mp.get('name'), sha[:12]))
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
        return int(round(self.count()))

    def _sometimes_none(self, name):
        """D-11: on the drone a NaN of the telemetry reaches the program as None (broker.jsonable)."""
        self._calls[name] += 1
        n = int(self.cfg['none_every'] or 0)
        return n > 0 and self._calls[name] % n == 0

    def vision_pose_age(self):
        # review 15.12: on the drone this is None only before the first vpe_fix pose (drone.py:2217, inf -> None);
        # the studio always has a pose, so it never gives None here
        return 0.05 if self.count() >= 0.5 else round(self.t - self._last_seen, 2)

    def check_aruco(self, timeout=10, min_markers=1):
        timeout = self._dur(timeout, 'check_aruco timeout')
        if timeout > 15.0:          # D-14: student_drone.py:181
            raise ValueError('check_aruco timeout: at most 15 s')
        n = self.count()
        if n >= min_markers:
            self._tick(0.2)
            self.say('ArUco markers visible: %d -- OK' % round(n))
            return True
        self._wait(timeout)
        self.event('error', 'at the start the camera does not see %s marker(s); check how the drone stands' % min_markers)
        return False

    def wait_position_stable(self, stable_secs=3.0, tolerance=0.15, timeout=30.0, **_kw):
        stable_secs = self._dur(stable_secs, 'stable_secs')
        timeout = self._dur(timeout, 'timeout')
        if timeout > 30.0 or stable_secs > 30.0:     # D-14: student_drone.py:200
            raise ValueError('wait_position_stable: at most 30 s')
        if self.count() >= 1:
            self._wait(stable_secs)
            return True
        self._wait(timeout)
        self.event('error', 'the position did not become stable: no markers in view')
        return False

    # --- student API: flight ------------------------------------------------
    def takeoff(self, height=1.0, speed=0.4, vision_timeout=25.0):
        self._check_stopped()
        # the order of student_drone.takeoff: the limits, one takeoff per mission, armed, the marker
        try:
            height, speed = float(height), float(speed)
        except (TypeError, ValueError, OverflowError):
            self.event('error', 'guard: takeoff height and speed must be numbers; command refused')
            return False
        lo, hi = self.cfg['takeoff_min'], self.cfg['takeoff_max']
        if not lo <= height <= hi:
            self.event('error', 'guard: takeoff to %s m is outside the tested %.1f-%.1f m; command refused' % (_num(height), lo, hi))
            return False
        if not 0 < speed <= self.cfg['climb_speed_max']:
            self.event('error', 'guard: climb speed %s m/s is outside 0-%.1f; command refused' % (_num(speed), self.cfg['climb_speed_max']))
            return False
        if self.t_takeoff is not None:       # D-10
            self.event('error', 'guard: only one takeoff per mission; command refused')
            return False
        if self.armed:
            self.say('takeoff refused: already armed')
            return False
        if self.count() < 1:
            self.event('error', 'guard: no marker in view on the ground; takeoff refused')
            return False
        # D-06: the drone looks at ONE camera frame here (the last markers_used); on the floor the marker
        # is read in only part of the frames (20EC: 46.9 %). ground_read_p < 1 plays that.
        if self.cfg['ground_read_p'] < 1.0 and self._rng.random() >= self.cfg['ground_read_p']:
            self.event('error', 'guard: no marker in view on the ground; takeoff refused (one camera frame without '
                                'the marker is enough on the drone)')
            return False
        self.say('=== TAKEOFF to %.1fm ===' % height)
        self.armed = True
        self.t_takeoff = self.t
        self.event('info', 'arming and takeoff to %.2f m' % height)
        # D-15(3): the climb follows the asked speed (Gazebo climbed at 0.15 m/s when 0.4 was asked)
        rate = min(speed, self.cfg['climb_mps'])
        climb_s = height / rate
        if self.cfg['arm_delay_s'] + climb_s > self.cfg['takeoff_timeout_s']:
            self.warn_once('D-15', 'takeoff at %.2f m/s: arming and the climb take about %.0f s; drone.py waits at most '
                                   '%.0f s for the takeoff, so on the drone takeoff() may return False'
                           % (speed, self.cfg['arm_delay_s'] + climb_s, self.cfg['takeoff_timeout_s']))
        self._wait(self.cfg['arm_delay_s'])
        target = self.z + height
        self._move_to(self.x, self.y, target, climb_s, rate)
        self.cruise_z = target
        self._wait(self.cfg['climb_hold_s'])
        return True

    def _flight_check(self, what):
        """Common start of a flight command: stopped, mission over (D-10), landing after land() (D-09)."""
        self._check_flying()
        if self.armed and self.landing:
            self.event('warn', '%s: the drone is landing after land() — command not executed (drone.py does not fly '
                               'a drone in AUTO.LAND)' % what)
            return False
        return True

    def _nav(self, x, y, z, speed, what, z_given=False):
        if not self._flight_check(what):
            return False
        if not self._airborne():
            self.event('error', '%s: the drone is not in the air; command refused' % what)
            return False
        if z is None:
            z = self.cruise_z if self.cruise_z is not None else self.z
        if not 0 < speed <= self.cfg['speed_max']:      # also refuses NaN (review item 20)
            self.event('error', 'guard: speed %s m/s is outside the tested 0-%.2f; command refused' % (_num(speed), self.cfg['speed_max']))
            return False
        if not self.cfg['z_min'] <= z <= self.cfg['z_max']:
            self.event('error', 'guard: height z=%s is outside the tested %.2f-%.2f; command refused' % (_num(z), self.cfg['z_min'], self.cfg['z_max']))
            return False
        if not self._inside(x, y):
            self.event('error', 'guard: point (%s, %s) is outside the field; command refused' % (_num(x), _num(y)))
            return False
        if z_given:
            # D-02: the studio's z is the map with the floor at -0.11; bb_mission (0.3.0 and 0.3.1) gives the same
            # number to the drone's EKF z, which is not that (e6b1 on the table: +7.3...+9.1 m)
            self.warn_once('D-02', '%s with z=%.2f: z is the height in the studio map (floor at %.2f). On the drone '
                                   '(bb_mission %s) z is the EKF height of the drone (on e6b1 +7…+9 m on the ground): '
                                   'the command is refused or flies at another height. Leave z out; change the height '
                                   'with move(z=...)' % (what, z, self.cfg['z_rest'], self.cfg['board_bb_mission']))
        # D-03 / A-02: pg1g navigate_wait: z > target + 0.6 -> "runaway climb" -> AUTO.LAND at once. pg1i (rev. 2):
        # z > max(target, min(previous target, lowest z of this command)) + 0.6 -- a descent after an earlier command
        # (the takeoff is one; the studio flies nothing before it) does not land. No previous target: as pg1g.
        prev_known = _drone_py(self.cfg, 'pg1i') and self.cruise_z is not None
        if self.z - z > self.cfg['descent_land_m'] and not prev_known:
            self.warn_once('D-03', '%s goes down %.2f m in one command: on the drone drone.py takes that for a runaway '
                                   'climb (z > target + %.1f m) and LANDS where it is; the record does not say why '
                                   '(the studio flies on; the drone would not). Go down in steps of at most 0.5 m' % (what, self.z - z, self.cfg['descent_land_m']))
        self._pending = None
        self.cruise_z = z
        d = math.dist((self.x, self.y, self.z), (x, y, z))
        self.say('=== %s (%.2f, %.2f, %.2f) ===' % (what.upper(), x, y, z))
        duration = d / speed + self.cfg['leg_overhead_s']
        if duration > self.cfg['nav_timeout_s']:
            part = self.cfg['nav_timeout_s'] / duration
            self._move_to(self.x + part * (x - self.x), self.y + part * (y - self.y), self.z + part * (z - self.z),
                          self.cfg['nav_timeout_s'])
            self.event('warn', '%s: did not arrive within %.0f s (too slow or too far); the drone keeps flying '
                               'to the point while the program goes on' % (what, self.cfg['nav_timeout_s']))
            self._pending = (x, y, z, speed)     # D-15(1)
            return False
        self._move_to(x, y, z, duration, speed)
        return True

    # default speed 0.10 m/s: the tested speed (drone.py has 0.5 -> refused by the guard)
    def fly_to(self, x, y, z=None, speed=0.10, tolerance=0.2, tolerance_adaptive=False, settle_speed=None):
        return self._nav(float(x), float(y), None if z is None else float(z), float(speed), 'fly to',
                         z_given=z is not None)

    def fly_to_marker(self, marker_id, z=None, speed=0.10, quorum=2, quorum_timeout=None):
        self._check_flying()
        x, y = self.marker_xy(marker_id)
        if not self._airborne():
            self.event('error', 'fly_to_marker: the drone is not in the air; command refused')
            return False
        t_lim = self.cfg['quorum_timeout_s'] if quorum_timeout is None else self._dur(quorum_timeout, 'quorum_timeout')
        if t_lim > 30.0:            # D-14: student_drone.py:292
            raise ValueError('quorum_timeout: at most 30 s')
        # quorum of N within the timeout needs one good frame: the mean count >= N - 0.5
        if self.count() < quorum - 0.5:
            self._wait(t_lim)
            if self.count() < quorum - 0.5:
                self.event('warn', 'before flying to marker %s fewer than %s markers were in view for %.0f s; command not executed' % (marker_id, quorum, t_lim))
                return False
        return self._nav(x, y, None if z is None else float(z), float(speed), 'fly to marker %s' % marker_id,
                         z_given=z is not None)

    def move(self, x=0, y=0, z=0, speed=0.10):
        """Relative to the drone: x forward, y left, z up (drone.py frame_id='body').
        The height is the last commanded one + z (student_drone.move: cruise_z + dz)."""
        self._check_flying()
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        x, y = float(x), float(y)
        tx, ty = self.x + c * x - s * y, self.y + s * x + c * y
        base_z = self.cruise_z if self.cruise_z is not None else self.z
        return self._nav(tx, ty, base_z + float(z), float(speed), 'move')

    def hover(self, seconds=3.0):
        self._check_flying()
        seconds = self._dur(seconds, 'hover')
        if self.armed and self.landing:      # D-09: the wait goes on while AUTO.LAND brings it down
            self._wait(seconds)
            return True
        if not self._airborne():
            self.say('hover: not in the air')
            return False
        self._wait(seconds)
        return True

    def safe_land(self, x=None, y=None, precision_speed=0.10, precision_tolerance=0.07, timeout=25.0):
        """Landing is never refused; the approach speed is limited to the tested speed (review item 5)."""
        if not self.armed:
            return True
        if self.landing:                     # D-09: land() was first; wait for the touchdown
            self._wait_touchdown()
            return True
        self.say('=== LANDING ===')
        try:
            v = float(precision_speed)
        except (TypeError, ValueError):
            v = float('nan')
        if not 0 < v <= self.cfg['speed_max']:
            self.event('warn', 'landing approach speed %s m/s limited to %.2f m/s' % (_num(v), self.cfg['speed_max']))
            v = self.cfg['speed_max']
        self._pending = None
        if x is not None and y is not None:
            tx, ty = float(x), float(y)
            if self._inside(tx, ty):
                d = math.hypot(tx - self.x, ty - self.y)
                t_app = d / v + 0.5
                if t_app > self.cfg['nav_timeout_s']:
                    # D-15(2): drone.py safe_land gives the approach up after 60 s and lands where the drone is
                    part = self.cfg['nav_timeout_s'] / t_app
                    self._move_to(self.x + part * (tx - self.x), self.y + part * (ty - self.y), self.z,
                                  self.cfg['nav_timeout_s'], v)
                    self.event('warn', 'the landing approach did not finish within %.0f s: the drone lands where it is, '
                                       '%.2f m from the point (on the drone safe_land says nothing about it)'
                               % (self.cfg['nav_timeout_s'], math.hypot(tx - self.x, ty - self.y)))
                else:
                    self._move_to(tx, ty, self.z, t_app, v)
            else:
                self.event('warn', 'landing point (%s, %s) is outside the field; landing where it is' % (_num(tx), _num(ty)))
        self._descend()
        self.event('info', 'landing')
        return True

    def land_on_marker(self, marker_id):
        x, y = self.marker_xy(marker_id)
        return self.safe_land(x, y)

    def land(self):
        """D-09: on the drone land() asks for AUTO.LAND and returns at once; the drone comes down by itself
        while the program goes on (bb_mission backends.land -> drone.py land(), no wait)."""
        if self.armed and not self.landing:
            self._pending = None
            self.landing = True
            self._touch_t = None
            self.event('info', 'landing (AUTO.LAND) where it is')
        return True

    # --- telemetry and the rest -------------------------------------------------
    def get_pos(self, frame_id='map'):
        if self._sometimes_none('get_pos'):
            return (None, None, None)
        return (self.x, self.y, self.z)

    def print_pos(self, phase='INFO'):
        self.say('[%s] x=%.2f y=%.2f z=%.2f' % (phase, self.x, self.y, self.z))

    def enable_safe_interrupt(self):
        return None

    def check_flight_profile(self, profile_name):
        if self.armed:              # D-14: student_drone.py:383
            raise RuntimeError('check_flight_profile: only before takeoff (it can take a minute and would hold STOP)')
        name = str(profile_name)
        if name not in PROFILES:    # drone.py pg1g:2018 (flight_profile.PROFILES of r2j)
            raise ValueError('check_flight_profile: unknown profile %r (have: %s)' % (name, sorted(PROFILES)))
        self.say('check_flight_profile(%s): not checked in the simulation' % name)
        return (1, 1, [])

    def light(self, name, args, kw):
        """The LED commands as bb_mission 0.3.0/0.3.1 + drone.py pg1g/pg1i do them (D-01, D-12, D-14)."""
        fn = LIGHTS[name]
        args = list(args)
        # student_drone.light: numbers only, duration 0..5 s
        if any(not isinstance(v, (int, float)) and v is not None for v in args) or \
           any(not isinstance(v, (int, float, bool)) for v in kw.values()):
            raise ValueError('%s: numbers only' % name)
        pos = LIGHT_DURATION_POS[name]
        dur = kw.get('duration', args[pos] if pos is not None and len(args) > pos else None)
        if dur is not None and not 0 <= float(dur) <= 5.0:
            raise ValueError('%s: duration from 0 to 5 s' % name)
        try:
            bound = inspect.signature(fn).bind(*args, **kw)      # a wrong call fails in drone.py the same way
        except TypeError as e:
            raise TypeError('%s(): %s' % (name, e))
        bound.apply_defaults()
        a = bound.arguments
        if name in ('led_solid', 'led_blink') and _board(self.cfg, '0.3.1'):
            # 0.3.1 student_drone.light: as_int_if_whole for args AND kw -> only a non-whole number reaches drone.py as
            # a float (r & 0xFF -> TypeError). Review 25.12: positional 127.5 too, and r=255.0 is fine.
            if any(isinstance(a[c], float) and not (math.isfinite(a[c]) and a[c].is_integer()) for c in ('r', 'g', 'b')):
                self.warn_once('D-01', '%s with a fractional colour number: drone.py needs whole numbers 0–255 '
                                       '(r & 0xFF) and fails with TypeError on the drone — the program stops and the '
                                       'drone lands. Use int(...)' % name, key='D-01-float')
        elif name in ('led_solid', 'led_blink'):
            if len(args) > 0:
                # D-01: student_drone.py:404 makes 255 -> 255.0; drone.py set_led does r & 0xFF -> TypeError
                self.warn_once('D-01', '%s with the colour numbers in a row: on the drone (bb_mission 0.3.0) they '
                                       'become 255.0 and drone.py fails with TypeError — the program stops and the drone '
                                       'lands (the studio flies on; the drone would not). Until bb_mission 0.3.1 write '
                                       'the colour with names and whole numbers: %s(r=0, g=255, b=0)' % (name, name))
            elif any(isinstance(kw.get(c), float) for c in ('r', 'g', 'b')):
                # drone.py set_led: r & 0xFF needs a whole number, whatever bb_mission does with it
                self.warn_once('D-01', '%s with a fractional colour number: drone.py needs whole numbers 0–255 '
                                       '(r & 0xFF) and fails with TypeError on the drone. Use int(...)' % name,
                               key='D-01-float')
        if name == 'led_solid' and a['duration'] is None:
            # 1.6: proven on the chain 0.3.1 + pg1i (proverka/e2e_031_pg1i, C3): /tmp/led_busy stays after led_off()
            self.warn_once('D-01', 'led_solid without duration: on the drone the status lights of the drone stay paused '
                                   'for up to 1 hour after the program, even after led_off(). '
                                   'Give a duration: led_solid(r=0, g=255, b=0, duration=2)', level='info', key='D-01-lock')
        # D-12: on the drone the effect holds the program (and the drone at its last point) for its duration
        if name == 'led_off':
            return None
        if name == 'led_solid' and a['duration'] is None:
            hold = LED_TAKE_S
        else:
            hold = float(a['duration']) + LED_EFFECT_EXTRA_S
        self._wait(hold)
        return None

    def beep(self, count=1, *a, **kw):
        n = int(_finite_or(count, 1))
        if not 1 <= n <= 10:        # D-14: student_drone.py:389
            raise ValueError('beep: from 1 to 10 times')
        self.say('beep x%d' % n)

    def play_sound(self, name, *a, **kw):
        name = str(name)[:40]
        if name.lower() not in TUNES:
            # D-18(4): drone.py plays an unknown name as a tune string
            self.warn_once('D-18', 'play_sound(%r): not a tune name; on the drone drone.py plays this text as notes. '
                                   'Names: %s' % (name, ', '.join(TUNES)), level='info')
        self.say('sound "%s"' % name)


def _finite_or(v, default):
    try:
        f = float(v)
    except (TypeError, ValueError, OverflowError):
        return default
    return f if math.isfinite(f) else default


def _num(v):
    """A number for a message: 2 decimals, or its repr if it is not finite."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return repr(v)
    return ('%.2f' % f) if math.isfinite(f) else repr(f)


def student_module(fd):
    """A module-like object with ONLY the student API names.

    Each name is a plain wrapper function, not a bound method, so there is no
    __self__ pointing at the fake drone (review 17.11, item 1). Dunder access
    is refused by codecheck; the real isolation is the Web Worker / process.
    """
    import types
    from .codecheck import STUDENT_API
    mod = types.ModuleType('drone')

    def wrap(name):
        if name in LIGHTS:
            def api(*args, **kwargs):
                return fd.light(name, args, kwargs)
        else:
            target = getattr(fd, name)

            def api(*args, **kwargs):
                return target(*args, **kwargs)
        api.__name__ = name
        api.__qualname__ = name
        return api

    for name in STUDENT_API:
        if name != 'should_land':
            setattr(mod, name, wrap(name))
    mod.should_land = False
    return mod


def fake_time_module(fd, epoch=1794850000.0):
    """D-14: the same four names as on the drone (student_stub.py): sleep, time, monotonic, perf_counter."""
    import types
    mod = types.ModuleType('time')

    def sleep(s):
        # student_drone.dispatch('sleep'): after the takeoff a landed drone ends the mission (D-10)
        if fd.t_takeoff is not None:
            fd._check_flying()
        else:
            fd._check_stopped()
        fd._wait(fd._dur(s, 'time.sleep'))

    mod.sleep = sleep
    mod.time = lambda: epoch + fd.t
    mod.monotonic = lambda: fd.t
    mod.perf_counter = lambda: fd.t
    return mod
