# Changelog

All notable changes to the Bumblebee student platform are documented here.
Versioning follows [SemVer](https://semver.org/); each release has a tag `vX.Y.Z`,
a release page in the [wiki](https://github.com/futureLabKezad/bumblebee-students/wiki)
and downloadable builds.

## 2026-12-25 — Lab line update: pg1i, bb_mission 0.3.1, floor_hold, detector V1.1m3, GCS 1.5.0 source, repo cleanup

`main` now shows the current state of the lab drone `bumblebee-e6b1` (state of 2026-12-18). **No new downloads:** the public release
line stays drone image 1.0.1 + update 1.0.2 and GCS 1.4.1; their sources remain at the tags `v1.0.2` and `gcs-v1.4.1`.
The lab line is installed with the packages and launchers in `drone/fleet-setup/`, one drone at a time, with propellers removed.

### Drone, lab line (installed on `bumblebee-e6b1`)
- **`drone.py` pg1i** (pilot guard). pg1h fixed the guard findings of the December code audit: the kill switch CH8 in flight makes the Pi
  release the drone at once (`/release`) and ends the program (`KillSwitchStop`, code 4); a floor-loss landing is marked done only when PX4
  really reports AUTO.LAND; `land()` marks its own landing; `time.monotonic()` for every timeout (a clock step no longer causes a false
  landing); `LandingNotConfirmed` instead of `sys.exit`; armed / not armed / unknown with link freshness (`fcu_armed()`); no takeoff unless
  the script lease has a listener; navigate retries only on `No local position`; the I2C bus lock waits at most 2 s.
  pg1i adds the **descent rule** of the runaway-up guard: the limit is 0.6 m above
  max(target, min(previous target, lowest fresh height during this command)), so a descent of more than 0.6 m after a takeoff no longer
  lands the drone on its first sample, while climbing and level flight are guarded exactly as before.
- **Mission server bb_mission 0.3.1** (port 8766): the pre-flight check waits up to 5 s for the detector's first answer (before, every start
  could be refused with "another map"); the real cause of a `drone` start error is reported; a broken line from the student process no longer
  ends the broker before landing; `led_solid(255, 0, 0)` keeps integers; the broker's own AUTO.LAND is recorded as its own; student output is
  unbuffered (not lost on Stop); sandbox sockets send with a 5 s limit; no core dump on service stop; a time budget above 360 s is refused at
  start. Guard limits are unchanged.
- **floor_hold** (`floor_frame` r2jv11m3fl3f): height above the floor from the rangefinder, so the barometric drift of the lab drone no longer
  moves it; a stuck rangefinder makes `drone.py` land at once. Known limits are listed in `docs/SOFTWARE.md`, section 2.5.
- **Detector `aruco_detect` V1.1m3**: a doubtful single-marker pose is sent with a large error; a marker map from the mission server is accepted
  only while PX4 is connected and disarmed, and a map that arrives before the PX4 link waits for the first state.
- **Front camera r2m_cam** (5 frames/s) and **LED service led_idle** (no rewriting of static strips 20 times a second in idle; installed on
  `bumblebee-e6b1` on 2026-12-11).
- PX4 HEARTBEAT 4 Hz on the flight controller (`extras.txt`), PX4 parameter groups G1–G6 unchanged.

### Ground station: GCS 1.5.0 source (not released)
- **Flights** section (macOS built and tested; Windows part not compiled or tested yet): the drone records every flight (program, map, events, positions, server lines, the PX4 log when it
  can be read on the ground) with a SHA256 manifest; after the flight the app takes it, checks every file, keeps it in
  `Documents/BumblebeeGCS/Flights/<flight ID>`, resumes a broken transfer from the byte it stopped at; **Save zip** and **Delete…** (to the
  Recycle Bin / Trash). No record is given while a mission is on or the drone is armed. Needs bb_mission 0.3.0 or newer.
- Banner **«RC controller is operating»** while the pilot or a PX4 failsafe flies the armed drone; no takeoff request while it is shown.
- No extra TCP probe of the connected drone while its rosbridge socket answers (Mac since 1.4.2, now Windows too).
- Flight studio of the unreleased Mac build 1.4.2: 3D closer to Gazebo (×1 playback, the 1:1 model, tilt by acceleration), smooth coverage
  heat map, ArUco pictures on the map, example programs.
- The app still only watches: the four new read-only requests `/api/flights*` are listed in `gcs/tools/check_watch_only.py`.

### Lessons and docs
- **Practice 4** (English and Russian): autonomous missions in the Flight studio — lesson PDFs in `lectures/Practice_4/`, student tasks,
  example programs and the cheat sheet in `tasks/practice4/`.
- `docs/SOFTWARE.md` / `SOFTWARE_RU.md` describe both lines: release 1.0.2 / GCS 1.4.1 and the lab line (pilot guard, descent rule, mission
  server and sandbox, floor_hold, detector V1.1m3, GCS 1.5.0 Flights).
- `PX4_bin/README.md` says what the binary is (PX4 1.16.1); `PX4_parameters/README.md` points to the groups G1–G6 as the current lab
  configuration (the `.params` files are kept as history); `kezadArucoMap/README.md` says it is a generic test map.

### Removed
- `tasks/Task-1.md` … `Task-3.md`: written for ROS 1 (`rospy`, `catkin_ws`, `rosrun`) and a ground robot, not for this drone (ROS 2 Jazzy).
- `PX4_bin/README` (replaced by `PX4_bin/README.md`).
- `drone/tools/` and `drone/image/` (the 1.0.x update-bundle and SD-image builders) and `test/test_install_on_drone.py`: they build the 1.0.x layout and would make a broken bundle from the new lab sources. They stay in tag `v1.0.2`.
- `examples/misc/motor_test.py`, `gps.py`, `set_params.py` (and their copies in the ROS package): `motor_test.py` arms and spins the motors directly through MAVROS, bypassing every guard; `gps.py` is an outdoor GPS demo that bypasses the guards; `set_params.py` told students to write PX4 parameters from scripts; the flight parameters are set once in QGroundControl instead. All stay in git history.
- `drone/fleet-setup/packages/bb_mission_030/`: replaced by `packages/bb_mission_031`.
- Hardware addresses in `drone/fleet-setup` tests replaced with placeholders.

### Not verified yet
- A student program has not yet been flown on a real drone through the mission server (next: a start on the ground without propellers).
- pg1i was checked by unit tests and an independent review, not in Gazebo.

## 2026-12-05 — Fleet setup snapshot (`drone/fleet-setup/`)

A cleaned snapshot of the lab tooling that brought `bumblebee-e6b1` to its state, so the other drones of the fleet can be set up the same way
(pull requests #8 and #9). Not a product release; most texts are in Russian.

- `mac-launchers/`: macOS launcher windows; each says on its first line whether it is read only or changes the drone (what, why, how to undo).
- Packages: `drone.py` pilot guard pg1f and pg1g (RC input from `/mavros/mavros/in`; no process parses the raw MAVLink stream any more),
  floor_hold, mission server bb_mission 0.3.0 with flight records, LED service led_idle (at that time tested on a Mac only).
- `px4/qgc_groups/`: PX4 parameter groups G1–G6 (60 values) loaded on every drone.
- `tools/usb/`: read-only USB tools for the flight controller (download and parse ULog flight logs, read parameters).
- Removed for the public copy: approval files, drone logs, real read-outs, host keys, drafts, review notes; lab addresses replaced by the
  documentation range, machine identities by placeholders.
- Fix (#9): the read-only window 97 is no longer cut short on the drone.

## GCS 1.4.1 — 2026-11-25 (tag `gcs-v1.4.1`)

Fixes from the second independent review of 1.4.0. Drone code, the mission server, PX4 parameters
and the drone block of the page (`studio/60_drone.js`) are unchanged.

- **Stop with Live on really stops.** Before, Live started the same program again about a second after
  Stop, over and over. Now a stopped program is not simulated again until you change the program, the map
  or the camera, or press ▶ Simulate.
- **STOP / land and the flight events are on every tab** (top of the right column), as in 1.3.0; they were
  only on the Drone tab in 1.4.0.
- The byte copy of the drone's `guards.py` keeps its exact bytes on Windows checkouts (`.gitattributes`),
  and its SHA256 is pinned in the test: the "same limits as the drone" check is green again and stricter.
- A program without `takeoff` gets an info line "the program does not take off".
- Problem pins in 3D disappear with the simulation they belong to.
- The code check runs again after a simulation instead of being skipped.
- Tabs: arrow keys, Home and End; tab panels are labelled for screen readers.
- Readability: the selected autocomplete line and the warning icon in the dark theme have enough
  contrast; the right column fits the window without its own scrollbar on a 900 px high screen.
- Texts: STOP help no longer says "always works" (the app's STOP and CH8 on the RC do); "How close is
  this to the real drone?" says the speed shape inside a leg was not compared with Gazebo.
- Mac build number 5 (1.4.0 kept 4 from 1.3.0).

## GCS 1.4.0 — 24.11.2026 (tag `gcs-v1.4.0`)

Ground station **Bumblebee GCS 1.4.0** (Mac and Windows). Drone code, the mission
server and PX4 parameters are unchanged; the app talks to the drone exactly as 1.3.0.

### Flight Studio (the Flight section)
- **Program editor**: Python colouring, line numbers, completion of the `drone.`
  commands with their parameters (Ctrl+Space), the command's help under the
  editor, auto-indent, Ctrl+/ comments. The code check runs while you type: the
  line is marked and every message says **how to fix** it.
- **3D flight preview**, right next to the program: the field, the markers with
  their IDs, the path coloured by how many markers the camera sees, the drone,
  the camera frame on the floor, the guard border. Play, pause, ×1/×5/×20, 3D /
  top / side / follow views. **Live**: the flight is simulated again a second
  after you stop typing or change the map.
- **Pre-flight check**: one list of what will go wrong, why and how to prevent
  it — every guard refusal, closeness to the guard border, flying outside the
  markers, the rangefinder under PX4's 1 m threshold, markers lost on the way,
  flight time against the budget, no `require_map`, sharp turns, flying tail
  first. Click a problem to jump to its line or to that moment of the flight.
- **Marker map**: exact distances between two markers (type the distance or
  Δx/Δy in cm or m), rulers to the nearest markers, a grid from a template
  (rows, columns, steps, side, first ID), duplicate IDs marked, Undo.
- The simulated drone speeds up and slows down smoothly (never faster than the
  command or the PX4 G2 profile); leg times are the same as in 1.3.0.
- A new look in the spirit of Apple's Human Interface Guidelines. Dark by default;
  light or automatic (as the system) with the ◐/☀/☾ button. Python (Pyodide) is inside the app: no internet needed.

### Known limits
- The simulation is simplified (no wind, no vision or EKF errors) and its timing
  is fitted to Gazebo (on a route outside the fitting it was ~10 % longer than
  Gazebo), not measured on the drone.
- The macOS build is checked by CI only.

## GCS 1.3.0 — 2026-11-19

Ground station **Bumblebee GCS 1.3.0** (Mac and Windows), release `gcs-v1.3.0`.
Drone code and PX4 parameters are unchanged by this release.

### Ground station (GCS 1.3.0)
- New **Flight** section in both apps: a marker-map editor with a coloured map
  of how many markers the down camera sees from each point (height taken from
  `drone.takeoff(...)` in the program, blind spots hatched, a hint under the
  cursor, heading arrow), a Python flight program with a code check, and a 2D
  simulation (Python runs in the page with Pyodide).
- The page cannot reach the drone by itself: every command goes through the
  app to the drone's mission server, exactly six paths. Takeoff needs a
  permission the drone gave for this program, three check marks and the app's
  own **Take off?** dialog; **STOP** is always there, also as **STOP FLIGHT** in
  the header. `gcs/tools/check_watch_only.py` knows the six paths.
- The whole app is in English.

### Known limits
- The drone's mission server is not installed on any drone yet: the Flight
  section shows the map, the program check and the simulation, and says that
  the mission server does not answer.
- The Flight section loads Python (Pyodide) from the internet the first time
  it opens; an offline copy (`gcs/web/fetch_pyodide.py`) is not in this build.
- The macOS build is new: it passed the CI build and unit tests but has not
  been run on a real Mac yet. Please report problems.
- Messages from the mission server are still in Russian.

## v1.0.2 — 2026-10-26

Drone update **1.0.2** (update bundle `bumblebee-update-1.0.2.tgz`, release `v1.0.2`) and ground
station **Bumblebee GCS 1.2.0** (Mac and Windows). Theme: the screen never
misleads about safety, one click cannot take a drone out of class, the app
only watches. Flight code and PX4 parameters are unchanged by these items;
flight-side changes for 1.0.2 are listed separately when they land.

### Drone (update 1.0.2)
- LED alarms (flight controller lost, low battery) now show over a colour or a
  show chosen in the GCS; animations pause under an alarm and get the LEDs back
  afterwards. No animation, show or system alarm flashes faster than 3 times
  per second; the students' copies in `examples/animations` match the drone's.
- Every animation and show stops by itself after 2 minutes;
  `GET /api/led/status` reports the seconds left (`remaining_s`).
- "Unknown = armed": Wi-Fi changes and buzzer/speech are refused while the
  drone is armed or its flight-controller state is not fresh (first-time setup
  over the drone's own hotspot still works). Refusals carry a stable `code`
  (`armed`, `fc_unknown`, ...) in every error reply.
- A new Wi-Fi password is tried in a pending profile before it replaces the
  working one: a typo no longer cuts the drone off its classroom network.
  `wifi_watchdog.sh` leaves pending profiles alone: it never joins them,
  never turns their autoconnect on and does not count them as saved networks.
- Removing the network in use needs `confirm_active` and happens after the
  reply; a double "Apply Now" or a slow join no longer raises the hotspot over
  a good connection; the drone's setup hotspot cannot be changed through the
  API under any name.
- No Wi-Fi password in any reply or log line.
- `GET /api/info`: the drone's name, id, software version, ROS domain and API
  contract number.
- Video server: a camera's ROS subscription is released 10 s after its last
  viewer (the ArUco debug image stops rendering), a vanished viewer is dropped
  after 10 s, and stream parameters are capped and shared fairly.
- Ubuntu's automatic updates are switched off on the drone (`apt-daily` and
  `apt-daily-upgrade` timers disabled, `APT::Periodic` set to 0): on a drone in
  class `unattended-upgrades` installed packages and restarted the ROS stack and
  the Wi-Fi services while it was in use. System updates come with Bumblebee
  releases. The installer refuses to run during a package update; rollback
  switches the automatic updates back on.
- The update bundle carries the version (`drone/VERSION`) and writes it as the
  first line of `/etc/bumblebee_version` (rollback restores it); it now also
  installs `notify_manager.py`, all animations, the video server and the
  drone's web pages.

### Ground station (GCS 1.2.0, Mac and Windows)
- Dashboard: Link shows No drone / FC not connected / Telemetry frozen / OK
  (a silent drop is noticed within seconds); armed is ARMED / DISARMED /
  UNKNOWN / "ARMED? link lost"; values read "—" before data and grey out when
  stale; "Flight controller link lost" banner and sound on the laptop; who is
  in control (program, pilot, PX4); pitch sign fixed; battery "Not measured"
  instead of a full icon; "Video lost" over a frozen frame.
- Connect screen: drones remembered by their id, not their address; switched-off
  drones grey out and leave the list; a device with port 9090 open is not shown
  as a drone; a known drone that lost its Wi-Fi is labelled so; "Connect
  directly" over any drone's hotspot; typed addresses are checked before
  connecting; requests bypass system proxies.
- Settings: every change checks that the same drone still answers; removing the
  network in use asks first, naming the drone; after "Apply Now" the drone is
  found again on the new network; errors in plain words; password rules
  (8–63 characters) and protected network names checked in the form.
- Entertainment: shows what really runs on the drone, with a countdown and a
  Stop button; sounds are disabled while armed or unknown; a show started from
  this laptop stops on Disconnect, on switching drones and when the app quits.
- "Copy diagnostics" (versions, drone, connection, recent messages; no
  passwords) and a crash log in both apps.
- Windows: "Add drone" button and Location hint, Shows panel, window fits the
  screen at 150 % scaling, keyboard and Narrator access, Rescan keeps
  DNS-SD drones, the subnet scan skips virtual adapters (WSL2, Hyper-V).
- Mac: "Add drone" no longer freezes the window; the connect screen scrolls;
  a banner when macOS joined a drone's hotspot by itself.

### Tooling
- CI runs the Mac (`swift test`) and Windows logic tests and builds SimDrone;
  every action is pinned to a commit; a release tag must match the app
  version. The watch-only check now reads every file (a `/*` inside a comment
  used to hide the rest of a file).
- Mock drones (`gcs/tools/mock_drone.py`, `gcs/windows/tools/SimDrone`) emulate
  armed / FC lost / stale / frozen states and the 1.0.2 API.

## v1.0.1 — 2026-10-12

Drone SD image **1.0.1** (`bumblebee-1.0.1-rpi5.img.xz`, release
[v1.0.1](https://github.com/futureLabKezad/bumblebee-students/releases/tag/v1.0.1))
and ground station **Bumblebee GCS 1.1.0** (release
[gcs-v1.1.0](https://github.com/futureLabKezad/bumblebee-students/releases/tag/gcs-v1.1.0)).
One image for every drone, several drones on one Wi-Fi. Flight code, cameras
and PX4 parameters are unchanged.

### Fixed
- The drone's ROS 2 nodes stopped exchanging data 1–2 minutes after start
  (Fast DDS shared-memory transport, Fast-DDS #6569). Every service now uses
  Fast DDS over UDP (`FASTDDS_BUILTIN_TRANSPORTS=UDPv4` in the systemd drop-in
  `ros-env.conf` and in `/etc/bumblebee/ros.env`) with 4–8 MB socket buffers
  (`drone/system/sysctl.d/60-bumblebee-dds.conf`).
- No telemetry or sound when PX4's TELEM baud did not match the fixed
  `115200`: the MAVLink baud on `/dev/ttyAMA0` is now detected at every start
  (`fcu_detect.py`, read-only, remembered in `~/.bumblebee/fcu_url`; typical
  PX4 setting 921600). The `fcu_url` in `mavros_params.yaml` is only the
  fallback.
- The clock step at the first NTP sync (the Pi has no RTC) broke ROS 2:
  `start_bumblebee.sh` waits up to 20 s for it, and `bumblebee-clock-jump.timer`
  restarts the ROS services after a later jump (the flight stack only while
  PX4 reports disarmed).
- No RC signal meant "wheel full reverse": `wheel_rc.py` now stops the wheel
  when there is no signal (0 µs, or outside 800–2200 µs) or no RC frame for
  1 s, and `servo_rc.py` leaves the servo alone.
- GCS Wi-Fi hand-off always reported failure: the drone switched networks
  before replying to `apply-now`. The drone now replies first; the macOS GCS
  also tolerates the lost reply from older drones.
- Drone re-raised its hotspot (with a new random SSID) 5 s into a GCS- or
  watchdog-initiated join, so returning from the hotspot to a known network
  rarely worked. Deliberate switches are now marked and left alone; a failed
  join (GCS-requested or the watchdog's own) brings the hotspot straight back
  (with a 10 min back-off per network),
  the hotspot is not dropped while the GCS uses it or after "hotspot mode" was
  chosen in the GCS, the newest provisioned / visible network is tried first,
  and the SSID is stable: `Bumblebee-<hwid>`.
- Every drone flashed from the V1.0.0-beta image was named `Bumblebee-4` and
  shared the same SSH host keys and machine-id; the name is now bound to the
  wlan0 MAC and re-derived on a cloned card, and the release image generates
  its own keys and machine-id on first boot.
- macOS GCS: rescan no longer hides Bonjour-found drones; IPv6-first resolves
  no longer drop drones; Local Network denial is shown; "linked" only after
  the rosbridge socket really answers; `swift build` works again.
- `colcon build` installs the scripts that actually run on the image
  (`vpe_fix.py`, `aruco_detect.py`, `camera_fix.py` from `src/python/`) and
  the previously missing `qos_relay.py`.

### Added
- Release image `bumblebee-1.0.1-rpi5.img.xz` (2.0 GB, 8.4 GB raw, any SD
  card ≥ 16 GB; flash with Raspberry Pi Imager → *Use custom*, no OS
  customisation), built reproducibly from the V1.0.0-beta base by
  `drone/image/make_release_image.sh` and checked by
  `drone/image/verify_release_image.sh` (82 checks). First boot grows the root
  partition and generates the drone's own SSH host keys and machine-id.
- Drone identity from the wlan0 MAC (`set_identity.sh`): hostname
  `bumblebee-xxxx`, shown as `Bumblebee-XXXX`, reachable as
  `bumblebee-xxxx.local`; a custom name in `/home/lb/drone_name` is bound to
  that drone's MAC (`drone_name.mac`). The IP-derived names (`bumblebee-4` …)
  and the hostname `lb` are retired. Bonjour `_bumblebee._tcp` TXT: `name`,
  `id`, `ros_domain`, `rosbridge=9090`, `mjpeg=8080`, `metrics=8888`,
  `api=8765`.
- Several drones on one Wi-Fi: each drone has its own `ROS_DOMAIN_ID` (1–101,
  derived from the MAC by `ros_domain.py`) in `/etc/bumblebee/ros.env` (all ROS
  services and login shells) and `/etc/environment`. If another drone already
  advertises the same domain, the drone that notices moves to a free one;
  re-checked every minute (`bumblebee-identity-recheck.timer`), and the flight
  stack is only restarted onto a new domain while PX4 reports disarmed. On a
  laptop (rviz, rqt, `ros2` CLI): `export ROS_DOMAIN_ID=<n>` of that drone
  (`ros.env` on the drone, Bonjour TXT `ros_domain`, or
  `drone/tools/check_drone.sh`).
- `bumblebee-ros-watchdog.service`: restarts the ROS services if
  `/mavros/state` stops arriving through rosbridge — only while PX4 reports
  disarmed, 60 s grace, at most 3 restarts per boot, 10 min back-off.
- Wi-Fi: with no known network in range the hotspot `Bumblebee-XXXX`
  (password `12345678`, drone at `10.42.0.1`) is up within seconds; the GCS
  "Add drone" button sends the home Wi-Fi over it, and the drone reports why
  a join failed (e.g. wrong password). Wi-Fi power save is off
  (`zz-bumblebee-wifi-powersave.conf`).
- LED animation `rainbow_theater` and shows `party`, `siren`, `alarm`,
  `victory` used by the macOS GCS. The show's melody is played by
  `wifi_manager.py` (silent while armed); the LED scripts stay I2C-only.
- `drone/system/`: drone-only config captured from the image (nginx, udev,
  sudoers, NetworkManager dispatcher/conf, sysctl, profile.d, camera tuning
  and calibration).
- Update a running drone without reflashing: `drone/tools/make_bundle.sh`
  builds `bumblebee-update.tgz`; on the drone `install_on_drone.sh` installs
  it with backup and `rollback.sh` (refuses unless PX4 reports disarmed,
  `--force` on the ground; reboot afterwards). `drone/tools/deploy.sh` does
  both over SSH; `drone/tools/check_drone.sh` is a read-only health report.
- `gcs/tools/mock_drone.py`: test the GCS against the real drone backend
  without hardware. Tests in `drone/ros2_ws/src/bumblebee/test/` (Wi-Fi API
  and watchdog, identity, ROS domain, FCU baud detection, clock jump, ROS
  watchdog).
- Bumblebee GCS 1.1.0, ready to run: universal Mac `.dmg` (Apple Silicon and
  Intel, macOS 14+) and self-contained Windows 10/11 x64 `.zip`; drones are
  listed automatically by name, "Add drone" sets a new drone up. CI
  (`.github/workflows/ci.yml`) builds both and runs the drone unit tests on
  every push; a `gcs-v*` tag publishes them on a GitHub Release.

### Known issues
- Battery is not shown (the GCS shows "—"): PX4 battery measurement is off
  (`BAT1_SOURCE = -1` in `PX4_parameters/*.params`).
- ESCs beep after ~10 min at zero throttle (ESC beacon) — harmless, an ESC
  firmware setting.
- The ArUco map picture appears only when armed or in OFFBOARD
  (`aruco_detect` parameter `gate_by_flight_state`).

### Builds
- Drone SD image 1.0.1: release
  [v1.0.1](https://github.com/futureLabKezad/bumblebee-students/releases/tag/v1.0.1)
  (with `.sha256`). GCS 1.1.0 for Mac and Windows: release
  [gcs-v1.1.0](https://github.com/futureLabKezad/bumblebee-students/releases/tag/gcs-v1.1.0).
  The V1.0.0-beta builds of v1.0.0 stay available for rollback.

## v1.0.0 — 2026-07-29

First official release.

### Added
- `drone/` — complete on-board source code extracted from the official SD image `030726`
  (ROS 2 Jazzy workspace: `bumblebee`, `aruco_pose`, `bumblebee_bridge`,
  `bumblebee_description`; systemd units and system scripts).
- `examples/` — `drone.py` flight API and flight/LED/misc example scripts.
- `simulation/` — `bumblebee_sim` ROS 2 package with the `clover_aruco` Gazebo world
  (grass field, cable towers, landing pad, ArUco markers) and Windows installer scripts.
- `gcs/` — Ground Control Station sources for macOS (SwiftUI) and Windows (WinUI 3),
  including the SimDrone localhost mock.
- `lectures/` — three lecture decks and the Lecture 1 Python notebook.
- Wiki: setup guides for Gazebo on Windows/macOS, Ground Control Station,
  SD Card Image; Downloads section with hosted builds.
- Apache License 2.0 (`LICENSE`, `NOTICE`).

### Builds
- Gazebo simulator for Windows, GCS for Windows/macOS, drone SD-card image —
  links and SHA-256 checksums on the release page in the wiki.
