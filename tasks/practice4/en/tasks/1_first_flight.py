# Task 1. First flight: take off over marker 0, fly to marker 2, come back, land.
# Change the route: fly to another marker and back.
import drone

drone.require_map('field_real')
if not drone.check_aruco(timeout=10):      # the drone stands over marker 0 and sees it
    exit(1)

try:
    drone.takeoff(height=0.9)
    drone.hover(1.0)
    if drone.fly_to_marker(2, speed=0.10):
        drone.hover(2.0)
        drone.fly_to_marker(0, speed=0.10)
finally:
    drone.land_on_marker(0)                # always land, even if something went wrong
