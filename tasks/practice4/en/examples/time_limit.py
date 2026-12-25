# Time limit: visit markers until 150 s have passed, then go straight home.
# The guard on the drone lands it 300 s after takeoff, so keep a margin.
import drone
import time

drone.require_map('field_real')
ROUTE = [1, 2, 3, 7, 6, 12, 13, 19, 14, 10]
LIMIT = 150

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=1.1)
    t0 = time.time()
    for m in ROUTE:
        if time.time() - t0 > LIMIT:
            print(round(time.time() - t0), 's passed - going home')
            break
        if not drone.fly_to_marker(m, speed=0.10):
            break
    drone.fly_to_marker(0, speed=0.10)
finally:
    drone.land_on_marker(0)
