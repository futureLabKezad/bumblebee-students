# Задание 3 «Ловушка». Найди две ошибки: студия должна их показать.
import drone

drone.require_map('field_real')
drone.takeoff(height=0.9)
drone.fly_to_marker(3, speed=0.5)
drone.hover(2.0)
