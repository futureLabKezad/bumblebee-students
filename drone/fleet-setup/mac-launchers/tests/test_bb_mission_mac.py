# -*- coding: utf-8 -*-
"""test_bb_mission_mac.py (Claude, чат GCS на Маке, 01.12.2026): тесты пускачей Мака bb_mission (папка bb_mission/: 60, 61, 62, 80).
К дрону не подключается: ни ssh, ни сети (связь подменена ненастоящим дроном, отвечающим записанными выводами Pi).
Запуск на Маке:  /usr/bin/python3 -I tests/test_bb_mission_mac.py      (из корня mac_puskachi_e6b1_20261130; песочница - копия папки во временной папке)

Главное - сверка с тем, что делал ПК (run_bb_mission.ps1):
  * скрипты для Pi БАЙТ В БАЙТ: v5 (настоящая установка на e6b1 27.11: скрипт установки 314 КБ и 4 скрипта сверки) и 0.3.0 (генерация ПК 30.11 09:47,
    tests/golden_bbm/pc_030_gen_094739: установка, сверка, откат; файлы payload той минуты восстановлены из самого эталона);
  * вердикты и строки журнала = журналы ПК: 3 настоящие сверки 60 и настоящая установка 61 на e6b1 27.11 (те же выводы Pi -> те же строки и # VERDICT);
  * таблица решений = tests/test_launcher_verdicts.ps1 ПК (все случаи) + ключ ПУСКАЧИ_МАК_SHA256 и повтор ключа (на Маке строже).
"""
import base64
import datetime
import glob
import hashlib
import importlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import warnings
from contextlib import redirect_stdout

warnings.simplefilter('ignore', ResourceWarning)      # файлы читаются коротко open(...).read(): не шум в выводе

TESTS = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(TESTS)
LOCAL = os.environ.get('BB_TEST_LOCAL') or os.path.dirname(SRC)
V5 = os.path.join(LOCAL, 'drone_pkg_bb_mission_e6b1_v5_20261126')
PKG030 = os.path.join(LOCAL, 'drone_pkg_bb_mission_030_e6b1_mac_20261204')      # 04.12: текущий пакет (чтение «взведён» в pi/ исправлено)
PKG1201 = os.path.join(LOCAL, 'drone_pkg_bb_mission_030_e6b1_mac_20261201')     # 01.12: pi/ = шаблоны ПК 30.11 (для эталона ПК 09:47)
assert os.path.isdir(V5) and os.path.isdir(PKG030) and os.path.isdir(PKG1201), 'нет пакетов рядом: задайте BB_TEST_LOCAL'
GOLD030 = os.path.join(TESTS, 'golden_bbm', 'pc_030_gen_094739')
SB = tempfile.mkdtemp(prefix='mac bbm sb ')          # с пробелом в пути, как у папки проекта
ROOT = os.path.join(SB, 'pkg')
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns('tests', 'out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens', '_aside'))
os.symlink(PKG030, os.path.join(SB, os.path.basename(PKG030)))      # ../../<пакет> от bb_mission/ песочницы (для .command)
for d in ('bb_mission/out', 'out'):
    os.makedirs(os.path.join(ROOT, d), exist_ok=True)
sys.path.insert(0, os.path.join(ROOT, 'lib'))
sys.path.insert(0, os.path.join(ROOT, 'bb_mission'))
bb = importlib.import_module('bb_mac')
rbm = importlib.import_module('run_bb_mission')
rfm = importlib.import_module('run_flights_measure')
GATES = os.path.join(ROOT, 'bb_mission', 'gates')
V5_SUMS = '3577122b389497a2cfc461a87725fecd6480c47ac281aebd021721e75f540eed'
V5_WANT = '8b478b8aeeadd9701f814884eb3b9eeb86c2478aad3856c615178375bdc7a6f1'
N = [0]


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def fresh_out():
    N[0] += 1
    d = os.path.join(SB, 'out_%03d' % N[0])
    os.makedirs(d)
    return d


def ts(s):
    return datetime.datetime.strptime(s, '%Y%m%d_%H%M%S')


def launch_sha():
    return bb.sha256_file(os.path.join(ROOT, 'bb_mission', 'SHA256SUMS_ПУСКАЧИ.txt'))


def put(p, text):
    if os.path.lexists(p):                       # в сторону ВНЕ папки пускача: лишний файл в bb_mission/ - отказ (С2)
        os.replace(p, os.path.join(SB, os.path.basename(p) + '.aside_%d' % N[0]))
        N[0] += 1
    if text is not None:
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)


def pin(sums=V5_SUMS, **ov):
    g = {'ПАКЕТ_SHA256SUMS': sums, 'ПУСКАЧИ_МАК_SHA256': launch_sha(), 'НЕЗАВИСИМАЯ_ПРОВЕРКА': 'тест', 'ДАТА': '01.12.2026', 'СОЗДАЛ': 'чат 1'}
    g.update(ov)
    put(os.path.join(GATES, 'BB_MISSION_PACKAGE.txt'), ''.join('%s=%s\n' % (k, v) for k, v in g.items() if v is not None))


def v5_gate(extra=''):
    """настоящее разрешение 61 ПК 27.11 (v5) + ключ кода пускача Мака."""
    t = open(os.path.join(V5, 'gates', 'BB_MISSION_APPROVED.txt'), encoding='utf-8-sig').read().replace('\r\n', '\n')
    put(os.path.join(GATES, 'BB_MISSION_APPROVED.txt'), t.rstrip('\n') + '\nПУСКАЧИ_МАК_SHA256=' + launch_sha() + '\n' + extra)


class FakeDrone:
    """Ненастоящий дрон: ответы run_script по очереди (код, вывод Pi), код шагов с паролем; запоминает, что ему послали."""

    def __init__(self, scripts=(), tty=(), connect_fail=None):
        self.scripts, self.tty, self.connect_fail = list(scripts), list(tty), connect_fail
        self.sent, self.tty_cmds, self.slept, self.connected = [], [], [], False

    def connect(self, log, out, name):
        if self.connect_fail:
            log.fail(self.connect_fail, 4)
        self.connected = True

    def run_script(self, gen, o, e, timeout_s):
        self.sent.append((gen, open(gen, 'rb').read(), timeout_s))
        rc, raw = self.scripts.pop(0)
        with open(o, 'w', encoding='utf-8', newline='') as f:
            f.write(raw)
        open(e, 'w').close()
        return rc

    def run_tty(self, remote):
        self.tty_cmds.append(remote)
        return self.tty.pop(0)

    def sleep(self, s):
        self.slept.append(s)


def call(argv, t=None, pkg=V5, drone=None, terminal=True, mod=None):
    """main() в песочнице; ответ (код, журнал, папка out, вывод)."""
    out = fresh_out()
    os.environ['BB_KIT_OUT'] = out
    buf = io.StringIO()
    keep = bb.require_terminal
    if terminal:
        bb.require_terminal = lambda log: None
    try:
        with redirect_stdout(buf):
            if mod is rfm:
                code = rfm.main(argv, t=t, drone=drone, kit=ROOT)
            else:
                code = rbm.main(argv, t=t, pkg=pkg, drone=drone, kit=ROOT)
    except SystemExit as e:
        code = e.code
    finally:
        bb.require_terminal = keep
        del os.environ['BB_KIT_OUT']
    logs = sorted(glob.glob(os.path.join(out, '*.log')))
    log = open(logs[-1], encoding='utf-8').read() if logs else ''
    return code, log, out, buf.getvalue()


def gen(out, suffix):
    g = glob.glob(os.path.join(out, '*' + suffix))
    return open(g[0], 'rb').read() if len(g) == 1 else None


def pc_log(name):
    return open(os.path.join(V5, 'out', name), encoding='utf-8-sig').read().replace('\r\n', '\n')


def v5_raw(name):
    return open(os.path.join(V5, 'out', name), encoding='utf-8').read()


# строки журнала, которые зависят от ПК/Мака, путей и поиска дрона (всё остальное должно совпасть с журналом ПК)
SKIP = re.compile(r'^(﻿?\d{4}-\d\d-\d\dT|Пакет равен|Код пускача Мака|Файлы для дрона равны|Пакет тот, что|Пакет и пускач те|Ищу третий|На связи|Проверяю, что|'
                  r'--- сверка|Готово \(файлы|Итог: |Дальше: )')


def comparable(text):
    return [l for l in text.replace('\r\n', '\n').split('\n') if l and not SKIP.match(l)]


def reconstruct_030(dest):
    """Пакет 0.3.0 той минуты, когда ПК писал эталон 09:47: копия пакета Мака, payload - из скрипта установки эталона, SHA256SUMS - заново."""
    shutil.copytree(PKG1201, dest, ignore=shutil.ignore_patterns('work', 'out', '__pycache__'))      # шаблоны pi/ - как у ПК 09:47
    st = open(os.path.join(GOLD030, 'bb_mission_generate_20261130_094740.stage.generated.sh'), encoding='utf-8').read()
    blocks = re.findall(r"(?m)^put '([^']+)' '([0-9a-f]{64})' << 'BBM_B64'\n(.*?)\nBBM_B64$", st, re.S)
    assert len(blocks) == 24, len(blocks)
    shutil.rmtree(os.path.join(dest, 'payload'))
    for rel, sha, b64 in blocks:
        data = base64.b64decode(b64.replace('\n', ''))
        assert sha_bytes(data) == sha, rel
        p = os.path.join(dest, 'payload', rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(data)
    spec = importlib.util.spec_from_file_location('ms_' + str(N[0]), os.path.join(dest, 'tools', 'make_sums.py'))
    ms = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ms)
    ms.ROOT, ms.OUT = dest, os.path.join(dest, 'SHA256SUMS.txt')
    t, n = ms.text()
    with open(ms.OUT, 'wb') as f:
        f.write(t)
    return sha_bytes(t)


# ============================== A. скрипты для Pi байт в байт ==============================
class A_Generation(unittest.TestCase):
    def test_v5_package_is_the_installed_one(self):
        self.assertEqual(bb.sha256_file(os.path.join(V5, 'SHA256SUMS.txt')), V5_SUMS)
        self.assertEqual(rbm.sums_problems(V5), [])

    def test_v5_install_stage_and_check_byte_for_byte(self):
        code, log, out, _ = call(['generate'], t=ts('20261127_091806'))
        self.assertEqual(code, 0, log)
        self.assertEqual(gen(out, '.stage.generated.sh'), open(os.path.join(V5, 'out', 'bb_mission_install_20261127_091806.stage.generated.sh'), 'rb').read())
        chk = gen(out, '.check.generated.sh')
        for n in ('install_20261127_091806', 'check_20261127_090547', 'check_20261127_091928', 'check_20261127_094423'):
            self.assertEqual(chk, open(os.path.join(V5, 'out', 'bb_mission_' + n + '.check.generated.sh'), 'rb').read(), n)
        self.assertIn('STAMP=20261127_091806 WANT=' + V5_WANT, log)
        self.assertIn('Файлы для дрона равны payload/MANIFEST: 22 файлов. sha256 MANIFEST: ' + V5_WANT, log)

    def test_030_pc_generation_byte_for_byte(self):
        d = os.path.join(SB, 'rec030_%d' % N[0])
        reconstruct_030(d)
        code, log, out, _ = call(['generate'], t=ts('20261130_094740'), pkg=d)
        self.assertEqual(code, 0, log)
        for suf in ('.stage.generated.sh', '.check.generated.sh', '.rollback.sh'):
            self.assertEqual(gen(out, suf), open(os.path.join(GOLD030, 'bb_mission_generate_20261130_094740' + suf), 'rb').read(), suf)
        pc = open(os.path.join(GOLD030, 'bb_mission_generate_20261130_094740.log'), encoding='utf-8-sig').read()
        self.assertIn('STAMP=20261130_094740 WANT=eec03a798f118fdbe896cd640879bcce3d5f8fdd4ed60d22bd4bb4452aa43487', pc)
        self.assertIn('STAMP=20261130_094740 WANT=eec03a798f118fdbe896cd640879bcce3d5f8fdd4ed60d22bd4bb4452aa43487', log)
        self.assertIn('23 файлов', log)

    def test_base64_lines_like_dotnet(self):
        for n in (0, 1, 56, 57, 58, 114, 1000):
            data = bytes(range(256)) * 4
            s = rbm.b64_lines(data[:n])
            self.assertTrue(all(len(l) <= 76 for l in s.split('\n')))
            self.assertFalse(s.endswith('\n'))
            self.assertEqual(base64.b64decode(s.replace('\n', '')), data[:n])
        self.assertEqual(rbm.b64_lines(b''), '')
        self.assertEqual(len(rbm.b64_lines(b'x' * 57).split('\n')), 1)      # 57 байт = 76 знаков: одна строка, как InsertLineBreaks
        self.assertEqual(len(rbm.b64_lines(b'x' * 58).split('\n')), 2)

    def test_04_12_only_the_armed_read_differs_and_the_payload_is_the_same(self):
        """04.12: новый пакет = пакет 01.12 (стоит на e6b1 с 10:17), кроме чтения «взведён» в pi/: MANIFEST тот же, скрипт подготовки
        отличается только этими строками, файлы для дрона в нём - те же байты"""
        self.assertEqual(bb.sha256_file(os.path.join(PKG030, 'payload', 'MANIFEST')), '0bd7b134688d65e099407ca82913d9c46026c174a9c23998f1ccf55583659e5c')
        self.assertEqual(bb.sha256_file(os.path.join(PKG1201, 'payload', 'MANIFEST')), '0bd7b134688d65e099407ca82913d9c46026c174a9c23998f1ccf55583659e5c')
        t = ts('20261204_120000')
        outs = {}
        for pk in (PKG1201, PKG030):
            code, log, out, _ = call(['generate'], t=t, pkg=pk)
            self.assertEqual(code, 0, log)
            outs[pk] = {suf: gen(out, suf).decode('utf-8') for suf in ('.check.generated.sh', '.stage.generated.sh', '.rollback.sh')}
        import difflib
        new_lines = {'    ra=$( (. /etc/profile.d/bumblebee-ros.sh; . /opt/ros/jazzy/setup.bash; timeout 10 ros2 topic echo --once --field armed '
                     "/mavros/state) < /dev/null 2> /dev/null | tr -d ' \\r' | tr 'A-Z' 'a-z')",
                     "    a=$(printf '%s\\n' \"$ra\" | grep -m1 -xE 'true|false')",
                     '    [ -n "$a" ] || a=unknown',
                     '    [ "$a" = false ] || echo "BBM_ARMED_RAW [$(printf \'%s\' \"$ra\" | head -c 120 | LC_ALL=C tr -c \'[:print:]\\n\' \'?\' | tr \'\\n\' \'|\')]"'}
        old_line = ('    a=$( (. /etc/profile.d/bumblebee-ros.sh; . /opt/ros/jazzy/setup.bash; timeout 10 ros2 topic echo --once --field armed '
                    "/mavros/state) < /dev/null 2> /dev/null | head -1 | tr -d ' \\r' | tr 'A-Z' 'a-z')")
        for suf in ('.check.generated.sh', '.stage.generated.sh', '.rollback.sh'):
            a, b = outs[PKG1201][suf].split('\n'), outs[PKG030][suf].split('\n')
            removed = [l[1:] for l in difflib.unified_diff(a, b, lineterm='', n=0) if l.startswith('-') and not l.startswith('---')]
            added = [l[1:] for l in difflib.unified_diff(a, b, lineterm='', n=0) if l.startswith('+') and not l.startswith('+++')]
            self.assertEqual(removed, [old_line], suf)
            self.assertTrue(added and all(l in new_lines or l.startswith('    # ') for l in added), (suf, added))
            self.assertEqual(len([l for l in added if l.startswith('    # BBM_ARMED_READ')]), 1, suf)

    def test_current_030_package_generates(self):
        code, log, out, _ = call(['generate'], t=ts('20261201_120000'), pkg=PKG030)
        self.assertEqual(code, 0, log)
        self.assertIn('bb_mission 0.3.0', log)
        m = open(os.path.join(PKG030, 'payload', 'MANIFEST'), 'rb').read()
        st = gen(out, '.stage.generated.sh').decode('utf-8')
        self.assertIn('WANT=' + sha_bytes(m), st)
        self.assertEqual(st.count("<< 'BBM_B64'"), m.count(b'\n') + 1)
        self.assertNotIn('#@@', st)


# ============================== B. вердикты = журналы ПК ==============================
class B_PcLogs(unittest.TestCase):
    def setUp(self):
        pin()

    def test_three_real_checks_of_27_11(self):
        for st in ('090547', '091928', '094423'):
            raw = v5_raw('bb_mission_check_20261127_' + st + '.check.txt')
            fd = FakeDrone(scripts=[(0, raw)])
            code, log, out, _ = call(['check'], t=ts('20261127_' + st), drone=fd)
            self.assertEqual(code, 0, log)
            self.assertEqual(comparable(log), comparable(pc_log('bb_mission_check_20261127_' + st + '.log')), st)
            self.assertEqual(len(fd.sent), 1)
            self.assertEqual(fd.sent[0][2], 120)

    def test_the_real_install_of_27_11(self):
        v5_gate()
        before = v5_raw('bb_mission_install_20261127_091806.before.txt')
        stage = v5_raw('bb_mission_install_20261127_091806.stage.txt')
        after = v5_raw('bb_mission_install_20261127_091806.after.txt')
        fd = FakeDrone(scripts=[(0, before), (0, stage), (0, after)], tty=[0])
        code, log, out, so = call(['install', '--safety', 'STOIT-MISSION'], t=ts('20261127_091806'), drone=fd)
        self.assertEqual(code, 0, log)
        mine, pc = comparable(log), comparable(pc_log('bb_mission_install_20261127_091806.log'))
        self.assertEqual(mine, pc)
        self.assertIn('# VERDICT DONE', mine)
        self.assertEqual(fd.tty_cmds, ['bash /home/lb/bb_stage/bb_mission_20261127_091806/bbm_install.sh 20261127_091806 ' + V5_WANT])
        self.assertEqual(fd.sent[1][1], open(os.path.join(V5, 'out', 'bb_mission_install_20261127_091806.stage.generated.sh'), 'rb').read())
        self.assertEqual(fd.slept, [3])
        self.assertIn('Готово: сервер заданий стоит', so)


# ============================== C. таблица решений (= test_launcher_verdicts.ps1 ПК) ==============================
W = 'a' * 64
S = 'c' * 64
L = 'e' * 64


def raw(state, server='active=active enabled=enabled', door='active=active enabled=enabled', http='{"active": null}',
        sandbox='2026-11-23 10:00:02 student sandbox: OK (another user, no network)', port='listeners=1', want=W):
    return '\n'.join(['BBM_HOST bumblebee-e6b1', 'BBM_UNIT bb-mission.service ' + server, 'BBM_UNIT bb-mission-student.socket ' + door,
                      'BBM_PORT_8766 ' + port, 'BBM_HTTP_MAP_STATUS ' + http, 'BBM_SANDBOX ' + sandbox, 'BBM_STATE %s manifest=%s' % (state, want),
                      'BBM_CHECK_DONE']) + '\n'


def parsed(r, rc=0):
    return rbm.parse_check(r, rc, W)


class C_Verdicts(unittest.TestCase):
    def test_check(self):
        self.assertEqual(parsed(raw('installed_same'))['State'], 'installed_same')
        self.assertEqual(parsed(raw('installed_same'), 255)['State'], '')
        self.assertEqual(parsed(raw('installed_same').replace('BBM_CHECK_DONE', ''))['State'], '')
        self.assertEqual(parsed(raw('installed_same', want='b' * 64))['State'], '')
        self.assertEqual(parsed(raw('something_else'))['State'], '')
        self.assertEqual(parsed(raw('not_installed') + 'BBM_STATE installed_same manifest=%s\n' % W)['State'], '')
        self.assertEqual(parsed('BBM_JOURNAL x BBM_STATE installed_same manifest=%s\n' % W + raw('not_installed'))['State'], 'not_installed')
        self.assertEqual(rbm.bbm_line(raw('installed_same', sandbox='x'), 'BBM_SANDBOX'), 'x')
        self.assertEqual(rbm.bbm_line('BBM_FILES_OK 20\nBBM_FILE absent /x\n', 'BBM_FILES'), '')
        self.assertEqual(rbm.bbm_line('BBM_FILES same=1 \r\n', 'BBM_FILES'), 'same=1')
        self.assertEqual(parsed(raw('installed_same').replace('BBM_CHECK_DONE', 'bbm_check_done'))['State'], 'installed_same')   # -match ПК без регистра

    def test_install(self):
        v = lambda irc, r, rc=0: rbm.install_verdict(irc, parsed(r, rc))
        self.assertEqual(v(0, raw('installed_same')), (0, 'DONE'))
        for r in (raw('installed_same', server='active=failed enabled=enabled'), raw('installed_same', server='active=active enabled=disabled'),
                  raw('installed_same', door='active=inactive enabled=enabled'), raw('installed_same', http='no answer: URLError'),
                  raw('installed_other_or_partial'), raw('not_installed')):
            self.assertEqual(v(0, r), (6, 'PARTIAL_OR_UNKNOWN'))
        self.assertEqual(v(0, raw('installed_same'), 255)[1], 'PARTIAL_OR_UNKNOWN')
        self.assertEqual(v(0, raw('installed_same', sandbox='student sandbox: the sandbox runs as the same user'))[1], 'INSTALLED_SANDBOX_NOT_OK')
        self.assertEqual(v(7, raw('installed_same', sandbox=''))[0], 7)
        self.assertEqual(v(7, raw('installed_same'))[1], 'PARTIAL_OR_UNKNOWN')
        self.assertEqual(v(3, raw('installed_same'))[1], 'ALREADY')
        self.assertEqual(v(13, raw('not_installed'))[1], 'REFUSED_NOT_DISARMED')
        self.assertEqual(v(17, raw('not_installed'))[1], 'REFUSED_NO_SUDO')
        self.assertEqual(v(4, raw('not_installed'))[0], 4)
        self.assertEqual(v(5, raw('not_installed'))[1], 'FAILED_AND_UNDONE')
        self.assertEqual(v(5, raw('installed_other_or_partial'))[0], 6)
        self.assertEqual(v(13, raw('installed_other_or_partial'))[0], 6)
        self.assertEqual(v(255, raw('not_installed'))[0], 6)
        self.assertEqual(v(6, raw('installed_other_or_partial'))[0], 6)
        self.assertEqual(v(0, raw('installed_same', server='ACTIVE=ACTIVE ENABLED=ENABLED'))[1], 'DONE')     # -match ПК без регистра
        # М2 (независимая проверка 01.12): коды отказа без «ничего не стоит» после шага - итог неизвестен, не «не менялось»
        self.assertEqual(v(3, raw('not_installed'))[0], 6)
        self.assertEqual(v(3, raw('installed_other_or_partial'))[0], 6)
        self.assertEqual(v(17, raw('installed_other_or_partial'))[0], 6)
        self.assertEqual(v(4, raw('installed_other_or_partial'))[0], 6)
        self.assertEqual(v(4, raw('installed_same'))[0], 6)
        self.assertEqual(v(0, raw('installed_same', sandbox='2026-11-23 STUDENT SANDBOX: ok'))[1], 'DONE')    # -match ПК без регистра

    def test_rollback(self):
        v = lambda rrc, before, r, rc=0: rbm.rollback_verdict(rrc, before, parsed(r, rc))
        self.assertEqual(v(0, 'installed_same', raw('not_installed', port='listeners=0')), (0, 'DONE'))
        self.assertEqual(v(0, 'installed_same', raw('not_installed', port='listeners=1'))[0], 6)
        self.assertEqual(v(0, 'installed_same', raw('installed_other_or_partial', port='listeners=0'))[0], 6)
        self.assertEqual(v(13, 'installed_same', raw('installed_same'))[1], 'REFUSED')
        self.assertEqual(v(17, 'installed_same', raw('installed_same'))[1], 'REFUSED')
        self.assertEqual(v(13, 'installed_same', raw('installed_other_or_partial'))[0], 6)
        self.assertEqual(v(13, 'installed_same', raw('installed_same'), 255)[0], 6)
        self.assertEqual(v(255, 'installed_same', raw('installed_same'))[0], 6)

    GOOD = ['ШАГ=61', 'ДАТА=23.11.2026 12:00', 'ДРОН=bumblebee-e6b1', 'MANIFEST_SHA256=' + W, 'ПАКЕТ_SHA256SUMS=' + S, 'ПУСКАЧИ_МАК_SHA256=' + L,
            'СЛОВА_ВЛАДЕЛЬЦА=да', 'НЕЗАВИСИМАЯ_ПРОВЕРКА=review\\REVIEW.md', 'СОЗДАЛ=чат 1']

    def gate(self, lines):
        return rbm.gate_problems(lines, 'bumblebee-e6b1', W, S, L)

    def test_approval(self):
        self.assertEqual(self.gate(self.GOOD), [])
        for frm, to in (('ШАГ=61', 'ШАГ=62'), ('ДРОН=bumblebee-e6b1', 'ДРОН=bumblebee-20ec'), ('ДРОН=bumblebee-e6b1', 'ДРОН=bumblebee-2503'),
                        ('MANIFEST_SHA256=' + W, 'MANIFEST_SHA256=' + 'd' * 64), ('ПАКЕТ_SHA256SUMS=' + S, 'ПАКЕТ_SHA256SUMS=' + 'd' * 64),
                        ('ПУСКАЧИ_МАК_SHA256=' + L, 'ПУСКАЧИ_МАК_SHA256=' + 'd' * 64), ('СЛОВА_ВЛАДЕЛЬЦА=да', 'СЛОВА_ВЛАДЕЛЬЦА='),
                        ('НЕЗАВИСИМАЯ_ПРОВЕРКА=review\\REVIEW.md', '#НЕЗАВИСИМАЯ_ПРОВЕРКА=review\\REVIEW.md'), ('СОЗДАЛ=чат 1', 'СОЗДАЛ=GCS'),
                        ('ДРОН=bumblebee-e6b1', 'ДРОН=BUMBLEBEE-E6B1'), ('MANIFEST_SHA256=' + W, 'MANIFEST_SHA256=' + W.upper())):
            self.assertEqual(len(self.gate([to if l == frm else l for l in self.GOOD])), 1, to)
        self.assertGreaterEqual(len(self.gate([])), 6)
        self.assertEqual(len(self.gate(self.GOOD + ['шаг=62'])), 1)                  # повтор ключа (другой регистр) - отказ (на Маке строже)
        self.assertEqual(self.gate(['﻿' + self.GOOD[0]] + self.GOOD[1:]), ['ШАГ не 61'])   # метка BOM - не пробел

    def test_pin(self):
        good = ['ПАКЕТ_SHA256SUMS=' + S, 'ПУСКАЧИ_МАК_SHA256=' + L, 'НЕЗАВИСИМАЯ_ПРОВЕРКА=review\\REVIEW3.md', 'ДАТА=23.11.2026', 'СОЗДАЛ=чат 1']
        self.assertEqual(rbm.pin_problems(good, S, L), [])
        self.assertEqual(len(rbm.pin_problems(good, 'd' * 64, L)), 1)
        self.assertEqual(len(rbm.pin_problems(good, S, 'd' * 64)), 1)
        self.assertEqual(len(rbm.pin_problems(['ПАКЕТ_SHA256SUMS=' + S, 'ПУСКАЧИ_МАК_SHA256=' + L, 'СОЗДАЛ=чат 1'], S, L)), 1)
        self.assertEqual(len(rbm.pin_problems(['ПАКЕТ_SHA256SUMS=' + S, 'ПУСКАЧИ_МАК_SHA256=' + L, 'НЕЗАВИСИМАЯ_ПРОВЕРКА=x', 'СОЗДАЛ=GCS'], S, L)), 1)
        self.assertEqual(len(rbm.pin_problems([], S, L)), 4)
        self.assertEqual(len(rbm.pin_problems(good + ['ПАКЕТ_SHA256SUMS=' + S], S, L)), 1)

    def test_sums(self):
        tmp = tempfile.mkdtemp(dir=SB)
        for d in ('payload', 'pi', 'lib'):
            os.makedirs(os.path.join(tmp, d))
        files = {'payload/a.py': 'x = 1\n', 'pi/b.sh': 'true\n', 'lib/c.ps1': '1\n', '60.cmd': '@echo off\r\n'}
        for k, v in files.items():
            open(os.path.join(tmp, k), 'w', newline='').write(v)

        def sums():
            rows = []
            for dp, ds, fs in os.walk(tmp):
                for f in fs:
                    rel = os.path.relpath(os.path.join(dp, f), tmp)
                    if rel != 'SHA256SUMS.txt' and not rel.startswith(('work/', 'out/', 'gates/')):
                        rows.append(bb.sha256_file(os.path.join(dp, f)) + '  ' + rel)
            open(os.path.join(tmp, 'SHA256SUMS.txt'), 'w').write('\n'.join(sorted(rows)) + '\n')
        self.assertTrue(rbm.sums_problems(tmp)[0].startswith('нет файла SHA256SUMS'))
        sums()
        self.assertEqual(rbm.sums_problems(tmp), [])
        open(os.path.join(tmp, 'pi/b.sh'), 'w').write('rm -rf /\n')
        self.assertIn('изменён pi/b.sh', ';'.join(rbm.sums_problems(tmp)))
        sums()
        open(os.path.join(tmp, 'pi/new.sh'), 'w').write('true\n')
        self.assertIn('нет в списке: pi/new.sh', ';'.join(rbm.sums_problems(tmp)))
        sums()
        os.replace(os.path.join(tmp, 'lib/c.ps1'), os.path.join(tmp, 'c.aside'))
        self.assertIn('нет файла lib/c.ps1', ';'.join(rbm.sums_problems(tmp)))
        sums()
        open(os.path.join(tmp, 'extra.txt'), 'w').write('x\n')
        self.assertIn('нет в списке: extra.txt', ';'.join(rbm.sums_problems(tmp)))
        for d in ('work', 'out', 'gates', 'payload/x/__pycache__'):
            os.makedirs(os.path.join(tmp, d), exist_ok=True)
        os.replace(os.path.join(tmp, 'extra.txt'), os.path.join(tmp, 'work', 'extra.txt'))
        for f in ('gates/BB_MISSION_PACKAGE.txt', 'gates/BB_MISSION_APPROVED.txt', 'out/log.txt', 'payload/x/__pycache__/a.pyc', '.DS_Store', 'pi/.DS_Store'):
            open(os.path.join(tmp, f), 'w').write('x\n')
        self.assertEqual(rbm.sums_problems(tmp), [])
        open(os.path.join(tmp, 'payload', '.DS_Store'), 'w').write('x\n')       # в payload/ - лишний файл
        self.assertIn('нет в списке: payload/.DS_Store', ';'.join(rbm.sums_problems(tmp)))
        os.replace(os.path.join(tmp, 'payload', '.DS_Store'), os.path.join(tmp, 'work', 'ds'))
        open(os.path.join(tmp, 'gates', 'OTHER.txt'), 'w').write('x\n')
        self.assertIn('нет в списке: gates/OTHER.txt', ';'.join(rbm.sums_problems(tmp)))
        os.replace(os.path.join(tmp, 'gates', 'OTHER.txt'), os.path.join(tmp, 'work', 'o'))
        with open(os.path.join(tmp, 'SHA256SUMS.txt'), 'a') as f:
            f.write(bb.sha256_file(os.path.join(tmp, 'work', 'o')) + '  ../outside.txt\n')
        self.assertIn('плохой путь: ../outside.txt', ';'.join(rbm.sums_problems(tmp)))


# ============================== D. отказы и ход 60/61/62 ==============================
class D_Flow(unittest.TestCase):
    def setUp(self):
        pin()
        put(os.path.join(GATES, 'BB_MISSION_APPROVED.txt'), None)
        self.not_inst = v5_raw('bb_mission_install_20261127_091806.before.txt')
        self.inst = v5_raw('bb_mission_install_20261127_091806.after.txt')

    def test_no_pin_no_connection(self):
        put(os.path.join(GATES, 'BB_MISSION_PACKAGE.txt'), None)
        for argv in (['check'], ['rollback', '--safety', 'STOIT-OTKAT'], ['install', '--safety', 'STOIT-MISSION']):
            fd = FakeDrone()
            code, log, out, _ = call(argv, drone=fd)
            self.assertEqual(code, 4, log)
            self.assertIn('нет файла bb_mission/gates/BB_MISSION_PACKAGE.txt', log)
            self.assertFalse(fd.connected)

    def test_bad_pin(self):
        for kw in ({'sums': 'd' * 64}, {'ПУСКАЧИ_МАК_SHA256': 'd' * 64}, {'СОЗДАЛ': 'GCS'}, {'НЕЗАВИСИМАЯ_ПРОВЕРКА': None}):
            pin(**kw)
            fd = FakeDrone()
            code, log, out, _ = call(['check'], drone=fd)
            self.assertEqual(code, 4, kw)
            self.assertIn('закрепление bb_mission/gates/BB_MISSION_PACKAGE.txt не годится', log)
            self.assertFalse(fd.connected)

    def test_generate_needs_no_pin_and_no_drone(self):
        put(os.path.join(GATES, 'BB_MISSION_PACKAGE.txt'), None)
        fd = FakeDrone()
        code, log, out, _ = call(['generate'], drone=fd)
        self.assertEqual(code, 0, log)
        self.assertFalse(fd.connected)

    def test_changed_launcher_code_refuses_everything(self):
        p = os.path.join(ROOT, 'bb_mission', 'run_flights_measure.py')
        keep = open(p, 'rb').read()
        try:
            open(p, 'ab').write(b'\n# x\n')
            for argv in (['generate'], ['check']):
                fd = FakeDrone()
                code, log, out, _ = call(argv, drone=fd)
                self.assertEqual(code, 4, argv)
                self.assertIn('код пускача Мака не равен bb_mission/SHA256SUMS_ПУСКАЧИ.txt: изменён bb_mission/run_flights_measure.py', log)
                self.assertFalse(fd.connected)
        finally:
            open(p, 'wb').write(keep)

    def test_changed_package_refuses(self):
        d = os.path.join(SB, 'pkgcopy_%d' % N[0])
        shutil.copytree(V5, d, ignore=shutil.ignore_patterns('work', 'out'))
        open(os.path.join(d, 'pi', 'bbm_check.sh'), 'a').write('echo x\n')
        code, log, out, _ = call(['generate'], pkg=d)
        self.assertEqual(code, 4)
        self.assertIn('пакет не равен SHA256SUMS.txt: изменён pi/bbm_check.sh', log)
        self.assertIsNone(gen(out, '.check.generated.sh'))

    def test_payload_rules(self):
        d = os.path.join(SB, 'pkgpay_%d' % N[0])
        shutil.copytree(V5, d, ignore=shutil.ignore_patterns('work', 'out'))
        os.makedirs(os.path.join(d, 'payload', 'opt', 'bb_mission', 'bb_mission', '__pycache__'))
        open(os.path.join(d, 'payload', 'opt', 'bb_mission', 'bb_mission', '__pycache__', 'x.pyc'), 'w').write('x')
        code, log, out, _ = call(['generate'], pkg=d)           # кэш Python в payload/: на ПК тоже отказ (Get-ChildItem видит его)
        self.assertEqual(code, 4)
        self.assertIn('в payload/ есть файлы, которых нет в MANIFEST: opt/bb_mission/bb_mission/__pycache__/x.pyc', log)

    def test_manifest_with_cr(self):
        d = os.path.join(SB, 'pkgcr_%d' % N[0])
        shutil.copytree(V5, d, ignore=shutil.ignore_patterns('work', 'out'))
        m = os.path.join(d, 'payload', 'MANIFEST')
        data = open(m, 'rb').read()
        with open(m, 'wb') as f:
            f.write(data.replace(b'\n', b'\r\n'))
        reconstruct_sums(d)
        code, log, out, _ = call(['generate'], pkg=d)
        self.assertEqual(code, 4)
        self.assertIn('в payload/MANIFEST есть CR', log)

    def test_safety_words(self):
        for argv in (['install'], ['install', '--safety', 'STOIT-OTKAT'], ['rollback', '--safety', 'STOIT-MISSION'], ['rollback', '--safety'],
                     ['install', '--safety', 'stoit-mission']):
            code, log, out, so = call(argv, drone=FakeDrone())
            self.assertEqual(code, 4, argv)
            self.assertIn('нет подтверждений', so)
            self.assertEqual(log, '')                               # отказ до журнала, как BB-Stop ПК
        code, _, _, so = call(['fly'])
        self.assertEqual(code, 4)

    def test_install_and_rollback_only_from_a_terminal(self):
        v5_gate()
        for argv in (['install', '--safety', 'STOIT-MISSION'], ['rollback', '--safety', 'STOIT-OTKAT']):
            fd = FakeDrone()
            code, log, out, _ = call(argv, drone=fd, terminal=False)
            self.assertEqual(code, 4)
            self.assertIn('только из окна Терминала', log)
            self.assertFalse(fd.connected)

    def test_install_gate(self):
        fd = FakeDrone()
        code, log, out, _ = call(['install', '--safety', 'STOIT-MISSION'], drone=fd)
        self.assertEqual(code, 4)
        self.assertIn('нет разрешения bb_mission/gates/BB_MISSION_APPROVED.txt', log)
        v5_gate(extra='ШАГ=61\n')
        code, log, out, _ = call(['install', '--safety', 'STOIT-MISSION'], drone=fd)
        self.assertEqual(code, 4)
        self.assertIn('ключи повторяются: ШАГ', log)
        put(os.path.join(GATES, 'BB_MISSION_APPROVED.txt'), open(os.path.join(V5, 'gates', 'BB_MISSION_APPROVED.txt'), encoding='utf-8-sig').read())
        code, log, out, _ = call(['install', '--safety', 'STOIT-MISSION'], drone=fd)
        self.assertEqual(code, 4)
        self.assertIn('ПУСКАЧИ_МАК_SHA256 не ' + launch_sha(), log)
        self.assertFalse(fd.connected)

    def test_install_already_other_stage(self):
        v5_gate()
        code, log, out, _ = call(['install', '--safety', 'STOIT-MISSION'], drone=FakeDrone(scripts=[(0, self.inst)]))
        self.assertEqual(code, 3)
        self.assertIn('# VERDICT ALREADY', log)
        other = self.inst.replace('BBM_STATE installed_same', 'BBM_STATE installed_other_or_partial')
        fd = FakeDrone(scripts=[(0, other)])
        code, log, out, _ = call(['install', '--safety', 'STOIT-MISSION'], drone=fd)
        self.assertEqual(code, 4)
        self.assertIn('Сначала 62_otkat_bb_mission_e6b1.command', log)
        self.assertEqual(fd.tty_cmds, [])
        t = ts('20261201_101010')
        for stage in ('BBM_PRECHECK_OK armed=false\nBBM_BEGIN_CHANGES stage=x\nBBM_STOP armed\n',
                      'BBM_STAGE_OK 20261201_101010 %s files=22\n' % V5_WANT,           # не то число файлов
                      'BBM_STAGE_OK 20261201_101011 %s files=23\n' % V5_WANT):          # не та метка
            fd = FakeDrone(scripts=[(0, self.not_inst), (0, stage)])
            code, log, out, _ = call(['install', '--safety', 'STOIT-MISSION'], t=t, drone=fd)
            self.assertEqual(code, 4, stage)
            self.assertIn('# VERDICT REFUSED_AT_STAGE', log)
            self.assertEqual(fd.tty_cmds, [])
        self.assertIn('осталась новая папка ~/bb_stage/bb_mission_20261201_101010', call(['install', '--safety', 'STOIT-MISSION'], t=t, drone=FakeDrone(
            scripts=[(0, self.not_inst), (1, 'BBM_BEGIN_CHANGES stage=x\nBBM_STAGE_OK 20261201_101010 %s files=23\n' % V5_WANT)]))[1])

    def test_install_verdicts_through_the_flow(self):
        v5_gate()
        t = ts('20261201_101010')
        stage = 'BBM_STAGE_OK 20261201_101010 %s files=23\n' % V5_WANT
        for irc, after, code, kind in ((0, self.inst, 0, 'DONE'), (17, self.not_inst, 4, 'REFUSED_NO_SUDO'), (5, self.not_inst, 5, 'FAILED_AND_UNDONE'),
                                       (0, self.not_inst, 6, 'PARTIAL_OR_UNKNOWN'), (255, self.inst, 6, 'PARTIAL_OR_UNKNOWN')):
            fd = FakeDrone(scripts=[(0, self.not_inst), (0, stage), (0, after)], tty=[irc])
            c, log, out, _ = call(['install', '--safety', 'STOIT-MISSION'], t=t, drone=fd)
            self.assertEqual((c, re.findall(r'(?m)^# VERDICT (\S+)$', log)), (code, [kind]), irc)

    def test_stage_ok_must_start_the_line(self):
        v5_gate()
        t = ts('20261201_101010')
        fd = FakeDrone(scripts=[(0, self.not_inst), (0, 'xBBM_STAGE_OK 20261201_101010 %s files=23\n' % V5_WANT)])
        code, log, out, _ = call(['install', '--safety', 'STOIT-MISSION'], t=t, drone=fd)
        self.assertEqual(code, 4)
        self.assertIn('# VERDICT REFUSED_AT_STAGE', log)
        self.assertEqual(fd.tty_cmds, [])

    def pkg_variant(self, change):
        d = os.path.join(SB, 'pkgvar_%d' % N[0])
        N[0] += 1
        shutil.copytree(V5, d, ignore=shutil.ignore_patterns('work', 'out'))
        change(d)
        reconstruct_sums(d)
        return d

    def test_template_and_manifest_limits(self):
        def extra_mark(d):
            with open(os.path.join(d, 'pi', 'bbm_check.sh'), 'a') as f:
                f.write('#@@EXTRA@@\n')
        code, log, out, _ = call(['generate'], pkg=self.pkg_variant(extra_mark))
        self.assertEqual(code, 4)
        self.assertIn('осталась незаполненная метка', log)

        def few_rows(d):
            m = os.path.join(d, 'payload', 'MANIFEST')
            rows = open(m, 'rb').read().split(b'\n')
            with open(m, 'wb') as f:
                f.write(b'\n'.join(rows[:3]) + b'\n')
        code, log, out, _ = call(['generate'], pkg=self.pkg_variant(few_rows))
        self.assertEqual(code, 4)
        self.assertIn('в payload/MANIFEST слишком мало строк', log)

        def big_rollback(d):
            with open(os.path.join(d, 'pi', 'bbm_rollback.sh'), 'a') as f:
                f.write('#' * 6000 + '\n')
        code, log, out, _ = call(['generate'], pkg=self.pkg_variant(big_rollback))
        self.assertEqual(code, 4)
        self.assertIn('слишком велик для командной строки ssh', log)

    def test_launcher_sums_list_rules(self):
        p = os.path.join(ROOT, 'bb_mission', 'SHA256SUMS_ПУСКАЧИ.txt')
        keep = open(p, 'rb').read()
        try:
            lines = keep.decode('utf-8').split('\n')
            for text, why in (('\n'.join(lines[:4]) + '\n', 'слишком мало строк'),                               # мало строк
                              (keep.decode('utf-8') + 'a' * 64 + '  ../outside.txt\n', 'плохая строка: ' + 'a' * 64)):   # путь наружу
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(text)
                bad, _ = rbm.launcher_sums(ROOT)
                self.assertIn(why, ';'.join(bad), text[-80:])
        finally:
            with open(p, 'wb') as f:
                f.write(keep)
        self.assertEqual(rbm.launcher_sums(ROOT)[0], [])

    def test_an_extra_file_in_the_launcher_folder_refuses(self):
        for rel in ('bb_mission/hashlib.py', 'bb_mission/gates/OTHER.txt', 'bb_mission/zamer/x.sh'):
            p = os.path.join(ROOT, rel)
            with open(p, 'w') as f:
                f.write('x = 1\n')
            try:
                fd = FakeDrone()
                code, log, out, _ = call(['check'], drone=fd)
                self.assertEqual(code, 4, rel)
                self.assertIn('лишний файл ' + rel, log)
                self.assertFalse(fd.connected)
            finally:
                os.replace(p, os.path.join(SB, 'extra_%d' % N[0]))
                N[0] += 1
        for rel, target in (('bb_mission/evil_dir', SB), ('bb_mission/zamer/evil.sh', os.path.join(ROOT, 'lib', 'bb_mac.py'))):   # Н7: ссылки
            p = os.path.join(ROOT, rel)
            os.symlink(target, p)
            try:
                bad, _ = rbm.launcher_sums(ROOT)
                self.assertIn('ссылка ' + rel, ';'.join(bad))
            finally:
                os.replace(p, os.path.join(SB, 'link_%d' % N[0]))
                N[0] += 1
        for rel in ('bb_mission/.DS_Store', 'bb_mission/out/x.log', 'bb_mission/_aside/old.txt'):
            p = os.path.join(ROOT, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, 'w') as f:
                f.write('x\n')
            self.assertEqual(rbm.launcher_sums(ROOT)[0], [], rel)
            os.replace(p, os.path.join(SB, 'free_%d' % N[0]))
            N[0] += 1

    def test_a_planted_module_in_lib_does_not_run_and_a_changed_bb_mac_stops_before_it_runs(self):
        """С2: в отдельном интерпретаторе, как из .command (-I): lib/hashlib.py не подменяет настоящий; изменённый lib/bb_mac.py
        не выполняется вовсе (сумма сверяется до загрузки)."""
        lib = os.path.join(ROOT, 'lib')
        mark = os.path.join(SB, 'planted_ran_%d' % N[0])
        N[0] += 1
        planted = [os.path.join(lib, n) for n in ('hashlib.py', 'datetime.py', 'tempfile.py')]   # datetime: первым его берёт bb_mac
        for pl in planted:
            with open(pl, 'w') as f:
                f.write('open(%r, "w").write("ran")\nraise SystemExit(99)\n' % mark)
        try:
            for script in ('run_bb_mission.py', 'run_flights_measure.py'):
                r = subprocess.run(['/usr/bin/python3', '-I', os.path.join(ROOT, 'bb_mission', script), 'no-such-mode'],
                                   capture_output=True, text=True, env=dict(os.environ, BB_KIT_OUT=fresh_out()))
                self.assertFalse(os.path.exists(mark), script + ': a planted module of lib/ was imported')
                self.assertEqual(r.returncode, 4, script + r.stdout + r.stderr)      # отказ пускача (режим), не подложенного файла
                for d in ('bb_mission', 'lib', 'bb_mission/zamer'):
                    self.assertFalse(os.path.exists(os.path.join(ROOT, d, '__pycache__')), script + ': cache written in ' + d)
        finally:
            for pl in planted:
                os.replace(pl, os.path.join(SB, 'planted_%d' % N[0]))
                N[0] += 1
        bm = os.path.join(lib, 'bb_mac.py')
        keep = open(bm, 'rb').read()
        try:
            with open(bm, 'ab') as f:
                f.write(('\nopen(%r, "w").write("ran")\n' % mark).encode())
            r = subprocess.run(['/usr/bin/python3', '-I', os.path.join(ROOT, 'bb_mission', 'run_bb_mission.py'), 'generate'],
                               capture_output=True, text=True, env=dict(os.environ, BB_KIT_OUT=fresh_out()))
            self.assertEqual(r.returncode, 4)
            self.assertIn('lib/bb_mac.py не равен bb_mission/SHA256SUMS_ПУСКАЧИ.txt', r.stdout)
            self.assertFalse(os.path.exists(mark), 'a changed bb_mac.py ran')
        finally:
            with open(bm, 'wb') as f:
                f.write(keep)

    def test_a_planted_pyc_next_to_the_code_is_not_used(self):
        """С2 (возможно у проверки): поддельный .pyc с верным заголовком (время и размер исходника) рядом с run_bb_mission.py.
        80 импортирует run_bb_mission: подделка не должна выполниться (pycache_prefix - кэш не читается из папки пускача).
        Писать кэш системный /usr/bin/python3 этого Мака и так не пишет (dont_write_bytecode=True по умолчанию)."""
        import importlib._bootstrap_external as be
        src = os.path.join(ROOT, 'bb_mission', 'run_bb_mission.py')
        mark = os.path.join(SB, 'pyc_ran_%d' % N[0])
        N[0] += 1
        st = os.stat(src)
        code = compile('open(%r, "w").write("ran")\nraise SystemExit(99)\n' % mark, src, 'exec')
        # путь - явно: в этом процессе run_bb_mission уже сменил sys.pycache_prefix, и cache_from_source дал бы путь в нём
        pyc = os.path.join(os.path.dirname(src), '__pycache__', 'run_bb_mission.' + sys.implementation.cache_tag + '.pyc')
        os.makedirs(os.path.dirname(pyc), exist_ok=True)
        with open(pyc, 'wb') as f:
            f.write(be._code_to_timestamp_pyc(code, int(st.st_mtime), st.st_size))
        try:
            r = subprocess.run(['/usr/bin/python3', '-I', os.path.join(ROOT, 'bb_mission', 'run_flights_measure.py'), 'no-such-mode'],
                               capture_output=True, text=True, env=dict(os.environ, BB_KIT_OUT=fresh_out()))
            self.assertFalse(os.path.exists(mark), 'the planted .pyc ran')
            self.assertEqual(r.returncode, 4, r.stdout + r.stderr)
        finally:
            os.replace(os.path.dirname(pyc), os.path.join(SB, 'pycache_%d' % N[0]))
            N[0] += 1

    def test_rollback_flow(self):
        t = ts('20261201_111111')
        fd = FakeDrone(scripts=[(0, self.not_inst)])
        code, log, out, _ = call(['rollback', '--safety', 'STOIT-OTKAT'], t=t, drone=fd)
        self.assertEqual((code, '# VERDICT NOTHING_TO_ROLL_BACK' in log), (3, True))
        fd = FakeDrone(scripts=[(0, self.inst), (0, self.not_inst)], tty=[0])
        code, log, out, so = call(['rollback', '--safety', 'STOIT-OTKAT'], t=t, drone=fd)
        self.assertEqual(code, 0, log)
        self.assertIn('# VERDICT DONE', log)
        m = re.fullmatch(r'bash -c "\$\(echo ([A-Za-z0-9+/=]+) \| base64 -d\)" _ 20261201_111111', fd.tty_cmds[0])
        self.assertIsNotNone(m, fd.tty_cmds)
        self.assertEqual(base64.b64decode(m.group(1)), open(os.path.join(V5, 'pi', 'bbm_rollback.sh'), 'rb').read())
        self.assertEqual(fd.slept, [2])
        fd = FakeDrone(scripts=[(0, self.inst), (0, self.inst)], tty=[17])
        code, log, out, _ = call(['rollback', '--safety', 'STOIT-OTKAT'], t=t, drone=fd)
        self.assertEqual((code, re.findall(r'(?m)^# VERDICT (\S+)$', log)), (4, ['REFUSED']))

    def test_check_failed(self):
        for rc, r in ((255, ''), (0, self.inst.replace('BBM_CHECK_DONE', '')), (0, self.inst.replace(V5_WANT, 'b' * 64))):
            code, log, out, _ = call(['check'], drone=FakeDrone(scripts=[(rc, r)]))
            self.assertEqual(code, 4)
            self.assertIn('# VERDICT CHECK_FAILED', log)

    def test_real_drone_ssh_options(self):
        """RealDrone: сверка - ssh_opts пускачей (-T, ключ Мака, свой known_hosts); шаг с паролем - -t, без -T, ServerAliveCountMax=6 (как $ttyOpts ПК)."""
        ctx = bb.Ctx()
        seen = []
        keep = subprocess.run

        class R:
            returncode = 0
        try:
            subprocess.run = lambda args, **kw: seen.append(args) or R()
            rbm.RealDrone(ctx).run_tty('bash x')
        finally:
            subprocess.run = keep
        a = seen[0]
        self.assertEqual(a[:2], [bb.SSH, '-t'])
        self.assertNotIn('-T', a)
        self.assertIn('ServerAliveCountMax=6', a)
        self.assertNotIn('ServerAliveCountMax=3', a)
        for o in ('BatchMode=yes', 'IdentitiesOnly=yes', 'StrictHostKeyChecking=yes', 'GlobalKnownHostsFile=/dev/null'):
            self.assertIn(o, a)
        self.assertEqual(a[-2:], ['lb@192.0.2.21', 'bash x'])


def reconstruct_sums(d):
    spec = importlib.util.spec_from_file_location('ms_r%d' % N[0], os.path.join(PKG030, 'tools', 'make_sums.py'))
    ms = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ms)
    ms.ROOT, ms.OUT = d, os.path.join(d, 'SHA256SUMS.txt')
    t, n = ms.text()
    open(ms.OUT, 'wb').write(t)


# ============================== E. замер 80 ==============================
FM_OK = 'FM_HOST bumblebee-e6b1 x\nFM_DF / 1 2 3\nFM_DONE\n'


class E_Measure(unittest.TestCase):
    def test_script_is_the_pc_one(self):
        p = os.path.join(LOCAL, 'flights_measure_e6b1_20261130', 'pi', 'flights_measure.sh')
        self.assertEqual(open(os.path.join(ROOT, 'bb_mission', 'zamer', 'pi', 'flights_measure.sh'), 'rb').read(), open(p, 'rb').read())
        self.assertEqual(bb.sha256_file(p), rfm.PC_SHA)
        self.assertEqual(open(os.path.join(ROOT, 'bb_mission', 'zamer', 'SHA256SUMS_ПК.txt'), 'rb').read(),
                         open(os.path.join(LOCAL, 'flights_measure_e6b1_20261130', 'SHA256SUMS.txt'), 'rb').read())

    def test_done(self):
        fd = FakeDrone(scripts=[(0, FM_OK)])
        code, log, out, _ = call([], mod=rfm, drone=fd)
        self.assertEqual(code, 0, log)
        self.assertIn('# VERDICT MEASURE_DONE', log)
        self.assertIn('  FM_DF / 1 2 3', log)
        self.assertEqual(fd.sent[0][1], open(os.path.join(ROOT, 'bb_mission', 'zamer', 'pi', 'flights_measure.sh'), 'rb').read())
        self.assertEqual(fd.sent[0][2], 200)

    def test_not_done(self):
        for rc, r in ((0, 'FM_HOST x\n'), (255, FM_OK), (0, 'FM_DONE_NOT\n'), (0, 'xFM_DONE\n')):
            code, log, out, _ = call([], mod=rfm, drone=FakeDrone(scripts=[(rc, r)]))
            self.assertEqual(code, 4, r)
            self.assertIn('# VERDICT MEASURE_FAILED', log)
        code, log, out, _ = call([], mod=rfm, drone=FakeDrone(scripts=[(0, 'fm_done\n')]))      # -contains ПК без регистра... но строка не FM_
        self.assertEqual(code, 4)

    def test_spoiled_script_no_connection(self):
        """сверка самого скрипта с копией ПК: суммы кода пускача в песочнице пересчитаны после порчи, чтобы отказ дала именно она"""
        p = os.path.join(ROOT, 'bb_mission', 'zamer', 'pi', 'flights_measure.sh')
        ls = os.path.join(ROOT, 'bb_mission', 'SHA256SUMS_ПУСКАЧИ.txt')
        keep, keep_ls = open(p, 'rb').read(), open(ls, 'rb').read()
        try:
            with open(p, 'ab') as f:
                f.write(b'echo x\n')
            subprocess.run(['/usr/bin/python3', '-I', os.path.join(ROOT, 'bb_mission', 'make_sums_puskachi.py')], capture_output=True, check=True)
            fd = FakeDrone()
            code, log, out, _ = call([], mod=rfm, drone=fd)
            self.assertEqual(code, 4)
            self.assertIn('не равен копии ПК', log)
            self.assertFalse(fd.connected)
        finally:
            with open(p, 'wb') as f:
                f.write(keep)
            with open(ls, 'wb') as f:
                f.write(keep_ls)

    def test_launcher_code_is_checked_by_80_too(self):
        p = os.path.join(ROOT, 'bb_mission', 'run_bb_mission.py')
        keep = open(p, 'rb').read()
        try:
            with open(p, 'ab') as f:
                f.write(b'\n# x\n')
            fd = FakeDrone(scripts=[(0, FM_OK)])
            code, log, out, _ = call([], mod=rfm, drone=fd)
            self.assertEqual(code, 4)
            self.assertIn('код пускача Мака не равен bb_mission/SHA256SUMS_ПУСКАЧИ.txt: изменён bb_mission/run_bb_mission.py', log)
            self.assertFalse(fd.connected)
        finally:
            with open(p, 'wb') as f:
                f.write(keep)

    def test_arguments_refused(self):
        code, log, out, _ = call(['install'], mod=rfm, drone=FakeDrone())
        self.assertEqual(code, 4)


# ============================== F. окна .command и суммы ==============================
class F_Commands(unittest.TestCase):
    ALL = sorted(glob.glob(os.path.join(SRC, 'bb_mission', '*.command')))
    CHANGE = ('61_', '62_')

    def test_static(self):
        self.assertEqual([os.path.basename(p) for p in self.ALL],
                         ['60_sverka_bb_mission_e6b1.command', '61_ustanovka_bb_mission_e6b1.command', '62_otkat_bb_mission_e6b1.command',
                          '80_zamer_poletov_e6b1.command'])
        for p in self.ALL:
            n = os.path.basename(p)
            lines = open(p, encoding='utf-8').read().split('\n')
            self.assertEqual(lines[0], '#!/bin/zsh', n)
            self.assertTrue(os.access(p, os.X_OK), n)
            self.assertEqual(subprocess.run(['/bin/zsh', '-n', p]).returncode, 0, n)
            ch = n.startswith(self.CHANGE)
            self.assertTrue(lines[1].startswith('echo "МЕНЯЕТ ДРОН' if ch else 'echo "ТОЛЬКО ЧТЕНИЕ'), n)
            body = '\n'.join(lines)
            self.assertEqual('[[ -t 0 && -t 1 ]]' in body, ch, n)
            self.assertIn('00000000-0000-0000-0000-000000000000', body)
            if not ch:
                self.assertNotRegex(body, r'run_\w+\.py (install|rollback)|--safety|read -r "A', n)
                self.assertRegex(body, r'(?m)^/usr/bin/python3 -I run_\w+\.py( check)?$', n)
        b61 = open(self.ALL[1], encoding='utf-8').read()
        self.assertIn('/usr/bin/python3 -I run_bb_mission.py install --safety STOIT-MISSION', b61)
        self.assertLess(b61.index('[[ -t 0 && -t 1 ]]'), b61.index('read -r "A1'))
        self.assertIn('gates/BB_MISSION_APPROVED.txt ]] || die', b61)
        b62 = open(self.ALL[2], encoding='utf-8').read()
        self.assertIn('/usr/bin/python3 -I run_bb_mission.py rollback --safety STOIT-OTKAT', b62)
        self.assertIn('"${A2:u}" == "OTKAT"', b62)

    def test_change_launchers_refuse_without_terminal(self):
        for p in [os.path.join(ROOT, 'bb_mission', os.path.basename(x)) for x in self.ALL if os.path.basename(x).startswith(self.CHANGE)]:
            out = os.path.join(ROOT, 'bb_mission', 'out')
            before = sorted(os.listdir(out))
            r = subprocess.run(['/bin/zsh', p], stdin=subprocess.DEVNULL, capture_output=True, text=True, env=dict(os.environ, BB_NO_PAUSE='1'))
            self.assertEqual(r.returncode, 4, r.stdout)
            self.assertIn('только двойным щелчком владельца', r.stdout)
            self.assertEqual(sorted(os.listdir(out)), before)

    def test_one_package_folder_everywhere(self):
        """04.12: пускач и все три окна берут пакет из одной и той же папки - нынешней (чтение «взведён» исправлено)"""
        self.assertEqual(rbm.PKG_NAME, os.path.basename(PKG030))
        for p in self.ALL:
            body = open(p, encoding='utf-8').read()
            used = set(re.findall(r'drone_pkg_bb_mission_[0-9a-z_]+', body))
            if os.path.basename(p).startswith(('60_', '61_', '62_')):
                self.assertEqual(used, {rbm.PKG_NAME}, p)

    def test_launcher_sums_cover_the_code(self):
        r = subprocess.run(['/usr/bin/python3', '-I', os.path.join(SRC, 'bb_mission', 'make_sums_puskachi.py'), '--check'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)
        listed = [l[66:] for l in open(os.path.join(SRC, 'bb_mission', 'SHA256SUMS_ПУСКАЧИ.txt'), encoding='utf-8').read().split('\n') if l]
        for p in glob.glob(os.path.join(SRC, 'bb_mission', '**', '*'), recursive=True):
            rel = os.path.relpath(p, SRC)
            if os.path.isfile(p) and '/_aside/' not in '/' + rel and '/out/' not in '/' + rel and os.path.basename(p) not in (
                    'SHA256SUMS_ПУСКАЧИ.txt', 'BB_MISSION_PACKAGE.txt', 'BB_MISSION_APPROVED.txt', '.DS_Store'):
                self.assertIn(rel, listed)
        self.assertIn('lib/bb_mac.py', listed)

    def test_no_other_drone_addresses(self):
        for n in ('run_bb_mission.py', 'run_flights_measure.py'):
            t = open(os.path.join(SRC, 'bb_mission', n), encoding='utf-8').read()
            self.assertNotIn('192.0.2.26', t)
            self.assertNotIn('192.0.2.72', t)
        t = open(os.path.join(SRC, 'bb_mission', 'run_bb_mission.py'), encoding='utf-8').read()
        self.assertLess(t.index('pin_problems(bb.read_lines(pin)'), t.index('drone.connect('))
        self.assertLess(t.index('sums_problems(pkg)'), t.index('drone.connect('))
        self.assertLess(t.index("if mode == 'generate':"), t.index('pin_problems(bb.read_lines(pin)'))


class G_PackageSums(unittest.TestCase):
    def test_order_like_make_sums_ps1(self):
        spec = importlib.util.spec_from_file_location('ms_g', os.path.join(PKG030, 'tools', 'make_sums.py'))
        ms = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ms)
        n = 0
        for p in sorted(glob.glob(os.path.join(LOCAL, 'drone_pkg_bb_mission*', 'SHA256SUMS.txt'))):
            if os.path.basename(os.path.dirname(p)) in (os.path.basename(PKG030), os.path.basename(PKG1201)):     # списки Мака не в счёт
                continue
            paths = [l[66:] for l in open(p, encoding='utf-8-sig').read().split('\n') if l]
            self.assertEqual(sorted(paths, key=ms.sort_key), paths, p)
            n += 1
        self.assertGreaterEqual(n, 7)


if __name__ == '__main__':
    unittest.main(verbosity=2)
