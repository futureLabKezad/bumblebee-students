#!/usr/bin/env python3
"""ulog_get.py (05.12.2026, Claude, главный чат Мака) - ТОЛЬКО ЧТЕНИЕ: список и скачивание журналов полётника PX4 по USB (MAVLink LOG_*),
без QGroundControl и без сторонних модулей. Шлёт только LOG_REQUEST_LIST / LOG_REQUEST_DATA / LOG_REQUEST_END - ничего в полётнике не меняет.
Запуск: python3 -I -B ulog_get.py list            - список (номер, время UTC, размер)
        python3 -I -B ulog_get.py get N [N ...]   - скачать журналы с этими номерами в эту папку (файл не перезаписывается)"""
import os, struct, sys, termios, time, select, datetime

PORT = '/dev/cu.usbmodem01'
HERE = os.path.dirname(os.path.abspath(__file__))
CRC_EXTRA = {117: 128, 118: 56, 119: 116, 120: 134, 122: 203, 0: 50}
SYS, COMP, TSYS, TCOMP = 255, 190, 1, 1
seq = 0


def x25(data, crc=0xFFFF):
    for b in data:
        tmp = b ^ (crc & 0xFF)
        tmp = (tmp ^ (tmp << 4)) & 0xFF
        crc = ((crc >> 8) ^ (tmp << 8) ^ (tmp << 3) ^ (tmp >> 4)) & 0xFFFF
    return crc


def frame(msgid, payload):
    global seq
    while len(payload) > 1 and payload[-1] == 0:      # MAVLink 2 trims trailing zeros
        payload = payload[:-1]
    hdr = struct.pack('<BBBBBBBHB', 0xFD, len(payload), 0, 0, seq & 0xFF, SYS, COMP, msgid & 0xFFFF, msgid >> 16)
    seq += 1
    crc = x25(hdr[1:] + payload)
    crc = x25(bytes([CRC_EXTRA[msgid]]), crc)
    return hdr + payload + struct.pack('<H', crc)


class Link:
    def __init__(self):
        self.fd = os.open(PORT, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        a = termios.tcgetattr(self.fd)
        a[0] = 0; a[1] = 0; a[3] = 0
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        termios.tcsetattr(self.fd, termios.TCSANOW, a)
        self.buf = b''

    def send(self, msgid, payload):
        os.write(self.fd, frame(msgid, payload))

    def read(self, want, timeout):
        """Следующее сообщение из множества want: (msgid, payload) или None."""
        end = time.time() + timeout
        while True:
            while True:
                i = self.buf.find(b'\xfd')
                j = self.buf.find(b'\xfe')
                cand = [k for k in (i, j) if k >= 0]
                if not cand:
                    self.buf = b''
                    break
                k = min(cand)
                self.buf = self.buf[k:]
                if self.buf[0] == 0xFD:
                    if len(self.buf) < 10:
                        break
                    ln = self.buf[1]
                    sig = 13 if self.buf[2] & 1 else 0
                    tot = 10 + ln + 2 + sig
                    if len(self.buf) < tot:
                        break
                    msgid = self.buf[7] | (self.buf[8] << 8) | (self.buf[9] << 16)
                    payload = self.buf[10:10 + ln]
                    ok = True
                    if msgid in CRC_EXTRA:
                        c = x25(self.buf[1:10 + ln]); c = x25(bytes([CRC_EXTRA[msgid]]), c)
                        ok = struct.unpack('<H', self.buf[10 + ln:12 + ln])[0] == c
                    self.buf = self.buf[tot if ok else 1:]
                    if ok and msgid in want:
                        return msgid, payload
                else:
                    if len(self.buf) < 6:
                        break
                    ln = self.buf[1]
                    tot = 6 + ln + 2
                    if len(self.buf) < tot:
                        break
                    self.buf = self.buf[tot:]
            left = end - time.time()
            if left <= 0:
                return None
            r, _, _ = select.select([self.fd], [], [], min(left, 0.2))
            if r:
                try:
                    self.buf += os.read(self.fd, 65536)
                except BlockingIOError:
                    pass


def pad(p, n):
    return (p + bytes(n))[:n]


def do_list(L):
    L.send(117, struct.pack('<HHBB', 0, 0xFFFF, TSYS, TCOMP))
    got = {}
    total = None
    last = time.time()
    while time.time() - last < 4:
        m = L.read({118}, 1.0)
        if not m:
            continue
        last = time.time()
        t_utc, size, lid, num, lastnum = struct.unpack('<IIHHH', pad(m[1], 14))
        got[lid] = (t_utc, size)
        total = num
        if total and len(got) >= total:
            break
    return got, total


def main():
    L = Link()
    if len(sys.argv) > 1 and sys.argv[1] == 'list':
        got, total = do_list(L)
        print('журналов в полётнике: %s, получено строк: %d' % (total, len(got)))
        for lid in sorted(got)[-int(sys.argv[2]) if len(sys.argv) > 2 else 0:]:
            t, s = got[lid]
            ts = datetime.datetime.utcfromtimestamp(t).strftime('%Y-%m-%d %H:%M:%S') if t else '-'
            print('%4d  %s UTC  %9d байт' % (lid, ts, s))
        return 0
    if len(sys.argv) > 2 and sys.argv[1] == 'get':
        got, total = {}, None
        for _try in range(3):
            got, total = do_list(L)
            if total and len(got) >= total:
                break
        print('список: %s из %s' % (len(got), total))
        for a in sys.argv[2:]:
            lid = int(a)
            if lid not in got:
                print('нет журнала', lid); continue
            t, size = got[lid]
            out = os.path.join(HERE, 'log_%03d_%s.ulg' % (lid, datetime.datetime.utcfromtimestamp(t).strftime('%Y%m%d_%H%M%S') if t else 'x'))
            if os.path.exists(out):
                print('уже есть, не перезаписываю:', out); continue
            data = bytearray(size)
            have = [False] * ((size + 89) // 90)
            ofs = 0
            t0 = time.time()
            while not all(have) and time.time() - t0 < 600:
                miss = have.index(False) * 90
                cnt = min(size - miss, 90 * 512)
                L.send(119, struct.pack('<IIHBB', miss, cnt, lid, TSYS, TCOMP))
                idle = time.time()
                while time.time() - idle < 1.5:
                    m = L.read({120}, 0.5)
                    if not m:
                        continue
                    p = pad(m[1], 97)
                    o, i2, c = struct.unpack('<IHB', p[:7])
                    if i2 != lid:
                        continue
                    data[o:o + c] = p[7:7 + c]
                    have[o // 90] = True
                    idle = time.time()
                    if o + c >= miss + cnt:
                        break
            L.send(122, struct.pack('<BB', TSYS, TCOMP))
            if not all(have):
                print('НЕ ПОЛНОСТЬЮ: %s (%d из %d кусков)' % (out, sum(have), len(have)))
                out += '.partial'
            with open(out, 'xb') as f:
                f.write(bytes(data))
            print('скачан %s, %d байт, %.0f с' % (out, size, time.time() - t0))
        return 0
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main())
