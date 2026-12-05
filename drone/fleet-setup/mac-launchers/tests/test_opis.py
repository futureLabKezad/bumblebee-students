# -*- coding: utf-8 -*-
"""test_opis.py (Claude, 04.12.2026; по независимой проверке review_pg1f_step_20261204, Ц-С2): тесты шага diag_opis (96, опись карты Pi).
К дрону НЕ подключается: ни ssh, ни сети (настоящий ssh/scp/ping в тесте - сразу падение). Окна .command не запускает (только читает и zsh -n).
run_opis.py зовётся с --generate-only или --from-raw; один тест (Ц-М7, отказ) зовёт main() без флагов, но связь в нём заменена подставной
функцией в самом тесте - ssh не запускается. Сама папка не меняется: песочница - копия во временной папке.
Запуск:  /usr/bin/python3 -I -B tests/test_opis.py      (из корня папки пускачей)

Главное: СОБРАННЫЙ скрипт (run_opis.py --generate-only) выполняется в /bin/bash Мака, подаётся на ввод «bash -s» (как по ssh), на ПОДСТАВНОМ корне
(BB_TEST_ROOT - папка с /etc, /var, /opt, /boot, /root; HOME - папка в ней). В СОДЕРЖИМОЕ файлов положено слово-метка SECRETMARK (закрытый ключ,
пароль Wi-Fi, хеш пароля, токен, история команд, crontab): в выводе его быть не должно. В ИМЕНА положено NAMEMARK: имена печатаются (так задумано),
но в окно Мака не попадают.

Что проверяется:
  A - сборка: строка имени, обёртка main, нет здесь-документов и записи в файлы; отказ, если pi/opis.sh не совпал с SHA256SUMS.txt;
  B - подставной корень: меток содержимого в выводе нет; в корне ничего не создано, не изменено, не удалено (имена, размеры, время, права до и после);
      ввод «bash -s» не съеден; чужое имя дрона - отказ;
  C - «нет» / «не прочитано» / «обрезано»: nmcli нет или завис, папка без доступа, папки нет, записей больше предела, du завис / не ответил /
      ответил частично, общий предел времени;
  D - имена с управляющими знаками и переводом строки (на Pi и на Маке);
  E - разбор на Маке: итог, странный ввод, отказ с кодом ssh и хвостом stderr;
  F - окно 96 (только текст).

ЧТО НА МАКЕ НЕ ПРОВЕРЕНО (на Маке нет ни bash 5, ни GNU coreutils):
  * скрипт идёт в bash 3.2 Мака, а на Pi bash 5.2 - одинаковость поведения ([[:cntrl:]] в LC_ALL=C, ${1+"$@"}, local) не доказана опытом;
  * timeout, nmcli, ionice на Маке нет вовсе - стоят подставные (bin/): настоящие коды выхода GNU timeout (124, 137) и вывод nmcli не проверены;
  * du и df: в большинстве тестов - подставные обёртки над du Мака (BSD), в одном тесте - настоящие du и df Мака; GNU du (-x -m -d 3, округление)
    и вид вывода GNU df -Pm не проверены; hostname и crontab - подставные (настоящий crontab -l прочёл бы crontab владельца Мака);
  * awk на Pi - mawk, на Маке - awk BSD; tr, sort, grep, ls, wc - BSD вместо GNU;
  * права доступа настоящего Pi (0750 у /etc/sudoers.d и т.п.) изображены chmod 000 в подставном корне; sudo нет нигде;
  * время работы на настоящей карте; LC_ALL=C.UTF-8 для nmcli.
"""
import glob
import hashlib
import importlib
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.dont_write_bytecode = True
TESTS = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(TESTS)
STEP = os.path.join(SRC, 'diag_opis')
SB = tempfile.mkdtemp(prefix='opis sb ')     # с пробелом в пути, как у папки проекта
ROOT = os.path.join(SB, 'pkg')
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns('tests', 'out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens', '_aside*'))
RSTEP = os.path.join(ROOT, 'diag_opis')
sys.path.insert(0, os.path.join(ROOT, 'lib'))
sys.path.insert(0, RSTEP)
bb = importlib.import_module('bb_mac')
ro = importlib.import_module('run_opis')

# ---- замок: никакой связи в этом тесте ----
REAL_POPEN, REAL_RUN = subprocess.Popen, subprocess.run


def _guard(a):
    first = a[0] if isinstance(a, (list, tuple)) and a else a
    if os.path.basename(str(first)).split(' ')[0] in ('ssh', 'scp', 'sftp', 'ssh-keyscan', 'ping', 'nc', 'curl'):
        raise AssertionError('связь в тесте без сети: ' + str(first))


subprocess.Popen = lambda a, *x, **k: (_guard(a), REAL_POPEN(a, *x, **k))[1]
subprocess.run = lambda a, *x, **k: (_guard(a), REAL_RUN(a, *x, **k))[1]


def _no_link(*a, **k):
    raise AssertionError('дошло до связи с дроном')


bb.ssh_ready = bb.test_drone = bb.run_ssh = bb.run_pi_script = bb.ensure_known_host = _no_link
bb.SSH = '/usr/bin/false'
N = [0]
SECRET = 'SECRETMARK'      # только в СОДЕРЖИМОМ файлов подставного корня
NAME = 'NAMEMARK'          # только в ИМЕНАХ
C1 = chr(0x9b)             # знак C1 (в UTF-8 - два байта: Pi его не видит, убирает Мак)
BIDI = chr(0x202e)         # знак разворота текста
HOST_LINE = bb.HOST_LINE_KIT.replace('__BB_TARGET_HOST__', 'bumblebee-e6b1')


def rd(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def fresh(prefix):
    N[0] += 1
    d = os.path.join(SB, '%s_%03d' % (prefix, N[0]))
    os.makedirs(d)
    return d


def call(argv, link_is_fake=False):
    """run_opis.main() в песочнице; ответ (код, журнал, папка out, вывод в окно)."""
    assert '--generate-only' in argv or '--from-raw' in argv or link_is_fake, 'тест зовёт run_opis только с --generate-only или --from-raw'
    out = fresh('out')
    os.environ['BB_KIT_OUT'] = out
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            code = ro.main(argv)
    except SystemExit as e:
        code = e.code
    finally:
        del os.environ['BB_KIT_OUT']
    logs = sorted(glob.glob(os.path.join(out, '*.log')))
    return code, (rd(logs[-1]) if logs else ''), out, buf.getvalue()


def generated():
    code, log, out, said = call(['--generate-only'])
    assert code == 0, said
    g = glob.glob(os.path.join(out, '*.generated.sh'))
    assert len(g) == 1
    with open(g[0], 'rb') as f:
        return f.read()


GEN = generated()


def mac(raw):
    """Сторона Мака на готовом ответе Pi (--from-raw): (код, журнал, вывод в окно)."""
    d = fresh('raw')
    p = os.path.join(d, 'raw.txt')
    with open(p, 'wb') as f:
        f.write(raw if isinstance(raw, bytes) else raw.encode('utf-8'))
    code, log, out, said = call(['--from-raw', p])
    return code, log, said


# ---------------- подставные команды (то, чего на Маке нет, или что должно быть предсказуемым) ----------------
SH_HEAD = ('#!/bin/sh\nif [ /dev/stdin -ef /dev/null ]; then s=null; else s=OTHER; fi\nprintf \'%s\\n\' "NAME $* stdin=$s" >> "$FAKE_LOG"\n'
           'if [ -n "${FAKE_EAT:-}" ]; then /bin/cat > /dev/null; fi\n')
FAKES = {
    'hostname': 'printf \'%s\\n\' "${FAKE_HOST:-bumblebee-e6b1}"\n',
    'nice': '[ "$1" = "-n" ] && [ "$2" = "19" ] || exit 2\nshift 2\nexec "$@"\n',
    'ionice': '[ "$1" = "-c3" ] || exit 2\nshift 1\nexec "$@"\n',
    'df': ('case "${FAKE_DF:-}" in fail) exit 1;; slow) exec /bin/sleep 30;; esac\n[ "$1" = "-Pm" ] || exit 2\n'
           'printf \'%s\\n\' "Filesystem     1048576-blocks  Used Available Capacity Mounted on" "/dev/mmcblk0p2         119445 10693    108752       9% /"\n'),
    'nmcli': ('case "${FAKE_NMCLI:-}" in slow) exec /bin/sleep 30;; fail) exit 8;; empty) exit 0;;\n'
              '  many) i=0; while [ $i -lt 230 ]; do echo "net_$i:802-11-wireless"; i=$((i+1)); done; exit 0;; esac\n'
              '[ "$*" = "-t -f NAME,TYPE connection show" ] || { echo "nmcli: unexpected arguments" >&2; exit 2; }\n'
              'printf \'%s\\n\' "HomeNet_NAMEMARK:802-11-wireless" "bumblebee-e6b1:802-11-wireless" "Wired connection 1:802-3-ethernet" "odd\\\\:name:802-11-wireless"\n'
              'printf \'esc\\033[31m\\tname:802-11-wireless\\n\'\n'),
    'crontab': ('[ "$*" = "-l" ] || exit 2\n'
                'case "${FAKE_CRONTAB:-}" in none) echo "no crontab for lb" >&2; exit 1;; fail) echo "crontab: cannot open" >&2; exit 1;; slow) exec /bin/sleep 30;; esac\n'
                'printf \'%s\\n\' "# comment SECRETMARK_CRONCOMMENT" "" "* * * * * curl -H Authorization:SECRETMARK_CRONTAB http://x" "@reboot /home/lb/x.sh SECRETMARK_CRON2"\n'),
    'du': ('for a in "$@"; do last="$a"; done\nbase="${last##*/}"\n'
           'if [ "$1" = "-sm" ]; then\n'
           '  if [ -n "${FAKE_DU_SLOW:-}" ] && [ "$base" = "$FAKE_DU_SLOW" ]; then exec /bin/sleep 30; fi\n'
           '  if [ -n "${FAKE_DU_FAIL:-}" ] && [ "$base" = "$FAKE_DU_FAIL" ]; then exit 2; fi\n'
           '  if [ -n "${FAKE_DU_PARTIAL:-}" ] && [ "$base" = "$FAKE_DU_PARTIAL" ]; then /usr/bin/du "$@" 2> /dev/null; exit 1; fi\n'
           'else\n'
           '  [ "$1 $2 $3 $4 $5" = "-x -m -d 3 --" ] || exit 2\n'
           '  if [ "${FAKE_DU_BIG:-}" = slow ]; then exec /bin/sleep 30; fi\n'
           '  if [ "${FAKE_DU_BIG:-}" = fail ]; then exit 2; fi\n'
           'fi\nexec /usr/bin/du "$@"\n'),
}
# timeout: на Маке его нет. Подставной (perl): код 124 по времени, 127 если команды нет; время умножается на FAKE_TIMEOUT_SCALE
TIMEOUT_PL = r'''#!/usr/bin/perl
use strict; use warnings; use Time::HiRes qw(sleep time);
my $t = shift @ARGV;
my @n = stat('/dev/null'); my @s = stat(STDIN);
if (open(my $L, '>>', $ENV{FAKE_LOG})) { print $L "timeout $t @ARGV stdin=" . ((@s && $s[0] == $n[0] && $s[1] == $n[1]) ? 'null' : 'OTHER') . "\n"; close($L); }
$t *= ($ENV{FAKE_TIMEOUT_SCALE} || 1);
my $pid = fork();
if ($pid == 0) { exec { $ARGV[0] } @ARGV; exit 127; }
my $end = time + $t;
while (1) {
  my $r = waitpid($pid, 1);
  if ($r == $pid) { exit(($? & 127) ? 128 + ($? & 127) : ($? >> 8)); }
  if (time >= $end) { kill 'TERM', $pid; waitpid($pid, 0); exit 124; }
  sleep 0.01;
}
'''


def put(p, text='x\n', mode=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f:
        f.write(text if isinstance(text, bytes) else text.encode('utf-8'))
    if mode is not None:
        os.chmod(p, mode)


ODD = ['name with spaces.txt', 'tab\there.txt', 'new\nline OP_DONE.txt', 'x\nOP_DONE', 'esc\x1b[31mred\x07.txt', 'кириллица.txt', '-rf', 'OP_DONE',
       'a' * 230 + '.log', 'c1' + C1 + '[2Jclear.txt', 'bidi' + BIDI + 'txt.exe', '*', '$(touch pwned1)', '`touch pwned2`', '; touch pwned3', 'cr\rhere']


class Env:
    """Подставной корень: T/root (корень), T/root/home/lb (HOME), T/bin (подставные команды), T/watch (TMPDIR и текущая папка), T/fake.log."""

    def __init__(self, many=False, skip_fakes=()):
        self.t = fresh('pi')
        self.r = os.path.join(self.t, 'root')
        self.h = os.path.join(self.r, 'home', 'lb')
        self.bin = os.path.join(self.t, 'bin')
        self.watch = os.path.join(self.t, 'watch')
        self.log = os.path.join(self.t, 'fake.log')
        os.makedirs(self.bin)
        os.makedirs(self.watch)
        for name, body in FAKES.items():
            if name not in skip_fakes:
                put(os.path.join(self.bin, name), SH_HEAD.replace('NAME', name) + body, 0o755)
        if 'timeout' not in skip_fakes:
            put(os.path.join(self.bin, 'timeout'), TIMEOUT_PL, 0o755)
        R, H = self.r, self.h
        put(R + '/etc/bumblebee_version', '1.0.2-rc3 e6b1\n' + SECRET + '_VERSION_LINE2\n')
        put(R + '/etc/hostname', 'bumblebee-e6b1\n' + SECRET + '_HOSTNAME_LINE2\n')
        put(R + '/etc/passwd', 'root:x:0:0:root:/root:/bin/bash\nlb:x:1000:1000:' + SECRET + '_GECOS Real Name,,,:/home/lb:/bin/bash\n'
            'student:x:1001:1001::/home/student:/bin/sh\nnobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin\n')
        put(R + '/etc/shadow', 'lb:$6$' + SECRET + '_HASH:19000:0:99999:7:::\n')          # читается (в тесте), но скрипт его не открывает
        put(R + '/root/' + NAME + '_ROOTFILE', SECRET + '_ROOT\n')
        put(R + '/root/.bash_history', SECRET + '_ROOTHISTORY\n')
        for u in ('bumblebee.service', 'wifi-manager.service', 'bb-mission.service', 'x.timer', 'readme.txt'):
            put(R + '/etc/systemd/system/' + u, 'Environment=TOKEN=' + SECRET + '_UNIT\n')
        put(R + '/etc/systemd/system/ssh.service.d/10-bumblebee-hostkeys.conf', SECRET + '_DROPIN\n')
        os.symlink('/dev/null', R + '/etc/systemd/system/masked.service')
        put(R + '/etc/sudoers.d/010_lb-nopasswd', 'lb ALL=(ALL) NOPASSWD: ALL # ' + SECRET + '_SUDO\n')
        put(R + '/etc/polkit-1/rules.d/50-nm.rules', SECRET + '_POLKIT\n')
        put(R + '/etc/netplan/50-cloud-init.yaml', 'wifis:\n  wlan0:\n    access-points:\n      "HomeNet": {password: "' + SECRET + '_WIFI_PSK"}\n', 0o600)
        put(R + '/etc/NetworkManager/system-connections/HomeNet_' + NAME + '.nmconnection', '[wifi-security]\npsk=' + SECRET + '_NM_PSK\n', 0o600)
        put(R + '/etc/cron.d/e2scrub_all', '* * * * * root ' + SECRET + '_CROND\n')
        put(R + '/etc/ssh/ssh_host_ed25519_key', '-----BEGIN OPENSSH PRIVATE KEY-----\n' + SECRET + '_HOSTKEY\n', 0o600)
        for k in ('rsa', 'ecdsa', 'ed25519'):
            put(R + '/etc/ssh/ssh_host_%s_key.pub' % k, 'ssh-%s %s_HOSTPUB\n' % (k, SECRET))
        put(R + '/etc/ssh/sshd_config', 'PasswordAuthentication no # ' + SECRET + '\n')
        put(R + '/etc/machine-id', SECRET + 'abcdef0123456789abcdef\n')                  # 33 байта, как настоящий
        put(R + '/etc/bumblebee/ros.env', 'ROS_DOMAIN_ID=6\nTOKEN=' + SECRET + '_ROSENV\n')
        put(R + '/etc/bumblebee/other.conf', SECRET + '\n')
        put(R + '/boot/firmware/config.txt', 'dtparam=' + SECRET + '\n')
        put(R + '/boot/firmware/cmdline.txt', 'console=serial0 ' + SECRET + '\n')
        put(R + '/boot/firmware/network-config', 'wifis: {wlan0: {access-points: {"Home": {password: "' + SECRET + '_BOOT_PSK"}}}}\n')
        put(R + '/boot/firmware/user-data', 'chpasswd: {list: "lb:' + SECRET + '_BOOT_PASSWORD"}\n')
        put(R + '/boot/firmware/overlays/x.dtbo', b'\0' * 100)
        put(R + '/var/lib/cloud/instances/i-abc/user-data.txt', SECRET + '_CLOUD\n')
        put(R + '/var/lib/cloud/instances/i-abc/sem/config_x', '')
        put(R + '/var/lib/cloud/data/status.json', SECRET + '\n')
        os.symlink('instances/i-abc', R + '/var/lib/cloud/instance')
        put(R + '/var/lib/bb_mission/maps/field1.json', '{"' + SECRET + '_MAP": 1}\n')
        put(R + '/var/lib/bb_mission/runs/20261204_1012_student_' + NAME + '/journal.jsonl', SECRET + '_RUN\n')
        put(R + '/var/lib/bb_mission/runs/20261204_1012_student_' + NAME + '/deep/deeper_' + NAME + '.txt', SECRET + '\n')     # 4-й уровень: не печатается
        put(R + '/var/backups/shadow.bak', SECRET + '_SHADOWBAK\n')
        put(R + '/var/log/syslog', SECRET + '_LOG\n' * 10)
        put(R + '/var/log/journal/abc/system.journal', b'\0' * 1500000)
        put(R + '/var/cache/apt/pkgcache.bin', b'\0' * 100)
        put(R + '/usr/local/bin/tool', '#!/bin/sh\n# ' + SECRET + '\n')
        put(R + '/opt/bb_mission/x.py', '# ' + SECRET + '_OPT\n')
        put(R + '/opt/ros/jazzy/setup.bash', '# ' + SECRET + '\n')
        put(H + '/.ssh/id_ed25519', '-----BEGIN OPENSSH PRIVATE KEY-----\n' + SECRET + '_PRIVKEY\n-----END OPENSSH PRIVATE KEY-----\n', 0o600)
        put(H + '/.ssh/authorized_keys', 'ssh-ed25519 AAAA' + SECRET + '_PUB a@b\nssh-ed25519 AAAA' + SECRET + '_PUB2 c@d\n')
        put(H + '/.ssh/authorized_keys.bak_mac_' + NAME, 'ssh-ed25519 AAAA' + SECRET + '_PUB a@b\n')
        put(H + '/.ssh/.hidden', SECRET + '\n')
        put(H + '/.ssh/unreadable', SECRET + '\n', 0o000)
        os.mkfifo(H + '/.ssh/fifo')                                                # читать его нельзя: чтение повисло бы
        os.symlink(R + '/etc/shadow', H + '/.ssh/link_to_shadow')                  # по ссылке не ходим
        put(H + '/.bash_history', ('export TOKEN=' + SECRET + '_HISTORY\n') * 50)
        put(H + '/.netrc', 'machine x login y password ' + SECRET + '_NETRC\n', 0o600)
        put(H + '/.git-credentials', 'https://user:' + SECRET + '_GIT@github.com\n')
        put(H + '/.config/gh/hosts.yml', 'oauth_token: ' + SECRET + '_TOKEN\n')
        put(H + '/.gnupg/private-keys-v1.d/' + NAME + '_gpg.key', SECRET + '\n')
        put(H + '/.bumblebee/fcu_url', 'serial:///dev/ttyAMA0 ' + SECRET + '\n')
        put(H + '/drone_name', 'bumblebee-e6b1\n')
        put(H + '/ros2_ws/src/bumblebee/x.py', SECRET + '\n')
        put(H + '/ros2_ws/build/a/b/c/d.o', b'\0' * 3000000)
        put(H + '/ros2_ws/install/setup.bash', '# ' + SECRET + '\n')
        put(H + '/bench_ws/r2j/install/x', b'\0' * 1200000)
        put(H + '/bench_ws/mavros/src/y', 'y\n')
        put(H + '/bb_backup/pg1_guard_20261204_102140/old/x', SECRET + '\n')
        put(H + '/bb_backup/floor_hold_20261127_093839/MANIFEST.tsv', SECRET + '\n')
        put(H + '/wifi_pass_' + NAME + '.txt', b'\0' * 6000000)                     # самый большой ФАЙЛ домашней папки: в окно Мака попасть не должен
        for n in ODD:
            put(os.path.join(H, n), SECRET + '\n')
        os.mkfifo(H + '/fifo_in_home')
        os.symlink(R + '/etc/shadow', H + '/link_to_shadow')
        os.symlink(H + '/nowhere', H + '/dangling')
        if many:
            for i in range(130):
                put(H + '/many_%03d.txt' % i, SECRET + '\n')
            put(R + '/opt/.hidden_' + NAME, SECRET + '\n')
            for i in range(230):
                os.makedirs(R + '/opt/pkg_%03d' % i)
            for i in range(450):
                put(R + '/var/lib/bb_mission/runs/big/f_%03d.jsonl' % i, '')
            for i in range(60):
                put(R + '/usr/local/share/d_%02d/f' % i, 'x\n')

    def env(self, **extra):
        e = {'HOME': self.h, 'PATH': self.bin + ':/usr/bin:/bin', 'LC_ALL': 'en_US.UTF-8', 'BB_TEST_ROOT': self.r, 'TMPDIR': self.watch,
             'FAKE_LOG': self.log, 'FAKE_TIMEOUT_SCALE': '0.03'}
        e.update(extra)
        return e

    def run(self, script=None, **extra):
        """Скрипт подаётся на ввод «bash -s» трубой, как по ssh. Ответ (код, stdout, stderr) - байты."""
        p = subprocess.Popen(['/bin/bash', '-s'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env(**extra), cwd=self.watch)
        o, e = p.communicate(GEN if script is None else script, timeout=300)
        return p.returncode, o, e

    def snapshot(self):
        snap = {}

        def rec(d):
            with os.scandir(d) as it:
                for e in it:
                    s = e.stat(follow_symlinks=False)
                    k = 'l' if e.is_symlink() else 'd' if e.is_dir(follow_symlinks=False) else 'f' if e.is_file(follow_symlinks=False) else 'o'
                    snap[os.path.relpath(e.path, self.r)] = (k, s.st_size if k in 'fl' else None, s.st_mtime_ns, stat.S_IMODE(s.st_mode),
                                                              os.readlink(e.path) if k == 'l' else None)
                    if k == 'd':
                        rec(e.path)
        rec(self.r)
        s = os.stat(self.r)
        snap['.'] = ('d', None, s.st_mtime_ns, stat.S_IMODE(s.st_mode), None)
        return snap

    def fake_log(self):
        return rd(self.log) if os.path.exists(self.log) else ''


def text(b):
    return b.decode('utf-8', 'replace')


def lines(b):
    return text(b).split('\n')


def status(o, sec):
    return re.findall(r'(?m)^OP_STATUS %s (\S+)$' % re.escape(sec), text(o))


def count(o, sec):
    return re.findall(r'(?m)^OP_COUNT %s total=(\S+) shown=(\S+)$' % re.escape(sec), text(o))


def window_line(said, start):
    got = [l for l in said.split('\n') if l.strip().startswith(start)]
    assert len(got) == 1, (start, got, said)
    return got[0]


class A_Build(unittest.TestCase):

    def test_generated_script_shape(self):
        g = GEN.decode('utf-8')
        src = rd(os.path.join(RSTEP, 'pi', 'opis.sh'))
        self.assertEqual(g, src.replace('__BB_TARGET_HOST__', 'bumblebee-e6b1'))
        ls = g.split('\n')
        self.assertEqual(ls.count(HOST_LINE), 1)                                   # строка проверки имени - та же, что была (bb.HOST_LINE_KIT)
        self.assertEqual(src.split('\n').count(bb.HOST_LINE_KIT), 1)
        self.assertEqual(src.count('__BB_TARGET_HOST__'), 2)
        self.assertNotIn('__BB_TARGET_HOST__', g)
        code = [l for l in ls if l.strip() and not l.lstrip().startswith('#')]
        self.assertEqual(code[:4], ['main() {', 'set -u', 'exec < /dev/null', HOST_LINE])   # Ц-М2: обёртка, ввод закрыт ДО всего остального
        self.assertEqual(code[-3:], ['echo "OP_DONE"', '}', 'main "$@"'])
        self.assertEqual(ls[-2:], ['main "$@"', ''])
        self.assertEqual(REAL_RUN(['/bin/bash', '-n'], input=GEN).returncode, 0)
        body = '\n'.join(code)
        self.assertNotIn('<<', body)                                               # здесь-документов нет: bash не создаёт временных файлов
        self.assertNotRegex(body, r'\b(sudo|ros2|rm|rmdir|mv|cp|mkdir|mktemp|touch|tee|chmod|chown|ln|dd|truncate|systemctl|scp|curl)\b')
        self.assertNotRegex(body, r'(^|[;|&(]\s*|\s)wget\s')
        self.assertNotRegex(body, r'(^|[;|&(]\s*|\s)(cat|head|tail|sed|less|more|strings|base64|xxd|od|hexdump)\s')   # печатать содержимое нечем
        rest = body                                                                # знак > - только «в /dev/null», «в stderr» и сравнения внутри awk
        for ok in ('2> /dev/null', '> /dev/null', '2>&1', '>&2', 'length($0) > 0', 'if (n > cap + 0)', '$3 >= 1000', 'if (i > 1)'):
            rest = rest.replace(ok, '')
        self.assertNotIn('>', rest)
        self.assertEqual(re.findall(r'(?m)^.*BB_TEST_LIMIT_S.*$', body), ['  case "${BB_TEST_LIMIT_S:-}" in \'\'|*[!0-9]*) ;; *) LIMIT=$BB_TEST_LIMIT_S;; esac'])
        i = code.index('if [ -n "$R" ]; then')                                     # тестовый предел действует только вместе с BB_TEST_ROOT, и это видно в выводе
        self.assertEqual(code[i + 1:i + 4], ['  echo "OP_TEST_ROOT set"', '  case "${BB_TEST_LIMIT_S:-}" in \'\'|*[!0-9]*) ;; *) LIMIT=$BB_TEST_LIMIT_S;; esac', 'fi'])
        self.assertIn('R="${BB_TEST_ROOT:-}"', code)
        self.assertIn('LIMIT=240', code)
        self.assertGreaterEqual(ro.SSH_TIMEOUT_S, 240 + 120 + 30)                  # Мак ждёт дольше, чем общий предел Pi + самая долгая команда
        self.assertIn('nmcli -t -f NAME,TYPE connection show', body)

    def test_kit_sums_match(self):
        for root in (STEP, RSTEP):
            want = hashlib.sha256(open(os.path.join(root, 'pi', 'opis.sh'), 'rb').read()).hexdigest()
            self.assertEqual(rd(os.path.join(root, 'SHA256SUMS.txt')), want + ' *pi/opis.sh\n')

    def test_refusal_when_script_differs_from_sums(self):
        p = os.path.join(RSTEP, 'pi', 'opis.sh')
        keep = open(p, 'rb').read()
        try:
            with open(p, 'ab') as f:
                f.write(b'# one more line\n')
            code, log, out, said = call(['--generate-only'])
            self.assertEqual(code, 4)
            self.assertIn('файл pi/opis.sh не совпал с SHA256SUMS.txt', said)
            self.assertEqual(glob.glob(os.path.join(out, '*.generated.sh')), [])
            code, log, out, said = call(['--from-raw', os.path.join(RSTEP, 'SHA256SUMS.txt')])
            self.assertEqual(code, 4)
        finally:
            with open(p, 'wb') as f:
                f.write(keep)
        self.assertEqual(call(['--generate-only'])[0], 0)

    def test_generate_only_and_from_raw_never_reach_the_link(self):
        """Оба тестовых флага до связи не доходят (связь в этом тесте - функция, которая сразу падает)."""
        self.assertIs(bb.run_pi_script, _no_link)
        code, log, out, said = call(['--generate-only'])
        self.assertEqual(code, 0)
        self.assertIn('GenerateOnly: к дрону не подключаюсь.', said)
        self.assertEqual(sorted(x.split('.', 1)[1] for x in os.listdir(out)), ['generated.sh', 'log'])


class B_FakeRoot(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.e = Env()
        cls.before = cls.e.snapshot()
        cls.rc, cls.o, cls.err = cls.e.run()
        cls.after = cls.e.snapshot()
        cls.t = text(cls.o)

    def test_reaches_done(self):
        self.assertEqual(self.rc, 0, text(self.err))
        ls = self.t.split('\n')
        self.assertEqual(ls[-2:], ['OP_DONE', ''])
        self.assertEqual(ls.count('OP_DONE'), 1)
        self.assertEqual(ls[0], 'OP_FORMAT 2')
        self.assertEqual(ls[1], 'OP_TEST_ROOT set')                                # подставной корень виден в выводе
        self.assertEqual(text(self.err), '')
        self.assertTrue(all(l.startswith('OP_') for l in ls if l), [l for l in ls if l and not l.startswith('OP_')])

    def test_no_content_marker_in_the_output(self):
        self.assertGreater(len(self.o), 3000)
        self.assertEqual(self.o.count(SECRET.encode()), 0, [l for l in self.t.split('\n') if SECRET in l])
        self.assertEqual(self.err.count(SECRET.encode()), 0)
        self.assertNotIn(NAME + '_ROOTFILE', self.t)                               # /root не перечисляется
        self.assertNotIn('deeper_' + NAME, self.t)                                 # глубже 3 уровней bb_mission не идём
        self.assertNotIn(NAME + '_gpg', self.t)                                    # внутрь ~/.gnupg не идём
        # а имена печатаются (так задумано, и об этом сказано в окне): файл, сеть Wi-Fi, запуск bb_mission
        for n in ('OP_HOME| f wifi_pass_' + NAME + '.txt', 'OP_NM| HomeNet_' + NAME + ':802-11-wireless', 'OP_NMFILE| f HomeNet_' + NAME + '.nmconnection',
                  'OP_BBM| d - runs/20261204_1012_student_' + NAME, 'OP_SSH| f lines=1 bytes=' + str(len('ssh-ed25519 AAAA' + SECRET + '_PUB a@b\n')) + ' authorized_keys.bak_mac_' + NAME,
                  'OP_BBM| f %d runs/20261204_1012_student_%s/journal.jsonl' % (len(SECRET + '_RUN\n'), NAME), 'OP_BBM| d - runs/20261204_1012_student_' + NAME + '/deep'):
            self.assertIn(n, self.t.split('\n'))
        self.assertIn('OP_VERSION 1.0.2-rc3 e6b1', self.t.split('\n'))             # из файла версии - только первая строка
        self.assertIn('OP_HOST bumblebee-e6b1', self.t.split('\n'))

    def test_nothing_is_created_changed_or_deleted(self):
        self.assertGreater(len(self.before), 90)
        self.assertEqual(self.before, self.after)                                  # имена, типы, размеры, время изменения, права, цели ссылок
        self.assertEqual(os.listdir(self.e.watch), [])                             # TMPDIR и текущая папка пусты: временных файлов нет
        self.assertEqual([p for p in self.after if 'pwned' in p and not p.startswith('home/lb/')], [])
        self.assertEqual(sorted(p for p in self.after if 'pwned' in p), sorted('home/lb/' + n for n in ODD if 'pwned' in n))   # только сами имена-ловушки

    def test_sections_and_values(self):
        ls = self.t.split('\n')
        home = [l for l in ls if l.startswith('OP_HOME| ')]
        real = sorted(os.listdir(self.e.h))
        self.assertEqual(len(home), len(real))
        self.assertEqual(count(self.o, 'home'), [(str(len(real)), str(len(real)))])
        self.assertNotIn('OP_TRUNC', self.t)
        for l in ('OP_HOME| d .ssh', 'OP_HOME| f .netrc', 'OP_HOME| f .bash_history', 'OP_HOME| f .git-credentials', 'OP_HOME| d bb_backup', 'OP_HOME| d ros2_ws',
                  'OP_HOME| l link_to_shadow', 'OP_HOME| l dangling', 'OP_HOME| o fifo_in_home', 'OP_HOME| f -rf', 'OP_HOME| f *'):
            self.assertIn(l, home)
        self.assertLess(home.index('OP_HOME| d .ssh'), home.index('OP_HOME| d bb_backup'))     # скрытые имена идут первыми
        ssh = [l for l in ls if l.startswith('OP_SSH| ')]
        z = lambda rel: os.path.getsize(os.path.join(self.e.h, rel))
        self.assertEqual(sorted(ssh), sorted(['OP_SSH| f lines=1 bytes=%d .hidden' % z('.ssh/.hidden'), 'OP_SSH| f lines=2 bytes=%d authorized_keys' % z('.ssh/authorized_keys'),
                                              'OP_SSH| f lines=1 bytes=%d authorized_keys.bak_mac_%s' % (z('.ssh/authorized_keys.bak_mac_' + NAME), NAME),
                                              'OP_SSH| o lines=- bytes=- fifo', 'OP_SSH| f lines=3 bytes=%d id_ed25519' % z('.ssh/id_ed25519'),
                                              'OP_SSH| l lines=- bytes=- link_to_shadow', 'OP_SSH| f lines=? bytes=%d unreadable' % z('.ssh/unreadable')]))
        self.assertEqual(status(self.o, 'ssh'), ['ok'])
        sf = [l for l in ls if l.startswith('OP_SECRETFILE| ')]
        self.assertEqual(sf, ['OP_SECRETFILE| f bytes=%d .git-credentials' % z('.git-credentials'), 'OP_SECRETFILE| f bytes=%d .netrc' % z('.netrc'),
                              'OP_SECRETFILE| f bytes=%d .config/gh/hosts.yml' % z('.config/gh/hosts.yml'),
                              'OP_SECRETFILE| f bytes=%d .bash_history' % (50 * len('export TOKEN=' + SECRET + '_HISTORY\n')), 'OP_SECRETFILE| d bytes=- .gnupg'])
        self.assertEqual([l for l in ls if l.startswith('OP_USER| ')], ['OP_USER| uid=1000 home=/home/lb shell=/bin/bash name=lb',
                                                                         'OP_USER| uid=1001 home=/home/student shell=/bin/sh name=student'])
        self.assertEqual(sorted(l for l in ls if l.startswith('OP_UNIT| ')), ['OP_UNIT| d ssh.service.d', 'OP_UNIT| f bb-mission.service', 'OP_UNIT| f bumblebee.service',
                                                                               'OP_UNIT| f wifi-manager.service', 'OP_UNIT| f x.timer', 'OP_UNIT| l masked.service'])
        self.assertIn('OP_DF 119445M 10693M 108752M', ls)
        self.assertIn('OP_CRONTAB_LINES 2', ls)
        self.assertEqual([l for l in ls if l.startswith('OP_NM| ')], ['OP_NM| HomeNet_' + NAME + ':802-11-wireless', 'OP_NM| bumblebee-e6b1:802-11-wireless',
                                                                       'OP_NM| Wired connection 1:802-3-ethernet', 'OP_NM| odd\\:name:802-11-wireless',
                                                                       'OP_NM| esc?[31m?name:802-11-wireless'])      # имя сети с ESC и табуляцией - очищено
        # Ц-М6: новые места
        self.assertEqual(sorted(l for l in ls if l.startswith('OP_BOOT| ')), sorted([
            'OP_BOOT| d - - overlays', 'OP_BOOT| f %d - cmdline.txt' % len('console=serial0 ' + SECRET + '\n'), 'OP_BOOT| f %d - config.txt' % len('dtparam=' + SECRET + '\n'),
            'OP_BOOT| f %d CLOUDINIT network-config' % os.path.getsize(self.e.r + '/boot/firmware/network-config'),
            'OP_BOOT| f %d CLOUDINIT user-data' % os.path.getsize(self.e.r + '/boot/firmware/user-data')]))
        self.assertIn('OP_BOOT_FLAGS network-config user-data', ls)
        self.assertEqual(sorted(l for l in ls if l.startswith('OP_CLOUD| ')), ['OP_CLOUD| d data', 'OP_CLOUD| d instances', 'OP_CLOUD| d instances/i-abc',
                                                                                'OP_CLOUD| f data/status.json', 'OP_CLOUD| l instance'])
        self.assertEqual([l for l in ls if l.startswith('OP_NMFILE| ')], ['OP_NMFILE| f HomeNet_' + NAME + '.nmconnection'])
        self.assertEqual(sorted(l for l in ls if l.startswith('OP_ETCBB| ')), ['OP_ETCBB| f %d other.conf' % len(SECRET + '\n'),
                                                                                'OP_ETCBB| f %d ros.env' % len('ROS_DOMAIN_ID=6\nTOKEN=' + SECRET + '_ROSENV\n')])
        self.assertIn('OP_MACHINE_ID present=yes type=f bytes=33', ls)             # есть и сколько байт - но не само значение
        self.assertEqual(sorted(l for l in ls if l.startswith('OP_HOSTKEY| ')), ['OP_HOSTKEY| ssh_host_ecdsa_key.pub', 'OP_HOSTKEY| ssh_host_ed25519_key',
                                                                                  'OP_HOSTKEY| ssh_host_ed25519_key.pub', 'OP_HOSTKEY| ssh_host_rsa_key.pub'])
        self.assertEqual([l for l in ls if l.startswith('OP_NEEDSUDO| ')], ['OP_NEEDSUDO| /root present=yes need_sudo not_read', 'OP_NEEDSUDO| /etc/shadow present=yes need_sudo not_read'])
        self.assertIn('OP_ID hostname_file=bumblebee-e6b1 drone_name=yes ros_env=yes fcu_url=yes hostkeys=3 hostkey_dropin=yes', ls)
        sz = dict((m.group(3), (m.group(1), m.group(2))) for m in re.finditer(r'(?m)^OP_SIZE\| (\S+) (\S+) (\S+)$', self.t))
        self.assertEqual(sorted(sz), ['/opt/bb_mission', '/var/lib/bb_mission', '/var/log', '/var/log/journal'])
        self.assertTrue(all(v[1] == 'ok' and v[0].isdigit() for v in sz.values()), sz)
        self.assertGreaterEqual(int(sz['/var/log'][0]), int(sz['/var/log/journal'][0]))
        self.assertGreaterEqual(int(sz['/var/log/journal'][0]), 1)
        hs = dict((m.group(3), (m.group(1), m.group(2))) for m in re.finditer(r'(?m)^OP_HOMESIZE\| (\S+) (\S+) (.*)$', self.t))
        self.assertEqual(len(hs), len(real))
        self.assertTrue(all(v[1] == 'ok' and v[0].isdigit() for v in hs.values()), hs)
        self.assertGreaterEqual(int(hs['ros2_ws'][0]), 3)
        self.assertGreaterEqual(int(hs['wifi_pass_' + NAME + '.txt'][0]), 5)
        self.assertEqual(sorted(l.split(' ', 3)[3] for l in ls if l.startswith('OP_WS| ')), ['bench_ws/mavros/src', 'bench_ws/r2j/install', 'ros2_ws/build', 'ros2_ws/install', 'ros2_ws/src'])
        self.assertGreater(len([l for l in ls if l.startswith('OP_BIG| ')]), 10)
        self.assertRegex(self.t, r'(?m)^OP_DEADLINE limit=240 elapsed=\d+ skipped=0$')
        for sec, tag in ro.SECTIONS:                                               # у каждого раздела - ровно одна строка состояния и одна строка счёта
            self.assertEqual(len(status(self.o, sec)), 1, sec)
            self.assertEqual(len(count(self.o, sec)), 1, sec)
            self.assertEqual(status(self.o, sec), ['ok'], sec)
            self.assertEqual(count(self.o, sec)[0][1], str(len([l for l in ls if l.startswith(tag + '| ')])), sec)

    def test_stdin_of_every_command_is_dev_null_and_heavy_ones_are_niced(self):
        log = self.e.fake_log()
        self.assertEqual(log.count('stdin=OTHER'), 0, [l for l in log.split('\n') if 'OTHER' in l][:5])
        self.assertGreater(log.count('stdin=null'), 100)
        for name in ('hostname', 'timeout', 'df', 'nmcli', 'crontab', 'nice', 'ionice', 'du'):
            self.assertRegex(log, r'(?m)^%s ' % name)
        self.assertIn('nmcli -t -f NAME,TYPE connection show stdin=null', log.split('\n'))
        self.assertIn('crontab -l stdin=null', log.split('\n'))
        du = [l for l in log.split('\n') if l.startswith('du ')]
        tm = [l for l in log.split('\n') if l.startswith('timeout ') and ' du ' in l]
        self.assertEqual(len(du), len(tm))
        self.assertTrue(all(re.match(r'timeout (60|120) nice -n 19 ionice -c3 du -(sm|x -m -d 3) -- ', l) for l in tm), tm[:3])   # Ц-М5: nice и ionice, предел у каждого du

    def test_mac_side_on_this_output(self):
        code, log, said = mac(self.o)
        self.assertEqual(code, 0, said)
        self.assertNotIn(NAME, said)                                               # Ц-М3: в окне - только числа и самые большие ПАПКИ
        self.assertNotIn(SECRET, said + log)
        self.assertIn('wifi_pass_' + NAME + '.txt', log)                           # а в журнале - все имена
        self.assertIn('  ТЕСТ: это опись подставного корня (BB_TEST_ROOT), а не карты дрона.', said)
        self.assertIn('  карта: всего 119445 МБ, занято 10693 МБ, свободно 108752 МБ', said)
        n = len(os.listdir(self.e.h))
        self.assertRegex(window_line(said, 'домашняя папка:'), r'^  домашняя папка: записей %d; размеры сняты у %d; самые большие папки: ros2_ws \d+ МБ, bench_ws \d+ МБ, ' % (n, n))
        self.assertEqual(window_line(said, '~/.ssh:'), '  ~/.ssh: записей 7; файлов с возможными секретами (по списку имён): 5; резервов ~/bb_backup: 2')
        self.assertEqual(window_line(said, 'своих служб'), '  своих служб и таймеров: 6; пользователей: 2; /etc/sudoers.d: 1; правил polkit: 1; /etc/cron.d: 1; строк crontab: 2')
        self.assertEqual(window_line(said, 'сеть:'), '  сеть: профилей (nmcli): 5; файлов в /etc/NetworkManager/system-connections: 1; /etc/netplan: 1')
        self.assertEqual(window_line(said, 'образ:'), '  образ: /boot/firmware: записей 5, файлы cloud-init (network-config, user-data, meta-data): ЕСТЬ: network-config user-data; '
                         '/var/lib/cloud: 5; /etc/machine-id: есть, байт: 33; ключей узла /etc/ssh/ssh_host_*: 4')
        self.assertEqual(window_line(said, '/root и'), '  /root и /etc/shadow: нужен sudo, не читал')
        self.assertRegex(window_line(said, 'размеры:'), r'^  размеры: /var/lib/bb_mission \d+ МБ; /opt/bb_mission \d+ МБ; /var/log \d+ МБ; /var/log/journal \d+ МБ; '
                         r'папок рабочих областей \(bench_ws, ros2_ws\) с размером: 5$')
        self.assertRegex(window_line(said, 'самые большие папки (du'), r': \d+$')
        self.assertNotIn('ВНИМАНИЕ', said)
        self.assertTrue(log.rstrip('\n').split('\n')[-2] == '# VERDICT READ', log[-300:])
        self.assertIn('считать личным, наружу не отдавать', said)


class B2_Stdin(unittest.TestCase):

    def test_script_on_stdin_is_not_swallowed(self):
        """Ц-М2: скрипт идёт на ввод «bash -s»; подставные команды ЧИТАЮТ свой ввод до конца (FAKE_EAT) - до скрипта им не добраться."""
        e = Env()
        rc, o, err = e.run(FAKE_EAT='1')
        self.assertEqual(rc, 0, text(err))
        self.assertEqual(lines(o)[-2:], ['OP_DONE', ''])
        self.assertEqual(e.fake_log().count('stdin=OTHER'), 0)
        for sec, tag in ro.SECTIONS:
            self.assertEqual(status(o, sec), ['ok'], sec)

    def test_nothing_after_main_is_read(self):
        """После «exec < /dev/null» оболочка больше ничего не читает со своего ввода: строка после main не выполняется."""
        e = Env()
        rc, o, err = e.run(GEN + b'echo OP_AFTER_MAIN\n')
        self.assertEqual(rc, 0, text(err))
        self.assertNotIn('OP_AFTER_MAIN', text(o))
        self.assertEqual(lines(o)[-2:], ['OP_DONE', ''])

    def test_cut_script_does_nothing(self):
        """Скрипт оборван посреди передачи: функция main не дочитана - ничего не выполняется, OP_DONE нет."""
        e = Env()
        for cut in (GEN[:len(GEN) // 2], GEN[:GEN.rindex(b'main "$@"')], GEN[:GEN.rindex(b'echo "OP_DONE"')]):
            rc, o, err = e.run(cut)
            self.assertEqual(o, b'')
            self.assertEqual(e.fake_log(), '')                                     # ни одна команда не запускалась
            self.assertEqual(mac(o)[0], 4)

    def test_wrong_hostname_is_refused(self):
        for host, word in (('bumblebee-20ec', 'this is not the third drone'), ('bumblebee-2503', 'this is not the third drone'),
                           ('bumblebee-e6b2', 'expected bumblebee-e6b1'), ('', 'expected bumblebee-e6b1')):
            e = Env()
            before = e.snapshot()
            rc, o, err = e.run(FAKE_HOST=host) if host else e.run(FAKE_HOST=' ')
            self.assertEqual(rc, 1, host)
            self.assertEqual(o, b'', host)
            self.assertIn('STOP: hostname is', text(err))
            self.assertIn(word, text(err))
            self.assertEqual(e.snapshot(), before)
            log = e.fake_log()
            self.assertEqual(set(l.split(' ')[0] for l in log.split('\n') if l), {'hostname'}, host)     # кроме hostname, ничего не запускалось
            code, mlog, said = mac(o)
            self.assertEqual(code, 4)
            self.assertIn('опись не прочитана', said)


class C_NotReadNoneCut(unittest.TestCase):

    def test_nmcli_missing_slow_failed_empty(self):
        """Ц-С1а: «nmcli не ответил» - это не «профилей 0»."""
        for what, kw, skip, st, word in (('нет команды', {}, ('nmcli',), 'no_answer', 'не прочитано (команда не ответила)'),
                                          ('код ошибки', {'FAKE_NMCLI': 'fail'}, (), 'no_answer', 'не прочитано (команда не ответила)'),
                                          ('зависла', {'FAKE_NMCLI': 'slow'}, (), 'timeout', 'не прочитано (команда не уложилась во время)'),
                                          ('профилей нет', {'FAKE_NMCLI': 'empty'}, (), 'ok', '0')):
            e = Env(skip_fakes=skip)
            rc, o, err = e.run(**kw)
            self.assertEqual(rc, 0, what)
            self.assertEqual(status(o, 'wifi_profiles'), [st], what)
            self.assertEqual(count(o, 'wifi_profiles'), [('0', '0')] if st == 'ok' else [('?', '0')], what)
            self.assertEqual([l for l in lines(o) if l.startswith('OP_NM| ')], [], what)
            code, log, said = mac(o)
            self.assertEqual(code, 0)
            self.assertIn('  сеть: профилей (nmcli): ' + word + ';', said, what)
            if st != 'ok':
                self.assertNotIn('профилей (nmcli): 0', said)
                self.assertIn('ВНИМАНИЕ: НЕ ПРОЧИТАНО или прочитано не всё: wifi_profiles.', said)
                self.assertIn('# VERDICT READ GAPS wifi_profiles', log)
            else:
                self.assertNotIn('ВНИМАНИЕ', said)

    @unittest.skipIf(os.geteuid() == 0, 'под root права 000 не мешают чтению')
    def test_folder_without_access_absent_and_empty(self):
        """Ц-С1г: папка без доступа - «не прочитано», папки нет - «нет», папка пуста - 0."""
        e = Env()
        R = e.r
        before = e.snapshot()
        shutil.move(R + '/etc/polkit-1', e.t + '/polkit_aside')                    # папки нет
        os.makedirs(R + '/etc/empty_netplan')
        shutil.move(R + '/etc/netplan', e.t + '/netplan_aside')
        os.rename(R + '/etc/empty_netplan', R + '/etc/netplan')                    # папка пуста
        shutil.move(R + '/etc/NetworkManager/system-connections', e.t + '/nm_aside')
        put(R + '/etc/NetworkManager/system-connections', 'это файл, а не папка\n')
        locked = [R + '/etc/sudoers.d', R + '/var/lib/cloud/instances', e.h + '/.ssh', e.h + '/.config', e.h + '/bb_backup', R + '/var/backups']
        for d in locked:
            os.chmod(d, 0)
        os.chmod(R + '/etc/passwd', 0)
        os.chmod(R + '/etc/bumblebee_version', 0)
        try:
            rc, o, err = e.run()
        finally:
            for d in locked:
                os.chmod(d, 0o755)
            os.chmod(R + '/etc/passwd', 0o644)
            os.chmod(R + '/etc/bumblebee_version', 0o644)
        self.assertEqual(rc, 0, text(err))
        self.assertEqual(text(err), '')                                            # и без ругани оболочки на «нет доступа»
        self.assertEqual(lines(o)[-2:], ['OP_DONE', ''])
        for sec in ('sudoers_d', 'ssh', 'bb_backup', 'var_backups', 'users'):
            self.assertEqual((status(o, sec), count(o, sec)), (['no_access'], [('?', '0')]), sec)
        self.assertEqual((status(o, 'polkit'), count(o, 'polkit')), (['absent'], [('0', '0')]))
        self.assertEqual((status(o, 'netplan'), count(o, 'netplan')), (['ok'], [('0', '0')]))
        self.assertEqual((status(o, 'nm_connections'), count(o, 'nm_connections')), (['not_dir'], [('?', '0')]))
        self.assertEqual(status(o, 'version'), ['no_access'])
        self.assertEqual(status(o, 'cloud'), ['partial'])                          # подпапка без доступа названа, а не пропущена молча
        self.assertIn('OP_NOACCESS| cloud instances', lines(o))
        self.assertEqual(status(o, 'secretfiles'), ['partial'])
        self.assertIn('OP_NOACCESS| secretfiles .config', lines(o))
        self.assertIn('OP_HOME| d .ssh', lines(o))                                 # сама запись в домашней папке видна
        self.assertEqual(o.count(SECRET.encode()), 0)
        code, log, said = mac(o)
        self.assertEqual(code, 0)
        self.assertIn('  ~/.ssh: записей не прочитано (нет доступа без sudo); файлов с возможными секретами (по списку имён): 4 (часть не прочитана); '
                      'резервов ~/bb_backup: не прочитано (нет доступа без sudo)', said)
        self.assertIn('пользователей: не прочитано (нет доступа без sudo); /etc/sudoers.d: не прочитано (нет доступа без sudo); правил polkit: нет;', said)
        self.assertIn('файлов в /etc/NetworkManager/system-connections: не прочитано (это не папка); /etc/netplan: 0', said)
        self.assertIn('/var/lib/cloud: 4 (часть не прочитана);', said)
        self.assertIn('/var/backups: не прочитано (нет доступа без sudo);', said)
        gaps = window_line(said, 'ВНИМАНИЕ: НЕ ПРОЧИТАНО')
        for sec in ('ssh', 'secretfiles', 'bb_backup', 'var_backups', 'users', 'sudoers_d', 'nm_connections', 'cloud'):
            self.assertRegex(gaps, r'[ ,]%s[,.]' % sec)
        self.assertNotRegex(gaps, r'[ ,](polkit|netplan)[,.]')
        self.assertIn('По такой описи нельзя решать «этого на карте нет».', gaps)
        self.assertIn('К СВЕДЕНИЮ: вложенных папок без доступа: 2', said)
        # и после всего корень тот же, что до перестановок теста, кроме самих перестановок
        after = e.snapshot()
        self.assertEqual(dict((k, v) for k, v in after.items() if k.startswith(('home/', 'var/', 'opt/', 'boot/', 'root/', 'usr/'))),
                         dict((k, v) for k, v in before.items() if k.startswith(('home/', 'var/', 'opt/', 'boot/', 'root/', 'usr/'))))

    def test_more_entries_than_the_cap(self):
        """Ц-С1б: список не режется молча, а скрытые (маленькие) записи идут первыми и под обрезку не попадают."""
        e = Env(many=True)
        rc, o, err = e.run()
        self.assertEqual(rc, 0, text(err))
        ls = lines(o)
        real = os.listdir(e.h)
        self.assertGreater(len(real), 160)
        self.assertEqual(count(o, 'home'), [(str(len(real)), str(len(real)))])     # 160+ записей домашней папки - все, без обрезки
        home = [l for l in ls if l.startswith('OP_HOME| ')]
        self.assertEqual(len(home), len(real))
        for l in ('OP_HOME| d .ssh', 'OP_HOME| f .netrc', 'OP_HOME| f .bash_history', 'OP_HOME| f .git-credentials', 'OP_HOME| d bb_backup'):
            self.assertIn(l, home)
        self.assertEqual(count(o, 'home_sizes'), [(str(len(real)), str(len(real)))])
        self.assertEqual((count(o, 'opt'), status(o, 'opt')), ([('233', '200')], ['ok']))
        self.assertIn('OP_TRUNC opt total=233 shown=200', ls)
        self.assertEqual(len([l for l in ls if l.startswith('OP_OPT| ')]), 200)
        self.assertEqual([l for l in ls if l.startswith('OP_OPT| ')][0], 'OP_OPT| f .hidden_' + NAME)   # скрытое имя - первое, обрезаны последние
        self.assertEqual(count(o, 'bb_mission')[0][1], '400')
        self.assertGreater(int(count(o, 'bb_mission')[0][0]), 450)
        self.assertRegex(text(o), r'(?m)^OP_TRUNC bb_mission total=\d+ shown=400$')
        self.assertEqual(count(o, 'big')[0][1], '45')
        self.assertRegex(text(o), r'(?m)^OP_TRUNC big total=\d+ shown=45$')
        self.assertEqual(sorted(re.findall(r'(?m)^OP_TRUNC (\S+) ', text(o))), ['bb_mission', 'big', 'opt'])
        code, log, said = mac(o)
        self.assertEqual(code, 0)
        self.assertIn('/opt: 233 (обрезано: показано 200 из 233)', said)
        self.assertRegex(said, r'/var/lib/bb_mission: записей \d+ \(обрезано: показано 400 из \d+\)')
        self.assertRegex(said, r'самые большие папки \(du, 3 уровня; список - в файле\): \d+ \(обрезано: показано 45 из \d+\)')
        self.assertIn('домашняя папка: записей %d; размеры сняты у %d;' % (len(real), len(real)), said)
        e = Env()
        rc, o, err = e.run(FAKE_NMCLI='many')
        self.assertEqual(count(o, 'wifi_profiles'), [('230', '200')])
        self.assertIn('OP_TRUNC wifi_profiles total=230 shown=200', lines(o))
        self.assertIn('профилей (nmcli): 230 (обрезано: показано 200 из 230)', mac(o)[2])

    def test_slow_failed_and_partial_du(self):
        """Ц-С1в: du не уложился - размер «?» и пометка, а не пусто и не ноль; самая большая папка не выглядит самой маленькой."""
        e = Env()
        rc, o, err = e.run(FAKE_DU_SLOW='ros2_ws', FAKE_DU_FAIL='bench_ws', FAKE_DU_PARTIAL='bb_backup')
        self.assertEqual(rc, 0, text(err))
        ls = lines(o)
        self.assertIn('OP_HOMESIZE| ? timeout ros2_ws', ls)
        self.assertIn('OP_HOMESIZE| ? no_answer bench_ws', ls)
        self.assertRegex(text(o), r'(?m)^OP_HOMESIZE\| \d+ partial bb_backup$')
        self.assertRegex(text(o), r'(?m)^OP_HOMESIZE\| \d+ ok \.ssh$')
        self.assertEqual(status(o, 'home_sizes'), ['partial'])
        self.assertEqual(count(o, 'home_sizes'), [(str(len(os.listdir(e.h))),) * 2])
        code, log, said = mac(o)
        self.assertEqual(code, 0)
        self.assertEqual(window_line(said, 'ВНИМАНИЕ: размер НЕ ПРОЧИТАН'), '  ВНИМАНИЕ: размер НЕ ПРОЧИТАН (du не уложился или не ответил) - эти папки могут быть самыми большими: bench_ws, ros2_ws')
        top = window_line(said, 'домашняя папка:')
        self.assertNotRegex(top, r'ros2_ws \d|bench_ws \d')
        self.assertRegex(top, r'bb_backup \d+ МБ или больше')
        self.assertRegex(top, r'размеры сняты у \d+ \(часть не прочитана\);')
        self.assertIn('home_sizes', window_line(said, 'ВНИМАНИЕ: НЕ ПРОЧИТАНО'))
        # большой du (3 уровня) завис или не ответил
        for mode, st, word in (('slow', 'timeout', 'команда не уложилась во время'), ('fail', 'no_answer', 'команда не ответила')):
            rc, o, err = e.run(FAKE_DU_BIG=mode)
            self.assertEqual((rc, status(o, 'big')), (0, [st]), mode)
            self.assertEqual(lines(o)[-2:], ['OP_DONE', ''])
            self.assertIn('самые большие папки (du, 3 уровня; список - в файле): не прочитано (' + word + ')', mac(o)[2])
        # df не ответил / завис
        for mode, st, word in (('fail', 'no_answer', 'команда не ответила'), ('slow', 'timeout', 'команда не уложилась во время')):
            rc, o, err = e.run(FAKE_DF=mode)
            self.assertEqual((rc, status(o, 'df')), (0, [st]), mode)
            self.assertEqual([l for l in lines(o) if l.startswith('OP_DF')], [])
            self.assertIn('  карта: не прочитано (' + word + ')', mac(o)[2])
        # crontab: нет своего crontab - «нет»; не ответил - «не прочитано»
        for mode, st, line, word in (('none', 'absent', 'OP_CRONTAB_LINES 0', 'строк crontab: нет'), ('fail', 'no_answer', 'OP_CRONTAB_LINES ?', 'строк crontab: не прочитано (команда не ответила)'),
                                     ('slow', 'timeout', 'OP_CRONTAB_LINES ?', 'строк crontab: не прочитано (команда не уложилась во время)')):
            rc, o, err = e.run(FAKE_CRONTAB=mode)
            self.assertEqual((rc, status(o, 'crontab')), (0, [st]), mode)
            self.assertIn(line, lines(o))
            self.assertIn(word, mac(o)[2])

    def test_total_deadline(self):
        """Ц-М5: общий предел времени. За пределом du не запускается вовсе, размеры помечены skipped, а имена и счёт - на месте."""
        e = Env()
        rc, o, err = e.run(BB_TEST_LIMIT_S='0')
        self.assertEqual(rc, 0, text(err))
        ls = lines(o)
        self.assertEqual(ls[-2:], ['OP_DONE', ''])
        n = len(os.listdir(e.h))
        self.assertEqual(len([l for l in ls if re.match(r'OP_HOMESIZE\| - skipped ', l)]), n)
        self.assertEqual(len([l for l in ls if l.startswith('OP_HOMESIZE| ')]), n)
        self.assertEqual(len([l for l in ls if re.match(r'OP_WS\| - skipped ', l)]), 5)
        self.assertEqual(len([l for l in ls if re.match(r'OP_SIZE\| - skipped ', l)]), 4)
        self.assertEqual((status(o, 'big'), count(o, 'big')), (['skipped'], [('?', '0')]))
        self.assertRegex(text(o), r'(?m)^OP_DEADLINE limit=0 elapsed=\d+ skipped=%d$' % (n + 5 + 4 + 1))
        self.assertEqual([l for l in e.fake_log().split('\n') if l.startswith('du ')], [])      # ни одного du
        self.assertEqual(count(o, 'home'), [(str(n), str(n))])                     # быстрые разделы целы
        self.assertEqual(status(o, 'ssh'), ['ok'])
        self.assertEqual(status(o, 'wifi_profiles'), ['ok'])
        code, log, said = mac(o)
        self.assertEqual(code, 0)
        self.assertIn('  ВНИМАНИЕ: размер ПРОПУЩЕН (кончился общий предел времени на Pi) у записей домашней папки: %d' % n, said)
        self.assertIn('  ВНИМАНИЕ: общий предел времени на Pi (0 с) кончился: пропущено тяжёлых команд - %d' % (n + 10), said)
        self.assertIn('самые большие папки (du, 3 уровня; список - в файле): не прочитано (пропущено: кончилось время)', said)
        self.assertIn('самые большие папки: нет данных', said)

    def test_without_ionice_and_with_real_du_and_df_of_the_mac(self):
        """ionice на Маке нет (как и должно быть «если есть»); du и df - настоящие Мака (BSD): те же опции принимаются, вывод разбирается."""
        e = Env(skip_fakes=('ionice', 'du', 'df'))
        rc, o, err = e.run()
        self.assertEqual(rc, 0, text(err))
        self.assertEqual(lines(o)[-2:], ['OP_DONE', ''])
        log = e.fake_log()
        tm = [l for l in log.split('\n') if l.startswith('timeout ') and ' du ' in l]
        self.assertGreater(len(tm), 20)
        self.assertTrue(all(re.match(r'timeout (60|120) nice -n 19 du -', l) for l in tm), tm[:3])
        self.assertRegex(text(o), r'(?m)^OP_DF \d+M \d+M \d+M$')
        self.assertEqual(status(o, 'df'), ['ok'])
        for sec in ('home_sizes', 'bench_ws', 'sizes', 'big'):
            self.assertEqual(status(o, sec), ['ok'], sec)
        self.assertEqual(o.count(SECRET.encode()), 0)
        self.assertEqual(mac(o)[0], 0)


class D_Names(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.e = Env()
        cls.rc, cls.o, cls.err = cls.e.run()

    def test_pi_side_names_are_one_clean_line_each(self):
        """Ц-М4: управляющие знаки и перевод строки в имени -> «?»; ложной строки OP_DONE нет."""
        o = self.o
        self.assertEqual(self.rc, 0)
        self.assertEqual(re.findall(rb'[\x00-\x09\x0b-\x1f\x7f]', o), [])           # в выводе Pi нет управляющих байтов, кроме перевода строки
        ls = text(o).split('\n')
        self.assertEqual(ls.count('OP_DONE'), 1)
        self.assertEqual(ls[-2], 'OP_DONE')
        self.assertTrue(all(l.startswith('OP_') for l in ls if l))
        for l in ('OP_HOME| f x?OP_DONE', 'OP_HOME| f new?line OP_DONE.txt', 'OP_HOME| f tab?here.txt', 'OP_HOME| f esc?[31mred?.txt', 'OP_HOME| f cr?here',
                  'OP_HOME| f кириллица.txt', 'OP_HOME| f name with spaces.txt', 'OP_HOME| f OP_DONE', 'OP_HOME| f ' + 'a' * 230 + '.log',
                  'OP_HOME| f $(touch pwned1)', 'OP_HOME| f `touch pwned2`', 'OP_HOME| f ; touch pwned3',
                  'OP_HOME| f c1' + C1 + '[2Jclear.txt', 'OP_HOME| f bidi' + BIDI + 'txt.exe'):       # C1 и разворот текста Pi не трогает - это дело Мака
            self.assertIn(l, ls)
        self.assertRegex(text(o), r'(?m)^OP_HOMESIZE\| \d+ ok x\?OP_DONE$')
        self.assertRegex(text(o), r'(?m)^OP_BIG\| \d+ .*/home/lb$')

    def test_mac_side_cleans_c1_and_bidi(self):
        code, log, said = mac(self.o)
        self.assertEqual(code, 0)
        for t in (said, log):
            self.assertEqual(sorted(set(ro.CTRL.findall(t.replace('\n', '')))), [])
        self.assertIn('OP_HOME| f c1?[2Jclear.txt', log.split('\n'))
        self.assertIn('OP_HOME| f bidi?txt.exe', log.split('\n'))
        self.assertIn('OP_HOME| f x?OP_DONE', log.split('\n'))
        for ch in [chr(c) for c in (0x00, 0x07, 0x09, 0x1b, 0x7f, 0x80, 0x9b, 0x9f, 0x200e, 0x200f, 0x2028, 0x2029, 0x202a, 0x202e, 0x2066, 0x2069)]:
            self.assertEqual(ro.clean('a' + ch + 'b'), 'a?b', repr(ch))
        self.assertEqual(ro.clean('кириллица «ё» — 10,0'), 'кириллица «ё» — 10,0')
        self.assertEqual(len(ro.clean('y' * 5000)), 300)
        sys.path.insert(0, os.path.join(ROOT, 'proverka'))
        import run_proverka as rp
        self.assertEqual(ro.CTRL.pattern, rp.CTRL.pattern)                         # тот же набор знаков, что в «ПРОВЕРКЕ ДРОНА» (Б-М3)

    def test_folder_names_in_the_window_are_cleaned_and_cut(self):
        raw = ('OP_FORMAT 2\nOP_HOME| d ' + 'd' * 200 + '\nOP_HOME| d evil' + BIDI + C1 + 'x\nOP_STATUS home ok\nOP_COUNT home total=2 shown=2\n'
               'OP_HOMESIZE| 9 ok ' + 'd' * 200 + '\nOP_HOMESIZE| 7 ok evil' + BIDI + C1 + 'x\nOP_STATUS home_sizes ok\nOP_COUNT home_sizes total=2 shown=2\nOP_DONE\n')
        code, log, said = mac(raw)
        self.assertEqual(code, 0)
        self.assertIn('самые большие папки: ' + 'd' * 59 + '… 9 МБ, evil??x 7 МБ', said)
        self.assertTrue(all(len(l) <= 300 for l in said.split('\n') if l.startswith('  ')))


def base_raw(**over):
    """Маленький ответ Pi вида 2 для разбора на Маке."""
    d = {'df': 'OP_DF 59138M 20112M 36509M\nOP_STATUS df ok\n', 'home': 'OP_HOME| d ros2_ws\nOP_HOME| f a.txt\nOP_STATUS home ok\nOP_COUNT home total=2 shown=2\n',
         'sizes': 'OP_HOMESIZE| 300 ok ros2_ws\nOP_HOMESIZE| 1 ok a.txt\nOP_STATUS home_sizes ok\nOP_COUNT home_sizes total=2 shown=2\n',
         'nm': 'OP_NM| Home:802-11-wireless\nOP_STATUS wifi_profiles ok\nOP_COUNT wifi_profiles total=1 shown=1\n', 'tail': 'OP_DEADLINE limit=240 elapsed=12 skipped=0\nOP_DONE\n'}
    d.update(over)
    return 'OP_FORMAT 2\nOP_HOST bumblebee-e6b1\n' + d['df'] + d['home'] + d['sizes'] + d['nm'] + d['tail']


class E_Mac(unittest.TestCase):

    def test_df_with_any_spaces(self):
        """Ц-М1."""
        for df in ('OP_DF 59138M 20112M 36509M', 'OP_DF  59138M 20112M 36509M', 'OP_DF    59138M   20112M\t36509M ', 'OP_DF\t59138M 20112M 36509M'):
            code, log, said = mac(base_raw(df=df + '\nOP_STATUS df ok\n'))
            self.assertEqual(code, 0)
            self.assertIn('  карта: всего 59138 МБ, занято 20112 МБ, свободно 36509 МБ', said, df)
        for df in ('', 'OP_DF\nOP_STATUS df ok\n', 'OP_DF x y z\nOP_STATUS df ok\n', 'OP_STATUS df no_answer\n', 'OP_DF 1M 2M 3M\n', 'OP_DF 1M 2M 3M\nOP_DF 1M 2M 3M\nOP_STATUS df ok\n'):
            code, log, said = mac(base_raw(df=df))
            self.assertEqual(code, 0)
            self.assertIn('  карта: не прочитано (', said, df)
            self.assertNotIn('карта: всего', said)

    def test_none_not_read_and_cut_are_different_words(self):
        """Ц-С1: в итоге Мака - слова, а не ноль."""
        t = lambda nm: [l for l in mac(base_raw(nm=nm))[2].split('\n') if 'профилей (nmcli)' in l][0].split(';')[0]
        self.assertEqual(t('OP_STATUS wifi_profiles ok\nOP_COUNT wifi_profiles total=0 shown=0\n'), '  сеть: профилей (nmcli): 0')
        self.assertEqual(t('OP_STATUS wifi_profiles absent\nOP_COUNT wifi_profiles total=0 shown=0\n'), '  сеть: профилей (nmcli): нет')
        self.assertEqual(t('OP_STATUS wifi_profiles no_answer\nOP_COUNT wifi_profiles total=? shown=0\n'), '  сеть: профилей (nmcli): не прочитано (команда не ответила)')
        self.assertEqual(t('OP_STATUS wifi_profiles timeout\nOP_COUNT wifi_profiles total=? shown=0\n'), '  сеть: профилей (nmcli): не прочитано (команда не уложилась во время)')
        self.assertEqual(t('OP_STATUS wifi_profiles no_access\nOP_COUNT wifi_profiles total=? shown=0\n'), '  сеть: профилей (nmcli): не прочитано (нет доступа без sudo)')
        self.assertEqual(t('OP_STATUS wifi_profiles skipped\nOP_COUNT wifi_profiles total=? shown=0\n'), '  сеть: профилей (nmcli): не прочитано (пропущено: кончилось время)')
        self.assertEqual(t('OP_STATUS wifi_profiles chto_to\n'), '  сеть: профилей (nmcli): не прочитано (chto_to)')
        self.assertEqual(t(''), '  сеть: профилей (nmcli): не прочитано (нет строк раздела)')
        self.assertEqual(t('OP_NM| a:b\nOP_NM| c:d\n'), '  сеть: профилей (nmcli): не прочитано (нет строк раздела)')            # строки есть, а счёта нет - не «2»
        self.assertEqual(t('OP_STATUS wifi_profiles ok\n'), '  сеть: профилей (nmcli): не прочитано (нет строки счёта)')
        self.assertEqual(t('OP_STATUS wifi_profiles ok\nOP_COUNT wifi_profiles total=? shown=0\n'), '  сеть: профилей (nmcli): не прочитано (нет строки счёта)')
        self.assertEqual(t('OP_STATUS wifi_profiles ok\nOP_STATUS wifi_profiles ok\nOP_COUNT wifi_profiles total=0 shown=0\n'), '  сеть: профилей (nmcli): не прочитано (строки раздела повторяются)')
        self.assertEqual(t('OP_NM| a:b\nOP_STATUS wifi_profiles ok\nOP_COUNT wifi_profiles total=5 shown=1\n'), '  сеть: профилей (nmcli): 5 (обрезано: показано 1 из 5)')
        self.assertEqual(t('OP_NM| a:b\nOP_STATUS wifi_profiles partial\nOP_COUNT wifi_profiles total=1 shown=1\n'), '  сеть: профилей (nmcli): 1 (часть не прочитана)')
        self.assertEqual(t('OP_NM| a:b\nOP_STATUS wifi_profiles ok\nOP_COUNT wifi_profiles total=3 shown=3\n'), '  сеть: профилей (nmcli): 3 (НЕ СХОДИТСЯ: строк в выводе 1)')
        code, log, said = mac(base_raw())
        self.assertIn('ВНИМАНИЕ: НЕ ПРОЧИТАНО или прочитано не всё: ', said)        # в маленьком ответе большинства разделов нет - они названы, а не посчитаны нулём
        self.assertNotRegex(said, r': 0[;,]| 0$')
        self.assertIn('пользователей: не прочитано (нет строк раздела)', said)
        self.assertIn('# VERDICT READ GAPS ', log)

    def test_odd_input_is_never_taken_for_a_read_inventory(self):
        good = base_raw().encode('utf-8')
        not_read = [('пусто', b''), ('нет OP_DONE (вывод оборван)', good.split(b'OP_DEADLINE')[0]),
                    ('OP_DONE только внутри имени', b'OP_FORMAT 2\nOP_HOME| f x OP_DONE\n'), ('OP_DONE не последняя строка', good + b'OP_HOME| f late\n'),
                    ('две строки OP_DONE', good + b'OP_DONE\n'), ('OP_DONE с хвостом', good.replace(b'OP_DONE\n', b'OP_DONE x\n')),
                    ('концы строк только CR', good.replace(b'\n', b'\r')), ('нет OP_FORMAT 2', good.replace(b'OP_FORMAT 2\n', b'')),
                    ('старый вид вывода', b'OP_HOST x\nOP_DF  1M 2M 3M\nOP_DONE\n'), ('строка VERDICT вместо OP_DONE', b'OP_FORMAT 2\n# VERDICT READ\n')]
        for what, raw in not_read:
            code, log, said = mac(raw)
            self.assertEqual(code, 4, what)
            self.assertIn('опись не прочитана (', said, what)
            self.assertIn('# VERDICT NOT_READ', log, what)
            self.assertNotIn('ИТОГ ОПИСИ', said, what)
            self.assertNotIn('Traceback', said + log, what)
        read = [('CRLF', good.replace(b'\n', b'\r\n')), ('BOM в начале', b'\xef\xbb\xbf' + good), ('пустые строки в конце', good + b'\n\n'),
                ('NUL и не UTF-8', good.replace(b'OP_HOME| f a.txt', b'OP_HOME| f a\x00\xff\xfe.txt')),
                ('строка 5 МБ', good.replace(b'OP_HOME| f a.txt', b'OP_HOME| f ' + b'A' * 5000000)),
                ('200000 строк', good.replace(b'OP_HOME| f a.txt\n', b''.join(b'OP_HOME| f n%d\n' % i for i in range(200000)))),
                ('пустые поля', good.replace(b'OP_HOME| f a.txt\n', b'OP_HOME| \nOP_HOME|\nOP_SSH| \nOP_SIZE| \nOP_HOMESIZE| \nOP_COUNT x\nOP_STATUS\nOP_BOOT_FLAGS\nOP_MACHINE_ID\n')),
                ('разделители строк Юникода в имени', good.replace(b'OP_HOME| f a.txt', ('OP_HOME| f a' + chr(0x2028) + '# VERDICT READ' + chr(0x85) + 'b').encode('utf-8')))]
        for what, raw in read:
            code, log, said = mac(raw)
            self.assertEqual(code, 0, what)
            self.assertNotIn('Traceback', said + log, what)
            self.assertIn('ИТОГ ОПИСИ', said, what)
            self.assertEqual(len([l for l in log.split('\n') if l.startswith('# VERDICT')]), 1, what)     # имя не подделает строку вердикта в журнале
            self.assertTrue(all(len(l) <= 2000 for l in log.split('\n') if l.startswith('OP_')), what)
            self.assertEqual(ro.CTRL.findall(said.replace('\n', '')), [], what)

    def test_sizes_words(self):
        raw = base_raw(tail='OP_SIZE| 7 ok /var/lib/bb_mission\nOP_SIZE| - absent /opt/bb_mission\nOP_SIZE| 120 partial /var/log\nOP_SIZE| ? timeout /var/log/journal\n'
                       'OP_STATUS sizes partial\nOP_COUNT sizes total=4 shown=4\nOP_DEADLINE limit=240 elapsed=12 skipped=0\nOP_DONE\n')
        code, log, said = mac(raw)
        self.assertEqual(code, 0)
        self.assertIn('  размеры: /var/lib/bb_mission 7 МБ; /opt/bb_mission нет; /var/log 120 МБ или больше (часть не прочитана); '
                      '/var/log/journal не прочитано (команда не уложилась во время) [4 (часть не прочитана)]; папок рабочих областей', said)
        raw = base_raw(tail='OP_SIZE| - skipped /var/log\nOP_SIZE| ? no_answer /var/log/journal\nOP_STATUS sizes partial\nOP_COUNT sizes total=2 shown=2\n'
                       'OP_DEADLINE limit=240 elapsed=250 skipped=3\nOP_DONE\n')
        said = mac(raw)[2]
        self.assertIn('/var/log не прочитано (пропущено: кончилось время); /var/log/journal не прочитано (команда не ответила)', said)
        self.assertIn('  ВНИМАНИЕ: общий предел времени на Pi (240 с) кончился: пропущено тяжёлых команд - 3 (заняло 250 с)', said)

    def test_reasons(self):
        good = base_raw()
        self.assertEqual(ro.why_not_read(good, 0, False), '')
        self.assertEqual(ro.why_not_read(good, 255, False), 'код ssh 255')
        self.assertEqual(ro.why_not_read(good, 1, True), 'код ssh 1')
        self.assertEqual(ro.why_not_read(good, -999, False), 'не уложилась в 420 с, остановлена')
        self.assertEqual(ro.why_not_read('', 0, False), 'нет строки OP_DONE в конце вывода')
        t = good.replace('OP_FORMAT 2\n', 'OP_FORMAT 2\nOP_TEST_ROOT set\n')
        self.assertEqual(ro.why_not_read(t, 0, False), 'на Pi задан BB_TEST_ROOT: это опись подставного корня, а не карты')    # настоящий запуск такую опись не примет
        self.assertEqual(ro.why_not_read(t, 0, True), '')

    def link(self, raw, err, rc):
        """main() БЕЗ тестовых флагов, но связь заменена подставной прямо здесь: ssh не запускается (и замок на subprocess его бы не пустил)."""
        seen = {}

        def fake_run(ctx, gen, raw_file, err_file, timeout_s=0):
            seen.update(gen=gen, timeout=timeout_s)
            if raw is not None:
                with open(raw_file, 'wb') as f:
                    f.write(raw)
            with open(err_file, 'ab') as f:
                f.write(err)
            return rc
        bb.ssh_ready = lambda ctx, log: None
        bb.test_drone = lambda ctx, log, host_out, err_path: log.say('На связи (подставная связь теста).')
        bb.run_pi_script = fake_run
        try:
            code, log, out, said = call([], link_is_fake=True)
        finally:
            bb.ssh_ready = bb.test_drone = bb.run_pi_script = _no_link
        return code, log, said, seen

    def test_failure_shows_ssh_code_and_stderr_tail(self):
        """Ц-М7."""
        err = ('line1\nline2\nline3\nline4\nline5\nline6 ' + C1 + '\x1b[31m\nSTOP: hostname is bumblebee-20ec, this is not the third drone\n').encode('utf-8')
        code, log, said, seen = self.link(b'', err, 1)
        self.assertEqual(code, 4)
        self.assertEqual(seen['timeout'], 420)
        with open(seen['gen'], 'rb') as f:
            self.assertEqual(f.read(), GEN)
        self.assertIn('Код ssh: 1. Вывод Pi: ', said)
        self.assertIn('  stderr: STOP: hostname is bumblebee-20ec, this is not the third drone', said)
        self.assertIn('  stderr: line6 ??[31m', said)
        self.assertIn('  stderr: line3', said)
        self.assertNotIn('line2', said)                                            # только последние 5 строк
        self.assertIn('опись не прочитана (код ssh 1). Ничего не менялось.', said)
        self.assertIn('Дрон на столе, не взведён, не в полёте.', said)
        self.assertIn('до 7 минут', said)
        code, log, said, seen = self.link(base_raw().encode('utf-8')[:-8], b'', 255)
        self.assertEqual(code, 4)
        self.assertIn('Код ssh: 255.', said)
        self.assertIn('  stderr: пусто', said)
        code, log, said, seen = self.link(None, b'', -999)
        self.assertEqual(code, 4)
        self.assertIn('Код ssh: нет (остановлена по времени).', said)
        self.assertIn('опись не прочитана (не уложилась в 420 с, остановлена)', said)
        code, log, said, seen = self.link(base_raw().encode('utf-8'), b'', 0)      # тот же путь, ответ хороший
        self.assertEqual(code, 0, said)
        self.assertNotIn('ТЕСТ', said)
        self.assertIn('Готово: опись прочитана', said)
        code, log, said, seen = self.link(base_raw().replace('OP_FORMAT 2\n', 'OP_FORMAT 2\nOP_TEST_ROOT set\n').encode('utf-8'), b'', 0)
        self.assertEqual(code, 4)                                                  # опись подставного корня за настоящую не принимается
        self.assertIn('на Pi задан BB_TEST_ROOT', said)


class F_Window(unittest.TestCase):

    def test_window_96(self):
        p = os.path.join(STEP, '96_opis_karty_e6b1.command')
        ls = rd(p).split('\n')
        self.assertEqual(ls[0], '#!/bin/zsh')
        self.assertTrue(ls[1].startswith('echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1'))
        self.assertTrue(ls[1].endswith('"'))
        self.assertEqual(ls[1].count('"'), 2)
        self.assertNotRegex(ls[1], r'[$`\\]')
        for word in ('Дрон на столе, не взведён, не в полёте', 'ИМЕНА файлов и папок, имена сетей Wi-Fi, размеры, число строк, версию и hostname',
                     'содержимое файлов (ключи, пароли) не печатает', 'В окне - только числа и самые большие папки', 'все имена - в файле описи (он личный, наружу не отдавать)',
                     'До 7 минут.', 'Ничего не меняет, пароль не нужен.'):
            self.assertIn(word, ls[1])
        self.assertNotIn('Только имена и размеры', ls[1])
        self.assertTrue(os.access(p, os.X_OK))
        self.assertEqual(REAL_RUN(['/bin/zsh', '-n', p]).returncode, 0)            # только разбор текста, окно не выполняется
        self.assertIn('/usr/bin/python3 -I run_opis.py', ls)
        self.assertNotRegex('\n'.join(ls), r'\[\[ -t 0|--safety|bb_tools|run_\w+\.py (install|rollback)')
        head = rd(os.path.join(STEP, 'pi', 'opis.sh')).split('main() {')[0]
        for word in ('ИМЕНА файлов и папок', 'ИМЕНА профилей сети', 'первую строку /etc/bumblebee_version и имя из /etc/hostname', 'считать ЛИЧНЫМ',
                     'СОДЕРЖИМОЕ файлов (ключи, пароли, настройки Wi-Fi) не печатает никогда', 'по ssh они не задаются никогда'):
            self.assertIn(word, head)


def tearDownModule():
    print('\nпесочница (оставлена, ничего не удалено): ' + SB)


if __name__ == '__main__':
    unittest.main(verbosity=2, warnings='ignore')
