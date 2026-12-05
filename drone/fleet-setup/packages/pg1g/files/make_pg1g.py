#!/usr/bin/env python3
"""make_pg1g.py (05.12.2026, Claude, главный чат Мака): drone.py pg1g = pg1f (cead4e98, стоит на e6b1 с 05.12 14:49) + ДВА изменения.

Найдено 05.12 (доказано): запуск дрона перенаправляет топик пульта MAVROS /mavros/rc/in -> /mavros/mavros/in
(launch/mavros_scoped_config.py, MAVROS_REMAPPINGS - так же, как /mavros/cmd/arming -> /mavros/mavros/arming, который drone.py уже зовёт
по новому имени). drone.py с pg1 слушал старое имя /mavros/rc/in, где 0 сообщений; поэтому pg1c добавил разбор ВСЕГО потока
/uas1/mavlink_source (~370 сообщений в секунду в Python, ~40 % ядра на процесс) ради RC_CHANNELS. Замер на e6b1 05.12 15:41 (окно 95):
RCIn /mavros/mavros/in 9,64 Гц = RC_CHANNELS 9,58 Гц; /mavros/rc/in 0.

Изменения: 1) подписка RCIn на /mavros/mavros/in (обработчик _on_rc_in тот же, тот же кэш _rc_msg/_rc_time, что читает сторож);
2) подписка на /uas1/mavlink_source убрана у всех процессов. Флаг RC_STREAM (pg1f) остаётся в файле, но больше ничего не включает.
Пишет files/drone.py рядом (новый файл; существующий не перезаписывает)."""
import hashlib
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', '..', 'drone_pkg_pg1f_e6b1_20261204', 'files', 'drone.py')
OUT = os.path.join(HERE, 'drone.py')
raw = open(SRC, 'rb').read()
assert hashlib.sha256(raw).hexdigest() == 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd', 'base is not pg1f cead4e98'
s = raw.decode('utf-8')

a1 = "    _node.create_subscription(RCIn, '/mavros/rc/in', _on_rc_in,"
b1 = ("    # pg1g (05.12.2026): the launch remaps MAVROS /mavros/rc/in -> /mavros/mavros/in (mavros_scoped_config.py), as it does for arming\n"
      "    _node.create_subscription(RCIn, '/mavros/mavros/in', _on_rc_in,")
assert s.count(a1) == 1
s = s.replace(a1, b1)

a2 = ("    if RC_STREAM:   # pg1f: not in notify_manager.py / wifi_manager.py\n"
      "        _node.create_subscription(Mavlink, '/uas1/mavlink_source', _on_mavlink_source,\n"
      "                                  QoSProfile(depth=100, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE))   # pg1c: RC_CHANNELS\n")
b2 = ("    # pg1g: no subscription to /uas1/mavlink_source any more (RC comes from /mavros/mavros/in above; ~40 % of a core saved per process).\n"
      "    # _on_mavlink_source and RC_STREAM stay only for reference and tests.\n")
assert s.count(a2) == 1
s = s.replace(a2, b2)

assert not os.path.lexists(OUT), 'files/drone.py already exists - not overwriting'
with open(OUT, 'xb') as f:
    f.write(s.encode('utf-8'))
print('pg1g drone.py', hashlib.sha256(s.encode('utf-8')).hexdigest())
