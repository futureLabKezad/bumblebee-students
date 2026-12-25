# Task "Courier". Starter: flies in the order of the list (183 s). Make it faster: choose the order yourself.
import drone

drone.require_map('field_real')
ORDERS = [7, 10, 5, 8, 2, 9]

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=1.1)
    for m in ORDERS:
        if not drone.fly_to_marker(m, speed=0.10):
            break
        drone.beep(1)
finally:
    drone.land_on_marker(0)
