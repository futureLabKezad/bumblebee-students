# Fleet setup kit — snapshot of the tooling used to configure drone `bumblebee-e6b1` (5 Dec 2026)

This folder is a **cleaned snapshot of internal lab tooling**, published so that the other drones of the fleet can be brought to the same
state as `bumblebee-e6b1`. It is not a product release. Most texts, comments and messages are in Russian, as the tooling is used in the lab.

Этот раздел — **очищенный снимок внутреннего набора лаборатории**: пускачи и пакеты, которыми дрон `bumblebee-e6b1` приведён к нынешнему
состоянию. Сохранён, чтобы остальные дроны можно было настроить так же.

## What is here

| Folder | What it is |
|---|---|
| `mac-launchers/` | macOS launcher windows (`.command`) + Python runners + scripts sent to the drone's Raspberry Pi. Every window says on its first line `ТОЛЬКО ЧТЕНИЕ` (read only) or `МЕНЯЕТ ДРОН` (changes the drone: what, why, how to undo). See `mac-launchers/README.md` |
| `packages/pg1g/` | `drone.py` with the pilot guard, edition pg1g (installed on e6b1 5 Dec 2026): RC input from MAVROS `/mavros/mavros/in` (the launch remaps `/mavros/rc/in` there); no program parses the raw MAVLink stream any more. Build script and tests; the independent review report itself is not published, its result is in the package README. Install step: `mac-launchers/pg1g_drone` |
| `packages/pg1f/` | previous edition pg1f (rollback target of pg1g) |
| `packages/led_idle/` | LED service `notify_manager.py` that does not rewrite the four static strips 20 times a second in idle. **Not installed on any drone yet**; tests only |
| `packages/floor_hold/` | floor-referenced altitude hold (`floor_frame` node and the files it changes) |
| `packages/bb_mission_030/` | mission server `bb_mission` 0.3.0 (payload, Pi scripts, tests, protocol) |
| `px4/qgc_groups/` | PX4 parameter groups G1–G6 (60 values) loaded on each drone; calibrations and RC settings are per drone and are not here |
| `tools/usb/` | read-only USB tools for the flight controller without QGroundControl: download ULog flight logs, parse them, read PX4 parameters (only PARAM_REQUEST_READ; no parameter write exists in the code) |
| `docs/` | analysis of the manufacturer's image script, comparison of PX4 parameters of three drones (the internal fleet plan is not published) |

State of `bumblebee-e6b1` that this kit produces: image r2j + detector В1.1m3 + floor_hold + `drone.py` pg1g + bb_mission 0.3.0 on the Pi;
HEARTBEAT 4 Hz (`extras.txt` on the flight controller SD); PX4 groups G1–G6; per-drone calibrations and RC binding done by hand.

## What was removed or replaced for this public copy

- Removed: approval files (`gates/*` except their `README.md`), drone logs and outputs (`out/`), collected flight logs, test fixtures that
  were real read-outs of a drone, the pinned `known_hosts` file, earlier drafts (`_aside*`), working notes, review notes, run logs of the floor_hold package, the
  internal fleet plan, and most verbatim records of the owner's decisions (short notes of decisions remain in code comments).
- Replaced: the hardware UUID of the lab's Mac → `00000000-0000-0000-0000-000000000000`; lab network addresses → `192.0.2.x`
  (documentation range); the Windows PC name → `DESKTOP-PC`.
- **Consequences.** Almost half of the files were changed by these replacements. Their checksums inside the kit (`SHA256SUMS*.txt` and a
  few constants in code) were recalculated to match the published files; lines that name files not included here are left as they were.
  The launchers check the Mac's identity and the target drone and will refuse to run as they are, and the tests that need the removed
  fixtures or the real identity fail. To use the kit: set your own Mac identity and target, regenerate the sums, run the tests, and have the
  result reviewed before touching a drone.

## Safety

- Windows marked `МЕНЯЕТ ДРОН` are started only by a person, from Terminal, with propellers removed and the drone disarmed; they ask for
  typed confirmation words; `sudo` passwords are typed only by that person. None of the launchers arms a drone, starts motors or writes PX4
  parameters. The installed software (`drone.py`, `bb_mission`) is flight software: it flies the drone when a person starts a mission.
- The secret used to bind an RC transmitter to a drone (the ELRS bind secret) must be unique per drone and random, kept in
  a private register and never published.
- A new flight controller is on factory settings (for example 12 m/s horizontal speed and no reaction to RC loss): do not fit propellers
  before the PX4 groups G1–G6 are loaded and read back.

## Order for one drone (short)

1. Write the SD card image; power the drone alone; find it by MAC; record name, machine-id, ROS domain and SSH host-key fingerprint.
2. Read the flight controller (board, firmware, all parameters) before changing anything; keep the old values.
3. Load PX4 groups G1 and G2 first, then G3–G6; read back. Add the HEARTBEAT 4 Hz line (`mac-launchers/hb4`).
4. Calibrate sensors after warm-up on a level table; bind the RC (own secret phrase); check switches CH5 arm, CH6 mode, CH8 kill.
5. Check motor order and direction without propellers; measure the battery with a multimeter.
6. Install floor_hold, the pilot guard `drone.py`, and the mission server; reboot; run the read-only check (`mac-launchers/proverka`).
7. The first flight of each drone is a separate decision.

## Not verified (honest list, 5 Dec 2026)

- pg1f and pg1g were not run in the Gazebo interception series (pg1e was); pg1f differs from pg1e by one flag check, pg1g from pg1f by two
  subscriptions. On the drone (read only): the two background services dropped from ~51 % and ~37 % of a core to ~26 % and below (pg1f);
  with pg1g the RC topic arrives at 9.8 Hz and only MAVROS and floor_frame read the raw stream. **pg1g has not flown yet** (the flights of
  5 Dec were on pg1f; pg1g was installed afterwards): that the RC topic reaches the guard while armed, and the CPU gain in flight, are not verified.
- `bumblebee-e6b1` made its first manual flights on 5 Dec 2026 (Stabilized and Altitude). Findings: motor imbalance fixed by ESC calibration;
  in Altitude mode PX4 allows disarm by switch only after it detects landing (hold throttle down until it disarms itself); level horizon
  recalibrated warm after the flights (not yet checked in flight). Camera check and the hand-held test were skipped.
- The LED fix (`packages/led_idle`) is tested on a Mac only.
- The launchers are bound to one drone (`bumblebee-e6b1`) and one Mac; generalising them to a fleet table is planned, not done.
