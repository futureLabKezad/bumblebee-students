# -*- coding: utf-8 -*-
# bb_mac.py (Claude, 30.11.2026) - общая часть пускачей МАКА для третьего дрона bumblebee-e6b1. Перенос lib\bb_common.ps1 (пакет drone_pkg_e6b1_vse_20261130)
# на Python 3 (системный /usr/bin/python3 Мака). Сама ничего не запускает и к дрону не подключается: связь только из пускачей .command, которые запускает
# владелец двойным щелчком (READ ONLY может запускать и главный чат - решение владельца 24.11).
# Отличия от ПК (всё остальное - как в bb_common.ps1, те же проверки и тексты):
#  * компьютер: вместо COMPUTERNAME = DESKTOP-PC - имя Мака (scutil --get LocalHostName) = MacBook-Air;
#  * ssh: свой ключ Мака ~/.ssh/bumblebee_ed25519 (IdentitiesOnly), без ~/.ssh/config (-F /dev/null);
#  * ключ дрона: свой файл ssh/known_hosts_e6b1 в этой папке. Если его нет, ключ e6b1 берётся ssh-keyscan и принимается ТОЛЬКО если его отпечаток
#    равен записанному при смене ключей 24.11 (drone3_20261123/identity/out/identity_after_20261124_132155.txt). Иначе СТОП.
import base64
import datetime
import hashlib
import os
import re
import subprocess
import sys
import tempfile

LIB = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(LIB)
TARGET_FILE = os.path.join(ROOT, 'target.conf')
EXPECT_MAC = 'MacBook-Air'
EXPECT_UUID = '00000000-0000-0000-0000-000000000000'     # IOPlatformUUID этого Мака (проверка 30.11, М3): имя MacBook-Air не уникально
E6B1_NAME = 'bumblebee-e6b1'
E6B1_IP = '192.0.2.21'
E6B1_ED25519_FP = 'SHA256:eo7K63Uj7/k7sim7yF75snX73D+4ZWb4ie3rvaXPabg'
MAC_KEY = os.path.expanduser('~/.ssh/bumblebee_ed25519')
KNOWN_HOSTS = os.path.join(ROOT, 'ssh', 'known_hosts_e6b1')
SSH = '/usr/bin/ssh'
KNOWN_OTHER = [('bumblebee-20ec', '192.0.2.26'), ('bumblebee-2503', '192.0.2.72')]
# строка проверки имени в скриптах Pi (как $BB_HostLineKit в bb_common.ps1, байт в байт)
HOST_LINE_KIT = ('case "$(hostname)" in bumblebee-20ec|bumblebee-2503) echo "STOP: hostname is $(hostname), this is not the third drone" >&2; exit 1;; esac; '
                 '[ "$(hostname)" = "__BB_TARGET_HOST__" ] || { echo "STOP: hostname is $(hostname), expected __BB_TARGET_HOST__" >&2; exit 1; }')


def now():
    return datetime.datetime.now()


def stop(msg, code):
    tty = sys.stdout.isatty()
    print('')
    print(('\033[97;41m' if tty else '') + '  СТОП: ' + msg + '  ' + ('\033[0m' if tty else ''))
    sys.stdout.flush()
    raise SystemExit(code)


def banner(msg, ok=True):
    tty = sys.stdout.isatty()
    print(('\033[30;42m' if ok else '\033[97;41m') * tty + '  ' + msg + '  ' + '\033[0m' * tty)


def mac_name():
    try:
        return subprocess.run(['/usr/sbin/scutil', '--get', 'LocalHostName'], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ''


def mac_uuid():
    try:
        o = subprocess.run(['/usr/sbin/ioreg', '-rd1', '-c', 'IOPlatformExpertDevice'], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return ''
    m = re.search(r'"IOPlatformUUID" = "([0-9A-F-]{36})"', o)
    return m.group(1) if m else ''


# пробельные знаки .NET Char.IsWhiteSpace (как String.Trim на ПК; М1: str.strip() Python снимает ещё \x1c-\x1f)
NET_WS = '\t\n\v\f\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000'


def net_trim(s):
    return s.strip(NET_WS)


def read_text(path):
    """Как [IO.File]::ReadAllText: UTF-8, метка BOM в начале убирается."""
    b = open(path, 'rb').read()
    return b.decode('utf-8-sig', errors='replace')


def crlf_to_lf(t):
    return t.replace('\r\n', '\n')


def read_lines(path):
    """Как [IO.File]::ReadAllLines: строки по \\r\\n, \\n или \\r."""
    t = read_text(path)
    if t == '':
        return []
    rows = re.split(r'\r\n|\n|\r', t)
    if rows[-1] == '':      # перевод строки в конце файла не даёт лишней пустой строки
        rows.pop()
    return rows


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def write_new(path, text):
    """Новый файл UTF-8 без BOM, без перезаписи."""
    with open(path, 'x', encoding='utf-8', newline='') as f:
        f.write(text)


# ---------- цель: одна строка target.conf (как BB-ReadTarget) ----------
def read_target(path):
    r = {'ok': False, 'why': '', 'name': '', 'ip': ''}
    if not os.path.isfile(path):
        r['why'] = 'нет файла цели ' + path + ' (в нём одна строка TARGET=<имя> <адрес>). Ничего не сделано.'
        return r
    rows = [l.lstrip('﻿') for l in read_lines(path)]
    rows = [l for l in rows if net_trim(l) != '' and not l.lstrip(NET_WS).startswith('#')]
    if len(rows) != 1:
        r['why'] = 'в ' + path + ' должна быть ровно одна строка TARGET=<имя> <адрес> (не считая строк с #), а их ' + str(len(rows)) + '. Ничего не сделано.'
        return r
    t = rows[0]
    if 'XXX' in t:
        r['why'] = 'имя третьего дрона ещё не задано: в ' + path + ' заготовка «' + t + '». Ничего не сделано.'
        return r
    o = r'(?:25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'
    m = re.fullmatch(r'TARGET=(bumblebee-[0-9a-f]{4}) (' + o + r'\.' + o + r'\.' + o + r'\.' + o + ')', t)
    if not m:
        r['why'] = 'строка цели не «TARGET=bumblebee-<4 знака MAC: 0-9, a-f> <IPv4>» (один пробел, без лишних знаков): «' + t + '». Ничего не сделано.'
        return r
    n, ip = m.group(1), m.group(2)
    for k, v in KNOWN_OTHER:
        if n == k:
            r['why'] = n + ' - это не третий дрон: пускачи - только для третьего. Ничего не сделано.'
            return r
    for k, v in KNOWN_OTHER:
        if ip == v:
            r['why'] = 'адрес ' + ip + ' - у ' + k + ', не у третьего дрона. Ничего не сделано.'
            return r
    r.update(ok=True, name=n, ip=ip)
    return r


class Ctx:
    """Цель и компьютер. assert_all() - первые проверки каждого run_*.py (как BB-AssertPc + проверка «только e6b1»)."""

    def __init__(self):
        self.target = read_target(TARGET_FILE)
        self.name = self.target['name'] if self.target['ok'] else ''
        self.host = ('lb@' + self.target['ip']) if self.target['ok'] else ''

    def assert_target(self):
        if not self.target['ok']:
            stop(self.target['why'], 4)

    def assert_all(self):
        m, u = mac_name(), mac_uuid()
        if m != EXPECT_MAC or u != EXPECT_UUID:
            stop('это не тот компьютер (' + (m or 'имя не прочитано') + ', UUID ' + (u or 'не прочитан') + '), нужен Мак ' + EXPECT_MAC + ' ' + EXPECT_UUID + '. Ничего не сделано.', 4)
        self.assert_target()
        if self.name != E6B1_NAME or self.target['ip'] != E6B1_IP:
            stop('эти пускачи - только для ' + E6B1_NAME + ' (' + E6B1_IP + '), в target.conf: ' + self.name + ' ' + self.target['ip'] + '. Ничего не сделано.', 4)


def put_target_host(txt, what, name):
    """Как BB-PutTargetHost: ровно одна строка HOST_LINE_KIT и метка ровно 2 раза, иначе СТОП."""
    if not re.fullmatch(r'bumblebee-[0-9a-f]{4}', name or '') or name in [k for k, v in KNOWN_OTHER]:
        stop('имя дрона не задано или не третьего дрона: «' + str(name) + '». Ничего не сделано.', 4)
    n = sum(1 for l in txt.split('\n') if l == HOST_LINE_KIT)
    k = len(re.findall('__BB_TARGET_HOST__', txt))
    if n != 1 or k != 2:
        stop('в скрипте для Pi ' + what + ' нет ровно одной строки проверки имени с __BB_TARGET_HOST__ (строк ' + str(n) + ', меток ' + str(k) + '): такой скрипт на Pi не отправляю. Ничего не сделано.', 4)
    return txt.replace('__BB_TARGET_HOST__', name)


def out_dir(kit_root):
    o = os.environ.get('BB_KIT_OUT') or os.path.join(kit_root, 'out')
    os.makedirs(o, exist_ok=True)
    return o


def new_out_file(d, name):
    p = os.path.join(d, name)
    if os.path.lexists(p):
        stop('файл уже есть, не перезаписываю: ' + p, 4)
    return p


def sums_ok(kit_root, rel, sums_name='SHA256SUMS_ПК.txt'):
    """Файл пакета совпал со строкой «<sha> [*]<rel>» списка сумм ПК (как в run_*.ps1)."""
    sl = read_text(os.path.join(kit_root, sums_name))
    m = re.search(r'(?m)^([0-9a-f]{64}) [ *]?' + re.escape(rel) + r'\s*$', sl)
    g = sha256_file(os.path.join(kit_root, rel))
    return (m is not None and m.group(1) == g), g


class Log:
    def __init__(self, path):
        self.path = path
        write_new(path, '')

    def add(self, s):
        with open(self.path, 'a', encoding='utf-8') as f:
            f.write(s + '\n')

    def say(self, s):
        print(s)
        sys.stdout.flush()
        self.add(s)

    def fail(self, s, code):
        self.add('СТОП (код ' + str(code) + '): ' + s)
        stop(s, code)


def parse_gate(path):
    """Как разбор gates\\*.txt в run_*.ps1: «ключ=значение», пустые и # пропускаются; ответ (словарь, повторённые ключи)."""
    g, dup, seen = {}, [], set()
    for l in read_lines(path):
        t = net_trim(l)
        if t == '' or t.startswith('#'):
            continue
        i = t.find('=')
        if i > 0:
            k = net_trim(t[:i])
            if k.casefold() in seen:          # хеш-таблица PowerShell не различает регистр ключей: ШАГ= и шаг= - повтор
                dup.append(k)
            seen.add(k.casefold())
            g[k] = net_trim(t[i + 1:])
    return g, dup


# ---------- ssh ----------
def ssh_opts():
    kh = KNOWN_HOSTS.replace('"', '')
    return ['-F', '/dev/null', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=3',
            '-i', MAC_KEY, '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'HostKeyAlgorithms=ssh-ed25519',
            '-o', 'UserKnownHostsFile="' + kh + '"', '-o', 'GlobalKnownHostsFile=/dev/null']


def fingerprint_of(line):
    """Отпечаток SHA256 одной строки known_hosts (ssh-keygen -lf)."""
    fd, tmp = tempfile.mkstemp(prefix='bb_kh_')
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(line.rstrip('\n') + '\n')
        r = subprocess.run(['/usr/bin/ssh-keygen', '-l', '-E', 'sha256', '-f', tmp], capture_output=True, text=True, timeout=20)
        m = re.search(r'(SHA256:[A-Za-z0-9+/]{43})', r.stdout)
        return m.group(1) if m else ''
    finally:
        os.unlink(tmp)


def check_known_host_line(line, ip):
    p = line.split()
    return len(p) == 3 and p[0] == ip and p[1] == 'ssh-ed25519' and fingerprint_of(line) == E6B1_ED25519_FP


def ensure_known_host(ctx, log):
    """Ключ дрона: свой known_hosts этой папки. Есть - сверяю; нет - ssh-keyscan и запись ТОЛЬКО при совпадении с записанным отпечатком."""
    ip = ctx.target['ip']
    if os.path.lexists(KNOWN_HOSTS):
        rows = [l for l in read_lines(KNOWN_HOSTS) if l.strip() and not l.startswith('#')]
        if len(rows) != 1 or not check_known_host_line(rows[0], ip):
            log.fail('файл ключа дрона ' + KNOWN_HOSTS + ' не годится (не одна строка ' + ip + ' ssh-ed25519 с отпечатком ' + E6B1_ED25519_FP + '). Ничего не сделано. Скажите Claude.', 4)
        return
    log.say('Ключа дрона ещё нет в ' + KNOWN_HOSTS + ': читаю его (ssh-keyscan, только чтение) и сверяю с отпечатком, записанным 24.11 ...')
    try:
        r = subprocess.run(['/usr/bin/ssh-keyscan', '-t', 'ed25519', '-T', '10', ip], capture_output=True, text=True, timeout=40)
        rows = [l for l in r.stdout.splitlines() if l.strip() and not l.startswith('#')]
    except subprocess.TimeoutExpired:
        rows = []
    if len(rows) != 1:
        log.fail('дрон ' + ip + ' не отдал ключ ssh (строк ' + str(len(rows)) + '): дрон выключен или не в сети. Ничего не сделано.', 4)
    fp = fingerprint_of(rows[0])
    if not check_known_host_line(rows[0], ip):
        log.fail('ключ ssh по адресу ' + ip + ' (' + (fp or 'не прочитан') + ') НЕ тот, что записан у e6b1 24.11 (' + E6B1_ED25519_FP + '): это другой дрон или ключи сменили. Ничего не сделано. Скажите Claude.', 4)
    os.makedirs(os.path.dirname(KNOWN_HOSTS), exist_ok=True)
    write_new(KNOWN_HOSTS, rows[0].rstrip('\n') + '\n')
    log.say('Ключ дрона совпал с записанным (' + fp + ') и сохранён в ' + KNOWN_HOSTS + '.')


def require_terminal(log):
    """Изменения на дроне - только из окна Терминала владельца (М4: та же проверка, что в .command, но и внутри Python)."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        log.fail('это изменение на дроне - только из окна Терминала после двойного щелчка владельца. Ничего не сделано.', 4)


def ssh_ready(ctx, log):
    """Перед любой связью: ключ Мака на месте, ключ дрона сверен."""
    if not os.path.isfile(SSH):
        log.fail('ssh не найден на этом Маке (' + SSH + ').', 4)
    if not os.path.isfile(MAC_KEY):
        log.fail('нет ключа Мака ' + MAC_KEY + '. Ничего не сделано.', 4)
    ensure_known_host(ctx, log)


def run_ssh(args, out_path, err_path, timeout_s, stdin_path=None):
    """Как BB-RunSsh: код ssh или -999 по таймауту."""
    fi = open(stdin_path, 'rb') if stdin_path else subprocess.DEVNULL
    try:
        with open(out_path, 'wb') as fo, open(err_path, 'ab') as fe:
            p = subprocess.Popen([SSH] + args, stdin=fi, stdout=fo, stderr=fe)
            try:
                return p.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                return -999
    finally:
        if stdin_path:
            fi.close()


def test_drone(ctx, log, host_out, err_path):
    """Как BB-TestDrone: на связи именно дрон из target.conf (ничего не меняет). Код 4 и СТОП иначе."""
    log.say('Проверяю, что на связи именно ' + ctx.name + ' (' + ctx.host + ', только чтение) ...')
    rc = run_ssh(['-n'] + ssh_opts() + [ctx.host, 'test $(hostname) = ' + ctx.name + ' && echo HOST_OK'], host_out, err_path, 30)
    o = read_text(host_out) if os.path.exists(host_out) else ''
    if rc != 0 or not re.search('HOST_OK', o, re.I):
        e = read_text(err_path).strip() if os.path.exists(err_path) else ''
        hint = ''
        if 'Permission denied' in e:
            hint = ' Похоже, ключ Мака на дроне не прописан: нужен пускач 00 (МЕНЯЕТ ДРОН, пароль вводит владелец).'
        log.fail('дрон не ответил или это не ' + ctx.name + ' (код ' + str(rc) + '). Ничего не сделано.' + hint + ' ' + e, 4)
    log.say('На связи ' + ctx.name + '.')


def run_pi_script(ctx, gen, raw_file, err_file, timeout_s=180):
    return run_ssh(ssh_opts() + [ctx.host, 'bash -s'], raw_file, err_file, timeout_s, stdin_path=gen)


def stamp_now(t=None):
    t = t or now()
    return t.strftime('%Y%m%d_%H%M%S')


def iso(t=None):
    return (t or now()).strftime('%Y-%m-%dT%H:%M:%S')


def b64_file(path):
    return base64.b64encode(open(path, 'rb').read()).decode('ascii')


_NUM = re.compile(r'[ \t\n\r\v\f]*[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?[ \t\n\r\v\f]*')     # только латинские цифры, как .NET (М2)


def parse_double(s):
    """Как [double]::TryParse(s, Float, InvariantCulture): None, если не число (NaN/Infinity допускаются, как в .NET)."""
    if s is None:
        return None
    t = s.strip()
    if t in ('NaN', 'Infinity', '+Infinity', '-Infinity'):
        return float(t.replace('Infinity', 'inf').replace('NaN', 'nan'))
    if not _NUM.fullmatch(s):
        return None
    try:
        return float(t)
    except ValueError:
        return None
