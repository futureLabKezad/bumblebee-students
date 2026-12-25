# Square: fly around 4 markers and come back. Markers 0 -> 1 -> 5 -> 8 -> 0 form an almost square (~0.6 x 1 m).
import drone

drone.require_map('field_real')
if not drone.check_aruco(timeout=10):      # the drone stands over marker 0 and sees it
    exit(1)

try:
    drone.takeoff(height=1.1)
    for m in [1, 5, 8, 0]:
        if not drone.fly_to_marker(m, speed=0.10):
            print('did not reach marker', m)
            break
        drone.hover(1.0)
finally:
    drone.land_on_marker(0)                # always land, even after an error
