# 📚 Lectures

Beginner-friendly lecture materials for the Bumblebee course. Slides are in plain English, aimed at complete beginners, and branded with the FutureLab theme. Programs are flown in a **simulator first** (Gazebo or the Flight studio of the GCS) — no real drone needed.

| File | Topic |
| --- | --- |
| `Lecture1_FutureLab.pptx` | Pure Python from scratch — no drone (print, variables, types, `if/else`, `for`, functions) |
| `Lecture1_Python.ipynb` | Hands-on Jupyter notebook for Lecture 1 — run the examples and exercises yourself |
| `Lecture2_FutureLab.pptx` | First drone commands in Gazebo (`takeoff`, `move`, `hover`, `safe_land`, `try/finally`) |
| `Lecture3_FutureLab.pptx` | Waypoints, `for` loops, mission functions, ArUco markers (`fly_to`, `get_pos`, `set_aruco_map`) |
| [`Practice_4/`](Practice_4/) | **Practice 4 — autonomous missions in the Flight studio** (`takeoff`, `fly_to_marker`, `land_on_marker`, `try/finally`, route algorithms). Student manual in English and Russian |

Note on Lecture 3: on the drones of the lab line `set_aruco_map` only checks that the program's map matches the drone's map; the map itself
is changed from the GCS Flight section (see [docs/SOFTWARE.md](../docs/SOFTWARE.md), section 4.5).

## How to use

1. Set up the simulator first: [Gazebo Setup (Windows)](https://github.com/futureLabKezad/bumblebee-students/wiki/Gazebo‐Setup‐(Windows)) / [Gazebo Setup (macOS)](https://github.com/futureLabKezad/bumblebee-students/wiki/Bumblebee‐Gazeba‐Setup‐(macOS)). For Practice 4 a browser is enough (see [`../tasks/practice4/`](../tasks/practice4/)).
2. Follow the lectures in order; the notebook accompanies Lecture 1 (open it in Jupyter, VS Code, or view it right on GitHub).
3. After the lectures, move on to the assignments in [`../tasks/`](../tasks/) and the flight API reference: [docs/SOFTWARE.md](../docs/SOFTWARE.md) and [Drone Py API](https://github.com/futureLabKezad/bumblebee-students/wiki/Drone‐Py‐API).
