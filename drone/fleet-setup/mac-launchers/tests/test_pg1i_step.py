# -*- coding: utf-8 -*-
"""test_pg1i_step.py (Claude, 04.12.2026): тесты шага pg1i_drone (drone.py pg1g -> pg1i на bumblebee-e6b1) пускачей Мака.
К дрону НЕ подключается: ни ssh, ни сети (настоящий ssh/scp/ping в тесте - сразу падение). Окна .command не запускает (только читает и zsh -n).
run_pg1i.py зовётся ТОЛЬКО с --generate-only или --from-raw (проверка в самом тесте). Сама папка не меняется: песочница - копия во временной папке.
Запуск:  /usr/bin/python3 -I -B tests/test_pg1i_step.py      (из корня папки пускачей)

Что проверяется:
  A - сборщик make_pg1i_step.py: пересборка во временную папку = лежащие файлы байт в байт; отказ перезаписать; отказ на изменённом исходнике;
  B - сборка скриптов Pi (4 режима): строка имени, таблица pg1g -> pg1i, 7 мест CTX, вложенный drone.py, нет пустых меток;
  C - разрешение gates/PG1I_E6B1_APPROVED.txt (только в песочнице);
  D - вердикты по готовым ответам Pi (--from-raw);
  E - отказы: слова подтверждения, испорченные файлы, чужой Мак, чужая цель;
  F - скрипты Pi выполняются в /bin/bash Мака на ПОДСТАВНОМ «дроне» (папка, подставные hostname/systemctl/sha256sum/stat/chmod):
      установка, «уже стоит», откат, отказы; их ответы идут в --from-raw;
  G - строка PF_MAVSUB (подписчики /uas1/mavlink_source) и весь скрипт узла на подставном ros2;
  H - окна 91i-94i: только текст (первая строка, порядок вопросов, отличия от 91-94 - только в ожидаемых строках).
"""
import base64
import datetime
import glob
import hashlib
import importlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

TESTS = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(TESTS)
LOCAL = os.environ.get('BB_TEST_LOCAL') or os.path.dirname(SRC)     # контроль «на порчу» гоняет копию в другом месте
STEP = os.path.join(SRC, 'pg1i_drone')
OLD = os.path.join(SRC, 'pg1g_drone')
GOLD = os.path.join(TESTS, 'golden')

# суммы записаны здесь ещё раз, независимо от таблицы run_pg1i.py
PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'
PG1I = 'edc2c854693e397ced47e8a09f73d1269c0a883e3abe45a831a4da7692c8a88f'
FH = '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738'
NOTIFY = 'fcdbff2e0ae04796cbc0592a6e85ed068c1ae07ba3a9111bb3b9196c6777d5a3'
WIFI = 'eecf9ad43839745b7aa411057b11f799522dcff24b819a89c6516deb34af330a'
NOTIFY_CRLF = '72cc2ef98e311d48c1b1175e0160cc4ff29114f97773a6e9988d369925c9d5cc'      # тот же файл с CRLF (копии с ПК) - на дроне это «другой»
CAMERA_FIX = 'e133481dd3c46bb49691bd40716a08b3e2418e3ab80acc7118569c7a8d74d7e1'
DR = 'ros2_ws/src/bumblebee/examples/drone.py'
CTX7 = [('ls', 'ros2_ws/src/bumblebee/launch/bumblebee.launch.py', '9e7c84cc8bbfb7c3bdeb4fc4539d00cd423cbeacb75861382c713407c496ef06'),
        ('li', 'bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py', '4f2d1008e349eb648ca826998963178a1df05a8ac00a8ac51e57c490a2f48f36'),
        ('fs', 'ros2_ws/src/bumblebee/src/python/floor_frame.py', '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959'),
        ('fi', 'bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py', '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959'),
        ('cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554'),
        ('nm', 'ros2_ws/src/bumblebee/scripts/notify_manager.py', NOTIFY),
        ('wm', 'ros2_ws/src/bumblebee/scripts/wifi_manager.py', WIFI)]
BUILT = ['91i_sverka_pg1i_e6b1.command', '92i_ustanovka_pg1i_e6b1.command', '93i_otkat_pg1i_e6b1.command', '94i_sostoyanie_uzla_pg1i_e6b1.command', 'SHA256SUMS.txt',
         'files/drone.py', 'pi/pg1i_check.sh', 'pi/pg1i_install.sh', 'pi/pg1i_node.sh', 'pi/pg1i_rollback.sh', 'run_pg1i.py']
HOST_LINE = ('case "$(hostname)" in bumblebee-20ec|bumblebee-2503) stop "hostname $(hostname) - это не третий дрон. Ничего не %s.";; esac; '
             '[ "$(hostname)" = "bumblebee-e6b1" ] || stop "hostname $(hostname), нужен bumblebee-e6b1. Ничего не %s."')


def sha_file(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def find_file(cands, want):
    for c in cands:
        p = os.path.join(LOCAL, c)
        if os.path.isfile(p) and sha_file(p) == want:
            return p
    raise AssertionError('нет проекта рядом (задайте BB_TEST_LOCAL): не найден файл с sha256 ' + want + ' среди ' + ', '.join(cands))


# настоящие файлы проекта для подставного «дрона» (сами лежат вне папки пускачей; только читаются)
PKG_DRONE = find_file(['drone_pkg_pg1i_e6b1_20261217/files/drone.py'], PG1I)
FL = 'drone_pkg_floor_hold_e6b1_20261127/files/'
SCR = '/repo/drone/ros2_ws/src/bumblebee/scripts/'
REAL = {DR: find_file(['mac_puskachi_e6b1_20261130/pg1g_drone/files/drone.py', os.path.relpath(os.path.join(OLD, 'files', 'drone.py'), LOCAL)], PG1G),
        CTX7[0][1]: find_file([FL + 'bumblebee.launch_src.py'], CTX7[0][2]), CTX7[1][1]: find_file([FL + 'bumblebee.launch.py'], CTX7[1][2]),
        CTX7[2][1]: find_file([FL + 'floor_frame.py'], CTX7[2][2]), CTX7[3][1]: find_file([FL + 'floor_frame.py'], CTX7[3][2]),
        CTX7[4][1]: find_file([FL + 'CMakeLists.txt'], CTX7[4][2]),
        CTX7[5][1]: find_file(['drone_pkg_led_idle_e6b1_20261205/files/notify_manager.py'], NOTIFY),      # led_idle, на e6b1 с 11.12
        CTX7[6][1]: find_file([d + SCR + 'wifi_manager.py' for d in ('gcs_mac_20261130', 'gh_drone_20261119')], WIFI),
        'bench_ws/r2j/install/bumblebee/lib/bumblebee/camera_fix.py': find_file(['drone_pkg_r2m_cam_20261117/files/camera_fix.py'], CAMERA_FIX)}
FH_DRONE = find_file([FL + 'drone.py'], FH)

SB = tempfile.mkdtemp(prefix='pg1i step sb ')     # с пробелом в пути, как у папки проекта
ROOT = os.path.join(SB, 'pkg')
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns('tests', 'out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens', '_aside*'))
for d in ('hb4/out', 'pg1i_drone/out', 'pg1i_drone/gates'):
    os.makedirs(os.path.join(ROOT, d), exist_ok=True)
RSTEP = os.path.join(ROOT, 'pg1i_drone')
sys.path.insert(0, os.path.join(ROOT, 'lib'))
sys.path.insert(0, RSTEP)
sys.dont_write_bytecode = True
bb = importlib.import_module('bb_mac')
rp = importlib.import_module('run_pg1i')
GOOD_TARGET = open(os.path.join(ROOT, 'target.conf'), encoding='utf-8').read()
GATE = os.path.join(RSTEP, 'gates', 'PG1I_E6B1_APPROVED.txt')
HB_LOG = 'hb4_install_20261204_095123.log'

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
N = [0]
CLOCK = [datetime.datetime(2026, 12, 4, 15, 0, 0)]


def fresh_out():
    N[0] += 1
    d = os.path.join(SB, 'out_%03d' % N[0])
    os.makedirs(d)
    return d


def call(argv, out=None):
    """run_pg1i.main() в песочнице, только --generate-only или --from-raw; ответ (код, журнал, папка out, вывод)."""
    assert '--generate-only' in argv or '--from-raw' in argv, 'тест зовёт run_pg1i только с --generate-only или --from-raw'
    out = out or fresh_out()
    CLOCK[0] += datetime.timedelta(seconds=1)       # подставные часы: каждое обращение - новая секунда
    os.environ['BB_KIT_OUT'] = out
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            code = rp.main(argv, t=CLOCK[0])
    except SystemExit as e:
        code = e.code
    finally:
        del os.environ['BB_KIT_OUT']
    logs = sorted(glob.glob(os.path.join(out, '*.log')))
    log = open(logs[-1], encoding='utf-8').read() if logs else ''
    return code, log, out, buf.getvalue()


def gen_of(out):
    g = sorted(glob.glob(os.path.join(out, '*.generated.sh')))
    return open(g[-1], 'rb').read() if g else None


def put(p, text):
    if os.path.exists(p):
        N[0] += 1
        os.replace(p, p + '.aside_%d' % N[0])
    if text is not None:
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)


def gate(**ov):
    g = {'ШАГ': '92i', 'ДАТА': '2026-12-04 15:00', 'HOST': 'bumblebee-e6b1', 'IP': '192.0.2.21', 'DRONE_PY_OLD_SHA256': PG1G, 'DRONE_PY_SHA256': PG1I,
         'HB4_81': HB_LOG, 'ИТОГ_GAZEBO': 'тест: решение владельца', 'НЕЗАВИСИМАЯ_ПРОВЕРКА': 'тест', 'СЛОВА_ВЛАДЕЛЬЦА': 'тест', 'СОЗДАЛ': 'чат 1'}
    g.update(ov)
    put(GATE, ''.join('%s=%s\n' % (k, v) for k, v in g.items() if v is not None))


def hb81_log(line='# RESULT installed: extras.txt written'):
    put(os.path.join(ROOT, 'hb4', 'out', HB_LOG), None if line is None else 'журнал 81 (тест)\n' + line + '\n')


def good_gate():
    hb81_log()
    gate()


def rawfile(text):
    fd, p = tempfile.mkstemp(prefix='raw_', suffix='.txt', dir=SB)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    return p


INSTALL = ['install', '--safety', 'SERVICE-PG1I']
ROLLBACK = ['rollback', '--safety', 'SERVICE-OTKAT']


class A_Build(unittest.TestCase):
    def build(self, maker, out=None, pkg=PKG_DRONE):
        argv = ['/usr/bin/python3', '-I', '-B', maker, '--pkg-drone', pkg] + (['--out', out] if out else [])
        r = REAL_RUN(argv, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_rebuild_equals_shipped(self):
        """сборщик из проверенных файлов pg1_drone даёт ровно лежащие файлы шага - байт в байт"""
        tmp = tempfile.mkdtemp(dir=SB)
        rc, o = self.build(os.path.join(STEP, 'make_pg1i_step.py'), tmp)
        self.assertEqual(rc, 0, o)
        made = sorted(os.path.relpath(os.path.join(dp, f), tmp) for dp, _, fs in os.walk(tmp) for f in fs)
        self.assertEqual(made, BUILT)
        for rel in BUILT:
            self.assertEqual(open(os.path.join(tmp, rel), 'rb').read(), open(os.path.join(STEP, rel), 'rb').read(), rel)
            self.assertEqual(os.access(os.path.join(STEP, rel), os.X_OK), rel.endswith('.command'), rel)
            self.assertEqual(os.access(os.path.join(tmp, rel), os.X_OK), rel.endswith('.command'), rel)

    def test_builder_refuses_to_overwrite(self):
        tmp = tempfile.mkdtemp(dir=SB)
        maker = os.path.join(RSTEP, 'make_pg1i_step.py')          # копия в песочнице
        self.assertEqual(self.build(maker, tmp)[0], 0)
        open(os.path.join(tmp, 'pi', 'pg1i_node.sh'), 'ab').write(b'# mine\n')
        before = {rel: sha_file(os.path.join(tmp, rel)) for rel in BUILT}
        rc, o = self.build(maker, tmp)
        self.assertEqual(rc, 4, o)
        self.assertIn('не перезаписываю', o)
        self.assertEqual({rel: sha_file(os.path.join(tmp, rel)) for rel in BUILT}, before)
        before = {rel: sha_file(os.path.join(RSTEP, rel)) for rel in BUILT}
        rc, o = self.build(maker)                                 # без --out: в свою папку, где файлы уже лежат
        self.assertEqual(rc, 4, o)
        self.assertEqual({rel: sha_file(os.path.join(RSTEP, rel)) for rel in BUILT}, before)
        os.replace(os.path.join(tmp, 'SHA256SUMS.txt'), os.path.join(tmp, 'SHA256SUMS.txt.aside'))
        rc, o = self.build(maker, tmp)                            # нет одного файла - всё равно отказ, пока есть другие
        self.assertEqual(rc, 4, o)
        self.assertFalse(os.path.exists(os.path.join(tmp, 'SHA256SUMS.txt')))

    def test_builder_refuses_other_sources(self):
        """исходник pg1_drone изменён хоть на байт, или drone.py не pg1i - сборщик ничего не пишет"""
        k = tempfile.mkdtemp(dir=SB)
        shutil.copytree(os.path.join(ROOT, 'pg1_drone'), os.path.join(k, 'pg1_drone'))
        os.makedirs(os.path.join(k, 'pg1i_drone'))
        maker = os.path.join(k, 'pg1i_drone', 'make_pg1i_step.py')
        shutil.copy(os.path.join(STEP, 'make_pg1i_step.py'), maker)
        rc, o = self.build(maker, pkg=REAL[DR])                   # вместо pg1i подложен pg1g
        self.assertEqual(rc, 4, o)
        self.assertIn('не pg1i', o)
        self.assertEqual(os.listdir(os.path.join(k, 'pg1i_drone')), ['make_pg1i_step.py'])
        for rel in ('run_pg1.py', 'pi/pg1_install.sh', 'pi/pg1_node.sh', '92_ustanovka_pg1_e6b1.command'):
            p = os.path.join(k, 'pg1_drone', rel)
            keep = open(p, 'rb').read()
            open(p, 'wb').write(keep.replace(b'drone', b'dronE', 1))
            rc, o = self.build(maker)
            open(p, 'wb').write(keep)
            self.assertEqual(rc, 4, rel)
            self.assertIn('не тот, что проверен', o, rel)
            self.assertEqual(os.listdir(os.path.join(k, 'pg1i_drone')), ['make_pg1i_step.py'], rel)
        self.assertEqual(self.build(maker)[0], 0)                 # а из нетронутых исходников собирает

    def test_sums_and_drone_py(self):
        rows = open(os.path.join(STEP, 'SHA256SUMS.txt'), encoding='utf-8').read().split('\n')
        self.assertEqual(rows[-1], '')
        got = {}
        for r in rows[:-1]:
            m = re.fullmatch(r'([0-9a-f]{64}) \*\./(pi/pg1i_(?:check|install|node|rollback)\.sh)', r)     # строки как в pg1_drone/SHA256SUMS_ПК.txt
            self.assertTrue(m, r)
            got[m.group(2)] = m.group(1)
        self.assertEqual(sorted(got), ['pi/pg1i_check.sh', 'pi/pg1i_install.sh', 'pi/pg1i_node.sh', 'pi/pg1i_rollback.sh'])
        for rel, s in got.items():
            self.assertEqual(sha_file(os.path.join(STEP, rel)), s, rel)
        self.assertRegex(open(os.path.join(OLD, 'SHA256SUMS_ПК.txt'), encoding='utf-8').read(), r'(?m)^[0-9a-f]{64} \*\./pi/pg1_check\.sh$')
        self.assertEqual(sha_file(os.path.join(STEP, 'files', 'drone.py')), PG1I)
        self.assertEqual(open(os.path.join(STEP, 'files', 'drone.py'), 'rb').read(), open(PKG_DRONE, 'rb').read())

    def test_table_literals(self):
        self.assertEqual((rp.SHA['drone_old'], rp.SHA['drone_new']), (PG1G, PG1I))
        self.assertEqual(rp.ROWS, [['dr', DR, PG1G, PG1I, 'drone', '-']])
        self.assertEqual([tuple(c) for c in rp.CTX], CTX7)
        self.assertEqual(rp.PKG_FILES, [('drone', 'files/drone.py', PG1I)])
        self.assertEqual(rp.name_of(PG1G), 'drone.py pg1g (6972e3c1)')
        self.assertEqual(rp.name_of(PG1I), 'drone.py pg1i (edc2c854)')
        self.assertEqual(rp.name_of(FH), 'drone.py floor_hold, без сторожа (61e9bd87)')

    def test_guards_are_the_reviewed_ones(self):
        """сборка скрипта Pi и порядок проверок - те же строки, что в проверенном run_pg1.py"""
        a = open(os.path.join(OLD, 'run_pg1.py'), encoding='utf-8').read()
        b = open(os.path.join(STEP, 'run_pg1i.py'), encoding='utf-8').read()

        def part(t, start, end):
            return t[t.index(start):t.index(end)]
        self.assertEqual(part(a, 'HOST_RE = ', 'def name_of('), part(b, 'HOST_RE = ', 'def name_of('))
        self.assertEqual(part(a, 'def assemble(', 'def check_gate('), part(b, 'def assemble(', 'def check_gate('))
        self.assertEqual(part(a, "    # сторож не ставится без HEARTBEAT", "def pf_sha_map("),
                         part(b, "    # сторож не ставится без HEARTBEAT", "def pf_sha_map(").replace('PG1I_E6B1_APPROVED', 'PG1_E6B1_APPROVED'))
        self.assertEqual(part(a, "    text = assemble(", "if __name__"), part(b, "    text = assemble(", "if __name__").replace(
            "'install': 'Ставлю drone.py pg1i',", "'install': 'Ставлю сторож (drone.py pg1g)',").replace(
            "'rollback': 'Возвращаю drone.py pg1g (6972e3c1)',", "'rollback': 'Возвращаю drone.py floor_hold (61e9bd87)',"))
        for line in ("    ctx.assert_all()\n", "        check_gate(ctx, log)\n", "    log = bb.Log(bb.new_out_file(out, name + '.log'))\n",
                     "        if mode in ('install', 'rollback'):\n            bb.require_terminal(log)\n        bb.ssh_ready(ctx, log)\n        bb.test_drone(",
                     "            if g != want:\n                log.fail('файл пакета ' + rel + ' изменён"):
            self.assertEqual(a.count(line), 1, line)
            self.assertEqual(b.count(line), 1, line)
        self.assertLess(b.index('bb.require_terminal(log)'), b.index('bb.ssh_ready(ctx, log)'))
        self.assertLess(b.index('bb.ssh_ready(ctx, log)'), b.index('bb.run_pi_script('))
        self.assertLess(b.index("        check_gate(ctx, log)\n"), b.index("    text = assemble("))


class B_Generation(unittest.TestCase):
    def test_check_and_node(self):
        for mode, word in (('check', 'прочитано'), ('node', 'прочитано')):
            code, log, out, _ = call([mode, '--generate-only'])
            self.assertEqual(code, 0, log)
            g = gen_of(out).decode('utf-8')
            want = open(os.path.join(RSTEP, 'pi', 'pg1i_%s.sh' % mode), encoding='utf-8').read().replace('__BB_TARGET_HOST__', 'bumblebee-e6b1')
            self.assertEqual(g, want)
            self.assertEqual(g.split('\n').count(HOST_LINE % (word, word)), 1, mode)
            self.assertNotIn('__BB_TARGET_HOST__', g)
            self.assertNotRegex(g, r'(?m)^#@@')
            self.assertNotIn('61e9bd87', g)
            self.assertIn('GenerateOnly: к дрону не подключаюсь', log)
        self.assertIn('\nnm ros2_ws/src/bumblebee/scripts/notify_manager.py\nwm ros2_ws/src/bumblebee/scripts/wifi_manager.py\n',
                      open(os.path.join(RSTEP, 'pi', 'pg1i_check.sh'), encoding='utf-8').read())

    def test_out_file_names(self):
        code, log, out, _ = call(['check', '--generate-only'])
        st = CLOCK[0].strftime('%Y%m%d_%H%M%S')
        self.assertEqual(sorted(os.listdir(out)), ['pg1i_check_%s.generated.sh' % st, 'pg1i_check_%s.log' % st])
        good_gate()
        for argv, mode in ((INSTALL, 'install'), (ROLLBACK, 'rollback'), (['node'], 'node')):
            code, log, out, _ = call(argv + ['--generate-only'])
            self.assertEqual(code, 0, log)
            for f in os.listdir(out):
                self.assertTrue(f.startswith('pg1i_%s_' % mode), f)

    def test_install_script(self):
        good_gate()
        code, log, out, _ = call(INSTALL + ['--generate-only'])
        self.assertEqual(code, 0, log)
        g = gen_of(out).decode('utf-8')
        self.assertEqual(g.split('\n').count(HOST_LINE % ('сделано', 'сделано')), 1)
        self.assertIn('\nSTAMP=' + CLOCK[0].strftime('%Y%m%d_%H%M%S') + '\n', g)
        self.assertEqual(re.findall(r"(?s)\nTABLE='\n(.*?)\n'\n", g), ['dr %s %s %s drone -' % (DR, PG1G, PG1I)])
        ctx = re.findall(r"(?s)\nCTX='\n(.*?)\n'\n", g)
        self.assertEqual(len(ctx), 1)
        self.assertEqual(ctx[0].split('\n'), [' '.join(c) for c in CTX7])          # 7 мест: 5 floor_hold + 2 файла служб
        m = re.findall(r"(?m)^F_drone='([A-Za-z0-9+/=]+)'$", g)
        self.assertEqual(len(m), 1)
        self.assertEqual(hashlib.sha256(base64.b64decode(m[0])).hexdigest(), PG1I)
        self.assertNotIn('__BB_TARGET_HOST__', g)
        self.assertNotRegex(g, r'(?m)^#@@')
        self.assertNotIn('61e9bd87', g)                                             # прежний drone.py floor_hold здесь ни при чём
        self.assertIn('BK="$H/bb_backup/pg1i_guard_$STAMP"\n', g)
        self.assertIn('Файл пакета drone.py (pg1i) совпал по sha256.', log)
        self.assertIn('Скрипты Pi шага (pi/pg1i_*.sh) совпали с SHA256SUMS.txt.', log)

    def test_rollback_script(self):
        code, log, out, _ = call(ROLLBACK + ['--generate-only'])
        self.assertEqual(code, 0, log)
        g = gen_of(out).decode('utf-8')
        self.assertEqual(g.split('\n').count(HOST_LINE % ('сделано', 'сделано')), 1)
        self.assertEqual(re.findall(r"(?s)\nTABLE='\n(.*?)\n'\n", g), ['dr %s %s %s drone -' % (DR, PG1G, PG1I)])
        self.assertNotIn('F_drone=', g)
        self.assertNotRegex(g, r'(?m)^#@@')
        self.assertNotIn('61e9bd87', g)
        self.assertIn('RB="$H/bb_backup/pg1i_guard_rollback_$STAMP"\n', g)
        self.assertIn('"$H"/bb_backup/pg1i_guard_[0-9]', g)
        self.assertNotIn('bb_backup/pg1_guard_', g)                                 # резерв шага 92 (там drone.py 61e9bd87) откат не берёт


class C_Gate(unittest.TestCase):
    def test_good_gate(self):
        good_gate()
        code, log, out, _ = call(INSTALL + ['--generate-only'])
        self.assertEqual(code, 0, log)
        self.assertIsNotNone(gen_of(out))
        self.assertIn('Разрешение: 2026-12-04 15:00; дрон bumblebee-e6b1; HB4: ' + HB_LOG + '; итог Gazebo: тест: решение владельца', log)
        hb81_log('# RESULT already: extras.txt is exactly the line')
        self.assertEqual(call(INSTALL + ['--generate-only'])[0], 0)

    def test_missing_gate(self):
        hb81_log()
        put(GATE, None)
        code, log, out, o = call(INSTALL + ['--generate-only'])
        self.assertEqual(code, 4)
        self.assertIn('нет разрешения gates/PG1I_E6B1_APPROVED.txt', log)
        self.assertIsNone(gen_of(out))
        # разрешение шага 92 (pg1g) под своим именем рядом не помогает, а под новым именем не годится
        old_gate = ('ШАГ=92\nДАТА=2026-12-04 09:53\nHOST=bumblebee-e6b1\nIP=192.0.2.21\nDRONE_PY_OLD_SHA256=%s\nDRONE_PY_SHA256=%s\nHB4_81=%s\n'
                    'ИТОГ_GAZEBO=серия 3o\nНЕЗАВИСИМАЯ_ПРОВЕРКА=x\nСЛОВА_ВЛАДЕЛЬЦА=«да»\nСОЗДАЛ=чат 1\n') % (FH, PG1G, HB_LOG)
        put(os.path.join(RSTEP, 'gates', 'PG1_E6B1_APPROVED.txt'), old_gate)
        code, log, out, o = call(INSTALL + ['--generate-only'])
        self.assertEqual(code, 4)
        self.assertIn('нет разрешения', log)
        put(os.path.join(RSTEP, 'gates', 'PG1_E6B1_APPROVED.txt'), None)
        put(GATE, old_gate)
        code, log, out, o = call(INSTALL + ['--generate-only'])
        self.assertEqual(code, 4)
        for why in ('ШАГ не 92i', 'DRONE_PY_OLD_SHA256 не ' + PG1G, 'DRONE_PY_SHA256 не ' + PG1I):
            self.assertIn(why, log)
        self.assertIsNone(gen_of(out))

    def test_bad_gates(self):
        hb81_log()
        for ov, why in (({'ШАГ': '92'}, 'ШАГ не 92i'), ({'ШАГ': '91i'}, 'ШАГ не 92i'), ({'ШАГ': None}, 'ШАГ не 92i'), ({'HOST': 'bumblebee-2503'}, 'HOST не'),
                        ({'IP': '192.0.2.72'}, 'IP не'), ({'DRONE_PY_OLD_SHA256': FH}, 'DRONE_PY_OLD_SHA256 не ' + PG1G),
                        ({'DRONE_PY_OLD_SHA256': PG1I}, 'DRONE_PY_OLD_SHA256 не'), ({'DRONE_PY_SHA256': PG1G}, 'DRONE_PY_SHA256 не ' + PG1I),
                        ({'DRONE_PY_SHA256': PG1I[:-1] + '0'}, 'DRONE_PY_SHA256 не'), ({'DRONE_PY_SHA256': None}, 'DRONE_PY_SHA256 не'),
                        ({'HB4_81': 'hb4_install_x.log'}, 'HB4_81 не имя'), ({'HB4_81': '../hb4/out/' + HB_LOG}, 'HB4_81 не имя'),
                        ({'HB4_81': 'hb4_install_20261204_999999.log'}, 'нет журнала 81'),
                        ({'ИТОГ_GAZEBO': ''}, 'пустой ИТОГ_GAZEBO'), ({'ИТОГ_GAZEBO': None}, 'пустой ИТОГ_GAZEBO'), ({'ИТОГ_GAZEBO': '   '}, 'пустой ИТОГ_GAZEBO'),
                        ({'НЕЗАВИСИМАЯ_ПРОВЕРКА': None}, 'пустая НЕЗАВИСИМАЯ_ПРОВЕРКА'), ({'СЛОВА_ВЛАДЕЛЬЦА': ''}, 'пустые СЛОВА_ВЛАДЕЛЬЦА'),
                        ({'СОЗДАЛ': 'Claude'}, 'СОЗДАЛ не'), ({'СОЗДАЛ': None}, 'СОЗДАЛ не')):
            gate(**ov)
            code, log, out, _ = call(INSTALL + ['--generate-only'])
            self.assertEqual(code, 4, ov)
            self.assertIn('разрешение gates/PG1I_E6B1_APPROVED.txt не годится', log, ov)
            self.assertIn(why, log, ov)
            self.assertIsNone(gen_of(out), ov)
            code, log, out, _ = call(INSTALL + ['--from-raw', rawfile('BB_PG1_INSTALL_DONE x\n')])     # и до вердикта дело не доходит
            self.assertEqual(code, 4, ov)
            self.assertNotIn('# VERDICT', log, ov)

    def test_duplicate_keys(self):
        hb81_log()
        for extra in ('ШАГ=92i\n', 'шаг=92i\n', 'host=bumblebee-20ec\n', 'DRONE_PY_SHA256=' + PG1I + '\n'):
            gate()
            with open(GATE, 'a', encoding='utf-8') as f:
                f.write(extra)
            code, log, out, _ = call(INSTALL + ['--generate-only'])
            self.assertEqual(code, 4, extra)
            self.assertIn('ключи повторяются: ' + extra.split('=')[0], log, extra)
            self.assertIsNone(gen_of(out), extra)

    def test_hb4_journal_rule(self):
        gate()
        for line in ('# RESULT refused: board', '# result installed: extras.txt written', None):
            hb81_log(line)
            code, log, out, _ = call(INSTALL + ['--generate-only'])
            self.assertEqual(code, 4, line)
            self.assertIsNone(gen_of(out), line)

    def test_gate_readme_names_the_same_table(self):
        t = open(os.path.join(STEP, 'gates', 'README.md'), encoding='utf-8').read()
        for s in ('gates/PG1I_E6B1_APPROVED.txt', '| ШАГ | `92i` |', '| DRONE_PY_OLD_SHA256 | `' + PG1G + '`', '| DRONE_PY_SHA256 | `' + PG1I + '`', '| HB4_81 |',
                  '| ИТОГ_GAZEBO | не пусто', '| НЕЗАВИСИМАЯ_ПРОВЕРКА |', '| СЛОВА_ВЛАДЕЛЬЦА |', '| СОЗДАЛ | `чат 1` |', NOTIFY, WIFI, '192.0.2.21'):
            self.assertIn(s, t, s)
        m = re.search(r'(?s)```\n(.*?)```', t)                     # образец из README с подставленными значениями - годное разрешение
        sample = m.group(1).replace('<hb4_install_ГГГГММДД_ЧЧММСС.log из ../hb4/out>', HB_LOG)
        hb81_log()
        put(GATE, sample)
        code, log, out, _ = call(INSTALL + ['--generate-only'])
        self.assertEqual(code, 0, log)


def check_raw(dr, shas=None, pp='/home/lb/bench_ws/r2j/install/bumblebee', drop=()):
    shas = dict({c[0]: c[2] for c in CTX7}, **(shas or {}))
    lines = ['PF_HOST bumblebee-e6b1', 'PF_FILE dr ' + DR + ' ' + dr + ' 644']
    lines += ['PF_FILE %s %s %s' % (c[0], c[1], shas[c[0]]) for c in CTX7 if c[0] not in drop]
    lines += ['PF_SVC bumblebee active', 'PF_STACK 7', 'PF_PKGPREFIX ' + pp, 'BB_PG1_CHECK_DONE']
    return rawfile('\n'.join(lines) + '\n')


OK_CTX = ''.join('PF_CTX %s %s OK\n' % (c[0], c[1]) for c in CTX7)
DONE_RAW = 'PF_HOST bumblebee-e6b1\n' + OK_CTX + 'PF_STATE files=1 old=1 target=0 other=0\nPF_BEGIN_REPLACE\nPF_DONE dr ' + DR + '\nPF_CHECK dr ' + DR + ' OK\nBB_PG1_INSTALL_DONE replaced=1 backup=/home/lb/bb_backup/pg1i_guard_x\n'
FLIGHT_NOTE = '  К СВЕДЕНИЮ (важно): узел flight слушает поток полётника — если программа полёта сейчас не запущена, службы работают на старом drone.py: была ли перезагрузка?'


def node_raw(dr=PG1I, mavsub='PF_MAVSUB count=2 nodes=floor_frame,mavros'):
    """настоящее чтение узла e6b1 27.11 (tests/golden), как его напечатал бы pg1i_node.sh: своя метка конца, drone.py dr, строка PF_MAVSUB"""
    real = open(os.path.join(GOLD, 'floor_node_20261127_094351.txt'), encoding='utf-8').read()
    assert FH in real and 'BB_FLOOR_NODE_DONE' in real and 'PF_MAVSUB' not in real
    t = real.replace('BB_FLOOR_NODE_DONE', 'BB_PG1_NODE_DONE').replace(FH, dr)
    if mavsub is not None:
        t = re.sub(r'(?m)^(PF_NODE .*)$', lambda m: m.group(1) + '\n' + mavsub, t, count=1)
    return rawfile(t)


class D_Verdicts(unittest.TestCase):
    def test_check_can_install(self):
        code, log, _, o = call(['check', '--from-raw', check_raw(PG1G)])
        self.assertEqual(code, 0, log)
        self.assertIn('# VERDICT READ\n', log)
        self.assertIn('ИТОГ СВЕРКИ: drone.py pg1g (6972e3c1); floor_hold (5 мест) стоит целиком, файлы служб notify_manager.py и wifi_manager.py как в проекте, '
                      'пакет bumblebee из оверлея r2j (так и надо)', log)
        self.assertIn('Можно ставить pg1i (92i)', log)
        self.assertIn('  (это drone.py pg1g (6972e3c1))', log)
        self.assertIn('  (это notify_manager.py как в проекте)', log)
        self.assertNotIn('ставить нельзя', log)

    def test_check_already_pg1i(self):
        code, log, _, _ = call(['check', '--from-raw', check_raw(PG1I)])
        self.assertEqual(code, 0)
        self.assertIn('ИТОГ СВЕРКИ: drone.py pg1i (edc2c854);', log)
        self.assertIn('pg1i уже стоит. Вернуть drone.py pg1g - 93i.', log)
        self.assertNotIn('Можно ставить', log)

    def test_check_service_file_differs(self):
        """С1: файл службы на дроне не тот, что в проекте, - ставить нельзя, что бы ни стояло остальное"""
        for dr in (PG1G, PG1I):
            for shas, drop, what in (({'nm': NOTIFY_CRLF}, (), 'notify_manager.py на дроне: ' + NOTIFY_CRLF + ', в проекте ' + NOTIFY),
                                     ({'wm': 'MISSING'}, (), 'wifi_manager.py на дроне: MISSING, в проекте ' + WIFI),
                                     ({'nm': WIFI, 'wm': NOTIFY}, (), 'wifi_manager.py на дроне: ' + NOTIFY),
                                     ({}, ('wm',), 'wifi_manager.py на дроне: не прочитан'), ({}, ('nm', 'wm'), 'notify_manager.py на дроне: не прочитан')):
                code, log, _, _ = call(['check', '--from-raw', check_raw(dr, shas, drop=drop)])
                self.assertEqual(code, 0, what)
                self.assertIn('файлы служб notify_manager.py и wifi_manager.py НЕ как в проекте', log, what)
                self.assertIn('  НЕ ТАК: файл службы ros2_ws/src/bumblebee/scripts/' + what, log, what)
                self.assertIn('Файл службы на дроне другой, чем в проекте: ставить нельзя, разбор у Claude.', log, what)
                self.assertNotIn('Можно ставить', log, what)
                self.assertNotIn('уже стоит', log, what)

    def test_check_foreign_drone_py(self):
        for dr, name in ((FH, 'drone.py floor_hold, без сторожа (61e9bd87)'), ('fa6abf8b545b356ecdd5291417625ee77b58ef862fe7f3b00486dc8ef72d0c9c', 'drone.py r2j, floor_hold нет'),
                         ('0' * 64, 'чужое'), ('MISSING', 'чужое')):
            code, log, _, _ = call(['check', '--from-raw', check_raw(dr)])
            self.assertEqual(code, 0, dr)
            self.assertIn('ИТОГ СВЕРКИ: ' + name + ';', log, dr)
            self.assertIn('Состояние не то (drone.py не pg1g/pg1i, floor_hold не целиком или оверлей не тот): ставить нельзя.', log, dr)
            self.assertNotIn('Можно ставить', log, dr)

    def test_check_floor_hold_or_overlay(self):
        code, log, _, _ = call(['check', '--from-raw', check_raw(PG1G, {'cm': 'f4b45d19dd6a62d58490724fcafcfe56ee45bc1963838b671d17d333bf70d59a'})])
        self.assertIn('floor_hold (5 мест) НЕ целиком', log)
        self.assertIn('ставить нельзя', log)
        self.assertNotIn('Можно ставить', log)
        code, log, _, _ = call(['check', '--from-raw', check_raw(PG1G, pp='/opt/ros/jazzy')])
        self.assertIn('ставить нельзя', log)
        self.assertNotIn('Можно ставить', log)
        code, log, _, _ = call(['check', '--from-raw', rawfile('PF_FILE dr x ' + PG1G + '\n')])     # нет строки конца - не прочитано
        self.assertEqual(code, 4)
        self.assertIn('# VERDICT REFUSED', log)

    def test_install_done_says_reboot(self):
        """С2: после установки - полная перезагрузка, потом проверки главного чата"""
        good_gate()
        code, log, _, o = call(INSTALL + ['--from-raw', rawfile(DONE_RAW)])
        self.assertEqual(code, 0, log)
        self.assertIn('# VERDICT DONE', log)
        self.assertIn('Готово: pg1i стоит на bumblebee-e6b1: drone.py 6972e3c1 (pg1g) -> edc2c854 (pg1i), sha256 сверен; 5 мест floor_hold и 2 файла служб не тронуты и сверены.', o)
        self.assertIn('ВАЖНО: исправление заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона - работающие службы держат в памяти прежний drone.py.', log)
        self.assertRegex(log, r'Дальше \(владелец\): перезагрузить дрон целиком.*Потом главный чат сам: 99 «ПРОВЕРКА ДРОНА», 95 и 94i')
        self.assertNotIn('61e9bd87', log)

    def test_install_needs_all_7_ctx(self):
        """«Готово» только если Pi сверил все 7 мест CTX (5 floor_hold + 2 файла служб)"""
        good_gate()
        five = ''.join('PF_CTX %s %s OK\n' % (c[0], c[1]) for c in CTX7[:5])
        for raw in (DONE_RAW.replace(OK_CTX, five), DONE_RAW.replace(OK_CTX, ''), DONE_RAW.replace('PF_CTX wm ' + CTX7[6][1] + ' OK', 'PF_CTX wm ' + CTX7[6][1] + ' BAD'),
                    DONE_RAW.replace('PF_CHECK dr ' + DR + ' OK', 'PF_CHECK dr ' + DR + ' BAD got=' + PG1G), DONE_RAW.replace('PF_STATE files=1', 'PF_STATE files=2')):
            code, log, _, o = call(INSTALL + ['--from-raw', rawfile(raw)])
            self.assertEqual(code, 6, raw)
            self.assertIn('# VERDICT PARTIAL_OR_UNKNOWN', log)
            self.assertIn('Вернуть drone.py pg1g можно 93i_otkat_pg1i_e6b1.command', log)
            self.assertNotIn('Готово', o)

    def test_install_already_stop_partial(self):
        good_gate()
        for raw, want, v in (('PF_HOST bumblebee-e6b1\n' + OK_CTX + 'BB_PG1_ALREADY drone.py pg1i уже стоит, ничего не сделано\n', 3, '# VERDICT ALREADY'),
                             ('PF_CTX nm x BAD\nBB_PG1_STOP файл службы на дроне другой: разбор у Claude (1 из 2 ...)\n', 4, '# VERDICT REFUSED'),
                             ('BB_PG1_STOP drone.py на дроне не 6972e3c1 (pg1g) и не pg1i\n', 4, '# VERDICT REFUSED'),
                             ('PF_BEGIN_REPLACE\nBB_PG1_PARTIAL не заменить. Заменено 0.\n', 6, '# VERDICT PARTIAL_OR_UNKNOWN'),
                             ('PF_BEGIN_REPLACE\nBB_PG1_STOP mv failed\n', 6, '# VERDICT PARTIAL_OR_UNKNOWN'),
                             ('PF_HOST bumblebee-e6b1\n', 6, '# VERDICT PARTIAL_OR_UNKNOWN'), ('', 6, '# VERDICT PARTIAL_OR_UNKNOWN')):
            code, log, _, o = call(INSTALL + ['--from-raw', rawfile(raw)])
            self.assertEqual(code, want, raw)
            self.assertIn(v, log, raw)
            self.assertNotIn('Готово', o, raw)
        code, log, _, o = call(INSTALL + ['--from-raw', rawfile('BB_PG1_ALREADY x\n')])
        self.assertIn('Ничего не сделано: на дроне уже drone.py pg1i.', log)

    def test_rollback_done_says_reboot(self):
        rb = 'PF_STATE files=1 old=0 target=1 other=0\nPF_SOURCE /home/lb/bb_backup/pg1i_guard_x\nPF_BEGIN_REPLACE\nPF_DONE dr ' + DR + '\nPF_CHECK dr ' + DR + ' OK\nBB_PG1_ROLLBACK_DONE restored=1\n'
        code, log, _, o = call(ROLLBACK + ['--from-raw', rawfile(rb)])
        self.assertEqual(code, 0, log)
        self.assertIn('# VERDICT DONE', log)
        self.assertIn('Готово: drone.py pg1g (6972e3c1) возвращён на bumblebee-e6b1, sha256 сверен; drone.py pg1i сохранён в резерве отката.', o)
        self.assertIn('ВАЖНО: откат заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона', log)
        self.assertIn('Потом 91i (только чтение): ожидается drone.py pg1g 6972e3c1.', log)
        self.assertNotIn('61e9bd87', log)
        for raw, want in (('BB_PG1_ALREADY_OLD drone.py уже 6972e3c1 (pg1g), ничего не сделано\n', 3), ('BB_PG1_STOP нет папки резерва\n', 4),
                          ('PF_BEGIN_REPLACE\nBB_PG1_PARTIAL x\n', 6), (rb.replace('PF_CHECK dr ' + DR + ' OK\n', ''), 6), ('BB_PG1_INSTALL_DONE x\n', 6)):
            code, log, _, o = call(ROLLBACK + ['--from-raw', rawfile(raw)])
            self.assertEqual(code, want, raw)
        code, log, _, o = call(ROLLBACK + ['--from-raw', rawfile('BB_PG1_ALREADY_OLD x\n')])
        self.assertIn('Ничего не сделано: на дроне уже drone.py pg1g 6972e3c1.', log)

    def test_node_ok(self):
        code, log, _, o = call(['node', '--from-raw', node_raw()])
        self.assertEqual(code, 0, log)
        self.assertIn('# VERDICT READ OK', log)
        self.assertIn('Узел floor_frame в порядке', o)
        self.assertIn('  К СВЕДЕНИЮ: поток полётника /uas1/mavlink_source слушают 2: floor_frame, mavros\n', log)
        self.assertNotIn('важно', log)
        self.assertIn('  (это drone.py pg1i (edc2c854))', log)

    def test_node_wrong_drone_py(self):
        for dr, name in ((PG1G, 'drone.py pg1g (6972e3c1)'), (FH, 'drone.py floor_hold, без сторожа (61e9bd87)'), ('1' * 64, 'чужое')):
            code, log, _, o = call(['node', '--from-raw', node_raw(dr)])
            self.assertEqual(code, 5, dr)
            self.assertIn('# VERDICT READ CONDITIONS_NOT_MET', log)
            self.assertEqual(re.findall(r'НЕ ТАК: (.*)', log), ['drone.py не pg1i (на дроне: ' + name + ')'], dr)
            self.assertIn('откат 93i', o)
        code, log, _, _ = call(['node', '--from-raw', rawfile(open(node_raw(), encoding='utf-8').read().replace('BB_PG1_NODE_DONE', 'BB_PG1_STOP armed'))])
        self.assertEqual(code, 4)
        self.assertIn('# VERDICT REFUSED', log)
        code, log, _, _ = call(['node', '--from-raw', rawfile(open(node_raw(), encoding='utf-8').read().replace('PF_SVC bumblebee active', 'PF_SVC bumblebee inactive'))])
        self.assertEqual(code, 5)
        self.assertIn('служба bumblebee не active', log)

    def test_node_mavsub_flight_does_not_change_exit_code(self):
        """К СВЕДЕНИЮ о подписчиках /uas1/mavlink_source печатается, но код итога тот же, что без него"""
        for dr, want in ((PG1I, 0), (PG1G, 5)):
            codes = []
            for mav in ('PF_MAVSUB count=2 nodes=floor_frame,mavros', 'PF_MAVSUB count=4 nodes=flight,flight,floor_frame,mavros', 'PF_MAVSUB count=1 nodes=flight',
                        'PF_MAVSUB none', 'PF_MAVSUB unparsed', None, 'PF_MAVSUB count=x nodes=\x1b[31mflight', 'PF_MAVSUB count=3 nodes=flight'):
                code, log, _, o = call(['node', '--from-raw', node_raw(dr, mav)])
                codes.append(code)
                self.assertEqual(FLIGHT_NOTE + '\n' in log, bool(mav) and 'nodes=flight' in mav and 'count=x' not in mav, mav)
                self.assertEqual(len(re.findall(r'(?m)^  К СВЕДЕНИЮ.*/uas1/mavlink_source', log)), 1, mav)
                self.assertEqual(re.findall(r'НЕ ТАК: (.*)', log), [] if want == 0 else ['drone.py не pg1i (на дроне: drone.py pg1g (6972e3c1))'], mav)
            self.assertEqual(codes, [want] * 8, dr)

    def test_node_mavsub_texts(self):
        def note(mav):
            code, log, _, _ = call(['node', '--from-raw', node_raw(PG1I, mav)])
            return [l for l in log.split('\n') if l.startswith('  К СВЕДЕНИЮ') and ('mavlink_source' in l or 'flight' in l)]
        self.assertEqual(note('PF_MAVSUB count=4 nodes=flight,flight,floor_frame,mavros'),
                         ['  К СВЕДЕНИЮ: поток полётника /uas1/mavlink_source слушают 4: flight, flight, floor_frame, mavros', FLIGHT_NOTE])
        self.assertEqual(note('PF_MAVSUB count=0 nodes='), ['  К СВЕДЕНИЮ: поток полётника /uas1/mavlink_source слушают 0: имён нет'])
        self.assertEqual(note('PF_MAVSUB none'), ['  К СВЕДЕНИЮ (не отказ): подписчики /uas1/mavlink_source не прочитаны (ros2 topic info ничего не ответил)'])
        self.assertEqual(note('PF_MAVSUB unparsed'), ['  К СВЕДЕНИЮ (не отказ): подписчики /uas1/mavlink_source не прочитаны (ответ ros2 topic info не разобран)'])
        self.assertEqual(note(None), ['  К СВЕДЕНИЮ (не отказ): подписчики /uas1/mavlink_source не прочитаны (нет строки PF_MAVSUB)'])
        self.assertEqual(note('PF_MAVSUB count=3 nodes=flight,mavros'),
                         ['  К СВЕДЕНИЮ: поток полётника /uas1/mavlink_source слушают 3: flight, mavros (имён прочитано 2 - смотреть вывод Pi)', FLIGHT_NOTE])
        for mav in ('PF_MAVSUB count=2 nodes=flightx,my_flight', 'PF_MAVSUB count=2 nodes=floor_frame,Flight', 'PF_MAVSUB count=1 nodes=fl?ight'):
            self.assertEqual(len(note(mav)), 1, mav)                # «flight» - только имя узла целиком
        got = note('PF_MAVSUB count=x nodes=\x1b[31mflight\x07')
        self.assertEqual(got, ['  К СВЕДЕНИЮ (не отказ): подписчики /uas1/mavlink_source не прочитаны (count=x nodes=?[31mflight?)'])


class E_Refusals(unittest.TestCase):
    def tearDown(self):
        with open(os.path.join(ROOT, 'target.conf'), 'w', encoding='utf-8') as f:
            f.write(GOOD_TARGET)

    def test_safety_words(self):
        """без слова подтверждения (или со словом шага 92) установка и откат отказывают до любых файлов"""
        good_gate()
        for argv in (['install'], ['install', '--safety', 'SERVICE-PG1'], ['install', '--safety', 'SERVICE-OTKAT'], ['install', '--safety', 'PG1I'],
                     ['install', '--safety', ''], ['rollback'], ['rollback', '--safety', 'SERVICE-PG1I'], ['rollback', '--safety', 'OTKAT'], ['wipe'], []):
            for flag in (['--generate-only'], ['--from-raw', rawfile(DONE_RAW)]):
                code, log, out, o = call(argv + flag)
                self.assertEqual(code, 4, argv)
                self.assertEqual(os.listdir(out), [], argv)
                self.assertIn('СТОП', o, argv)
        code, log, out, o = call(['install', '--safety', 'service-pg1i', '--generate-only'])     # как в 92: регистр букв слова не важен
        self.assertEqual(code, 0, log)
        code, log, out, o = call(['install', '--safety', 'SERVICE-PG1', '--generate-only'])
        self.assertIn('Запускайте только через 92i_ustanovka_pg1i_e6b1.command', o)

    def test_spoiled_pi_script(self):
        """каждый скрипт Pi шага сверяется с SHA256SUMS.txt перед любым режимом"""
        good_gate()
        for t in ('pg1i_check.sh', 'pg1i_install.sh', 'pg1i_rollback.sh', 'pg1i_node.sh'):
            p = os.path.join(RSTEP, 'pi', t)
            keep = open(p, 'rb').read()
            try:
                open(p, 'ab').write(b'\n# x\n')
                for argv in (['check'], ['node'], INSTALL, ROLLBACK):
                    code, log, out, o = call(argv + ['--generate-only'])
                    self.assertEqual(code, 4, (t, argv))
                    self.assertIn('файл пакета pi/' + t + ' не совпал с SHA256SUMS.txt', log, (t, argv))
                    self.assertIsNone(gen_of(out), (t, argv))
            finally:
                open(p, 'wb').write(keep)
        self.assertEqual(call(['check', '--generate-only'])[0], 0)

    def test_spoiled_sums_file(self):
        p = os.path.join(RSTEP, 'SHA256SUMS.txt')
        keep = open(p, 'rb').read()
        try:
            open(p, 'wb').write(b''.join(l for l in keep.splitlines(True) if b'pg1i_node.sh' not in l))
            code, log, out, o = call(['check', '--generate-only'])
            self.assertEqual(code, 4)
            self.assertIsNone(gen_of(out))
        finally:
            open(p, 'wb').write(keep)

    def test_spoiled_drone_py(self):
        good_gate()
        p = os.path.join(RSTEP, 'files', 'drone.py')
        keep = open(p, 'rb').read()
        try:
            for bad in (keep + b'\n# x\n', open(REAL[DR], 'rb').read()):       # дописан или подменён на pg1g
                open(p, 'wb').write(bad)
                for argv in (INSTALL, ROLLBACK):
                    code, log, out, o = call(argv + ['--generate-only'])
                    self.assertEqual(code, 4, argv)
                    self.assertIn('файл пакета files/drone.py изменён', log, argv)
                    self.assertIsNone(gen_of(out), argv)
        finally:
            open(p, 'wb').write(keep)

    def test_no_overwrite_of_out_files(self):
        out = fresh_out()
        nxt = (CLOCK[0] + datetime.timedelta(seconds=1)).strftime('%Y%m%d_%H%M%S')
        open(os.path.join(out, 'pg1i_check_%s.log' % nxt), 'w').write('old')
        code, log, out, o = call(['check', '--generate-only'], out=out)
        self.assertEqual(code, 4)
        self.assertIn('не перезаписываю', o)
        self.assertEqual(open(os.path.join(out, 'pg1i_check_%s.log' % nxt)).read(), 'old')

    def test_wrong_mac_and_wrong_target(self):
        old = bb.mac_name, bb.mac_uuid
        self.assertEqual((bb.mac_name(), bb.mac_uuid()), (bb.EXPECT_MAC, bb.EXPECT_UUID))
        try:
            for name, uuid in (('DESKTOP-PC', bb.EXPECT_UUID), ('MacBook-Air', '00000000-0000-0000-0000-000000000000')):
                bb.mac_name, bb.mac_uuid = (lambda n=name: n), (lambda u=uuid: u)
                for argv in (['check'], ['node'], INSTALL, ROLLBACK):
                    code, log, out, o = call(argv + ['--generate-only'])
                    self.assertEqual(code, 4, (name, argv))
                    self.assertIn('это не тот компьютер', o)
                    self.assertEqual(os.listdir(out), [])
        finally:
            bb.mac_name, bb.mac_uuid = old
        for t in ('TARGET=bumblebee-20ec 192.0.2.26\n', 'TARGET=bumblebee-2503 192.0.2.72\n', 'TARGET=bumblebee-e6b1 192.0.2.72\n',
                  'TARGET=bumblebee-1a2b 192.0.2.80\n', 'TARGET=bumblebee-XXXX 192.0.2.99\n'):
            with open(os.path.join(ROOT, 'target.conf'), 'w', encoding='utf-8') as f:
                f.write(t)
            for argv in (['check'], INSTALL):
                code, log, out, o = call(argv + ['--generate-only'])
                self.assertEqual(code, 4, t)
                self.assertEqual(os.listdir(out), [], t)

    def test_bad_host_line_in_template(self):
        def fail(m, c):
            raise SystemExit(m)
        t = open(os.path.join(RSTEP, 'pi', 'pg1i_install.sh'), encoding='utf-8').read()
        for bad in (t.replace('__BB_TARGET_HOST__', 'bumblebee-20ec', 1), t.replace('bumblebee-20ec|bumblebee-2503', 'bumblebee-20ec'), t.replace('#@@CTX@@\n', '')):
            with self.assertRaises(SystemExit):
                rp.assemble(bad, 'pg1i_install.sh', 'install', 'bumblebee-e6b1', '20261204_150000', rp.ROWS, rp.CTX, rp.PKG_FILES, RSTEP, True, fail)


STUBS = {
    'hostname': '#!/bin/sh\necho "${FAKE_HOST:-bumblebee-e6b1}"\n',
    'systemctl': '#!/bin/sh\n[ "$1" = is-active ] || exit 1\ns=inactive; [ -f "$FAKE_PI/svc_$2" ] && s=$(cat "$FAKE_PI/svc_$2")\necho "$s"\n[ "$s" = active ]\n',
    'sha256sum': '#!/bin/sh\nexec /usr/bin/shasum -a 256 "$@"\n',
    'stat': '#!/bin/sh\nif [ "$1" = -c ] && [ "$2" = %a ]; then exec /usr/bin/stat -f %Lp "$3"; fi\nexit 9\n',
    'chmod': '#!/bin/sh\ncase "$1" in --reference=*) r="${1#--reference=}"; shift; exec /bin/chmod "$(/usr/bin/stat -f %Lp "$r")" "$@";; esac\nexec /bin/chmod "$@"\n',
    'timeout': '#!/bin/sh\nshift\nexec "$@"\n',
    'ros2': '''#!/bin/sh
case "$*" in
  "topic echo --once --field armed /mavros/state") printf '%s\\n---\\n' "${FAKE_ARMED:-False}";;
  "topic echo --once --field connected /mavros/state") printf 'True\\n---\\n';;
  "node list") printf '/flight\\n/floor_frame\\n/mavros\\n';;
  "topic info -v /uas1/mavlink_source") [ -f "$FAKE_PI/topic_info.txt" ] && cat "$FAKE_PI/topic_info.txt";;
  "topic echo --once --full-length --field data /floor_frame/status") cat "$FAKE_PI/status.txt";;
  "run tf2_ros tf2_echo map floor") printf 'At time 0.0\\n- Translation: [0.000, 0.000, -0.887]\\n- Rotation: in Quaternion (xyzw) [0.000, 0.000, 0.000, 1.000]\\n';;
  "param get /second_camera/second_camera_fix max_rate_hz") echo "Double value is: 5.0";;
  "pkg prefix bumblebee") echo /home/lb/bench_ws/r2j/install/bumblebee;;
  *) exit 1;;
esac
''',
}
STATUS = ('{"version": "r2jv11m3fl3f", "valid": true, "reason": "", "ground": true, "land_now": false, "land_reason": "", "floor": -0.88, "surface": 0.0, '
          '"rule": "ground", "rate_hz": 9.8, "armed": false}\n---\n')


def topic_info(pubs, subs, typ='mavros_msgs/msg/Mavlink'):
    """ответ `ros2 topic info -v` в настоящем виде (Jazzy; образец - s0b/step24_t0_2573213354.log проекта, сверка с ним - в G_Node)"""
    def ep(name, ns, kind, i):
        return ('Node name: %s\nNode namespace: %s\nTopic type: %s\nTopic type hash: RIHS01_11ba7686163d22281871f1cb42557e8957407469b0be813bdb1a8922c66e3131\n'
                'Endpoint type: %s\nGID: 01.0f.7f.01.2a.04.52.20.00.00.00.00.00.00.%02x.04\nQoS profile:\n  Reliability: RELIABLE\n  History (Depth): UNKNOWN\n'
                '  Durability: VOLATILE\n  Lifespan: Infinite\n  Deadline: Infinite\n  Liveliness: AUTOMATIC\n  Liveliness lease duration: Infinite\n\n') % (name, ns, typ, kind, i % 256)
    return ('Type: %s\n\nPublisher count: %d\n\n' % (typ, len(pubs)) + ''.join(ep(n, '/mavros', 'PUBLISHER', i) for i, n in enumerate(pubs))
            + 'Subscription count: %d\n\n' % len(subs) + ''.join(ep(n, '/', 'SUBSCRIPTION', 16 + i) for i, n in enumerate(subs)))


class FakePi:
    """подставной «дрон»: папка-дом с настоящими файлами проекта и подставные команды Pi, которых нет на Маке. Сеть не нужна."""

    def __init__(self, drone=None):
        self.d = tempfile.mkdtemp(prefix='pg1i_fakepi_')          # без пробелов, как /home/lb
        self.home, self.stub, self.proc = (os.path.join(self.d, x) for x in ('home', 'stub', 'proc'))
        for x in (self.home, self.stub, self.proc):
            os.makedirs(x)
        self.empty = os.path.join(self.d, 'empty.sh')
        open(self.empty, 'w').close()
        for n, body in STUBS.items():
            with open(os.path.join(self.stub, n), 'w') as f:
                f.write(body)
            os.chmod(os.path.join(self.stub, n), 0o755)
        for rel, src in REAL.items():
            self.put(rel, drone if (drone and rel == DR) else src)
        with open(os.path.join(self.home, 'start_bumblebee.sh'), 'w') as f:
            f.write('#!/bin/bash\nsource /opt/ros/jazzy/setup.bash\nsource /home/lb/bench_ws/r2j/install/local_setup.bash\nros2 launch bumblebee bumblebee.launch.py\n')
        self.svc('bumblebee', 'inactive')
        with open(os.path.join(self.d, 'status.txt'), 'w') as f:
            f.write(STATUS)

    def path(self, rel):
        return os.path.join(self.home, rel)

    def put(self, rel, src):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        shutil.copyfile(src, self.path(rel))
        os.chmod(self.path(rel), 0o644)

    def svc(self, name, state):
        with open(os.path.join(self.d, 'svc_' + name), 'w') as f:
            f.write(state)

    def sha(self, rel=DR):
        return sha_file(self.path(rel))

    def backups(self):
        b = os.path.join(self.home, 'bb_backup')
        return sorted(os.listdir(b)) if os.path.isdir(b) else []

    def run(self, script, **env):
        e = {'HOME': self.home, 'PATH': self.stub + ':/usr/bin:/bin', 'BB_TEST_PROC': self.proc, 'BB_TEST_ROS_SETUP': self.empty, 'BB_TEST_ROS_ENV': self.empty,
             'FAKE_PI': self.d, 'LC_ALL': 'en_US.UTF-8'}
        e.update(env)
        r = REAL_RUN(['/bin/bash', '-s'], input=script, capture_output=True, env=e, timeout=120)
        return r.returncode, r.stdout.decode('utf-8', 'replace')


def generated(argv):
    code, log, out, _ = call(argv + ['--generate-only'])
    assert code == 0, log
    return gen_of(out), re.search(r'_(\d{8}_\d{6})\.generated\.sh$', glob.glob(os.path.join(out, '*.generated.sh'))[0]).group(1)


def verdict(argv, pi_out):
    code, log, _, o = call(argv + ['--from-raw', rawfile(pi_out)])
    return code, log, o


class F_FakePi(unittest.TestCase):
    """скрипты Pi шага целиком в /bin/bash Мака на подставном «дроне». На Pi bash 5 и GNU, здесь bash 3.2 и подставные stat/chmod/sha256sum:
    это проверка логики скриптов, а не самого Pi."""

    def setUp(self):
        good_gate()

    def test_check_end_to_end(self):
        pi = FakePi()
        os.makedirs(pi.path('bb_backup/pg1_guard_20261204_102140'))
        os.makedirs(pi.path('bb_backup/pg1i_guard_20261204_160000'))
        rc, o = pi.run(generated(['check'])[0])
        self.assertEqual(rc, 0, o)
        lines = o.split('\n')
        self.assertIn('PF_FILE dr %s %s 644' % (DR, PG1G), lines)
        for k, rel, s in CTX7:
            self.assertIn('PF_FILE %s %s %s 644' % (k, rel, s), lines)
        self.assertIn('PF_BACKUP pg1_guard_20261204_102140', lines)
        self.assertIn('PF_BACKUP pg1i_guard_20261204_160000', lines)
        self.assertEqual(lines[-2], 'BB_PG1_CHECK_DONE')
        code, log, _ = verdict(['check'], o)
        self.assertEqual(code, 0)
        self.assertIn('Можно ставить pg1i (92i)', log)
        with open(pi.path(CTX7[6][1]), 'ab') as f:                 # файл службы на «дроне» другой
            f.write(b'\n')
        rc, o = pi.run(generated(['check'])[0])
        code, log, _ = verdict(['check'], o)
        self.assertIn('  НЕ ТАК: файл службы ' + CTX7[6][1] + ' на дроне: ' + pi.sha(CTX7[6][1]) + ', в проекте ' + WIFI, log)
        self.assertIn('ставить нельзя', log)
        self.assertNotIn('Можно ставить', log)
        rc, o = pi.run(generated(['check'])[0], FAKE_HOST='bumblebee-20ec')
        self.assertEqual((rc, o), (1, 'BB_PG1_STOP hostname bumblebee-20ec - это не третий дрон. Ничего не прочитано.\n'))

    def test_install_already_rollback_round_trip(self):
        pi = FakePi()
        os.chmod(pi.path(DR), 0o755)
        g, st = generated(INSTALL)
        rc, o = pi.run(g)
        self.assertEqual(rc, 0, o)
        self.assertEqual(o.split('\n')[-2], 'BB_PG1_INSTALL_DONE replaced=1 backup=' + pi.path('bb_backup/pg1i_guard_' + st))
        self.assertEqual(len(re.findall(r'(?m)^PF_CTX \w+ \S+ OK$', o)), 7)
        self.assertEqual(pi.sha(), PG1I)
        self.assertEqual(os.stat(pi.path(DR)).st_mode & 0o777, 0o755)                     # права файла сохранены
        self.assertEqual(pi.backups(), ['pg1i_guard_' + st])
        self.assertEqual(pi.sha('bb_backup/pg1i_guard_%s/old/%s' % (st, DR)), PG1G)
        self.assertEqual(pi.sha('bb_backup/pg1i_guard_%s/new/drone' % st), PG1I)
        self.assertIn('\ndr\t%s\t%s\t%s\tdrone\t-\t755\n' % (DR, PG1G, PG1I), open(pi.path('bb_backup/pg1i_guard_%s/MANIFEST.tsv' % st), encoding='utf-8').read())
        for k, rel, s in CTX7:
            self.assertEqual(pi.sha(rel), s, rel)                                          # 7 мест CTX не тронуты
        self.assertEqual([f for f in os.listdir(os.path.dirname(pi.path(DR))) if f != 'drone.py'], [])
        code, log, scr = verdict(INSTALL, o)
        self.assertEqual(code, 0, log)
        self.assertIn('# VERDICT DONE', log)
        self.assertIn('ПОЛНОЙ ПЕРЕЗАГРУЗКИ', log)
        rc, o = pi.run(generated(INSTALL)[0])                                              # второй раз: уже стоит
        self.assertEqual(rc, 0, o)
        self.assertEqual(o.split('\n')[-2], 'BB_PG1_ALREADY drone.py pg1i уже стоит, ничего не сделано')
        self.assertEqual(pi.backups(), ['pg1i_guard_' + st])
        self.assertEqual(verdict(INSTALL, o)[0], 3)
        rc, o = pi.run(generated(['check'])[0])
        self.assertIn('pg1i уже стоит. Вернуть drone.py pg1g - 93i.', verdict(['check'], o)[1])
        g, rst = generated(ROLLBACK)                                                       # откат: вернуть pg1g из своего резерва
        rc, o = pi.run(g)
        self.assertEqual(rc, 0, o)
        self.assertIn('PF_SOURCE ' + pi.path('bb_backup/pg1i_guard_' + st), o.split('\n'))
        self.assertTrue(o.split('\n')[-2].startswith('BB_PG1_ROLLBACK_DONE restored=1 source='), o)
        self.assertEqual(pi.sha(), PG1G)
        self.assertEqual(os.stat(pi.path(DR)).st_mode & 0o777, 0o755)
        self.assertEqual(pi.backups(), ['pg1i_guard_' + st, 'pg1i_guard_rollback_' + rst])
        self.assertEqual(pi.sha('bb_backup/pg1i_guard_rollback_%s/cur/%s' % (rst, DR)), PG1I)   # pg1i не удалён, лежит в резерве отката
        code, log, scr = verdict(ROLLBACK, o)
        self.assertEqual(code, 0, log)
        rc, o = pi.run(generated(ROLLBACK)[0])
        self.assertEqual(o.split('\n')[-2], 'BB_PG1_ALREADY_OLD drone.py уже 6972e3c1 (pg1g), ничего не сделано')
        self.assertEqual(verdict(ROLLBACK, o)[0], 3)
        rc, o = pi.run(generated(INSTALL)[0])                                              # и снова установка - поверх возвращённого pg1g
        self.assertEqual(rc, 0, o)
        self.assertEqual(pi.sha(), PG1I)

    def refused(self, pi, want_dr, text, argv=INSTALL, script=None):
        before = pi.backups()
        rc, o = pi.run(script or generated(argv)[0])
        self.assertEqual(rc, 1, o)
        last = o.split('\n')[-2]
        self.assertTrue(last.startswith('BB_PG1_STOP '), o)
        self.assertIn(text, last)
        self.assertNotIn('PF_BEGIN_REPLACE', o)
        self.assertEqual(pi.sha(), want_dr)
        self.assertEqual(pi.backups(), before)
        code, log, scr = verdict(argv, o)
        self.assertEqual(code, 4, log)
        self.assertIn('# VERDICT REFUSED', log)
        self.assertIn('Файлы на дроне не менялись', scr)
        return o, log

    def test_install_stops_on_other_service_file(self):
        """С1: файл службы на дроне другой - стоп до изменений, «разбор у Claude»"""
        for i in (5, 6):
            pi = FakePi()
            with open(pi.path(CTX7[i][1]), 'ab') as f:
                f.write(b'# changed on the drone\n')
            o, log = self.refused(pi, PG1G, 'файл службы на дроне другой: разбор у Claude (1 из 2 файлов')
            self.assertIn('PF_CTX %s %s BAD' % (CTX7[i][0], CTX7[i][1]), o.split('\n'))
            self.assertEqual(len(re.findall(r'(?m)^PF_CTX \w+ \S+ OK$', o)), 6)
        pi = FakePi()
        os.replace(pi.path(CTX7[5][1]), pi.path(CTX7[5][1]) + '.aside')                    # файла нет
        os.replace(pi.path(CTX7[6][1]), pi.path(CTX7[6][1]) + '.real')
        os.symlink(pi.path(CTX7[6][1]) + '.real', pi.path(CTX7[6][1]))                      # ссылка на верный файл - тоже «другой»
        self.refused(pi, PG1G, 'файл службы на дроне другой: разбор у Claude (2 из 2 файлов')
        pi = FakePi(drone=PKG_DRONE)                                                        # даже если pg1i уже стоит
        with open(pi.path(CTX7[5][1]), 'ab') as f:
            f.write(b'\n')
        self.refused(pi, PG1I, 'файл службы на дроне другой')

    def test_install_stops_on_floor_hold_and_foreign_drone_py(self):
        pi = FakePi()
        with open(pi.path(CTX7[4][1]), 'ab') as f:
            f.write(b'\n')
        self.refused(pi, PG1G, 'floor_hold на дроне стоит не целиком (1 из 5 мест')
        pi = FakePi(drone=FH_DRONE)                                                         # drone.py floor_hold без сторожа: не pg1g и не pg1i
        o, log = self.refused(pi, FH, 'drone.py на дроне не 6972e3c1 (pg1g) и не pg1i')
        self.assertIn('PF_FILE dr %s OTHER got=%s' % (DR, FH), o.split('\n'))
        self.assertIn('  (это drone.py floor_hold, без сторожа (61e9bd87))', log)
        pi = FakePi()
        pi.svc('bumblebee', 'active')
        self.refused(pi, PG1G, 'служба bumblebee запущена или не остановлена')
        pi = FakePi()
        os.makedirs(os.path.join(pi.proc, '4242'))
        with open(os.path.join(pi.proc, '4242', 'cmdline'), 'wb') as f:
            f.write(b'/opt/ros/jazzy/lib/mavros/mavros_node\0--ros-args\0')
        self.refused(pi, PG1G, 'стек полёта работает')
        pi = FakePi()
        rc, o = pi.run(generated(INSTALL)[0], FAKE_HOST='bumblebee-2503')
        self.assertEqual((rc, o), (1, 'BB_PG1_STOP hostname bumblebee-2503 - это не третий дрон. Ничего не сделано.\n'))
        self.assertEqual((pi.sha(), pi.backups()), (PG1G, []))

    def test_install_demands_7_ctx_rows(self):
        """скрипт Pi сам требует 7 мест CTX, из них 2 файла служб (ключи nm и wm)"""
        def fail(m, c):
            raise AssertionError(m)
        tpl = open(os.path.join(RSTEP, 'pi', 'pg1i_install.sh'), encoding='utf-8').read()
        nm, wm = list(rp.CTX[5]), list(rp.CTX[6])
        for rows, n in ((rp.CTX[:5], 'всего 5, файлов служб 0'), (rp.CTX[:6], 'всего 6, файлов служб 1'), (rp.CTX + [rp.CTX[0]], 'всего 8, файлов служб 2'),
                        (rp.CTX[:5] + [['xa'] + nm[1:], ['xb'] + wm[1:]], 'всего 7, файлов служб 0'), (rp.CTX[:4] + [nm, wm, nm], 'всего 7, файлов служб 3')):
            script = rp.assemble(tpl, 'pg1i_install.sh', 'install', 'bumblebee-e6b1', '20261204_160000', rp.ROWS, rows, rp.PKG_FILES, RSTEP, True, fail)
            self.refused(FakePi(), PG1G, 'в CTX не 7 мест (5 мест floor_hold и 2 файла служб): ' + n, script=script.encode('utf-8'))
        script = rp.assemble(tpl, 'pg1i_install.sh', 'install', 'bumblebee-e6b1', '20261204_160000', rp.ROWS, rp.CTX, rp.PKG_FILES, RSTEP, True, fail)
        pi = FakePi()
        self.assertEqual(pi.run(script.encode('utf-8'))[0], 0)                               # а с 7 местами - ставит
        self.assertEqual(pi.sha(), PG1I)

    def test_rollback_takes_only_its_own_intact_backup(self):
        """откат берёт pg1g только из резерва pg1i_guard_<метка>; резерв шага 92 (pg1_guard_*, там 61e9bd87) и испорченный резерв не берёт"""
        pi = FakePi(drone=PKG_DRONE)
        old92 = 'bb_backup/pg1_guard_20261204_102140/old/' + DR                             # такой резерв лежит на e6b1 с утра 04.12
        pi.put(old92, FH_DRONE)
        o, log = self.refused(pi, PG1I, 'нет папки резерва ~/bb_backup/pg1i_guard_<метка> с целым drone.py 6972e3c1 (pg1g)', argv=ROLLBACK)
        pi.put('bb_backup/pg1i_guard_20261204_150000/old/' + DR, REAL[DR])                  # целый
        pi.put('bb_backup/pg1i_guard_20261204_160000/old/' + DR, FH_DRONE)                  # новее, но внутри не pg1g
        pi.put('bb_backup/pg1i_guard_rollback_20261204_170000/cur/' + DR, REAL[DR])         # папка отката - не источник
        rc, o = pi.run(generated(ROLLBACK)[0])
        self.assertEqual(rc, 0, o)
        lines = o.split('\n')
        self.assertIn('PF_SOURCE_SKIP ' + pi.path('bb_backup/pg1i_guard_20261204_160000') + ' (не все прежние файлы целы)', lines)
        self.assertIn('PF_SOURCE ' + pi.path('bb_backup/pg1i_guard_20261204_150000'), lines)
        self.assertEqual(pi.sha(), PG1G)
        self.assertEqual(pi.sha(old92), FH)
        self.assertEqual(verdict(ROLLBACK, o)[0], 0)
        pi = FakePi(drone=FH_DRONE)                                                         # на дроне ни pg1g, ни pg1i - откат не трогает
        self.refused(pi, FH, 'есть файлы ни «до», ни «после»', argv=ROLLBACK)
        pi = FakePi(drone=PKG_DRONE)
        pi.svc('bumblebee', 'active')
        self.refused(pi, PG1I, 'служба bumblebee запущена или не остановлена', argv=ROLLBACK)


class G_Node(unittest.TestCase):
    """скрипт узла 94i: чтение «взведён»/«связь» - те же строки, что в исправленном 04.12 pg1_node.sh; новая строка PF_MAVSUB"""

    def lines(self, name=None):
        p = os.path.join(RSTEP, 'pi', 'pg1i_node.sh') if name is None else os.path.join(ROOT, 'pg1_drone', 'pi', name)
        return open(p, encoding='utf-8').read().split('\n')

    def test_armed_reading_is_untouched(self):
        def block(src):
            i = next(k for k, l in enumerate(src) if l.startswith('# 04.12 (Мак)'))
            j = next(k for k, l in enumerate(src) if l.startswith('[ "$c" = true ] && [ "$a" = false ] || stop'))
            return src[i:j + 1]
        new, old = block(self.lines()), block(self.lines('pg1_node.sh'))
        self.assertEqual(new, old)
        self.assertEqual(len(new), 10)
        self.assertEqual(len([l for l in new if "grep -m1 -xE 'true|false'" in l]), 2)
        self.assertEqual(len([l for l in new if l.startswith('[ "$c" = true ] && [ "$a" = false ] || echo "PF_RAW armed=[')]), 1)
        src = self.lines()                                           # PF_MAVSUB читается только ПОСЛЕ отказа «взведён / нет связи»
        self.assertLess(src.index(new[-1]), next(k for k, l in enumerate(src) if 'ros2 topic info -v /uas1/mavlink_source' in l and not l.startswith('#')))

    def mavsub(self, info):
        src = self.lines()
        i = next(k for k, l in enumerate(src) if l.startswith('mi=$(timeout 20 ros2 topic info -v /uas1/mavlink_source'))
        j = next(k for k, l in enumerate(src) if l.startswith('else echo "PF_MAVSUB count='))
        self.assertEqual(j - i, 12)
        d = tempfile.mkdtemp(dir=SB)
        with open(os.path.join(d, 'info'), 'wb') as f:
            f.write(info if isinstance(info, bytes) else info.encode('utf-8'))
        stub = 'timeout() { shift; "$@"; }\nros2() { [ "$*" = "topic info -v /uas1/mavlink_source" ] && cat "$FAKE_INFO"; }\n'
        r = REAL_RUN(['/bin/bash', '-c', 'set -u\n' + stub + '\n'.join(src[i:j + 1]) + '\necho BLOCK_END\n'], capture_output=True,
                     env={'PATH': '/usr/bin:/bin', 'FAKE_INFO': os.path.join(d, 'info'), 'LC_ALL': 'en_US.UTF-8'}, stdin=subprocess.DEVNULL, timeout=30)
        out = r.stdout.decode('utf-8', 'replace')
        self.assertEqual(r.returncode, 0, out + r.stderr.decode('utf-8', 'replace'))
        rows = out.split('\n')
        self.assertEqual(rows[1:], ['BLOCK_END', ''], out)           # ровно одна строка
        self.assertRegex(rows[0], r'^PF_MAVSUB [\x20-\x7e]*$')
        self.assertLessEqual(len(rows[0]), 330)
        return rows[0]

    def test_mavsub_line(self):
        self.assertEqual(self.mavsub(topic_info(['mavros_router'], ['flight', 'flight', 'floor_frame', 'mavros'])), 'PF_MAVSUB count=4 nodes=flight,flight,floor_frame,mavros')
        self.assertEqual(self.mavsub(topic_info(['flight'], ['floor_frame'])), 'PF_MAVSUB count=1 nodes=floor_frame')      # издатель - не подписчик
        self.assertEqual(self.mavsub(topic_info(['mavros_router'], [])), 'PF_MAVSUB count=0 nodes=')
        self.assertEqual(self.mavsub(''), 'PF_MAVSUB none')
        self.assertEqual(self.mavsub("Unknown topic '/uas1/mavlink_source'\n"), 'PF_MAVSUB unparsed')
        self.assertEqual(self.mavsub('Subscription count: many\n\nNode name: flight\nEndpoint type: SUBSCRIPTION\n'), 'PF_MAVSUB unparsed')
        self.assertEqual(self.mavsub(topic_info(['p'], ['flight', 'mavros']).replace('\n', '\r\n')), 'PF_MAVSUB count=2 nodes=flight,mavros')
        self.assertEqual(self.mavsub(topic_info(['p'], ['a b', 'x\x1b[31my', 'узел', '_NODE_NAME_UNKNOWN_', 'ns/n-1.x'])),
                         'PF_MAVSUB count=5 nodes=a?b,x??31my,????????,_NODE_NAME_UNKNOWN_,ns/n-1.x')
        long = self.mavsub(topic_info(['p'], ['node_with_a_long_name_%03d' % i for i in range(60)]))
        self.assertTrue(long.startswith('PF_MAVSUB count=60 nodes=node_with_a_long_name_000,node_with_a_long_name_001,'), long)
        self.assertEqual(len(long.split('nodes=')[1]), 300)
        self.assertEqual(self.mavsub(topic_info(['p'], ['flight']).replace('Subscription count: 1', 'Subscription count: 12345678')), 'PF_MAVSUB unparsed')

    def test_mavsub_on_the_real_capture_of_20ec(self):
        """вид ответа ros2 сверен с настоящим: `ros2 topic info -v /mavros/state` с дрона 20EC 29.10 (s0b/step24_t0_2573213354.log)"""
        p = os.path.join(LOCAL, 's0b', 'step24_t0_2573213354.log')
        if not os.path.isfile(p):
            self.skipTest('нет ' + p)
        rows = open(p, encoding='utf-8').read().split('\n')
        i = rows.index('Type: mavros_msgs/msg/State')
        j = max(k for k, l in enumerate(rows) if l.startswith('  Liveliness lease duration:'))
        real = '\n'.join(rows[i:j + 1]) + '\n'
        self.assertEqual(self.mavsub(real), 'PF_MAVSUB count=6 nodes=flight,flight,aruco_detect,vpe_publisher,simple_offboard,rosbridge_websocket')
        self.assertEqual(real.split('\n')[:5], topic_info(['sys'], [], 'mavros_msgs/msg/State').split('\n')[:5])       # и образец теста - того же вида
        self.assertEqual([l.split(':')[0] for l in real.split('\n')[4:20]], [l.split(':')[0] for l in topic_info(['sys'], ['flight']).split('\n')[4:20]])

    def test_whole_node_script_on_fake_pi(self):
        pi = FakePi(drone=PKG_DRONE)
        pi.svc('bumblebee', 'active')
        with open(os.path.join(pi.d, 'topic_info.txt'), 'w') as f:
            f.write(topic_info(['mavros_router'], ['floor_frame', 'mavros']))
        g = generated(['node'])[0]
        rc, o = pi.run(g)
        self.assertEqual(rc, 0, o)
        lines = o.split('\n')
        self.assertEqual(lines[-2], 'BB_PG1_NODE_DONE')
        self.assertEqual(lines[lines.index('PF_NODE /flight /floor_frame /mavros ') + 1], 'PF_MAVSUB count=2 nodes=floor_frame,mavros')
        self.assertIn('PF_FILE dr %s %s 644' % (DR, PG1I), lines)
        code, log, scr = verdict(['node'], o)
        self.assertEqual(code, 0, log)
        self.assertIn('# VERDICT READ OK', log)
        self.assertIn('  К СВЕДЕНИЮ: поток полётника /uas1/mavlink_source слушают 2: floor_frame, mavros', log)
        with open(os.path.join(pi.d, 'topic_info.txt'), 'w') as f:      # службы ещё на старом drone.py: два узла flight слушают поток
            f.write(topic_info(['mavros_router'], ['flight', 'flight', 'floor_frame', 'mavros']))
        rc, o = pi.run(g)
        code, log, scr = verdict(['node'], o)
        self.assertEqual(code, 0, log)                                   # код итога тот же
        self.assertIn(FLIGHT_NOTE, log.split('\n'))
        os.replace(os.path.join(pi.d, 'topic_info.txt'), os.path.join(pi.d, 'topic_info.aside'))
        rc, o = pi.run(g)
        self.assertIn('PF_MAVSUB none', o.split('\n'))
        self.assertEqual(verdict(['node'], o)[0], 0)
        pi.put(DR, REAL[DR])                                             # на «дроне» ещё pg1g
        rc, o = pi.run(g)
        code, log, scr = verdict(['node'], o)
        self.assertEqual(code, 5)
        self.assertIn('  НЕ ТАК: drone.py не pg1i (на дроне: drone.py pg1g (6972e3c1))', log)
        rc, o = pi.run(g, FAKE_ARMED='True')                             # взведён: стоп, дальше ничего не читается
        self.assertEqual(rc, 1)
        self.assertTrue(o.split('\n')[-2].startswith('BB_PG1_STOP дрон не подтверждён как НЕ взведённый'), o)
        self.assertNotIn('PF_MAVSUB', o)
        self.assertEqual(verdict(['node'], o)[0], 4)


class H_Commands(unittest.TestCase):
    """окна 91i-94i: только чтение текста и zsh -n (сами окна тест не запускает)"""
    W = {'91i': ('91i_sverka_pg1i_e6b1.command', '91_sverka_pg1_e6b1.command', {2, 3, 9, 11}),
         '92i': ('92i_ustanovka_pg1i_e6b1.command', '92_ustanovka_pg1_e6b1.command', {2, 3, 9, 12, 19, 20, 21, 24, 25, 27}),
         '93i': ('93i_otkat_pg1i_e6b1.command', '93_otkat_pg1_e6b1.command', {2, 3, 9, 18, 20, 23, 24}),
         '94i': ('94i_sostoyanie_uzla_pg1i_e6b1.command', '94_sostoyanie_uzla_pg1_e6b1.command', {2, 3, 9, 11})}

    def text(self, k):
        return open(os.path.join(STEP, self.W[k][0]), encoding='utf-8').read().split('\n')

    def line_no(self, a, start):
        hits = [i for i, l in enumerate(a) if l.startswith(start)]
        self.assertEqual(len(hits), 1, 'нет ровно одной строки: ' + start)
        return hits[0]

    def test_static(self):
        self.assertEqual(sorted(glob.glob(os.path.join(STEP, '*.command'))), sorted(os.path.join(STEP, w[0]) for w in self.W.values()))
        for k, (new, old, changed) in self.W.items():
            p = os.path.join(STEP, new)
            a = self.text(k)
            self.assertEqual(a[0], '#!/bin/zsh', k)
            self.assertTrue(os.access(p, os.X_OK), k)
            self.assertEqual(REAL_RUN(['/bin/zsh', '-n', p]).returncode, 0, k)
            ch = k in ('92i', '93i')
            self.assertTrue(a[1].startswith('echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (' if ch else 'echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 ('), k)
            self.assertEqual(bool(re.match(r'^echo "ТОЛЬКО ЧТЕНИЕ[,: ]', a[1])), not ch, k)                # так окно узнаёт 99 «ПРОВЕРКА ДРОНА»
            self.assertTrue(a[1].endswith('"') and a[1].count('"') == 2 and '$' not in a[1] and '`' not in a[1] and '\\' not in a[1], k)
            body = '\n'.join(a)
            self.assertEqual(body.count('[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."'), int(ch), k)
            self.assertEqual('[[ -t 0 && -t 1 ]]' in body, ch, k)
            if not ch:
                self.assertNotRegex(body, r'run_\w+\.py (install|rollback)|bb_tools|--safety|read -r "A', k)
                self.assertEqual(len(re.findall(r'(?m)^/usr/bin/python3 -I run_pg1i\.py (check|node)$', body)), 1, k)
            m = re.search(r'(?m)^for f in (.*); do \[\[ -f \$f \]\] \|\| die "нет файла \$f рядом\."; done$', body)
            for f in m.group(1).split(' '):
                self.assertTrue(os.path.isfile(os.path.join(STEP, f)), (k, f))
            self.assertIn('SHA256SUMS.txt', m.group(1).split(' '))
            self.assertEqual(re.findall(r'run_\w+\.py', body), ['run_pg1i.py', 'run_pg1i.py'], k)       # список файлов и сам запуск
            self.assertNotRegex(body, r'run_pg1\.py|pi/pg1_|61e9bd87|PG1_E6B1|\.cmd\b')
            b = open(os.path.join(OLD, old), encoding='utf-8').read().split('\n')
            self.assertEqual(len(a), len(b), k)
            self.assertEqual({i + 1 for i in range(len(a)) if a[i] != b[i]}, changed, k)                     # остальные строки - как в проверенном окне

    def test_92i_flow(self):
        a = self.text('92i')
        self.assertIn('ОДНА замена drone.py 6972e3c1 (pg1g) на edc2c854 (pg1i)', a[1])
        self.assertIn('Откат: 93i.', a[1])
        self.assertIn('После установки нужна ПОЛНАЯ ПЕРЕЗАГРУЗКА дрона.', a[1])
        idx = {s: self.line_no(a, s) for s in (
            '[[ -t 0 && -t 1 ]] || die', '[[ -f gates/PG1I_E6B1_APPROVED.txt ]] || die "нет разрешения gates/PG1I_E6B1_APPROVED.txt',
            'read -r "A1?1 из 2. Службу bumblebee на третьем дроне вы остановили сами', '[[ "${A1:u}" == "SERVICE" ]] || die "остановлено, ничего не сделано."',
            'read -r "A2?2 из 2. Ставить drone.py pg1i на третий дрон (около 20 секунд). Наберите PG1I и Enter: "', '[[ "${A2:u}" == "PG1I" ]] || die "остановлено, ничего не сделано."',
            '/usr/bin/python3 -I run_pg1i.py install --safety SERVICE-PG1I')}
        self.assertEqual(sorted(idx.values()), list(idx.values()))        # окно терминала -> разрешение -> SERVICE -> PG1I -> запуск
        self.assertEqual(len(set(idx.values())), 7)
        self.assertEqual(len([l for l in a if 'run_pg1i.py' in l and not l.startswith(('#', 'for f in'))]), 1)
        ok = a[self.line_no(a, 'if [[ $RC == 0 ]]')]
        self.assertIn('исправление заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона', ok)
        self.assertIn('проверки главного чата (99, 95)', ok)
        self.assertIn('Откат: 93i.', '\n'.join(a[21:]))

    def test_93i_flow(self):
        a = self.text('93i')
        self.assertIn('возвращает drone.py pg1g 6972e3c1 из резерва ~/bb_backup/pg1i_guard_метка', a[1])
        self.assertIn('ничего не удаляет', a[1])
        idx = [self.line_no(a, s) for s in (
            '[[ -t 0 && -t 1 ]] || die', '[[ "${A1:u}" == "SERVICE" ]] || die', 'read -r "A2?2 из 2. Откатить pg1i (вернуть drone.py pg1g) на третьем дроне',
            '[[ "${A2:u}" == "OTKAT" ]] || die "остановлено, ничего не сделано."', '/usr/bin/python3 -I run_pg1i.py rollback --safety SERVICE-OTKAT')]
        self.assertEqual(sorted(idx), idx)
        self.assertEqual(len([l for l in a if 'run_pg1i.py' in l and not l.startswith(('#', 'for f in'))]), 1)
        self.assertIn('откат заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона', a[self.line_no(a, 'if [[ $RC == 0 ]]')])

    def test_read_only_windows(self):
        a = self.text('91i')
        self.assertIn('drone.py (6972e3c1 pg1g или edc2c854 pg1i)', a[1])
        self.assertIn('sha256 файлов двух служб (notify_manager.py, wifi_manager.py)', a[1])
        self.assertIn('На дроне ничего не меняет', a[1])
        a = self.text('94i')
        self.assertIn('drone.py должен быть pg1i edc2c854', a[1])
        self.assertIn('/uas1/mavlink_source (к сведению)', a[1])
        self.assertIn('На дроне ничего не меняет', a[1])


def tearDownModule():
    print('\nпесочница (оставлена, ничего не удалено): ' + SB)


# ---- pg1i (17.12): классы ниже ЗАМЕНЯЮТ A_Build и H_Commands.test_static из тестов pg1g - шаг pg1i собран из pg1h_drone (код = pg1g_drone), а не из pg1_drone ----
MAKER = os.path.join(STEP, 'make_pg1i_step.py')
PG1I_BUILT = ['pg1i_drone/' + r for r in BUILT] + ['pg1i_drone/gates/README.md', 'tests/control_porcha_pg1i_step.py', 'tests/test_pg1i_step.py']


class A_Build(unittest.TestCase):
    def build(self, maker, out=None, pkg=PKG_DRONE):
        argv = ['/usr/bin/python3', '-I', '-B', maker, '--pkg-drone', pkg] + (['--out', out] if out else [])
        r = REAL_RUN(argv, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def kit_copy(self):
        """копия исходников сборщика: pg1h_drone, тесты pg1h, сам сборщик и вставка тестов"""
        k = tempfile.mkdtemp(dir=SB)
        for rel in ('run_pg1h.py', 'pi/pg1h_check.sh', 'pi/pg1h_install.sh', 'pi/pg1h_rollback.sh', 'pi/pg1h_node.sh', 'gates/README.md',
                    '91h_sverka_pg1h_e6b1.command', '92h_ustanovka_pg1h_e6b1.command', '93h_otkat_pg1h_e6b1.command', '94h_sostoyanie_uzla_pg1h_e6b1.command'):
            os.makedirs(os.path.dirname(os.path.join(k, 'pg1h_drone', rel)), exist_ok=True)
            shutil.copy(os.path.join(SRC, 'pg1h_drone', rel), os.path.join(k, 'pg1h_drone', rel))
        os.makedirs(os.path.join(k, 'tests'))
        for rel in ('test_pg1h_step.py', 'control_porcha_pg1h_step.py'):
            shutil.copy(os.path.join(TESTS, rel), os.path.join(k, 'tests', rel))
        os.makedirs(os.path.join(k, 'pg1i_drone'))
        for rel in ('make_pg1i_step.py', 'porcha_builder_pg1i.py.txt'):
            shutil.copy(os.path.join(STEP, rel), os.path.join(k, 'pg1i_drone', rel))
        return k

    def made(self, root):
        return sorted(os.path.relpath(os.path.join(dp, f), root) for dp, _, fs in os.walk(root) for f in fs)

    def test_rebuild_equals_shipped(self):
        """сборщик из проверенных файлов pg1h_drone даёт ровно лежащие файлы шага и тесты - байт в байт"""
        tmp = tempfile.mkdtemp(dir=SB)
        rc, o = self.build(MAKER, tmp)
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.made(tmp), sorted(PG1I_BUILT))
        for rel in PG1I_BUILT:
            mine = os.path.join(SRC, rel)
            self.assertEqual(open(os.path.join(tmp, rel), 'rb').read(), open(mine, 'rb').read(), rel)
            self.assertEqual(os.access(os.path.join(tmp, rel), os.X_OK), rel.endswith('.command'), rel)
            self.assertEqual(os.access(mine, os.X_OK), rel.endswith('.command'), rel)

    def test_builder_refuses_to_overwrite(self):
        tmp = tempfile.mkdtemp(dir=SB)
        self.assertEqual(self.build(MAKER, tmp)[0], 0)
        before = {rel: sha_file(os.path.join(tmp, rel)) for rel in PG1I_BUILT}
        os.replace(os.path.join(tmp, 'pg1i_drone', 'SHA256SUMS.txt'), os.path.join(tmp, 'SHA256SUMS.aside'))
        rc, o = self.build(MAKER, tmp)                            # нет одного файла - всё равно отказ, пока есть другие
        self.assertEqual(rc, 4, o)
        self.assertIn('файл уже есть', o)
        self.assertFalse(os.path.exists(os.path.join(tmp, 'pg1i_drone', 'SHA256SUMS.txt')))
        del before['pg1i_drone/SHA256SUMS.txt']
        self.assertEqual({rel: sha_file(os.path.join(tmp, rel)) for rel in before}, before)
        mine = {rel: sha_file(os.path.join(SRC, rel)) for rel in PG1I_BUILT}
        rc, o = self.build(MAKER)                                 # без --out: в свою папку, где файлы уже лежат
        self.assertEqual(rc, 4, o)
        self.assertEqual({rel: sha_file(os.path.join(SRC, rel)) for rel in PG1I_BUILT}, mine)

    def test_builder_refuses_other_sources(self):
        """исходник pg1h_drone или тестов pg1h изменён хоть на байт, или drone.py не pg1i - сборщик ничего не пишет"""
        k = self.kit_copy()
        maker = os.path.join(k, 'pg1i_drone', 'make_pg1i_step.py')
        out = tempfile.mkdtemp(dir=SB)
        rc, o = self.build(maker, out, pkg=PKG_DRONE_OLD)         # вместо pg1i подложен pg1g
        self.assertEqual(rc, 4, o)
        self.assertIn('drone.py пакета', o)
        self.assertEqual(os.listdir(out), [])
        for rel in ('pg1h_drone/run_pg1h.py', 'pg1h_drone/pi/pg1h_install.sh', 'pg1h_drone/pi/pg1h_node.sh', 'pg1h_drone/92h_ustanovka_pg1h_e6b1.command',
                    'tests/test_pg1h_step.py', 'tests/control_porcha_pg1h_step.py'):
            p = os.path.join(k, rel)
            keep = open(p, 'rb').read()
            open(p, 'wb').write(keep.replace(b'drone', b'dronE', 1))
            rc, o = self.build(maker, out)
            open(p, 'wb').write(keep)
            self.assertEqual(rc, 4, rel)
            self.assertIn('sha256', o, rel)
            self.assertEqual(os.listdir(out), [], rel)
        self.assertEqual(self.build(maker, out)[0], 0)            # а из нетронутых исходников собирает

    def test_sums_and_drone_py(self):
        rows = open(os.path.join(STEP, 'SHA256SUMS.txt'), encoding='utf-8').read().split('\n')
        self.assertEqual(rows[-1], '')
        got = {}
        for r in rows[:-1]:
            m = re.fullmatch(r'([0-9a-f]{64}) \*\./(pi/pg1i_(?:check|install|node|rollback)\.sh)', r)
            self.assertTrue(m, r)
            got[m.group(2)] = m.group(1)
        self.assertEqual(sorted(got), ['pi/pg1i_check.sh', 'pi/pg1i_install.sh', 'pi/pg1i_node.sh', 'pi/pg1i_rollback.sh'])
        for rel, s in got.items():
            self.assertEqual(sha_file(os.path.join(STEP, rel)), s, rel)
        self.assertEqual(sha_file(os.path.join(STEP, 'files', 'drone.py')), PG1I_HASH)
        self.assertEqual(open(os.path.join(STEP, 'files', 'drone.py'), 'rb').read(), open(PKG_DRONE, 'rb').read())

    def test_table_literals(self):
        self.assertEqual((rp.SHA['drone_old'], rp.SHA['drone_new']), (PG1G_HASH, PG1I_HASH))
        self.assertEqual(rp.ROWS, [['dr', DR, PG1G_HASH, PG1I_HASH, 'drone', '-']])
        self.assertEqual([tuple(c) for c in rp.CTX], CTX7)
        self.assertEqual(rp.PKG_FILES, [('drone', 'files/drone.py', PG1I_HASH)])
        self.assertEqual(rp.name_of(PG1G_HASH), 'drone.py pg1g (6972e3c1)')
        self.assertEqual(rp.name_of(PG1I_HASH), 'drone.py pg1i (edc2c854)')

    def test_code_is_pg1g_code(self):
        """run_pg1i.py = run_pg1g.py строка в строку; отличаются только строки с именами версий, суммами, окнами и шапкой"""
        a = open(os.path.join(OLD, 'run_pg1g.py'), encoding='utf-8').read().split('\n')
        b = open(os.path.join(STEP, 'run_pg1i.py'), encoding='utf-8').read().split('\n')
        self.assertEqual(len(a), len(b))
        tok = re.compile(r'[0-9a-f]{64}|pg1[efghi]|PG1[EFGHI]|dab1b608|cead4e98|6972e3c1|ebf11068|edc2c854|9[1-4][fghi](?![0-9A-Za-z])|Claude, (?:0[45]|1[57])\.12|pg1_drone')
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                self.assertTrue(tok.search(x) and tok.search(y), 'строка %d: %r -> %r' % (i + 1, x, y))
                self.assertEqual(tok.sub('#', x), tok.sub('#', y)) if i > 3 else None


PG1G_HASH = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'
PG1I_HASH = 'edc2c854693e397ced47e8a09f73d1269c0a883e3abe45a831a4da7692c8a88f'
PKG_DRONE_OLD = find_file(['drone_pkg_pg1g_e6b1_20261205/files/drone.py'], PG1G_HASH)


class H_Commands(H_Commands):
    def test_static(self):
        self.assertEqual(sorted(glob.glob(os.path.join(STEP, '*.command'))), sorted(os.path.join(STEP, w[0]) for w in self.W.values()))
        for k, (new, _old, _changed) in self.W.items():
            p = os.path.join(STEP, new)
            a = self.text(k)
            self.assertEqual(a[0], '#!/bin/zsh', k)
            self.assertTrue(os.access(p, os.X_OK), k)
            self.assertEqual(REAL_RUN(['/bin/zsh', '-n', p]).returncode, 0, k)
            ch = k in ('92i', '93i')
            self.assertTrue(a[1].startswith('echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (' if ch else 'echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 ('), k)
            self.assertEqual(bool(re.match(r'^echo "ТОЛЬКО ЧТЕНИЕ[,: ]', a[1])), not ch, k)
            self.assertTrue(a[1].endswith('"') and a[1].count('"') == 2 and '$' not in a[1] and '`' not in a[1] and '\\' not in a[1], k)
            body = '\n'.join(a)
            self.assertEqual('[[ -t 0 && -t 1 ]]' in body, ch, k)
            self.assertEqual(re.findall(r'run_\w+\.py', body), ['run_pg1i.py', 'run_pg1i.py'], k)
            self.assertNotRegex(body, r'run_pg1g?\.py|pi/pg1g?_|PG1G?_E6B1|\.cmd\b')
            b = open(os.path.join(OLD, new.replace('i_', 'g_', 1).replace('pg1i', 'pg1g')), encoding='utf-8').read().split('\n')
            self.assertEqual(len(a), len(b), k)
            tok = re.compile(r'[0-9a-f]{64}|pg1[efghi]|PG1[EFGHI]|dab1b608|cead4e98|6972e3c1|ebf11068|edc2c854|9[1-4][fghi](?![0-9A-Za-z])|Claude, (?:0[45]|1[57])\.12|pg1_drone')
            for i, (x, y) in enumerate(zip(b, a)):
                if x != y:
                    self.assertTrue(tok.search(x) and tok.search(y), (k, i + 1))


if __name__ == '__main__':
    unittest.main(verbosity=2)
