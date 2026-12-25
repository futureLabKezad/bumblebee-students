# 🔧 PX4 Firmware Binary

Firmware for the Bumblebee flight controller (Holybro Pixhawk 6C, board target `px4_fmu-v6c_default`).

| File | What it is |
| --- | --- |
| `px4_v1_0_0.bin` | PX4 Autopilot **v1.16.1** build for FMU-v6C, shipped with the first release line (file name "v1.0.0" = Bumblebee release 1.0.0, not the PX4 version). SHA256 `80f9e0696027b6c8d61fb36cede273edfa7b912bfd59ebb7beb6e61760c41f4f`, 1 875 212 bytes |

## What we know about this binary (2026-12-25)

| Claim | Status |
| --- | --- |
| The file contains the version string `v1.16.1` and the git hash `94cb2012792b2ae89f0b147cfee53ee31ae550be` | **proven** (read from the file) |
| `94cb2012` is the PX4 flight-software hash of this build | **likely** (it is the hash PX4 reports as "Flight software" on the lab drones; the file also holds a second hash, most likely the NuttX one) |
| The lab drones run PX4 1.16.1 with flight-software hash `94cb2012` | **proven** for `bumblebee-20ec` and `bumblebee-2503` (MAVROS `VER` lines, flight logs); **likely** for `bumblebee-e6b1` (QGroundControl shows 1.16.1; the hash was compared in the lab's fleet table) |
| The firmware on the lab drones is byte-for-byte this file | **unknown**: nobody read the flash back. The same version and git hash mean the same source, not necessarily the same build options |

Simulation (PX4 SITL in Gazebo) uses PX4 **v1.16.0**, see [docs/SOFTWARE.md](../docs/SOFTWARE.md), section 8.

## Flashing

Flashing is done by a teacher, with the drone on the bench, **propellers removed**.

In **QGroundControl**: *Vehicle Setup → Firmware → Advanced settings → Custom firmware file* → pick the `.bin`.
Flashing a new board or a different firmware resets tuning: afterwards load the PX4 parameter groups G1–G6 and redo the per-drone
calibrations, see [`../PX4_parameters/README.md`](../PX4_parameters/README.md). A board on factory settings allows 12 m/s horizontal speed
and has no reaction to RC loss — do not fit propellers before the groups are loaded and read back.

Full procedure (including DFU recovery for a bricked board):
👉 **[PX4 Firmware — Bumblebee Students Wiki](https://github.com/futureLabKezad/bumblebee-students/wiki/PX4‐Firmware)**
