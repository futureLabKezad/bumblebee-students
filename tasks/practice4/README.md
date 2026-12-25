# Practice 4 — tasks, examples and cheat sheet

Student material for [Practice 4](../../lectures/Practice_4/) (autonomous missions over ArUco markers). Everything runs in the
**Flight studio** simulation, with the same limits as the mission server on the drone.

## How to start

1. Open `flight.html` in Chrome (internet is needed the first time: Python is loaded from the Pyodide CDN).
   The same studio is the **Flight** section of the Bumblebee GCS.
2. Wait until the top right says **Python ready**.
3. Open a task file from `en/tasks/` in a text editor, copy all the text and paste it into the **Program** window
   (or choose a ready scenario in the **example** list).
4. Press **Simulate** (Ctrl+Enter). Problems are shown below with the line number and how to fix them; the flight is on the right in 3D.

## Files

| Path | What it is |
| --- | --- |
| `flight.html` | Flight studio page (map editor, program editor with code check, 3D simulation, pre-flight check). It loads with the marker map `field_real` |
| `en/tasks/1_first_flight.py` … `4_courier_starter.py` | Tasks 1–4: first flight, route from a list and colours, the trap (find two mistakes), Courier challenge starter |
| `en/examples/` | Ready scenarios: square, snake, perimeter, height steps, careful, lights and sound, time limit |
| `en/Cheat_sheet.pdf` | One-page list of the student commands and the drone's rules |
| `ru/tasks/` | Russian versions of tasks 1–4 (same programs, Russian comments) |
| `ru/Shpargalka_komand.pdf` | Шпаргалка команд (Russian cheat sheet) |

## The drone's rules (the studio and the drone check them)

- Speed at most 0.10 m/s; takeoff 0.5–1.3 m; flight height about 0.3–1.2 m.
- The whole program at most 300 s after takeoff.
- Land in a `finally:` block, so the drone always lands.
- Imports: only `drone`, `time`, `math`, `random`.
- Few markers in view (under 1.5) = the drone hardly knows where it is.

The programs call `drone.require_map('field_real')`: on a real drone the active marker map must have that name. On another field,
measure the markers, make the map in the GCS Flight section and put its name into the program.
