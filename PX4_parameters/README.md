# ⚙️ PX4 Parameters

## Current lab configuration: groups G1–G6

The PX4 parameters of the lab drones are kept as **six groups (60 values)** in
[`drone/fleet-setup/px4/qgc_groups/`](../drone/fleet-setup/px4/qgc_groups/). Every drone gets the same groups; calibrations
(sensors, level horizon, ESCs) and the RC binding are done per drone and are **not** in the groups.

| Group | File | What it sets |
| --- | --- | --- |
| G1 | `G1_bezopasnost_pult.params` | Safety and RC: pilot override in auto modes (`COM_RC_OVERRIDE` 3), RC-loss and offboard-loss actions, disarm after landing |
| G2 | `G2_skorosti.params` | Speeds and accelerations: horizontal 0.25 m/s, climb / descent limits, takeoff and landing speed |
| G3 | `G3_ekf_potok.params` | EKF2: vision position, barometer as height reference (`EKF2_HGT_REF` 0), rangefinder (`EKF2_RNG_CTRL` 2), optical flow, sensor positions |
| G4 | `G4_geometriya_motorov.params` | Motor geometry (`CA_ROTOR*`) |
| G5 | `G5_batareya.params` | Battery voltage reading (`BAT1_SOURCE` 0, `BAT1_V_DIV`). The reading is not exact: measure the battery with a multimeter |
| G6 | `G6_svyaz_zhurnal.params` (or `G6a_…` + `G6b_…`) | Link to the Pi (TELEM1 921 600 baud, onboard mode) and flight logging |

Load them in **QGroundControl**: *Vehicle Setup → Parameters → Tools → Load from File*, **G1 and G2 first**, then G3–G6; read the values back
and reboot the flight controller. Order for a whole drone: [`drone/fleet-setup/README.md`](../drone/fleet-setup/README.md).
Parameter changes on a real drone are a teacher's job, with propellers removed and the old values saved first.

## History: full snapshots

| File | Notes |
| --- | --- |
| `px4_v0_0_1.params` | First full snapshot (PX4 1.17.0 alpha) |
| `px4_v0_0_2.params` | Later full snapshot (PX4 1.16.1), the one the 1.0.x release notes refer to. Battery measurement off (`BAT1_SOURCE` −1) |

These are kept for history and for the release line (image 1.0.1 / update 1.0.2). They are full exports of one drone, including its
calibrations, so do not load them on another drone as they are; use the groups G1–G6 above.

More: 👉 **[PX4 Params Backup — Bumblebee Students Wiki](https://github.com/futureLabKezad/bumblebee-students/wiki/PX4‐Params‐Backup)**
