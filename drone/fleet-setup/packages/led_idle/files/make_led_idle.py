#!/usr/bin/env python3
"""make_led_idle.py (05.12.2026, Claude, главный чат Мака): notify_manager.py «led_idle» = notify_manager.py проекта (38f2799d) + ОДНО изменение.
Зачем: в покое (IDLE) служба notify-manager 20 раз в секунду пишет все 6 лент (каждая запись - I2C и пауза 10 мс в drone.set_led), хотя 4 из
них (задние красные LED_1/LED_3, передние зелёные LED_2/LED_6) не меняются. Замер e6b1 05.12: служба ~26 % ядра после pg1f (скорее всего -
эти записи; проверить замером до/после).
Изменение: в _render_idle постоянные ленты пишутся при входе в IDLE (после любой смены картинки или возврата лент владельцем замка -
сброс в _conn_pos_reset, который уже вызывается при каждой смене) и потом раз в IDLE_STATIC_REFRESH_S = 5 с (на случай, если их перепишет
кто-то без замка). Радуга боковых лент LED_4/LED_5 - как была. Остальные состояния, замок, тревоги, звук - без изменений.
Пишет files/notify_manager.py рядом (новый файл; существующий не перезаписывает)."""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', '..', 'gcs_mac_20261130', 'repo', 'drone', 'ros2_ws', 'src', 'bumblebee', 'scripts', 'notify_manager.py')
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, 'notify_manager.py')
BASE = '38f2799d90a3bdbd56733854cedbf76bb7871b7ad76c766775ca63d5fbf0b2bb'      # = файл на e6b1 (сверено 91f: ключ nm)
raw = open(SRC, 'rb').read()
assert hashlib.sha256(raw).hexdigest() == BASE, 'base is not notify_manager.py 38f2799d'
s = raw.decode('utf-8')
EDITS = [
    ("_idle_hue = 0\n_conn_pos = -1\n",
     "_idle_hue = 0\n_conn_pos = -1\n"
     "# led_idle (05.12.2026): the four static idle strips are written on entering IDLE and then every IDLE_STATIC_REFRESH_S,\n"
     "# not 20 times a second (each set_led is an I2C write plus a 10 ms sleep). None = write them on the next idle frame.\n"
     "IDLE_STATIC_REFRESH_S = 5.0\n"
     "_idle_static_t = None\n"),
    ("def _render_idle():\n    global _idle_hue\n",
     "def _render_idle():\n    global _idle_hue, _idle_static_t\n"),
    ("    drone.set_led(drone.LED_4, drone.LED_ALL, r, g, b)   # right long strip\n"
     "    drone.set_led(drone.LED_1, drone.LED_ALL, *REAR)\n"
     "    drone.set_led(drone.LED_3, drone.LED_ALL, *REAR)\n"
     "    drone.set_led(drone.LED_2, drone.LED_ALL, *FRONT)\n"
     "    drone.set_led(drone.LED_6, drone.LED_ALL, *FRONT)\n",
     "    drone.set_led(drone.LED_4, drone.LED_ALL, r, g, b)   # right long strip\n"
     "    now = time.monotonic()\n"
     "    if _idle_static_t is None or now - _idle_static_t >= IDLE_STATIC_REFRESH_S:\n"
     "        drone.set_led(drone.LED_1, drone.LED_ALL, *REAR)\n"
     "        drone.set_led(drone.LED_3, drone.LED_ALL, *REAR)\n"
     "        drone.set_led(drone.LED_2, drone.LED_ALL, *FRONT)\n"
     "        drone.set_led(drone.LED_6, drone.LED_ALL, *FRONT)\n"
     "        _idle_static_t = now\n"),
    ("def _conn_pos_reset():\n    global _conn_pos\n    _conn_pos = -1\n",
     "def _conn_pos_reset():\n    global _conn_pos, _idle_static_t\n    _conn_pos = -1\n"
     "    _idle_static_t = None      # led_idle: any change of picture or owner -> the static idle strips are written again\n"),
]
for a, b in EDITS:
    assert s.count(a) == 1, 'edit anchor not found exactly once: ' + a[:60]
    s = s.replace(a, b)
assert not os.path.lexists(OUT), OUT + ' already exists - not overwriting'
with open(OUT, 'xb') as f:
    f.write(s.encode('utf-8'))
print('led_idle notify_manager.py', hashlib.sha256(s.encode('utf-8')).hexdigest())
