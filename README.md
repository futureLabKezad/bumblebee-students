# Bumblebee — learn to program an autonomous drone

[Русская версия](README_RU.md)

Bumblebee is a small indoor quadcopter for teaching. Students write short Python programs (`takeoff`, `fly_to`, `land`),
test them in a simulator, and then fly them on a real drone over a field of ArUco markers.
(Status, December 2026: programs have been tested in the simulator; the first program flight on the real drone is still ahead.)

- **Drone:** Raspberry Pi 5 (Ubuntu 24.04, ROS 2 Jazzy, MAVROS) + Pixhawk 6C flight controller (PX4 1.16.1), down and front cameras,
  rangefinder and optical flow, LED strips.
- **Laptop:** the Bumblebee GCS app (Windows and macOS) finds the drones, shows telemetry and runs a checked program on the drone.
- **Simulator:** Gazebo + PX4 SITL with the same `drone.py` API, and a browser "Flight studio" for quick tries.

Always the same order: **simulator first, real drone second, and only with an instructor and a pilot on the RC.**

## Downloads

| What | Download | Size | Guide |
| --- | --- | --- | --- |
| Gazebo simulator for **Windows** (WSL2, pre-built image) | [Download](https://futurelab-uae.technology/s/fz3gBzbM4ENPH59) | ~3.7 GB | [Gazebo Setup (Windows)](https://github.com/futureLabKezad/bumblebee-students/wiki/Gazebo‐Setup‐(Windows)) |
| Ground Control Station 1.4.1 for **Windows** 10/11 x64 (`BumblebeeGCS-1.4.1-windows-x64.zip`: unzip, run `BumblebeeGcs.exe`) | [Download](https://github.com/futureLabKezad/bumblebee-students/releases/tag/gcs-v1.4.1) | ~76 MB | [Ground Control Station](https://github.com/futureLabKezad/bumblebee-students/wiki/Ground‐Control‐Station) |
| Ground Control Station 1.4.1 for **macOS** 14+, Apple Silicon and Intel (`BumblebeeGCS-1.4.1-mac.dmg`: drag to Applications) | [Download](https://github.com/futureLabKezad/bumblebee-students/releases/tag/gcs-v1.4.1) | ~10.4 MB | [Ground Control Station](https://github.com/futureLabKezad/bumblebee-students/wiki/Ground‐Control‐Station) |
| Drone SD card image 1.0.1 (Raspberry Pi 5, `bumblebee-1.0.1-rpi5.img.xz`, SD card ≥ 16 GB) | [Download](https://github.com/futureLabKezad/bumblebee-students/releases/tag/v1.0.1) | ~2.0 GB | [SD Card Image](https://github.com/futureLabKezad/bumblebee-students/wiki/SD‐Card‐Image) |
| Drone update 1.0.2 (over image 1.0.1, `bumblebee-update-1.0.2.tgz`: copy to the drone, run `bb-update/install_on_drone.sh`) | [Download](https://github.com/futureLabKezad/bumblebee-students/releases/tag/v1.0.2) | ~115 KB | [Release v1.0.2](https://github.com/futureLabKezad/bumblebee-students/wiki/Release‐v1.0.2) |

One SD image for every drone: flash it with Raspberry Pi Imager (Device *Raspberry Pi 5* → OS *Use custom* → your card, answer **No**
to OS customisation). On first boot the drone names itself `Bumblebee-XXXX` (from its Wi-Fi MAC). With no known Wi-Fi around it raises
the hotspot `Bumblebee-XXXX` (password `12345678`). Press **Add drone** in the GCS to put it on your Wi-Fi. Drones on your Wi-Fi are
listed in the GCS automatically by name. The drone login is `lb` / `lb`: change it with `passwd` after the first boot.

GCS first launch: on the Mac, System Settings → Privacy & Security → *Open Anyway*. On Mac and Windows, allow Location so the app can
see Wi-Fi names (new drones are found by their hotspot name).

Several drones can share one Wi-Fi: each drone has its own ROS domain. Before using rviz, rqt or the `ros2` CLI on a laptop, run
`export ROS_DOMAIN_ID=<n>` with that drone's number (see [drone/README.md](drone/README.md)).

## Which version is current

There are two lines. The **release line** is what you download. The **lab line** is what the lab drones run now; its source is on `main`.

| Part | Release line (downloads) | Lab line (source on `main`) |
| --- | --- | --- |
| Drone software | SD image **1.0.1** + update **1.0.2** | image 1.0.x + overlay **r2j**, floor hold (**floor_hold**), flight library `drone.py` **pg1i**, mission server **bb_mission 0.3.1**, ArUco detector **V1.1m3**, camera fix r2m_cam, LED service led_idle. Reference drone `bumblebee-e6b1`, state of 18 Dec 2026 |
| Ground Control Station | **1.4.1** apps (Windows, macOS) | **1.5.0** source: adds the Flights section (flight records) and the "RC controller is operating" banner. Not released yet; the Windows part has not been built and tested yet |
| Simulator | Gazebo WSL image for Windows (link above) | `simulation/` |
| PX4 | firmware 1.16.1 (`PX4_bin/`) | parameter groups G1–G6 (`drone/fleet-setup/px4/qgc_groups/`) |

What each lab part does: [drone/README.md](drone/README.md). Full description of the software, the `drone.py` API and the drone's
limits: [docs/SOFTWARE.md](docs/SOFTWARE.md) · [Русский](docs/SOFTWARE_RU.md). What changed: [CHANGELOG.md](CHANGELOG.md).

### Where older versions live

| Where | What |
| --- | --- |
| Tag [`v1.0.2`](https://github.com/futureLabKezad/bumblebee-students/tree/v1.0.2) (also `v1.0.1`, `v1.0.0`) | Drone sources as released, including the update bundle tools (`drone/tools/`) and the SD image builder (`drone/image/`) |
| Tag [`gcs-v1.4.1`](https://github.com/futureLabKezad/bumblebee-students/tree/gcs-v1.4.1) (also `gcs-v1.1.0` … `gcs-v1.4.0`) | GCS sources of each released app |
| Tags `archive/*` | Old development branches, kept for history |
| Git history | Removed files, for example the bb_mission 0.3.0 package and the old ROS 1 tasks |

Previous version V1.0.0-beta (July 2026), kept for rollback: [SD image](https://futurelab-uae.technology/s/wXSZisHxTZE6zHg) (~3.4 GB) ·
[GCS Windows](https://futurelab-uae.technology/s/PNmQcA7yfLBAY3W) (~291 MB) · [GCS macOS](https://futurelab-uae.technology/s/4gsYow9JBNACqcG) (~201 MB).

## What is in each folder

| Folder | What it is |
| --- | --- |
| [`lectures/`](lectures/) | Lecture slides 1–3, a Python notebook, and the Practice 4 student manual (English and Russian) |
| [`tasks/`](tasks/) | Assignments: Practice 4 tasks, example programs, cheat sheets and the Flight studio page |
| [`examples/`](examples/) | Student copy of `drone.py`, `flight_profile.py` and example flight scripts (flight, markers, LEDs, sounds, camera) |
| [`drone/`](drone/) | On-board source: ROS 2 workspace, system files, and `fleet-setup/` (lab tooling to configure a drone) |
| [`simulation/`](simulation/) | Simulator source (ROS 2 package, Gazebo world) and the Windows installer scripts |
| [`gcs/`](gcs/) | Ground Control Station source (macOS Swift, Windows C#, the Flight studio web page) |
| [`system-images-for-bumblebee/`](system-images-for-bumblebee/) | Notes and download links for the Raspberry Pi SD card images |
| [`PX4_bin/`](PX4_bin/) | PX4 firmware binary for the flight controller and what is known about it |
| [`PX4_parameters/`](PX4_parameters/) | Where the current PX4 parameter groups are; old parameter snapshots kept as history |
| [`docs/`](docs/) | Software description (English, Russian) |
| [`kezadArucoMap/`](kezadArucoMap/) | Generic test map of 20 ArUco markers and the map format (a real field is measured on site) |

## Quick start

### Students

1. **Simulator.** For a first try a browser is enough: open [`tasks/practice4/flight.html`](tasks/practice4/) in Chrome. For the full
   simulator install Gazebo: [Windows](https://github.com/futureLabKezad/bumblebee-students/wiki/Gazebo‐Setup‐(Windows)) /
   [macOS](https://github.com/futureLabKezad/bumblebee-students/wiki/Bumblebee‐Gazeba‐Setup‐(macOS)), then run `sim-run flight.py`
   (see [simulation/README](simulation/README)).
2. **GCS.** Install the GCS 1.4.1 app (table above). Its **Flight** section is the same Flight studio: map editor, program editor with a
   code check, 3D preview.
3. **First program.** Start with [`tasks/practice4/en/tasks/1_first_flight.py`](tasks/practice4/). Paste it into the studio, press
   **Simulate** and fix what the check reports. Always land in a `finally:` block. Then go through [`lectures/`](lectures/) and
   [`tasks/`](tasks/).

A program flies on a real drone only after it works in the simulator, and only with your instructor.

### Instructors

1. Flash SD image 1.0.1 and install update 1.0.2 (table above). This gives the release line.
2. To bring a drone to the lab line, use [`drone/fleet-setup/`](drone/fleet-setup/). It is the lab's tooling (macOS launchers,
   packages, PX4 groups G1–G6, the install order for a new drone). Most of its text is in Russian.
3. Calibrate sensors and bind the RC on each drone by hand. Check the switches: CH5 arm, CH6 mode, CH8 kill switch.
4. Build the drone package from source: [drone/README.md](drone/README.md). Build the GCS: [gcs/README.md](gcs/README.md).

## Safety rules

- **Props off for every ground test:** motor checks, new firmware, new parameters, new software on the drone.
- **The pilot always has the RC.** The pilot can take the drone back with the sticks at any time (RC override), and the drone's
  software gives way. **CH8 is the kill switch:** it stops the motors at once in an emergency.
- **Never arm the drone indoors near people.** Everyone stays clear of the flight area before arming.
- STOP in the GCS lands the drone and ends the program. For programs started from the GCS, the drone's guards limit speed (0.10 m/s), height and flight time.
  They help, but they do not replace the pilot.
- Measure the battery before a flight. First flights on a drone are short (60–90 s).

## License

This project is licensed under the **Apache License 2.0**. You may use, modify and redistribute the code if the FutureLab copyright and
the `NOTICE` file are kept. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Components derived from the Clover project
(Copter Express Technologies) keep their original MIT license notices.

## Help

The wiki covers setup and the common questions: [Bumblebee Students Wiki](https://github.com/futureLabKezad/bumblebee-students/wiki).
If something does not work, ask your instructor or open an Issue in this repository.
