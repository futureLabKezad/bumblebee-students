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

"""
drone.py -- core flight library for Bumblebee drone (ROS2).

All service clients, navigation helpers, and safety utilities live here.
Import this file in any flight script instead of duplicating boilerplate.

Quick start:
    import sys
    sys.path.insert(0, '/home/lb/ros2_ws/src/bumblebee/examples')
    import drone

    drone.check_aruco()
    drone.takeoff(1.0)
    drone.fly_to(x=0, y=1.88, z=1)
    drone.fly_to(x=0, y=0,    z=1)
    drone.safe_land(x=0, y=0)

LED strip control (I2C -> ATtiny slave at 0x30):
    drone.set_led(drone.LED_3, 5, 0, 0, 100)   # strip 3, pixel 5, blue
    drone.set_led(drone.STRIP_ALL, drone.LED_ALL, 255, 0, 0)  # all red
    drone.led_off()                             # all off

Servo control (standard servo, VSG connector 2):
    drone.set_servo_angle(0)    # min angle
    drone.set_servo_angle(128)  # center
    drone.set_servo_angle(255)  # max angle

Wheel module (continuous servo / ESC, wheel VSG connector):
    drone.set_servo_speed(128)  # stop (neutral)
    drone.set_servo_speed(160)  # slow forward
    drone.set_servo_speed(20)   # slow reverse
    drone.set_servo_speed(255)  # full forward
    drone.set_servo_speed(0)    # full reverse

    t_dc, t_main = drone.read_temperature()  # read board temperatures (°C)
"""

import atexit
import contextlib
import json   # r2jv11m3fl: /floor_frame/status is JSON
import math
import os
import signal
import subprocess
import sys
import time
import threading

try:
    import smbus2 as _smbus2
    _SMBUS2_OK = True
except ImportError:
    _SMBUS2_OK = False

# ROS2 imports are deferred to _init() so LED functions work without
# sourcing the ROS2 environment (e.g. python3 led_strip.py).
rclpy      = None
Node       = None
srv        = None
Trigger    = None
CommandBool = None
SetMode    = None
ParamSetV2     = None
ParamPull      = None
ParameterValue = None
ParameterType  = None
MarkerArray    = None
Int32          = None
Bool           = None
PlayTuneV2     = None
State          = None
BatteryState   = None
GetParameters  = None
QoSProfile        = None
ReliabilityPolicy = None
DurabilityPolicy  = None
PoseWithCovarianceStamped = None   # r2f (T35): vision watchdog subscription to /mavros/mavros/pose_cov
String = None   # r2jv11m3fl: /floor_frame/status (std_msgs/String, JSON)


def _ros2_import():
    """Import ROS2 modules on first flight call."""
    global rclpy, Node, srv, Trigger, CommandBool, SetMode
    global ParamSetV2, ParamPull, ParameterValue, ParameterType, MarkerArray, Int32, Bool
    global GetParameters
    global PlayTuneV2
    global State, BatteryState, QoSProfile, ReliabilityPolicy, DurabilityPolicy
    global RCIn, Mavlink   # pg1 (30.11): pilot guard
    global PoseWithCovarianceStamped   # r2f (T35)
    global String   # r2jv11m3fl
    if rclpy is not None:
        return
    import rclpy as _rclpy
    from rclpy.node import Node as _Node
    from bumblebee import srv as _srv
    from std_srvs.srv import Trigger as _Trigger
    from mavros_msgs.srv import CommandBool as _CB, SetMode as _SM, ParamSetV2 as _PS, ParamPull as _PP
    from rcl_interfaces.msg import ParameterValue as _PV, ParameterType as _PT
    from rcl_interfaces.srv import GetParameters as _GP
    from aruco_pose.msg import MarkerArray as _MA
    from std_msgs.msg import Int32 as _I32, Bool as _BO
    from mavros_msgs.msg import State as _State
    from mavros_msgs.msg import RCIn as _RCIn   # pg1
    from mavros_msgs.msg import Mavlink as _Mavlink   # pg1c
    from sensor_msgs.msg import BatteryState as _BatteryState
    from geometry_msgs.msg import PoseWithCovarianceStamped as _PWCS_vpe   # r2f (T35)
    from rclpy.qos import (QoSProfile as _QoSP,
                           QoSReliabilityPolicy as _RP,
                           QoSDurabilityPolicy as _DP)
    State        = _State
    RCIn         = _RCIn   # pg1
    Mavlink      = _Mavlink   # pg1c
    BatteryState = _BatteryState
    PoseWithCovarianceStamped = _PWCS_vpe
    from std_msgs.msg import String as _String   # r2jv11m3fl
    String = _String
    QoSProfile        = _QoSP
    ReliabilityPolicy = _RP
    DurabilityPolicy  = _DP
    rclpy       = _rclpy
    Node        = _Node
    srv         = _srv
    Trigger     = _Trigger
    CommandBool = _CB
    SetMode     = _SM
    ParamSetV2  = _PS
    ParamPull   = _PP
    GetParameters = _GP
    ParameterValue = _PV
    ParameterType  = _PT
    MarkerArray = _MA
    Int32       = _I32
    Bool        = _BO
    # PlayTuneV2 lives in mavros_msgs but older MAVROS builds may lack it.
    # Keep the import optional so the rest of the API stays usable.
    try:
        from mavros_msgs.msg import PlayTuneV2 as _PTV2
        globals()['PlayTuneV2'] = _PTV2
    except ImportError:
        globals()['PlayTuneV2'] = None

# ---------------------------------------------------------------------------
# LED strip constants  (ATtiny PA-pin indices used in I2C protocol)
# ---------------------------------------------------------------------------

LED_1    = 0   # PA0
LED_2    = 5   # PA5
LED_3    = 1   # PA1
LED_4    = 3   # PA3
LED_5    = 2   # PA2
LED_6    = 4   # PA4
LED_ALL  = 255  # all pixels in a strip
STRIP_ALL = 255  # all strips

_I2C_ADDR = 0x30  # ATtiny slave address
_REG_LED   = 0x04  # set LED command
_REG_SERVO = 0x01  # servo angle command
_REG_SPEED = 0x02  # wheel speed command
_REG_TEMP  = 0x03  # temperature request command

# ---------------------------------------------------------------------------
# Buzzer / PX4 PLAY_TUNE_V2 constants and presets
# ---------------------------------------------------------------------------
#
# Tunes are sent to /mavros/play_tune (mavros_msgs/PlayTuneV2). PX4 supports
# two encodings; we default to the simpler QBASIC one. The MAVLink
# PLAY_TUNE_V2 message hard-caps the tune string at 230 chars -- presets
# below stay well inside that limit.

TUNE_FORMAT_QBASIC = 1   # PlayTuneV2.QBASIC1_1
TUNE_FORMAT_MML    = 2   # PlayTuneV2.MML_MODERN

# Short notification tunes
TUNE_BEEP   = 'MFT200L32O5C'                       # ~0.1s beep
TUNE_OK     = 'MFT180L8O5CEG'                      # major triad C-E-G
TUNE_ERROR  = 'MFT180L8O5GEC<G'                    # descending minor motif
TUNE_NOTIFY = 'MFT180L8O5E4C4'                     # two-tone ding-dong
TUNE_ARMING = 'MFT180L8O4G4O5C4'                   # ready chirp

# Event tunes (call via play_sound('victory'), etc.)
TUNE_VICTORY   = 'MFT180L8O5CEGO6CL4C'          # rising fanfare -> high C
TUNE_FAIL      = 'MFT160L8O5C<L4AL8GL2<F'       # sad descending "wah"
TUNE_TAKEOFF   = 'MFT200L16O4CEGO5CEGO6C'       # quick rising run on lift-off
TUNE_LAND      = 'MFT200L16O6CO5GECO4GEC'       # mirror descending run on land
TUNE_WARN      = 'MFT200L16O5AP16AP16A'         # three urgent chirps
TUNE_COUNTDOWN = 'MFT160L8O5CP8CP8CP4O6C'       # 3-2-1-go ticks
TUNE_STARTUP   = 'MFT180L16O4CO5CO4GO5EC'       # boot/ready jingle

# Recognisable melodies (first phrase of each, QBASIC encoding)
TUNE_IMPERIAL_MARCH = 'MFT120L4O4GGGL8E<L16B>L4GL8E<L16B>L2G'
TUNE_MARIO          = 'MFT200L8O5EEP8EP8CEP8GP8P4<GP4'
TUNE_TETRIS         = 'MFT160L4O5EL8BL8>CL4DL8>CL8<BL4AL8AL8>CL4EL8DL8>C'

_i2c_bus = None

# Cross-process lock serializing all ATtiny 0x30 I2C access. notify_manager,
# wheel_rc and servo_rc each run these writers in a SEPARATE process; without a
# shared lock their transactions interleave on the same slave, and the ATtiny's
# clock-stretching can wedge the RP1 I2C bus (writers stuck in kernel D-state) --
# the exact failure the boot-time i2c_recover.sh works around. flock is released
# by the OS if the holder dies (no deadlock), and the 40 ms I2C_TIMEOUT ioctl in
# _led_init caps any single stuck transaction.
_I2C_LOCK_FILE = '/tmp/i2c_bus.lock'
_i2c_lock_fd = None
_I2C_LOCK_TIMEOUT_S = 2.0   # pg1h (A-15): the longest wait for the lock; then TimeoutError (an OSError, like a bus error)


@contextlib.contextmanager
def _i2c_lock():
    """Serialize an I2C transaction across all processes that import drone."""
    global _i2c_lock_fd
    import fcntl
    if _i2c_lock_fd is None:
        _i2c_lock_fd = os.open(_I2C_LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o666)
    # pg1h (A-15): a holder stuck in the kernel (RP1 bus wedged, D-state) no longer hangs this caller forever -- e.g. the
    # mission broker's only thread in flight: after _I2C_LOCK_TIMEOUT_S a TimeoutError is raised (callers that already
    # catch the OSError of a bus error catch it too)
    deadline = time.monotonic() + _I2C_LOCK_TIMEOUT_S
    while True:
        try:
            fcntl.flock(_i2c_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise TimeoutError('I2C bus lock %s busy for %.1f s (another process stuck in an I2C write?)'
                                   % (_I2C_LOCK_FILE, _I2C_LOCK_TIMEOUT_S))
            time.sleep(0.005)
    try:
        yield
    finally:
        try:
            fcntl.flock(_i2c_lock_fd, fcntl.LOCK_UN)
        except OSError:
            pass


def _led_init():
    """Lazy-open I2C bus 1 with a short per-transaction timeout."""
    global _i2c_bus
    if _i2c_bus is not None:
        return
    if not _SMBUS2_OK:
        raise RuntimeError('smbus2 not installed -- run: pip3 install smbus2')
    import fcntl
    _i2c_bus = _smbus2.SMBus(1)
    # I2C_TIMEOUT (0x0702): cap each transaction at N jiffies.
    # Ubuntu HZ=250 -> 1 jiffy = 4ms; 10 jiffies = 40ms.
    # This prevents the RP1 I2C driver from blocking forever when
    # the ATtiny slave is busy / clock-stretching.
    try:
        fcntl.ioctl(_i2c_bus.fd, 0x0702, 10)
    except OSError:
        pass  # driver may ignore it; we still get Python TimeoutError


def _i2c_write_block(reg, data):
    """Write a block of bytes over I2C, reopening the bus on error."""
    global _i2c_bus
    with _i2c_lock():
        for attempt in range(2):
            try:
                _i2c_bus.write_i2c_block_data(_I2C_ADDR, reg, data)
                return
            except OSError:
                if attempt == 0:
                    # Bus error -- close and reopen
                    try:
                        _i2c_bus.close()
                    except Exception:
                        pass
                    _i2c_bus = None
                    time.sleep(0.01)
                    _led_init()
                else:
                    raise


def _i2c_write_byte(reg, value):
    """Write a single byte over I2C, reopening the bus on error."""
    global _i2c_bus
    with _i2c_lock():
        for attempt in range(2):
            try:
                _i2c_bus.write_byte_data(_I2C_ADDR, reg, value)
                return
            except OSError:
                if attempt == 0:
                    try:
                        _i2c_bus.close()
                    except Exception:
                        pass
                    _i2c_bus = None
                    time.sleep(0.01)
                    _led_init()
                else:
                    raise


def set_led(strip, led, r, g, b):
    """
    Set color of one LED or a whole strip via I2C.

    Args:
        strip  -- strip index (LED_1..LED_6) or STRIP_ALL (255) for all strips
        led    -- pixel index within strip (0-10) or LED_ALL (255) for all pixels
        r,g,b  -- brightness 0-255
    """
    _led_init()
    _i2c_write_block(_REG_LED, [strip & 0xFF, led & 0xFF,
                                r & 0xFF, g & 0xFF, b & 0xFF])
    time.sleep(0.010)


def led_off():
    """Turn off all LED strips."""
    set_led(STRIP_ALL, LED_ALL, 0, 0, 0)


# Lock file used to pause led_default.py while another script controls LEDs.
_LED_BUSY_FILE = '/tmp/led_busy'


def led_take_control():
    """
    Pause led_default.py and take exclusive LED control.

    Creates /tmp/led_busy. led_default.py polls this file and waits
    while it exists. Call led_release_control() when done.
    """
    open(_LED_BUSY_FILE, 'w').close()
    time.sleep(0.4)  # give led_default one poll cycle to stop


def led_release_control():
    """
    Release LED control back to led_default.py.

    Removes /tmp/led_busy so led_default.py resumes its pattern.
    """
    try:
        os.remove(_LED_BUSY_FILE)
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------------------
# High-level LED animations
# ---------------------------------------------------------------------------
#
# These are blocking helpers: each runs for `duration` seconds and then
# returns. By default (manage_control=True) they take the /tmp/led_busy lock
# on entry so notify_manager pauses its background pattern, and release it on
# exit (in a finally), after which notify_manager resumes on its own.
#
# Only one writer touches the I2C bus (0x30) at a time -- there are no
# background timers/threads here, which keeps the bus safe.
#
# Frame period; the ATtiny write itself already sleeps ~10 ms (see set_led).
_LED_FRAME = 0.05

# Approximate ring order of the 6 strips around the airframe, used by
# led_rotate / led_wipe: front-L -> body-L -> rear-L -> rear-R -> body-R ->
# front-R.
LED_RING = [LED_2, LED_4, LED_1, LED_3, LED_5, LED_6]


def _hue_to_rgb(h):
    """Convert hue (0-359 degrees) to (r, g, b) at full saturation/value."""
    h = h % 360
    sector = int(h // 60)
    frac = (h % 60) / 60.0
    tbl = [
        (255, int(255 * frac), 0),
        (int(255 * (1 - frac)), 255, 0),
        (0, 255, int(255 * frac)),
        (0, int(255 * (1 - frac)), 255),
        (int(255 * frac), 0, 255),
        (255, 0, int(255 * (1 - frac))),
    ]
    return tbl[sector]


@contextlib.contextmanager
def _led_session(manage_control):
    """Optionally take/release the /tmp/led_busy lock around an animation."""
    if manage_control:
        led_take_control()
    try:
        yield
    finally:
        if manage_control:
            led_off()
            led_release_control()


def led_solid(r, g, b, duration=None, strip=STRIP_ALL, manage_control=True):
    """
    Fill `strip` (default all) with a solid color.

    duration=None  -- set the color and HOLD it. When manage_control=True the
                      /tmp/led_busy lock is taken and NOT released, so
                      notify_manager stays paused until you call led_off() or
                      led_release_control() (or another effect). Use this for a
                      persistent color.
    duration=<sec> -- hold the color for that long, then release control and
                      let notify_manager resume.
    """
    if duration is None:
        if manage_control:
            led_take_control()
        set_led(strip, LED_ALL, r, g, b)
        return
    with _led_session(manage_control):
        set_led(strip, LED_ALL, r, g, b)
        t0 = time.monotonic()
        while time.monotonic() - t0 < duration:
            time.sleep(_LED_FRAME)


def led_blink(r, g, b, freq=4.0, duration=3.0, strip=STRIP_ALL, manage_control=True):
    """Blink a color on/off at `freq` Hz for `duration` seconds."""
    with _led_session(manage_control):
        t0 = time.monotonic()
        while time.monotonic() - t0 < duration:
            on = int((time.monotonic() - t0) * freq * 2) % 2 == 0
            if on:
                set_led(strip, LED_ALL, r, g, b)
            else:
                set_led(strip, LED_ALL, 0, 0, 0)
            time.sleep(_LED_FRAME)


def led_strobe(r, g, b, freq=8.0, duration=3.0, strip=STRIP_ALL, manage_control=True):
    """Fast strobe -- same as led_blink but defaults to ~8 Hz (alarm look)."""
    led_blink(r, g, b, freq=freq, duration=duration, strip=strip,
              manage_control=manage_control)


def led_breathe(r, g, b, period=2.0, duration=4.0, min_b=0.1, max_b=1.0,
                strip=STRIP_ALL, manage_control=True):
    """Smooth sine "breathing" between min_b and max_b brightness."""
    w = 2.0 * math.pi / max(period, 1e-3)
    span = max_b - min_b
    with _led_session(manage_control):
        t0 = time.monotonic()
        while time.monotonic() - t0 < duration:
            t = time.monotonic() - t0
            br = min_b + span * (0.5 + 0.5 * math.sin(w * t))
            set_led(strip, LED_ALL, int(r * br), int(g * br), int(b * br))
            time.sleep(_LED_FRAME)


def led_pulse(r, g, b, freq=6.0, duration=3.0, strip=STRIP_ALL, manage_control=True):
    """Quick pulse -- breathing at a higher rate (ArUco-search look)."""
    led_breathe(r, g, b, period=1.0 / max(freq, 1e-3), duration=duration,
                min_b=0.2, max_b=1.0, strip=strip, manage_control=manage_control)


def led_rainbow(duration=5.0, step=6, brightness=0.4, strip=STRIP_ALL,
                manage_control=True):
    """Cycle a full-hue rainbow across `strip` for `duration` seconds."""
    with _led_session(manage_control):
        hue = 0
        t0 = time.monotonic()
        while time.monotonic() - t0 < duration:
            r, g, b = _hue_to_rgb(hue)
            set_led(strip, LED_ALL, int(r * brightness),
                    int(g * brightness), int(b * brightness))
            hue = (hue + step) % 360
            time.sleep(_LED_FRAME)


def led_rotate(r, g, b, duration=4.0, speed=6.0, trail=True, manage_control=True):
    """
    Rotate a single bright strip (a "beacon") around the 6-strip ring.

    speed -- strips advanced per second.
    trail -- if True, the previous strip glows dim for a comet-tail look.
    """
    ring = LED_RING
    n = len(ring)
    tr = (int(r * 0.3), int(g * 0.3), int(b * 0.3))
    with _led_session(manage_control):
        prev = -1
        t0 = time.monotonic()
        while time.monotonic() - t0 < duration:
            pos = int((time.monotonic() - t0) * speed) % n
            if pos != prev:
                prev = pos
                for i, st in enumerate(ring):
                    if i == pos:
                        set_led(st, LED_ALL, r, g, b)
                    elif trail and i == (pos - 1) % n:
                        set_led(st, LED_ALL, *tr)
                    else:
                        set_led(st, LED_ALL, 0, 0, 0)
            time.sleep(_LED_FRAME)


def led_wipe(r, g, b, duration=2.0, manage_control=True):
    """Fill the strips one by one along the ring (a "color wipe")."""
    ring = LED_RING
    n = len(ring)
    hold = max(duration, 0.0) / n
    with _led_session(manage_control):
        for st in ring:
            set_led(st, LED_ALL, r, g, b)
            time.sleep(hold)


def set_servo_angle(angle):
    """
    Set servo angle.

    Args:
        angle -- 0-255 (0 = full left, 128 = center, 255 = full right)
    """
    _led_init()
    _i2c_write_byte(_REG_SERVO, angle & 0xFF)
    time.sleep(0.02)


def set_servo_speed(speed):
    """
    Set wheel motor speed.

    Args:
        speed -- 0-255 (0 = max backward, 128 = stop, 255 = max forward)
    """
    _led_init()
    _i2c_write_byte(_REG_SPEED, speed & 0xFF)
    time.sleep(0.02)


def read_temperature():
    """
    Read temperatures from both on-board sensors.

    Returns:
        (t_dc, t_main) tuple in Celsius, or None on error.
    """
    _led_init()
    try:
        with _i2c_lock():
            _i2c_bus.write_byte(_I2C_ADDR, _REG_TEMP)
            time.sleep(0.05)
            data = _i2c_bus.read_i2c_block_data(_I2C_ADDR, 0, 2)
        t_dc, t_main = data[0], data[1]
        print('Temp: DC=%d°C  MAIN=%d°C' % (t_dc, t_main))
        return t_dc, t_main
    except Exception as e:
        print('Temp read error: ' + str(e))
        return None


# ---------------------------------------------------------------------------
# Module-level state
# ---------------------------------------------------------------------------

_initialized = False
_node = None
_executor = None
_spin_thread = None

# Service client handles -- populated by _init()
_get_telemetry_client = None
_navigate_client      = None
_land_client          = None
_arming_client        = None
_set_mode_client      = None
_gate_param_client    = None  # /vpe_fix/set_param -- sole channel for PX4 param writes
_param_pull_client    = None  # /mavros/mavros/pull -- nudge MAVROS to re-emit ParameterEvent stream so gate cache can backfill missing PX4 params
_param_get_client     = None  # /mavros/mavros/get_parameters -- read PX4 params straight from MAVROS (check_flight_profile)
_play_tune_pub        = None  # /mavros/play_tune -- created lazily on first play_tune() call

# ArUco quality signals from /aruco_detect/{markers_used,yaw_locked}.
# Updated by background subscriptions in _init(). Used by preflight gates.
_aruco_markers_used      = 0
_aruco_markers_used_time = None  # time.monotonic() of last update
# Last time markers_used was >= 1. The topic streams ~6 Hz with value 0 when
# frames are dropped (reproj-error gate), so _aruco_markers_used_time alone
# cannot detect "camera alive but no usable markers".
_aruco_markers_pos_time  = None
# r2f (T35): vision watchdogs count only NEW poses vpe_fix actually published on /mavros/mavros/pose_cov.
# Raw markers_used frames that vpe_fix rejected (false detections) no longer extend vision.
_vpe_pose_time = None   # time.monotonic() of the last NEW vpe_fix pose
_vpe_pose_last = None   # (x, y, z, qx, qy, qz, qw) of that pose; vpe_fix repeats it for up to 0.5 s, a repeat does not count
# r2g (S4): time.monotonic() when drone.py first saw this flight armed (/mavros/state); cleared on the disarm edge.
# Until the first vpe_fix pose, the watchdogs count "no vision" from it.
_vision_arm_t = None
# r2h (W): the same two moments as watchdog stamps on simple_offboard's hold clock (_wd_stamp()); vision_pose_age()
# keeps time.monotonic(). The vision watchdog is looked at every _VISION_WD_PERIOD s inside navigate_wait's wait.
_vpe_pose_wd = None
_vision_arm_wd = None
_VISION_WD_PERIOD = 0.1
_aruco_yaw_locked        = False
_aruco_yaw_locked_last_true_time = None  # rclpy Time of last True observation

# Cached FCU status from cheap background subscriptions (/mavros/state,
# /mavros/battery). Lets lightweight consumers (notify_manager) read
# connection/mode/battery WITHOUT the heavy /get_telemetry service call, which
# does TF lookups and stalls under CPU load -- a stall there used to surface as
# a false "FCU lost" -> red ERROR strobe on the LEDs.
_fcu_state_msg   = None   # latest mavros_msgs/State
# pg1 (30.11.2026, owner: «"Стоп" не должен командовать, если управление у пилота»): pilot guard state.
# MAVROS reports the FCU mode once per PX4 HEARTBEAT, so a cached State can be up to one HEARTBEAT period old (1 s; 0.25 s with
# drone_pkg_hb4: «mavlink stream ... HEARTBEAT -r 4»). pilot_has_control() therefore waits for a State received after it was called,
# and also looks at the RC input (RC_CHANNELS -> /mavros/rc/in) that is newer than that State.
RCIn = None
Mavlink = None
_fcu_state_seq = 0          # number of /mavros/state messages received
_rc_msg = None              # latest RC channels (object with .channels): RC_CHANNELS from /uas1/mavlink_source or /mavros/rc/in
PILOT_RC_FRESH_S = 0.6      # RC older than this counts as "no RC" (e6b1: RC_CHANNELS ~5.5 Hz in /uas1/mavlink_source, 27.11)
RC_CHANNELS_ID = 65         # MAVLink RC_CHANNELS: time_boot_ms u32, chan1..18 u16, chancount u8, rssi u8 (42 bytes)
_rc_time = None             # time.monotonic() of it
_rc_arm_base = None         # RC channels at the arming edge of this flight (mode switch and throttle reference)
PILOT_GUARD_WAIT_S = 2.5    # longest wait for a fresh State; none -> nothing is commanded (pg1e: 1.3 -> 2.5 s, review 30.11:
                            # at HEARTBEAT 1 Hz one lost HEARTBEAT = 2 s without a State; the Pi's own landing must still go)
PILOT_RC_STICK_US = 150     # 30 % of the 500 us half range = COM_RC_STICK_OV 30 (e6b1, 25.11)
PILOT_RC_MODE_CH = 6        # RC_MAP_FLTMODE (e6b1, 25.11)
PILOT_RC_KILL_CH = 8        # RC_MAP_KILL_SW (e6b1, 25.11)
PILOT_RC_SWITCH_US = 100    # a mode switch that moved more than this from its arming position
# pg1f (04.12.2026): notify_manager.py and wifi_manager.py import this module only for LEDs, tunes and the FCU status; they never
# command flight. _init() used to subscribe them, too, to /uas1/mavlink_source (~370 msg/s, each one parsed in Python): on e6b1
# that cost about 40 % of a CPU core in each service (04.12). They do not get that subscription any more. Every other program
# (flight scripts, bb_mission) is unchanged. A process without it has no RC cache: pilot_has_control() then decides on the fresh
# FCU state only and says "no fresh RC", as pg1c already does when the transmitter is off.
# Only these two files, by the exact string systemd starts them with (no abspath: it raises when the working directory is gone):
# a program with the same file name elsewhere keeps the RC stream.
RC_STREAM_OFF_FOR = ('/home/lb/ros2_ws/src/bumblebee/scripts/notify_manager.py', '/home/lb/ros2_ws/src/bumblebee/scripts/wifi_manager.py')
RC_STREAM = not (getattr(sys, 'argv', None) and sys.argv[0] in RC_STREAM_OFF_FOR)
_fcu_state_time  = None   # time.monotonic() of last State msg (immune to clock steps)
_battery_msg     = None   # latest sensor_msgs/BatteryState
_battery_time    = None   # time.monotonic() of last BatteryState msg

# Pilot wins (A4, 2026-10-13): the Pi never overrides a mode the pilot (RC)
# or a PX4 failsafe chose. Flight calls first wait up to this long for a
# fresh FCU state (the latched /mavros/state arrives shortly after _init());
# without one they refuse instead of guessing.
_FCU_STATE_WAIT = 2.0

# Map z of base_link recorded right before the Pi arms the drone through
# navigate(auto_arm=True), i.e. the floor of this flight (A7). Reference for
# the below-floor guard in navigate_wait and the landed check in arming(False);
# None until this script arms (then 0.0 is used: map z=0 is the resting
# base_link height, see DRONE_REST_Z_OFFSET). Cleared on the disarm edge.
_arm_ref_z = None
# _arm_ref_z of the last arm, kept after the disarm: safe_land's touchdown
# reference when the vehicle is already disarmed (e.g. on a platform after a
# ground-hold DISARM). Replaced at the next arm.
_last_arm_ref_z = None

# simple_offboard's takeoff ground hold (s7fix): after navigate(auto_arm=True)
# armed the drone from the ground, the setpoint stays below the vehicle for
# arm_settle_time (1.5 s) and a /land still disarms it up to 1 s later on a
# climb. Within this window the guards land through /land; later, in flight,
# they switch to AUTO.LAND at once as before. Measured on simple_offboard's
# clock (_hold_now).
_TAKEOFF_HOLD_S = 2.5
_auto_arm_ok_t = None   # _hold_now() of that arm; cleared on the disarm edge

# True once drone.py itself landed the armed vehicle from OFFBOARD (a
# navigate_wait guard, or the AUTO.LAND fallback of a guard or safe_land);
# cleared on the disarm edge or when the mode leaves AUTO.LAND. Only the
# wording depends on it: that landing is this script's, so messages do not
# blame the pilot.
_own_auto_land = False

# arming(False) counts the drone as landed within these limits (the same
# band safe_land uses to confirm touchdown).
_LANDED_DZ = 0.20   # m, |z - height at arm|
_LANDED_VZ = 0.10   # m/s, |vz|

# Set to True when Ctrl+C is pressed -- navigate_wait checks this each loop
should_land = False

# Set to True when navigate_wait aborts on vision loss / stale telemetry.
# safe_land checks it to skip the blind precision approach.
_vision_abort = False

# Path to the active ArUco map file read by the aruco_map node
MAP_FILE = '/home/lb/ros2_ws/src/aruco_pose/map/map.txt'

# Height of base_link above the marker plane when the drone rests on
# the floor. Calibrated for drone .3 (2026-05-12). Used by set_aruco_map
# to shift the map's z=0 plane up to the resting base_link altitude, so
# safe_land's `if t.z < 0.20` check fires when the drone is on the floor.
DRONE_REST_Z_OFFSET = 0.32

# r2jv11m3fl (25.11.2026): height above the floor by the rangefinder. floor_frame.py publishes the static TF
# map -> floor (z only: the floor under the drone in EKF z, from the raw DISTANCE_SENSOR) and /floor_frame/status.
# With the floor hold on (default) a takeoff from the ground needs a fresh, valid floor (refused otherwise: no
# motors start) and engages it: _floor_ref = z_map - z_floor at that moment, kept for this process. From then on
# navigate() sends 'map' (and '' and 'body') requests in the 'floor' frame (z - _floor_ref), so simple_offboard
# (unchanged) re-transforms the z setpoint 30 times a second against the floor and baro drift of EKF z no longer
# moves the drone; get_telemetry() for 'map' (and '') returns z_floor + _floor_ref: "map pinned to the floor",
# equal to map z at the engagement, then without the drift -- the z guards, _arm_ref_z, safe_land and the mission
# server keep working on the same numbers. In flight: floor_frame silent > 1.5 s -> land; rangefinder invalid:
# up to 3 s the last floor is held (simple_offboard keeps the static TF), longer -> land.
# BB_FLOOR_HOLD=0: exactly the old behaviour (no subscription, the old requests).
FLOOR_HOLD = os.environ.get('BB_FLOOR_HOLD', '1').strip() != '0'
FLOOR_FRAME = 'floor'
FLOOR_STATUS_TOPIC = '/floor_frame/status'
_FLOOR_STATUS_MAX_AGE = 1.5    # s: an older status = floor_frame down or hung: takeoff refused, in flight land
_FLOOR_STATUS_WARN_AGE = 0.5   # s: older than this: one warning
_FLOOR_GAP_MAX = 3.0           # s: rangefinder invalid longer than this in flight -> land
_floor_ref = None              # z_map - z_floor at the engagement (the first takeoff); kept for the process
_floor_status = None           # last /floor_frame/status (dict)
_floor_status_time = None      # time.monotonic() of its receipt
_floor_target_sent = None      # r2jv11m3fl3b: (x, y, z) in the floor frame of the last request rewritten to it
_FLOOR_TARGET_TOL = 0.1        # m: navigate_target is the new target when its distance agrees this well
_FLOOR_TARGET_WAIT = 0.3       # s: one navigate_wait sample waits at most this for the new navigate_target
_FLOOR_TARGET_MIN_AGE = 0.1    # s (r2jv11m3fl3c, М1): navigate_target is checked only this long after the reply
_FLOOR_WATCH_PERIOD = 0.2      # s (r2jv11m3fl3c, В2): the background floor check while armed in OFFBOARD
_floor_landing = False         # r2jv11m3fl3c: a floor-loss landing was asked in this flight (cleared on disarm)
_floor_land_lock = threading.Lock()
_floor_watch_timer = None      # r2jv11m3fl3c: the watcher's timer (False: none in the unit tests' fake node)


# pg1h (15.12.2026, code audit 12-15.12: audit_shmel_code_20261212/ОТЧЁТ.md, ПЛАН_ИСПРАВЛЕНИЙ.md step 3) ----------------------
class FlightStop(SystemExit):
    """pg1h: drone.py ends the flight program (pg1g: a bare sys.exit). A subclass of SystemExit on purpose: an
    `except Exception` in a flight script or in the mission broker's request handler must not swallow it and fly on after
    a fall or the pilot's kill switch. The exit status stays the old one; str(e) / e.reason say why."""

    def __init__(self, code, reason):
        SystemExit.__init__(self, code)
        self.reason = reason

    def __str__(self):
        return self.reason


class LandingNotConfirmed(FlightStop):
    """pg1h (A-14): safe_land could not confirm the landing: a disarm high above the height at arm (a fall, code 2) or
    no touchdown within its timeout (code 3). pg1g called sys.exit(2) / sys.exit(3) there."""


class KillSwitchStop(FlightStop):
    """pg1h (A-06): the pilot's kill switch (RC CH8 > 1700) in this flight: the Pi released the vehicle (/release: no
    more setpoints) and the program ends (code 4)."""


_FLOOR_LAND_RETRY_S = 2.0      # pg1h (A-03): a floor-loss landing not confirmed yet is asked again this often
_FLOOR_LAND_CONFIRM_S = 1.5    # pg1h (A-03): how long one attempt waits for AUTO.LAND or the disarm in /mavros/state
_floor_land_pending = None     # pg1h (A-03): why a floor-loss landing was asked in this flight (cleared on disarm)
_floor_land_try_t = None       # pg1h (A-03): time.monotonic() of the last attempt (cleared on disarm)
_floor_land_busy = False       # pg1h (A-03): an attempt runs now (the floor watcher and navigate_wait share it)
_flight_seq = 0                # pg1h (A-03, review Н1): disarm edges seen; an attempt confirms only its own flight
FLOOR_LOST_REFUSAL = 'navigate refused: floor hold lost: '   # pg1h (A-03): navigate() sends no new target then
_commanded = False             # pg1h (A-06): this process called navigate() (a flight program, not a service)
_kill_seen = None              # pg1h (A-06): e.g. 'kill switch CH8=1999' once seen armed in this flight; cleared on disarm
_kill_lock = threading.Lock()
_kill_thread = None            # pg1h (A-06): the /release thread of this flight
_kill_release_report = None    # pg1h (A-06): what /release answered
_release_client = None         # pg1h (A-06): simple_offboard's /release (std_srvs/Trigger), created on first use
RELEASE_SERVICE = '/release'
PILOT_RC_KILL_US = 1700        # pg1h (A-06): CH8 above this = kill switch on (the threshold _rc_takeover uses)
_fcu_armed_link_up = None      # pg1h (A-08): `armed` of the last /mavros/state with the FCU link up (None: none yet)
_LEASE_SUB_WAIT_S = 3.0        # pg1h (A-01): how long a takeoff waits for simple_offboard's script-lease subscription
_last_map_target_z = None      # pg1i (A-02): z of the last accepted navigate_wait target in 'map' (None: unknown; cleared on disarm)


def _call(client, req, timeout=5.0, wait=None):
    """Synchronous service call helper (wait: service readiness limit, default timeout)."""
    if not client.wait_for_service(timeout_sec=timeout if wait is None else wait):
        raise Exception('Service %s not available' % client.srv_name)
    result = client.call(req, timeout_sec=timeout)
    if result is None:
        raise Exception('Service %s timed out' % client.srv_name)
    return result


def _cancel_land():
    """/land for a cancelled takeoff; never raises. Returns '/land: <reply>' or why it failed."""
    try:
        reply = land()
        if reply.success:
            return '/land: ' + (reply.message or 'landing (AUTO.LAND)')
        report = '/land rejected: ' + reply.message
    except Exception as e:
        report = '/land failed: %s' % e
    _node.get_logger().warn('Takeoff cancel ' + report)
    return report


def _call_auto_arm(req, timeout=45.0):
    """Await takeoff with cancellation from the ordinary calling thread.

    A Ctrl+C (should_land) seen before this returns is never lost (P2): when
    the success reply completed in the same 50 ms poll, simple_offboard has
    committed the takeoff and holds it on the ground (arm_settle_time); /land
    is requested once (none if a cancel /land already went out) and a failure
    is returned that says so and carries the /land reply.
    """
    global _auto_arm_ok_t
    client = _navigate_client
    future = None
    try:
        if not client.wait_for_service(timeout_sec=timeout):
            raise Exception('Service %s not available' % client.srv_name)
        if should_land:
            result = srv.Navigate.Response()
            result.success = False
            result.message = 'navigate cancelled (Ctrl+C), auto_arm not sent'
            return result
        future = client.call_async(req)
        deadline = time.monotonic() + timeout
        last_land_sent = float('-inf')
        land_report = None   # the last cancel /land's reply or error (P2)
        while not future.done():
            current = time.monotonic()
            if should_land and current - last_land_sent >= 2.0:
                last_land_sent = current
                land_report = _cancel_land()
            if time.monotonic() >= deadline:
                try:
                    land()
                except Exception as e:
                    _node.get_logger().warn('Takeoff timeout /land failed: ' + str(e))
                finally:
                    client.remove_pending_request(future)
                raise Exception('Service %s timed out; takeoff cancel requested' % client.srv_name)
            time.sleep(0.05)
        result = future.result()
        if result is None: raise Exception('Service %s returned no takeoff response' % client.srv_name)
        if should_land and result.success:
            # P2: Ctrl+C seen only after the success reply arrived (it may have come
            # a few ms before simple_offboard's commit tick): the takeoff is committed
            # and still held on the ground -> land it, report a cancel
            if land_report is None:
                _auto_arm_ok_t = _hold_now()   # simple_offboard's ground hold runs now
                land_report = _cancel_land()
            result = srv.Navigate.Response()
            result.success = False
            result.message = 'Takeoff cancelled (Ctrl+C seen after simple_offboard committed the takeoff); ' + land_report
            if not (land_report.startswith('/land: ') and 'disarmed' in land_report):
                result.message += '; motors may be running until landed'
            _node.get_logger().warn(result.message)
            return result
        if 'motors may be running' in result.message:
            _node.get_logger().warn(result.message)
        return result
    except KeyboardInterrupt:
        # Never call services in the signal handler; a plain KeyboardInterrupt reaches this thread.
        try:
            land()
        except Exception as e:
            _node.get_logger().warn('Interrupted takeoff /land failed: ' + str(e))
        finally:
            if future is not None: client.remove_pending_request(future)
        raise


def _init():
    """Initialize ROS2 node and service clients. Runs only once."""
    global _initialized, _node, _executor
    global _get_telemetry_client, _navigate_client, _land_client, _release_client
    global _arming_client, _set_mode_client, _gate_param_client, _param_pull_client
    global _param_get_client

    if _initialized:
        return

    _ros2_import()

    # Disable rclcpp's built-in SIGINT handler so it doesn't call rcl_shutdown()
    # when Ctrl+C is pressed -- our custom handler in enable_safe_interrupt() handles it.
    try:
        from rclpy.signals import SignalHandlerOptions
        rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    except (ImportError, AttributeError):
        rclpy.init()
    _node = Node('flight')

    _get_telemetry_client = _node.create_client(srv.GetTelemetry, '/get_telemetry')
    _navigate_client      = _node.create_client(srv.Navigate,     '/navigate')
    _land_client          = _node.create_client(Trigger,          '/land')
    _release_client       = _node.create_client(Trigger,          RELEASE_SERVICE)   # pg1h (A-06): only on the kill switch
    # MAVROS 2.14 (the drone) with launch name='mavros': the __node remap also
    # renames every plugin node, so plugin services live under /mavros/mavros/
    # (same target as simple_offboard's arming remap). /mavros/cmd/arming only
    # exists on MAVROS >= 2.15, and launch remaps do not reach this node.
    _arming_client        = _node.create_client(CommandBool,      '/mavros/mavros/arming')
    _set_mode_client      = _node.create_client(SetMode,          '/mavros/set_mode')
    _gate_param_client    = _node.create_client(srv.SetParam,     '/vpe_fix/set_param')
    _param_pull_client    = _node.create_client(ParamPull,       '/mavros/mavros/pull')
    # The MAVROS param plugin node is renamed to /mavros/mavros (launch
    # mavros_scoped_config.py: -r param:__node:=mavros), so its own
    # GetParameters sits next to /mavros/mavros/pull and answers from
    # MAVROS's parameter table (no /parameter_events stream).
    _param_get_client     = _node.create_client(GetParameters,   '/mavros/mavros/get_parameters')

    # Subscribe to ArUco quality signals so preflight helpers can gate on them.
    def _on_markers_used(msg):
        global _aruco_markers_used, _aruco_markers_used_time, _aruco_markers_pos_time
        _aruco_markers_used = int(msg.data)
        _aruco_markers_used_time = time.monotonic()
        if _aruco_markers_used >= 1:
            _aruco_markers_pos_time = _aruco_markers_used_time

    def _on_yaw_locked(msg):
        global _aruco_yaw_locked, _aruco_yaw_locked_last_true_time
        _aruco_yaw_locked = bool(msg.data)
        if _aruco_yaw_locked:
            _aruco_yaw_locked_last_true_time = _node.get_clock().now()

    _node.create_subscription(Int32, '/aruco_detect/markers_used', _on_markers_used, 10)
    _node.create_subscription(Bool,  '/aruco_detect/yaw_locked',   _on_yaw_locked,   10)

    # r2f (T35): new poses vpe_fix published (vision_pose_age()). BEST_EFFORT like require_vpe_link.
    _vpe_qos = QoSProfile(
        depth=10,
        reliability=ReliabilityPolicy.BEST_EFFORT,
        durability=DurabilityPolicy.VOLATILE)
    _node.create_subscription(PoseWithCovarianceStamped, '/mavros/mavros/pose_cov', _on_vpe_pose, _vpe_qos)

    # Cheap FCU status subscriptions (see get_fcu_status). /mavros/state is
    # RELIABLE + TRANSIENT_LOCAL; /mavros/battery is BEST_EFFORT.
    def _on_battery(msg):
        global _battery_msg, _battery_time
        _battery_msg = msg
        _battery_time = time.monotonic()

    _state_qos = QoSProfile(
        depth=1,
        reliability=ReliabilityPolicy.RELIABLE,
        durability=DurabilityPolicy.TRANSIENT_LOCAL)
    _node.create_subscription(State, '/mavros/state', _on_fcu_state, _state_qos)
    # pg1g (05.12.2026): the launch remaps MAVROS /mavros/rc/in -> /mavros/mavros/in (mavros_scoped_config.py), as it does for arming
    _node.create_subscription(RCIn, '/mavros/mavros/in', _on_rc_in, QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT,
                                                                      durability=DurabilityPolicy.VOLATILE))   # pg1
    # pg1g: no subscription to /uas1/mavlink_source any more (RC comes from /mavros/mavros/in above; ~40 % of a core saved per process).
    # _on_mavlink_source and RC_STREAM stay only for reference and tests.

    _batt_qos = QoSProfile(
        depth=1,
        reliability=ReliabilityPolicy.BEST_EFFORT,
        durability=DurabilityPolicy.VOLATILE)
    _node.create_subscription(BatteryState, '/mavros/battery', _on_battery, _batt_qos)

    # r2jv11m3fl: floor hold status (floor_frame.py); none with BB_FLOOR_HOLD=0
    if FLOOR_HOLD:
        _node.create_subscription(String, FLOOR_STATUS_TOPIC, _on_floor_status, 10)

    # SDK subscriptions and clients share the default mutually exclusive group.
    # Blocking service waits run on the caller's thread, outside these callbacks.
    # Keep the background spin thread and serialize callbacks without a worker pool.
    _executor = rclpy.executors.SingleThreadedExecutor()
    _executor.add_node(_node)
    global _spin_thread
    _spin_thread = threading.Thread(
        target=_executor.spin, name='drone-spin', daemon=False)
    _spin_thread.start()
    # F4 (09.11.2026): Python joins non-daemon threads BEFORE it runs atexit
    # handlers, so with only atexit.register(_shutdown) the spin thread kept
    # the process alive and a finished script hung until Ctrl+C.
    # threading._register_atexit hooks run before that join (Python >= 3.9).
    try:
        threading._register_atexit(_shutdown)
    except Exception:
        pass

    # Clean rclpy shutdown on interpreter exit. Without this, sys.exit() with
    # the executor still spinning makes rmw_fastrtps abort the process with
    # "terminate called without an active exception" / SIGABRT.
    atexit.register(_shutdown)

    _initialized = True


def _shutdown():
    """Tear down rclpy without racing the executor spin-thread.

    Round-2 (2026-05-27) reordered: shut down the executor FIRST (so it stops
    handing callbacks to the spin thread), then join the spin thread, then
    rclpy.shutdown(), then destroy_node(). The previous order called
    rclpy.shutdown() first, which sometimes unblocked the spin thread while
    the executor was still trying to schedule callbacks — leading to
    "cannot schedule new futures after interpreter shutdown" and
    std::terminate aborts from rmw_fastrtps.
    """
    global _initialized, _executor, _node
    if not _initialized:
        return
    _initialized = False
    _stop_detector_wake()   # F1: no wakes after the script ends
    _stop_script_lease()    # T25: armed in OFFBOARD after this -> simple_offboard lands
    try:
        if _executor is not None:
            _executor.shutdown(timeout_sec=2.0)
    except Exception:
        pass
    try:
        if _spin_thread is not None and _spin_thread.is_alive():
            _spin_thread.join(timeout=2.0)
    except Exception:
        pass
    try:
        if rclpy is not None and rclpy.ok():
            rclpy.shutdown()
    except Exception:
        pass
    try:
        if _node is not None:
            _node.destroy_node()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Public service wrappers (mirror ROS1 ServiceProxy call interface)
# ---------------------------------------------------------------------------

def get_telemetry(**kwargs):
    _init()
    req = srv.GetTelemetry.Request()
    for k, v in kwargs.items():
        setattr(req, k, v)
    # r2jv11m3fl: once the floor is engaged, 'map' (and the default frame) is read through the floor frame:
    # z = z_floor + _floor_ref, "map pinned to the floor" (see FLOOR_HOLD); NaN stays NaN
    ref = _floor_ref
    if ref is not None and FLOOR_HOLD and req.frame_id in ('', 'map'):
        req.frame_id = FLOOR_FRAME
        res = _call(_get_telemetry_client, req)
        res.z = res.z + ref
        return res
    return _call(_get_telemetry_client, req)


# 0xFFFF mV: PX4 "unknown voltage" sentinel that MAVROS forwards verbatim.
_BATT_SENTINEL_V = 65.535


def get_fcu_status(max_age=3.0):
    """Lightweight FCU status from cached topic subscriptions -- NO service call.

    Reads the background /mavros/state and /mavros/battery subscriptions set up
    in _init(). Unlike get_telemetry(), this never does a service round-trip or
    TF lookup, so it does not stall under CPU load. Intended for indicators
    (notify_manager) that must not raise a false alarm when the graph is busy.

    Returns a dict:
      connected -- bool, FCU link up (State.connected AND state fresh)
      armed     -- bool
      mode      -- str  (PX4 flight mode, '' if unknown)
      cell      -- float per-cell voltage, or NaN if unavailable/sentinel
      ok        -- bool, a fresh State message is available
    """
    _init()
    now = time.monotonic()
    connected = False
    armed = False
    mode = ''
    ok = False
    if _fcu_state_msg is not None and _fcu_state_time is not None:
        age = now - _fcu_state_time
        ok = 0.0 <= age < max_age
        connected = bool(_fcu_state_msg.connected) and ok
        armed = bool(_fcu_state_msg.armed)
        mode = str(_fcu_state_msg.mode)

    cell = float('nan')
    if _battery_msg is not None and _battery_time is not None:
        bage = now - _battery_time
        if 0.0 <= bage < max_age:
            cells = list(_battery_msg.cell_voltage)
            if cells:
                c0 = float(cells[0])
                # Ignore the 0xFFFF sentinel and other invalid readings.
                if 0.0 < c0 < _BATT_SENTINEL_V:
                    cell = c0
    return {'connected': connected, 'armed': armed, 'mode': mode,
            'cell': cell, 'ok': ok}


def _on_fcu_state(msg):
    """/mavros/state callback: cache for get_fcu_status; end of flight on disarm."""
    global _fcu_state_msg, _fcu_state_time, _arm_ref_z, _own_auto_land, _auto_arm_ok_t
    global _vision_arm_t, _vision_arm_wd, _floor_landing
    global _fcu_state_seq, _rc_arm_base   # pg1
    global _floor_land_pending, _floor_land_try_t, _kill_seen, _fcu_armed_link_up, _flight_seq   # pg1h
    global _last_map_target_z   # pg1i
    prev = _fcu_state_msg
    if msg.connected:   # pg1h (A-08): a link-loss State (connected=False, armed=False) is not a disarm
        _fcu_armed_link_up = bool(msg.armed)
    # pg1: the RC position at the arming edge is the reference for the mode switch and the throttle
    if msg.connected and msg.armed and (prev is None or not prev.armed):
        _rc_arm_base = list(_rc_msg.channels) if _rc_msg is not None else None
    if prev is not None and prev.armed and msg.connected and not msg.armed:
        _rc_arm_base = None
    # Armed -> disarmed with the link up: this flight is over, so its floor
    # reference must not leak into the next one (a link-loss State has
    # connected=False and armed=False and is not a disarm).
    if prev is not None and prev.armed and msg.connected and not msg.armed:
        _arm_ref_z = None
        with _floor_land_lock:   # pg1h (review Н1): one step with _floor_lost's confirmation
            _floor_landing = False   # r2jv11m3fl3c: the next flight may land on a lost floor again
            _floor_land_pending = None   # pg1h (A-03)
            _floor_land_try_t = None     # pg1h (A-03)
            _flight_seq += 1             # pg1h (review Н1)
        _kill_seen = None            # pg1h (A-06): the kill switch belongs to that flight
        _own_auto_land = False
        _auto_arm_ok_t = None
        _last_map_target_z = None   # pg1i (A-02): the next flight starts without a previous target
        _vision_arm_t = None   # r2g (S4)
        _vision_arm_wd = None  # r2h (W)
    # r2g (S4): the first armed State of this flight starts the no-vision count (until the first vpe_fix pose)
    if msg.connected and msg.armed and _vision_arm_t is None:
        _vision_arm_wd = _wd_stamp()            # r2h (W): one reading for both clocks
        _vision_arm_t = _vision_arm_wd[2]
    # Out of AUTO.LAND (e.g. the pilot took over): a later one is not ours
    if prev is not None and prev.mode == 'AUTO.LAND' and msg.connected \
            and msg.mode != 'AUTO.LAND':
        _own_auto_land = False
    _fcu_state_msg = msg
    _fcu_state_time = time.monotonic()
    _fcu_state_seq += 1   # pg1: after the time, so a waiter that sees the new number also sees the new time


# ---------------------------------------------------------------------------
# Pilot wins (A4, 2026-10-13)
# ---------------------------------------------------------------------------
#
# If the vehicle is armed and not in OFFBOARD, the pilot (RC mode switch) or a
# PX4 failsafe chose that mode: no drone.py code path may change it or start
# OFFBOARD control. With the FCU state unknown, nothing is commanded either --
# a stale state looks like "disarmed" and would let a flying drone be armed /
# switched. Limit: PX4 reports its mode at the HEARTBEAT rate (~1 Hz), so a
# takeover is seen up to ~1 s late.

def _fcu_mode_state(wait=0.0):
    """(known, armed, mode) of the FCU for the pilot-wins checks.

    First source: the cached /mavros/state (get_fcu_status -- monotonic age,
    no service call). Only when that is not fresh: simple_offboard's
    /get_telemetry, which blanks connected/armed/mode after its own state
    timeout. known=False when neither has a fresh state with the FCU link up;
    armed/mode must not be trusted then. wait > 0 keeps polling that long.
    """
    deadline = time.monotonic() + wait
    while True:
        s = get_fcu_status()
        if s['ok'] and s['connected']:
            return True, s['armed'], s['mode']
        try:
            t = get_telemetry()
            if t.connected:
                return True, bool(t.armed), str(t.mode)
        except Exception:
            pass
        if time.monotonic() >= deadline:
            return False, False, ''
        time.sleep(0.1)


def _no_control_reason(known, armed, mode):
    """Why the Pi must not command the FCU now, or None when it may.

    Allowed: disarmed (any mode -- the ground takeoff path) and armed in
    OFFBOARD (the Pi's own flight).
    """
    if not known:
        return 'FCU state unknown (no fresh /mavros/state or FCU link down)'
    if armed and _kill_seen is not None:   # pg1h (A-06)
        return 'pilot has control (RC %s in this flight; the Pi released the vehicle)' % _kill_seen
    if armed and mode == 'AUTO.LAND' and _own_auto_land:
        return 'landing in progress (this script switched to AUTO.LAND)'
    if armed and mode != 'OFFBOARD':
        return 'pilot/failsafe has control (armed, mode=%s)' % (mode or '?')
    return None


def _on_rc_in(msg):
    """pg1: /mavros/rc/in (RC_CHANNELS of PX4) cache for the pilot guard."""
    global _rc_msg, _rc_time
    _rc_msg = msg
    _rc_time = time.monotonic()
    _kill_poll()   # pg1h (A-06): the kill switch is acted on at once, also while the program sleeps


def _on_mavlink_source(msg):
    """pg1c: RC_CHANNELS (65) of the autopilot (sys 1, comp 1) from the MAVROS router's raw stream -> the same RC cache.
    MAVROS copies `len` payload bytes into uint64 words; MAVLink 2 drops trailing zero bytes (zero-padded here), as floor_frame.py."""
    global _rc_msg, _rc_time
    try:
        if int(msg.msgid) != RC_CHANNELS_ID or int(msg.framing_status) in (2, 3) or int(msg.sysid) != 1 or int(msg.compid) != 1:
            return
        import struct as _st
        length = int(msg.len)
        words = [int(w) & 0xFFFFFFFFFFFFFFFF for w in msg.payload64]
        if length < 0 or len(words) * 8 < length:
            return
        raw = _st.pack('<%dQ' % len(words), *words)[:length]
        raw = (raw + bytes(max(0, 42 - len(raw))))[:42]
        v = _st.unpack_from('<I18HBB', raw, 0)
        count = min(int(v[19]), 18)
        if count < 8:
            return
        _rc_msg = type('RC', (), {'channels': list(v[1:1 + count])})()
        _rc_time = time.monotonic()
    except Exception:
        pass


def _rc_takeover(ch, base):
    """pg1: the RC input a pilot gives to take the vehicle (the thresholds PX4 uses on e6b1), or ''."""
    def c(n):
        return ch[n - 1] if len(ch) >= n and 800 <= ch[n - 1] <= 2200 else None
    def b(n):
        return base[n - 1] if base is not None and len(base) >= n and 800 <= base[n - 1] <= 2200 else None
    k = c(PILOT_RC_KILL_CH)
    if k is not None and k > 1700 and not (b(PILOT_RC_KILL_CH) or 0) > 1700:
        return 'kill switch CH%d=%d' % (PILOT_RC_KILL_CH, k)
    m, mb = c(PILOT_RC_MODE_CH), b(PILOT_RC_MODE_CH)
    if m is not None and mb is not None and abs(m - mb) > PILOT_RC_SWITCH_US:
        return 'mode switch CH%d %d -> %d' % (PILOT_RC_MODE_CH, mb, m)
    for n, name in ((1, 'roll'), (2, 'pitch'), (4, 'yaw')):
        v = c(n)
        if v is not None and abs(v - 1500) > PILOT_RC_STICK_US:
            return '%s stick CH%d=%d' % (name, n, v)
    t, tb = c(3), b(3)
    if t is not None and tb is not None and abs(t - tb) > PILOT_RC_STICK_US:
        return 'throttle CH3 %d -> %d' % (tb, t)
    return ''


def _kill_poll():
    """pg1h (A-06, audit 12-15.12): the pilot's kill switch in flight. Returns _kill_seen (None: not seen).

    PX4 stops the motors at once and disarms only after COM_KILL_DISARM (5 s on e6b1); simple_offboard went on streaming
    the last target, so a switch put back within 5 s sent the motors to that old target (ОТЧЁТ A-06). Now a FRESH RC
    (<= PILOT_RC_FRESH_S) with CH8 > PILOT_RC_KILL_US, while the FCU is armed with the link up, in a process that
    commanded flight (navigate()), is remembered for this flight and /release is called once in a thread (it stops
    simple_offboard's setpoint stream; PX4 then leaves OFFBOARD after COM_OF_LOSS_T for its failsafe, COM_OBL_RC_ACT 4 =
    Land). From then on this process commands nothing (pilot_has_control, _no_control_reason) and its flight calls end
    the program (KillSwitchStop). A switch already on at the arming edge is not counted (as _rc_takeover).
    Runs in the executor (RC callback) and in the program's thread: no service call here."""
    global _kill_seen, _kill_thread
    if _kill_seen is not None or not _commanded:
        return _kill_seen
    rc, rc_t, m = _rc_msg, _rc_time, _fcu_state_msg
    if rc is None or rc_t is None or not 0.0 <= time.monotonic() - rc_t <= PILOT_RC_FRESH_S:
        return None
    if m is None or not m.connected or not m.armed:
        return None
    ch, base, n = list(rc.channels), _rc_arm_base, PILOT_RC_KILL_CH
    k = ch[n - 1] if len(ch) >= n and 800 <= ch[n - 1] <= 2200 else None
    kb = base[n - 1] if base is not None and len(base) >= n and 800 <= base[n - 1] <= 2200 else None
    if k is None or k <= PILOT_RC_KILL_US or (kb is not None and kb > PILOT_RC_KILL_US):
        return None
    with _kill_lock:
        if _kill_seen is not None:
            return _kill_seen
        _kill_seen = 'kill switch CH%d=%d' % (n, k)
        try:
            _node.get_logger().error('Pilot kill switch (%s): releasing the vehicle (/release), the program ends' % _kill_seen)
        except Exception:
            pass
        _kill_thread = threading.Thread(target=_kill_release, name='kill-release', daemon=True)
        _kill_thread.start()
    return _kill_seen


def _kill_release():
    """pg1h (A-06): simple_offboard's /release, once per flight; never raises. If it fails, the program still ends:
    then the script lease falls silent and simple_offboard lands by itself (while armed in OFFBOARD)."""
    global _release_client, _kill_release_report
    try:
        if _release_client is None:
            _release_client = _node.create_client(Trigger, RELEASE_SERVICE)
        res = _call(_release_client, Trigger.Request(), timeout=3.0, wait=1.0)
        _kill_release_report = ('/release: setpoint stream stopped' if res.success
                                else '/release refused: %s' % (res.message or '?'))
    except Exception as e:
        _kill_release_report = '/release failed: %s' % e
    try:
        _node.get_logger().warn('Pilot kill switch: ' + _kill_release_report)
    except Exception:
        pass


def _raise_if_killed(where):
    """pg1h (A-06): in the program's thread -- the kill switch was seen in this flight: wait for the /release thread
    (bounded), then end the program."""
    why = _kill_poll()
    if why is None:
        return
    t = _kill_thread
    if t is not None and t is not threading.current_thread():
        t.join(timeout=5.0)
    text = 'pilot %s: the Pi released the vehicle (%s) -- %s ended, program stopped' % (
        why, _kill_release_report or '/release still pending', where)
    print(text)
    raise KillSwitchStop(4, text)


def pilot_has_control(wait_fresh=True, timeout=None):
    """pg1 (30.11.2026): (True, why) when the pilot or a PX4 failsafe has, or is taking, the armed vehicle -- then drone.py commands
    nothing (no /land, no DO_SET_MODE). (False, '') when the Pi may command: disarmed, or armed in OFFBOARD (or in this script's own
    AUTO.LAND) and no RC takeover input newer than that state.
    wait_fresh: wait for a /mavros/state received after this call (MAVROS reports the mode once per HEARTBEAT: a cached State may
    not show a takeover yet); none within `timeout` (PILOT_GUARD_WAIT_S) -> (True, 'no fresh FCU state'): nothing is commanded.
    Public: the mission broker (bb_mission) calls it before its own landing, the same rule."""
    _init()
    timeout = PILOT_GUARD_WAIT_S if timeout is None else float(timeout)
    if wait_fresh:
        seq0 = _fcu_state_seq
        end = time.monotonic() + timeout
        while _fcu_state_seq == seq0 and time.monotonic() < end:
            time.sleep(0.005)
        if _fcu_state_seq == seq0:
            return True, 'no fresh FCU state within %.1f s' % timeout
    s, st_t = _fcu_state_msg, _fcu_state_time
    if s is None or not s.connected:
        return True, 'FCU link down'
    if not s.armed:
        return False, ''
    if _kill_poll() is not None:   # pg1h (A-06): seen in this flight -> the pilot's until the disarm
        return True, 'RC: ' + _kill_seen
    if s.mode == 'AUTO.LAND' and _own_auto_land:
        return False, ''
    if s.mode != 'OFFBOARD':
        return True, 'armed in %s' % (s.mode or '?')
    rc, rc_t = _rc_msg, _rc_time
    if rc is not None and rc_t is not None and st_t is not None and rc_t > st_t:
        why = _rc_takeover(list(rc.channels), _rc_arm_base)
        if why:
            return True, 'RC: ' + why
    # pg1d: RC_CHANNELS that arrive with no valid channel 1-8 (transmitter off: PX4 sends zeros) are not RC input -- say so
    if rc is not None and rc_t is not None and time.monotonic() - rc_t <= PILOT_RC_FRESH_S:
        ch8 = list(rc.channels)[:8]
        if not any(800 <= x <= 2200 for x in ch8):
            return False, 'note: RC_CHANNELS has no valid channels (%s: transmitter off?) - decided by the fresh FCU state only' % (
                ','.join(str(x) for x in ch8) or 'empty')
    # pg1c: say it when there is no fresh RC: then the decision rests on the fresh FCU state only
    if rc is None or rc_t is None or time.monotonic() - rc_t > PILOT_RC_FRESH_S:
        return False, 'note: no fresh RC_CHANNELS (%s) - decided by the fresh FCU state only' % (
            'never' if rc_t is None else 'age %.1f s' % (time.monotonic() - rc_t))
    return False, ''


def _pilot_guard(what):
    """pg1: '' when `what` may be commanded; else the reason, printed once (nothing is sent)."""
    block, why = pilot_has_control()
    if block:
        msg = 'pilot guard: pilot/failsafe has control (%s) -- %s not commanded' % (why, what)
        print(msg)
        try:
            _node.get_logger().warn(msg)
        except Exception:
            pass
        return why
    if why:   # pg1c: allowed, but without fresh RC - said explicitly
        msg = 'pilot guard: %s; %s commanded' % (why, what)
        print(msg)
        try:
            _node.get_logger().warn(msg)
        except Exception:
            pass
    return ''


# Guard /land reply limit (s). In the hold /land answers once the DISARM is
# confirmed (usually < 1 s); when PX4 refuses it, after simple_offboard's own
# AUTO.LAND (3 s of refusals + set_mode + land_timeout 3 s), which this covers.
_GUARD_LAND_TIMEOUT = 8.0
# simple_offboard's /land refusals that mean someone else has the vehicle
# (checkPilot, land_only_in_offboard, a landing already in progress, the
# ground-hold path armed outside OFFBOARD)
_LAND_NOT_OURS = ('has control', 'not in OFFBOARD', 'Already landing', 'Land before takeoff')
# Fallback DISARM call limit (s): above MAVROS's command ACK timeout (5 s), so a
# lost ACK comes back as success=False, result=0 instead of a client timeout
_HOLD_DISARM_CALL_S = 6.0


def _hold_now():
    """simple_offboard's hold clock: the ROS clock under use_sim_time (SITL), else monotonic."""
    try:
        clock = _node.get_clock()
        if clock.ros_time_is_active:
            return clock.now().nanoseconds * 1e-9
    except Exception:
        pass
    return time.monotonic()


def _in_takeoff_hold():
    """True within _TAKEOFF_HOLD_S of navigate(auto_arm=True) arming from the ground.

    Fails closed: a negative elapsed time (clock switched or reset) is outside.
    """
    if _auto_arm_ok_t is None:
        return False
    elapsed = _hold_now() - _auto_arm_ok_t
    return 0.0 <= elapsed < _TAKEOFF_HOLD_S


def _land_if_offboard():
    """Guard action: land, only while the Pi holds the armed vehicle in OFFBOARD.

    In flight: AUTO.LAND at once, as before. In the takeoff's ground hold
    (_in_takeoff_hold; PX4 has not detected a takeoff) through
    simple_offboard's /land, which disarms on the ground: AUTO.LAND there
    would leave the motors running until PX4's preflight auto-disarm
    (COM_DISARM_PRFLT, 30 s). The wait for /land is bounded (1 s service
    readiness + _GUARD_LAND_TIMEOUT); when it fails and the Pi still holds the
    vehicle: _land_fallback(in_hold=True), whose DISARM re-checks the window.
    A refusal because someone else has the vehicle (pilot, PX4 failsafe, a
    landing in progress) is final, even if this script's cached state has not
    seen the mode change yet.
    """
    global _own_auto_land
    known, armed, mode = _fcu_mode_state()
    if not (known and armed and mode == 'OFFBOARD'):
        _node.get_logger().warn('Not landing: %s' % (
            _no_control_reason(known, armed, mode) or 'not armed'))
        return
    if not _in_takeoff_hold():
        _own_auto_land_switch()
        return
    # The AUTO.LAND that /land may switch to is this script's (wording only);
    # set first, so the disarm edge of a ground DISARM clears it
    if _pilot_guard('guard /land'):   # pg1: the pilot may have taken over since the cached state above
        return
    _own_auto_land = True
    try:
        res = _call(_land_client, Trigger.Request(), timeout=_GUARD_LAND_TIMEOUT, wait=1.0)
        if res.success:
            _node.get_logger().info('Guard /land: %s' % (res.message or 'landing (AUTO.LAND)'))
            return
        _node.get_logger().warn('Guard /land rejected: ' + res.message)
        if any(s in res.message for s in _LAND_NOT_OURS):
            _own_auto_land = False
            return
        reason = res.message
    except Exception as e:
        _node.get_logger().error('Guard /land failed: %s' % e)
        reason = str(e)
    # An AUTO.LAND seen now is /land's own only if /land got as far as sending
    # it: its reply 'Land request timed out', or our call timing out after the
    # request went out ('Service ... timed out'), not 'not available'
    ours = 'timed out' in reason
    known, armed, mode = _fcu_mode_state()
    _own_auto_land = ours and known and armed and mode == 'AUTO.LAND'
    if known and armed and mode == 'OFFBOARD':
        _land_fallback(in_hold=True)


def _land_fallback(in_hold):
    """/land failed while the Pi still holds the armed vehicle in OFFBOARD.

    in_hold (the guard fired in the takeoff's ground hold): non-forced DISARM
    first (_hold_disarm, only while the window lasts) -- AUTO.LAND there would
    idle the motors until COM_DISARM_PRFLT. Otherwise, or when the DISARM is
    not confirmed and the Pi still holds the vehicle in OFFBOARD: AUTO.LAND.
    Never a DISARM after the window.
    """
    if in_hold and _in_takeoff_hold():
        _node.get_logger().warn('Falling back to DISARM on the ground')
        if _hold_disarm():
            return
        known, armed, mode = _fcu_mode_state()
        if not (known and armed and mode == 'OFFBOARD'):
            return   # disarmed meanwhile, unknown, or the pilot / a PX4 failsafe has control
    _node.get_logger().warn('Falling back to AUTO.LAND')
    _own_auto_land_switch()


def _hold_disarm():
    """Non-forced DISARM while the takeoff's ground hold lasts; True once accepted or disarmed.

    Only from _land_fallback(in_hold=True); every attempt re-checks
    _in_takeoff_hold() and armed-in-OFFBOARD, so none goes out after the
    window or against the pilot / a PX4 failsafe. Unlike arming(False) there
    is no EKF landed check: the vehicle is held on the ground and a NaN or
    jumped estimate is often why the guard fired; PX4 accepts a non-forced
    DISARM only while it reports landed. A lost ACK (MAVROS: success=False,
    result=0 after its 5 s ACK timeout, inside _HOLD_DISARM_CALL_S) or a
    client error is retried; any other result is PX4's refusal and ends it.
    """
    while _in_takeoff_hold():
        known, armed, mode = _fcu_mode_state()
        if not known or not armed or mode != 'OFFBOARD':
            return known and not armed
        if not _in_takeoff_hold():   # the state query may have taken a while
            break
        try:
            req = CommandBool.Request()
            req.value = False
            res = _call(_arming_client, req, timeout=_HOLD_DISARM_CALL_S, wait=1.0)
            if res.success:
                return True
            if res.result != 0:
                _node.get_logger().warn('DISARM fallback refused by PX4 (result %s)' % res.result)
                return False
        except Exception as e:
            _node.get_logger().error('DISARM fallback failed: %s' % e)
        time.sleep(0.5)
    known, armed, mode = _fcu_mode_state()
    return known and not armed


def _own_auto_land_switch():
    """set_mode('AUTO.LAND') from OFFBOARD, remembered as this script's landing."""
    global _own_auto_land
    try:
        if set_mode('AUTO.LAND').mode_sent:
            _own_auto_land = True
    except Exception as e:
        _node.get_logger().error('AUTO.LAND fallback failed: %s' % e)


def _record_arm_height():
    """Remember the map z of base_link right before the Pi arms (A7)."""
    global _arm_ref_z, _last_arm_ref_z
    try:
        t = get_telemetry(frame_id='map')
        _arm_ref_z = float(t.z) if t.z == t.z else None
    except Exception:
        _arm_ref_z = None
    _last_arm_ref_z = _arm_ref_z


def _landed_now():
    """(landed, detail) for arming(False): fresh map z near the height at arm, slow vz."""
    if _arm_ref_z is None:
        return False, 'height at arm unknown (this script did not arm the drone)'
    ref = _arm_ref_z
    try:
        t = get_telemetry(frame_id='map')   # fresh sample, never the cached one
    except Exception as e:
        return False, 'no telemetry: %s' % e
    z, vz = t.z, t.vz
    if not (z == z and vz == vz):
        return False, 'position unknown (NaN)'
    if abs(z - ref) > _LANDED_DZ or abs(vz) > _LANDED_VZ:
        return False, 'z=%.2f (height at arm %.2f) vz=%.2f' % (z, ref, vz)
    return True, ''


# Cache last-known-valid telemetry per frame_id; robust wrapper falls back to it.
_last_valid_telem = {}    # frame_id -> (telem, monotonic_time)
_last_stale_warn_t = {}   # frame_id -> last warn monotonic_time


def _get_telemetry_robust(frame_id='map', retries=4, retry_delay=0.1, allow_stale=True):
    """Retries get_telemetry on NaN; falls back to last cached valid telem.
    Returns the telem object (may still have NaN if no cache and all retries failed)."""
    last = None
    for _ in range(retries + 1):
        t = get_telemetry(frame_id=frame_id)
        last = t
        if t.x == t.x and t.y == t.y and t.z == t.z:
            _last_valid_telem[frame_id] = (t, time.monotonic())
            return t
        time.sleep(retry_delay)
    if allow_stale and frame_id in _last_valid_telem:
        cached, ts = _last_valid_telem[frame_id]
        age = time.monotonic() - ts
        now = time.monotonic()
        if now - _last_stale_warn_t.get(frame_id, 0.0) >= 2.0:
            _last_stale_warn_t[frame_id] = now
            print('WARN: telemetry stale frame=%s age=%.2fs' % (frame_id, age))
        return cached
    return last


def _telem_staleness(frame_id='map'):
    """Seconds since the last non-NaN telemetry sample for frame_id; +inf if never seen."""
    entry = _last_valid_telem.get(frame_id)
    if entry is None:
        return float('inf')
    return time.monotonic() - entry[1]


# F5 (09.11.2026, r2c): float32 fields of the Navigate request. Each must hold
# a Python float: an int (fly_to(x=0)) or a numpy.float32 passes the Python
# setter (ROS_PYTHON_CHECK_FIELDS is off by default) and then aborts the whole
# process in the rosidl C converter (assert PyFloat_Check, core dump), leaving
# the drone in OFFBOARD without a script. float() keeps nan as nan.
_NAVIGATE_FLOAT_FIELDS = ('x', 'y', 'z', 'yaw', 'speed')


# ---------------------------------------------------------------------------
# r2jv11m3fl: floor hold (see FLOOR_HOLD)
# ---------------------------------------------------------------------------

_FLOOR_FRAMES_IN = ('', 'map', 'body')   # navigate frames sent in the floor frame once the floor is engaged
_floor_warn_t = {}


def _floor_warn(text, key=None, every=10.0):
    """print a WARN at most once per `every` s per key."""
    now = time.monotonic()
    key = key or text
    if now - _floor_warn_t.get(key, -1e9) >= every:
        _floor_warn_t[key] = now
        print('  WARN  ' + text)


def _on_floor_status(msg):
    """/floor_frame/status callback (JSON from floor_frame.py)."""
    global _floor_status, _floor_status_time
    try:
        st = json.loads(msg.data)
    except (TypeError, ValueError):
        return
    if isinstance(st, dict):
        _floor_status = st
        _floor_status_time = time.monotonic()


def floor_status():
    """(the last /floor_frame/status as a dict or None, its age in s on this process's monotonic clock)."""
    st, t = _floor_status, _floor_status_time
    if st is None or t is None:
        return None, float('inf')
    return st, time.monotonic() - t


def _floor_status_reason():
    """None when the floor status is fresh and valid, else why not."""
    st, age = floor_status()
    if st is None:
        return 'no /floor_frame/status (floor_frame node not running?)'
    if not 0.0 <= age <= _FLOOR_STATUS_MAX_AGE:
        return '/floor_frame/status %.1f s old (floor_frame node down?)' % age
    if not _floor_finite(st):   # r2jv11m3fl3c (В1)
        return 'floor_frame floor is not a finite number (%r)' % (st.get('floor'),)
    if not st.get('valid'):
        return 'rangefinder floor not valid (%s)' % (st.get('reason') or '?')
    return None


def _engage_floor():
    """Before a takeoff: the floor must be fresh, valid and known to simple_offboard (TF map -> floor); the first
    time this also sets _floor_ref. None, or why the floor cannot be used."""
    global _floor_ref
    why = _floor_status_reason()
    if why is not None:
        return why
    try:
        tf = get_telemetry(frame_id=FLOOR_FRAME)
        tm = get_telemetry(frame_id='map') if _floor_ref is None else None   # raw map z: not engaged yet
    except Exception as e:
        return 'telemetry failed: %s' % e
    if not tf.z == tf.z:
        return "simple_offboard has no '%s' frame (TF map -> %s missing)" % (FLOOR_FRAME, FLOOR_FRAME)
    if _floor_ref is None:
        if not tm.z == tm.z:
            return 'map z unknown (NaN)'
        _floor_ref = float(tm.z) - float(tf.z)
        print('floor hold: on -- height held above the floor by the rangefinder (floor at EKF z %.2f m; '
              'BB_FLOOR_HOLD=0 turns it off)' % _floor_ref)
        _start_floor_watch()   # r2jv11m3fl3c (В2)
    return None


def _floor_request(req):
    """Rewrite a '' / 'map' / 'body' navigate request into the floor frame: x, y as they are (the floor frame is
    map shifted in z only), z - _floor_ref; 'body': from the drone's pose and yaw in the floor frame, as
    simple_offboard's own body frame does. None, or why not."""
    if req.frame_id == 'body':
        t = get_telemetry(frame_id=FLOOR_FRAME)
        if not (t.x == t.x and t.y == t.y and t.z == t.z and t.yaw == t.yaw):
            return 'drone pose in the floor frame unknown (NaN)'
        c, s = math.cos(t.yaw), math.sin(t.yaw)
        x, y = req.x, req.y
        req.x = float(t.x + c * x - s * y)
        req.y = float(t.y + s * x + c * y)
        req.z = float(t.z + req.z)
        if math.isfinite(req.yaw):
            req.yaw = float(t.yaw + req.yaw)
    else:
        req.z = float(req.z - _floor_ref)
    req.frame_id = FLOOR_FRAME
    return None


def _floor_flight_reason():
    """Why the flight must land because of the floor hold, or None. Only once the floor is engaged.

    Status older than _FLOOR_STATUS_MAX_AGE: floor_frame died or hung (simple_offboard keeps its last TF).
    Rangefinder invalid (status gap_s): up to _FLOOR_GAP_MAX s the flight goes on at the frozen floor (one
    warning), longer -> land. r2jv11m3fl3d: status land_now (floor_frame's Б1 signs) -> land at once."""
    if not FLOOR_HOLD or _floor_ref is None:
        return None
    st, age = floor_status()
    if st is None or not 0.0 <= age <= _FLOOR_STATUS_MAX_AGE:
        return 'floor_frame status silent for %s (node down or hung)' % (
            'the whole flight' if st is None else '%.1f s' % age)
    if not _floor_finite(st):   # r2jv11m3fl3c (В1): land at once, not after the 3 s gap
        return 'floor_frame floor is not a finite number (%r)' % (st.get('floor'),)
    if st.get('land_now'):      # r2jv11m3fl3d (Д5): a stuck rangefinder / the floor ran away: land at once, no 3 s
        return 'floor_frame: land now (%s)' % (st.get('land_reason') or st.get('reason') or '?')
    if age > _FLOOR_STATUS_WARN_AGE:
        _floor_warn('floor_frame status %.1f s old' % age, key='status_age')
    if st.get('valid'):
        return None
    try:
        gap = float(st.get('gap_s'))
    except (TypeError, ValueError):
        gap = float('inf')
    if not gap <= _FLOOR_GAP_MAX:
        return 'rangefinder floor invalid for %.1f s (%s)' % (gap, st.get('reason') or '?')
    _floor_warn('floor frozen (%s) -- holding the last floor, landing after %.0f s'
                % (st.get('reason') or '?', _FLOOR_GAP_MAX), key='frozen')
    return None


def _floor_finite(st):
    """r2jv11m3fl3c (В1): the status carries a finite floor (floor_frame sends null for a non-finite B)."""
    b = st.get('floor')
    return isinstance(b, (int, float)) and not isinstance(b, bool) and math.isfinite(b)


def _floor_land_reason():
    """pg1h (A-03): why this flight must land because of the floor: the floor is lost now, or a floor-loss landing was
    asked in this flight and is not confirmed yet (the floor coming back does not cancel it). None otherwise."""
    why = _floor_flight_reason()
    if why is None and _floor_land_pending is not None and not _floor_landing:
        why = 'floor-loss landing not confirmed yet (%s)' % _floor_land_pending
    return why


def _floor_lost(why, where):
    """r2jv11m3fl3c (В2): the floor hold is lost -- land (navigate_wait, hover and the floor watcher share it, so the
    landing is not sent twice). True if this call asked for the landing.

    pg1h (A-03, audit 12-15.12): pg1g set _floor_landing BEFORE its single attempt, so an attempt that was refused (the
    pilot guard had no fresh state, set_mode failed) was never repeated and the program flew on. Now _floor_landing (no
    more attempts in this flight) is set only once /mavros/state CONFIRMS the landing in AUTO.LAND (a disarm ends the
    flight: its disarm edge clears everything, nothing is marked -- review Н1). Until then
    the landing is asked again every _FLOOR_LAND_RETRY_S while the drone is armed in OFFBOARD (each attempt goes through
    _land_if_offboard and the pilot guard: another mode is never touched), and navigate() sends no new target."""
    global _floor_landing, _floor_land_pending, _floor_land_try_t, _floor_land_busy
    with _floor_land_lock:
        now = time.monotonic()
        if _floor_landing or _floor_land_busy:
            return False
        if _floor_land_try_t is not None and 0.0 <= now - _floor_land_try_t < _FLOOR_LAND_RETRY_S:
            return False
        _floor_land_busy = True
        _floor_land_try_t = now
        seq = _flight_seq
        if _floor_land_pending is None:
            _floor_land_pending = why
    try:
        _node.get_logger().error('Floor hold lost: %s -- landing (%s)' % (why, where))
        _land_if_offboard()
        end = time.monotonic() + _FLOOR_LAND_CONFIRM_S
        while True:
            known, armed, mode = _fcu_mode_state()
            if known and not armed:   # review Н1: disarmed -- that flight is over and its disarm edge cleared the flags;
                return True           # nothing is marked, or the mark would leak into the next flight of this process
            if known and mode == 'AUTO.LAND':
                with _floor_land_lock:
                    if _flight_seq == seq:   # still the same flight
                        _floor_landing = True
                return True
            if time.monotonic() >= end:
                break
            time.sleep(0.1)
        _node.get_logger().warn('Floor-loss landing not confirmed (%s) -- asked again in %.0f s while armed in OFFBOARD'
                                % ('armed=%s mode=%s' % (armed, mode or '?') if known else 'FCU state unknown',
                                   _FLOOR_LAND_RETRY_S))
        return True
    finally:
        with _floor_land_lock:
            _floor_land_busy = False


def _floor_watch_tick():
    """r2jv11m3fl3c (В2): one background floor check; cached data only, no service call (it runs in the executor).
    Only with the floor engaged and the FCU armed in OFFBOARD (pilot wins: another mode is never touched).
    Returns why the flight must land, or None."""
    if not FLOOR_HOLD or _floor_ref is None or _floor_landing:
        return None
    s = get_fcu_status()
    if not (s['ok'] and s['connected'] and s['armed'] and s['mode'] == 'OFFBOARD'):
        return None
    return _floor_land_reason()   # pg1h (A-03): also a landing asked before and not confirmed


def _on_floor_watch_timer():
    why = _floor_watch_tick()
    if why is not None:
        threading.Thread(target=_floor_lost, args=(why, 'floor watcher'), name='floor-lost', daemon=True).start()


def _start_floor_watch():
    """r2jv11m3fl3c (В2): a 5 Hz timer in this node's executor checks the floor also while the script sleeps
    (time.sleep, the mission server's hover). Started once, when the floor is engaged."""
    global _floor_watch_timer
    if _floor_watch_timer is not None or not FLOOR_HOLD:
        return
    try:
        _floor_watch_timer = _node.create_timer(_FLOOR_WATCH_PERIOD, _on_floor_watch_timer)
    except Exception as e:   # the unit tests' fake node has no timers: they call _floor_watch_tick() themselves
        _floor_watch_timer = False
        print('  WARN  floor watcher not started: %s' % e)


def _floor_target_fresh(expect, telem, t_resp):
    """r2jv11m3fl3b/3c: is navigate_target the target this script just sent? Returns (fresh, telem).

    With the floor hold a request goes out with x/y/z in 'floor' while the yaw frame stays 'map' (yaw NaN after a
    takeoff in 'map'). simple_offboard's serve() then re-sends the OLD navigate_target: its publish() with stamp 0
    returns before publishTarget() (the setpoint stamp check), and publishTarget(stamp, true) sets a new target only
    when x/y, z and yaw share one frame; the new one comes with the next setpoint tick (~1/30 s after serve() resets
    the timer). The first get_telemetry('navigate_target') can come before it and show the old distance (Gazebo F4b:
    ~0 m, navigate_wait "arrived", safe_land landed in place). Compare the distance to navigate_target with the
    distance from the drone's floor pose to `expect` (x, y, z in the floor frame); re-read navigate_target for up to
    _FLOOR_TARGET_WAIT s until they agree.

    r2jv11m3fl3c (М1, М2): not before _FLOOR_TARGET_MIN_AGE after the navigate reply (the next setpoint tick has
    come), the vertical offset and the horizontal distance compared separately, a non-finite axis of the request
    ("keep this axis") not compared."""
    deadline = time.monotonic() + _FLOOR_TARGET_WAIT
    while True:
        age = time.monotonic() - t_resp
        aged = age >= _FLOOR_TARGET_MIN_AGE - 1e-6
        if aged:
            p = get_telemetry(frame_id=FLOOR_FRAME)
            ok = True
            if math.isfinite(expect[2]):
                ok = abs((p.z - expect[2]) - telem.z) <= _FLOOR_TARGET_TOL
            if ok and math.isfinite(expect[0]) and math.isfinite(expect[1]):
                want = math.hypot(p.x - expect[0], p.y - expect[1])
                ok = abs(want - math.hypot(telem.x, telem.y)) <= _FLOOR_TARGET_TOL
            if ok:
                return True, telem
        if time.monotonic() >= deadline:
            return False, telem
        time.sleep(0.05 if aged else max(_FLOOR_TARGET_MIN_AGE - age, 0.01))
        telem = get_telemetry(frame_id='navigate_target')


def navigate(**kwargs):
    global _arm_ref_z, _auto_arm_ok_t, _floor_target_sent, _commanded
    _init()
    _commanded = True       # pg1h (A-06): this process commands flight -- its kill-switch watch is on
    _start_script_lease()   # T25: simple_offboard lands if this process dies
    req = srv.Navigate.Request()
    for k, v in kwargs.items():
        if k in _NAVIGATE_FLOAT_FIELDS:
            v = float(v)
        setattr(req, k, v)
    # Pilot wins (A4): never start or retarget OFFBOARD control while the
    # pilot / a PX4 failsafe owns the armed vehicle or the state is unknown.
    # simple_offboard's serve() refuses the same; checking here as well gives
    # the script the reason and covers an older binary. (Keep the word
    # "position" out of the message: navigate_wait retries on it.)
    known, armed, mode = _fcu_mode_state(wait=_FCU_STATE_WAIT)
    reason = _no_control_reason(known, armed, mode)
    if reason is not None:
        res = srv.Navigate.Response()
        res.success = False
        res.message = 'navigate refused: ' + reason
        return res
    # pg1h (A-01): no takeoff unless simple_offboard listens to this process's script lease (the last insurance when
    # the program dies). Only a refusal: nothing is sent.
    if req.auto_arm and not armed:
        why = _lease_listener_missing()
        if why is not None:
            res = srv.Navigate.Response()
            res.success = False
            res.message = 'navigate refused: ' + why
            print('takeoff refused: ' + res.message)
            return res
    # pg1h (A-03): the floor hold is lost in this flight (or its landing is not confirmed yet): no new target --
    # navigate_wait asks for the landing again instead.
    if FLOOR_HOLD and _floor_ref is not None and armed:
        why = _floor_land_reason()
        if why is not None:
            res = srv.Navigate.Response()
            res.success = False
            res.message = FLOOR_LOST_REFUSAL + why
            return res
    # r2jv11m3fl: floor hold. A takeoff from the ground engages the floor first (refused without it: no motors
    # start); '', 'map' and 'body' requests then go out in the floor frame. The A4 check above runs first. (Keep the
    # word "position" out of the messages: navigate_wait retries on it.)
    if FLOOR_HOLD:
        _floor_target_sent = None   # r2jv11m3fl3b
        if req.auto_arm and not armed:
            why = _engage_floor()
            if why is not None:
                res = srv.Navigate.Response()
                res.success = False
                res.message = ('navigate refused: no floor frame: %s -- the takeoff needs the rangefinder floor '
                               '(BB_FLOOR_HOLD=0 flies on EKF z as before)' % why)
                print('takeoff refused: ' + res.message)
                return res
        elif _floor_ref is None and req.frame_id in _FLOOR_FRAMES_IN:
            why = _engage_floor()   # a flight this script did not take off: engage if the floor is there
            if why is not None:
                _floor_warn('floor hold not engaged (%s): this command flies on EKF z' % why, key='not_engaged')
        if _floor_ref is not None and req.frame_id in _FLOOR_FRAMES_IN:
            why = _floor_request(req)
            if why is not None:
                res = srv.Navigate.Response()
                res.success = False
                res.message = 'navigate refused: floor frame: ' + why
                return res
            _floor_target_sent = (req.x, req.y, req.z)   # r2jv11m3fl3b: navigate_wait checks navigate_target
    if req.auto_arm and not armed:
        _record_arm_height()   # on the ground: the floor of this flight
        result = _call_auto_arm(req, timeout=45.0)
        if result.success:
            _auto_arm_ok_t = _hold_now()   # simple_offboard's ground hold runs now
        # An explicit failed start does not establish a floor for this flight.
        # Keep the reference for an unresolved ARM so a ground DISARM is possible.
        if not result.success and 'motors may be running' not in result.message:
            _arm_ref_z = None
        return result
    # pg1h (A-06, review Н2): the kill switch may have come after the check above (the floor rewrite reads telemetry):
    # look again right before the request; one seen while it was out gets /release once more, AFTER it
    if _kill_poll() is not None:
        res = srv.Navigate.Response()
        res.success = False
        res.message = 'navigate refused: ' + _no_control_reason(True, True, 'OFFBOARD')
        return res
    res = _call(_navigate_client, req, timeout=5.0)
    if _kill_seen is not None:
        _kill_release()
    return res


def land():
    global _own_auto_land
    _init()
    why = _pilot_guard('/land')   # pg1
    if why:
        res = Trigger.Response()
        res.success = False
        res.message = 'pilot/failsafe has control (%s), not landing' % why   # 'has control' -> _LAND_NOT_OURS
        return res
    # pg1h (A-04, audit 12-15.12): the AUTO.LAND this /land switches to is this script's own landing (texts, and the mission
    # broker's "pilot or failsafe?" question). Set first, so the disarm edge of a ground-hold DISARM clears it; a refusal
    # puts the old value back; a call that timed out keeps it only if AUTO.LAND came (as _land_if_offboard).
    before = _own_auto_land
    _own_auto_land = True
    try:
        res = _call(_land_client, Trigger.Request(), timeout=15.0)
    except Exception as e:
        known, armed, mode = _fcu_mode_state()
        _own_auto_land = before or ('timed out' in str(e) and known and armed and mode == 'AUTO.LAND')
        raise
    if not res.success:
        _own_auto_land = before
    return res


def _arming_refused(reason):
    print('arming refused: ' + reason)
    res = CommandBool.Response()
    res.success = False
    res.result = 2   # MAV_RESULT_DENIED; nothing was sent to the FCU
    return res


def arming(value):
    """Disarm on the ground only (A7, 2026-10-13); never arms.

    arming(True) is refused: the motors start only through takeoff() /
    navigate(auto_arm=True), which check the FCU state first.
    arming(False) is sent only when the drone is landed: z within 0.20 m of
    the height recorded at arm time and |vz| < 0.10 m/s (PX4 also denies a
    non-forced disarm in the air). In flight use safe_land(); the hard stop
    is the RC kill switch.

    Returns the CommandBool response (success=False when refused).
    """
    _init()
    if value:
        return _arming_refused(
            'motors start only through drone.takeoff() / navigate(auto_arm=True)')
    if not _arming_client.wait_for_service(timeout_sec=5.0):
        raise Exception('Service %s not available' % _arming_client.srv_name)
    known, armed, mode = _fcu_mode_state(wait=_FCU_STATE_WAIT)
    if not known:
        return _arming_refused(_no_control_reason(known, armed, mode))
    if armed:
        landed, detail = _landed_now()
        if not landed:
            return _arming_refused(
                'not landed (%s) -- use safe_land(); hard stop = RC kill switch' % detail)
    req = CommandBool.Request()
    req.value = False
    result = _arming_client.call(req, timeout_sec=5.0)
    if result is None:
        raise Exception('Service %s timed out' % _arming_client.srv_name)
    return result


def set_mode(custom_mode):
    """Switch the PX4 flight mode via /mavros/set_mode.

    Pilot wins (A4): refused (mode_sent=False, nothing sent) while the FCU
    state is unknown or the vehicle is armed and not in OFFBOARD -- the
    pilot or a PX4 failsafe chose that mode.
    """
    _init()
    if not _set_mode_client.wait_for_service(timeout_sec=5.0):
        raise Exception('Service %s not available' % _set_mode_client.srv_name)
    known, armed, mode = _fcu_mode_state(wait=_FCU_STATE_WAIT)
    reason = _no_control_reason(known, armed, mode)
    if reason is None and known and armed:
        g = _pilot_guard('set_mode(%s)' % custom_mode)   # pg1: a fresh state, and RC, before any mode command in the air
        if g:
            reason = 'pilot/failsafe has control (%s)' % g
    if reason is not None:
        print('set_mode(%s) refused: %s' % (custom_mode, reason))
        res = SetMode.Response()
        res.mode_sent = False
        return res
    req = SetMode.Request()
    req.custom_mode = custom_mode
    result = _set_mode_client.call(req, timeout_sec=5.0)
    if result is None:
        raise Exception('Service %s timed out' % _set_mode_client.srv_name)
    return result


def play_tune(tune, format='QBASIC'):
    """Play a tune on the PX4 buzzer via MAVROS /mavros/play_tune.

    tune    -- tune string in QBASIC or MML notation (<=230 chars).
    format  -- 'QBASIC' (default) or 'MML'. Case-insensitive.

    The publisher is created lazily on first call. Requires the MAVROS
    play_tune plugin to be enabled (see mavros_params.yaml allowlist).
    Raises RuntimeError if mavros_msgs.PlayTuneV2 is unavailable on the
    current system.
    """
    _init()
    global _play_tune_pub
    if PlayTuneV2 is None:
        raise RuntimeError('mavros_msgs/PlayTuneV2 is not available on this system')
    tune_str = str(tune)
    if len(tune_str) > 230:
        raise ValueError('PLAY_TUNE_V2 tune string is limited to 230 chars (got %d)' % len(tune_str))
    if _play_tune_pub is None:
        _play_tune_pub = _node.create_publisher(PlayTuneV2, '/mavros/play_tune', 10)
    msg = PlayTuneV2()
    msg.format = TUNE_FORMAT_MML if str(format).upper() == 'MML' else TUNE_FORMAT_QBASIC
    msg.tune = tune_str
    _play_tune_pub.publish(msg)


# Named tune library for play_sound(). Keys are case-insensitive.
_TUNES = {
    'beep':      TUNE_BEEP,
    'ok':        TUNE_OK,
    'error':     TUNE_ERROR,
    'notify':    TUNE_NOTIFY,
    'arming':    TUNE_ARMING,
    'victory':   TUNE_VICTORY,
    'fail':      TUNE_FAIL,
    'takeoff':   TUNE_TAKEOFF,
    'land':      TUNE_LAND,
    'warn':      TUNE_WARN,
    'countdown': TUNE_COUNTDOWN,
    'startup':   TUNE_STARTUP,
    'imperial':  TUNE_IMPERIAL_MARCH,
    'mario':     TUNE_MARIO,
    'tetris':    TUNE_TETRIS,
}


def list_sounds():
    """Return the sorted list of named tunes available to play_sound()."""
    return sorted(_TUNES)


def play_sound(name, format='QBASIC'):
    """Play a named tune from the library, or a raw QBASIC/MML string.

    name -- a key from list_sounds() (case-insensitive), e.g. 'victory',
            'mario'. If it is not a known name it is treated as a raw tune
            string and played as-is, so play_sound('MFT180L8O5CEG') works too.
    """
    tune = _TUNES.get(str(name).lower(), name)
    play_tune(tune, format=format)


def beep(count=1, pitch='O5C', gap=True):
    """Play `count` short beeps in a single tune message.

    pitch -- QBASIC octave+note for the beep (default high C, 'O5C').
    gap   -- insert a short rest between beeps so they are distinct.
    """
    count = max(int(count), 1)
    rest = 'P16' if gap else ''
    tune = 'MFT200L16' + (pitch + rest) * count
    play_tune(tune)


def set_param(param_id, value, ttl_sec=0.0, persistent=False):
    """Apply a PX4 parameter through the vpe_fix gate.

    The gate is the only sanctioned PX4-param writer in this stack:
      - reads the current PX4 value and remembers it as the "original",
      - calls ParamSetV2 (with one force-pull retry on first failure),
      - reverts on DISARMED edge, on shutdown, or when ttl_sec expires.

    ttl_sec > 0      -> auto-revert after this many seconds (also on disarm).
    persistent=True  -> caller owns the value; gate will not auto-revert
                        (still reverts on a clean shutdown for safety).

    Returns the SetParam service response (.success, .message, .original_value).
    """
    _init()
    req = srv.SetParam.Request()
    req.param_id = str(param_id)
    req.value = float(value)
    req.ptype = 0 if isinstance(value, bool) or isinstance(value, int) else 1
    req.ttl_sec = float(ttl_sec)
    req.persistent = bool(persistent)
    return _call(_gate_param_client, req)


def _trigger_param_pull(timeout_s=10.0):
    """Call /mavros/mavros/pull(force_pull=True) and wait for completion.

    Used by read_px4_params: makes MAVROS fetch the PX4 parameter list again,
    so names MAVROS missed become readable through GetParameters (and, for
    the vpe_fix gate, show up again on /parameter_events).

    Returns True on completion, False on timeout. Does NOT touch the gate.
    """
    _init()
    if _param_pull_client is None:
        return False
    if not _param_pull_client.wait_for_service(timeout_sec=2.0):
        print('  WARN  /mavros/mavros/pull service not available')
        return False
    req = ParamPull.Request()
    req.force_pull = True
    fut = _param_pull_client.call_async(req)
    evt = threading.Event()
    fut.add_done_callback(lambda _f: evt.set())
    ok = evt.wait(timeout=timeout_s)
    print('  ParamPull(force=True) %s' % ('completed' if ok else 'timed out'))
    return ok


def _param_value_to_float(pv):
    """rcl_interfaces/ParameterValue -> float, or None if MAVROS does not have the param."""
    if pv is None:
        return None
    t = getattr(pv, 'type', 0)
    if t == 1:    # PARAMETER_BOOL
        return 1.0 if pv.bool_value else 0.0
    if t == 2:    # PARAMETER_INTEGER
        return float(pv.integer_value)
    if t == 3:    # PARAMETER_DOUBLE
        return float(pv.double_value)
    return None   # PARAMETER_NOT_SET: MAVROS has not received this param from PX4


def read_px4_params(names, pull_rounds=3, wait_s=5.0):
    """Read PX4 params straight from MAVROS's parameter table. Never writes anything.

    Uses the MAVROS param plugin's own GetParameters service
    (/mavros/mavros/get_parameters, the same node as /mavros/mavros/pull). It
    answers from MAVROS's table, so the /parameter_events stream is not
    involved (that stream drops events when ~1100 arrive in a burst: finding
    F3, 06.11.2026). A name MAVROS has not received from PX4 comes back as
    PARAMETER_NOT_SET; then MAVROS is asked to fetch the list again
    (ParamPull force_pull=True) and the read is retried, up to pull_rounds
    times. Returns {name: float} for every name that was read; names that
    could not be read are absent.
    """
    _init()
    values = {}
    missing = list(names)
    for round_idx in range(int(pull_rounds) + 1):
        if round_idx > 0:
            print('  ... read pass %d: %d params not in MAVROS yet (%s); '
                  'ParamPull(force=True) + %.0fs wait'
                  % (round_idx + 1, len(missing), ', '.join(missing), wait_s))
            try:
                _trigger_param_pull(timeout_s=10.0)
            except Exception as e:
                print('  WARN  ParamPull raised: %s' % e)
            time.sleep(wait_s)
        req = GetParameters.Request()
        req.names = list(missing)
        try:
            resp = _call(_param_get_client, req, timeout=5.0)
        except Exception as e:
            print('  WARN  GetParameters failed: %s' % e)
            continue
        got = list(getattr(resp, 'values', None) or [])
        still = []
        for i, name in enumerate(missing):
            v = _param_value_to_float(got[i]) if i < len(got) else None
            if v is None:
                still.append(name)
            else:
                values[name] = v
        missing = still
        if not missing:
            break
    return values


def _same_value(px4_value, wanted):
    """PX4 stores float32 (0.1 comes back as 0.10000000149): small relative tolerance."""
    return abs(float(px4_value) - float(wanted)) <= 1e-4 * max(1.0, abs(float(wanted)))


def check_flight_profile(profile_name):
    """Check that PX4 already holds every value of the profile. Never writes anything.

    Since 09.11.2026 the scripts do not write PX4 params. PX4 saves every
    parameter write it gets over MAVLink to flash (PX4 v1.16.1
    src/lib/parameters/parameters.cpp:449-450, param_autosave), so a value
    written before a flight would stay after a crash or a lost Pi. The owner
    sets the profile values once in QGC; a script checks them here and must
    refuse to fly when any value differs or cannot be read.

    Returns (matched, total, problems); problems lists 'NAME: PX4 x, profile y'
    or 'NAME: not read from PX4'.
    """
    _init()
    try:
        import flight_profile as _fp
    except ImportError as e:
        raise RuntimeError(
            'check_flight_profile: flight_profile.py not importable: %s' % e)
    if profile_name not in _fp.PROFILES:
        raise ValueError(
            'check_flight_profile: unknown profile %r (have: %s)'
            % (profile_name, sorted(_fp.PROFILES.keys())))
    profile = _fp.PROFILES[profile_name]
    print('Checking flight profile %r: %d PX4 params (read only, nothing is written)...'
          % (profile_name, len(profile)))
    values = read_px4_params(list(profile.keys()))
    matched = 0
    problems = []
    for name, wanted in profile.items():
        if name not in values:
            problems.append('%s: not read from PX4' % name)
        elif _same_value(values[name], wanted):
            matched += 1
        else:
            problems.append('%s: PX4 %g, profile %g' % (name, values[name], wanted))
    for p in problems:
        print('  MISMATCH  ' + p)
    print('Flight profile %r: %d/%d PX4 params match.' % (profile_name, matched, len(profile)))
    return matched, len(profile), problems


def apply_flight_profile(profile_name='INDOOR_ARUCO'):
    """Kept for old scripts. Since 09.11.2026 it does NOT write anything.

    It only runs check_flight_profile() and returns how many PX4 params
    already hold the profile value. A script must refuse to fly unless that
    number equals the profile size (see examples/flight/flight.py).
    Call it before arming, never in flight: a value MAVROS lacks triggers
    ParamPull(force_pull=True), which refetches MAVROS's whole parameter table.
    """
    print('NOTE: apply_flight_profile() no longer writes PX4 params; it only checks them.')
    matched, _total, _problems = check_flight_profile(profile_name)
    return matched


# ---------------------------------------------------------------------------
# ArUco map management
# ---------------------------------------------------------------------------

def _map_rows(markers):
    """{id: (length, x, y, rot_z)} from a set_aruco_map() marker list (same defaults as before)."""
    return {int(m['id']): (float(m['length']), float(m['x']), float(m['y']), float(m.get('rot_z', 1.571)))
            for m in markers}


def _read_map_file(path):
    """{id: (length, x, y, rot_z)} from an aruco_pose map file; RuntimeError if it cannot be read."""
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise RuntimeError('set_aruco_map: cannot read map %s: %s' % (path, e))
    rows = {}
    for n, line in enumerate(lines, 1):
        p = line.split()
        if not p or p[0].startswith('#'):
            continue
        try:
            if len(p) < 4:
                raise ValueError('%d columns, need at least 4: id length x y' % len(p))
            i = int(p[0])
            if i in rows:
                raise ValueError('id %d twice' % i)
            rows[i] = (float(p[1]), float(p[2]), float(p[3]), float(p[5]) if len(p) > 5 else 1.571)
        except ValueError as e:
            raise RuntimeError('set_aruco_map: bad line %d in map %s: %r (%s)' % (n, path, line, e))
    if not rows:
        raise RuntimeError('set_aruco_map: no markers in map %s' % path)
    return rows


def set_aruco_map(markers=None, map_file=None):
    """
    Check that the ArUco map a script wants is the map the detector already uses.

    Since 09.11.2026 (finding F2) this does NOT write the map and does NOT
    restart any node. The image's detector (aruco_detect.py) reads its map once
    at start (map_file parameter, launch/aruco.launch.py) and the C++ aruco_map
    node that used to be restarted is disabled, so a map written during a
    session never reached the detector: the route silently used the old map.

    Now: the same map -> OK; a different map -> RuntimeError before takeoff.
    To fly another map, put it into MAP_FILE and restart the drone stack.

    Two ways to use (as before):
        drone.set_aruco_map(map_file='/home/lb/maps/arena.txt')
        drone.set_aruco_map([{'id': 0, 'length': 0.19, 'x': 0, 'y': 0}, ...])
    """
    _init()
    if map_file is not None:
        want = _read_map_file(map_file)
    elif markers is not None:
        want = _map_rows(markers)
    else:
        raise RuntimeError('set_aruco_map: provide either markers list or map_file path')
    have = _read_map_file(MAP_FILE)
    problems = []
    for i in sorted(set(want) | set(have)):
        if i not in have:
            problems.append('id %d not in loaded map' % i)
        elif i not in want:
            problems.append('id %d only in loaded map' % i)
        elif any(abs(a - b) > 1e-3 for a, b in zip(want[i], have[i])):
            problems.append('id %d: wanted %s, loaded %s' % (i, want[i], have[i]))
    if problems:
        raise RuntimeError(
            'set_aruco_map: the map differs from the map the detector uses (%s): %s. '
            'The detector does not reload maps during a session; put the map into %s '
            'and restart the drone stack.' % (MAP_FILE, '; '.join(problems[:5]), MAP_FILE))
    print('Map check OK: %d markers, same as the loaded map %s' % (len(want), MAP_FILE))


# ---------------------------------------------------------------------------
# Signal handling
# ---------------------------------------------------------------------------

def enable_safe_interrupt():
    """
    Register a Ctrl+C handler that sets should_land=True instead of
    killing the process immediately.
    """
    def _handler(sig, frame):
        global should_land
        should_land = True
        _node.get_logger().warn('Interrupt received -- cancelling takeoff / landing')
    signal.signal(signal.SIGINT, _handler)


# ---------------------------------------------------------------------------
# Telemetry
# ---------------------------------------------------------------------------

def get_pos(frame_id='map'):
    """Return current (x, y, z) position as a tuple."""
    t = get_telemetry(frame_id=frame_id)
    return t.x, t.y, t.z


def print_pos(phase='INFO'):
    """Print current position and flight state, return telemetry object."""
    t = get_telemetry(frame_id='map')
    print('[%s] x=%.2f y=%.2f z=%.2f | armed=%s mode=%s' % (
        phase, t.x, t.y, t.z, t.armed, t.mode))
    return t


def print_pos_fresh(phase, timeout=4.0):
    """Spin get_telemetry until x,y,z are all finite or timeout. Returns telem."""
    deadline = time.monotonic() + timeout
    t = None
    while time.monotonic() < deadline:
        t = _get_telemetry_robust(frame_id='map')
        if t.x == t.x and t.y == t.y and t.z == t.z:
            print('[%s] x=%.2f y=%.2f z=%.2f | armed=%s mode=%s' % (
                phase, t.x, t.y, t.z, t.armed, t.mode))
            return t
        time.sleep(0.1)
    print('WARN: %s telemetry NaN after %.1fs' % (phase, timeout))
    return t


# ---------------------------------------------------------------------------
# ArUco safety check
# ---------------------------------------------------------------------------

def _markers_used_age():
    """Seconds since the last /aruco_detect/markers_used update; +inf if never seen."""
    if _aruco_markers_used_time is None:
        return float('inf')
    return time.monotonic() - _aruco_markers_used_time


def _markers_pos_age():
    """Seconds since aruco_detect last reported >=1 usable marker; +inf if never."""
    if _aruco_markers_pos_time is None:
        return float('inf')
    return time.monotonic() - _aruco_markers_pos_time


def _on_vpe_pose(msg):
    """r2f (T35): /mavros/mavros/pose_cov callback; only a pose different from the last one counts."""
    global _vpe_pose_time, _vpe_pose_last, _vpe_pose_wd
    p, o = msg.pose.pose.position, msg.pose.pose.orientation
    key = (p.x, p.y, p.z, o.x, o.y, o.z, o.w)
    if key != _vpe_pose_last:
        _vpe_pose_last = key
        _vpe_pose_wd = _wd_stamp()              # r2h (W): one reading for both clocks
        _vpe_pose_time = _vpe_pose_wd[2]


def vision_pose_age():
    """Seconds since vpe_fix last published a NEW vision pose on /mavros/mavros/pose_cov; +inf if never.

    r2f (T35): this is "vision present" for the flight watchdogs (navigate_wait, safe_land, the example scripts).
    Raw /aruco_detect/markers_used frames do not count: vpe_fix rejects false detections, this age does not see
    them. A repeat of the same pose (vpe_fix repeats the last accepted pose for up to 0.5 s) does not count.
    """
    if _vpe_pose_time is None:
        return float('inf')
    return time.monotonic() - _vpe_pose_time


def _wd_stamp():
    """r2h (W): a vision-watchdog stamp (sim, hold-clock seconds, monotonic seconds).

    The hold clock is simple_offboard's (_hold_now()): the ROS clock under use_sim_time (SITL), else monotonic.
    A ROS clock that reads 0 (no /clock yet) counts as monotonic."""
    m = time.monotonic()
    try:
        clock = _node.get_clock()
        if clock.ros_time_is_active:
            t = clock.now().nanoseconds * 1e-9
            if t > 0.0:
                return (True, t, m)
    except Exception:
        pass
    return (False, m, m)


def _wd_age(stamp):
    """r2h (W): seconds since a _wd_stamp() on the same kind of clock (monotonic if the kind changed in between);
    a negative age (the clock went back) is +inf, so the watchdog fails toward landing."""
    now = _wd_stamp()
    age = now[1] - stamp[1] if now[0] == stamp[0] else now[2] - stamp[2]
    return age if age >= 0.0 else float('inf')


def _vision_silence_age():
    """r2g (S4): seconds without vision for the flight watchdogs (navigate_wait, safe_land).

    Since the last new vpe_fix pose; if none has come yet, since drone.py saw this flight armed. None while
    neither is known (disarmed and no pose yet): no watchdog. vision_pose_age() is unchanged.
    r2h (W): measured on simple_offboard's hold clock (_wd_stamp(), _wd_since()).
    """
    if _vpe_pose_time is not None:
        return _wd_since(_vpe_pose_time, _vpe_pose_wd)
    if _vision_arm_t is not None:
        return _wd_since(_vision_arm_t, _vision_arm_wd)
    return None


def _wd_since(mono_t, stamp):
    """r2h (W): the moment is mono_t (time.monotonic(), as in r2g); its hold-clock stamp is used only when it was
    taken at that same moment (else -- e.g. the moment was set by other code -- monotonic, exactly as r2g)."""
    if stamp is None or stamp[2] != mono_t:
        return time.monotonic() - mono_t
    return _wd_age(stamp)


def _wait_watching_vision(seconds, vision_timeout):
    """r2h (W): sleep `seconds` in slices of _VISION_WD_PERIOD; return early once the vision silence passes
    vision_timeout (or should_land is set), so the caller's loop runs its checks at once."""
    end = time.monotonic() + seconds
    while not should_land:
        left = end - time.monotonic()
        if left <= 0.0:
            return
        time.sleep(min(_VISION_WD_PERIOD, left))
        if _kill_poll() is not None:   # pg1h (A-06): the caller's loop ends the program at once
            return
        silence = _vision_silence_age()
        if silence is not None and silence > vision_timeout:
            return


# ---------------------------------------------------------------------------
# F1 (09.11.2026, r2b): keep the marker detector awake during the preflight
# ---------------------------------------------------------------------------
# The image's detector (aruco_detect.py) sleeps until the FCU is armed or in
# OFFBOARD and stays awake WAKE_HOLD_S (5 s) after each /aruco_detect/wake.
# A preflight (check_aruco, wait_yaw_lock, wait_position_stable,
# require_vpe_link, takeoff's vision wait) can take minutes, so a background
# thread repeats the wake every WAKE_PERIOD_S until the FCU is armed (then the
# detector's own gate keeps it on), the script shuts down, or WAKE_MAX_S pass
# after the last preflight call -- no permanent CPU load on the ground.
WAKE_PERIOD_S = 2.0
WAKE_MAX_S = 180.0
_wake_lock = threading.Lock()
_wake_thread = None
_wake_stop = None
_wake_deadline = 0.0


def fcu_armed(max_age=3.0):
    """pg1h (A-08, audit 12-15.12): is the vehicle armed -- True / False / None (not known: no /mavros/state within
    max_age s, or the FCU link down). MAVROS reports a lost link (and its own start) as connected=False, armed=False:
    that is "not known", never "disarmed". Cached data only, no service call."""
    s = get_fcu_status(max_age)
    if not (s['ok'] and s['connected']):
        return None
    return bool(s['armed'])


def _fcu_is_armed():
    """A bool for older callers (the mission broker 0.3.0 reads it as RealBackend.armed()). pg1h (A-08): `armed` of the
    last State WITH the FCU link up -- a link-loss State no longer reads as "disarmed" while the drone may be in the air
    (pg1g: False, so the broker neither tried a landing nor recorded the flight). Yes / no / not known: fcu_armed()."""
    return bool(_fcu_armed_link_up)


def _keep_detector_awake():
    """Start (or extend) the background wake. Idempotent; never raises."""
    global _wake_thread, _wake_stop, _wake_deadline
    try:
        with _wake_lock:
            _wake_deadline = time.monotonic() + WAKE_MAX_S
            if _wake_thread is not None and _wake_thread.is_alive():
                return
            pub = _node.create_publisher(Bool, '/aruco_detect/wake', 10)
            stop = threading.Event()

            def run():
                msg = Bool()
                msg.data = True
                try:
                    while not stop.is_set():
                        if _fcu_is_armed() or time.monotonic() > _wake_deadline:
                            break
                        pub.publish(msg)
                        stop.wait(WAKE_PERIOD_S)
                except Exception:
                    pass
                finally:
                    try:
                        _node.destroy_publisher(pub)
                    except Exception:
                        pass

            _wake_stop = stop
            _wake_thread = threading.Thread(target=run, name='aruco-wake', daemon=True)
            _wake_thread.start()
    except Exception as e:
        print('  WARN  detector wake not started: %s' % e)


def _stop_detector_wake():
    stop = _wake_stop
    if stop is not None:
        stop.set()
    t = _wake_thread
    if t is not None and t.is_alive() and t is not threading.current_thread():
        t.join(timeout=1.0)


# T25 (r2d, 09.11.2026): script lease. A flight script that died alone
# (SIGKILL, OOM, a crash of python itself) left the drone in OFFBOARD:
# simple_offboard kept streaming the last setpoint and the drone hovered
# (Gazebo k1_r2c_4059_kill_hover). From the first flight command on, this
# thread sends True on LEASE_TOPIC every LEASE_PERIOD_S. simple_offboard lands
# with its own /land when the lease is silent for script_lease_timeout (2 s)
# while armed in OFFBOARD; it never acts in another mode (the pilot's switch
# wins). Ctrl+C keeps the process, and so the lease, alive: safe_land runs as
# before. The lease ends with the process or in _shutdown().
LEASE_TOPIC = '/simple_offboard/script_lease'
LEASE_PERIOD_S = 0.5
_lease_lock = threading.Lock()
_lease_thread = None
_lease_stop = None


def _start_script_lease():
    """Start the lease once. Idempotent; never raises."""
    global _lease_thread, _lease_stop
    try:
        with _lease_lock:
            if _lease_thread is not None and _lease_thread.is_alive():
                return
            pub = _node.create_publisher(Bool, LEASE_TOPIC, 10)
            stop = threading.Event()

            def run():
                msg = Bool()
                msg.data = True
                warned = False
                while not stop.is_set():
                    # r2e: a failed publish must not end the lease for good
                    # (simple_offboard would land a healthy flight 2 s later)
                    try:
                        pub.publish(msg)
                    except Exception as e:
                        if not warned:
                            print('  WARN  script lease publish failed (retrying): %s' % e)
                            warned = True
                    stop.wait(LEASE_PERIOD_S)

            _lease_stop = stop
            _lease_thread = threading.Thread(target=run, name='script-lease', daemon=True)
            _lease_thread.start()
    except Exception as e:
        print('  WARN  script lease not started: %s' % e)


def _lease_listener_missing():
    """pg1h (A-01, audit 12-15.12): None when simple_offboard subscribes to LEASE_TOPIC, else why a takeoff is refused.
    The lease is the last insurance when the program dies (simple_offboard lands); the repository's simple_offboard
    (c8c180d1) has no lease, so an image built from it would leave a dead program's drone flying. Waits up to
    _LEASE_SUB_WAIT_S for the ROS graph (discovery). Fails closed: no answer = no subscriber."""
    end = time.monotonic() + _LEASE_SUB_WAIT_S
    err = ''
    while True:
        try:
            if int(_node.count_subscribers(LEASE_TOPIC)) > 0:
                return None
        except Exception as e:
            err = ' (%s)' % e
        if should_land or time.monotonic() >= end:
            break
        time.sleep(0.1)
    return ('nobody listens to the script lease %s%s: simple_offboard without the lease would leave the drone flying '
            'if this program died -- takeoff refused' % (LEASE_TOPIC, err))


def _stop_script_lease():
    stop = _lease_stop
    if stop is not None:
        stop.set()
    t = _lease_thread
    if t is not None and t.is_alive() and t is not threading.current_thread():
        t.join(timeout=1.0)


def check_aruco(timeout=10, min_markers=1):
    """
    Wait until at least `min_markers` ArUco markers are visible.

    Returns the list of visible marker IDs on success, or [] on timeout.
    Single-marker geometry is fragile (mirror flip in IPPE_SQUARE), so
    autonomous flight should require min_markers >= 2 to lock yaw_world.
    """
    _init()
    print('=== ARUCO CHECK (min_markers=%d) ===' % min_markers)
    print('Waiting for ArUco markers (timeout %ds)...' % timeout)
    result = {'ids': []}

    def cb(msg):
        if msg.markers and len(msg.markers) >= min_markers:
            result['ids'] = [m.id for m in msg.markers]

    sub = _node.create_subscription(MarkerArray, '/aruco_detect/markers', cb, 1)
    _keep_detector_awake()   # F1: detector awake from here until arming
    deadline = time.monotonic() + timeout
    try:
        while rclpy.ok() and not result['ids']:
            if time.monotonic() > deadline:
                print('ERROR: <%d ArUco markers detected after %ds.' % (min_markers, timeout))
                return []
            time.sleep(0.2)
    finally:
        _node.destroy_subscription(sub)
    print('ArUco markers visible: %s -- OK' % result['ids'])
    return result['ids']


def require_aruco(min_markers=1, timeout=15.0):
    """
    Preflight: insist on at least `min_markers` ArUco markers in view.

    Default is 1 — single-marker flight is supported via the slow yaw-lock
    path in aruco_detect (3s of consistent observation). For pure multi-marker
    operation pass min_markers=2 to skip the slow path entirely.

    Raises RuntimeError if not satisfied — caller usually exits or aborts.
    """
    ids = check_aruco(timeout=timeout, min_markers=min_markers)
    if len(ids) < min_markers:
        raise RuntimeError(
            'require_aruco: need >=%d markers, got %d' % (min_markers, len(ids)))
    return ids


def wait_yaw_lock(timeout=15.0):
    """
    Wait until aruco_detect publishes /aruco_detect/yaw_locked = True.

    Yaw lock means we have observed >=2 markers continuously for >=1.5s; from
    that point on, single-marker frames disambiguate via the locked yaw and
    survive the velocity gate. Without yaw lock, autonomous flight WILL
    eventually hit the IPPE mirror flip when down to a single marker.
    """
    _init()
    _keep_detector_awake()   # F1: keep the detector awake until arming
    print('=== WAITING FOR YAW LOCK (timeout %.0fs) ===' % timeout)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and not _aruco_yaw_locked:
        m_age = _markers_used_age()
        print('  markers_used=%d age=%.1fs yaw_locked=%s' % (
            _aruco_markers_used,
            (m_age if m_age != float('inf') else -1.0),
            _aruco_yaw_locked))
        time.sleep(0.5)
    if _aruco_yaw_locked:
        print('  yaw_locked=True -- OK')
        return True
    print('ERROR: yaw lock not acquired within %.0fs' % timeout)
    return False


def yaw_lock_age():
    """Seconds since /aruco_detect/yaw_locked last reported True. Returns math.inf if never seen."""
    if _aruco_yaw_locked_last_true_time is None:
        return math.inf
    return (_node.get_clock().now() - _aruco_yaw_locked_last_true_time).nanoseconds / 1e9


def require_vpe_link(min_hz=8.0, window=2.0, timeout=15.0):
    """Block until /mavros/mavros/pose_cov sustains min_hz over `window` seconds.

    Raises RuntimeError on timeout. Detects vpe_fix self-lock or upstream
    silence (z-jump self-lock incident 2026-05-26): if vpe_fix's gate is
    stuck, pose_cov stops flowing and EKF2 will fly on baro+IMU only.
    """
    _init()
    _keep_detector_awake()   # F1: keep the detector awake until arming
    from geometry_msgs.msg import PoseWithCovarianceStamped as _PWCS
    from rclpy.qos import QoSProfile as _QoS, ReliabilityPolicy as _RP, DurabilityPolicy as _DP
    import collections as _collections

    stamps = _collections.deque()
    done = {'ok': False}
    needed = max(1, int(min_hz * window))

    def _cb(_msg):
        t = time.monotonic()
        stamps.append(t)
        cutoff = t - window
        while stamps and stamps[0] < cutoff:
            stamps.popleft()
        if len(stamps) >= needed:
            done['ok'] = True

    # BEST_EFFORT to match MAVROS publisher QoS (RELIABLE sub would silently drop messages).
    qos = _QoS(depth=5)
    qos.reliability = _RP.BEST_EFFORT
    qos.durability  = _DP.VOLATILE
    sub = _node.create_subscription(
        _PWCS, '/mavros/mavros/pose_cov', _cb, qos)
    try:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if done['ok']:
                return
            time.sleep(0.1)
        rate = len(stamps) / window if stamps else 0.0
        raise RuntimeError(
            'require_vpe_link: pose_cov %.1f Hz < %.1f Hz over %.1fs '
            '(check vpe_fix gate / ArUco visibility)'
            % (rate, min_hz, window))
    finally:
        _node.destroy_subscription(sub)


# ---------------------------------------------------------------------------
# Position stability check
# ---------------------------------------------------------------------------

def wait_position_stable(stable_secs=3.0, tolerance=0.15, timeout=30.0,
                         require_multi_markers=False, tolerance_adaptive=True):
    """
    Wait until EKF2 position is valid AND (optionally) ArUco geometry is reliable.

    Default mode (single-marker tolerant): stability requires only that telemetry
    is non-NaN and successive samples stay within `tolerance`. The yaw-lock path
    in aruco_detect (single- or multi-marker) is what guards against IPPE flips,
    so this function does not need to insist on >=2 markers.

    Strict mode (require_multi_markers=True): also requires >=2 markers in the
    last 1.0s for the entire stability window. Use this when you want to skip
    the slow single-marker yaw-lock path entirely.

    tolerance_adaptive (default True): mirror navigate_wait's adaptive tolerance
    — relax to 0.30 m when only one marker is visible (single-marker PnP Z is
    pitch/roll coupled, so a static drone still shows ~10-20cm position jitter),
    keep the strict 0.15 m floor when >=2 markers locked.

    Transient NaN readings (<2s) are ignored — they are TF2 timing gaps.
    Returns True when stable, False on timeout.
    """
    _init()
    _keep_detector_awake()   # F1: keep the detector awake until arming
    base_tolerance = tolerance
    print('=== POSITION STABLE CHECK ===')
    print('Waiting for stable position (%.1fs window, timeout %.0fs, multi=%s, adaptive=%s)...'
          % (stable_secs, timeout, require_multi_markers, tolerance_adaptive))
    deadline = time.monotonic() + timeout
    stable_since = None
    last_pos = None
    nan_since = None

    while time.monotonic() < deadline:
        t = get_telemetry(frame_id='map')
        if math.isnan(t.x) or math.isnan(t.y):
            if nan_since is None:
                nan_since = time.monotonic()
            nan_secs = time.monotonic() - nan_since
            if nan_secs > 2.0:
                stable_since = None
                last_pos = None
                print('  position: NaN for %.1fs -- EKF2 not converged' % nan_secs)
            time.sleep(0.5)
            continue

        nan_since = None

        if tolerance_adaptive:
            mu = _aruco_markers_used
            m_age = _markers_used_age()
            if mu == 1 and m_age <= 1.5:
                tolerance = max(base_tolerance, 0.30)
            else:
                tolerance = base_tolerance

        pos = (t.x, t.y, t.z)
        if last_pos is not None:
            jump = math.sqrt((pos[0] - last_pos[0])**2 + (pos[1] - last_pos[1])**2)
            if jump > tolerance:
                stable_since = None
                print('  position jumped %.3fm (tol=%.2f) -- resetting stability window' % (jump, tolerance))
        last_pos = pos

        markers_ok = True
        if require_multi_markers:
            m_age = _markers_used_age()
            markers_ok = (_aruco_markers_used >= 2 and m_age <= 1.0)
            if not markers_ok:
                stable_since = None

        if stable_since is None and markers_ok:
            stable_since = time.monotonic()

        elapsed = (time.monotonic() - stable_since) if stable_since is not None else 0.0
        print('  position: x=%.3f y=%.3f z=%.3f | markers=%d yaw=%s | stable %.1fs/%.1fs' % (
            t.x, t.y, t.z,
            _aruco_markers_used, _aruco_yaw_locked,
            elapsed, stable_secs))
        if stable_since is not None and elapsed >= stable_secs:
            print('  position stable -- OK')
            return True
        time.sleep(0.5)

    print('ERROR: position not stable after %.0fs' % timeout)
    return False


# ---------------------------------------------------------------------------
# Core navigation primitive
# ---------------------------------------------------------------------------

def navigate_wait(x=0.0, y=0.0, z=0.0, yaw=float('nan'), speed=0.5, frame_id='body',
                  tolerance=0.2, auto_arm=False, phase='FLIGHT', timeout=60.0,
                  tolerance_adaptive=False, vision_timeout=6.0, settle_speed=None):
    """
    Send a navigation command and block until the drone reaches the target.
    Returns True if reached within tolerance, False on timeout/disarm/interrupt,
    or when the pilot / a PX4 failsafe has control (then the guards below never
    switch the mode: pilot wins, A4).

    If tolerance_adaptive=True, override `tolerance` based on the current
    /aruco_detect/markers_used: >=2 markers -> 0.15 m, ==1 marker -> 0.25 m,
    otherwise the passed-in `tolerance` is kept.

    settle_speed (F7, r2d; default None = arrive at the first sample within
    tolerance, as before): also require the horizontal speed below
    settle_speed m/s on 2 successive samples within tolerance, so the point
    counts only once the drone has nearly stopped there.
    """
    global _vision_abort, _last_map_target_z
    _init()
    _raise_if_killed(phase)   # pg1h (A-06)
    if tolerance_adaptive:
        mu = _aruco_markers_used
        if mu >= 2:
            tolerance = 0.15
        elif mu == 1:
            tolerance = 0.25
        print('navigate_wait: adaptive tolerance=%.2f (markers_used=%d)' % (tolerance, mu))
    res = None
    for attempt in range(5):
        if should_land:
            _node.get_logger().warn('Navigate retry aborted -- should_land=True')
            return False
        res = navigate(x=x, y=y, z=z, yaw=yaw, speed=speed,
                       frame_id=frame_id, auto_arm=auto_arm)
        if res.success:
            break
        if res.message.startswith(FLOOR_LOST_REFUSAL):   # pg1h (A-03): no new target went out; ask for the landing (again)
            _node.get_logger().error('Navigate failed: ' + res.message)
            _floor_lost(res.message[len(FLOOR_LOST_REFUSAL):], phase)
            return False
        _raise_if_killed(phase)   # pg1h (A-06)
        # pg1h (A-10): only simple_offboard's "No local position" is retried (the pose comes a moment after a mode switch);
        # an arming failure ("Arming timed out: <PX4 text>") or another text that merely contains "position" is final
        if 'No local position' in res.message:
            _node.get_logger().warn('Navigate attempt %d failed: %s -- retrying' % (
                attempt + 1, res.message))
            # Sleep in slices so Ctrl-C aborts within ~50 ms.
            for _ in range(10):
                if should_land:
                    break
                time.sleep(0.05)
        else:
            break
    if should_land and (res is None or not res.success):
        return False
    if not res.success:
        _node.get_logger().error('Navigate failed: ' + res.message)
        return False
    # pg1i (A-02): the setpoint before this command (None: unknown -- the first command of a flight in this process, or one
    # after a 'body' move); from now on this command's target is the setpoint
    z_prev = _last_map_target_z
    _last_map_target_z = float(z) if frame_id == 'map' and z == z else None

    # r2jv11m3fl3b: with the floor hold the first navigate_target after a new target may still be the old one
    # (_floor_target_fresh): no arrival until it agrees with the target sent. None (hold off, frame not
    # rewritten): as before.
    expect = _floor_target_sent if FLOOR_HOLD else None
    t_resp = time.monotonic()   # r2jv11m3fl3c (М1): the navigate reply
    deadline = time.monotonic() + timeout
    # Catastrophic-EKF-divergence guard. Set on first valid sample.
    last_pos = None    # (x, y, z) from previous iteration
    last_t = None      # time of the previous sample (pg1h A-12: monotonic, was wall time)
    settled = 0        # F7: successive samples within tolerance below settle_speed
    z_low = None       # pg1i (A-02): the lowest fresh z of this command
    while rclpy.ok() and not should_land:
        _raise_if_killed(phase)   # pg1h (A-06)
        telem = get_telemetry(frame_id='navigate_target')
        t = _get_telemetry_robust(frame_id='map')
        dist = math.sqrt(telem.x**2 + telem.y**2 + telem.z**2)
        if expect is not None:
            fresh, telem = _floor_target_fresh(expect, telem, t_resp)
            dist = math.sqrt(telem.x**2 + telem.y**2 + telem.z**2)
            if fresh:
                expect = None
        print('[%s] x=%.2f y=%.2f z=%.2f | dist=%.2f' % (
            phase, t.x, t.y, t.z, dist))
        if not t.armed:
            known, f_armed, f_mode = _fcu_mode_state()
            if not known:
                _node.get_logger().warn('FCU state unknown -- stopping navigation.')
            elif f_armed:
                _node.get_logger().warn('Telemetry does not confirm armed state -- stopping navigation.')
            else:
                _node.get_logger().warn('Drone disarmed unexpectedly -- stopping.')
            return False
        # Pilot wins (A4, 2026-10-13): the pilot (RC mode switch) or a PX4
        # failsafe took the armed vehicle out of OFFBOARD. Stop before the
        # guards below, so none of them lands it (/land or AUTO.LAND).
        known, f_armed, f_mode = _fcu_mode_state()
        if known and f_armed and f_mode != 'OFFBOARD':
            _node.get_logger().warn(
                'pilot/failsafe has control (armed, mode=%s) -- %s stopped, '
                'mode left as is' % (f_mode, phase))
            return False
        # Vision watchdog (drift fix 2026-06-10): once vision has been seen,
        # >vision_timeout without a usable (>=1 marker) frame means the vpe
        # gate has closed (its freshness windows are 1.0/1.5 s + 0.5 s
        # hysteresis) and EKF2 is coasting on IMU+baro. Chasing the setpoint
        # in a diverging frame physically drives the drone away from the
        # markers — land now. Takeoff passes a larger value: motor spin-up
        # vibration + the marker leaving the frame at ground level make a
        # vision gap during the climb expected, not an emergency.
        # r2f (T35): vision = a NEW pose vpe_fix published (vision_pose_age()); raw markers_used frames that
        # vpe_fix rejected (false detections) no longer extend it.
        # r2g (S4): with no vpe_fix pose yet, "no vision" counts from the arm (_vision_silence_age()).
        silence = _vision_silence_age()
        if t.armed and silence is not None and silence > vision_timeout:
            _vision_abort = True
            _node.get_logger().error(
                'Vision lost for %.1fs (no new vpe_fix pose%s, limit %.1fs) -- EKF '
                'is coasting, landing'
                % (silence, '' if _vpe_pose_time is not None else ' since the arm', vision_timeout))
            _land_if_offboard()
            return False
        # r2jv11m3fl: floor hold lost (floor_frame silent > 1.5 s, or the rangefinder invalid > 3 s): land like the
        # guards around; a shorter rangefinder gap flies on at the frozen floor (simple_offboard keeps the last TF)
        floor_why = _floor_land_reason()   # pg1h (A-03): also a landing asked before and not confirmed
        if t.armed and floor_why is not None:
            _floor_lost(floor_why, phase)   # r2jv11m3fl3c: once per flight (the watcher may have landed already)
            return False
        # Stale-telemetry watchdog: _get_telemetry_robust(allow_stale=True)
        # keeps returning a frozen cached position on NaN, so prolonged NaN
        # previously went unnoticed (and blinded the jump guard below).
        telem_stale = _telem_staleness('map')
        if t.armed and telem_stale > 5.0:
            _vision_abort = True
            _node.get_logger().error(
                'Telemetry stale for %.1fs (NaN position) -- '
                'landing' % telem_stale)
            _land_if_offboard()
            return False
        # Safety: detect EKF divergence (single-marker IPPE flip cascades).
        # Skip when telemetry is NaN — that is a transient TF gap, not a glitch.
        # Also skip cached (stale) samples: comparing a frozen position to
        # itself yields jump=0 and silently disables this guard.
        if telem_stale < 0.2 and not (math.isnan(t.x) or math.isnan(t.y) or math.isnan(t.z)):
            z_low = t.z if z_low is None else min(z_low, t.z)   # pg1i (A-02)
            # Below-floor guard (A7, 2026-10-13): measured from the height
            # recorded at arm time (0.0 if this script did not arm). An EKF z
            # this far under the floor is a diverged estimate, so land like
            # the other guards; a mid-air disarm (the old action) would drop
            # a drone that may really be 1-2 m up, and PX4 denies it anyway.
            floor_z = _arm_ref_z if _arm_ref_z is not None else 0.0
            if t.z < floor_z - 0.5:
                _vision_abort = True
                _node.get_logger().error(
                    'EKF z=%.2f is %.2f m below the height at arm (%.2f) -- '
                    'EKF diverged, landing'
                    % (t.z, floor_z - t.z, floor_z))
                _land_if_offboard()
                return False
            # Upper-altitude runaway guard (symmetric to the below-ground check
            # above): a slow upward EKF drift never trips the 3 m/s jump guard.
            # pg1i (A-02, owner 17.12 «Да, исправить»): pg1h compared with the target only, so a descent of more than 0.6 m in
            # one command was a "runaway climb" from its first sample (Gazebo PC 17.12, a02 3/3). Now the reference is the
            # HIGHER of the target and the LOWER of (the previous setpoint, the lowest fresh z of this command): a descent
            # passes; it is never below the target (never stricter than pg1h); for a climb or level flight it is the target
            # (the previous setpoint is not higher), so exactly pg1h; a measured z above the setpoint (EKF drift, a glitch, NaN
            # at the start) never raises it. Previous setpoint unknown: the target, as pg1h. The margin 0.6 m is the same.
            ref_z = z if z_prev is None else max(z, min(z_prev, z_low))
            if frame_id == 'map' and t.z > ref_z + 0.6:
                _vision_abort = True
                _node.get_logger().error(
                    'Altitude overshoot: z=%.2f > %.2f +0.6 (target %.2f, previous target %s) -- runaway '
                    'climb, landing' % (t.z, ref_z, z, 'unknown' if z_prev is None else '%.2f' % z_prev))
                _land_if_offboard()
                return False
            now = time.monotonic()
            if last_pos is not None and last_t is not None:
                dt = now - last_t
                jump = math.sqrt((t.x - last_pos[0])**2 +
                                 (t.y - last_pos[1])**2 +
                                 (t.z - last_pos[2])**2)
                if dt > 0 and jump / dt > 3.0:
                    _node.get_logger().error(
                        'Position jump %.2fm in %.2fs (%.1f m/s) -- '
                        'EKF likely diverged, landing' % (jump, dt, jump / dt))
                    # PX4 rejects arming(False) while airborne; AUTO.LAND is
                    # the only way for the script to force the FCU down.
                    _land_if_offboard()
                    return False
            last_pos = (t.x, t.y, t.z)
            last_t = now
        if dist < tolerance and expect is None:
            if settle_speed is None:
                return True
            # F7 (r2d): count the point only once the drone has nearly stopped
            # there; a NaN speed compares False and does not count
            v_xy = math.hypot(t.vx, t.vy)
            settled = settled + 1 if v_xy < settle_speed else 0
            if settled >= 2:
                return True
        else:
            settled = 0
        if time.monotonic() > deadline:
            _node.get_logger().warn('Navigate timed out after %.0fs (dist=%.2f)' % (timeout, dist))
            return False
        # r2h (W): the same 0.5 s step, the vision watchdog looked at every 0.1 s
        _wait_watching_vision(0.5, vision_timeout)
    return False


# ---------------------------------------------------------------------------
# High-level flight commands
# ---------------------------------------------------------------------------

def takeoff(height=1.0, speed=0.4, vision_timeout=25.0):
    """Arm the drone and climb to height meters above the current position.

    vision_timeout: vision-watchdog limit for the climb leg. Spin-up
    vibration and the marker filling/leaving the frame at ground level
    routinely blank detection for several seconds; 25 s covers arming +
    a slow climb to re-acquisition altitude while still bounding an
    IMU/baro-only coast.

    Pilot wins (A4, 2026-10-13): refused -- prints why, returns False --
    when the FCU state is unknown or the vehicle is armed and not in
    OFFBOARD (the pilot or a PX4 failsafe has control). The mode of an armed
    vehicle is never switched: a retry after an AUTO.LAND abort used to put
    the airborne drone in STABILIZED, which with the throttle stick low
    drops it. Returns True when the target height was reached.
    """
    _init()
    _keep_detector_awake()   # F1: keep the detector awake until arming
    known, armed, mode = _fcu_mode_state(wait=_FCU_STATE_WAIT)
    reason = _no_control_reason(known, armed, mode)
    if reason is not None:
        print('takeoff refused: ' + reason)
        return False
    non_arm_modes = ('AUTO.LAND', 'AUTO.RTL', 'AUTO.LOITER',
                     'AUTO.MISSION', 'AUTO.TAKEOFF')
    # Disarmed on the ground only: leave an AUTO.* mode (e.g. AUTO.LAND
    # after the last landing) before auto_arm asks for OFFBOARD.
    if not armed and mode in non_arm_modes:
        print('Mode is %s -- switching to STABILIZED' % mode)
        try:
            set_mode('STABILIZED')
        except Exception as e:
            _node.get_logger().warn('set_mode STABILIZED failed: %s' % e)
        # set_mode is async on PX4 -- poll until mode actually changed.
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if _fcu_mode_state()[2] not in non_arm_modes:
                break
            time.sleep(0.1)
    t = _get_telemetry_robust(frame_id='map')
    # After mode switch the FCU briefly publishes NaN local position
    # (TF gap between LP and map frame). simple_offboard rejects navigate
    # with "No local position" for the first 1-2 attempts. Wait up to 1 s
    # for fresh, finite telemetry before issuing navigate.
    settle_deadline = time.monotonic() + 1.0
    while time.monotonic() < settle_deadline and not should_land:
        t = _get_telemetry_robust(frame_id='map')
        if not (math.isnan(t.x) or math.isnan(t.y) or math.isnan(t.z)):
            break
        time.sleep(0.05)
    # Lock X/Y in map frame using current position so arming/setpoint timing
    # cannot shift the horizontal target (body→map transform race).
    if _vpe_pose_time is None:
        # r2g (S4): no pose yet -- the watchdog counts from the arm and lands after vision_timeout without one
        _node.get_logger().warn('takeoff: no vpe_fix pose seen yet -- landing if none arrives within %.1fs of the arm'
                                % vision_timeout)
    print('=== TAKEOFF to %.1fm ===' % height)
    return navigate_wait(x=t.x, y=t.y, z=t.z + height, speed=speed, frame_id='map',
                         auto_arm=True, phase='TAKEOFF', tolerance=0.15, timeout=30.0,
                         vision_timeout=vision_timeout)


def fly_to(x, y, z=1.0, speed=0.5, tolerance=0.2, tolerance_adaptive=False,
           settle_speed=None):
    """Fly to absolute map coordinates (x, y, z).

    settle_speed (F7, r2d): see navigate_wait; None keeps the old arrival.
    """
    _init()
    print('=== FLY TO (%.2f, %.2f, %.2f) ===' % (x, y, z))
    return navigate_wait(x=x, y=y, z=z, speed=speed, frame_id='map', phase='FLY_TO',
                         tolerance=tolerance, tolerance_adaptive=tolerance_adaptive,
                         settle_speed=settle_speed)


def move(x=0, y=0, z=0, speed=0.5):
    """Move relative to the drone current position and heading. True on arrival.

    r2jv11m3fl: with the floor hold on, navigate() sends the target in the floor frame (from the pose and yaw
    in it), so the height after a move is held above the floor like after fly_to.
    """
    _init()
    print('=== MOVE by (%.2f, %.2f, %.2f) ===' % (x, y, z))
    return navigate_wait(x=x, y=y, z=z, speed=speed, frame_id='body', phase='MOVE')


def hover(seconds=3.0):
    """Hold current position for the given number of seconds.

    Returns True after the full hold. Pilot wins (A4): when the pilot or a
    PX4 failsafe has control (or the FCU state is unknown) nothing is sent
    and it returns False at once -- a navigate here would restart the
    setpoint stream and could pull PX4 back into OFFBOARD out of a failsafe.
    """
    global should_land
    if should_land:
        return False
    _init()
    _raise_if_killed('hover')   # pg1h (A-06)
    if not _set_mode_client.wait_for_service(timeout_sec=5.0):
        raise Exception('Service %s not available' % _set_mode_client.srv_name)
    reason = _no_control_reason(*_fcu_mode_state(wait=_FCU_STATE_WAIT))
    if reason is not None:
        print('hover: %s -- not hovering' % reason)
        return False
    t = _get_telemetry_robust(frame_id='map')
    res = navigate(x=t.x, y=t.y, z=t.z, yaw=math.nan,
                   speed=0.3, frame_id='map', auto_arm=False)
    if not res.success:
        print('hover: navigate rejected: ' + res.message)
    print('Hovering %.1fs...' % seconds)
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not should_land:
        _raise_if_killed('hover')   # pg1h (A-06)
        known, armed, mode = _fcu_mode_state()
        if known and armed and mode != 'OFFBOARD':
            print('hover: pilot/failsafe has control (armed, mode=%s) -- stopped' % mode)
            return False
        floor_why = _floor_land_reason() if known and armed else None   # r2jv11m3fl; pg1h (A-03)
        if floor_why is not None:
            print('hover: floor hold lost: %s -- landing' % floor_why)
            _floor_lost(floor_why, 'hover')   # r2jv11m3fl3c: once per flight
            return False
        time.sleep(0.1)
    return bool(res.success) and not should_land


def safe_land(x=None, y=None, precision_speed=0.2, precision_tolerance=0.07,
              timeout=25.0):
    """Land with optional precision approach above the given x, y point.

    Landing descent rate (MPC_LAND_SPEED) is set globally by vpe_fix.py at
    boot; this function must not write that PX4 param. The precision_speed
    / precision_tolerance kwargs control the XY approach navigation only.

    Descent verification (z-jump self-lock incident 2026-05-26): the old
    "armed=False -> landed" check accepted a failsafe-disarm at altitude as
    success. Now we require a fresh disarmed FCU state, z<0.20 m or a height
    within 0.20 m of the arm height, and |vz|<0.10 m/s for 0.5 s. A confirmed
    disarm above 0.50 m outside the arm-height band is treated as a fall
    (pg1h A-14: LandingNotConfirmed, code 2; was sys.exit(2)) -- only when the
    height at arm is known. An unknown state cannot confirm touchdown. On
    timeout: LandingNotConfirmed, code 3 (was exit(3)).

    Pilot wins (A4, 2026-10-13): if the vehicle is armed and not in OFFBOARD
    (the pilot took over with the RC, or PX4 entered a failsafe mode), or
    they take over during the descent, nothing is sent -- no approach, no
    /land, no AUTO.LAND switch -- and it returns False. Armed in AUTO.LAND
    is a landing already in progress (usually a navigate_wait guard of this
    script switched to it after an abort): nothing is sent either, but the
    descent is watched as below, so the script still ends only after
    touchdown. Returns True once landed and disarmed.
    """
    _init()
    # Capture before commands: the disarm callback clears the global reference.
    ref_z = _arm_ref_z
    last_ref_z = _last_arm_ref_z
    if _kill_poll() is not None:   # pg1h (A-06): the pilot's kill switch in this flight
        print('safe_land: pilot %s -- the Pi released the vehicle, no commands sent' % _kill_seen)
        return False

    known, armed, mode = _fcu_mode_state(wait=_FCU_STATE_WAIT)
    if ref_z is None and known and not armed:
        # Already disarmed (e.g. a ground-hold DISARM after a guard): touchdown
        # is judged against the last arm height, a platform included
        ref_z = last_ref_z
    if known and armed and mode == 'AUTO.LAND':
        print('safe_land: landing already in progress (AUTO.LAND) -- no commands '
              'sent, watching the descent')
        return _watch_descent(timeout, ref_z)
    if known and armed and mode != 'OFFBOARD':
        print('safe_land: pilot/failsafe has control (armed, mode=%s) -- '
              'no commands sent' % mode)
        return False
    if not known:
        # Only /land below: simple_offboard lands only from OFFBOARD and
        # checks the state itself.
        print('safe_land: FCU state unknown -> straight /land (no approach/hover)')

    # Fix #3B (2026-05-27): defend against NaN XY propagating from a stale START telem.
    if x is None or y is None or \
       (isinstance(x, float) and math.isnan(x)) or \
       (isinstance(y, float) and math.isnan(y)):
        print('safe_land: precision XY=NaN -> straight land (no precision approach)')
        x, y = None, None

    # Drift fix (2026-06-10): never fly a blind precision approach. If the
    # mission aborted on vision loss, or markers are silent right now, the
    # EKF position cannot be trusted — navigating to (x, y) may carry the
    # drone metres away. Land in place instead.
    # r2f (T35): "silent" = no new vpe_fix pose for >3 s (raw detector frames no longer count)
    # r2g (S4): with no pose yet, counted from the arm
    silence = _vision_silence_age()
    if x is not None and (_vision_abort or
                          (silence is not None and silence > 3.0)):
        print('safe_land: vision unhealthy -> straight land (no precision approach)')
        x, y = None, None

    if known and x is not None and y is not None:
        t = _get_telemetry_robust(frame_id='map')
        print('Precision approach to (%.2f, %.2f)...' % (x, y))
        navigate_wait(x=x, y=y, z=t.z, speed=precision_speed,
                      frame_id='map', tolerance=precision_tolerance,
                      phase='APPROACH')

    if known:
        hover(seconds=1.5)

    print('=== LANDING ===')
    landing_ok = False
    not_ours = False
    try:
        res = land()
        if res.success:
            landing_ok = True
        else:
            _node.get_logger().warn('Land command rejected: ' + res.message)
            not_ours = any(s in res.message for s in _LAND_NOT_OURS)
    except Exception as e:
        _node.get_logger().error('Land service error: ' + str(e))

    # Fallback: /land failed (simple_offboard down, busy or timed out) while
    # the Pi still holds the vehicle in OFFBOARD -> AUTO.LAND directly, or a
    # DISARM first inside the takeoff's ground hold (_land_fallback). Pilot wins: an armed vehicle in any
    # other mode (the pilot or a PX4 failsafe moved it out of OFFBOARD) is
    # never switched from here, nor after /land was refused for that reason
    # (then the descent check below decides, once this script's state shows
    # the new mode); AUTO.LAND (e.g. a /land that timed out but switched late)
    # is watched.
    if not landing_ok and not not_ours:
        known, armed, mode = _fcu_mode_state()
        if known and armed and mode == 'OFFBOARD':
            _land_fallback(in_hold=_in_takeoff_hold())
        elif known and armed and mode != 'AUTO.LAND':
            print('safe_land: pilot/failsafe has control (armed, mode=%s) -- '
                  'no AUTO.LAND fallback' % mode)
            return False
    return _watch_descent(timeout, ref_z)


def _watch_descent(timeout, ref_z=None):
    """safe_land's read-only descent check: True once landed and disarmed.

    Sends nothing. Returns False when the pilot or a PX4 failsafe takes the
    armed vehicle out of AUTO.LAND/OFFBOARD. pg1h (A-14): raises
    LandingNotConfirmed (a SystemExit: the program still ends; pg1g called
    sys.exit) on a fall (code 2) or when it does not land within timeout s
    (code 3). Without the height at arm (ref_z None) a disarm cannot be told
    from a fall: no fall verdict; a disarm that z < 0.20 does not confirm
    returns False after 0.5 s.
    """
    descent_ok_since = None
    noref_since = None   # pg1h (A-14)
    t0 = time.monotonic()
    last_print = 0.0
    while True:
        known, f_armed, f_mode = _fcu_mode_state()
        disarmed = known and not f_armed
        t = _get_telemetry_robust(frame_id='map')
        z  = t.z  if t.z  is not None else float('nan')
        vz = t.vz if t.vz is not None else float('nan')
        armed = f_armed if known else 'unknown'
        now = time.monotonic()
        if now - last_print > 0.5:
            vz_str = ('%.2f' % vz) if vz == vz else 'nan'
            z_str  = ('%.2f' % z)  if z == z  else 'nan'
            print('[LAND] z=%s vz=%s armed=%s' % (z_str, vz_str, armed))
            last_print = now

        # Pilot wins: AUTO.LAND (ours, or one already in progress) or OFFBOARD
        # (switch still pending) are the only armed modes expected here. Any
        # other one means the pilot or a PX4 failsafe took over: stop
        # supervising, change nothing.
        if known and f_armed and f_mode not in ('AUTO.LAND', 'OFFBOARD'):
            print('safe_land: pilot/failsafe has control (armed, mode=%s) -- '
                  'stopped watching the descent' % f_mode)
            return False

        # The arm-height band also covers landing back on an elevated platform.
        # Never interpret an unknown FCU state as disarmed.
        on_takeoff_level = ref_z is not None and (z == z) and abs(z - ref_z) < 0.20
        if disarmed and (z == z) and (z < 0.20 or on_takeoff_level) \
                and (vz == vz) and abs(vz) < 0.10:
            if descent_ok_since is None:
                descent_ok_since = now
            elif now - descent_ok_since >= 0.5:
                print('Landed and disarmed.')
                return True
        else:
            descent_ok_since = None

        # Failsafe-disarm at altitude == drone fell. pg1h (A-14): only against the height at arm -- without it a disarmed
        # drone on the ground with a high EKF z (e6b1 26.11: 1.27 m) was called a fall
        if disarmed and ref_z is not None and (z == z) and z > 0.50 and not on_takeoff_level:
            text = ('CRITICAL: failsafe disarm at altitude z=%.2f vz=%s -- drone fell from height'
                    % (z, ('%.2f' % vz) if vz == vz else 'nan'))
            print(text)
            raise LandingNotConfirmed(2, text)

        # pg1h (A-14): disarmed, the height at arm unknown, z not under 0.20: neither landed nor fell can be said
        if disarmed and ref_z is None and not (z == z and z < 0.20):   # under 0.20: the old landed check decides (review М2)
            if noref_since is None:
                noref_since = now
            elif now - noref_since >= 0.5:
                print('safe_land: disarmed, but the height at arm is unknown (this script did not arm the drone) -- '
                      'touchdown not confirmed (z=%s)' % (('%.2f' % z) if z == z else 'nan'))
                return False
        else:
            noref_since = None

        if (now - t0) > timeout:
            z_str = ('%.2f' % z) if z == z else 'nan'
            text = 'LAND TIMEOUT: drone failed to descend, z=%s' % z_str
            print(text)
            raise LandingNotConfirmed(3, text)

        time.sleep(0.1)
