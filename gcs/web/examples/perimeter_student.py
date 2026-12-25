# Perimeter: fly along the edge of the inner rectangle of markers and come back.
import drone

drone.require_map('field_real')
EDGE = [9, 10, 14, 2, 6, 5, 11, 15, 8, 0]

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=1.1)
    for m in EDGE:
        if not drone.fly_to_marker(m, speed=0.10):
            print('did not reach marker', m)
            break
finally:
    drone.land_on_marker(0)
