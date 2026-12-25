# ArUco Marker Map — generic test map

`map.txt` is a **generic test map** of 20 ArUco markers for the [Bumblebee](https://github.com/futureLabKezad/bumblebee-students) drone:
use it to learn the map format, in examples and as a template. **It is not the map of a real field.**

A real field is always different: markers are never laid exactly on a grid, and every site has its own layout. On each site the markers are
**measured** (tape measure from marker 0, with the heading of every marker), the map is made in the **Flight** section of the Bumblebee GCS
(map editor: distances between markers, grid templates, duplicate IDs marked) and sent to the drone through the mission server. The drone's
detector takes a new map only while the drone is on the ground and disarmed (see [docs/SOFTWARE.md](../docs/SOFTWARE.md), section 2.5).
A program then checks it flies on the right map with `drone.require_map('<map name>')`.

## Format

One marker per line: `id  length  x  y  z  rot_z  rot_y  rot_x` (metres and radians). `x`, `y` are measured from **marker 0**, the takeoff
origin; +X forward, +Y left. Marker 0 is printed at **0.19 m**, the others at **0.29 m**. Dictionary: 4×4 (`DICT_4X4_100`, IDs 0–99).
All 8 columns are required: the drone's detector skips a shorter line without an error.

```
# id  length    x         y         z         rot_z     rot_y     rot_x
0     0.190     0.000     0.000     0.000     1.571     0.000     0.000
1     0.290     0.000     0.730     0.000     1.571     0.000     0.000
2     0.290     0.000     1.420     0.000     1.571     0.000     0.000
...
```

`map.txt` here has IDs 0–19 on a 0.36–0.73 m grid with `z = 0`. The map built into the drone image
(`drone/ros2_ws/src/aruco_pose/map/map.txt`) has the same positions, but marker 20 instead of 17 and `z = -0.32` (the marker plane relative to
the drone's zero), so the two files are not interchangeable as they are.

## Related

- [docs/SOFTWARE.md](../docs/SOFTWARE.md) — positioning, the detector and the mission server
- [Bumblebee Students Wiki](https://github.com/futureLabKezad/bumblebee-students/wiki)
