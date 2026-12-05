#!/usr/bin/env python3
"""ulog_flight.py (05.12.2026, Claude): разбор одного полёта PX4 ULog для e6b1 - режимы, взвод/разоружение и причины,
признание посадки (vehicle_land_detected), высота (local_position z / dist_bottom / distance_sensor), моторы по режимам,
наклон: заданный и настоящий, стики пилота, батарея. Только чтение файла. Запуск: python3 -I -B ulog_flight.py ФАЙЛ.ulg"""
import math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ulog_peek import parse, series

NAV = {0: 'MANUAL', 1: 'ALTCTL', 2: 'POSCTL', 3: 'AUTO_MISSION', 4: 'AUTO_LOITER', 5: 'AUTO_RTL', 14: 'OFFBOARD', 15: 'STAB', 17: 'AUTO_TAKEOFF', 18: 'AUTO_LAND'}


def rp(q):
    w, x, y, z = q
    return (math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))), math.degrees(math.asin(max(-1, min(1, 2 * (w * y - z * x))))))


def at(series_, t):
    """последняя запись не позже t"""
    best = None
    for r in series_:
        if r['timestamp'] <= t:
            best = r
        else:
            break
    return best


def mean(v):
    return sum(v) / len(v) if v else float('nan')


def main(path):
    F, S, D, L, I = parse(path)
    st = series(F, S, D, 'vehicle_status')
    if not st:
        print(path, ': нет vehicle_status'); return
    t0 = st[0]['timestamp']
    T = lambda t: (t - t0) / 1e6
    print('=== %s  (%.0f с)' % (path.split('/')[-1], T(st[-1]['timestamp'])))
    prev = None
    segs = []
    for r in st:
        k = (r['arming_state'], r['nav_state'])
        if k != prev:
            print('  t=%6.1f  %s %s%s' % (T(r['timestamp']), 'ВЗВЕДЁН' if k[0] == 2 else 'разоружён', NAV.get(k[1], k[1]),
                                          ('  (причина разоружения %s)' % r.get('latest_disarming_reason')) if prev and prev[0] == 2 and k[0] != 2 else ''))
            prev = k
            segs.append((r['timestamp'], k))
    for ts, lvl, txt in L:
        if any(w in txt for w in ('rm', 'isarm', 'akeoff', 'anding', 'denied', 'Kill', 'kill', 'ailsafe', 'reject', 'rror', 'Critical', 'not')):
            print('  L t=%6.1f %s' % (T(ts), txt.strip()[:140]))
    ld = series(F, S, D, 'vehicle_land_detected')
    prev = None
    for r in ld:
        k = (r.get('landed'), r.get('maybe_landed'), r.get('ground_contact'))
        if k != prev:
            print('  посадка t=%6.1f landed=%s maybe_landed=%s ground_contact=%s' % (T(r['timestamp']), *k))
            prev = k
    lp = series(F, S, D, 'vehicle_local_position')
    ds = series(F, S, D, 'distance_sensor')
    mc = series(F, S, D, 'manual_control_setpoint')
    am = series(F, S, D, 'actuator_motors')
    att = series(F, S, D, 'vehicle_attitude')
    asp = series(F, S, D, 'vehicle_attitude_setpoint')
    bat = series(F, S, D, 'battery_status')
    # по каждому отрезку «взведён»
    armed = []
    for i, (ts, k) in enumerate(segs):
        if k[0] == 2:
            te = segs[i + 1][0] if i + 1 < len(segs) else st[-1]['timestamp']
            armed.append((ts, te, NAV.get(k[1], k[1])))
    for a, b, mode in armed:
        inn = lambda s: [r for r in s if a <= r['timestamp'] <= b]
        m = [r['control'][:4] for r in inn(am) if r.get('control') and max(r['control'][:4]) > 0.05]
        A = [rp(r['q']) for r in inn(att)]
        Sp = [rp(r['q_d']) for r in inn(asp) if r.get('q_d')]
        thr = [-(r['thrust_body'][2]) for r in inn(asp) if r.get('thrust_body')]
        sticks = inn(mc)
        z = [r['z'] for r in inn(lp)]
        db = [r['dist_bottom'] for r in inn(lp) if r.get('dist_bottom_valid')]
        dd = [r['current_distance'] for r in inn(ds)]
        bv = [r['voltage_v'] for r in inn(bat)]
        print('  -- взведён %.1f…%.1f с (%.1f с) режим %s' % (T(a), T(b), (b - a) / 1e6, mode))
        if m:
            print('     моторы в среднем M1..M4: %s; разница макс-мин %.2f' % (' '.join('%.2f' % mean([x[k] for x in m]) for k in range(4)), max(mean([x[k] for x in m]) for k in range(4)) - min(mean([x[k] for x in m]) for k in range(4))))
        if A:
            print('     наклон настоящий: крен %.1f…%.1f (ср %.1f), тангаж %.1f…%.1f (ср %.1f)°' % (min(x[0] for x in A), max(x[0] for x in A), mean([x[0] for x in A]), min(x[1] for x in A), max(x[1] for x in A), mean([x[1] for x in A])))
        if Sp:
            print('     наклон заданный: крен ср %.1f°, тангаж ср %.1f° ; тяга ср %.2f, макс %.2f' % (mean([x[0] for x in Sp]), mean([x[1] for x in Sp]), mean(thr), max(thr) if thr else float('nan')))
        if sticks:
            print('     стики пилота ср: крен %.2f тангаж %.2f газ %.2f (газ мин %.2f)' % (mean([r.get('roll', 0) for r in sticks]), mean([r.get('pitch', 0) for r in sticks]), mean([r.get('throttle', 0) for r in sticks]), min(r.get('throttle', 0) for r in sticks)))
        if z:
            print('     z (оценка, вниз +): от %.2f до %.2f, в начале %.2f, в конце %.2f' % (min(z), max(z), z[0], z[-1]))
        if db:
            print('     dist_bottom: от %.2f до %.2f, в конце %.2f' % (min(db), max(db), db[-1]))
        if dd:
            print('     дальномер: от %.2f до %.2f, в конце %.2f' % (min(dd), max(dd), dd[-1]))
        if bv:
            print('     батарея: %.2f → %.2f В, мин %.2f' % (bv[0], bv[-1], min(bv)))
        # последние 6 с перед разоружением: газ, признание посадки, z, дальномер
        tail = lambda s: [r for r in s if b - 6e6 <= r['timestamp'] <= b]
        tl = tail(ld)
        if tl:
            print('     последние 6 с: landed=%s maybe=%s; газ пилота мин %.2f; z %.2f→%.2f; дальномер %s' % (
                any(r.get('landed') for r in tl), any(r.get('maybe_landed') for r in tl),
                min([r.get('throttle', 0) for r in tail(mc)] or [float('nan')]),
                (tail(lp) or [{'z': float('nan')}])[0]['z'], (tail(lp) or [{'z': float('nan')}])[-1]['z'],
                '%.2f→%.2f' % (tail(ds)[0]['current_distance'], tail(ds)[-1]['current_distance']) if tail(ds) else '-'))


if __name__ == '__main__':
    for p in sys.argv[1:]:
        main(p)
