# Careful flight: before every leg check that the camera sees at least 2 markers. If not, land.
import drone

drone.require_map('field_real')
ROUTE = [1, 2, 3, 7, 13]

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=1.1)
    for m in ROUTE:
        n = drone.markers_in_view()
        if n < 2:
            print('too few markers (', n, ') - stop here')
            break
        if not drone.fly_to_marker(m, speed=0.10):
            print('did not reach marker', m)
            break
        print('over marker', m, '- markers in view', drone.markers_in_view())
finally:
    drone.land_on_marker(0)
