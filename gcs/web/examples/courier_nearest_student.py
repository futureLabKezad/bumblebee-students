# Courier, greedy: always fly to the nearest marker not visited yet, then go home.
import drone
import math

drone.require_map('field_real')
ORDERS = [7, 10, 5, 8, 2, 9]

def dist(a, b):
    pa, pb = drone.marker_xy(a), drone.marker_xy(b)
    return math.hypot(pa[0] - pb[0], pa[1] - pb[1])

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=1.1)
    here, left = 0, list(ORDERS)
    while left:
        nxt = min(left, key=lambda m: dist(here, m))
        if not drone.fly_to_marker(nxt, speed=0.10):
            print('did not reach marker', nxt)
            break
        drone.beep(1)
        here = nxt
        left.remove(nxt)
    print('orders left:', len(left))
finally:
    drone.land_on_marker(0)
