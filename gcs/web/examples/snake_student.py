# Snake: sweep the rows of markers back and forth like a lawn mower, then go home.
import drone

drone.require_map('field_real')
ROWS = [[8, 0, 9], [10, 1, 5], [6, 2, 14]]   # every second row is flown backwards

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=1.1)
    for i, row in enumerate(ROWS):
        if i % 2 == 1:
            row = list(reversed(row))
        for m in row:
            if not drone.fly_to_marker(m, speed=0.10):
                print('did not reach marker', m)
                raise SystemExit
            print('row', i + 1, 'marker', m)
finally:
    drone.land_on_marker(0)
