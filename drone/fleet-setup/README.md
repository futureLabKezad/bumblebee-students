# Fleet setup kit — snapshot of the tooling used to configure drone `bumblebee-e6b1` (updated 25 Dec 2026)

This folder is a **cleaned snapshot of internal lab tooling**, published so that the other drones of the fleet can be brought to the same
state as `bumblebee-e6b1`. It is not a product release. Most texts, comments and messages are in Russian, as the tooling is used in the lab.
The public release line (SD image 1.0.1 + update 1.0.2, GCS 1.4.1) is unchanged; its sources stay at the git tags `v1.0.2` and `gcs-v1.4.1`.

Этот раздел — **очищенный снимок внутреннего набора лаборатории**: пускачи и пакеты, которыми дрон `bumblebee-e6b1` приведён к нынешнему
состоянию. Сохранён, чтобы остальные дроны можно было настроить так же.

## Current state of `bumblebee-e6b1` (18 Dec 2026)

Image overlay r2j + detector `aruco_detect` В1.1m3 + camera fix r2m_cam + floor_hold (`floor_frame` fl3f, `floor_frame.py` `445c06a8…`)
+ `drone.py` **pg1i** (`edc2c854…`) + LED service `notify_manager.py` **led_idle** (`fcdbff2e…`, installed) + mission server
**bb_mission 0.3.1** on the Pi; HEARTBEAT 4 Hz (`extras.txt` on the flight controller SD); PX4 groups G1–G6; per-drone calibrations and RC
binding done by hand. The read-only button 99 (`mac-launchers/proverka`) reported "all normal" after the bb_mission 0.3.1 install.

## What is here

| Folder | What it is |
|---|---|
| `mac-launchers/` | macOS launcher windows (`.command`) + Python runners + scripts sent to the drone's Raspberry Pi. Every window says on its first line `ТОЛЬКО ЧТЕНИЕ` (read only) or `МЕНЯЕТ ДРОН` (changes the drone: what, why, how to undo). See `mac-launchers/README.md` |
| `packages/pg1i/` | `drone.py` with the pilot guard, edition **pg1i** (installed on e6b1): pg1h + fix A-02 (a descent of more than 0.6 m in one command no longer triggers the "runaway up" landing). Build script and tests. Install step: `mac-launchers/pg1i_drone` (pg1g → pg1i) |
| `packages/pg1h/` | edition pg1h (audit fixes of 12–15 Dec). **Never installed on any drone**; kept because pg1i is built from it and its tests use the pg1h test stand |
| `packages/pg1g/`, `packages/pg1f/` | earlier editions: pg1g is the drone.py that the pg1i step expects before install and the rollback target of pg1i; pg1f is the step before pg1g and the base of the pg1g/pg1h test stands |
| `packages/led_idle/` | LED service `notify_manager.py` that does not rewrite the four static strips 20 times a second in idle (installed on e6b1). Install step: `mac-launchers/led_drone` |
| `packages/floor_hold/` | floor-referenced altitude hold (`floor_frame` node and the files it changes) |
| `packages/bb_mission_031/` | mission server `bb_mission` 0.3.1 (payload, Pi scripts, tools, tests, protocol). Install step: `mac-launchers/bb_mission_031` |
| `px4/qgc_groups/` | PX4 parameter groups G1–G6 (60 values) loaded on each drone; calibrations and RC settings are per drone and are not here |
| `tools/usb/` | read-only USB tools for the flight controller without QGroundControl: download ULog flight logs, parse them, read PX4 parameters (only PARAM_REQUEST_READ; no parameter write exists in the code) |
| `docs/` | analysis of the manufacturer's image script, comparison of PX4 parameters of three drones (the internal fleet plan is not published) |

`mac-launchers/bb_mission/` (0.3.0 windows) and `mac-launchers/pg1h_drone/` stay because button 99 and the launcher tests use them
(99 checks the 0.3.0 package first, then 0.3.1; it reads the pg1h checksum from `run_pg1h.py`). The 0.3.0 package itself was removed from
this folder; it is in the git history.

## Order for one new drone (short)

1. Write the SD card image; power the drone alone; find it by MAC; record name, machine-id, ROS domain and SSH host-key fingerprint.
2. Read the flight controller (board, firmware, all parameters) before changing anything; keep the old values.
3. Load PX4 groups G1 and G2 first, then G3–G6; read back. Add the HEARTBEAT 4 Hz line (`mac-launchers/hb4`).
4. Calibrate sensors after warm-up on a level table; bind the RC (own secret phrase); check switches CH5 arm, CH6 mode, CH8 kill.
5. Check motor order and direction without propellers; measure the battery with a multimeter.
6. Install the software. Every install step checks the exact checksum of the file it replaces, so the order is fixed:
   floor_hold → pilot guard pg1e (`pg1_drone`, 92) → pg1f (`pg1f_drone`, 92f) → pg1g (`pg1g_drone`, 92g) → LEDs led_idle
   (`led_drone`, 92l; after it 92f and 92g refuse) → pg1i (`pg1i_drone`, 92i) → bb_mission 0.3.1 (`bb_mission_031`, 61).
   Full reboot after each drone.py or LED step; then the read-only check 99 (`mac-launchers/proverka`).
   A direct step from the image to pg1i does not exist yet (planned with the fleet table).
7. The first flight of each drone is a separate decision.

## What was removed or replaced for this public copy

- Removed: approval files (`gates/*` except their `README.md`), drone logs and outputs (`out/`), collected flight logs, test fixtures that
  were real read-outs of a drone, test-run logs (`*.out.txt`), the pinned `known_hosts` file, earlier drafts (`_aside*`), working notes,
  review reports (their result is in each README), per-drone DIFF files, the internal fleet plan, and most verbatim records of the owner's
  decisions (short notes of decisions remain in code comments).
- Replaced: the hardware UUID of the lab's Mac → `00000000-0000-0000-0000-000000000000`; lab network addresses → `192.0.2.x`
  (documentation range); the Windows PC name → `DESKTOP-PC`; the MAC addresses of the lab drones → `02:00:00:00:xx:yy` (the last two bytes
  are the public hostname suffix, e.g. `e6b1`).
- **Consequences.** Many files were changed by these replacements. Their checksums inside the kit (`SHA256SUMS*.txt` and a few constants
  in code) were recalculated to match the published files; lines that name files not included here are left as they were. The launchers
  check the Mac's identity, the target drone and its MAC and will refuse to run as they are; package paths in the code use the lab's folder
  names (`drone_pkg_…`), not this layout. To use the kit: set your own Mac identity, target and drone MAC, regenerate the sums, run the
  tests, and have the result reviewed before touching a drone.

## Safety

- Windows marked `МЕНЯЕТ ДРОН` are started only by a person, from Terminal, with propellers removed and the drone disarmed; they ask for
  typed confirmation words; `sudo` passwords are typed only by that person. None of the launchers arms a drone, starts motors or writes PX4
  parameters. The installed software (`drone.py`, `bb_mission`) is flight software: it flies the drone when a person starts a mission.
- The secret used to bind an RC transmitter to a drone (the ELRS bind secret) must be unique per drone and random, kept in
  a private register and never published.
- A new flight controller is on factory settings (for example 12 m/s horizontal speed and no reaction to RC loss): do not fit propellers
  before the PX4 groups G1–G6 are loaded and read back.

## Not verified (honest list, 25 Dec 2026)

- pg1i was not run in Gazebo (the lab decided on 17 Dec to skip it); it passed its package tests and an independent review on a Mac, and
  on e6b1 the read-only check 99 after install. A flight with pg1i and bb_mission 0.3.1 together had not been recorded when this snapshot
  was made.
- bb_mission 0.3.1: ROS 2 parts (detector wait on real DDS) and the Linux sandbox were not tested on a Mac; on the drone only install and
  read-only checks were done.
- The launchers are bound to one drone (`bumblebee-e6b1`) and one Mac; generalising them to a fleet table is planned, not done.
