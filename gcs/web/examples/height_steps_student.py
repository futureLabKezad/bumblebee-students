# Height steps: hover over marker 1 at three heights and see how many markers the camera sees.
# 1.5 (15.12): no z= in the map. The height changes with move(z=...) from the takeoff height:
# on the drone the z of the map is not the z of the studio.
import drone

drone.require_map('field_real')
if not drone.check_aruco(timeout=10):
    exit(1)

try:
    if not drone.takeoff(height=0.6):      # 0.6 m above the floor
        exit(1)
    x, y = drone.marker_xy(1)
    if drone.fly_to(x, y, speed=0.10):     # no z: the takeoff height stays
        for h in [0.6, 0.9, 1.2]:          # metres above the floor
            if h > 0.6 and not drone.move(z=0.3):     # up 0.3 m
                break
            drone.hover(2.0)
            print('height', h, 'm: markers in view', drone.markers_in_view())
finally:
    drone.land_on_marker(0)
