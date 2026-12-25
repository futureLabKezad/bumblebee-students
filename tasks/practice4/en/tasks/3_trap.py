# Task 3 "Trap". Find the two mistakes: the studio should show them.
import drone

drone.require_map('field_real')
drone.takeoff(height=0.9)
drone.fly_to_marker(3, speed=0.5)
drone.hover(2.0)
