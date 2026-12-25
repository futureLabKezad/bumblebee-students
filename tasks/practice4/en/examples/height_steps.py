# Height steps: hover over marker 1 at three heights and see how many markers the camera sees.
import drone

drone.require_map('field_real')
if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=0.7)
    x, y = drone.marker_xy(1)
    for z in [0.6, 0.9, 1.2]:              # height in the map; allowed 0.3-1.2 m
        if not drone.fly_to(x, y, z=z, speed=0.10):
            break
        drone.hover(2.0)
        print('height', z, 'm: markers in view', drone.markers_in_view())
finally:
    drone.land_on_marker(0)
