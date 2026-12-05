#!/usr/bin/env python3
"""make_pg1f.py (04.12.2026, Claude, главный чат Мака): drone.py pg1f = pg1e (dab1b608) + ОДНО изменение.

Что нашли 04.12 на e6b1 (после установки pg1e в 10:21 и перезагрузки): службы notify_manager.py и wifi_manager.py едят 59 % и
44 % ядра (ps), Pi в покое занят на 85-90 %. Обе службы импортируют этот drone.py только ради светодиодов, звуков и состояния
полётника (get_fcu_status, get_telemetry, set_led, play_tune...) и НИКОГДА не командуют полётом, но _init() pg1c подписывает и
их на /uas1/mavlink_source (~370 сообщений в секунду, каждое разбирается в Python). 25.11 на том же дроне со старым drone.py
такой нагрузки не было (bench_pi_state_20261125_095749.txt). Разбор: ispravlenie_armed_20261204/CPU_MANAGERS.md.

Изменение: процесс, чей главный файл - ровно /home/lb/ros2_ws/src/bumblebee/scripts/notify_manager.py или .../wifi_manager.py
(полный путь, как их запускает systemd на дроне), эту подписку не получает (RC_STREAM = False). Вторая редакция после независимой
проверки (review_pg1f_20261204/ПРОВЕРКА_PG1F.md, М1): первая (802e6ec7, в _aside_v1_802e6ec7, на дрон не ставилась) отбирала по одному
имени файла - программа полёта с таким именем в другой папке осталась бы без слоя «пульт». Третья редакция после повторной проверки
(ПОВТОРНАЯ_ПРОВЕРКА_PG1F.md, Н1): вторая (36e672e9, в _aside_v2_36e672e9, на дрон не ставилась) звала os.path.abspath - при относительном
argv[0] и удалённой рабочей папке импорт падал; теперь сравнивается ровно строка запуска.
Все остальные программы (программы полёта, bb_mission, flight.py) получают её, как в pg1e: для них код тот же до байта, кроме
одной проверки «if RC_STREAM:». Без подписки у службы просто нет запомненного пульта; если бы такая служба когда-нибудь вызвала
команду полёта, сторож решал бы по свежему состоянию полётника и сказал бы «no fresh RC» - так pg1c уже делает при выключенном пульте.

Пишет files/drone.py рядом (новый файл; существующий не перезаписывает)."""
import hashlib
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', '..', 'mac_puskachi_e6b1_20261130', 'pg1_drone', 'files', 'drone.py')
OUT = os.path.join(HERE, 'drone.py')
raw = open(SRC, 'rb').read()
assert hashlib.sha256(raw).hexdigest() == 'dab1b608c81607f295b8363cb85b35b80e13aa1251bfe55bec2d00fd85a445b9', 'base is not pg1e dab1b608'
s = raw.decode('utf-8')
assert '\r' not in s

a1 = "PILOT_RC_SWITCH_US = 100    # a mode switch that moved more than this from its arming position\n"
b1 = a1 + (
    "# pg1f (04.12.2026): notify_manager.py and wifi_manager.py import this module only for LEDs, tunes and the FCU status; they never\n"
    "# command flight. _init() used to subscribe them, too, to /uas1/mavlink_source (~370 msg/s, each one parsed in Python): on e6b1\n"
    "# that cost about 40 % of a CPU core in each service (04.12). They do not get that subscription any more. Every other program\n"
    "# (flight scripts, bb_mission) is unchanged. A process without it has no RC cache: pilot_has_control() then decides on the fresh\n"
    "# FCU state only and says \"no fresh RC\", as pg1c already does when the transmitter is off.\n"
    "# Only these two files, by the exact string systemd starts them with (no abspath: it raises when the working directory is gone):\n"
    "# a program with the same file name elsewhere keeps the RC stream.\n"
    "RC_STREAM_OFF_FOR = ('/home/lb/ros2_ws/src/bumblebee/scripts/notify_manager.py', '/home/lb/ros2_ws/src/bumblebee/scripts/wifi_manager.py')\n"
    "RC_STREAM = not (getattr(sys, 'argv', None) and sys.argv[0] in RC_STREAM_OFF_FOR)\n")
assert s.count(a1) == 1
s = s.replace(a1, b1)

a2 = ("    _node.create_subscription(Mavlink, '/uas1/mavlink_source', _on_mavlink_source,\n"
      "                              QoSProfile(depth=100, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE))   # pg1c: RC_CHANNELS\n")
b2 = ("    if RC_STREAM:   # pg1f: not in notify_manager.py / wifi_manager.py\n"
      "        _node.create_subscription(Mavlink, '/uas1/mavlink_source', _on_mavlink_source,\n"
      "                                  QoSProfile(depth=100, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE))   # pg1c: RC_CHANNELS\n")
assert s.count(a2) == 1
s = s.replace(a2, b2)

assert not os.path.lexists(OUT), 'files/drone.py already exists - not overwriting'
with open(OUT, 'xb') as f:
    f.write(s.encode('utf-8'))
print('pg1f drone.py', hashlib.sha256(s.encode('utf-8')).hexdigest())
