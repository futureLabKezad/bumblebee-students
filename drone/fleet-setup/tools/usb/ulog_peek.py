#!/usr/bin/env python3
"""ulog_peek.py (05.12.2026, Claude): маленький разборщик PX4 ULog без сторонних модулей. Печатает: длительность, сообщения (L),
взвод/разоружение (vehicle_status.arming_state, nav_state), батарею, моторы (actuator_motors.control / actuator_outputs.output),
наклоны (vehicle_attitude q -> крен/тангаж). Запуск: python3 -I -B ulog_peek.py ФАЙЛ.ulg"""
import math, struct, sys

TYPES = {'int8_t': 'b', 'uint8_t': 'B', 'int16_t': 'h', 'uint16_t': 'H', 'int32_t': 'i', 'uint32_t': 'I', 'int64_t': 'q',
         'uint64_t': 'Q', 'float': 'f', 'double': 'd', 'bool': '?', 'char': 'c'}
SIZES = {k: struct.calcsize('<' + v) for k, v in TYPES.items()}


def parse(path):
    b = open(path, 'rb').read()
    assert b[:7] == b'ULog\x01\x12\x35', 'not ULog'
    pos = 16
    formats, subs, data, logs, info = {}, {}, {}, [], {}
    while pos + 3 <= len(b):
        size, typ = struct.unpack_from('<HB', b, pos)
        body = b[pos + 3:pos + 3 + size]
        pos += 3 + size
        t = chr(typ)
        if t == 'F':
            name, fields = body.decode('latin1').split(':', 1)
            formats[name] = [f.split(' ') for f in fields.strip(';').split(';') if f]
        elif t == 'A':
            multi, msgid = struct.unpack_from('<BH', body)
            subs[msgid] = (body[3:].decode('latin1'), multi)
        elif t == 'D':
            msgid = struct.unpack_from('<H', body)[0]
            data.setdefault(msgid, []).append(body[2:])
        elif t == 'L':
            lvl, ts = struct.unpack_from('<BQ', body)
            logs.append((ts, lvl, body[9:].decode('utf-8', 'replace')))
        elif t == 'I':
            kl = body[0]
            key = body[1:1 + kl].decode('latin1')
            info[key] = body[1 + kl:]
    return formats, subs, data, logs, info


def layout(formats, name):
    out = []
    for typ, fname in formats[name]:
        n = 1
        if '[' in typ:
            typ, n = typ.split('['); n = int(n.rstrip(']'))
        out.append((fname, typ, n))
    return out


def decode(formats, name, raw):
    rec, off = {}, 0
    for fname, typ, n in layout(formats, name):
        if typ in TYPES:
            sz = SIZES[typ]
            vals = [struct.unpack_from('<' + TYPES[typ], raw, off + i * sz)[0] for i in range(n)] if off + n * sz <= len(raw) else []
            rec[fname] = vals[0] if n == 1 and vals else vals
            off += sz * n
        else:
            sub = decode(formats, typ, raw[off:])
            off += sum(SIZES.get(t, 0) * k for _, t, k in layout(formats, typ)) * n
            rec[fname] = sub
    return rec


def series(formats, subs, data, name, inst=0):
    for mid, (n, m) in subs.items():
        if n == name and m == inst:
            return [decode(formats, name, r) for r in data.get(mid, [])]
    return []


def main(path):
    formats, subs, data, logs, info = parse(path)
    ver = info.get('ver_sw', b'')
    st = series(formats, subs, data, 'vehicle_status')
    t0 = None
    alltimes = [r.get('timestamp', 0) for r in st]
    if alltimes:
        t0 = alltimes[0]
    print('файл', path)
    print('сообщений vehicle_status: %d; длительность по ним: %.1f с' % (len(st), (alltimes[-1] - alltimes[0]) / 1e6 if len(alltimes) > 1 else 0))
    prev = None
    for r in st:
        k = (r.get('arming_state'), r.get('nav_state'))
        if k != prev:
            print('  t=%7.2f с  arming_state=%s nav_state=%s' % ((r['timestamp'] - t0) / 1e6, k[0], k[1]))
            prev = k
    for ts, lvl, txt in logs:
        print('  L t=%7.2f lvl=%s %s' % (((ts - t0) / 1e6) if t0 else ts / 1e6, chr(lvl) if lvl > 40 else lvl, txt[:150]))
    bat = series(formats, subs, data, 'battery_status')
    if bat:
        v = [r.get('voltage_v', 0) for r in bat]
        print('батарея: от %.2f до %.2f В (первое %.2f, последнее %.2f)' % (min(v), max(v), v[0], v[-1]))
    am = series(formats, subs, data, 'actuator_motors')
    if am:
        mx = [max((r.get('control') or [0])[:4]) for r in am]
        print('actuator_motors: записей %d; макс команда моторов %.2f' % (len(am), max(mx)))
        top = sorted(range(len(am)), key=lambda i: -max((am[i].get('control') or [0])[:4]))[:1]
        for i in top:
            c = am[i]['control'][:4]
            print('  пик t=%.2f с: M1..M4 = %s' % ((am[i]['timestamp'] - t0) / 1e6, ', '.join('%.2f' % x for x in c)))
        armed = [r for r in am if max((r.get('control') or [0])[:4]) > 0.05]
        if armed:
            avg = [sum(r['control'][k] for r in armed) / len(armed) for k in range(4)]
            print('  среднее при работе моторов M1..M4 = %s (%d записей)' % (', '.join('%.2f' % x for x in avg), len(armed)))
    att = series(formats, subs, data, 'vehicle_attitude')
    if att:
        def rp(q):
            w, x, y, z = q
            roll = math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
            pitch = math.degrees(math.asin(max(-1, min(1, 2 * (w * y - z * x)))))
            return roll, pitch
        rps = [rp(r['q']) for r in att if r.get('q')]
        print('наклоны: крен от %.1f до %.1f°, тангаж от %.1f до %.1f°' % (min(a for a, _ in rps), max(a for a, _ in rps), min(b for _, b in rps), max(b for _, b in rps)))


if __name__ == '__main__':
    main(sys.argv[1])
