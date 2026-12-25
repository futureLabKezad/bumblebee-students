# Task 2. A route from a list, and colour: fly over the markers of the list;
# on an even marker light green, on an odd one blue (the light is seen only on the real drone).
import drone

drone.require_map('field_real')
ROUTE = [1, 5, 6, 2, 1]

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=0.9)
    for m in ROUTE:
        if not drone.fly_to_marker(m, speed=0.10):
            print('did not reach marker', m)
            break
        if m % 2 == 0:
            drone.led_solid(0, 255, 0)
        else:
            drone.led_solid(0, 0, 255)
        drone.hover(1.0)
    drone.led_off()
finally:
    drone.land_on_marker(0)
