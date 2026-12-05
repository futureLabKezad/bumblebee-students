#!/usr/bin/env python3
"""compare_px4.py (04.12.2026, Claude, главный чат Мака) - сравнение сохранённых чтений настроек PX4 трёх дронов (только файлы на Маке,
к дронам не подключается). Что общее (ставить на каждый дрон пускачом), что своё у каждого (не трогать), что отличается и требует решения.
Запуск: /usr/bin/python3 -I -B fleet_20261204/tools/compare_px4.py   (пишет fleet_20261204/px4_sravnenie.tsv; не перезаписывает)"""
import glob
import os
import re
import sys

PROJ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = {
    'e6b1': 'bench_kit_20261124_r17e_e6b1/params_check/etalon_e6b1_bench_20261125_132314.params',          # после G1-G6, 25.11
    '20EC': 'qgc_card_set_20261113_r12/baseline_20261104_1145_plus_registry_20261113_plus_g5.params',       # основа 04.11 + реестр 13.11 + G5
    '2503_zavod': 'drone2_20261119/params/backup_2503_before_20261119_1859.params',                         # ДО групп: как с завода
}
GROUPS = sorted(glob.glob(os.path.join(PROJ, 'drone2_20261119/params/qgc_groups/G*.params')))
COUNTERS = {'COM_FLIGHT_UUID', 'LND_FLIGHT_T_HI', 'LND_FLIGHT_T_LO'}
OWN = re.compile(r'^(CAL_|TC_|SENS_BOARD_[XY]_OFF$|SENS_BOARD_ROT$|RC\d+_(MIN|MAX|TRIM|REV|DZ)$|RC_CHAN_CNT$|BAT\d_V_DIV$|BAT\d_A_PER_V$|'
                 r'BAT\d_V_OFFS_CURR$|SENS_DPRES_OFF$|SYS_HAS_|COM_ARM_.*_ID$|_HASH_CHECK$)')


def num(v):
    try:
        return float(v)
    except ValueError:
        return None


def same(a, b):
    if a == b:
        return True
    x, y = num(a), num(b)
    if x is None or y is None:
        return False
    return abs(x - y) <= 1e-6 * max(1.0, abs(x), abs(y))


def read(path, comp='1'):
    d = {}
    with open(os.path.join(PROJ, path), encoding='utf-8-sig', errors='replace') as f:
        for line in f:
            p = line.rstrip('\r\n').split('\t')
            if line.startswith('#') or len(p) < 5 or p[1] != comp:
                continue
            d[p[2]] = p[3]
    return d


def main():
    out = os.path.join(PROJ, 'fleet_20261204', 'px4_sravnenie.tsv')
    if os.path.lexists(out):
        print('файл уже есть, не перезаписываю: ' + out)
        return 4
    data = {k: read(v) for k, v in SRC.items()}
    grp = {}
    for g in GROUPS:
        gname = os.path.basename(g).split('_')[0]
        for n, v in read(g).items():
            grp.setdefault(n, []).append((gname, v))
    names = sorted(set().union(*[set(d) for d in data.values()]) | set(grp))
    rows, cnt = [], {}
    for n in names:
        e, c, z = data['e6b1'].get(n), data['20EC'].get(n), data['2503_zavod'].get(n)
        g = grp.get(n)
        if n in COUNTERS:
            kind = 'счётчик'
        elif g:
            gv = g[-1][1]
            kind = 'группа ' + '+'.join(x[0] for x in g)
            if e is None or not same(e, gv):
                kind += ' (e6b1 НЕ равно группе)'
        elif OWN.match(n):
            kind = 'своё'
        elif e is None or c is None:
            kind = 'нет на одном из двух (e6b1/20EC)'
        elif not same(e, c):
            kind = 'ОТЛИЧИЕ e6b1/20EC вне групп'
        else:
            kind = 'общее, равно'
        zf = '' if z is None else ('=' if (e is not None and same(z, e)) else 'завод другое')
        cnt[kind] = cnt.get(kind, 0) + 1
        rows.append((n, kind, e or '', c or '', z or '', zf, ' '.join('%s=%s' % x for x in (g or []))))
    with open(out, 'x', encoding='utf-8') as f:
        f.write('имя\tвид\te6b1 (25.11)\t20EC (13.11)\t2503 до групп (19.11)\tзавод против e6b1\tгруппы\n')
        for r in rows:
            f.write('\t'.join(r) + '\n')
    print('имён всего: %d (e6b1 %d, 20EC %d, 2503 %d); в группах G: %d' % (len(names), len(data['e6b1']), len(data['20EC']), len(data['2503_zavod']), len(grp)))
    for k in sorted(cnt, key=lambda x: -cnt[x]):
        print('  %4d  %s' % (cnt[k], k))
    fz = [r for r in rows if r[5] == 'завод другое' and not r[1].startswith(('своё', 'счётчик'))]
    print('завод (2503 до групп) отличается от e6b1 вне «своих»: %d, из них в группах G: %d' % (len(fz), sum(1 for r in fz if r[1].startswith('группа'))))
    print('записано: ' + out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
