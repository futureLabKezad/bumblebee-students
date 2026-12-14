# Lights and sound: a colour and a beep at every marker. You see and hear them only on the real drone.
import drone

drone.require_map('field_real')
POINTS = [(1, (255, 0, 0)), (5, (0, 255, 0)), (8, (0, 0, 255))]   # marker and colour (red, green, blue)

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=1.1)
    for m, color in POINTS:
        if not drone.fly_to_marker(m, speed=0.10):
            break
        drone.led_solid(*color)
        drone.beep(2)
        drone.hover(1.5)
    drone.led_off()
    drone.fly_to_marker(0, speed=0.10)
finally:
    drone.led_off()
    drone.land_on_marker(0)
