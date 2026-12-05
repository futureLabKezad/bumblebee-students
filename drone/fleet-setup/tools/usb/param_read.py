#!/usr/bin/env python3
"""param_read.py (05.12.2026, Claude, главный чат Мака) - ТОЛЬКО ЧТЕНИЕ: значения параметров PX4 по USB.
Шлёт только PARAM_REQUEST_READ (MAVLink 20) по имени; принимает PARAM_VALUE (22). PARAM_SET не шлёт никогда - в файле его нет.
Запуск: python3 -I -B param_read.py ИМЯ [ИМЯ ...]"""
import os
import struct
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ulog_get as u  # noqa: E402

u.CRC_EXTRA.update({20: 214, 22: 220})
assert 23 not in u.CRC_EXTRA          # PARAM_SET (23) не собирается


def main(names):
    L = u.Link()
    for name in names:
        got = None
        for _ in range(3):
            L.send(20, struct.pack('<hBB16s', -1, u.TSYS, u.TCOMP, name.encode('ascii')))
            while True:
                m = L.read({22}, 1.5)
                if m is None:
                    break
                p = u.pad(m[1], 25)
                val, cnt, idx, pid, typ = struct.unpack('<fHH16sB', p)
                pid = pid.split(b'\0')[0].decode('ascii', 'replace')
                if pid == name:
                    if typ in (1, 2, 3, 4, 5, 6):   # целые лежат в тех же 4 байтах
                        val = struct.unpack('<i', p[:4])[0]
                    got = val
                    break
            if got is not None:
                break
        print('%s %s' % (name, 'НЕТ ОТВЕТА' if got is None else (('%.4f' % got) if isinstance(got, float) else got)))


if __name__ == '__main__':
    main(sys.argv[1:])
