#!/bin/bash
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) echo "STOP: hostname is $(hostname), this is not the third drone" >&2; exit 1;; esac; [ "$(hostname)" = "bumblebee-e6b1" ] || { echo "STOP: hostname is $(hostname), expected bumblebee-e6b1" >&2; exit 1; }
# rates.sh (Claude, 30.11.2026, пакет drone_pkg_pilot_guard_e6b1_20261130) - ТОЛЬКО ЧТЕНИЕ. Частоты на Pi третьего дрона за 12 с: /mavros/state,
# /mavros/rc/in (если есть), RC_CHANNELS (65) и HEARTBEAT (0) автопилота в /uas1/mavlink_source; список топиков rc. Для сторожа «пилот» pg1.
# Ничего не публикует, служб не вызывает, параметров не пишет, файлов на Pi не создаёт (исключение, как у других «только чтение»: ros2 может
# запустить свой daemon и писать журнал в ~/.ros/log). Код подсчёта (#@@PY@@ = pi\rates_probe.py) ПК вставляет сюда. Служба bumblebee должна работать.
set -u
echo "RT_HOST $(hostname)"
echo "RT_SVC bumblebee $(systemctl is-active bumblebee 2>/dev/null)"
set +u   # setup.bash ROS не терпит set -u
. /etc/profile.d/bumblebee-ros.sh < /dev/null 2>/dev/null
. /opt/ros/jazzy/setup.bash < /dev/null 2>/dev/null
while IFS= read -r line; do . "${line#source }" < /dev/null 2>/dev/null; done < <(grep -E '^source /home/lb/[A-Za-z0-9_./-]+/(local_)?setup\.bash$' "$HOME/start_bumblebee.sh" 2>/dev/null)
set -u
echo "RT_TOPICS $(timeout 20 ros2 topic list < /dev/null 2>/dev/null | grep -E '^/mavros/rc/|^/uas1/mavlink_source$|^/mavros/state$' | tr '\n' ' ')"
python3 -B - 25 <<'RTPY'
#!/usr/bin/env python3
"""rates_probe.py (Claude, 30.11.2026, пакет drone_pkg_pilot_guard_e6b1_20261130) - ТОЛЬКО ЧТЕНИЕ: за N секунд считает
/mavros/state, /mavros/rc/in (если есть), и в /uas1/mavlink_source - RC_CHANNELS (msgid 65) и HEARTBEAT (msgid 0) автопилота (sys 1, comp 1).
Ничего не публикует, служб не вызывает. Вывод: RATE <что> <Гц> n=<число>, RC_LAST chancount=.. rssi=.. ch1-8=.., RATES_DONE.
Запуск (ROS уже подключён): python3 -I -B rates_probe.py [секунд]"""
import struct
import sys
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, HistoryPolicy
from mavros_msgs.msg import Mavlink, State, RCIn

SECS = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0
RC_LEN = 42   # RC_CHANNELS: time_boot_ms u32, chan1..18 u16, chancount u8, rssi u8


def payload(length, words, full):
    length = int(length)
    w = [int(x) & 0xFFFFFFFFFFFFFFFF for x in words]
    if length < 0 or len(w) * 8 < length:
        return None
    raw = struct.pack('<%dQ' % len(w), *w)[:length]
    return (raw + bytes(max(0, full - len(raw))))[:full]


def main():
    rclpy.init()
    n = Node('rates_probe_ro')
    t = {'state': [], 'rcin': [], 'rc65': [], 'hb0': []}
    last = {}
    be = QoSProfile(depth=1000, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)
    st = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    n.create_subscription(State, '/mavros/state', lambda m: t['state'].append(time.monotonic()), st)
    n.create_subscription(RCIn, '/mavros/rc/in', lambda m: t['rcin'].append(time.monotonic()), QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))

    def ml(m):
        if int(m.framing_status) in (2, 3) or int(m.sysid) != 1 or int(m.compid) != 1:
            return
        if int(m.msgid) == 65:
            b = payload(m.len, m.payload64, RC_LEN)
            if b is not None:
                v = struct.unpack_from('<I18HBB', b, 0)
                last['rc'] = v
                t['rc65'].append(time.monotonic())
        elif int(m.msgid) == 0:
            t['hb0'].append(time.monotonic())
    n.create_subscription(Mavlink, '/uas1/mavlink_source', ml, be)
    t0 = time.monotonic()
    while time.monotonic() - t0 < SECS:
        rclpy.spin_once(n, timeout_sec=0.05)
    for k, name in (('state', '/mavros/state'), ('rcin', '/mavros/rc/in'), ('rc65', 'RC_CHANNELS(65) /uas1/mavlink_source'), ('hb0', 'HEARTBEAT(0) /uas1/mavlink_source')):
        x = t[k][1:]          # from the first message on (ROS discovery takes several seconds); the first one only starts the count
        r = (len(x) - 1) / (x[-1] - x[0]) if len(x) >= 2 and x[-1] > x[0] else 0.0
        gap = max((b - a for a, b in zip(x, x[1:])), default=0.0)
        print('RATE %s %.2f n=%d max_gap=%.2f' % (name, r, len(x), gap))
    if 'rc' in last:
        v = last['rc']
        print('RC_LAST chancount=%d rssi=%d ch1-8=%s' % (v[19], v[20], ','.join(str(c) for c in v[1:9])))
    else:
        print('RC_LAST none')
    print('RATES_DONE')
    n.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
RTPY
echo "RT_EXIT $?"
