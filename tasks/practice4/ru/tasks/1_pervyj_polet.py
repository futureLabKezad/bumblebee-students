# Задание 1. Первый полёт: взлёт над меткой 0, долететь до метки 2, вернуться, сесть.
# Измени маршрут: долети до другой метки и обратно.
import drone

drone.require_map('field_real')
if not drone.check_aruco(timeout=10):      # дрон стоит на метке 0 и видит её
    exit(1)

try:
    drone.takeoff(height=0.9)
    drone.hover(1.0)
    if drone.fly_to_marker(2, speed=0.10):
        drone.hover(2.0)
        drone.fly_to_marker(0, speed=0.10)
finally:
    drone.land_on_marker(0)                # садимся всегда, даже если что-то пошло не так
