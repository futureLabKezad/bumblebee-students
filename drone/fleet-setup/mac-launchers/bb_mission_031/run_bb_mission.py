# -*- coding: utf-8 -*-
# run_bb_mission.py (bb_mission_031: собран make_bbm031_step.py 15.12.2026 из bb_mission/ 0.3.0; Claude, чат GCS на Маке, 01.12.2026) - перенос run_bb_mission.ps1 + lib/bb_mission_verdicts.ps1 пакета bb_mission 0.3.0
# (drone_pkg_bb_mission_030_e6b1_20261130) на Мак: системный /usr/bin/python3 -I. Те же проверки пакета, те же скрипты для Pi БАЙТ В БАЙТ,
# те же вердикты и коды. Только третий дрон bumblebee-e6b1 (192.0.2.21, ключ дрона 24.11, ключ Мака - lib/bb_mac.py).
#  check    (60) ТОЛЬКО ЧТЕНИЕ: pi/bbm_check.sh (с таблицей sha256 пакета) через stdin «bash -s». Файлы и службы дрона не меняются.
#  install  (61) МЕНЯЕТ ДРОН: сверка -> pi/bbm_stage.sh (файлы пакета в НОВУЮ папку ~/bb_stage) -> в окне Терминала, с паролем sudo
#           владельца, bbm_install.sh -> сверка. Нужны gates/BB_MISSION_PACKAGE.txt и gates/BB_MISSION_APPROVED.txt (пишет чат 1). Откат - 62.
#  rollback (62) МЕНЯЕТ ДРОН: сверка -> в окне Терминала, с паролем sudo, pi/bbm_rollback.sh (службы выключить, файлы ПЕРЕНЕСТИ в /var/backups)
#           -> сверка. Нужен gates/BB_MISSION_PACKAGE.txt.
#  generate (тесты, к дрону не обращается): пишет в out/ скрипты, которые ушли бы на Pi.
# Пакет - соседняя папка проекта PKG_NAME (её файлы не меняются). В любом режиме сначала: пакет равен своему SHA256SUMS.txt, файлов вне
# списка нет, payload/ равен payload/MANIFEST. Перед любым обращением к дрону: закрепление gates/BB_MISSION_PACKAGE.txt этой папки называет
# sha256 SHA256SUMS.txt пакета И sha256 SHA256SUMS_ПУСКАЧИ.txt (код пускача Мака) - на Маке пускач лежит вне пакета, поэтому его код
# закрепляется отдельно (на ПК пускач входил в SHA256SUMS.txt пакета).
# Коды: 0 сделано и сверено; 3 уже стоит (install) / нечего откатывать (rollback); 4 отказ до изменений; 5 не удалось и всё возвращено;
#       6 итог неизвестен или сделано не до конца (СТОП, сказать Claude); 7 стоит, но песочница не прошла проверку.
import base64
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)                                   # mac_puskachi_e6b1_20261130
LAUNCHER_SUMS = 'SHA256SUMS_ПУСКАЧИ.txt'                       # код пускача Мака: пути от корня mac_puskachi_e6b1_20261130


def _load_bb_mac():
    """Независимая проверка 01.12, С2: lib/bb_mac.py сверяется с SHA256SUMS_ПУСКАЧИ.txt ДО того, как он выполнится, и выполняются
    именно сверенные байты; кэши Python не пишутся и не читаются (лежащий рядом .pyc не используется); lib/ ищется ПОСЛЕ
    стандартной библиотеки (лишний lib/hashlib.py не подменит настоящий)."""
    sys.dont_write_bytecode = True
    sys.pycache_prefix = tempfile.mkdtemp(prefix='bbm_nopyc_')
    lib = os.path.join(KIT, 'lib')
    p = os.path.join(lib, 'bb_mac.py')
    want = None
    try:
        with open(os.path.join(HERE, LAUNCHER_SUMS), encoding='utf-8') as f:
            for line in f:
                m = re.fullmatch(r'([0-9a-f]{64})  lib/bb_mac\.py\n?', line)
                if m:
                    want = m.group(1)
        with open(p, 'rb') as f:
            data = f.read()
    except OSError as e:
        print('\n  СТОП: не прочитан код пускача (' + str(e) + '). Ничего не сделано.  ')
        sys.exit(4)
    if want is None or hashlib.sha256(data).hexdigest() != want:
        print('\n  СТОП: lib/bb_mac.py не равен bb_mission_031/' + LAUNCHER_SUMS + ' (или его там нет). Ничего не сделано.  ')
        sys.exit(4)
    if lib not in sys.path:
        sys.path.append(lib)
    have = sys.modules.get('bb_mac')
    if have is not None and os.path.realpath(getattr(have, '__file__', '') or '') == os.path.realpath(p):
        return have                                   # уже загружен из этого же файла (тесты)
    spec = importlib.util.spec_from_file_location('bb_mac', p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['bb_mac'] = mod
    exec(compile(data, p, 'exec'), mod.__dict__)      # именно сверенные байты
    return mod


bb = _load_bb_mac()

PKG_NAME = 'drone_pkg_bb_mission_031_e6b1_20261215'     # 15.12: bb_mission 0.3.1 (аудит 12-15.12: Б1/B-01 и др.)
PKG_DEFAULT = os.path.join(os.path.dirname(KIT), PKG_NAME)
LAUNCHER_FREE = ('bb_mission_031/' + LAUNCHER_SUMS, 'bb_mission_031/gates/BB_MISSION_PACKAGE.txt', 'bb_mission_031/gates/BB_MISSION_APPROVED.txt')
SAFETY = {'install': 'STOIT-MISSION', 'rollback': 'STOIT-OTKAT'}
STATE_TEXT = {'not_installed': 'НЕ СТОИТ', 'installed_same': 'СТОИТ, все файлы равны пакету',
              'installed_other_or_partial': 'СТОИТ ДРУГОЕ или не всё (строки BBM_FILE в журнале)'}
SUMS_FREE = ('SHA256SUMS.txt', 'gates/BB_MISSION_APPROVED.txt', 'gates/BB_MISSION_PACKAGE.txt')


# ---------------- решения (= lib/bb_mission_verdicts.ps1, без обращений к дрону) ----------------
def bbm_line(raw, prefix):
    """BBM-Line: первая строка «<префикс> <значение>», значение без пробелов по краям (.NET Trim)."""
    m = re.search(r'(?m)^' + re.escape(prefix) + r'(?: (.*))?\r?$', raw)
    return bb.net_trim(m.group(1) or '') if m else ''


def parse_check(raw, rc, want):
    """BBM-ParseCheck: состояние принимается, только если ssh вернул 0, сверка дошла до конца и назвала тот же MANIFEST."""
    r = {'Code': rc, 'Raw': raw, 'State': '', 'Done': bool(re.search(r'(?mi)^BBM_CHECK_DONE\s*$', raw))}
    states = re.findall(r'(?m)^BBM_STATE (\S+) manifest=([0-9a-f]{64})\s*$', raw)
    if rc == 0 and r['Done'] and len(states) == 1 and states[0][1] == want and states[0][0] in STATE_TEXT:
        r['State'] = states[0][0]
    return r


def server_ok(raw):
    return (bool(re.search(r'(?i)^active=active enabled=enabled$', bbm_line(raw, 'BBM_UNIT bb-mission.service')))
            and bool(re.search(r'(?i)^active=active enabled=enabled$', bbm_line(raw, 'BBM_UNIT bb-mission-student.socket')))
            and bbm_line(raw, 'BBM_HTTP_MAP_STATUS').startswith('{'))


def sandbox_ok(raw):
    return bool(re.search(r'(?i)student sandbox: OK', bbm_line(raw, 'BBM_SANDBOX')))


def _gate_dict(lines):
    """Строки «ключ=значение» (.NET Trim, пустые и # пропускаются); ответ (словарь, повторённые ключи). Повтор ключа - отказ (на Маке строже ПК)."""
    g, dup, seen = {}, [], set()
    for l in lines:
        t = bb.net_trim(l)
        if t == '' or t.startswith('#'):
            continue
        i = t.find('=')
        if i > 0:
            k = bb.net_trim(t[:i])
            if k.casefold() in seen:
                dup.append(k)
            seen.add(k.casefold())
            g[k] = bb.net_trim(t[i + 1:])
    return g, dup


def gate_problems(lines, drone, want, sums_sha, launch_sha):
    """BBM-GateProblems + ключ ПУСКАЧИ_МАК_SHA256 (код пускача Мака). Пусто = годится."""
    g, dup = _gate_dict(lines)
    why = []
    if dup:
        why.append('ключи повторяются: ' + ', '.join(dup))
    if g.get('ШАГ') != '61':
        why.append('ШАГ не 61')
    if g.get('ДРОН') != drone:
        why.append('ДРОН не ' + drone)
    if g.get('MANIFEST_SHA256') != want:
        why.append('MANIFEST_SHA256 не ' + want + ' (файлы для дрона изменились после разрешения или разрешение от другого пакета)')
    if g.get('ПАКЕТ_SHA256SUMS') != sums_sha:
        why.append('ПАКЕТ_SHA256SUMS не ' + sums_sha + ' (пакет изменился после разрешения: пускачи ПК, скрипты Pi или тесты)')
    if g.get('ПУСКАЧИ_МАК_SHA256') != launch_sha:
        why.append('ПУСКАЧИ_МАК_SHA256 не ' + launch_sha + ' (код пускача Мака изменился после разрешения)')
    if not g.get('СЛОВА_ВЛАДЕЛЬЦА'):
        why.append('пустые СЛОВА_ВЛАДЕЛЬЦА')
    if not g.get('НЕЗАВИСИМАЯ_ПРОВЕРКА'):
        why.append('пустая НЕЗАВИСИМАЯ_ПРОВЕРКА')
    if g.get('СОЗДАЛ') != 'чат 1':
        why.append('СОЗДАЛ не «чат 1»')
    return why


def pin_problems(lines, sums_sha, launch_sha):
    """BBM-PinProblems + ключ ПУСКАЧИ_МАК_SHA256. Пусто = годится."""
    g, dup = _gate_dict(lines)
    why = []
    if dup:
        why.append('ключи повторяются: ' + ', '.join(dup))
    if g.get('ПАКЕТ_SHA256SUMS') != sums_sha:
        why.append('ПАКЕТ_SHA256SUMS не ' + sums_sha + ' (пакет изменился после проверки или закрепление от другого пакета)')
    if g.get('ПУСКАЧИ_МАК_SHA256') != launch_sha:
        why.append('ПУСКАЧИ_МАК_SHA256 не ' + launch_sha + ' (код пускача Мака изменился после проверки)')
    if not g.get('НЕЗАВИСИМАЯ_ПРОВЕРКА'):
        why.append('пустая НЕЗАВИСИМАЯ_ПРОВЕРКА')
    if g.get('СОЗДАЛ') != 'чат 1':
        why.append('СОЗДАЛ не «чат 1»')
    return why


def install_verdict(irc, after):
    """BBM-InstallVerdict. irc - код шага с sudo (0 готово; 3 уже; 4 отказ; 5 не удалось и возвращено; 7 песочница; 13 не взведён?; 17 пароль)."""
    s_ok, sb_ok, st = server_ok(after['Raw']), sandbox_ok(after['Raw']), after['State']
    if irc == 0 and st == 'installed_same' and s_ok and sb_ok:
        return 0, 'DONE'
    if irc == 3 and st == 'installed_same':
        return 3, 'ALREADY'
    if irc == 13 and st == 'not_installed':
        return 4, 'REFUSED_NOT_DISARMED'
    if irc == 17 and st == 'not_installed':
        return 4, 'REFUSED_NO_SUDO'
    if irc == 4 and st == 'not_installed':
        return 4, 'REFUSED'
    if irc == 5 and st == 'not_installed':
        return 5, 'FAILED_AND_UNDONE'
    if irc in (7, 0) and st == 'installed_same' and s_ok and not sb_ok:
        return 7, 'INSTALLED_SANDBOX_NOT_OK'
    return 6, 'PARTIAL_OR_UNKNOWN'


def rollback_verdict(rrc, before_state, after):
    """BBM-RollbackVerdict. rrc: 0 готово; 4 отказ; 11 нечего; 13 не удалось убедиться, что не взведён; 17 пароль sudo."""
    port_free = bbm_line(after['Raw'], 'BBM_PORT_8766') == 'listeners=0'
    if rrc == 0 and after['State'] == 'not_installed' and port_free:
        return 0, 'DONE'
    if rrc in (4, 13, 17) and after['State'] != '' and after['State'] == before_state:
        return 4, 'REFUSED'
    return 6, 'PARTIAL_OR_UNKNOWN'


def sums_problems(root):
    """BBM-SumsProblems: пакет равен SHA256SUMS.txt; файлов вне списка нет (кроме work/, out/, двух файлов разрешений и кэша Python).
    На Маке строже: путь списка с «..» или от корня - отказ."""
    sums = os.path.join(root, 'SHA256SUMS.txt')
    if not os.path.isfile(sums):
        return ['нет файла SHA256SUMS.txt']
    bad, listed = [], {}
    for l in bb.read_lines(sums):
        if l == '':
            continue
        m = re.fullmatch(r'([0-9a-f]{64})  (.+)', l)
        if not m:
            bad.append('плохая строка: ' + l)
            continue
        rel = m.group(2)
        if rel.startswith('/') or '..' in rel.split('/') or '\\' in rel:
            bad.append('плохой путь: ' + rel)
            continue
        listed[rel] = m.group(1)
    for rel, sha in listed.items():
        p = os.path.join(root, rel)
        if not os.path.isfile(p):
            bad.append('нет файла ' + rel)
            continue
        if bb.sha256_file(p) != sha:
            bad.append('изменён ' + rel)
    for dirpath, dirs, files in os.walk(root):
        dirs.sort()
        for f in sorted(files):
            rel = os.path.relpath(os.path.join(dirpath, f), root).replace(os.sep, '/')
            # как -like '*/__pycache__/*' ПК (без учёта регистра). .DS_Store (Finder Мака) вне payload/ не считается: это не код и на дрон не идёт
            # (в payload/ он - лишний файл, отказ ниже, как на ПК)
            if (rel.startswith('work/') or rel.startswith('out/') or '/__pycache__/' in rel.lower() or rel in SUMS_FREE
                    or (f == '.DS_Store' and not rel.startswith('payload/'))):
                continue
            if rel not in listed:
                bad.append('нет в списке: ' + rel)
    return bad


def launcher_sums(kit=KIT):
    """Код пускача Мака равен SHA256SUMS_ПУСКАЧИ.txt (пути от корня mac_puskachi_e6b1_20261130). Ответ (расхождения, sha256 списка)."""
    p = os.path.join(kit, 'bb_mission_031', LAUNCHER_SUMS)
    if not os.path.isfile(p):
        return ['нет файла bb_mission_031/' + LAUNCHER_SUMS], ''
    bad, n = [], 0
    for l in bb.read_lines(p):
        if l == '':
            continue
        m = re.fullmatch(r'([0-9a-f]{64})  ([^\s\\]+)', l)
        if not m or '..' in m.group(2).split('/') or m.group(2).startswith('/'):
            bad.append('плохая строка: ' + l)
            continue
        f = os.path.join(kit, m.group(2))
        if not os.path.isfile(f):
            bad.append('нет файла ' + m.group(2))
        elif bb.sha256_file(f) != m.group(1):
            bad.append('изменён ' + m.group(2))
        n += 1
    if n < 5:
        bad.append('в ' + LAUNCHER_SUMS + ' слишком мало строк')
    listed = set(m.group(2) for m in (re.fullmatch(r'([0-9a-f]{64})  ([^\s\\]+)', l) for l in bb.read_lines(p)) if m)
    for dirpath, dirs, files in os.walk(os.path.join(kit, 'bb_mission_031')):          # С2: лишний файл в bb_mission/ - отказ
        dirs[:] = sorted(d for d in dirs if os.path.relpath(os.path.join(dirpath, d), kit) not in ('bb_mission_031/out', 'bb_mission_031/_aside'))
        for d in dirs:                                   # повторная проверка 01.12, Н7: os.walk не входит в папку-ссылку
            if os.path.islink(os.path.join(dirpath, d)):
                bad.append('ссылка ' + os.path.relpath(os.path.join(dirpath, d), kit).replace(os.sep, '/'))
        for f in sorted(files):
            rel = os.path.relpath(os.path.join(dirpath, f), kit).replace(os.sep, '/')
            if os.path.islink(os.path.join(dirpath, f)):
                bad.append('ссылка ' + rel)
            elif f != '.DS_Store' and rel not in listed and rel not in LAUNCHER_FREE:
                bad.append('лишний файл ' + rel)
    return bad, bb.sha256_file(p)


def pkg_version(pkg):
    try:
        t = bb.read_text(os.path.join(pkg, 'payload', 'opt', 'bb_mission', 'bb_mission', '__init__.py'))
    except OSError:
        return '?'
    m = re.search(r"(?m)^__version__ = '([0-9A-Za-z.+-]{1,20})'\s*$", t)
    return m.group(1) if m else '?'


def b64_lines(data):
    """[Convert]::ToBase64String(bytes, InsertLineBreaks) с CRLF -> LF: строки по 76 знаков, без перевода строки в конце."""
    s = base64.b64encode(data).decode('ascii')
    return '\n'.join(s[i:i + 76] for i in range(0, len(s), 76))


def utf16_len(s):
    return len(s.encode('utf-16-le')) // 2          # .NET String.Length


# ---------------- связь (в тестах подменяется) ----------------
class RealDrone:
    """Только из .command владельца / главного чата. Ключ дрона сверен (bb.ssh_ready), имя проверено (bb.test_drone)."""

    def __init__(self, ctx):
        self.ctx = ctx

    def connect(self, log, out, name):
        bb.ssh_ready(self.ctx, log)
        bb.test_drone(self.ctx, log, bb.new_out_file(out, name + '.host.txt'), bb.new_out_file(out, name + '.host.err.txt'))

    def run_script(self, gen, o, e, timeout_s):
        return bb.run_ssh(bb.ssh_opts() + [self.ctx.host, 'bash -s'], o, e, timeout_s, stdin_path=gen)

    def run_tty(self, remote):
        """Шаг с паролем sudo владельца: окно нужно (-t), оборванная связь не вешает его навсегда (ServerAliveCountMax=6, как $ttyOpts ПК)."""
        opts = [o for o in bb.ssh_opts() if o != '-T']
        opts = ['ServerAliveCountMax=6' if o == 'ServerAliveCountMax=3' else o for o in opts]
        return subprocess.run([bb.SSH, '-t'] + opts + [self.ctx.host, remote]).returncode

    def sleep(self, s):
        time.sleep(s)


# ---------------- сам пускач ----------------
def main(argv, t=None, pkg=None, drone=None, kit=None):
    mode = argv[0] if argv else ''
    if mode not in ('check', 'install', 'rollback', 'generate'):
        bb.stop('режим не check/install/rollback/generate: «' + mode + '». Ничего не сделано.', 4)
    safety = argv[argv.index('--safety') + 1] if '--safety' in argv and argv.index('--safety') + 1 < len(argv) else ''
    pkg = pkg or PKG_DEFAULT
    kit = kit or KIT
    gates = os.path.join(kit, 'bb_mission_031', 'gates')
    ctx = bb.Ctx()
    ctx.assert_all()
    out = bb.out_dir(HERE)
    if mode in SAFETY and safety != SAFETY[mode]:
        bb.stop('нет подтверждений (дрон стоит, не взведён, винты сняты; ' + ('ставить сервер заданий' if mode == 'install' else 'откат')
                + '). Запускайте только через ' + ('61_ustanovka' if mode == 'install' else '62_otkat') + '_bb_mission_031_e6b1.command. Ничего не сделано.', 4)
    t = t or bb.now()
    stamp = bb.stamp_now(t)
    name = 'bb_mission_' + mode + '_' + stamp
    log = bb.Log(bb.new_out_file(out, name + '.log'))

    def say(s):
        log.say(s)

    def verdict(kind):
        log.add('# VERDICT ' + kind)

    say(bb.iso(t) + ' ' + name + ' (пакет ' + os.path.basename(os.path.normpath(pkg)) + ', bb_mission ' + pkg_version(pkg) + ', дрон ' + ctx.name
        + '), Мак ' + bb.mac_name())

    # ---- пакет целиком: каждый файл как в SHA256SUMS.txt ----
    bad = sums_problems(pkg)
    if bad:
        log.fail('пакет не равен SHA256SUMS.txt: ' + '; '.join(bad[:6]) + '. Ничего не сделано.', 4)
    sums_sha = bb.sha256_file(os.path.join(pkg, 'SHA256SUMS.txt'))
    say('Пакет равен SHA256SUMS.txt. sha256 этого файла: ' + sums_sha)
    lbad, launch_sha = launcher_sums(kit)
    if lbad:
        log.fail('код пускача Мака не равен bb_mission_031/' + LAUNCHER_SUMS + ': ' + '; '.join(lbad[:6]) + '. Ничего не сделано.', 4)
    say('Код пускача Мака равен bb_mission_031/' + LAUNCHER_SUMS + '. sha256 этого файла: ' + launch_sha)

    # ---- файлы для дрона: каждый файл payload/ ровно как в payload/MANIFEST, лишних нет ----
    payload = os.path.join(pkg, 'payload')
    mpath = os.path.join(payload, 'MANIFEST')
    if not os.path.isfile(mpath):
        log.fail('нет файла ' + mpath, 4)
    mbytes = open(mpath, 'rb').read()
    if b'\r' in mbytes:
        log.fail('в payload/MANIFEST есть CR: файл испорчен. Ничего не сделано.', 4)
    want = bb.sha256_file(mpath)
    rows = []
    for l in mbytes.decode('ascii', errors='replace').split('\n'):
        if l == '':
            continue
        m = re.fullmatch(r'([0-9a-f]{64})  ([A-Za-z0-9_@./-]+)', l)
        if not m or '..' in m.group(2) or m.group(2).startswith('/'):
            log.fail('плохая строка в payload/MANIFEST: «' + l + '». Ничего не сделано.', 4)
        rows.append((m.group(1), m.group(2)))
    if len(rows) < 10:
        log.fail('в payload/MANIFEST слишком мало строк. Ничего не сделано.', 4)
    for sha, rel in rows:
        p = os.path.join(payload, rel)
        if not os.path.isfile(p):
            log.fail('нет файла пакета payload/' + rel + '. Ничего не сделано.', 4)
        got = bb.sha256_file(p)
        if got != sha:
            log.fail('файл пакета payload/' + rel + ' изменён: sha256 ' + got + ', в MANIFEST ' + sha + '. Ничего не сделано.', 4)
    known = set(r for _, r in rows)
    stray = []
    for dirpath, dirs, files in os.walk(payload):
        dirs.sort()
        for f in sorted(files):
            rel = os.path.relpath(os.path.join(dirpath, f), payload).replace(os.sep, '/')
            if rel != 'MANIFEST' and rel not in known:
                stray.append(rel)
    if stray:
        log.fail('в payload/ есть файлы, которых нет в MANIFEST: ' + ', '.join(stray) + '. Ничего не сделано.', 4)
    say('Файлы для дрона равны payload/MANIFEST: ' + str(len(rows)) + ' файлов. sha256 MANIFEST: ' + want)

    # ---- скрипты для Pi (как Fill / WriteGen ПК) ----
    def fill(tpl_rel, marks):
        tpl = os.path.join(pkg, tpl_rel)
        if not os.path.isfile(tpl):
            log.fail('нет файла ' + tpl, 4)
        text = bb.crlf_to_lf(bb.read_text(tpl))
        for mk, val in marks:
            if len(re.findall(r'(?m)^' + re.escape(mk) + r'\n', text)) != 1:
                log.fail('в ' + tpl_rel + ' нет ровно одной строки ' + mk, 4)
            text = text.replace(mk + '\n', val + '\n')
        if re.search(r'(?m)^#@@', text):
            log.fail('в ' + tpl_rel + ' осталась незаполненная метка', 4)
        return text

    def write_gen(suffix, text):
        p = bb.new_out_file(out, name + suffix)
        bb.write_new(p, text)
        return p

    table = '\n'.join(sha + '  ' + rel for sha, rel in rows)
    gen_check = write_gen('.check.generated.sh', fill('pi/bbm_check.sh', [('#@@WANT@@', 'WANT=' + want), ('#@@TABLE@@', table)]))
    gen_stage = None
    if mode in ('install', 'generate'):
        parts = []
        for sha, rel in rows + [(want, 'MANIFEST')]:
            parts.append("put '" + rel + "' '" + sha + "' << 'BBM_B64'\n" + b64_lines(open(os.path.join(payload, rel), 'rb').read()) + '\nBBM_B64\n')
        files = ''.join(parts).rstrip('\n')
        gen_stage = write_gen('.stage.generated.sh', fill('pi/bbm_stage.sh', [('#@@STAMP@@', 'STAMP=' + stamp), ('#@@WANT@@', 'WANT=' + want),
                                                                               ('#@@FILES@@', files)]))
    rb_text = bb.crlf_to_lf(bb.read_text(os.path.join(pkg, 'pi', 'bbm_rollback.sh')))
    if utf16_len(rb_text) > 9000:
        log.fail('pi/bbm_rollback.sh слишком велик для командной строки ssh', 4)
    if mode == 'generate':
        gen_rb = write_gen('.rollback.sh', rb_text)
        say('Режим generate: к дрону не обращался. Скрипты: ' + gen_check + ' ; ' + gen_stage + ' ; ' + gen_rb)
        say('STAMP=' + stamp + ' WANT=' + want)
        return 0

    # ---- закрепление пакета и кода пускача: для ЛЮБОГО обращения к дрону ----
    pin = os.path.join(gates, 'BB_MISSION_PACKAGE.txt')
    if not os.path.isfile(pin):
        log.fail('нет файла bb_mission_031/gates/BB_MISSION_PACKAGE.txt. Его пишет чат 1 после независимой проверки пакета и пускача (см. gates/README.md). '
                 'К дрону не обращался.', 4)
    why = pin_problems(bb.read_lines(pin), sums_sha, launch_sha)
    if why:
        log.fail('закрепление bb_mission_031/gates/BB_MISSION_PACKAGE.txt не годится: ' + '; '.join(why) + '. К дрону не обращался.', 4)
    say('Пакет и пускач те, что проверены и закреплены чатом 1 (bb_mission_031/gates/BB_MISSION_PACKAGE.txt).')

    # ---- разрешение (только установка) ----
    if mode == 'install':
        gate = os.path.join(gates, 'BB_MISSION_APPROVED.txt')
        if not os.path.isfile(gate):
            log.fail('нет разрешения bb_mission_031/gates/BB_MISSION_APPROVED.txt. Его пишет чат 1 только после «да» владельца на установку и независимой '
                     'проверки пакета. Ничего не сделано.', 4)
        gl = bb.read_lines(gate)
        why = gate_problems(gl, ctx.name, want, sums_sha, launch_sha)
        if why:
            log.fail('разрешение bb_mission_031/gates/BB_MISSION_APPROVED.txt не годится: ' + '; '.join(why) + '. Ничего не сделано.', 4)
        say('Разрешение принято: ' + ' | '.join(l for l in gl if re.match(r'^(ДАТА|СЛОВА_ВЛАДЕЛЬЦА|НЕЗАВИСИМАЯ_ПРОВЕРКА)=', l)))

    # ---- связь: именно bumblebee-e6b1 ----
    if mode in ('install', 'rollback'):
        bb.require_terminal(log)
    drone = drone or RealDrone(ctx)
    drone.connect(log, out, name)

    def run_check(tag):
        o = bb.new_out_file(out, name + '.' + tag + '.txt')
        e = bb.new_out_file(out, name + '.' + tag + '.err.txt')
        rc = drone.run_script(gen_check, o, e, 120)
        raw = bb.read_text(o) if os.path.exists(o) else ''
        log.add('--- сверка «' + tag + '», код ssh ' + str(rc) + ', вывод Pi: ' + o)
        for l in re.split(r'\r?\n', raw):
            if l.startswith('BBM_'):
                log.add(l)
        return parse_check(raw, rc, want)

    def show_check(r):
        raw = r['Raw']
        if r['State'] == '':
            say('  Сверка не дошла до конца (код ssh ' + str(r['Code']) + '). Подробности в журнале.')
            return
        say('  Сервер заданий на дроне: ' + STATE_TEXT[r['State']] + '.  Файлы: ' + bbm_line(raw, 'BBM_FILES'))
        say('  Службы: ' + bbm_line(raw, 'BBM_UNIT bb-mission.service') + ' | дверь песочницы: ' + bbm_line(raw, 'BBM_UNIT bb-mission-student.socket'))
        say('  Порт 8766: ' + bbm_line(raw, 'BBM_PORT_8766') + '.  Ответ сервера: ' + bbm_line(raw, 'BBM_HTTP_MAP_STATUS'))
        say('  Песочница (строка последнего старта сервера, со временем): ' + bbm_line(raw, 'BBM_SANDBOX'))
        say('  Дрон: взведён=' + bbm_line(raw, 'BBM_ARMED') + '; система: ' + bbm_line(raw, 'BBM_SYS'))
        det = [m.group(1)[:8] + ' (строк map_status: ' + m.group(2) + ')' for m in re.finditer(r'(?m)^BBM_DETECTOR (\S+) map_status_lines=(\d*)', raw)]
        say('  Детектор: ' + ' ; '.join(det) + '.  Если строк map_status 0 - детектор без правки «карта на лету»: сервер ему карту не отправит и взлёта '
            'из приложения не будет (так и задумано).')
        say('  drone.py: ' + bbm_line(raw, 'BBM_DRONE_PY'))

    if mode == 'check':
        say('Сверка (только чтение, до минуты) ...')
        r = run_check('check')
        show_check(r)
        if r['State'] == '':
            verdict('CHECK_FAILED')
            log.fail('сверка не выполнена (код ssh ' + str(r['Code']) + '). Файлы и службы дрона не менялись. Скажите Claude.', 4)
        verdict('CHECK ' + r['State'])
        say('Готово (файлы и службы дрона не менялись). Журнал: ' + log.path)
        return 0

    say('Шаг 1. Сверка до изменений (только чтение) ...')
    before = run_check('before')
    show_check(before)
    if before['State'] == '':
        log.fail('сверка не выполнена (код ssh ' + str(before['Code']) + '). Ничего не сделано. Скажите Claude.', 4)

    if mode == 'install':
        if before['State'] == 'installed_same':
            verdict('ALREADY')
            say('Ничего не сделано: этот пакет уже стоит. Журнал: ' + log.path)
            return 3
        if before['State'] != 'not_installed':
            log.fail('на дроне уже есть части сервера заданий (другая версия или не всё). Сначала 62_otkat_bb_mission_031_e6b1.command. Ничего не сделано.', 4)
        say('Шаг 2. Проверки и файлы пакета в новую папку ~/bb_stage на дроне (без sudo, около 10 секунд) ...')
        so = bb.new_out_file(out, name + '.stage.txt')
        se = bb.new_out_file(out, name + '.stage.err.txt')
        src = drone.run_script(gen_stage, so, se, 180)
        sraw = bb.read_text(so) if os.path.exists(so) else ''
        for l in re.split(r'\r?\n', sraw):
            if l.startswith('BBM_'):
                say('  ' + l)
        if src != 0 or not re.search(r'(?mi)^BBM_STAGE_OK ' + stamp + ' ' + want + ' files=' + str(len(rows) + 1) + r'\s*$', sraw):
            verdict('REFUSED_AT_STAGE')
            extra = (' В домашней папке дрона осталась новая папка ~/bb_stage/bb_mission_' + stamp + ': она ни на что не влияет.'
                     if re.search(r'(?mi)^BBM_BEGIN_CHANGES', sraw) else '')
            log.fail('шаг 2 не прошёл (код ssh ' + str(src) + ', строка BBM_STOP выше; 13 - не удалось убедиться, что дрон не взведён). Службы и /opt на '
                     'дроне не менялись.' + extra + ' Скажите Claude.', 4)
        say('Шаг 3. Установка. Сейчас дрон спросит пароль sudo - введите его в этом окне (символы не видны). Около минуты, окно не закрывать.')
        irc = drone.run_tty('bash /home/lb/bb_stage/bb_mission_' + stamp + '/bbm_install.sh ' + stamp + ' ' + want)
        say('Код шага 3: ' + str(irc))
        say('Шаг 4. Сверка после установки (только чтение) ...')
        drone.sleep(3)
        after = run_check('after')
        show_check(after)
        code, kind = install_verdict(irc, after)
        verdict(kind)
        if kind == 'DONE':
            bb.banner('Готово: сервер заданий стоит и отвечает на порту 8766, файлы сверены, песочница прошла свою проверку при старте сервера.')
            say('Дальше: скажите Claude. Откат - 62_otkat_bb_mission_031_e6b1.command.')
        elif kind == 'ALREADY':
            say('Ничего не сделано: этот пакет уже стоит.')
        elif kind == 'REFUSED_NOT_DISARMED':
            bb.banner('СТОП: не удалось убедиться, что дрон не взведён. Службы и /opt на дроне не менялись. Скажите Claude.', ok=False)
        elif kind == 'REFUSED_NO_SUDO':
            bb.banner('СТОП: пароль sudo не принят. Службы и /opt на дроне не менялись. Можно запустить 61 ещё раз.', ok=False)
        elif kind == 'REFUSED':
            bb.banner('СТОП: установка отказалась до изменений. Службы и /opt на дроне не менялись. Скажите Claude.', ok=False)
        elif kind == 'FAILED_AND_UNDONE':
            bb.banner('СТОП: установка не удалась, всё поставленное убрано в /var/backups/bb_mission_install_.../undone на дроне. Дрон как до установки. '
                      'Скажите Claude.', ok=False)
        elif kind == 'INSTALLED_SANDBOX_NOT_OK':
            bb.banner('ВНИМАНИЕ: сервер стоит и отвечает, но песочница для программ НЕ прошла проверку. Взлёта из приложения не будет (сервер откажет). '
                      'Скажите Claude. Откат - 62.', ok=False)
        else:
            bb.banner('СТОП: итог установки неизвестен или она сделана не до конца. Ничего не запускать, скажите Claude. Вернуть всё: '
                      '62_otkat_bb_mission_031_e6b1.command.', ok=False)
        say('Итог: ' + kind + '. Журнал: ' + log.path)
        return code

    # ---- rollback ----
    if before['State'] == 'not_installed':
        verdict('NOTHING_TO_ROLL_BACK')
        say('Ничего не сделано: сервера заданий на дроне нет. Журнал: ' + log.path)
        return 3
    say('Шаг 2. Откат. Сейчас дрон спросит пароль sudo - введите его в этом окне (символы не видны). До двух минут, окно не закрывать.')
    b64 = base64.b64encode(rb_text.encode('utf-8')).decode('ascii')
    rrc = drone.run_tty('bash -c "$(echo ' + b64 + ' | base64 -d)" _ ' + stamp)
    say('Код шага 2: ' + str(rrc))
    say('Шаг 3. Сверка после отката (только чтение) ...')
    drone.sleep(2)
    after = run_check('after')
    show_check(after)
    code, kind = rollback_verdict(rrc, before['State'], after)
    verdict(kind)
    if kind == 'DONE':
        bb.banner('Готово: сервер заданий снят. Файлы перенесены на дроне в /var/backups/bb_mission_rollback_' + stamp + ', данные (карты, журналы) '
                  'остались в /var/lib/bb_mission.')
    elif kind == 'REFUSED':
        bb.banner('СТОП: откат отказался до изменений (код ' + str(rrc) + ': 13 - не удалось убедиться, что дрон не взведён, для этого должен работать '
                  'стек; 17 - пароль sudo не принят; 4 - отказ). На дроне ничего не менялось. Скажите Claude.', ok=False)
    else:
        bb.banner('СТОП: итог отката неизвестен или он сделан не до конца. Скажите Claude.', ok=False)
    say('Итог: ' + kind + '. Журнал: ' + log.path)
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
