# Lights and sound: a colour and a beep at every marker. You see and hear them only on the real drone.
# 1.5 (15.12): the colour is written with names (r=, g=, b=) and with a duration. With numbers in a row
# bb_mission 0.3.0 on the drone fails; without a duration the status lights of the drone stay off.
import drone

drone.require_map('field_real')
POINTS = [(1, (255, 0, 0)), (5, (0, 255, 0)), (8, (0, 0, 255))]   # marker and colour (red, green, blue)

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    if not drone.takeoff(height=1.1):      # on the drone a takeoff can be refused: then stop here
        exit(1)
    for m, (r, g, b) in POINTS:
        if not drone.fly_to_marker(m, speed=0.10):
            break
        drone.beep(2)
        drone.led_solid(r=r, g=g, b=b, duration=1.5)   # the drone holds its place while the colour is on
    drone.fly_to_marker(0, speed=0.10)
finally:
    drone.led_off()
    drone.land_on_marker(0)
