# -*- coding: utf-8 -*-
# make_sums_puskachi.py (Claude, 01.12.2026) - пишет bb_mission/SHA256SUMS_ПУСКАЧИ.txt: sha256 кода пускача bb_mission Мака (пути от корня
# mac_puskachi_e6b1_20261130, формат sha256sum, LF). Его sha256 называют закрепление и разрешение (ключ ПУСКАЧИ_МАК_SHA256, gates/README.md).
# К дрону не подключается.
#   /usr/bin/python3 -I bb_mission/make_sums_puskachi.py           записать (старый файл - в bb_mission/_aside/, не стирается) и напечатать sha256
#   /usr/bin/python3 -I bb_mission/make_sums_puskachi.py --check   только сверить; код 1, если отличается
import datetime
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
OUT = os.path.join(HERE, 'SHA256SUMS_ПУСКАЧИ.txt')
FILES = [
    'bb_mission/60_sverka_bb_mission_e6b1.command',
    'bb_mission/61_ustanovka_bb_mission_e6b1.command',
    'bb_mission/62_otkat_bb_mission_e6b1.command',
    'bb_mission/80_zamer_poletov_e6b1.command',
    'bb_mission/gates/README.md',
    'bb_mission/make_sums_puskachi.py',
    'bb_mission/run_bb_mission.py',
    'bb_mission/run_flights_measure.py',
    'bb_mission/zamer/SHA256SUMS_ПК.txt',
    'bb_mission/zamer/pi/flights_measure.sh',
    'lib/bb_mac.py',
    'lib/check_target.py',
]


def text():
    rows = []
    for rel in FILES:
        with open(os.path.join(KIT, rel), 'rb') as f:
            rows.append(hashlib.sha256(f.read()).hexdigest() + '  ' + rel + '\n')
    return ''.join(rows).encode('utf-8')


if __name__ == '__main__':
    t = text()
    if '--check' in sys.argv:
        have = open(OUT, 'rb').read() if os.path.exists(OUT) else b''
        same = have == t
        print('SHA256SUMS_ПУСКАЧИ.txt ' + ('равен коду пускача' if same else 'ОТЛИЧАЕТСЯ от кода пускача') + ': ' + str(len(FILES)) + ' файлов, sha256 '
              + hashlib.sha256(have).hexdigest())
        sys.exit(0 if same else 1)
    if os.path.exists(OUT):
        aside = os.path.join(HERE, '_aside')
        os.makedirs(aside, exist_ok=True)
        os.replace(OUT, os.path.join(aside, 'SHA256SUMS_ПУСКАЧИ.txt.bak_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S')))
    with open(OUT, 'xb') as f:
        f.write(t)
    print('SHA256SUMS_ПУСКАЧИ.txt: ' + str(len(FILES)) + ' файлов, sha256 ' + hashlib.sha256(t).hexdigest())
