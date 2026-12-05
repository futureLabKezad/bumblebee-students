#!/usr/bin/env python3
"""floor_rate_probe.py (Claude, 04.12.2026, пускачи Мака, шаг diag_floor) - ТОЛЬКО ЧТЕНИЕ: за N секунд считает на Pi
- в /uas1/mavlink_source (BEST_EFFORT, как floor_frame): DISTANCE_SENSOR (132) вниз (orientation 25) от автопилота sys 1,
  RC_CHANNELS (65) и HEARTBEAT (0) sys 1 comp 1, и все сообщения sys 1;
- /floor_frame/status (сколько раз в секунду и что пишет в нём rate_hz);
- /mavros/state.
Зачем: 04.12 floor_frame пишет rate_hz 5,6-7,2 вместо 8-12 (27.11 было 9,8). Этот пробник тоже может терять на загруженном Pi,
поэтому, кроме частот, он считает ПРОПУСКИ: по seq пакетов автопилота (sys 1 comp 1; пропуск = пакет ушёл из полётника, но сюда
не дошёл) и по time_boot_ms самих DISTANCE_SENSOR (с каким шагом их шлёт полётник). Частота DS мала, пропусков seq нет, шаг
time_boot_ms ~ 1/частота - мало шлёт полётник; пропуски seq есть - теряется по дороге (UART, MAVROS, DDS или сам пробник).
Ничего не публикует, служб не вызывает, параметров не пишет. Запуск (ROS уже подключён): python3 -B - [секунд]"""
import json
import struct
import sys
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, HistoryPolicy
from mavros_msgs.msg import Mavlink, State, RCIn
from std_msgs.msg import String

SECS = float(sys.argv[1]) if len(sys.argv) > 1 else 20.0
DS_LEN = 39       # DISTANCE_SENSOR: time u32, min/max/current u16, type/id/orientation/covariance u8, hfov/vfov f32, q 4f, signal u8
ROT_DOWN = 25


def payload(length, words, full):
    length = int(length)
    w = [int(x) & 0xFFFFFFFFFFFFFFFF for x in words]
    if length < 0 or len(w) * 8 < length:
        return None
    raw = struct.pack('<%dQ' % len(w), *w)[:length]
    return (raw + bytes(max(0, full - len(raw))))[:full]


def rate(x):
    x = x[1:]          # from the first message on (ROS discovery takes several seconds); the first one only starts the count
    r = (len(x) - 1) / (x[-1] - x[0]) if len(x) >= 2 and x[-1] > x[0] else 0.0
    gap = max((b - a for a, b in zip(x, x[1:])), default=0.0)
    return r, len(x), gap


def main():
    rclpy.init()
    n = Node('floor_rate_probe_ro')
    t = {'ds': [], 'rc65': [], 'hb0': [], 'all1': [], 'status': [], 'state': [], 'rcin': [], 'rcin2': []}
    keys = {}
    ffr = []
    sq = {'prev': None, 'got': 0, 'lost': 0}
    tb = []
    armed = []
    be = QoSProfile(depth=1000, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)

    def ml(m):
        now = time.monotonic()
        if int(m.framing_status) in (2, 3) or int(m.sysid) != 1:
            return
        t['all1'].append(now)
        mid = int(m.msgid)
        if int(m.compid) == 1:
            s = int(m.seq) & 0xFF
            if sq['prev'] is not None:
                sq['lost'] += (s - sq['prev'] - 1) % 256
            sq['prev'] = s
            sq['got'] += 1
        if mid == 132:
            b = payload(m.len, m.payload64, DS_LEN)
            if b is not None and b[12] == ROT_DOWN:
                k = 'comp%d_id%d' % (int(m.compid), b[11])
                keys[k] = keys.get(k, 0) + 1
                t['ds'].append(now)
                tb.append(struct.unpack_from('<I', b, 0)[0])
        elif int(m.compid) == 1 and mid == 65:
            t['rc65'].append(now)
        elif int(m.compid) == 1 and mid == 0:
            t['hb0'].append(now)

    def fs(m):
        t['status'].append(time.monotonic())
        try:
            d = json.loads(m.data)
            if isinstance(d, dict) and isinstance(d.get('rate_hz'), (int, float)):
                ffr.append(float(d['rate_hz']))
        except ValueError:
            pass

    n.create_subscription(Mavlink, '/uas1/mavlink_source', ml, be)
    # 05.12: launch remaps /mavros/rc/in -> /mavros/mavros/in (mavros_scoped_config.py): count both (read only)
    n.create_subscription(RCIn, '/mavros/rc/in', lambda m: t['rcin'].append(time.monotonic()), QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))
    n.create_subscription(RCIn, '/mavros/mavros/in', lambda m: t['rcin2'].append(time.monotonic()), QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))
    n.create_subscription(String, '/floor_frame/status', fs, QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT))
    def stf(m):
        t['state'].append(time.monotonic())
        armed.append(bool(m.armed))

    n.create_subscription(State, '/mavros/state', stf,
                          QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    t0 = time.monotonic()
    prev, lag = t0, 0.0
    while time.monotonic() - t0 < SECS:
        rclpy.spin_once(n, timeout_sec=0.05)
        now = time.monotonic()
        lag, prev = max(lag, now - prev), now
    for k, name in (('ds', 'DISTANCE_SENSOR(132)down /uas1/mavlink_source'), ('rc65', 'RC_CHANNELS(65) /uas1/mavlink_source'),
                    ('hb0', 'HEARTBEAT(0) /uas1/mavlink_source'), ('all1', 'ALL_SYS1 /uas1/mavlink_source'),
                    ('status', '/floor_frame/status'), ('state', '/mavros/state'), ('rcin', 'RCIn /mavros/rc/in'), ('rcin2', 'RCIn /mavros/mavros/in')):
        r, cnt, gap = rate(t[k])
        print('RATE %s %.2f n=%d max_gap=%.2f' % (name, r, cnt, gap))
    print('DS_KEYS %s' % (' '.join('%s=%d' % kv for kv in sorted(keys.items())) or 'none'))
    print('SEQ_SYS1_COMP1 got=%d lost=%d' % (sq['got'], sq['lost']))
    st = sorted(b - a for a, b in zip(tb, tb[1:]) if 0 < b - a < 5000)
    if st:
        span = (tb[-1] - tb[0]) / 1000.0
        print('DS_TBOOT n=%d span_s=%.2f step_ms_median=%d step_ms_min=%d step_ms_max=%d fc_rate_hz=%.2f'
              % (len(tb), span, st[len(st) // 2], st[0], st[-1], 1000.0 / st[len(st) // 2]))
    else:
        print('DS_TBOOT none')
    print('STATE_ARMED_SEEN %s' % ('true' if any(armed) else ('false' if armed else 'none')))
    if ffr:
        print('FF_RATE_HZ n=%d min=%.2f max=%.2f last=%.2f' % (len(ffr), min(ffr), max(ffr), ffr[-1]))
    else:
        print('FF_RATE_HZ none')
    print('PROBE_MAX_LOOP_S %.3f' % lag)
    print('FLOOR_RATES_DONE')
    n.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
