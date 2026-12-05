#!/bin/bash
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) echo "STOP: hostname is $(hostname), this is not the third drone" >&2; exit 1;; esac; [ "$(hostname)" = "bumblebee-e6b1" ] || { echo "STOP: hostname is $(hostname), expected bumblebee-e6b1" >&2; exit 1; }
# hb4.sh (Claude, 30.11.2026, пакет drone_pkg_hb4_e6b1_20261130) - скрипт для Pi третьего дрона; ПК (run_hb4.ps1) подставляет имя дрона, режим и аргументы
# (#@@ARGS@@) и код консоли (#@@PY@@ = pi\hb_shell.py) и шлёт его по ssh в «bash -s». На Pi ФАЙЛОВ НЕ СОЗДАЁТ.
# Режим read / after - ТОЛЬКО ЧТЕНИЕ. install / rollback - МЕНЯЕТ ПОЛЁТНИК: одна строка в /fs/microsd/etc/extras.txt (SD полётника) и частота HEARTBEAT сразу.
# Связь с полётником - мост MAVROS для станции (tcp 127.0.0.1:5760): служба bumblebee должна РАБОТАТЬ, MAVROS - на связи с полётником.
# Ничего на Pi не меняет: ни файлов, ни служб, ни настроек. Пароль и sudo не нужны.
set -u
MODE=rollback
ARGS=(--link tcp:127.0.0.1:5760 --board PX4_FMU_V6C --dev /dev/ttyS5 --rate 4 --stamp 301011)
echo "HB4_HOST $(hostname)"
echo "HB4_MODE $MODE"
command -v python3 > /dev/null 2>&1 || { echo "RESULT refused: no python3 on the Pi"; echo "HB4_DONE $MODE 4"; exit 4; }
echo "HB4_SVC bumblebee $(systemctl is-active bumblebee 2>/dev/null)"
python3 - "$MODE" "${ARGS[@]}" <<'HB4PY'
#!/usr/bin/env python3
"""hb_shell.py (Claude, 30.11.2026, пакет drone_pkg_hb4_e6b1_20261130) - консоль PX4 (MAVLink SERIAL_CONTROL, устройство «shell») через мост
MAVROS для станции (на дроне tcp 127.0.0.1:5760, gcs_url tcp-l://0.0.0.0:5760). Только стандартная библиотека Python (pymavlink не нужен).
Зачем: PX4 1.16.1 не даёт менять частоту HEARTBEAT командой MAV_CMD_SET_MESSAGE_INTERVAL (mavlink_receiver.cpp: «if (msgId == MAVLINK_MSG_ID_HEARTBEAT)
return PX4_ERROR;»), а режим полётника MAVROS узнаёт только из HEARTBEAT (1 Гц): simple_offboard и drone.py видят перехват пилота с опозданием до 1 с.
Решение 30.11: PX4 сообщает режим 4 раза в секунду = строка запуска PX4 /fs/microsd/etc/extras.txt:
    mavlink stream -d <порт канала Pi> -s HEARTBEAT -r 4
Режимы (первый аргумент; команды консоли - ТОЛЬКО из этого файла, ничего другого не шлётся):
  read     ТОЛЬКО ЧТЕНИЕ: частота HEARTBEAT, взведён ли; ver all; mavlink status; ls /fs/microsd/etc; cat extras.txt
  after    ТОЛЬКО ЧТЕНИЕ: то же, без ver all (после установки / перезагрузки полётника)
  install  МЕНЯЕТ ПОЛЁТНИК: только если не взведён, плата и порт = ожидаемые (аргументы), extras.txt нет: пишет одну строку, читает её обратно,
           и сразу (без перезагрузки) ставит ту же частоту командой mavlink stream; потом меряет частоту
  rollback МЕНЯЕТ ПОЛЁТНИК: только если не взведён и extras.txt = ровно эта строка: переносит (mv, не удаляет) его в /fs/microsd/etc/x<ДДЧЧММ>.hb4,
           частота HEARTBEAT сразу обратно 1 Гц
Аргументы: MODE --link tcp:127.0.0.1:5760|udp:<свой порт>:<порт PX4> [--board PX4_FMU_V6C --dev /dev/ttyS5 --rate 4 --stamp ДДЧЧММ]
Вывод - строки для ПК (run_hb4.ps1): HB_RATE, HB_ARMED, HB_MODE, SH_BEGIN/SH|/SH_END, BOARD, PI_LINK_DEV, EXTRAS, STEP, RESULT; последняя - HB4_DONE <режим> <код>.
Коды: 0 сделано/прочитано; 3 уже так (install: строка уже стоит; rollback: откатывать нечего); 4 отказ до изменений; 6 изменение начато, итог не тот (СТОП)."""
import re
import socket
import struct
import sys
import time

CRC_EXTRA = {0: 50, 126: 220}
DEV_SHELL = 10
FLAG_REPLY, FLAG_RESPOND, FLAG_EXCLUSIVE = 1, 2, 4
EXTRAS = '/fs/microsd/etc/extras.txt'
ETC = '/fs/microsd/etc'
ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
PROMPT = re.compile(r'(nsh|pxh)> ?$')


def x25(data, crc=0xFFFF):
    for b in data:
        t = (b ^ (crc & 0xFF)) & 0xFF
        t = (t ^ (t << 4)) & 0xFF
        crc = ((crc >> 8) ^ (t << 8) ^ (t << 3) ^ (t >> 4)) & 0xFFFF
    return crc


class Link:
    def __init__(self, spec):
        kind, _, rest = spec.partition(':')
        if kind == 'tcp':
            host, port = rest.rsplit(':', 1)
            self.s = socket.create_connection((host, int(port)), timeout=5)
            self.peer = None
        elif kind == 'udp':
            lp, rp = rest.split(':')
            self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.s.bind(('127.0.0.1', int(lp)))
            self.peer = ('127.0.0.1', int(rp))
        else:
            raise SystemExit('bad --link ' + spec)
        self.s.settimeout(0.05)

    def send(self, b):
        if self.peer:
            self.s.sendto(b, self.peer)
        else:
            self.s.sendall(b)

    def recv(self):
        try:
            return self.s.recv(65536) if not self.peer else self.s.recvfrom(65536)[0]
        except (socket.timeout, BlockingIOError):
            return b''


class Mav:
    def __init__(self, link, sysid=245, compid=190):
        self.l, self.sysid, self.compid, self.seq = link, sysid, compid, 0
        self.buf = b''
        self.hb = []            # (monotonic, base_mode, custom_mode) of the autopilot (sys 1, comp 1)
        self.shell = b''
        self.last_hb_sent = 0.0

    def send(self, msgid, payload):
        hdr = struct.pack('<BBBBBBBHB', 0xFD, len(payload), 0, 0, self.seq & 0xFF, self.sysid, self.compid, msgid & 0xFFFF, msgid >> 16)
        crc = x25(hdr[1:] + payload)
        crc = x25(bytes([CRC_EXTRA[msgid]]), crc)
        self.l.send(hdr + payload + struct.pack('<H', crc))
        self.seq += 1

    def heartbeat(self):
        self.send(0, struct.pack('<IBBBBB', 0, 6, 8, 0, 0, 3))   # GCS, autopilot invalid
        self.last_hb_sent = time.monotonic()

    def serial(self, data=b'', flags=FLAG_RESPOND | FLAG_EXCLUSIVE):
        for i in range(0, max(1, len(data)), 70):
            chunk = data[i:i + 70]
            self.send(126, struct.pack('<IHBBB70sBB', 0, 0, DEV_SHELL, flags, len(chunk), chunk.ljust(70, b'\0'), 1, 1))

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while True:
            # v2 (review 30.11): NO HEARTBEAT is sent. The PX4 shell does not need one, and a GCS heartbeat from the Pi would make PX4
            # count a ground station and report it lost 10 s after this script ends (a failsafe if NAV_DLL_ACT were ever > 0).
            self.buf += self.l.recv()
            self._parse()
            if time.monotonic() >= end:
                return

    def _parse(self):
        b = self.buf
        while True:
            i = min([p for p in (b.find(b'\xfd'), b.find(b'\xfe')) if p >= 0], default=-1)
            if i < 0:
                b = b''
                break
            b = b[i:]
            if b[0] == 0xFD:
                if len(b) < 10:
                    break
                ln, inc = b[1], b[2]
                total = 12 + ln + (13 if inc & 1 else 0)
                if len(b) < total:
                    break
                msgid = b[7] | (b[8] << 8) | (b[9] << 16)
                sysid, comp, pl, hdr_end = b[5], b[6], b[10:10 + ln], 10
            else:
                if len(b) < 6:
                    break
                ln = b[1]
                total = 8 + ln
                if len(b) < total:
                    break
                msgid, sysid, comp, pl, hdr_end = b[5], b[3], b[4], b[6:6 + ln], 6
            if msgid in CRC_EXTRA:
                crc = x25(b[1:hdr_end + ln])
                crc = x25(bytes([CRC_EXTRA[msgid]]), crc)
                if struct.unpack('<H', b[hdr_end + ln:hdr_end + ln + 2])[0] != crc:
                    b = b[1:]
                    continue
                self._handle(msgid, sysid, comp, pl)
            b = b[total:]
        self.buf = b

    def _handle(self, msgid, sysid, comp, pl):
        if msgid == 0:
            pl = pl.ljust(9, b'\0')
            custom, typ, ap, base, st, ver = struct.unpack('<IBBBBB', pl[:9])
            if sysid == 1 and comp == 1 and typ != 6:
                self.hb.append((time.monotonic(), base, custom))
        elif msgid == 126:
            pl = pl.ljust(81, b'\0')
            baud, tmo, dev, flags, count = struct.unpack('<IHBBB', pl[:9])
            if dev == DEV_SHELL and (flags & FLAG_REPLY):
                self.shell += pl[9:9 + count]


def out(s):
    sys.stdout.write(s + '\n')
    sys.stdout.flush()


class Shell:
    def __init__(self, mav):
        self.m = mav
        self.n = 0

    def _collect(self, timeout, quiet=0.6):
        t0 = time.monotonic()
        last = t0
        seen = len(self.m.shell)
        while time.monotonic() - t0 < timeout:
            self.m.serial(b'')          # poll: PX4 answers SERIAL_CONTROL with what the shell printed
            self.m.pump(0.1)
            if len(self.m.shell) != seen:
                seen, last = len(self.m.shell), time.monotonic()
            txt = ANSI.sub('', self.m.shell.decode('utf-8', 'replace')).replace('\r', '')
            if PROMPT.search(txt) and time.monotonic() - last >= quiet:
                return txt, True
        return ANSI.sub('', self.m.shell.decode('utf-8', 'replace')).replace('\r', ''), False

    def start(self):
        self.m.shell = b''
        self.m.serial(b'\n')
        txt, ok = self._collect(4.0)
        return ok

    def run(self, cmd, timeout=10.0):
        self.n += 1
        self.m.shell = b''
        self.m.serial((cmd + '\n').encode())
        txt, ok = self._collect(timeout)
        lines = txt.split('\n')
        if lines and lines[0].strip() == cmd:
            lines = lines[1:]
        if lines and PROMPT.search(lines[-1].strip() + ' '):
            lines = lines[:-1]
        out('SH_BEGIN %d %s' % (self.n, cmd))
        for l in lines:
            out('SH| ' + l)
        out('SH_END %d %s' % (self.n, 'ok' if ok else 'timeout'))
        return '\n'.join(lines), ok


def hb_rate(m, seconds):
    m.hb = []
    m.pump(seconds)
    h = m.hb
    rate = (len(h) - 1) / (h[-1][0] - h[0][0]) if len(h) >= 2 and h[-1][0] > h[0][0] else 0.0
    armed = None if not h else int(bool(h[-1][1] & 128))
    mode = None if not h else '%d.%d' % ((h[-1][2] >> 16) & 0xFF, (h[-1][2] >> 24) & 0xFF)
    out('HB_RATE %.2f n=%d window=%.1f' % (rate, len(h), seconds))
    out('HB_ARMED %s' % ('unknown' if armed is None else armed))
    out('HB_MODE %s' % (mode or 'unknown'))
    return rate, armed


def board(ver_txt):
    m = re.search(r'HW arch:\s*(\S+)', ver_txt)
    b = m.group(1) if m else 'unknown'
    out('BOARD %s' % b)
    return b


def pi_link_dev(status_txt):
    """the serial instance in Onboard mode at 921600 (the Pi link); 'none' or 'many' otherwise"""
    devs = []
    for blk in re.split(r'(?m)^\s*instance #', status_txt)[1:]:
        m = re.search(r'transport protocol:\s*serial \((/dev/\S+) @(\d+)\)', blk)
        if m and re.search(r'(?mi)^\s*mode:\s*Onboard', blk) and m.group(2) == '921600':
            devs.append(m.group(1))
    d = devs[0] if len(devs) == 1 else ('none' if not devs else 'many')
    out('PI_LINK_DEV %s' % d)
    return d


NSH_ERR = re.compile(r'(?i)(failed|no such|not found|error)')


def extras_state(sh, line):
    ls, ok1 = sh.run('ls ' + ETC)
    if NSH_ERR.search(ls):
        out('EXTRAS noetc')          # no /fs/microsd/etc (PX4 does not create it): 81 creates the folder
        return 'noetc', ok1, ''
    present = bool(re.search(r'(?mi)^\s*extras\.txt\s*$', ls))
    if not present:
        # v2 (review 30.11): "absent" needs two answers - ls does not list it AND cat says it cannot open it
        cat, ok2 = sh.run('cat ' + EXTRAS)
        if not (ok2 and NSH_ERR.search(cat)):
            out('EXTRAS unclear ls says absent, cat says: %s' % cat.replace('\n', ' | ')[:120])
            return 'unclear', ok1 and ok2, cat
        out('EXTRAS absent')
        return 'absent', ok1 and ok2, ''
    cat, ok2 = sh.run('cat ' + EXTRAS)
    body = '\n'.join(l.rstrip() for l in cat.split('\n') if l.strip() != '')
    st = 'ours' if line and body == line else 'other'
    out('EXTRAS %s %s' % (st, body.replace('\n', ' | ')[:200]))
    return st, ok1 and ok2, body


def arg(a, k, default=None):
    return a[a.index(k) + 1] if k in a else default


def main():
    a = sys.argv[1:]
    mode = a[0] if a else ''
    if mode not in ('read', 'after', 'install', 'rollback'):
        raise SystemExit('mode read|after|install|rollback')
    link = arg(a, '--link', 'tcp:127.0.0.1:5760')
    want_board, dev, rate, stamp = arg(a, '--board'), arg(a, '--dev'), arg(a, '--rate'), arg(a, '--stamp')
    line = None
    good_dr = bool(dev and re.fullmatch(r'/dev/ttyS[0-9]', dev) and rate and re.fullmatch(r'[1-9]', rate))
    if mode in ('install', 'rollback', 'after') and not good_dr:
        out('RESULT refused: bad --dev or --rate')
        out('HB4_DONE %s 4' % mode)
        return 4
    if good_dr:
        line = 'mavlink stream -d %s -s HEARTBEAT -r %s' % (dev, rate)   # v2: read knows the line too (80 can say "already")
    if mode in ('install', 'rollback') and not (want_board and re.fullmatch(r'PX4_FMU_[A-Z0-9_]{2,12}', want_board) and stamp and re.fullmatch(r'[0-9]{6}', stamp)):
        out('RESULT refused: bad --board or --stamp')
        out('HB4_DONE %s 4' % mode)
        return 4
    try:
        m = Mav(Link(link))
    except OSError as e:
        out('RESULT refused: no connection to %s (%s)' % (link, e))
        out('HB4_DONE %s 4' % mode)
        return 4
    rate0, armed = hb_rate(m, 6.0)
    sh = Shell(m)
    if not sh.start():
        out('RESULT refused: the PX4 shell does not answer')
        out('HB4_DONE %s 4' % mode)
        return 4
    if mode == 'read':
        v, _ = sh.run('ver all')
        board(v)
        s, _ = sh.run('mavlink status')
        pi_link_dev(s)
        extras_state(sh, line)
        out('RESULT read')
        out('HB4_DONE read 0')
        return 0
    if mode == 'after':
        s, _ = sh.run('mavlink status')
        d = pi_link_dev(s)
        st, _, _ = extras_state(sh, line)
        out('RESULT after extras=%s dev=%s rate=%.2f' % (st, d, rate0))
        out('HB4_DONE after 0')
        return 0
    # ---- install / rollback: changes the flight controller ----
    if armed is None or armed:
        out('RESULT refused: the drone is armed or its state is unknown')
        out('HB4_DONE %s 4' % mode)
        return 4
    v, okv = sh.run('ver all')
    b = board(v)
    s, oks = sh.run('mavlink status')
    d = pi_link_dev(s)
    if not (okv and oks) or b != want_board or d != dev:
        out('RESULT refused: board %s (want %s), Pi link %s (want %s)' % (b, want_board, d, dev))
        out('HB4_DONE %s 4' % mode)
        return 4
    st, okx, body = extras_state(sh, line)
    if not okx:
        out('RESULT refused: ls/cat did not finish')
        out('HB4_DONE %s 4' % mode)
        return 4
    if mode == 'install':
        if st == 'ours':
            out('RESULT already: extras.txt is exactly the line')
            out('HB4_DONE install 3')
            return 3
        if st in ('other', 'unclear'):
            out('RESULT refused: %s - the owner decides' % ('extras.txt exists with other content' if st == 'other' else 'ls and cat disagree about extras.txt'))
            out('HB4_DONE install 4')
            return 4
        if st == 'noetc':
            out('STEP create folder ' + ETC)
            sh.run('mkdir ' + ETC)
            st, okx, body = extras_state(sh, line)
            if st != 'absent':
                out('RESULT refused: could not create %s (now %s) - nothing else done' % (ETC, st))
                out('HB4_DONE install 4')
                return 4
        _, armed2 = hb_rate(m, 1.5)          # v2: not armed - again, right before the write
        if armed2 is None or armed2:
            out('RESULT refused: armed or state unknown right before writing')
            out('HB4_DONE install 4')
            return 4
        pwd, _ = sh.run('cd ' + ETC)
        pwd, okp = sh.run('pwd')
        if not okp or pwd.strip() != ETC:
            out('RESULT refused: cd %s did not work (pwd: %s)' % (ETC, pwd.strip()[:60]))
            out('HB4_DONE install 4')
            return 4
        out('STEP write extras.txt')
        sh.run('echo %s > extras.txt' % line)   # v2: relative name - the command fits one SERIAL_CONTROL message (70 bytes)
        st2, ok2, body2 = extras_state(sh, line)
        if st2 != 'ours':
            out('RESULT partial: extras.txt after writing is %s (%s)' % (st2, body2[:120]))
            out('HB4_DONE install 6')
            return 6
        out('STEP apply now')
        sh.run(line)
        r1, _ = hb_rate(m, 6.0)
        good = abs(r1 - float(rate)) <= 0.6
        out('RESULT %s: extras.txt written, HEARTBEAT now %.2f Hz (want %s)' % ('installed' if good else 'partial', r1, rate))
        out('HB4_DONE install %d' % (0 if good else 6))
        return 0 if good else 6
    # rollback
    if st in ('absent', 'noetc'):
        out('RESULT already: no extras.txt - nothing to roll back')
        out('HB4_DONE rollback 3')
        return 3
    if st != 'ours':
        out('RESULT refused: extras.txt is not exactly the line - not this package, the owner decides')
        out('HB4_DONE rollback 4')
        return 4
    aside = '%s/x%s.hb4' % (ETC, stamp)
    ls, _ = sh.run('ls ' + ETC)
    if re.search(r'(?mi)^\s*x%s\.hb4\s*$' % stamp, ls):
        out('RESULT refused: %s already exists' % aside)
        out('HB4_DONE rollback 4')
        return 4
    _, armed2 = hb_rate(m, 1.5)
    if armed2 is None or armed2:
        out('RESULT refused: armed or state unknown right before moving')
        out('HB4_DONE rollback 4')
        return 4
    sh.run('cd ' + ETC)
    pwd, okp = sh.run('pwd')
    if not okp or pwd.strip() != ETC:
        out('RESULT refused: cd %s did not work (pwd: %s)' % (ETC, pwd.strip()[:60]))
        out('HB4_DONE rollback 4')
        return 4
    out('STEP move extras.txt aside to ' + aside)
    sh.run('mv extras.txt x%s.hb4' % stamp)
    st2, _, _ = extras_state(sh, line)
    ls2, _ = sh.run('ls ' + ETC)
    moved = st2 == 'absent' and bool(re.search(r'(?mi)^\s*x%s\.hb4\s*$' % stamp, ls2))
    if not moved:
        out('RESULT partial: after mv extras=%s, aside present=%s' % (st2, moved))
        out('HB4_DONE rollback 6')
        return 6
    out('STEP HEARTBEAT back to 1 Hz now')
    sh.run('mavlink stream -d %s -s HEARTBEAT -r 1' % dev)
    r1, _ = hb_rate(m, 6.0)
    good = abs(r1 - 1.0) <= 0.3
    out('RESULT %s: extras.txt moved to %s, HEARTBEAT now %.2f Hz' % ('rolled_back' if good else 'partial', aside, r1))
    out('HB4_DONE rollback %d' % (0 if good else 6))
    return 0 if good else 6


if __name__ == '__main__':
    sys.exit(main())
HB4PY
rc=$?
echo "HB4_EXIT $rc"
exit $rc
