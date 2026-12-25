# 🛠️ Drone Source Code

The on-board software of the Bumblebee drone. On the drone it lives in `/home/lb/ros2_ws/src`.

`main` holds **what the lab drones run now** (reference drone `bumblebee-e6b1`, state of 18 Dec 2026). The public
release line is unchanged:

| Release | Download | Sources |
| --- | --- | --- |
| SD image **1.0.1** + update **1.0.2** | [release v1.0.1](https://github.com/futureLabKezad/bumblebee-students/releases/tag/v1.0.1), [v1.0.2](https://github.com/futureLabKezad/bumblebee-students/releases/tag/v1.0.2) | tag [`v1.0.2`](https://github.com/futureLabKezad/bumblebee-students/tree/v1.0.2/drone): this folder as released, including `tools/` (update bundle, `deploy.sh`, `check_drone.sh`) and `image/` (SD image builder and its 82 checks) |
| GCS **1.4.1** | [release gcs-v1.4.1](https://github.com/futureLabKezad/bumblebee-students/releases/tag/gcs-v1.4.1) | tag `gcs-v1.4.1` |

`tools/` and `image/` are not in `main` any more: they build the 1.0.x update and image, and with the current
`ros2_ws` they would produce a bundle nobody has tested (for example, the update copies the new launch file but
not the nodes it starts). Use them from tag `v1.0.2` together with the 1.0.2 sources.

## What runs on the lab drones

The lab drones run the 1.0.x image with this package built on top of it (the "r2j" build) and these parts:

| Part | File(s) in `ros2_ws/src/bumblebee/` | What it does |
| --- | --- | --- |
| Flight core `simple_offboard` with the script lease | `src/cpp/simple_offboard.cpp`, `src/cpp/script_lease.h`, `src/cpp/state_link.h` | `drone.py` renews a lease every 0.5 s while it flies; if the script dies or hangs while the drone is armed in OFFBOARD, `simple_offboard` lands it. A pilot taking over (any other mode) always wins |
| Setpoint freshness | `src/python/setpoint_freshness.py` | The flight core's setpoints pass through it on their way to MAVROS; a setpoint with an unknown or old time stamp is dropped instead of being sent to PX4 |
| Floor hold | `src/python/floor_frame.py` | Holds the height above the floor using the rangefinder, because the barometer-based EKF height drifts indoors (about 0.2 m/min was measured). `drone.py` lands if the floor reference is lost (`BB_FLOOR_HOLD=0` turns it off) |
| ArUco detector V1.1m3 and vision pose | `src/python/aruco_detect.py`, `src/python/vpe_fix.py` | Marker detection and the vision pose sent to PX4 |
| Camera | `src/python/camera_fix.py`, `launch/*camera*.launch.py` | Repairs the Raspberry Pi 5 camera frames (striped YUYV) and publishes grey images; the front camera, read only by the GCS view, is limited to about 5 frames/s |
| MAVROS configuration | `launch/mavros_scoped_config.py`, `launch/bumblebee.launch.py` | Reads `/home/lb/mavros_params.yaml` without changing it, converts it to the node layout of the MAVROS build the drones run, and keeps the old topic and service names for `drone.py` and the vision pose |
| Flight library `drone.py` (edition pg1i) | `examples/drone.py` | `takeoff`, `fly_to`, `move`, `hover`, `safe_land`, LEDs, sounds. Pilot guard (RC input, kill switch), floor-hold guards, a "runaway up" guard that also allows long descents in one command |
| PX4 profile check | `examples/flight_profile.py` | The flight examples check (read only) that PX4 already holds the `INDOOR_ARUCO_SLOW` values and refuse to fly otherwise. Nothing writes PX4 parameters at boot or before a flight: PX4 saves every parameter write to flash, so a value written before a flight would stay after a crash. Set the values once in QGroundControl |
| LED service | `scripts/notify_manager.py` | Single owner of the LED strips; in idle it no longer rewrites the static strips 20 times a second |
| Flight-controller port detection | `scripts/fcu_detect.py` | Finds the flight controller's baud rate at boot |

Also on the lab drones, but **not in this folder**:

- the mission server `bb_mission` 0.3.1 (its packages and install steps: `fleet-setup/`);
- a separately built MAVROS with backported upstream fixes, sourced after `/home/lb/ros2_ws/install` by
  `start_bumblebee.sh` on the drone, followed by the r2j build of this package. `system/start_bumblebee.sh` here
  is still the 1.0.2 version without these two lines;
- PX4 parameters (`fleet-setup/px4/`), per-drone calibrations and the RC binding, done on each drone.

`fleet-setup/` is the lab's tooling that brought `bumblebee-e6b1` to this state (see its README; most of it is in
Russian).

## Layout

| Path | What it is |
| --- | --- |
| `ros2_ws/src/bumblebee/` | Main package: flight core `simple_offboard`, launch files, Python nodes in `src/python/` (detector, vision pose, floor hold, setpoint freshness, camera fix), `scripts/` (Wi-Fi manager and watchdog, identity and ROS domain, flight-controller port detection, ROS watchdog, LED service, sys metrics, RC helpers), `examples/` (`drone.py`, flight examples, LED/sound shows), web dashboard `www/`, `test/` |
| `ros2_ws/src/aruco_pose/` | ArUco marker detection and map-based pose estimation |
| `ros2_ws/src/bumblebee_bridge/` | I2C bridge to the ATtiny companion (LED strips, gripper servo, wheel) |
| `ros2_ws/src/bumblebee_description/` | URDF model and meshes of the drone |
| `system/` | systemd units, `start_bumblebee.sh`, `mavros_params.yaml`, NetworkManager hooks, udev, sysctl, profile.d, I2C recovery (as in 1.0.2; see above for what differs on the lab drones) |
| `fleet-setup/` | Snapshot of the lab tooling used to configure `bumblebee-e6b1` |

The students' copies of `drone.py`, `flight_profile.py` and the flight examples are in the repository's top-level
`examples/`; they are the same files as in `ros2_ws/src/bumblebee/examples/`.

## Building on the drone

```bash
ssh lb@bumblebee-xxxx.local  # or lb@<drone-ip>; password: lb
source /opt/ros/jazzy/setup.bash
cd ~/ros2_ws
colcon build --symlink-install --packages-select bumblebee --cmake-args -DBUILD_TESTING=OFF
```

**Change the default password after the first boot** (`passwd` on the drone): every drone made from the image starts with the same one.

The tests registered in `CMakeLists.txt` (`colcon test --packages-select bumblebee`) need a full ROS 2 Jazzy
build machine; some of them start the real `simple_offboard` against a fake MAVROS.

How it all fits together: [System Architecture](https://github.com/futureLabKezad/bumblebee-students/wiki/System‐Architecture) · [Launch Pipeline](https://github.com/futureLabKezad/bumblebee-students/wiki/Launch‐Pipeline) · [System Services](https://github.com/futureLabKezad/bumblebee-students/wiki/System‐Services)

## Drone name and ROS domain

Every drone runs the same image. `ros2_ws/src/bumblebee/scripts/set_identity.sh` names it after its wlan0 MAC: hostname `bumblebee-xxxx` (last 4 hex digits), shown as `Bumblebee-XXXX` (also its hotspot SSID), reachable as `bumblebee-xxxx.local`. A custom name goes in `/home/lb/drone_name` (bound to that drone's MAC in `drone_name.mac`).

Each drone also gets its own `ROS_DOMAIN_ID` (1–101, `ros2_ws/src/bumblebee/scripts/ros_domain.py`), written to `/etc/bumblebee/ros.env` and `/etc/environment`, so drones on one Wi-Fi never see each other's topics. A clash with another drone is resolved automatically (re-checked every minute; the flight stack only moves while PX4 reports disarmed). On a laptop running rviz, rqt or the `ros2` CLI, set the drone's domain first:

```bash
export ROS_DOMAIN_ID=<n>     # n: ros.env on the drone, or the Bonjour TXT record ros_domain
```

Every ROS service and login shell also runs Fast DDS over UDP (`FASTDDS_BUILTIN_TRANSPORTS=UDPv4` in `system/systemd/ros-env.conf` and `ros.env`) with bigger socket buffers (`system/sysctl.d/60-bumblebee-dds.conf`): with the default shared-memory transport the drone's nodes stopped exchanging data 1–2 minutes after start (Fast-DDS #6569).

The stack restarts itself after a clock jump (the Pi has no RTC; `start_bumblebee.sh` waits up to 20 s for the first NTP sync, `bumblebee-clock-jump.timer` handles a later one) and when `/mavros/state` stops arriving through rosbridge (`bumblebee-ros-watchdog`: 60 s grace, at most 3 restarts per boot, 10 min back-off). The flight stack is only restarted while PX4's own heartbeat says disarmed.

## Tests without ROS

```bash
pip install tornado bcrypt
(cd drone/ros2_ws/src/bumblebee && python3 -m unittest discover -v -s test -p 'test_*.py')
python3 gcs/tools/mock_drone.py     # mock drone for the GCS apps (real wifi_manager.py)
```

Tests that need ROS 2 skip themselves here. CI (`.github/workflows/ci.yml`) runs the same command on every push.
