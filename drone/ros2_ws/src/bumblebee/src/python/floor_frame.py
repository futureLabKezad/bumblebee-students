#!/usr/bin/env python3
# Copyright 2026 FutureLab
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""floor_frame.py (r2jv11m3fl3c, 26.11.2026): the floor under the drone in the EKF frame, from the raw rangefinder.

Why: the flight programs hold height on EKF z (barometer, EKF2_HGT_REF 0); on e6b1 z wanders ~0.2 m/min on the
table while the rangefinder stands still. PX4 parameters are not touched. drone.py sends its 'map' commands in the
'floor' frame published here, so simple_offboard (unchanged) re-transforms the z setpoint 30 times a second.

Inputs (names from the image: launch remaps /mavros/local_position/pose to /mavros/mavros/pose):
  /uas1/mavlink_source  mavros_msgs/Mavlink, BEST_EFFORT (the MAVROS router publishes it QoS(1000).best_effort(),
                        mavros_router.cpp ROSEndpoint::open): DISTANCE_SENSOR (132), orientation 25 (down) -- the
                        estimator input; ALTITUDE (141) bottom_clearance -- status only, as a cross-check (it is
                        EKF's dist_bottom: gated, terrain resets, smoothed steps).
  /mavros/mavros/pose   geometry_msgs/PoseStamped, BEST_EFFORT: EKF z and attitude.
  /mavros/state         mavros_msgs/State: known disarmed = on the ground, the floor is the surface under the drone.
Outputs: static TF map -> floor (translation z = B only), sent right after every estimator update (and by a 10 Hz
timer as a pulse), and /floor_frame/status (std_msgs/String, JSON) at 10 Hz.

Model: f = z - r = B + S.  r = vertical height of base_link above the surface under it (slant range x tilt, plus the
sensor lever arm); z = EKF z at the receipt time of that range sample. B = the floor in EKF z: the output. S = height
of the surface under the drone above the takeoff floor (0 at the arm).
v3 (closed loop): the flight controller holds EKF z, so every error of EKF z (drift, baro glitch, EKF's own answer to
a range step) moves the drone itself and shows only in the range; f = (EKF z error) - S does not depend on the true
height. S changes only by STEPS (an object edge under the flying drone: 1 sample, or 3-5 for a smooth edge);
everything else in f is EKF z error and B must follow it FAST. Per valid sample (dz, dr, df = dz - dr against the
previous sample; thr = c_thr x max(1, dt / c_dt), i.e. c_thr per nominal sample, a speed for slower rates):
  1. range step: |dr| > thr + |dz| -- the range jumps by more than thr beyond the z change (or the same over two
     samples with c_thr2: a smooth edge): a candidate; B goes back to its value two samples before (the level
     before the step) and stays frozen during the candidate. A further jump restarts the wait (the edge goes on, or
     an outlier comes back). Confirmed by confirm_n samples on one level (f - B within thr): S = their mean f - B
     if that is more than step_min from S, otherwise not a surface (an outlier, or a low object: B takes it, the
     drone follows it). No level within c_max (a slope, a slow edge): not a step, B takes it;
  2. z step: |df| > thr and |dz| >= |dr|: B = f - S at once (an EKF z reset is also taken from the pose stream:
     a jump > z_jump faster than z_jump_rate moves B with it at once, also during a range gap);
  3. otherwise B follows f - S: B += (1 - exp(-dt / tau)) (f - S - B); held while z and r both move faster than
     vhold the same way over v_span (a real climb or descent: f carries the z/r time misalignment);
  4. levels: a new S within snap_tol of a level already seen since the arm (0 = the takeoff floor) is that level;
     a step back to such a level is a step even below step_min (an object's two edges are judged alike).
Service: range gaps / invalid samples: B frozen; on return S = f - B (rule 4 applies). Known disarmed: B = f, S = 0.
Checks (Дополнение 4): non-finite z, attitude or range is dropped (В1; valid also needs a finite B). A stuck
rangefinder (Б1): (a) the raw range the same to the cm for a whole window (5, 10 or 20 s) while the mean EKF z speed
over that window exceeds the window's limit (Дополнение 6: a speed, not 5 cm: a quiet rangefinder of e6b1 keeps one
value for minutes while z drifts with the barometer), or (b)
|B - B at the arm - EKF z resets| > lim_a + lim_r x time since the arm. Дополнение 5: either sign sets the status
land_now = true (+ land_reason, valid = false): drone.py lands AT ONCE (a range gap still waits 3 s). (a): the
samples are invalid, B frozen (following z with a stuck range is the runaway). (b): B goes on following the range
(lim_freeze 0) until PX4 is in AUTO.LAND. Time: monotonic unless use_sim_time.
Removed from v2: the 1 s window, the slow residual, the level averaging with B held, the 1 cm/s pull, the median.
Variant, off by default (est.ev_kp = 0): floor = B + ev / ev_kp, ev = EKF vertical velocity (velocity_local) - the
range speed, filtered (est.ev_tau); with ev_kp = MPC_Z_P it cancels the EKF velocity error in a fast baro glitch.

Pure part (no ROS) first: parse_distance_sensor / parse_altitude, vertical_range, PoseBuffer, FloorEstimator.
"""
import json
import math
import struct
import time
from collections import deque

VERSION = 'r2jv11m3fl3f'

DS_MSG_ID = 132        # DISTANCE_SENSOR
ALT_MSG_ID = 141       # ALTITUDE
DS_LEN = 39            # full payload with the MAVLink 2 extensions (fov, quaternion, signal_quality)
ALT_LEN = 32
ROT_DOWN = 25          # MAV_SENSOR_ROTATION_PITCH_270
SQ_INVALID = 1         # PX4 >= 1.14 DISTANCE_SENSOR.hpp: uORB quality 0 (invalid) -> MAVLink 1; -1 (unknown) -> 0
FRAMING_BAD = (2, 3)   # mavros_msgs/Mavlink FRAMING_BAD_CRC, FRAMING_BAD_SIGNATURE


def mavlink_payload(length, payload64, full_len):
    """Payload of a mavros_msgs/Mavlink as bytes, zero-padded to full_len.

    MAVROS copies len bytes of mavlink_message_t into ceil(len/8) uint64 words (mavlink_convert.hpp); MAVLink 2
    drops trailing zero bytes, so missing bytes are zeros. None if the words are fewer than len needs.
    """
    length = int(length)
    words = [int(w) & 0xFFFFFFFFFFFFFFFF for w in payload64]
    if length < 0 or len(words) * 8 < length:
        return None
    raw = struct.pack('<%dQ' % len(words), *words)[:length]
    if len(raw) < full_len:
        raw += bytes(full_len - len(raw))
    return raw[:full_len]


def parse_distance_sensor(msgid, length, payload64):
    """DISTANCE_SENSOR fields (distances in m), or None for another message or a malformed one."""
    if int(msgid) != DS_MSG_ID:
        return None
    b = mavlink_payload(length, payload64, DS_LEN)
    if b is None:
        return None
    time_boot_ms, min_cm, max_cm, cur_cm, typ, sid, orient, cov = struct.unpack_from('<IHHHBBBB', b, 0)
    hfov, vfov = struct.unpack_from('<2f', b, 14)
    q = struct.unpack_from('<4f', b, 22)
    return {'time_boot_ms': time_boot_ms, 'min': min_cm / 100.0, 'max': max_cm / 100.0,
            'current': cur_cm / 100.0, 'type': typ, 'id': sid, 'orientation': orient, 'covariance': cov,
            'hfov': hfov, 'vfov': vfov, 'q': q, 'signal_quality': b[38]}


def parse_altitude(msgid, length, payload64):
    """ALTITUDE fields (m), or None."""
    if int(msgid) != ALT_MSG_ID:
        return None
    b = mavlink_payload(length, payload64, ALT_LEN)
    if b is None:
        return None
    time_usec, = struct.unpack_from('<Q', b, 0)
    mono, amsl, local, rel, terrain, bottom = struct.unpack_from('<6f', b, 8)
    return {'time_usec': time_usec, 'altitude_monotonic': mono, 'altitude_amsl': amsl, 'altitude_local': local,
            'altitude_relative': rel, 'altitude_terrain': terrain, 'bottom_clearance': bottom}


def range_check(ds):
    """None if a DISTANCE_SENSOR reading is usable, else why not (PX4's own test is min < r < max, strict)."""
    if ds['signal_quality'] == SQ_INVALID:
        return 'sensor reports invalid signal'
    r = ds['current']
    if not (ds['min'] < r < ds['max']):
        return 'range %.2f m outside (%.2f; %.2f)' % (r, ds['min'], ds['max'])
    return None


def _rot_z_row(q):
    """Row 2 (world z) of R(q), q = (x, y, z, w) body FLU -> world ENU (MAVROS pose); normalised."""
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w)
    if not n > 0.0:
        return None
    x, y, z, w = x / n, y / n, z / n, w / n
    return (2.0 * (x * z - w * y), 2.0 * (y * z + w * x), 1.0 - 2.0 * (x * x + y * y))


def vertical_range(r, q, p_frd):
    """(height of base_link above a flat surface, cos(tilt)) from the slant range r of a body-down sensor.

    p_frd: sensor position in the body FRD frame (as PX4 EKF2_RNG_POS_X/Y/Z). The ray points along body -Z (FLU);
    its vertical drop is r*R22 = r*cos(roll)*cos(pitch); the sensor sits (R p_flu).z above base_link.
    """
    row = _rot_z_row(q)
    if row is None:
        return None, None
    r20, r21, r22 = row
    p_flu = (p_frd[0], -p_frd[1], -p_frd[2])
    lever_z = r20 * p_flu[0] + r21 * p_flu[1] + r22 * p_flu[2]
    return r * r22 - lever_z, r22


def tilt_deg(cos_tilt):
    return math.degrees(math.acos(max(-1.0, min(1.0, cos_tilt))))


def feed_range(est, poses, t, ds, p_frd, max_tilt_deg=25.0, pose_max_age=0.1):
    """One downward DISTANCE_SENSOR received at t into the estimator. Returns (why invalid or None, tilt deg)."""
    why = range_check(ds) if math.isfinite(ds['current']) else 'range not finite (%s)' % ds['current']
    pose = poses.at(t, pose_max_age)
    if why is None and pose is None:
        why = 'no fresh pose'
    tilt = None
    if why is None:
        h, c = vertical_range(ds['current'], pose[1], p_frd)
        if c is None:
            why = 'bad attitude'
        else:
            tilt = tilt_deg(c)
            if tilt > max_tilt_deg:
                why = 'tilt %.0f deg' % tilt
    if why is not None:
        est.invalid(t, why)
        return why, tilt
    est.add(t, pose[0], h, ds['current'])
    return None, tilt


class PoseBuffer:
    """Receipt-time buffer of EKF z and attitude. An EKF z reset (a jump of more than jump m between two poses,
    faster than jump_rate m/s) is removed from the stored history and returned, so interpolation stays continuous
    and the estimator can move B by it."""

    def __init__(self, keep_s=2.0, jump=0.25, jump_rate=3.0):
        self.keep_s, self.jump, self.jump_rate = keep_s, jump, jump_rate
        self.buf = deque()   # (t, z, q)
        self.rejected = 0    # Дополнение 4 (В1): non-finite poses skipped

    def add(self, t, z, q):
        if not (math.isfinite(t) and math.isfinite(z) and all(math.isfinite(v) for v in q)):
            self.rejected += 1
            return 0.0
        delta = 0.0
        if self.buf:
            t0, z0, _ = self.buf[-1]
            if t < t0:
                return 0.0   # out of order: ignore
            dz = z - z0
            if abs(dz) > self.jump and abs(dz) > self.jump_rate * max(t - t0, 1e-6):
                delta = dz
                self.buf = deque((tt, zz + dz, qq) for tt, zz, qq in self.buf)
        self.buf.append((t, z, q))
        while self.buf and t - self.buf[0][0] > self.keep_s:
            self.buf.popleft()
        return delta

    def at(self, t, max_age=0.1):
        """(z, q) at receipt time t: interpolated between poses, or the last pose if it is at most max_age older."""
        if not self.buf:
            return None
        tl, zl, ql = self.buf[-1]
        if t >= tl:
            return (zl, ql) if t - tl <= max_age else None
        prev = None
        for tt, zz, qq in self.buf:
            if tt >= t:
                if prev is None:
                    return (zz, qq) if tt - t <= max_age else None
                t0, z0, q0 = prev
                a = (t - t0) / (tt - t0) if tt > t0 else 1.0
                return (z0 + a * (zz - z0), q0 if a < 0.5 else qq)
            prev = (tt, zz, qq)
        return None


DEFAULTS = {
    'c_thr': 0.04,          # m: a step between neighbouring samples (rules 1, 2) at the nominal interval c_dt
    'c_thr2': 0.06,         # m: a step over two samples (rule 1: a smooth edge of ~0.05 m per sample, noise <= 0.05)
    'c_dt': 0.1,            # s: nominal sample interval; a longer interval raises thr as c_thr / c_dt m/s
    'c_max': 1.0,           # s: from the first jump to a confirmed level (an edge of <= ~0.6 s + confirm; rule 1)
    'step_min': 0.08,       # m: a confirmed level must differ from S by more: noise-size steps (+-2 cm noise: 4..8 cm
                            #    are ambiguous) go to B -- the drone follows such a low object instead of a lasting error
    'confirm_n': 3,         # samples on one level (spread <= thr) confirm a step (rule 1; 3, not 2: on the model)
    'tau': 0.15,            # s: B follows f - S with this time constant (rule 3)
    'vhold': 0.2,           # m/s: no rule-3 follow while z and r both move this fast the same way (a real climb)
    'v_span': 0.3,          # s: z and r speeds for vhold over at least this span (range noise +-2 cm stays below)
    'snap_tol': 0.05,       # m: a new surface within this of a level already seen in the flight is it (rule 4)
    'valid_s': 0.5,         # s: status valid while the last valid sample is this recent (x1.5 sample period, if more)
    'gap_long_s': 3.0,      # s: a longer gap is counted as long (drone.py lands at 3 s)
    # Б1 (Дополнение 4): a stuck rangefinder makes rule 3 carry B with EKF z one to one, and the setpoint with it.
    # Two signs; Дополнение 5: each sets land_now (status land_now = true, valid = false): drone.py lands at once.
    # (a) makes the samples invalid (B frozen); (b) lets B go on following (lim_freeze 0).
    # Дополнение 6 (owner 26.11: "1"): (a) = the raw range the same to the cm over a whole window AND the mean EKF z
    # speed over that window above the window's limit. Honest barometer drift of e6b1 on the table (observer logs 26.11
    # 12:09 and 14:21, 20 min each, 0.12 and 0.11 m/min): max 1.85 cm/s over 5 s, 1.41 over 10 s, 0.92 over 20 s.
    # Stuck runaway = MPC_Z_P (0.65) x the range error: 2 cm -> 1.3 cm/s, 3.6 cm -> 2.3, 10 cm -> 6.5.
    # Дополнение 7 (owner 26.11: "1"): limits 3.0 / 2.2 / 1.4 cm/s: the honest drift x1.5 raises nothing on either log
    # (margins 1.62 / 1.56 / 1.52 x); Д6 had 2.5 / 1.8 / 1.2 (x1.2 only on the second log).
    'stuck_w1': 5.0,        # s: window 1 ...
    'stuck_v1': 0.030,      # m/s: ... and its speed limit
    'stuck_w2': 10.0,       # s
    'stuck_v2': 0.022,      # m/s
    'stuck_w3': 20.0,       # s
    'stuck_v3': 0.014,      # m/s
    'lim_a': 0.5,           # m: (b) |B - B at the arm - EKF z resets| > lim_a + lim_r x (time since the arm) ...
    'lim_r': 0.4 / 60.0,    # m/s: ... (0.4 m/min): the floor ran away; latched until the next arm
    'lim_freeze': 0.0,      # Дополнение 5: 0 = B goes on following after (b); 1 = B frozen (v3c, Дополнение 4)
    # VARIANT, off by default (ev_kp = 0): the published floor = B + ev / ev_kp, ev = EKF vertical velocity
    # (/mavros/local_position/velocity_local) - the vertical speed by the range, filtered with ev_tau. PX4 holds
    # position with MPC_Z_P (0.65 on e6b1 and in SITL); a setpoint shifted by ev / MPC_Z_P cancels the velocity error.
    'ev_kp': 0.0,           # 1/s: 0 = off; to try: 0.65 (MPC_Z_P)
    'ev_tau': 1.0,          # s: filter of ev (range speed noise ~0.16 m/s per sample at 10 Hz)
}

COUNT_KEYS = ('init', 'step', 'step_outlier', 'step_long', 'z_step', 'z_jump', 'snap', 'hold', 'gaps',
              'long_gaps', 'invalid', 'nonfinite', 'stuck', 'limit')

# Rule switches for the controls (tests remove one rule at a time); always all True in flight.
# Rule 1 is one rule with refinements, each switchable and each with a test that fails without it (run_controls_v3.py).
RULES = ('r1_step', 'r1_dr', 'r1_two', 'r1_back2', 'r1_confirm', 'r1_cmax', 'r1_slope', 'r1_stepmin', 'r2_zstep',
         'r3_follow', 'r3_hold', 'r4_snap', 'r4_back', 'v_finite', 'b1_stuck', 'b1_limit')


class FloorEstimator:
    """f = z - r = B + S, see the module docstring. Times are receipt times in seconds (one clock)."""

    def __init__(self, rules=None, **params):
        unknown = set(params) - set(DEFAULTS)
        if unknown:
            raise ValueError('unknown estimator parameters: %s' % sorted(unknown))
        self.p = dict(DEFAULTS)
        self.p.update(params)
        self.on = {k: True for k in RULES}
        if rules:
            self.on.update(rules)
        self.B = None
        self.S = 0.0
        self.ground = False
        self.rule = ''
        self.reason = 'no rangefinder sample yet'
        self.counts = {k: 0 for k in COUNT_KEYS}
        self.last_valid_t = None
        self.last = {}
        self._prev = None             # (t, z, r) of the last valid sample
        self._hist = deque()          # (t, z, r, B) over v_span, for the real-climb hold and the level before a step
        self._dts = deque(maxlen=5)   # recent sample intervals
        self._cand = None             # rule-1 candidate
        self._slope = False           # after a candidate longer than c_max: jumps go to B until one sample without
        self._after_gap = False
        self._gap_t0 = None
        self._levels = [0.0]          # surface levels seen since the arm; 0 = the takeoff floor
        self._vz = None               # (t, EKF vertical velocity) for the variant ev_kp
        self._arm = None              # Б1: (t, B) at the arm (the first sample after ground mode, or after init)
        self._jumps = 0.0             # Б1: EKF z resets taken from the pose stream since the arm
        self._stuck = None            # Б1 (a): {'cm', 't0', 'z0', 'dz'} of the current raw range value
        self.stuck_active = False
        self.limit_active = False
        self._limit_why = ''
        self._stuck_why = ''
        self.ev = 0.0                 # filtered EKF velocity error (variant)

    # -- state ---------------------------------------------------------------------------------------------------
    def period(self):
        if not self._dts:
            return 0.0
        return sorted(self._dts)[len(self._dts) // 2]

    def gap_limit(self):
        return max(self.p['valid_s'], 1.5 * self.period())

    def gap_s(self, t):
        return None if self.last_valid_t is None else max(0.0, t - self.last_valid_t)

    def valid(self, t):
        g = self.gap_s(t)
        finite = not self.on['v_finite'] or (self.B is not None and math.isfinite(self.B))   # В1
        return self.B is not None and finite and g is not None and g <= self.gap_limit()

    def floor(self):
        """The published floor: B (with the variant ev_kp > 0: B + ev / ev_kp)."""
        if self.B is None or not self.p['ev_kp'] > 0.0:
            return self.B
        return self.B + self.ev / self.p['ev_kp']

    def velocity(self, t, vz):
        """EKF vertical velocity (ENU, m/s) received at t: used only by the variant ev_kp > 0."""
        self._vz = (t, vz)

    # -- inputs --------------------------------------------------------------------------------------------------
    def shift_z(self, delta):
        """EKF z reset of delta seen in the pose stream: everything kept in the old z frame moves with it."""
        if not delta:
            return
        self.counts['z_jump'] += 1
        if self.B is not None:
            self.B += delta
        self._jumps += delta          # Б1 (b): a reset is not the floor running away
        if self._stuck is not None:
            self._stuck['z0'] += delta
            self._stuck['h'] = deque((tt, zz + delta) for tt, zz in self._stuck['h'])
        if self._prev is not None:
            t, z, r = self._prev
            self._prev = (t, z + delta, r)
        self._hist = deque((t, z + delta, r, b + delta) for t, z, r, b in self._hist)
        self.rule = 'z_jump'

    def invalid(self, t, reason):
        """A rangefinder reading that cannot be used (out of range, tilt, no pose, sensor invalid)."""
        self.counts['invalid'] += 1
        self.reason = reason
        self._start_gap(t)

    def _start_gap(self, t):
        self._prev = None
        self._hist.clear()
        self._cand = None
        self._slope = False
        if self.B is not None and not self._after_gap:
            self._after_gap = True
            self._gap_t0 = self.last_valid_t
            self.counts['gaps'] += 1

    def add(self, t, z, r, raw=None):
        """One valid sample: receipt time t, EKF z at t, vertical range r of base_link (raw: the sensor's own value,
        for the stuck sign; r if not given)."""
        if self.on['v_finite'] and not (math.isfinite(t) and math.isfinite(z) and math.isfinite(r)):
            self.counts['nonfinite'] += 1     # В1: one NaN must not make B NaN for the rest of the flight
            return self.invalid(t, 'non-finite input (z %s, range %s)' % (z, r))
        if self._prev is not None:
            dt = t - self._prev[0]
            if dt <= 0.0:
                return
            if dt > self.gap_limit():
                self._start_gap(t)
            else:
                self._dts.append(dt)
        if self.B is not None and not self.ground:
            why = self._b1(t, z, r if raw is None else raw)
            if why is not None:
                self.last.update(z=z, r=r, f=z - r, fm=z - r)
                return self.invalid(t, why)
        f = z - r
        self.last_valid_t = t
        self.reason = ''
        self.last.update(z=z, r=r, f=f, fm=f)
        if self.B is None:
            self.B, self.S = f, 0.0
            self._levels = [0.0]
            self.counts['init'] += 1
            return self._done(t, z, r, 'init')
        if self.ground:
            self.B, self.S = f, 0.0
            self.ev = 0.0
            self._arm, self._stuck, self.stuck_active, self.limit_active = None, None, False, False
            self._levels = [0.0]
            self._cand = None
            self._after_gap = False
            return self._done(t, z, r, 'ground')
        if self._after_gap or self._prev is None:
            self._after_gap = False
            if self._gap_t0 is not None and t - self._gap_t0 > self.p['gap_long_s']:
                self.counts['long_gaps'] += 1
            # B kept; what changed during the gap is the surface (rule 4 snaps it to a known level)
            self._set_surface(f - self.B)
            return self._done(t, z, r, 'gap_return')
        self._step(t, z, r, f)

    def _done(self, t, z, r, rule):
        self._prev = (t, z, r)
        self._hist.append((t, z, r, self.B))
        while len(self._hist) > 3 and t - self._hist[1][0] >= self.p['v_span']:
            self._hist.popleft()
        self.rule = rule

    def _set_surface(self, s_new):
        """S = s_new; rule 4: within snap_tol of a level seen since the arm (0 = the takeoff floor) it is that level."""
        if self.on['r4_snap']:
            near = min(self._levels, key=lambda s: abs(s - s_new))
            if abs(near - s_new) <= self.p['snap_tol']:
                if near != s_new:
                    self.counts['snap'] += 1
                self.S = near
                return
        self.S = s_new
        self._levels.append(s_new)
        if len(self._levels) > 16:
            del self._levels[1]

    # -- Б1: can the rangefinder be trusted? ------------------------------------------------------------------------
    def _b1(self, t, z, raw):
        """Why the range cannot be used now (a stuck sensor, or the floor ran away from the arm), or None."""
        p = self.p
        if self._arm is None:
            self._arm = (t, self.B)
            self._jumps = 0.0
        if self.on['b1_stuck']:
            cm = int(round(raw * 100.0))
            s = self._stuck
            if s is None or s['cm'] != cm:
                self._stuck = {'cm': cm, 't0': t, 'z0': z, 'dz': 0.0, 'h': deque([(t, z)]), 'v': 0.0}
                self.stuck_active = False
            else:
                s['dz'] = max(s['dz'], abs(z - s['z0']))
                h = s['h']
                h.append((t, z))
                wmax = max(p['stuck_w1'], p['stuck_w2'], p['stuck_w3'])
                while len(h) > 2 and t - h[1][0] >= wmax:
                    h.popleft()
                if not self.stuck_active:
                    for w, vmax in ((p['stuck_w1'], p['stuck_v1']), (p['stuck_w2'], p['stuck_v2']),
                                    (p['stuck_w3'], p['stuck_v3'])):
                        if t - s['t0'] < w:
                            continue
                        tt, zz = next(((a, b) for a, b in h if a >= t - w - 1e-9), h[-1])
                        if t - tt < 0.9 * w:
                            continue
                        v = abs(z - zz) / (t - tt)
                        if v > vmax:
                            s['v'] = v
                            self.stuck_active = True
                            self.counts['stuck'] += 1
                            break
            if self.stuck_active:
                s = self._stuck
                self._stuck_why = 'rangefinder stuck at %.2f m for %.1f s while EKF z moved %.2f m (%.1f cm/s)' % (
                    s['cm'] / 100.0, t - s['t0'], s['dz'], s['v'] * 100.0)
                return self._stuck_why
        if self.on['b1_limit']:
            if not self.limit_active:
                run = self.B - self._arm[1] - self._jumps
                lim = p['lim_a'] + p['lim_r'] * (t - self._arm[0])
                if abs(run) > lim:
                    self.limit_active = True
                    self.counts['limit'] += 1
                    self._limit_why = 'floor moved %+.2f m since the arm (limit %.2f m at %.0f s)' % (
                        run, lim, t - self._arm[0])
            if self.limit_active and self.p['lim_freeze'] > 0.0:
                return self._limit_why    # v3c behaviour (Дополнение 4): B frozen
        return None

    def land_now(self):
        """Дополнение 5: why the flight must land at once (a stuck rangefinder, or the floor ran away from the arm),
        or None. Not a range gap: drone.py does not wait 3 s for it."""
        if self.on['b1_stuck'] and self.stuck_active:
            return self._stuck_why
        if self.on['b1_limit'] and self.limit_active:
            return self._limit_why
        return None

    def floor_run(self):
        """Б1 (b): B - B at the arm - EKF z resets (None before the arm)."""
        if self._arm is None or self.B is None:
            return None
        return self.B - self._arm[1] - self._jumps

    # -- the rules -----------------------------------------------------------------------------------------------
    def _moving(self, t, z, r):
        """A real climb or descent: z and r both move faster than vhold the same way over >= v_span."""
        if not self.on['r3_hold'] or not self._hist:
            return False
        t0, z0, r0, _ = self._hist[0]
        span = t - t0
        if span <= 0.0:
            return False
        vz, vr = (z - z0) / span, (r - r0) / span
        return abs(vz) > self.p['vhold'] and abs(vr) > self.p['vhold'] and (vz > 0) == (vr > 0)

    def _step(self, t, z, r, f):
        p = self.p
        pt, pz, pr = self._prev
        dt = t - pt
        dz, dr = z - pz, r - pr
        df = dz - dr
        k = max(1.0, dt / p['c_dt'])
        thr = p['c_thr'] * k + 1e-6     # ranges come in whole cm: 0.04 must not pass as 0.04000001
        # the range must jump by more than thr beyond the z change: the drone's own motion (a climb, the EKF velocity
        # error in a baro glitch) plus noise is not a step (Дополнение 2)
        strict = self.on['r1_dr']
        jump = abs(dr) > thr + abs(dz) if strict else (abs(df) > thr and abs(dr) > abs(dz))
        c = self._cand
        if c is not None:
            # B frozen during the candidate (Дополнение 2: B moving with z here let a climb or descent that started
            # with the candidate carry the setpoint along, up to c_max x the speed)
            late = self.on['r1_cmax'] and t - c['t0'] > p['c_max'] * k
            if jump and not late:
                c['lv'] = []                  # 1: the edge goes on (a smooth edge) or comes back (an outlier): wait
                return self._done(t, z, r, 'r1_edge')
            if jump:
                self._cand = None             # still jumping after c_max: not an object edge (a slope), B takes it
                self._slope = self.on['r1_slope']
                self.counts['step_long'] += 1
                return self._follow(t, z, r, f, dt, 'r1_long')
            c['lv'].append(f - self.B)        # the surface this sample says
            w = c['lv'][-p['confirm_n']:]
            if len(w) < p['confirm_n'] or (self.on['r1_confirm'] and max(w) - min(w) > thr):
                if late:
                    self._cand = None         # no level after c_max (a slope, a slow edge): not a step, B takes it
                    self.counts['step_long'] += 1
                    return self._follow(t, z, r, f, dt, 'r1_long')
                return self._done(t, z, r, 'r1_wait')
            self._cand = None
            s_new = sum(w) / len(w)
            back = self.on['r4_back'] and abs(s_new - self.S) > thr and any(
                abs(s - s_new) <= p['snap_tol'] for s in self._levels if s != self.S)   # 4: back to a level seen
            if abs(s_new - self.S) > (p['step_min'] if self.on['r1_stepmin'] else thr) or back:
                self.counts['step'] += 1
                self._set_surface(s_new)
                return self._done(t, z, r, 'r1_step')
            self.counts['step_outlier'] += 1                  # back on the old level: an outlier, B goes on
            return self._follow(t, z, r, f, dt, 'r1_outlier')
        h2 = self._hist[-2] if len(self._hist) >= 2 else None     # the sample before the previous one
        if not jump and h2 is not None and self.on['r1_two']:
            dz2, dr2 = z - h2[1], r - h2[2]
            thr2 = p['c_thr2'] * k + 1e-6
            jump = abs(dr2) > thr2 + abs(dz2) if strict else (abs(dz2 - dr2) > thr2 and abs(dr2) > abs(dz2))
            df = dz2 - dr2 if jump else df
        if self._slope and not jump:
            self._slope = False
        if jump and self.on['r1_step'] and not self._slope:
            self._cand = {'t0': t, 'lv': []}
            if h2 is not None and self.on['r1_back2']:
                self.B = h2[3]        # the level before: B two samples back (a partial edge sample may already be in B)
            return self._done(t, z, r, 'r1_jump')
        if self.on['r2_zstep'] and abs(df) > thr and abs(dz) >= abs(dr):
            self.B = f - self.S
            self.counts['z_step'] += 1
            return self._done(t, z, r, 'r2_z')
        self._follow(t, z, r, f, dt, 'r3_follow')

    def _follow(self, t, z, r, f, dt, rule):
        """Rule 3: B follows f - S with tau; held during a real climb/descent (f carries the z/r misalignment)."""
        if self._moving(t, z, r):
            self.counts['hold'] += 1
            return self._done(t, z, r, 'r3_hold')
        if self.on['r3_follow']:
            self.B += (1.0 - math.exp(-dt / self.p['tau'])) * (f - self.S - self.B)
        vz = self._vz
        if self.p['ev_kp'] > 0.0 and rule == 'r3_follow' and vz is not None and 0.0 <= t - vz[0] <= 0.2:
            # variant: EKF velocity error = EKF vz - the vertical speed by the range (a level surface, no step here)
            ev_raw = vz[1] - (r - self._prev[2]) / dt
            self.ev += (1.0 - math.exp(-dt / self.p['ev_tau'])) * (ev_raw - self.ev)
        self._done(t, z, r, rule)


# ---------------------------------------------------------------------------------------------------------------------
# ROS node
# ---------------------------------------------------------------------------------------------------------------------

def main(args=None):
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, HistoryPolicy
    from geometry_msgs.msg import PoseStamped, TransformStamped
    from mavros_msgs.msg import Mavlink, State
    from std_msgs.msg import String
    from tf2_msgs.msg import TFMessage

    class FloorFrame(Node):
        def __init__(self):
            super().__init__('floor_frame')
            dp = self.declare_parameter
            self.parent = dp('parent_frame', 'map').value
            self.child = dp('child_frame', 'floor').value
            mavlink_topic = dp('mavlink_topic', '/uas1/mavlink_source').value
            pose_topic = dp('pose_topic', '/mavros/mavros/pose').value
            state_topic = dp('state_topic', '/mavros/state').value
            status_topic = dp('status_topic', '/floor_frame/status').value
            rate = float(dp('rate', 10.0).value)
            # EKF2_RNG_POS_X/Y/Z of 20EC (FRD, m); e6b1 not measured
            self.p_frd = [float(v) for v in dp('rng_pos_frd', [0.082, -0.028, 0.034]).value]
            self.max_tilt = float(dp('max_tilt_deg', 25.0).value)
            self.pose_max_age = float(dp('pose_max_age', 0.1).value)
            self.state_max_age = float(dp('state_max_age', 3.0).value)
            self.fcu_sysid = int(dp('fcu_sysid', 0).value)   # 0: any
            params = {k: type(v)(dp('est.' + k, v).value) for k, v in DEFAULTS.items()}
            self.est = FloorEstimator(**params)
            self.poses = PoseBuffer(jump=float(dp('z_jump', 0.25).value),
                                    jump_rate=float(dp('z_jump_rate', 3.0).value))
            self.sensor = None        # (sysid, compid, id) locked on the first downward sensor
            self.ds_last = None
            self.ds_times = deque(maxlen=50)
            self.alt = None
            self.state = None         # (receipt time, connected, armed)
            self.mono = not bool(self.get_parameter('use_sim_time').value)   # М3
            self.last_tilt = None
            be = QoSProfile(depth=100, reliability=ReliabilityPolicy.BEST_EFFORT,
                            durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)
            self.create_subscription(Mavlink, mavlink_topic, self.on_mavlink, be)
            self.create_subscription(PoseStamped, pose_topic, self.on_pose,
                                     QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT,
                                                durability=DurabilityPolicy.VOLATILE))
            if self.est.p['ev_kp'] > 0.0:      # variant only (off by default): no subscription otherwise
                from geometry_msgs.msg import TwistStamped
                vel_topic = dp('velocity_topic', '/mavros/mavros/velocity_local').value
                self.create_subscription(TwistStamped, vel_topic, self.on_velocity,
                                         QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT,
                                                    durability=DurabilityPolicy.VOLATILE))
                self.get_logger().warn('floor_frame: VARIANT ev_kp %.2f on (EKF velocity from %s)'
                                       % (self.est.p['ev_kp'], vel_topic))
            self.create_subscription(State, state_topic, self.on_state,
                                     QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                                                durability=DurabilityPolicy.TRANSIENT_LOCAL))
            self.status_pub = self.create_publisher(String, status_topic, 10)
            # /tf_static with the static broadcaster's QoS, but our own publisher: rclpy's StaticTransformBroadcaster
            # (Jazzy) keeps the FIRST transform of a child frame and republishes it, so a moving floor would never
            # reach the listeners (tested 25.11: rclpy and C++ tf2 both stayed at the first value); a TFMessage
            # published by us replaces it in every tf2 buffer (StaticCache is overwritten).
            self.tf_pub = self.create_publisher(TFMessage, '/tf_static', QoSProfile(
                depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                history=HistoryPolicy.KEEP_LAST))
            self.tf_sent = None
            self.String, self.TransformStamped, self.TFMessage = String, TransformStamped, TFMessage
            self.create_timer(1.0 / rate, self.on_timer)
            self.get_logger().info('floor_frame %s: %s -> %s from DISTANCE_SENSOR on %s, z from %s'
                                   % (VERSION, self.parent, self.child, mavlink_topic, pose_topic))

        def now_s(self):
            if self.mono:
                return time.monotonic()
            return self.get_clock().now().nanoseconds * 1e-9

        def on_velocity(self, msg):
            self.est.velocity(self.now_s(), float(msg.twist.linear.z))

        def on_state(self, msg):
            self.state = (self.now_s(), bool(msg.connected), bool(msg.armed))

        def ground(self, t):
            s = self.state
            return s is not None and 0.0 <= t - s[0] <= self.state_max_age and s[1] and not s[2]

        def on_pose(self, msg):
            t = self.now_s()
            o = msg.pose.orientation
            delta = self.poses.add(t, float(msg.pose.position.z), (o.x, o.y, o.z, o.w))
            if delta:
                self.est.shift_z(delta)
                self.get_logger().warn('EKF z jumped %.2f m: floor moved with it' % delta)

        def on_mavlink(self, msg):
            if msg.framing_status in FRAMING_BAD:
                return
            if self.fcu_sysid and msg.sysid != self.fcu_sysid:
                return
            t = self.now_s()
            if msg.msgid == ALT_MSG_ID:
                a = parse_altitude(msg.msgid, msg.len, msg.payload64)
                if a is not None:
                    self.alt = (t, a)
                return
            ds = parse_distance_sensor(msg.msgid, msg.len, msg.payload64)
            if ds is None or ds['orientation'] != ROT_DOWN:
                return
            key = (msg.sysid, msg.compid, ds['id'])
            if self.sensor is None:
                self.sensor = key
                self.get_logger().info('downward rangefinder sys %d comp %d id %d, %.2f..%.2f m'
                                       % (key + (ds['min'], ds['max'])))
            elif key != self.sensor:
                return
            self.ds_last = (t, ds)
            self.ds_times.append(t)
            self.est.ground = self.ground(t)
            _why, tilt = feed_range(self.est, self.poses, t, ds, self.p_frd, self.max_tilt, self.pose_max_age)
            if tilt is not None:
                self.last_tilt = tilt
            self.publish_tf()   # v3: right after the update (the timer only repeats it as a pulse)

        def status(self, t):
            e = self.est
            gap = e.gap_s(t)
            ds = self.ds_last
            rate = 0.0
            if len(self.ds_times) >= 2 and self.ds_times[-1] > self.ds_times[0]:
                rate = (len(self.ds_times) - 1) / (self.ds_times[-1] - self.ds_times[0])
            land = e.land_now()    # Дополнение 5
            st = {'version': VERSION, 'stamp': t, 'valid': e.valid(t) and land is None, 'reason': land or e.reason,
                  'land_now': land is not None, 'land_reason': land or '',
                  'floor': e.floor(), 'surface': e.S, 'gap_s': gap, 'ground': e.ground, 'rule': e.rule,
                  'floor_raw': e.B, 'ev': e.ev if e.p['ev_kp'] > 0.0 else None,
                  'stuck': e.stuck_active, 'limit': e.limit_active, 'floor_run': e.floor_run(),
                  'pose_rejected': self.poses.rejected, 'clock': 'monotonic' if self.mono else 'ros',
                  'counts': e.counts, 'f': e.last.get('fm'), 'z': e.last.get('z'), 'r': e.last.get('r'),
                  'tilt_deg': self.last_tilt, 'rate_hz': rate,
                  'armed': None if self.state is None else self.state[2],
                  'msg_age_s': None if ds is None else t - ds[0]}
            if ds is not None:
                d = ds[1]
                st['sensor'] = {'id': list(self.sensor), 'min': d['min'], 'max': d['max'], 'r_raw': d['current'],
                                'type': d['type'], 'signal_quality': d['signal_quality']}
            if self.alt is not None:
                st['bottom_clearance'] = self.alt[1]['bottom_clearance']
                st['bottom_clearance_age_s'] = t - self.alt[0]
            return st

        def publish_tf(self):
            b = self.est.floor()
            if b is not None and math.isfinite(b):
                tf = self.TransformStamped()
                tf.header.stamp = self.get_clock().now().to_msg()
                tf.header.frame_id = self.parent
                tf.child_frame_id = self.child
                tf.transform.translation.z = float(b)
                tf.transform.rotation.w = 1.0
                self.tf_pub.publish(self.TFMessage(transforms=[tf]))
                self.tf_sent = b

        def on_timer(self):
            t = self.now_s()
            st = self.status(t)
            if not st['valid'] and st['reason'] == '' and st['gap_s'] is not None:
                st['reason'] = 'no rangefinder sample for %.1f s' % st['gap_s']
            self.publish_tf()
            out = self.String()
            out.data = status_json(st)
            self.status_pub.publish(out)

    rclpy.init(args=args)
    node = FloorFrame()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


def _nan_to_none(x):
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, dict):
        return {k: _nan_to_none(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_nan_to_none(v) for v in x]
    return x


def status_json(st):
    """Strict JSON (NaN/inf -> null), so drone.py's json.loads always gets numbers or null."""
    return json.dumps(_nan_to_none(st), allow_nan=False, default=str)


if __name__ == '__main__':
    main()
