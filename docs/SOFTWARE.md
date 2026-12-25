# Bumblebee.O — Software Description

*Educational quadcopter «BUMBLEBEE.O». Version of this description: 2026-12-25 (state of the lab drone on 2026-12-18). Русская версия: [SOFTWARE_RU.md](SOFTWARE_RU.md).*

This page describes the software that runs on the Bumblebee drones **today** and how students work with it.
Downloads (SD-card image, updates, ground station, simulator) are on the [main page of this repository](../README.md).

> **Two code lines.**
> - **Release line (downloads):** drone SD image **1.0.1** + update **1.0.2**, ground station **GCS 1.4.1**. Their sources stay
>   reachable through the git tags [`v1.0.2`](https://github.com/futureLabKezad/bumblebee-students/tree/v1.0.2) and
>   [`gcs-v1.4.1`](https://github.com/futureLabKezad/bumblebee-students/tree/gcs-v1.4.1).
> - **Lab line (Future Lab polygon, drone `bumblebee-e6b1`):** the safer flight code **r2j** plus the floor-referenced altitude hold
>   **floor_hold**, `drone.py` with the **pilot guard** (edition **pg1i**), the mission server **bb_mission 0.3.1**, the ArUco detector
>   **V1.1m3**, the front-camera fix **r2m_cam** and the LED service fix **led_idle**; ground station **GCS 1.5.0** with the **Flights**
>   section, built from source (no public download yet). The lab line is installed with the packages and launchers in
>   [`drone/fleet-setup/`](../drone/fleet-setup/); it is not an SD image or update you can download.
>
> Where the two lines behave differently, this page says so with **[lab]** and **[1.0.2]**.

## 1. Architecture

| Level | Where it runs | What it does |
|---|---|---|
| 1 — On-board software | Raspberry Pi 5 on the drone + PX4 on the Pixhawk 6C | Flight control, sensors, ArUco positioning, ROS 2, mission server |
| 2 — Ground station and student tools | Student's laptop / PC | Bumblebee GCS app (Flight studio, Flights); Python flight programs (`drone.py`); rviz2 / rqt |
| 3 — Simulator | Student's PC (Windows, WSL2) or the GCS Flight studio | Gazebo Harmonic + PX4 SITL; the simplified 3D studio in the GCS: test a program before the real drone |

The laptop and the drone talk over Wi-Fi (ROS 2 / DDS, MAVLink, HTTP). Gazebo and PX4 are third-party open-source projects;
we supply the integration and a ready image.

## 2. On-board software (Raspberry Pi 5)

The drone starts everything by itself (systemd service `bumblebee` → `ros2 launch bumblebee bumblebee.launch.py`).
**[lab]** The service starts the launch file of the r2j overlay workspace (`~/bench_ws/r2j/install`), which is sourced over `~/ros2_ws`.
The mission server runs as its own service `bb-mission` next to it (section 3.1).

### 2.1 Operating system and middleware

| Component | Version on the drone | Role |
|---|---|---|
| Ubuntu Server | 24.04.4 LTS, kernel 6.8.0-1065-raspi | Operating system |
| ROS 2 | Jazzy Jalisco (LTS) | Middleware for the on-board nodes |
| MAVROS | 2.14 with three upstream fixes (#2138, #2149, #2093), own build | Bridge ROS 2 ↔ PX4 (MAVLink 2) |
| libcamera | built from source (Raspberry Pi fork) | Camera driver |
| Python | 3.12 | Student programs and part of the nodes |

### 2.2 Network

- **Client mode:** the drone joins your Wi-Fi (DHCP). Its name is `Bumblebee-XXXX` (from the Wi-Fi MAC); the GCS finds it by name.
- **Hotspot mode:** with no known Wi-Fi around, the drone raises its own network `Bumblebee-XXXX` (password `12345678`), drone address `10.42.0.1`.
  Press **Add drone** in the GCS to move the drone to your Wi-Fi.
- **Several drones on one Wi-Fi:** each drone has its own ROS domain. Before `ros2`, rviz2 or rqt on a laptop run
  `export ROS_DOMAIN_ID=<n>` with that drone's number (see [drone/README.md](../drone/README.md)).
- **SSH:** user `lb`. The default password is in [drone/README.md](../drone/README.md) — **change it after the first boot.**
- Ports on the drone: 9090 rosbridge (GCS), 8080 camera video, 8765 drone API (Wi-Fi, LED, info), **8766 mission server** (section 3.1).

### 2.3 Flight controller

| Item | Value |
|---|---|
| Hardware | Holybro Pixhawk 6C, separate from the Raspberry Pi |
| Firmware | PX4 Autopilot 1.16.1 (`px4_fmu-v6c_default`), see [PX4_bin/README.md](../PX4_bin/README.md) |
| Airframe | Generic Quadrotor X (`SYS_AUTOSTART` 4001); motors by PWM 400 Hz |
| Link to the Pi | MAVLink 2, UART `/dev/ttyAMA0`, **921 600 baud** (the drone finds the speed itself at start). **[lab]** PX4 sends HEARTBEAT at 4 Hz (one line in `extras.txt` on the flight-controller SD card) so that the Pi sees a mode change within 0.25 s |
| Optical flow and rangefinder | Holybro H-Flow over CAN (DroneCAN) |
| QGroundControl | over Wi-Fi, TCP port 5760 |
| Parameters | **[lab]** six groups G1–G6 (60 values): [`drone/fleet-setup/px4/qgc_groups/`](../drone/fleet-setup/px4/qgc_groups/), see [PX4_parameters/README.md](../PX4_parameters/README.md). Calibrations and RC binding are per drone |

Flight modes used: **Stabilized, Altitude, Position** (RC switch, channel 6), **Offboard** (student programs), **Land**.

RC channels: 5 — arm / disarm, 6 — flight mode, 8 — kill switch (emergency stop), 7 — wheel speed, 9 — clamp.
PX4 settings of the training drones (group G2) limit the horizontal speed to 0.25 m/s. The pilot can always take the drone
back with the sticks (`COM_RC_OVERRIDE` 3, group G1).

### 2.4 ROS 2 nodes on the drone

| Node | What it does |
|---|---|
| `/mavros` | Link to PX4: telemetry, commands, parameters |
| `/simple_offboard` | High-level flight services: `navigate`, `land`, `get_telemetry`, `set_position`, `set_velocity`, `set_attitude`, `set_rates`, `set_yaw`, `set_yaw_rate`, `set_altitude`, `navigate_global`, `release`. **[lab]** lands the drone 2 s after a flight script dies (script lease) |
| `/aruco_detect` | Finds ArUco markers in the down camera, computes the drone pose on the marker map. **[lab]** detector V1.1m3 (section 2.5) |
| `/vpe_publisher` (`vpe_fix.py`) | **Sends the pose from the markers to PX4** (vision position, ~30 Hz). Second job: safe PX4 parameter writes (`/vpe_fix/set_param`, `/vpe_fix/revert_all`). **[lab]** sends poses only in OFFBOARD and LAND |
| `setpoint_freshness` **[lab]** | Drops stale (> 0.5 s) flight commands before MAVROS |
| `floor_frame` **[lab]** | Height above the floor from the rangefinder (floor_hold, section 2.5) |
| `main_camera`, `second_camera` (+ `*_camera_fix`) | Down and front cameras. **[lab]** front camera limited to 5 frames/s (r2m_cam), so the down camera and the detector get more CPU |
| `wheel_rc`, `servo_rc` | Wheel module (RC channel 7) and clamp servo (RC channel 9) |
| `rosbridge_websocket`, `ros_mjpeg_server` (port 8080), `tf2_web_republisher` | Web access: GCS, web panel, camera video |
| static TF, `qos_relay`, `bumblebee_unified_controller` | Frames, QoS bridging, LED/servo board |

Separate services (not ROS launch): `bb-mission` (mission server, **[lab]** and drones with bb_mission installed), `notify-manager`
(LED and sound notifications; **[lab]** led_idle: in idle it no longer rewrites the static LED strips 20 times a second), `wifi-manager`, watchdogs.

### 2.5 Positioning (no GPS)

- Position comes from **ArUco markers on the floor** seen by the down fisheye camera; PX4 fuses it with the H-Flow optical flow and rangefinder.
  Height reference of PX4 is the barometer (`EKF2_HGT_REF` 0, group G3); the rangefinder is fused too (`EKF2_RNG_CTRL` 2).
- **Marker map.** The drone image carries a 20-marker map (`aruco_pose/map/map.txt`, ID 0–16, 18, 19, 20); a generic test map is in
  [`kezadArucoMap/`](../kezadArucoMap/). A real field is different: its markers are measured on site and the map is sent to the drone
  from the GCS Flight section (mission server, **[lab]**). Marker 0 is 0.19 m, the others 0.29 m.
- Heading lock: 2 markers for 1.5 s, **or** one marker for 3 s with a heading spread under 8°.
- **[lab] Detector V1.1m3:**
  - a doubtful single-marker pose is sent to PX4 with a large error instead of being dropped, and it does not update the heading lock;
  - a new marker map published by the mission server is accepted **only while PX4 is connected and disarmed**; the detector answers on
    `/aruco_detect/map_status` (accepted / refused / waiting). A map that arrives before the PX4 link is up waits and is decided at the first
    PX4 state; a map that arrives while armed is refused;
  - about 8.5 frames/s on the Raspberry Pi 5.
- **[lab] floor_hold (height above the floor).** On the lab drone the barometric height drifts by up to ~0.2 m/min while the drone stands
  still. The node `floor_frame` estimates where the floor is in PX4's height frame from the raw rangefinder and publishes a `floor` frame;
  `drone.py` sends its `map` targets in that frame, so the drone holds height above the floor, not above a drifting zero. PX4 parameters are not
  changed. If the rangefinder looks stuck (the same reading to the centimetre over a 5 / 10 / 20 s window while PX4's height moves faster than
  3.0 / 2.2 / 1.4 cm/s), the node reports `land_now` and `drone.py` lands at once.
  **Known limits (proven in code and in Gazebo):** a reading stuck closer than ~2.2 cm to the truth, or a jump of 10 cm or more that then stays
  constant, is not caught; if the rangefinder freezes at ~0.94 m or higher, PX4 does not detect the touchdown and the motors keep turning on
  the floor until the pilot kills them (CH8). First flights are short (60–90 s) with a pilot on the RC.

### 2.6 LED, sound, wheel and clamp

- LED: 6 strips (`LED_1` … `LED_6`), pixels 0–10, board on I2C `/dev/i2c-1`, address `0x30`.
  Animations `led_solid`, `led_blink`, `led_breathe`, `led_rainbow`, `led_rotate`, `led_wipe`, `led_pulse`, `led_strobe`; pixels with `set_led(strip, led, r, g, b)`.
- Sound: the **PX4 flight-controller buzzer** plays the tunes (`/mavros/play_tune`): `play_sound('takeoff')`, `play_tune(drone.TUNE_MARIO)`, `list_sounds()`.
- I2C board `0x30`: servo angle 0–255, wheel motor speed 0–255 (128 = stop), two temperatures (`read_temperature()`).

## 3. Working from the laptop

| Tool | What for |
|---|---|
| **Bumblebee GCS** (Windows 10/11 x64, macOS 14+) | Finds drones by name, adds a new drone to your Wi-Fi, shows telemetry, LED and sound. The app never arms the drone or writes PX4 parameters by itself. **Flight** section (Flight studio): marker-map editor with a heat map of how many markers the camera sees, program editor with a live code check, 3D flight preview, pre-flight check, and running the program on the drone through the mission server (3.1). **STOP** is always on screen. **[GCS 1.5.0]** **Flights** section: flight records taken from the drone, checked and kept on the PC (3.2); a banner «RC controller is operating» when the pilot or a PX4 failsafe flies the armed drone |
| SSH / VS Code Remote-SSH | Edit and run programs on the drone (teacher) |
| rviz2, rqt, rqt_image_view | Pose, markers, TF, topics (set `ROS_DOMAIN_ID` first) |
| QGroundControl | PX4 parameters and calibration (teacher) |

Student programs live on the drone in `~/ros2_ws/src/bumblebee/examples/`; programs started from the GCS run in the mission server's sandbox.

Versions: GCS **1.4.1** is the public download (Flight studio, no Flights section). GCS **1.5.0** (Flights, RC banner) is source on `main`, not released: the macOS part is built and tested,
the Windows part has not been compiled or tested yet; it needs bb_mission 0.3.0 or newer on the drone, with an older server the Flights section says so.

### 3.1 Mission server `bb_mission` 0.3.1

The **mission server** lets the GCS run a Python program on the drone. It is a small HTTP service on the Raspberry Pi, **port 8766**,
installed as the systemd services `bb-mission.service` and `bb-mission-student.socket`. It starts and stops together with `bumblebee.service`.
The app's page cannot reach the drone by itself: every request goes through the app, and the app knows exactly these requests:

| Request | What it does |
|---|---|
| `GET /api/map/status` | active marker map (name, SHA256, markers) and the detector's answer |
| `POST /api/map` | checks a map, stores it and gives it to the detector (only if the detector can answer and PX4 reports disarmed) |
| `POST /api/mission/check` | checks the program (the same code check as in the app) and gives a permission for 120 s |
| `POST /api/mission/start` | starts the checked program under the guards; needs the permission and four confirmations |
| `POST /api/mission/stop` | lands the drone and ends the program; needs no permission, from any address |
| `GET /api/mission/status` | new events, last position, result, map, PX4 state, who controls the drone, server version |
| `GET /api/flights`, `/api/flights/manifest`, `/api/flights/file`, `POST /api/flights/received` | flight records (3.2): list, read, mark as taken |

- **Check, then start.** The program is checked first. To start it the marker map must match the drone and a person must give four confirmations
  (battery measured with a multimeter, RC in hand with CH8 ready, people clear, the app's own **Take off?** dialog).
- **The server never arms the drone and sends no setpoints itself.** The program arms through `drone.takeoff()` after the pre-flight check:
  the detector works with the same map, PX4 battery above the threshold, the PX4 profile `INDOOR_ARUCO_SLOW`, a marker in view, a steady
  position, the drone standing on marker 0 (±0.35 m). In 0.3.1 the server waits up to 5 s for the detector's first answer and refuses with a
  clear text if there is none.
- **Code check (a helper, not the protection).** Imports only `drone`, `time`, `math`, `random`; only the `drone.` commands of the student
  list; no names starting with `_`; no `open`, `exec`, `eval`, `__import__`, `getattr` and similar; no bare `except:`.
- **Student sandbox (the protection).** The program runs as a separate process under its own dynamic user (`DynamicUser`), with no network
  (`PrivateNetwork`, no socket families), no access to home folders or devices, a read-only system, a memory limit and a hard run-time
  limit (450 s). It talks to the drone only through a broker that passes each command through the guards.
- **Guards** (the same numbers as the Flight studio): takeoff 0.5–1.3 m; height 0.41–1.31 m above the takeoff floor; speed at most
  0.10 m/s; 0.30 m margin around the markers; 300 s from takeoff; no marker pose for 6 s → land; battery at or below 23.0 V as shown by
  PX4 → land. Outside these limits a command is refused; a landing is never refused.
- **Pilot first.** When the pilot or a PX4 failsafe has the armed drone (section 4.7), the server and `drone.py` command nothing; STOP then
  only ends the program.
- **Stop.** **STOP** in the GCS lands the drone and ends the program at any time. The RC kill switch **CH8** does not land: it stops the motors at once (emergency only) and the Pi releases the drone (section 4.7).
- **Job log.** Every run writes its events, positions and the final result on the drone; the GCS shows them live.

### 3.2 Flight records (bb_mission 0.3.0+, GCS 1.5.0)

- One flight = one folder on the drone (`/var/lib/bb_mission/runs/<flight ID>`, ID like `20261130-101500_e6b1_a1b2c3d4_0007`):
  the program, the map, events and positions, the server's lines and, when it can be read on the ground, the PX4 log (ULog, read-only over
  MAVLink FTP). When the flight ends the folder is closed with a manifest of SHA256 sums and does not change any more.
- After landing the GCS takes the folder by itself, checks every file against the manifest, keeps it in its archive
  (`Documents\BumblebeeGCS\Flights\<flight ID>` on Windows, `~/Documents/BumblebeeGCS/Flights/<flight ID>` on macOS) and tells the drone.
  A broken transfer goes on from the byte where it stopped. While a mission is on or the drone is armed, the drone gives no record.
- The drone is a buffer: when space runs low, flights already taken by a GCS are moved to a trash folder, oldest first.
- In the GCS: **Save zip**, **Delete…** (asks first, moves the folder to the Recycle Bin / Trash; the drone is not changed).
- Live telemetry on the screen during a flight is not a record.

## 4. `drone.py` — Python library

```python
import sys
sys.path.insert(0, '/home/lb/ros2_ws/src/bumblebee/examples')
import drone
```

**[lab]** edition **pg1i** (r2j + floor_hold + pilot guard). A program started from the GCS uses a guarded subset of these commands
(`takeoff`, `fly_to`, `fly_to_marker`, `move`, `hover`, `safe_land`, `land_on_marker`, `land`, `marker_xy`, `markers_in_view`,
`get_pos`, `check_aruco`, `require_map`, `led_*`, `beep`, …); see the cheat sheet in [`../tasks/practice4/`](../tasks/practice4/).

### 4.1 Start and safety
| Function | Description |
|---|---|
| `enable_safe_interrupt()` | Ctrl+C sets `should_land=True` so the script can land cleanly |
| `check_flight_profile(profile_name)` **[lab]** | Reads the PX4 profile `INDOOR_ARUCO_SLOW`; the examples refuse to take off (exit code 3) if it differs |
| `get_fcu_status()`, `read_px4_params()` | Flight-controller state, read PX4 parameters |
| `pilot_has_control()` **[lab]** | `(True, why)` when the pilot or a PX4 failsafe has the armed drone (see 4.7); used before every landing or mode command |

### 4.2 Telemetry
| Function | Returns |
|---|---|
| `get_telemetry(frame_id=...)` | x, y, z, vx, vy, vz, roll, pitch, yaw, voltage, mode, armed, connected |
| `get_pos(frame_id='map')` | `(x, y, z)` |
| `print_pos(phase='INFO')`, `print_pos_fresh()` | Prints `[phase] x=… y=… z=… armed=… mode=…` |
| `vision_pose_age()` | Seconds since the last marker pose |

### 4.3 Flight (blocking)
| Function | Defaults | Description |
|---|---|---|
| `takeoff(height=1.0, speed=0.4, vision_timeout=25.0)` | | Arms (after checks) and climbs; climb timeout 30 s |
| `fly_to(x, y, z=1.0, speed=0.5)` | `tolerance=0.2` | Fly to a point in `map` (**[lab]** height above the floor, floor_hold) |
| `move(x=0, y=0, z=0, speed=0.5)` | | Move relative to the drone (`body`: forward / left / up) |
| `navigate_wait(...)` | `frame_id='body'`, `vision_timeout=6.0` | Full control: frame, yaw, tolerance, timeout |
| `hover(seconds=3.0)` | | Hold position |
| `safe_land(x=None, y=None)` | `precision_tolerance=0.07`, `timeout=25` | Recommended landing; over a point if given; checks touchdown (**[lab]** raises `LandingNotConfirmed`, exit codes 2 / 3, instead of calling `sys.exit`) |
| `land()` | | Sends LAND and returns at once |

### 4.4 Flight (non-blocking) and modes
| Function | Description |
|---|---|
| `navigate(**kwargs)` | Sends a target and returns at once |
| `set_mode(mode)` | Change PX4 mode. **[lab]** refused while a pilot flies (armed, not OFFBOARD) |
| `arming(value)` | **[lab]** `arming(True)` is always refused — motors start only through `takeoff()` / `navigate(auto_arm=True)` after checks; `arming(False)` works only on the ground. **[1.0.2]** arms and disarms |
| `set_param(param_id, value, ttl_sec=0.0, persistent=False)` | PX4 parameter through `vpe_fix`; a temporary value is reverted on disarm, `persistent=True` is not. Student programs should not change PX4 parameters |
| `apply_flight_profile(name)` | **[lab]** only checks (writes nothing; values are set once in QGC). **[1.0.2]** writes `INDOOR_ARUCO` / `INDOOR_ARUCO_SLOW` |

`set_position`, `set_velocity`, `set_attitude`, `set_rates`, `set_yaw`, `set_yaw_rate` are **ROS services** of `simple_offboard`, not `drone.py` functions.

### 4.5 Markers
| Function | Description |
|---|---|
| `check_aruco(timeout=10, min_markers=1)` | **[lab]** returns the list of seen IDs (empty = none) |
| `require_aruco(min_markers=1, timeout=15.0)` | Raises `RuntimeError` if not enough markers |
| `set_aruco_map(markers, map_file)` | **[lab]** checks the script's map against the drone's map (error on mismatch); the map is changed from the GCS. **[1.0.2]** writes the map |
| `wait_yaw_lock(timeout)`, `yaw_lock_age()` | Wait for heading lock; seconds since the last lock |
| `require_vpe_link(min_hz=8.0, timeout=15.0)` | Wait for a steady pose stream to PX4 |
| `wait_position_stable(stable_secs=3, ...)` | Wait until the PX4 position is steady (0.15 m) |

### 4.6 LED, sound, servo
`set_led`, `led_solid`, `led_blink`, `led_breathe`, `led_rainbow`, `led_rotate`, `led_wipe`, `led_pulse`, `led_strobe`, `led_off`,
`led_take_control`, `led_release_control`, `play_sound(name)`, `play_tune(tune)`, `list_sounds()`, `beep()`,
`set_servo_angle`, `set_servo_speed`, `read_temperature`.

### 4.7 Built-in guards (during every manoeuvre)
- No new marker pose for 6 s (25 s during takeoff) → **LAND**.
- No telemetry for more than 5 s → manoeuvre refused, **LAND**.
- Position jump faster than ~3 m/s → **LAND**.
- Height more than 0.5 m below the arming point → **[lab] LAND** ([1.0.2] disarm).
- **[lab]** floor_hold reports a stuck rangefinder (`land_now`) → **LAND** at once.
- **[lab]** Script dies → `simple_offboard` lands in 2 s (script lease). Before an auto-arm takeoff `drone.py` checks that the lease has a
  listener (waits up to 3 s); otherwise the takeoff is refused and nothing is sent.
- **[lab] Runaway up (pg1i descent rule).** The drone lands if its height goes more than **0.6 m above a limit**:
  limit = max(target of this command, min(target of the previous command, lowest fresh height during this command)).
  - Climbing or flying level: the limit is the target, as before.
  - Descending after a previous command (for example `takeoff(1.1)` then `fly_to(..., z=0.4)`): a descent of any size is allowed; if the drone
    goes up during the descent, it lands 0.6 m above the lowest point of that descent.
  - The previous target is the last accepted `map` target (takeoff, `fly_to`, approach of `safe_land`); a `move` in `body` and a disarm
    forget it. With no previous target (the first command of a process without a takeoff, or the first after a `move`) a descent of more than
    0.6 m in one command still lands, as in pg1h — so start programs with `takeoff`.
- **[lab] Pilot guard (pg1 series).** Before any landing or mode command in the air, `drone.py` waits for a **fresh** PX4 state (up to 2.5 s)
  and looks at the RC input newer than that state. It commands nothing when: the PX4 link is down or no fresh state came; the drone is armed in
  a mode other than OFFBOARD (or its own AUTO.LAND); the pilot moved a stick by more than 30 % or moved the mode switch (CH6); or the kill
  switch CH8 was used in this flight. The pilot is always first.
- **[lab] Kill switch CH8.** A fresh CH8 above 1700 µs while armed makes the Pi release the drone at once (`/release`: the setpoint stream of
  `simple_offboard` stops) and the program ends (`KillSwitchStop`, code 4).
- **[lab]** All timeouts use a monotonic clock, so a clock step on the Pi no longer causes a false landing or timeout.

## 5. Coordinate frames

| `frame_id` | Zero | Use |
|---|---|---|
| `map` | Zero of the marker map (marker 0 in `map.txt`) | Absolute points: `fly_to(1.5, 0, 1.0)` |
| `floor` **[lab]** | `map` shifted in height to the floor under the drone (floor_hold) | `drone.py` sends its `map` targets in this frame |
| `body` | Drone centre, X forward, Y left, Z up | Relative moves: `move(1.0, 0, 0)` = 1 m forward |
| `aruco_<id>` | Centre of marker `<id>` (while it is in view) | Fly / land over a marker |

ROS convention: +X forward, **+Y left**, +Z up.

## 6. Main ROS 2 topics and services

| Name | Type | Notes |
|---|---|---|
| `/mavros/mavros/pose` | `geometry_msgs/PoseStamped` | PX4 position and attitude (remapped from `local_position/pose`) |
| `/mavros/mavros/velocity_body` | `geometry_msgs/TwistStamped` | Velocity in the drone frame |
| `/mavros/state` | `mavros_msgs/State` | Mode, armed, connected (RELIABLE + TRANSIENT_LOCAL) |
| `/mavros/mavros/in` | `mavros_msgs/RCIn` | RC channels (remapped from `/mavros/rc/in`); the pilot guard reads them |
| `/aruco_detect/markers` | `aruco_pose/MarkerArray` | Markers seen in the frame |
| `/aruco_detect/markers_used` | `std_msgs/Int32` | Number of markers used for the pose, every frame |
| `/aruco_detect/yaw_locked` | `std_msgs/Bool` | Heading lock, every frame |
| `/aruco_map/map`, `/aruco_detect/map_status` **[lab]** | map from the mission server; detector's answer | A map is accepted only when PX4 is connected and disarmed |
| `/floor_frame/status` **[lab]** | `std_msgs/String` (JSON, 10 Hz) | floor_hold state, `land_now`, reason |
| `/navigate`, `/get_telemetry`, `/land` | services of `simple_offboard` | Fly to a point, telemetry, land |
| `/vpe_fix/set_param`, `/vpe_fix/revert_all` | services | Safe PX4 parameter write / revert |

Publisher and subscriber QoS must match — otherwise data silently does not arrive.

## 7. Examples

Ready scripts on the drone: `examples/flight/flight.py`, `flight_marker.py`, `flight_marker_loop.py` (they check the PX4 profile first).
Programs for the GCS Flight studio and the mission server (Practice 4): [`../tasks/practice4/`](../tasks/practice4/).

```python
#!/usr/bin/env python3
import sys
sys.path.insert(0, '/home/lb/ros2_ws/src/bumblebee/examples')
import drone

drone.enable_safe_interrupt()
if not drone.check_aruco(timeout=10):
    sys.exit("No markers seen.")
if not drone.wait_position_stable(stable_secs=3):
    sys.exit("Position is not steady.")
drone.takeoff(0.9)
drone.hover(5.0)
drone.safe_land(x=0, y=0)
```

```python
drone.takeoff(0.9)
drone.fly_to(1.5, 0.0, 0.9)    # +X of the marker map
drone.fly_to(1.5, 1.5, 0.9)    # +Y of the map (left of +X)
drone.fly_to(0.0, 0.0, 0.9)    # back to the map zero
drone.safe_land()
```

A program for the GCS Flight section (runs in the mission server's sandbox):

```python
import drone

drone.require_map('field_real')            # the name of the map on the drone
if not drone.check_aruco(timeout=10):      # the drone stands over marker 0 and sees it
    exit(1)
try:
    drone.takeoff(height=0.9)
    if drone.fly_to_marker(2, speed=0.10):
        drone.hover(2.0)
        drone.fly_to_marker(0, speed=0.10)
finally:
    drone.land_on_marker(0)                # always land
```

Take off to about 0.9 m or higher: PX4 learns the hover thrust only above ~1 m.

## 8. Simulator

- **Gazebo Harmonic + PX4 SITL** (PX4 v1.16.0, model `gz_x500_mono_cam_down`) with the same ROS 2 nodes (`aruco_detect`, `vpe_fix`, `simple_offboard`) and the same `drone.py`
  (LED, buzzer, servo and wheel are stubs).
- **Windows:** ready WSL2 image `BumblebeeSim` (~3.7 GB, link on the main page); run a program with `sim-run flight.py`.
  Linux: `ros2 launch bumblebee_sim bumblebee_sim.launch.py` or `run_sim.sh`.
- MAVROS ↔ PX4 SITL: `udp://:14540@127.0.0.1:14580`.
- **GCS Flight studio:** a simplified 3D simulation inside the app, with the same guard limits as the mission server (no wind, no vision or
  EKF errors; timing fitted to Gazebo, not measured on the drone).
- **Important:** the simulator is not the drone. Gazebo processes the camera about 3 times faster than the Raspberry Pi
  (drone detector ≈ 8.5 frames/s) and uses its own marker map. A program that flies in a simulator must still be tested carefully on the drone.

## 9. Not verified yet (2026-12-18)

- A student program has not yet been flown on a real drone through the mission server; the next step is a start on the ground without propellers.
- `drone.py` pg1i and bb_mission 0.3.1 were checked by unit tests and an independent review; pg1i was not run in Gazebo (the lab's decision).
- floor_hold: first flights only short and with a pilot on the RC (limits in section 2.5).
- GCS 1.5.0: the Windows part has not been compiled or tested yet; the macOS part passed its tests.

## 10. Versions and licences

| Component | Where | Version | Author | Licence |
|---|---|---|---|---|
| Ubuntu Server | drone | 24.04.4 LTS | Canonical | open source |
| ROS 2 | drone, PC | Jazzy | Open Robotics | Apache 2.0 |
| MAVROS | drone | 2.14 + fixes | ROS community | GPLv3 / LGPLv3 / BSD |
| PX4 Autopilot | Pixhawk 6C, SITL | 1.16.1 (SITL 1.16.0) | PX4 / Dronecode | BSD 3-Clause |
| libcamera | drone | Raspberry Pi fork | Raspberry Pi / libcamera | LGPL |
| Bumblebee nodes, `drone.py`, mission server, GCS, simulator setup | drone, PC | release 1.0.2 / GCS 1.4.1; lab: r2j + floor_hold, `drone.py` pg1i, bb_mission 0.3.1, detector V1.1m3, GCS 1.5.0 | FutureLab | **Apache 2.0** |
| `simple_offboard`, `aruco_pose` (derived from Clover) | drone | — | Copter Express / FutureLab | MIT |
| Gazebo | PC | Harmonic | Open Robotics | Apache 2.0 |

© 2026 FutureLab — Future Lab Industries L.L.C – S.P.C, Abu Dhabi, UAE. See [LICENSE](../LICENSE) and [NOTICE](../NOTICE).
