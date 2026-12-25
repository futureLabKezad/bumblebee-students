# Courier, brute force: try every order of the orders (6! = 720) and fly the shortest one.
import drone
import math

drone.require_map('field_real')
ORDERS = [7, 10, 5, 8, 2, 9]

def dist(a, b):
    pa, pb = drone.marker_xy(a), drone.marker_xy(b)
    return math.hypot(pa[0] - pb[0], pa[1] - pb[1])

def length(order):
    path = [0] + order + [0]
    return sum(dist(path[i], path[i + 1]) for i in range(len(path) - 1))

def perms(items):                        # all orders of a list (there is no itertools in the studio)
    if len(items) <= 1:
        return [items]
    out = []
    for i in range(len(items)):
        for rest in perms(items[:i] + items[i + 1:]):
            out.append([items[i]] + rest)
    return out

best = min(perms(ORDERS), key=length)
print('best order', best, 'path', round(length(best), 2), 'm')

if not drone.check_aruco(timeout=10):
    exit(1)

try:
    drone.takeoff(height=1.1)
    for m in best:
        if not drone.fly_to_marker(m, speed=0.10):
            print('did not reach marker', m)
            break
        drone.beep(1)
finally:
    drone.land_on_marker(0)
