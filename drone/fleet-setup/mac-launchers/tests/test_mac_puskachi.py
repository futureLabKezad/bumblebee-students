# -*- coding: utf-8 -*-
"""test_mac_puskachi.py (Claude, 30.11.2026): тесты пускачей Мака mac_puskachi_e6b1_20261130. К дрону не подключается: ни ssh, ни сети.
Запуск на Маке:  /usr/bin/python3 -I tests/test_mac_puskachi.py      (из корня папки; песочница - копия папки во временной папке, сама папка не меняется)

Главное: сборка скриптов Pi и вердикты сверяются с ТЕМ, ЧТО ДЕЛАЛ ПК (PowerShell), - эталоны в tests/golden:
  * 90 и 80 - настоящие чтения e6b1 30.11 (скрипт Pi байт в байт, журнал вердикта);
  * 81/82/83 - прогон тестов ПК drone_pkg_hb4_e6b1_20261130/tests/run_20261130_101052 (те же части Pi): все скрипты Pi байт в байт и все вердикты по тем же ответам;
  * сборка 92/93/91/94 - общая с run_floor.ps1: проверяется на настоящих скриптах floor_hold ПК 27.11 (проверка, установка, узел) байт в байт,
    вставка CTX (только у pg1) - отдельно; вердикты 91/94 - на настоящих чтениях e6b1 27.11 (как F_Node в tests/test_pg1_step.py ПК).
"""
import base64
import datetime
import glob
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
assert os.path.isdir(os.path.join(LOCAL, 'drone_pkg_floor_hold_e6b1_20261127')), 'нет проекта рядом: задайте BB_TEST_LOCAL'
GOLD = os.path.join(TESTS, 'golden')
PCRUN = os.path.join(GOLD, 'pc_hb4_run_101052')
FLOOR = os.path.join(LOCAL, 'drone_pkg_floor_hold_e6b1_20261127')
SB = tempfile.mkdtemp(prefix='mac puskachi sb ')     # с пробелом в пути, как у папки проекта (М6)
ROOT = os.path.join(SB, 'pkg')
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns('tests', 'out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens'))
for d in ('hb4/out', 'pg1_drone/out', 'pg1_chtenie/out', 'out'):
    os.makedirs(os.path.join(ROOT, d), exist_ok=True)
for sub in ('lib', 'hb4', 'pg1_drone', 'pg1_chtenie', 'posle_poleta'):
    sys.path.insert(0, os.path.join(ROOT, sub))
bb = importlib.import_module('bb_mac')
run_hb4 = importlib.import_module('run_hb4')
run_pg1 = importlib.import_module('run_pg1')
run_rates = importlib.import_module('run_rates')
bb_tools = importlib.import_module('bb_tools')
run_after = importlib.import_module('run_after_flight')
GOOD_TARGET = open(os.path.join(ROOT, 'target.conf'), encoding='utf-8').read()
SHA = run_pg1.SHA
N = [0]


def fresh_out():
    N[0] += 1
    d = os.path.join(SB, 'out_%03d' % N[0])
    os.makedirs(d)
    return d


def call(mod, argv, t=None, out=None):
    """main() в песочнице; ответ (код, журнал, папка out, вывод)."""
    out = out or fresh_out()
    os.environ['BB_KIT_OUT'] = out
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            code = mod.main(argv, t=t) if t is not None else mod.main(argv)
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


def pc_text(p):
    return open(p, encoding='utf-8-sig').read().replace('\r\n', '\n')


SKIP = re.compile(r'^(ТЕСТ НА (ПК|МАКЕ)|Скрипт для Pi|ssh:|Проверяю|На связи|Читаю|Считаю|Меняю|Код ssh|stderr|Журнал:|Файлы пакета|Файл пакета|Скрипты Pi шага|Разрешение:)')


def verdict_lines(text):
    return [l for l in text.replace('\r\n', '\n').split('\n')[1:] if l and not SKIP.match(l)]


def ts(s):
    return datetime.datetime.strptime(s, '%Y%m%d_%H%M%S')


def hb_gate(out, **ov):
    p80 = 'hb4_check_20261130_102340.log'
    if not os.path.exists(os.path.join(out, p80)):
        shutil.copy(os.path.join(GOLD, p80), os.path.join(out, p80))
    g = {'ШАГ': '81', 'ДАТА': '2026-12-01 10:00', 'HOST': 'bumblebee-e6b1', 'IP': '192.0.2.21', 'СТРОКА': run_hb4.LINE, 'ПЛАТА': 'PX4_FMU_V6C', 'ПОРТ': '/dev/ttyS5',
         'ЧТЕНИЕ_80': p80, 'ИТОГ_GAZEBO': 'тест', 'НЕЗАВИСИМАЯ_ПРОВЕРКА': 'тест', 'СЛОВА_ВЛАДЕЛЬЦА': 'тест', 'СОЗДАЛ': 'чат 1'}
    g.update(ov)
    put(os.path.join(ROOT, 'hb4', 'gates', 'HB4_E6B1_APPROVED.txt'), ''.join('%s=%s\n' % (k, v) for k, v in g.items() if v is not None))


def pg_gate(**ov):
    g = {'ШАГ': '92', 'ДАТА': '2026-12-01 10:00', 'HOST': 'bumblebee-e6b1', 'IP': '192.0.2.21', 'DRONE_PY_OLD_SHA256': SHA['drone_old'], 'DRONE_PY_SHA256': SHA['drone_new'],
         'HB4_81': 'hb4_install_20261201_100000.log', 'ИТОГ_GAZEBO': 'тест', 'НЕЗАВИСИМАЯ_ПРОВЕРКА': 'тест', 'СЛОВА_ВЛАДЕЛЬЦА': 'тест', 'СОЗДАЛ': 'чат 1'}
    g.update(ov)
    put(os.path.join(ROOT, 'pg1_drone', 'gates', 'PG1_E6B1_APPROVED.txt'), ''.join('%s=%s\n' % (k, v) for k, v in g.items() if v is not None))


def put(p, text):
    if os.path.exists(p):
        os.replace(p, p + '.aside_%d' % N[0])
        N[0] += 1
    if text is not None:
        open(p, 'w', encoding='utf-8').write(text)


def hb81_log(result_line):
    p = os.path.join(ROOT, 'hb4', 'out', 'hb4_install_20261201_100000.log')
    put(p, None if result_line is None else 'журнал 81 (тест)\n' + result_line + '\n')


def rawfile(text):
    fd, p = tempfile.mkstemp(prefix='raw_', suffix='.txt', dir=SB)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    return p


class A_Generation(unittest.TestCase):
    def test_90_rates_byte_for_byte(self):
        code, log, out, _ = call(run_rates, ['--generate-only'])
        self.assertEqual(code, 0, log)
        self.assertEqual(gen_of(out), open(os.path.join(GOLD, 'rates_20261130_102300.generated.sh'), 'rb').read())

    def test_80_check_byte_for_byte(self):
        for st in ('20261130_102340', '20261130_100953'):
            code, log, out, _ = call(run_hb4, ['check', '--generate-only'], t=ts(st))
            self.assertEqual(code, 0, log)
            self.assertEqual(gen_of(out), open(os.path.join(GOLD, 'hb4_check_%s.generated.sh' % st), 'rb').read(), st)

    def test_hb4_all_pc_test_scripts_byte_for_byte(self):
        """все скрипты Pi прогона тестов ПК 30.11 10:10 (check, install, rollback, after) - байт в байт"""
        n = 0
        for g in sorted(glob.glob(os.path.join(PCRUN, '*.generated.sh'))):
            m = re.match(r'hb4_(check|install|rollback|after)_(\d{8}_\d{6})\.generated\.sh$', os.path.basename(g))
            mode, st = m.group(1), m.group(2)
            out = fresh_out()
            argv = [mode, '--generate-only'] + {'install': ['--safety', 'DISARMED-HB4'], 'rollback': ['--safety', 'DISARMED-OTKAT']}.get(mode, [])
            if mode == 'install':
                hb_gate(out)
            code, log, out, _ = call(run_hb4, argv, t=ts(st), out=out)
            self.assertEqual(code, 0, log)
            self.assertEqual(gen_of(out), open(g, 'rb').read(), os.path.basename(g))
            n += 1
        self.assertGreaterEqual(n, 20)

    def test_pg1_assembly_on_real_floor_hold_scripts_of_27_11(self):
        S = {'drone_old': 'fa6abf8b545b356ecdd5291417625ee77b58ef862fe7f3b00486dc8ef72d0c9c', 'drone_new': '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738',
             'launch_old': '5c867929421f7b5fa4d8f4a6d4816258afe7d0d9e196c04a612ee9a97b4ca483', 'launch_new': '4f2d1008e349eb648ca826998963178a1df05a8ac00a8ac51e57c490a2f48f36',
             'lsrc_old': '62be01dbb13305bca321d538690252863dedadb8a376e65e54d9f6c15116bf15', 'lsrc_new': '9e7c84cc8bbfb7c3bdeb4fc4539d00cd423cbeacb75861382c713407c496ef06',
             'floor_new': '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959',
             'cmake_old': 'f4b45d19dd6a62d58490724fcafcfe56ee45bc1963838b671d17d333bf70d59a', 'cmake_new': 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554'}
        rows = [['dr', 'ros2_ws/src/bumblebee/examples/drone.py', S['drone_old'], S['drone_new'], 'drone', '-'],
                ['ls', 'ros2_ws/src/bumblebee/launch/bumblebee.launch.py', S['lsrc_old'], S['lsrc_new'], 'launchsrc', '-'],
                ['li', 'bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py', S['launch_old'], S['launch_new'], 'launch', '-'],
                ['fs', 'ros2_ws/src/bumblebee/src/python/floor_frame.py', '-', S['floor_new'], 'floor', '755'],
                ['fi', 'bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py', '-', S['floor_new'], 'floor', '755'],
                ['cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', S['cmake_old'], S['cmake_new'], 'cmake', '-']]
        files = [('drone', 'files/drone.py', 0), ('launch', 'files/bumblebee.launch.py', 0), ('launchsrc', 'files/bumblebee.launch_src.py', 0),
                 ('floor', 'files/floor_frame.py', 0), ('cmake', 'files/CMakeLists.txt', 0)]

        def fail(m, c):
            raise AssertionError(m)
        for mode, gold in (('check', 'floor_check_20261127_092457'), ('install', 'floor_install_20261127_093839'), ('node', 'floor_node_20261127_094351')):
            tpl = os.path.join(FLOOR, 'pi', 'floor_%s.sh' % mode)
            t = run_pg1.assemble(bb.read_text(tpl), tpl, mode, 'bumblebee-e6b1', gold.split('_', 2)[2], rows, [], files, FLOOR, False, fail)
            self.assertEqual(t.encode('utf-8'), open(os.path.join(FLOOR, 'out', gold + '.generated.sh'), 'rb').read(), gold)

    def test_pg1_own_scripts(self):
        pi = os.path.join(ROOT, 'pg1_drone', 'pi')
        for mode in ('check', 'node'):
            code, log, out, _ = call(run_pg1, [mode, '--generate-only'], t=ts('20261201_101010'))
            self.assertEqual(code, 0, log)
            want = bb.read_text(os.path.join(pi, 'pg1_%s.sh' % mode)).replace('__BB_TARGET_HOST__', 'bumblebee-e6b1')
            self.assertEqual(gen_of(out).decode('utf-8'), want)
        hb81_log('# RESULT installed: extras.txt written')
        pg_gate()
        code, log, out, _ = call(run_pg1, ['install', '--safety', 'SERVICE-PG1', '--generate-only'], t=ts('20261201_101011'))
        self.assertEqual(code, 0, log)
        g = gen_of(out).decode('utf-8')
        self.assertIn('\nSTAMP=20261201_101011\n', g)
        self.assertIn('\ndr ros2_ws/src/bumblebee/examples/drone.py %s %s drone -\n' % (SHA['drone_old'], SHA['drone_new']), g)
        for c in run_pg1.CTX:
            self.assertIn('\n' + ' '.join(c) + '\n', g)
        m = re.search(r"(?m)^F_drone='([A-Za-z0-9+/=]+)'$", g)
        self.assertEqual(base64.b64decode(m.group(1)), open(os.path.join(ROOT, 'pg1_drone', 'files', 'drone.py'), 'rb').read())
        self.assertNotIn('__BB_TARGET_HOST__', g)
        self.assertNotRegex(g, r'(?m)^#@@')
        code, log, out, _ = call(run_pg1, ['rollback', '--safety', 'SERVICE-OTKAT', '--generate-only'], t=ts('20261201_101012'))
        self.assertEqual(code, 0, log)
        g = gen_of(out).decode('utf-8')
        self.assertNotIn('F_drone=', g)
        self.assertNotRegex(g, r'(?m)^#@@')
        tpl = bb.read_text(os.path.join(pi, 'pg1_rollback.sh')).replace('__BB_TARGET_HOST__', 'bumblebee-e6b1')
        self.assertEqual(g, tpl.replace('#@@STAMP@@\n', 'STAMP=20261201_101012\n').replace('#@@TABLE@@\n', ' '.join(run_pg1.ROWS[0]) + '\n').replace('#@@FILES@@\n', '\n'))


class B_Verdicts(unittest.TestCase):
    def test_90_on_real_reading(self):
        code, log, out, _ = call(run_rates, ['--from-raw', os.path.join(GOLD, 'rates_20261130_102300.txt')])
        self.assertEqual(code, 0)
        self.assertEqual(verdict_lines(log), verdict_lines(pc_text(os.path.join(GOLD, 'rates_20261130_102300.log'))))
        code, log, out, _ = call(run_rates, ['--from-raw', rawfile('RATE x 1\n')])
        self.assertEqual(code, 4)
        self.assertIn('# VERDICT NOT_READ', log)

    def test_80_on_real_readings(self):
        for st in ('20261130_102340', '20261130_100953'):
            code, log, out, _ = call(run_hb4, ['check', '--from-raw', os.path.join(GOLD, 'hb4_check_%s.txt' % st)], t=ts(st))
            self.assertEqual(code, 0)
            self.assertEqual(verdict_lines(log), verdict_lines(pc_text(os.path.join(GOLD, 'hb4_check_%s.log' % st))))
            self.assertIn('# VERDICT OK_FOR_INSTALL', log)

    def test_hb4_all_pc_test_verdicts(self):
        """все журналы ПК, где вердикт выносился по файлу ответа (-FromRaw): тот же журнал на Маке"""
        n = 0
        for lp in sorted(glob.glob(os.path.join(PCRUN, '*.log'))):
            pc = pc_text(lp)
            m = re.search(r'вывод Pi читается из файла .*[\\/](raw_[0-9a-f]+\.txt)', pc)
            if not m:
                continue
            mode, st = re.match(r'hb4_(\w+?)_(\d{8}_\d{6})\.log$', os.path.basename(lp)).groups()
            out = fresh_out()
            argv = [mode, '--from-raw', os.path.join(PCRUN, m.group(1))] + {'install': ['--safety', 'DISARMED-HB4'], 'rollback': ['--safety', 'DISARMED-OTKAT']}.get(mode, [])
            if mode == 'install':
                hb_gate(out)
            code, log, out, _ = call(run_hb4, argv, t=ts(st), out=out)
            self.assertEqual(verdict_lines(log), verdict_lines(pc), os.path.basename(lp))
            n += 1
        self.assertGreaterEqual(n, 8)

    def test_94_node_on_real_reading_of_27_11(self):
        real = open(os.path.join(GOLD, 'floor_node_20261127_094351.txt'), encoding='utf-8').read()
        as_now = real.replace('BB_FLOOR_NODE_DONE', 'BB_PG1_NODE_DONE')
        code, log, _, _ = call(run_pg1, ['node', '--from-raw', rawfile(as_now)])
        self.assertEqual(code, 5, log)
        self.assertEqual(re.findall(r'НЕ ТАК: (.*)', log), ['drone.py не pg1e (сторож)'])
        code, log, _, _ = call(run_pg1, ['node', '--from-raw', rawfile(as_now.replace(SHA['drone_old'], SHA['drone_new']))])
        self.assertEqual(code, 0, log)
        self.assertIn('# VERDICT READ OK', log)
        code, log, _, _ = call(run_pg1, ['node', '--from-raw', rawfile(real.replace(SHA['drone_old'], SHA['drone_new']))])
        self.assertEqual(code, 4)
        code, log, _, _ = call(run_pg1, ['node', '--from-raw', rawfile(as_now.replace(SHA['drone_old'], SHA['drone_new']).replace(SHA['floor_fh'], SHA['cmake_fh']))])
        self.assertEqual(code, 5)
        self.assertIn('floor_frame.py в оверлее не «после»', log)
        # то же чтение - журнал Мака совпадает с журналом ПК 73 (кроме имён: floor -> pg1, «не pg1e» - новое)
        code, log, _, _ = call(run_pg1, ['node', '--from-raw', rawfile(as_now.replace(SHA['drone_old'], SHA['drone_new']))])
        cut = lambda l: re.sub(r'  \(это .*\)$', '', l)     # подписи сумм у pg1 и floor_hold свои (как на ПК)
        mac = [cut(l) for l in verdict_lines(log) if not l.startswith(('PF_FILE dr ', '# VERDICT'))]
        pc = [cut(l.replace('BB_FLOOR_', 'BB_PG1_')) for l in verdict_lines(pc_text(os.path.join(GOLD, 'floor_node_20261127_094351.log'))) if not l.startswith(('PF_FILE dr ', '# VERDICT'))]
        self.assertEqual(mac, pc)

    def test_80_already_needs_board_and_port(self):
        base = 'HB_RATE 4.00 Hz\nHB_ARMED false\nBOARD %s\nPI_LINK_DEV %s\nEXTRAS ours mavlink stream -d /dev/ttyS5 -s HEARTBEAT -r 4\nRESULT read ok\nHB4_DONE read 0\n'
        for board, dev, want in (('PX4_FMU_V6C', '/dev/ttyS5', 'ALREADY'), ('PX4_FMU_V6X', '/dev/ttyS5', 'NOT_FOR_INSTALL'), ('PX4_FMU_V6C', '/dev/ttyS6', 'NOT_FOR_INSTALL')):
            code, log, _, _ = call(run_hb4, ['check', '--from-raw', rawfile(base % (board, dev))])
            self.assertEqual(code, 0)
            self.assertIn('# VERDICT ' + want + '\n', log, (board, dev))

    def test_83_rate_limits(self):
        base = 'HB_RATE %s Hz\nPI_LINK_DEV /dev/ttyS5\nEXTRAS ours mavlink stream -d /dev/ttyS5 -s HEARTBEAT -r 4\nRESULT read ok\nHB4_DONE after 0\n'
        for rate, want in (('3.49', 5), ('3.50', 0), ('4.02', 0), ('4.50', 0), ('4.51', 5), ('1.00', 5), ('NaN', 5), ('abc', 5)):
            code, log, _, _ = call(run_hb4, ['after', '--from-raw', rawfile(base % rate)])
            self.assertEqual(code, want, rate)
            self.assertIn('# VERDICT ' + ('OK' if want == 0 else 'NOT_OK') + '\n', log, rate)
        code, log, _, _ = call(run_hb4, ['after', '--from-raw', rawfile((base % '4.0').replace('EXTRAS ours', 'EXTRAS other'))])
        self.assertEqual(code, 5)

    def test_94_camera_fix_and_service(self):
        real = open(os.path.join(GOLD, 'floor_node_20261127_094351.txt'), encoding='utf-8').read().replace('BB_FLOOR_NODE_DONE', 'BB_PG1_NODE_DONE').replace(SHA['drone_old'], SHA['drone_new'])
        self.assertIn(run_pg1.CAMERA_FIX, real)
        code, log, _, _ = call(run_pg1, ['node', '--from-raw', rawfile(real.replace(run_pg1.CAMERA_FIX, SHA['cmake_fh']))])
        self.assertEqual(code, 5)
        self.assertEqual(re.findall(r'НЕ ТАК: (.*)', log), ['camera_fix.py оверлея не r2m_cam (e133481d): камеру кто-то менял'])
        code, log, _, _ = call(run_pg1, ['node', '--from-raw', rawfile(re.sub(r'(?m)^PF_SVC bumblebee active', 'PF_SVC bumblebee inactive', real))])
        self.assertEqual(code, 5)
        self.assertIn('служба bumblebee не active', log)

    def _check_raw(self, dr, ctx_shas=None, pp='/home/lb/bench_ws/r2j/install/bumblebee'):
        ctx_shas = ctx_shas or {c[0]: c[2] for c in run_pg1.CTX}
        lines = ['PF_FILE dr ros2_ws/src/bumblebee/examples/drone.py ' + dr]
        lines += ['PF_FILE %s %s %s' % (c[0], c[1], ctx_shas[c[0]]) for c in run_pg1.CTX]
        lines += ['PF_PKGPREFIX ' + pp, 'PF_SVC bumblebee active', 'PF_STACK 7', 'BB_PG1_CHECK_DONE']
        return rawfile('\n'.join(lines) + '\n')

    def test_91_check_verdicts(self):
        code, log, _, _ = call(run_pg1, ['check', '--from-raw', self._check_raw(SHA['drone_old'])])
        self.assertEqual(code, 0)
        self.assertIn('floor_hold (5 мест) стоит целиком', log)
        self.assertIn('Можно ставить сторож (92)', log)
        self.assertIn('(это drone.py floor_hold, без сторожа (61e9bd87))', log)
        code, log, _, _ = call(run_pg1, ['check', '--from-raw', self._check_raw(SHA['drone_new'])])
        self.assertIn('Сторож уже стоит', log)
        code, log, _, _ = call(run_pg1, ['check', '--from-raw', self._check_raw(SHA['drone_r2j'])])
        self.assertIn('ставить нельзя', log)
        bad = {c[0]: c[2] for c in run_pg1.CTX}
        bad['cm'] = 'f4b45d19dd6a62d58490724fcafcfe56ee45bc1963838b671d17d333bf70d59a'
        code, log, _, _ = call(run_pg1, ['check', '--from-raw', self._check_raw(SHA['drone_old'], bad)])
        self.assertIn('НЕ целиком', log)
        self.assertIn('ставить нельзя', log)
        code, log, _, _ = call(run_pg1, ['check', '--from-raw', self._check_raw(SHA['drone_old'], pp='/opt/ros')])
        self.assertIn('ставить нельзя', log)
        code, log, _, _ = call(run_pg1, ['check', '--from-raw', rawfile('PF_FILE dr x ' + SHA['drone_old'] + '\n')])
        self.assertEqual(code, 4)
        # настоящая сверка 70 e6b1 27.11 (до floor_hold, drone.py r2j): ставить нельзя
        real = open(os.path.join(GOLD, 'floor_check_20261127_092457.txt'), encoding='utf-8').read().replace('BB_FLOOR_CHECK_DONE', 'BB_PG1_CHECK_DONE')
        code, log, _, _ = call(run_pg1, ['check', '--from-raw', rawfile(real)])
        self.assertEqual(code, 0)
        self.assertIn('drone.py r2j, floor_hold нет', log)
        self.assertIn('ставить нельзя', log)

    def test_92_93_verdicts(self):
        hb81_log('# RESULT installed: extras.txt written')
        pg_gate()
        ok_ctx = '\n'.join('PF_CTX %s %s OK' % (c[0], c[1]) for c in run_pg1.CTX)
        done = 'PF_STATE files=1 x\nPF_CHECK dr ros2_ws/src/bumblebee/examples/drone.py OK\n' + ok_ctx + '\nBB_PG1_INSTALL_DONE ok\n'
        cases = [(done, 0, '# VERDICT DONE'), (done.replace(ok_ctx, ''), 6, '# VERDICT PARTIAL_OR_UNKNOWN'), ('BB_PG1_ALREADY guard\n', 3, '# VERDICT ALREADY'),
                 ('BB_PG1_STOP drone.py is not 61e9bd87\n', 4, '# VERDICT REFUSED'), ('PF_BEGIN_REPLACE dr\nBB_PG1_STOP mv failed\n', 6, '# VERDICT PARTIAL_OR_UNKNOWN'),
                 ('PF_HOST bumblebee-e6b1\n', 6, '# VERDICT PARTIAL_OR_UNKNOWN')]
        for raw, want, v in cases:
            code, log, _, _ = call(run_pg1, ['install', '--safety', 'SERVICE-PG1', '--from-raw', rawfile(raw)])
            self.assertEqual(code, want, raw)
            self.assertIn(v, log)
        rb = 'PF_STATE files=1 x\nPF_CHECK dr ros2_ws/src/bumblebee/examples/drone.py OK\nBB_PG1_ROLLBACK_DONE ok\n'
        code, log, _, _ = call(run_pg1, ['rollback', '--safety', 'SERVICE-OTKAT', '--from-raw', rawfile(rb)])
        self.assertEqual(code, 0)
        code, log, _, _ = call(run_pg1, ['rollback', '--safety', 'SERVICE-OTKAT', '--from-raw', rawfile('BB_PG1_ALREADY_OLD x\n')])
        self.assertEqual(code, 3)


class C_Gates(unittest.TestCase):
    def test_hb4_gate(self):
        out = fresh_out()
        hb_gate(out)
        code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--generate-only'], out=out)
        self.assertEqual(code, 0, log)
        self.assertIn('Разрешение: 2026-12-01 10:00; дрон bumblebee-e6b1; чтение 80: hb4_check_20261130_102340.log', log)
        bads = [({'ШАГ': '80'}, 'ШАГ не 81'), ({'HOST': 'bumblebee-20ec'}, 'HOST не'), ({'IP': '192.0.2.26'}, 'IP не'),
                ({'СТРОКА': run_hb4.LINE.replace('-r 4', '-r 10')}, 'СТРОКА не'), ({'ПЛАТА': 'PX4_FMU_V6X'}, 'ПЛАТА не'), ({'ПОРТ': '/dev/ttyS6'}, 'ПОРТ не'),
                ({'ЧТЕНИЕ_80': 'hb4_check_20261130_100953.log'}, 'ЧТЕНИЕ_80'), ({'ЧТЕНИЕ_80': '../x.log'}, 'ЧТЕНИЕ_80'), ({'ИТОГ_GAZEBO': ''}, 'пустое ИТОГ_GAZEBO'),
                ({'СЛОВА_ВЛАДЕЛЬЦА': None}, 'пустое СЛОВА_ВЛАДЕЛЬЦА'), ({'СОЗДАЛ': 'чат GCS'}, 'СОЗДАЛ не')]
        for ov, why in bads:
            out = fresh_out()
            hb_gate(out, **ov)
            code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--generate-only'], out=out)
            self.assertEqual(code, 4, ov)
            self.assertIn(why, log, ov)
            self.assertIsNone(gen_of(out), ov)
        out = fresh_out()
        hb_gate(out)
        open(os.path.join(ROOT, 'hb4', 'gates', 'HB4_E6B1_APPROVED.txt'), 'a', encoding='utf-8').write('ШАГ=81\n')
        code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--generate-only'], out=out)
        self.assertEqual(code, 4)
        self.assertIn('ключи повторяются: ШАГ', log)
        out = fresh_out()
        hb_gate(out)
        shutil.copy(os.path.join(GOLD, 'hb4_check_20261130_102340.log'), os.path.join(out, 'hb4_check_20261130_111111.log'))
        txt = open(os.path.join(out, 'hb4_check_20261130_111111.log'), encoding='utf-8-sig').read().replace('OK_FOR_INSTALL', 'NOT_FOR_INSTALL')
        open(os.path.join(out, 'hb4_check_20261130_111111.log'), 'w', encoding='utf-8').write(txt)
        hb_gate(out, ЧТЕНИЕ_80='hb4_check_20261130_111111.log')
        code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--generate-only'], out=out)
        self.assertEqual(code, 4)
        self.assertIn('нет «# VERDICT OK_FOR_INSTALL»', log)
        put(os.path.join(ROOT, 'hb4', 'gates', 'HB4_E6B1_APPROVED.txt'), None)
        code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--generate-only'])
        self.assertEqual(code, 4)
        self.assertIn('нет разрешения', log)

    def test_pg1_gate(self):
        hb81_log('# RESULT installed: extras.txt written')
        pg_gate()
        code, log, out, _ = call(run_pg1, ['install', '--safety', 'SERVICE-PG1', '--generate-only'])
        self.assertEqual(code, 0, log)
        hb81_log('# RESULT already: extras.txt is exactly the line')
        code, log, out, _ = call(run_pg1, ['install', '--safety', 'SERVICE-PG1', '--generate-only'])
        self.assertEqual(code, 0, log)
        for line, ok in (('# RESULT refused: board', False), ('# result installed: extras.txt written', False), (None, False)):
            hb81_log(line)
            code, log, out, _ = call(run_pg1, ['install', '--safety', 'SERVICE-PG1', '--generate-only'])
            self.assertEqual(code, 4, line)
            self.assertIsNone(gen_of(out))
        hb81_log('# RESULT installed: extras.txt written')
        for ov, why in (({'ШАГ': '91'}, 'ШАГ не 92'), ({'HOST': 'bumblebee-2503'}, 'HOST не'), ({'IP': '192.0.2.72'}, 'IP не'),
                        ({'DRONE_PY_OLD_SHA256': SHA['drone_r2j']}, 'DRONE_PY_OLD_SHA256'), ({'DRONE_PY_SHA256': SHA['drone_old']}, 'DRONE_PY_SHA256 не'),
                        ({'HB4_81': 'hb4_install_x.log'}, 'HB4_81 не имя'), ({'HB4_81': 'hb4_install_20261201_999999.log'}, 'нет журнала 81'),
                        ({'ИТОГ_GAZEBO': ''}, 'пустой ИТОГ_GAZEBO'), ({'НЕЗАВИСИМАЯ_ПРОВЕРКА': None}, 'пустая НЕЗАВИСИМАЯ_ПРОВЕРКА'),
                        ({'СЛОВА_ВЛАДЕЛЬЦА': ''}, 'пустые СЛОВА_ВЛАДЕЛЬЦА'), ({'СОЗДАЛ': 'Claude'}, 'СОЗДАЛ не')):
            pg_gate(**ov)
            code, log, out, _ = call(run_pg1, ['install', '--safety', 'SERVICE-PG1', '--generate-only'])
            self.assertEqual(code, 4, ov)
            self.assertIn(why, log, ov)
            self.assertIsNone(gen_of(out), ov)


class C2_StricterThanPC(unittest.TestCase):
    def test_gate_key_case_and_control_chars(self):
        """М1: ШАГ= и шаг= - повтор (как хеш-таблица PowerShell); \\x1f не пробел (как .Trim .NET)"""
        out = fresh_out()
        hb_gate(out)
        open(os.path.join(ROOT, 'hb4', 'gates', 'HB4_E6B1_APPROVED.txt'), 'a', encoding='utf-8').write('шаг=99\n')
        code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--generate-only'], out=out)
        self.assertEqual(code, 4)
        self.assertIn('ключи повторяются', log)
        out = fresh_out()
        hb_gate(out, ШАГ='81\x1f')
        code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--generate-only'], out=out)
        self.assertEqual(code, 4)
        self.assertIn('ШАГ не 81', log)
        out = fresh_out()
        hb_gate(out, ШАГ='81\u00a0')                         # неразрывный пробел .NET снимает - разрешение годно, как на ПК
        code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--generate-only'], out=out)
        self.assertEqual(code, 0, log)
        hb81_log('# RESULT installed: extras.txt written')
        pg_gate()
        open(os.path.join(ROOT, 'pg1_drone', 'gates', 'PG1_E6B1_APPROVED.txt'), 'a', encoding='utf-8').write('host=bumblebee-20ec\n')
        code, log, _, _ = call(run_pg1, ['install', '--safety', 'SERVICE-PG1', '--generate-only'])
        self.assertEqual(code, 4)
        self.assertIn('ключи повторяются', log)

    def test_odd_codes_and_digits(self):
        """М2: код итога вне 0/3/4/6 - «итог неизвестен» (6); не латинские цифры - не число"""
        for c in ('256', '7', '1'):
            out = fresh_out()
            hb_gate(out)
            raw = 'RESULT installed: extras.txt written\nHB4_DONE install %s\n' % c
            code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--from-raw', rawfile(raw)], out=out)
            self.assertEqual(code, 6, c)
            self.assertIn('# RESULT installed', log)
        out = fresh_out()
        hb_gate(out)
        code, log, _, _ = call(run_hb4, ['install', '--safety', 'DISARMED-HB4', '--from-raw', rawfile('HB4_DONE install \u0660\n')], out=out)
        self.assertEqual(code, 6)
        self.assertIn('# VERDICT UNKNOWN', log)
        base = 'HB_RATE %s Hz\nPI_LINK_DEV /dev/ttyS5\nEXTRAS ours mavlink stream -d /dev/ttyS5 -s HEARTBEAT -r 4\nRESULT read ok\nHB4_DONE after 0\n'
        code, log, _, _ = call(run_hb4, ['after', '--from-raw', rawfile(base % '\u0664.\u0660\u0660')])
        self.assertEqual(code, 5)
        self.assertIsNone(bb.parse_double('\u0664.0'))
        self.assertEqual(bb.parse_double(' 4.02 '), 4.02)

    def test_changes_need_a_terminal_inside_python(self):
        """М4: 81/82/92/93 и 00/00b/01/02 без окна Терминала отказывают внутри Python до любой связи"""
        old = bb.ssh_ready
        def no_ssh(*a, **k):
            raise AssertionError('дошло до связи')
        bb.ssh_ready = no_ssh
        try:
            out = fresh_out()
            hb_gate(out)
            hb81_log('# RESULT installed: extras.txt written')
            pg_gate()
            for mod, argv in ((run_hb4, ['install', '--safety', 'DISARMED-HB4']), (run_hb4, ['rollback', '--safety', 'DISARMED-OTKAT']),
                              (run_pg1, ['install', '--safety', 'SERVICE-PG1']), (run_pg1, ['rollback', '--safety', 'SERVICE-OTKAT'])):
                code, log, _, o = call(mod, argv, out=out if mod is run_hb4 else None)
                self.assertEqual(code, 4, argv)
                self.assertIn('только из окна Терминала', log, argv)
            for fn in (lambda: bb_tools.mackey(False), lambda: bb_tools.mackey(True), lambda: bb_tools.service('stop'), lambda: bb_tools.service('start')):
                with redirect_stdout(io.StringIO()) as buf:
                    with self.assertRaises(SystemExit) as e:
                        fn()
                self.assertEqual(e.exception.code, 4)
                self.assertIn('только из окна Терминала', buf.getvalue())
        finally:
            bb.ssh_ready = old


STUB_SSH = r'''#!/usr/bin/python3 -I
# поддельный ssh для тестов: «дрон» - папка FAKE_DRONE (домашний каталог lb, служба). Сеть не трогает.
import os, subprocess, sys
a = sys.argv[1:]
cmd = a[-1]
d = os.environ['FAKE_DRONE']
home = os.path.join(d, 'home')
key = open(a[a.index('-i') + 1] + '.pub').read().strip()
ak = os.path.join(home, '.ssh', 'authorized_keys')
open(os.path.join(d, 'calls.log'), 'a').write(' '.join(a) + chr(10))
password = 'PubkeyAuthentication=no' in a
if os.environ.get('FAKE_DOWN'):
    sys.stderr.write('ssh: connect to host 192.0.2.21 port 22: Operation timed out' + chr(10)); sys.exit(255)
if password:
    if os.environ.get('FAKE_PW_FAIL'):
        sys.stderr.write('Permission denied (password).' + chr(10)); sys.exit(255)
elif not (os.path.exists(ak) and key in open(ak).read().splitlines()):
    sys.stderr.write('lb@192.0.2.21: Permission denied (publickey).' + chr(10)); sys.exit(255)
if cmd == 'bash -s':
    stub = os.path.join(d, 'stub')
    sys.exit(subprocess.run(['/bin/bash', '-s'], env={'HOME': home, 'PATH': stub + ':/usr/bin:/bin'}).returncode)
if 'echo HOST_OK' in cmd:
    print('HOST_OK'); sys.exit(0)
st = os.path.join(d, 'svc')
if cmd.startswith('sudo systemctl'):
    open(st, 'w').write(os.environ.get('FAKE_SVC_AFTER') or ('inactive' if ' stop ' in cmd else 'active')); print('[sudo] ok'); sys.exit(0)
if cmd == 'systemctl is-active bumblebee':
    print(open(st).read() if os.path.exists(st) else 'active'); sys.exit(0)
sys.exit(127)
'''


class H_MacKeyAndServiceFlows(unittest.TestCase):
    """М7: Python-часть 00/00b/01/02 целиком, с поддельным ssh (дрон - папка); окно Терминала и сверка ключа дрона здесь подменены"""

    def setUp(self):
        self.d = tempfile.mkdtemp(dir=SB)
        os.makedirs(os.path.join(self.d, 'home'))
        os.makedirs(os.path.join(self.d, 'stub'))
        open(os.path.join(self.d, 'stub', 'hostname'), 'w').write('#!/bin/sh\necho bumblebee-e6b1\n')
        os.chmod(os.path.join(self.d, 'stub', 'hostname'), 0o755)
        self.ssh = os.path.join(self.d, 'ssh')
        open(self.ssh, 'w').write(STUB_SSH)
        os.chmod(self.ssh, 0o755)
        self.keep = (bb.SSH, bb.ensure_known_host, bb.require_terminal, bb.now)
        tick = [datetime.datetime(2026, 12, 1, 10, 0, 0) + datetime.timedelta(hours=N[0])]     # свой час на каждый тест: имена журналов не совпадут
        N[0] += 1

        def now():                       # каждый вызов - новая секунда: журналы не совпадают по имени (запрет перезаписи)
            tick[0] += datetime.timedelta(seconds=1)
            return tick[0]
        bb.SSH, bb.ensure_known_host, bb.require_terminal, bb.now = self.ssh, (lambda c, l: None), (lambda l: None), now
        os.environ['FAKE_DRONE'] = self.d
        # Н1 (повторная проверка): настоящий ssh / ssh-keyscan в обход подмены - сразу падение теста, до сети
        self.keep_sp = (subprocess.Popen, subprocess.run)
        real_popen, real_run = self.keep_sp

        def guard(a):
            if a and os.path.basename(str(a[0])) in ('ssh', 'ssh-keyscan') and str(a[0]) != self.ssh:
                raise AssertionError('настоящий ' + str(a[0]) + ' в тесте без сети')
        subprocess.Popen = lambda a, *x, **k: (guard(a), real_popen(a, *x, **k))[1]
        subprocess.run = lambda a, *x, **k: (guard(a), real_run(a, *x, **k))[1]

    def tearDown(self):
        bb.SSH, bb.ensure_known_host, bb.require_terminal, bb.now = self.keep
        subprocess.Popen, subprocess.run = self.keep_sp
        for k in ('FAKE_DRONE', 'FAKE_PW_FAIL', 'FAKE_SVC_AFTER', 'FAKE_DOWN'):
            os.environ.pop(k, None)

    def run_fn(self, fn):
        with redirect_stdout(io.StringIO()) as buf:
            try:
                code = fn()
            except SystemExit as e:
                code = e.code
        return code, buf.getvalue()

    def ak(self):
        p = os.path.join(self.d, 'home', '.ssh', 'authorized_keys')
        return open(p).read() if os.path.exists(p) else None

    def test_mackey_add_already_undo(self):
        k = bb_tools.mac_pub()
        code, o = self.run_fn(lambda: bb_tools.mackey(False))
        self.assertEqual(code, 0, o)
        self.assertEqual(self.ak(), k + '\n')
        calls = open(os.path.join(self.d, 'calls.log')).read()
        self.assertIn('BatchMode=no', calls)
        self.assertIn('PubkeyAuthentication=no', calls)
        code, o = self.run_fn(lambda: bb_tools.mackey(False))
        self.assertEqual(code, 3, o)                      # уже прописан - без пароля
        code, o = self.run_fn(lambda: bb_tools.mackey(True))
        self.assertEqual(code, 0, o)
        self.assertEqual(self.ak(), '')
        code, o = self.run_fn(lambda: bb_tools.mackey(True))
        self.assertEqual(code, 4, o)                      # убирать нечего

    def test_guard_catches_real_ssh(self):
        with self.assertRaises(AssertionError):
            subprocess.run(['/usr/bin/ssh', '-V'])
        with self.assertRaises(AssertionError):
            subprocess.Popen(['/usr/bin/ssh-keyscan', '127.0.0.1'])

    def test_mackey_drone_offline_asks_no_password(self):
        os.environ['FAKE_DOWN'] = '1'
        try:
            code, o = self.run_fn(lambda: bb_tools.mackey(False))
        finally:
            os.environ.pop('FAKE_DOWN')
        self.assertEqual(code, 4, o)
        self.assertIn('Пароль не спрашиваю', o)
        self.assertNotIn('BatchMode=no', open(os.path.join(self.d, 'calls.log')).read())   # до ssh с паролем не дошло
        self.assertIsNone(self.ak())

    def test_mackey_wrong_password(self):
        os.environ['FAKE_PW_FAIL'] = '1'
        code, o = self.run_fn(lambda: bb_tools.mackey(False))
        self.assertEqual(code, 4, o)
        self.assertIsNone(self.ak())

    def test_service(self):
        os.makedirs(os.path.join(self.d, 'home', '.ssh'))
        open(os.path.join(self.d, 'home', '.ssh', 'authorized_keys'), 'w').write(bb_tools.mac_pub() + '\n')
        old_run = bb_tools.subprocess.run
        bb_tools.subprocess.run = lambda a, **k: old_run(a, **dict(k, stdin=subprocess.DEVNULL))
        try:
            for act, after, want in (('stop', None, 0), ('stop', 'failed', 0), ('start', None, 0), ('start', 'inactive', 5), ('stop', 'active', 5)):
                if after:
                    os.environ['FAKE_SVC_AFTER'] = after
                else:
                    os.environ.pop('FAKE_SVC_AFTER', None)
                code, o = self.run_fn(lambda: bb_tools.service(act))
                self.assertEqual(code, want, (act, after, o[-300:]))
        finally:
            bb_tools.subprocess.run = old_run
        self.assertIn('-t', open(os.path.join(self.d, 'calls.log')).read().split('\n')[1].split())


class I_RealSshPin(unittest.TestCase):
    """М6: настоящий ssh Мака с опциями пускачей и путём с пробелом; «дрон» - локальный sshd -i через ProxyCommand (без сети)"""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='pin test ', dir=SB)        # known_hosts - в папке с пробелами
        self.k = tempfile.mkdtemp(prefix='pin_keys_')                   # ключи sshd - без пробелов (AuthorizedKeysFile - список через пробел)
        for n in ('hk', 'uk', 'other'):
            subprocess.run(['/usr/bin/ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', os.path.join(self.k, n)], check=True)
        shutil.copy(os.path.join(self.k, 'uk.pub'), os.path.join(self.k, 'ak'))
        self.keep = (bb.KNOWN_HOSTS, bb.MAC_KEY)

    def tearDown(self):
        bb.KNOWN_HOSTS, bb.MAC_KEY = self.keep

    def ssh(self, host_pub, extra=()):
        kh = os.path.join(self.d, 'known hosts e6b1')
        open(kh, 'w').write('192.0.2.21 ssh-ed25519 ' + open(os.path.join(self.k, host_pub)).read().split()[1] + '\n')
        bb.KNOWN_HOSTS, bb.MAC_KEY = kh, os.path.join(self.k, 'uk')
        q = lambda x: "'" + x + "'"
        proxy = ('ProxyCommand=/usr/sbin/sshd -i -f /dev/null -h ' + q(os.path.join(self.k, 'hk')) + ' -o ' + q('AuthorizedKeysFile ' + os.path.join(self.k, 'ak'))
                 + ' -o StrictModes=no -o UsePAM=no -o LogLevel=ERROR')
        user = os.environ.get('USER') or os.getlogin()
        return subprocess.run([bb.SSH, '-v'] + bb.ssh_opts() + list(extra) + ['-o', proxy, user + '@192.0.2.21', 'echo PIN_OK'],
                              capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)

    def test_pinned_key_with_space_in_path(self):
        self.assertIn(' ', self.d)
        r = self.ssh('hk.pub')
        # ключ «дрона» найден в known_hosts по пути с пробелами и принят, вход по ключу прошёл (сеанс sshd без root не открывает - это не важно)
        self.assertIn('Host \'192.0.2.21\' is known and matches the ED25519 host key', r.stderr, r.stderr[-600:])
        self.assertIn('Authenticated to 192.0.2.21', r.stderr, r.stderr[-600:])
        self.assertNotIn('Host key verification failed', r.stderr)

    def test_wrong_host_key_stops_before_any_password(self):
        r = self.ssh('other.pub', extra=('-o', 'BatchMode=no', '-o', 'PubkeyAuthentication=no', '-o', 'PreferredAuthentications=keyboard-interactive,password'))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('Host key verification failed', r.stderr)
        self.assertNotIn('PIN_OK', r.stdout)


class D_Refusals(unittest.TestCase):
    def tearDown(self):
        open(os.path.join(ROOT, 'target.conf'), 'w', encoding='utf-8').write(GOOD_TARGET)

    def test_target_conf(self):
        for t in ('TARGET=bumblebee-XXXX 192.0.2.99\n', 'TARGET=bumblebee-20ec 192.0.2.26\n', 'TARGET=bumblebee-e6b1 192.0.2.72\n',
                  'TARGET=bumblebee-e6b1 192.0.2.21\nTARGET=bumblebee-e6b1 192.0.2.21\n', 'TARGET=bumblebee-e6b1  192.0.2.21\n',
                  'TARGET=bumblebee-E6B1 192.0.2.21\n', 'TARGET=bumblebee-1a2b 192.0.2.80\n', 'TARGET=bumblebee-e6b1 192.0.2.22\n', '# пусто\n'):
            open(os.path.join(ROOT, 'target.conf'), 'w', encoding='utf-8').write(t)
            importlib.reload(bb)
            for mod, argv in ((run_rates, ['--generate-only']), (run_hb4, ['check', '--generate-only']), (run_pg1, ['check', '--generate-only'])):
                code, log, out, o = call(mod, argv)
                self.assertEqual(code, 4, (t, mod.__name__))
                self.assertEqual(os.listdir(out), [], (t, mod.__name__))

    def test_read_target_each_rule(self):
        d = tempfile.mkdtemp(dir=SB)
        for line, ok, why in (('TARGET=bumblebee-e6b1 192.0.2.21', True, ''), ('TARGET=bumblebee-20ec 192.0.2.99', False, 'не третий дрон'),
                              ('TARGET=bumblebee-2503 192.0.2.98', False, 'не третий дрон'), ('TARGET=bumblebee-e6b1 192.0.2.26', False, 'у bumblebee-20ec'),
                              ('TARGET=bumblebee-XXXX 192.0.2.21', False, 'ещё не задано'), ('TARGET=bumblebee-e6b1 192.0.2.256', False, 'строка цели не'),
                              ('TARGET=bumblebee-e6b1 192.0.2.21 ', False, 'строка цели не'), ('\ufeffTARGET=bumblebee-e6b1 192.0.2.21', True, '')):
            p = os.path.join(d, 't%d.conf' % N[0]); N[0] += 1
            open(p, 'w', encoding='utf-8').write('# цель\n' + line + '\n')
            r = bb.read_target(p)
            self.assertEqual(r['ok'], ok, line)
            self.assertIn(why, r['why'], line)

    def test_wrong_mac(self):
        old = bb.mac_name, bb.mac_uuid
        self.assertEqual((bb.mac_name(), bb.mac_uuid()), (bb.EXPECT_MAC, bb.EXPECT_UUID))
        try:
            for name, uuid in (('DESKTOP-PC', bb.EXPECT_UUID), ('MacBook-Air', '00000000-0000-0000-0000-000000000000'), ('MacBook-Air', '')):
                bb.mac_name, bb.mac_uuid = (lambda n=name: n), (lambda u=uuid: u)
                for mod, argv in ((run_rates, ['--generate-only']), (run_hb4, ['check', '--generate-only']), (run_pg1, ['node', '--generate-only'])):
                    code, log, out, o = call(mod, argv)
                    self.assertEqual(code, 4, (name, uuid))
                    self.assertIn('это не тот компьютер', o)
                    self.assertEqual(os.listdir(out), [])
        finally:
            bb.mac_name, bb.mac_uuid = old

    def test_safety_words(self):
        for mod, argv in ((run_hb4, ['install']), (run_hb4, ['rollback', '--safety', 'DISARMED-HB4']), (run_pg1, ['install', '--safety', 'SERVICE-OTKAT']),
                          (run_pg1, ['rollback']), (run_hb4, ['flash']), (run_pg1, ['wipe'])):
            code, log, out, o = call(mod, argv + ['--generate-only'])
            self.assertEqual(code, 4, argv)
            self.assertEqual(os.listdir(out), [], argv)

    def test_tampered_package_files(self):
        for rel, mod, argv in (('hb4/pi/hb4.sh', run_hb4, ['check']), ('pg1_chtenie/pi/rates_probe.py', run_rates, []),
                               ('pg1_drone/files/drone.py', run_pg1, ['rollback', '--safety', 'SERVICE-OTKAT'])):
            p = os.path.join(ROOT, rel)
            keep = open(p, 'rb').read()
            try:
                open(p, 'ab').write(b'\n# x\n')
                code, log, out, o = call(mod, argv + ['--generate-only'])
                self.assertEqual(code, 4, rel)
                self.assertIsNone(gen_of(out), rel)
            finally:
                open(p, 'wb').write(keep)

    def test_pg1_pi_scripts_checked_against_pc_sums(self):
        """С1: каждый скрипт Pi шага pg1 сверяется со списком сумм ПК в любом режиме"""
        for t in ('pg1_check.sh', 'pg1_install.sh', 'pg1_rollback.sh', 'pg1_node.sh'):
            p = os.path.join(ROOT, 'pg1_drone', 'pi', t)
            keep = open(p, 'rb').read()
            try:
                open(p, 'ab').write(b'\n# x\n')
                for mode in ('check', 'node'):
                    code, log, out, o = call(run_pg1, [mode, '--generate-only'])
                    self.assertEqual(code, 4, (t, mode))
                    self.assertIn('не совпал с SHA256SUMS_ПК.txt', log, (t, mode))
                    self.assertIsNone(gen_of(out), (t, mode))
            finally:
                open(p, 'wb').write(keep)

    def test_bad_pi_template_hostline(self):
        p = os.path.join(ROOT, 'pg1_drone', 'pi', 'pg1_check.sh')
        keep = open(p, 'rb').read()
        try:
            open(p, 'wb').write(keep.replace(b'__BB_TARGET_HOST__', b'bumblebee-20ec', 1))
            code, log, out, o = call(run_pg1, ['check', '--generate-only'])
            self.assertEqual(code, 4)
            self.assertIn('не совпал с SHA256SUMS_ПК.txt', log)       # сверка сумм раньше строки имени
            def fail(m, c):
                raise SystemExit(m)
            with self.assertRaises(SystemExit) as e:                    # и сама сборка такой скрипт не пропускает
                run_pg1.assemble(open(p, encoding='utf-8').read(), 'pg1_check.sh', 'check', 'bumblebee-e6b1', 'x', [], [], [], ROOT, True, fail)
            self.assertIn('нет ровно одной строки проверки имени', str(e.exception.code))
        finally:
            open(p, 'wb').write(keep)

    def test_no_overwrite(self):
        out = fresh_out()
        t = ts('20261201_120000')
        open(os.path.join(out, 'hb4_check_20261201_120000.log'), 'w').write('old')
        code, log, out, o = call(run_hb4, ['check', '--generate-only'], t=t, out=out)
        self.assertEqual(code, 4)
        self.assertIn('не перезаписываю', o)
        self.assertEqual(open(os.path.join(out, 'hb4_check_20261201_120000.log')).read(), 'old')


class E_Ssh(unittest.TestCase):
    def test_ssh_options_parse_path_with_space(self):
        r = subprocess.run([bb.SSH, '-G'] + bb.ssh_opts() + [bb.E6B1_IP], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = dict(l.split(' ', 1) for l in r.stdout.splitlines() if ' ' in l)
        self.assertEqual(cfg['userknownhostsfile'].strip('"'), bb.KNOWN_HOSTS)
        self.assertEqual(cfg['batchmode'], 'yes')
        self.assertEqual(cfg['stricthostkeychecking'], 'true')
        self.assertEqual(cfg['identitiesonly'], 'yes')
        self.assertEqual(cfg['hostkeyalgorithms'], 'ssh-ed25519')
        self.assertEqual(cfg['identityfile'], bb.MAC_KEY)

    def _key(self):
        d = tempfile.mkdtemp(dir=SB)
        subprocess.run(['/usr/bin/ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', os.path.join(d, 'k')], check=True)
        pub = open(os.path.join(d, 'k.pub')).read().split()
        return '192.0.2.21 ssh-ed25519 ' + pub[1]

    def test_host_key_pin(self):
        line = self._key()
        fp = bb.fingerprint_of(line)
        self.assertRegex(fp, r'^SHA256:[A-Za-z0-9+/]{43}$')
        self.assertFalse(bb.check_known_host_line(line, '192.0.2.21'))     # чужой ключ - не e6b1
        old_fp, old_run = bb.E6B1_ED25519_FP, bb.subprocess.run

        class R:
            stdout = '# 192.0.2.21:22 SSH-2.0\n' + line + '\n'
        try:
            bb.subprocess.run = lambda a, **k: R() if a[0].endswith('ssh-keyscan') else old_run(a, **k)
            ctx = bb.Ctx()
            log = bb.Log(os.path.join(fresh_out(), 'k.log'))
            with redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as e:       # ключ не тот, что записан у e6b1 24.11
                    bb.ensure_known_host(ctx, log)
            self.assertEqual(e.exception.code, 4)
            self.assertFalse(os.path.exists(bb.KNOWN_HOSTS))
            bb.E6B1_ED25519_FP = fp                              # как будто это и есть ключ e6b1
            with redirect_stdout(io.StringIO()):
                bb.ensure_known_host(ctx, log)
            self.assertEqual(open(bb.KNOWN_HOSTS).read(), line + '\n')
            with redirect_stdout(io.StringIO()):
                bb.ensure_known_host(ctx, log)                   # второй раз: файл есть, сверен
            bb.E6B1_ED25519_FP = old_fp
            with redirect_stdout(io.StringIO()):
                with self.assertRaises(SystemExit) as e:         # файл с чужим ключом - отказ
                    bb.ensure_known_host(ctx, log)
            self.assertEqual(e.exception.code, 4)
        finally:
            bb.E6B1_ED25519_FP, bb.subprocess.run = old_fp, old_run
            if os.path.exists(bb.KNOWN_HOSTS):
                os.replace(bb.KNOWN_HOSTS, bb.KNOWN_HOSTS + '.aside_test')

    def test_recorded_fingerprint_is_from_the_24_11_log(self):
        p = os.path.join(LOCAL, 'drone3_20261123', 'identity', 'out', 'identity_after_20261124_132155.txt')
        self.assertIn('256 ' + bb.E6B1_ED25519_FP + ' root@bumblebee-e6b1 (ED25519)', open(p, encoding='utf-8').read())


class F_MacKeyScripts(unittest.TestCase):
    """скрипты 00/00b - в bash на поддельном домашнем каталоге с поддельным hostname"""

    def run_remote(self, script, home, hostname='bumblebee-e6b1', grep_fail=False):
        stub = os.path.join(home, '..', 'stub')
        os.makedirs(stub, exist_ok=True)
        if grep_fail:     # grep, который падает (код 2) на -vxF: так ломается копия без строки ключа
            open(os.path.join(stub, 'grep'), 'w').write('#!/bin/sh\ncase "$1" in -vxF) exit 2;; esac\nexec /usr/bin/grep "$@"\n')
            os.chmod(os.path.join(stub, 'grep'), 0o755)
        open(os.path.join(stub, 'hostname'), 'w').write('#!/bin/sh\necho %s\n' % hostname)
        os.chmod(os.path.join(stub, 'hostname'), 0o755)
        env = {'HOME': home, 'PATH': stub + ':/usr/bin:/bin'}
        r = subprocess.run(['/bin/bash', '-s'], input=script, capture_output=True, text=True, env=env)
        return r.returncode, r.stdout

    def home(self, ak=None):
        h = tempfile.mkdtemp(dir=SB)
        hh = os.path.join(h, 'home')
        os.makedirs(hh)
        if ak is not None:
            os.makedirs(os.path.join(hh, '.ssh'))
            open(os.path.join(hh, '.ssh', 'authorized_keys'), 'w').write(ak)
        return hh

    K = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIM' + 'a' * 42 + ' bumblebee-gcs-mac'

    def test_add_and_undo(self):
        other = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOther owner@pc'
        h = self.home(other)                       # без перевода строки в конце
        rc, out = self.run_remote(bb_tools.remote_add(self.K, '20261201_100000'), h)
        self.assertIn('MACKEY_ADDED', out)
        ak = open(os.path.join(h, '.ssh', 'authorized_keys')).read()
        self.assertEqual(ak, other + '\n' + self.K + '\n')
        self.assertEqual(open(os.path.join(h, '.ssh', 'authorized_keys.bak_mac_20261201_100000')).read(), other)
        rc, out = self.run_remote(bb_tools.remote_add(self.K, '20261201_100001'), h)
        self.assertIn('MACKEY_ALREADY', out)
        self.assertEqual(open(os.path.join(h, '.ssh', 'authorized_keys')).read(), ak)
        rc, out = self.run_remote(bb_tools.remote_undo(self.K, '20261201_100002'), h)
        self.assertIn('MACKEY_REMOVED', out, out)
        self.assertEqual(open(os.path.join(h, '.ssh', 'authorized_keys')).read(), other + '\n')
        self.assertEqual(open(os.path.join(h, '.ssh', 'authorized_keys.bak_mac_undo_20261201_100002')).read(), ak)
        self.assertEqual(oct(os.stat(os.path.join(h, '.ssh', 'authorized_keys')).st_mode & 0o777), '0o600')
        rc, out = self.run_remote(bb_tools.remote_undo(self.K, '20261201_100003'), h)
        self.assertIn('MACKEY_ABSENT', out)

    def test_no_ssh_dir_and_wrong_host(self):
        h = self.home()
        rc, out = self.run_remote(bb_tools.remote_add(self.K, '20261201_100000'), h, hostname='bumblebee-20ec')
        self.assertIn('MACKEY_STOP hostname', out)
        self.assertFalse(os.path.exists(os.path.join(h, '.ssh')))
        rc, out = self.run_remote(bb_tools.remote_add(self.K, '20261201_100000'), h)
        self.assertIn('MACKEY_ADDED', out)
        self.assertEqual(open(os.path.join(h, '.ssh', 'authorized_keys')).read(), self.K + '\n')
        self.assertEqual(oct(os.stat(os.path.join(h, '.ssh')).st_mode & 0o777), '0o700')

    def test_undo_keeps_everything_else(self):
        lines = ['# comment', 'ssh-rsa AAAAB3Nz owner', self.K, 'ssh-ed25519 AAAAC3x other', self.K]
        h = self.home('\n'.join(lines) + '\n')
        rc, out = self.run_remote(bb_tools.remote_undo(self.K, '20261201_100000'), h)
        self.assertIn('MACKEY_REMOVED', out, out)
        self.assertEqual(open(os.path.join(h, '.ssh', 'authorized_keys')).read(), '# comment\nssh-rsa AAAAB3Nz owner\nssh-ed25519 AAAAC3x other\n')

    def test_undo_stops_when_grep_fails(self):
        h = self.home('ssh-rsa AAAAB3Nz owner\n' + self.K + '\n')
        before = open(os.path.join(h, '.ssh', 'authorized_keys')).read()
        rc, out = self.run_remote(bb_tools.remote_undo(self.K, '20261201_100000'), h, grep_fail=True)
        self.assertIn('MACKEY_STOP grep failed', out)
        self.assertNotIn('MACKEY_REMOVED', out)
        self.assertEqual(open(os.path.join(h, '.ssh', 'authorized_keys')).read(), before)

    def test_mac_pub_key_shape(self):
        self.assertRegex(bb_tools.mac_pub(), r'^ssh-ed25519 ')


class G_Commands(unittest.TestCase):
    ALL = sorted(glob.glob(os.path.join(SRC, '*.command')) + glob.glob(os.path.join(SRC, '*', '*.command')))
    CHANGE = ('00_', '00b_', '01_', '02_', '61_', '62_', '81_', '82_', '92_', '93_', '92f_', '93f_', '92g_', '93g_', '92l_', '93l_', '92h_', '93h_', '92i_', '93i_')       # 61, 62 - bb_mission/ (01.12), bb_mission_031/ (15.12); 92f, 93f - pg1f_drone/ (04.12); 92g, 93g - pg1g_drone/, 92l, 93l - led_drone/ (05.12); 92h, 93h - pg1h_drone/ (15.12); 92i, 93i - pg1i_drone/ (17.12)

    def test_static(self):
        self.assertEqual(len(self.ALL), 45)                 # + bb_mission/60, 61, 62, 80 (01.12); + 95, 96, 99 и pg1f_drone/91f-94f (04.12); + pg1g_drone/91g-94g, 97 и led_drone/91l-93l (05.12); + bb_mission_031/60-62, pg1h_drone/91h-94h (15.12); + pg1i_drone/91i-94i (17.12)
        self.assertEqual(sum(os.path.basename(p).startswith(self.CHANGE) for p in self.ALL), 22)      # окон «МЕНЯЕТ ДРОН»: 16 + 61, 62 (0.3.1), 92h, 93h, 92i, 93i
        for rel in ('bb_mission_031/60_sverka_bb_mission_031_e6b1.command', 'bb_mission_031/61_ustanovka_bb_mission_031_e6b1.command',
                    'bb_mission_031/62_otkat_bb_mission_031_e6b1.command', 'pg1h_drone/91h_sverka_pg1h_e6b1.command',
                    'pg1h_drone/92h_ustanovka_pg1h_e6b1.command', 'pg1h_drone/93h_otkat_pg1h_e6b1.command', 'pg1h_drone/94h_sostoyanie_uzla_pg1h_e6b1.command',
                    'pg1i_drone/91i_sverka_pg1i_e6b1.command', 'pg1i_drone/92i_ustanovka_pg1i_e6b1.command', 'pg1i_drone/93i_otkat_pg1i_e6b1.command',
                    'pg1i_drone/94i_sostoyanie_uzla_pg1i_e6b1.command'):
            self.assertIn(os.path.join(SRC, rel), self.ALL, rel)
        for p in self.ALL:
            n = os.path.basename(p)
            with open(p, encoding='utf-8') as f:
                lines = f.read().split('\n')
            self.assertEqual(lines[0], '#!/bin/zsh', n)
            self.assertTrue(os.access(p, os.X_OK), n)
            self.assertEqual(subprocess.run(['/bin/zsh', '-n', p]).returncode, 0, n)
            ch = n.startswith(self.CHANGE)
            self.assertTrue(lines[1].startswith('echo "МЕНЯЕТ ДРОН' if ch else 'echo "ТОЛЬКО ЧТЕНИЕ'), n)
            body = '\n'.join(lines)
            self.assertEqual('[[ -t 0 && -t 1 ]]' in body, ch, n)
            if not ch:
                self.assertNotRegex(body, r'run_\w+\.py (install|rollback)|bb_tools|--safety|read -r "A', n)
                if n != 'ekran_gcs_mac.command':
                    self.assertRegex(body, r'(?m)^/usr/bin/python3 -I run_\w+\.py( (check|after|node))?$', n)
                else:
                    self.assertNotRegex(body, r'ssh|python3', n)       # запись экрана к дрону не ходит вовсе

    def test_change_launchers_refuse_without_terminal(self):
        """без окна Терминала (как если бы их запустил чат) пускачи «МЕНЯЕТ ДРОН» отказывают до любых действий (копии в песочнице)"""
        for p in [os.path.join(ROOT, os.path.relpath(x, SRC)) for x in self.ALL]:
            n = os.path.basename(p)
            if not n.startswith(self.CHANGE):
                continue
            d = os.path.dirname(p)
            before = {x: sorted(os.listdir(os.path.join(d, x))) for x in ('out',) if os.path.isdir(os.path.join(d, x))}
            r = subprocess.run(['/bin/zsh', p], stdin=subprocess.DEVNULL, capture_output=True, text=True, env=dict(os.environ, BB_NO_PAUSE='1'))
            self.assertEqual(r.returncode, 4, n)
            self.assertIn('только двойным щелчком владельца', r.stdout, n)
            after = {x: sorted(os.listdir(os.path.join(d, x))) for x in ('out',) if os.path.isdir(os.path.join(d, x))}
            self.assertEqual(before, after, n)


STUB_SSH_AF = r"""#!/usr/bin/python3 -I
# поддельный ssh для 60: HOST_OK, а на скрипт сбора - архив из FAKE_TGZ (и сам скрипт - в FAKE_GOT). Сеть не трогает.
import base64, os, re, sys
cmd = sys.argv[-1]
if 'echo HOST_OK' in cmd:
    print('HOST_OK'); sys.exit(0)
m = re.fullmatch(r'bash -c "\$\(echo ([A-Za-z0-9+/=]+) \| base64 -d\)"', cmd)
if not m:
    sys.exit(127)
open(os.environ['FAKE_GOT'], 'wb').write(base64.b64decode(m.group(1)))
t = os.environ.get('FAKE_TGZ')
if not t:
    sys.stderr.write('Connection closed' + chr(10)); sys.exit(255)
sys.stdout.buffer.write(open(t, 'rb').read()); sys.exit(0)
"""


class J_AfterFlight(unittest.TestCase):
    """60 после полёта: скрипт дрона = здесь-строка run_after_flight_e6b1.ps1 ПК байт в байт; сбор и итог - с поддельным ssh (дрон не трогается)"""

    def test_remote_is_the_pc_script(self):
        pc = open(os.path.join(LOCAL, 'drone3_after_flight_e6b1_20261124', 'run_after_flight_e6b1.ps1'), 'rb').read().decode('utf-8-sig').replace('\r\n', '\n').split('\n')
        a = pc.index("$remote = @'")
        b = pc.index("'@", a)
        self.assertEqual(run_after.remote_script(), '\n'.join(pc[a + 1:b]))
        self.assertTrue(run_after.remote_script().startswith('[ "$(hostname)" = "bumblebee-e6b1" ] && [ "$(cat /sys/class/net/wlan0/address)" = "02:00:00:00:e6:b1" ]'))

    def setUp(self):
        self.d = tempfile.mkdtemp(dir=SB)
        self.ssh = os.path.join(self.d, 'ssh')
        open(self.ssh, 'w').write(STUB_SSH_AF)
        os.chmod(self.ssh, 0o755)
        self.keep = (bb.SSH, bb.ensure_known_host, bb.now, subprocess.Popen, subprocess.run)
        tick = [datetime.datetime(2026, 12, 2, 10, 0, 0) + datetime.timedelta(hours=N[0])]
        N[0] += 1

        def now():
            tick[0] += datetime.timedelta(seconds=1)
            return tick[0]
        real_popen, real_run = subprocess.Popen, subprocess.run

        def guard(a):
            if a and os.path.basename(str(a[0])) in ('ssh', 'ssh-keyscan') and str(a[0]) != self.ssh:
                raise AssertionError('настоящий ' + str(a[0]) + ' в тесте без сети')
        subprocess.Popen = lambda a, *x, **k: (guard(a), real_popen(a, *x, **k))[1]
        subprocess.run = lambda a, *x, **k: (guard(a), real_run(a, *x, **k))[1]
        bb.SSH, bb.ensure_known_host, bb.now = self.ssh, (lambda c, l: None), now
        os.environ['FAKE_GOT'] = os.path.join(self.d, 'got.sh')

    def tearDown(self):
        bb.SSH, bb.ensure_known_host, bb.now, subprocess.Popen, subprocess.run = self.keep
        for k in ('FAKE_GOT', 'FAKE_TGZ'):
            os.environ.pop(k, None)

    def tgz(self, names):
        src = tempfile.mkdtemp(dir=self.d)
        for n in names:
            os.makedirs(os.path.join(src, os.path.dirname(n)), exist_ok=True)
            open(os.path.join(src, n), 'w').write('x\n')
        t = os.path.join(self.d, 'a%d.tgz' % N[0]); N[0] += 1
        self.keep[4](['/usr/bin/tar', '-czf', t, '-C', src] + names, check=True)
        return t

    def run60(self):
        with redirect_stdout(io.StringIO()) as buf:
            try:
                code = run_after.main([])
            except SystemExit as e:
                code = e.code
        dirs = sorted(glob.glob(os.path.join(ROOT, 'posle_poleta', 'flight_*')))
        return code, buf.getvalue(), (dirs[-1] if dirs else None)

    def test_collected(self):
        os.environ['FAKE_TGZ'] = self.tgz(['sostoyanie.txt', 'journal_tek_zagruzka.txt', 'journal_prosh_zagruzka.txt', 'tmp/bumblebee.log', 'home/lb/.ros/log/a/x.log'])
        code, o, d = self.run60()
        self.assertEqual(code, 0, o[-500:])
        self.assertEqual(open(os.environ['FAKE_GOT'], encoding='utf-8').read(), run_after.remote_script())
        log = open(os.path.join(d, 'сбор.log'), encoding='utf-8').read()
        for k, v in (('состояние дрона', 'есть'), ('журнал служб (эта загрузка)', 'есть'), ('bumblebee.log', 'есть'), ('журналы ROS', 'есть'),
                     ('сервер заданий', 'НЕТ'), ('записи ROS (bags)', 'НЕТ')):
            self.assertIn('  %s: %s' % (k, v), log)
        self.assertIn('# VERDICT COLLECTED', log)
        sums = open(os.path.join(d, 'SHA256SUMS.txt')).read()
        for line in sums.splitlines():
            h, n = line.split('  ', 1)
            self.assertEqual(bb.sha256_file(os.path.join(d, n)), h, n)
        self.assertIn('drone_e6b1_logs.tgz', sums)

    def test_not_collected(self):
        for names in (['tmp/bumblebee.log'], ['sostoyanie.txt', 'tmp/bumblebee.log'], ['journal_tek_zagruzka.txt', 'tmp/bumblebee.log']):
            os.environ['FAKE_TGZ'] = self.tgz(names)
            code, o, d = self.run60()
            self.assertEqual(code, 1, names)              # «собрано» - только если есть И состояние, И журнал служб
            self.assertIn('# VERDICT NOT_COLLECTED', open(os.path.join(d, 'сбор.log'), encoding='utf-8').read())
        os.environ['FAKE_TGZ'] = self.tgz(['tmp/bumblebee.log'])
        code, o, d = self.run60()
        self.assertEqual(code, 1)
        self.assertIn('# VERDICT NOT_COLLECTED', open(os.path.join(d, 'сбор.log'), encoding='utf-8').read())
        os.environ.pop('FAKE_TGZ')
        code, o, d = self.run60()                      # связь оборвалась: пустой архив
        self.assertEqual(code, 1)
        self.assertIn('ssh код 255', open(os.path.join(d, 'сбор.log'), encoding='utf-8').read())

    def test_timeout_is_said_plainly(self):
        old = bb.run_ssh
        bb.run_ssh = lambda args, out_path, err_path, timeout_s, stdin_path=None: (open(out_path, 'wb').close(), -999)[1] if 'base64' in args[-1] else old(args, out_path, err_path, timeout_s, stdin_path)
        try:
            os.environ['FAKE_TGZ'] = self.tgz(['sostoyanie.txt'])
            code, o, d = self.run60()
        finally:
            bb.run_ssh = old
        self.assertEqual(code, 1)
        log = open(os.path.join(d, 'сбор.log'), encoding='utf-8').read()
        self.assertIn('не уложился в 600 с', log)
        self.assertIn('ssh код -999', log)

    def test_copy_and_sums_both_replaced_still_refuse(self):
        """М12: подменили копию ПК И строку в SHA256SUMS_ПК.txt - всё равно отказ: сумма скрипта ПК зашита в код"""
        p = os.path.join(ROOT, 'posle_poleta', 'run_after_flight_e6b1_ПК.ps1.txt')
        sp = os.path.join(ROOT, 'posle_poleta', 'SHA256SUMS_ПК.txt')
        keep, keep_s = open(p, 'rb').read(), open(sp, 'rb').read()
        try:
            bad = keep.replace(b'journalctl -b --no-pager', b'journalctl -b --no-pager; touch ~/x', 1)
            open(p, 'wb').write(bad)
            import hashlib
            open(sp, 'wb').write(keep_s.replace(run_after.PC_SHA.encode(), hashlib.sha256(bad).hexdigest().encode()))
            code, o, d = self.run60()
            self.assertEqual(code, 4)
            self.assertIn('не совпала с SHA256SUMS_ПК.txt', o)
        finally:
            open(p, 'wb').write(keep)
            open(sp, 'wb').write(keep_s)

    def test_tampered_pc_copy_refuses_before_anything(self):
        p = os.path.join(ROOT, 'posle_poleta', 'run_after_flight_e6b1_ПК.ps1.txt')
        keep = open(p, 'rb').read()
        before = sorted(glob.glob(os.path.join(ROOT, 'posle_poleta', 'flight_*')))
        try:
            open(p, 'wb').write(keep.replace(b'journalctl -b --no-pager', b'journalctl -b --no-pager; rm -rf ~', 1))
            code, o, d = self.run60()
            self.assertEqual(code, 4)
            self.assertIn('не совпала с SHA256SUMS_ПК.txt', o)
            self.assertEqual(sorted(glob.glob(os.path.join(ROOT, 'posle_poleta', 'flight_*'))), before)
        finally:
            open(p, 'wb').write(keep)


class K_ScreenLoop(unittest.TestCase):
    """запись экрана GCS: цикл 2 раза в секунду - на копии, где снимок экрана заменён пустым файлом (экран не снимается), а минута - 3 с"""

    def copy(self, shot='print -r -- x > "$F"'):
        src = open(os.path.join(SRC, 'ekran_gcs', 'ekran_gcs_mac.command'), encoding='utf-8').read()
        self.assertEqual(src.count('/usr/sbin/screencapture -x -m -t jpg "$F"'), 1)
        self.assertEqual(src.count('MIN * 60'), 1)
        d = tempfile.mkdtemp(dir=SB)
        p = os.path.join(d, 'e.command')
        open(p, 'w', encoding='utf-8').write(src.replace('/usr/sbin/screencapture -x -m -t jpg "$F"', shot).replace('MIN * 60', 'MIN * 3'))
        return d, p

    def test_two_per_second(self):
        d, p = self.copy()
        r = subprocess.run(['/bin/zsh', p, '1'], capture_output=True, text=True, env=dict(os.environ, BB_NO_PAUSE='1'), stdin=subprocess.DEVNULL, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        shots = glob.glob(os.path.join(d, 'gcs_screens', '*', '*.jpg'))
        self.assertTrue(5 <= len(shots) <= 7, len(shots))          # 3 с по 2 в секунду
        for f in shots:
            self.assertRegex(os.path.basename(f), r'^[0-9]{6}_[0-9]{3}\.jpg$')
        self.assertIn('Готово: %d снимков (не получилось: 0)' % len(shots), r.stdout)
        self.assertIn('Первый снимок: ', r.stdout)

    def test_failed_shots_stop_with_a_hint(self):
        """С3: снимок не получился (нет разрешения «Запись экрана») - после 3 попыток стоп и подсказка, «Готово» не пишется"""
        for shot in ('false', ': > "$F"'):                          # ошибка или пустой файл
            d, p = self.copy(shot)
            r = subprocess.run(['/bin/zsh', p, '1'], capture_output=True, text=True, env=dict(os.environ, BB_NO_PAUSE='1'), stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual(r.returncode, 4, shot)
            self.assertIn('Запись экрана', r.stdout)
            self.assertNotIn('Готово', r.stdout)

    def test_bad_minutes(self):
        d, p = self.copy()
        for a in ('0', 'abc', '181', '1.5'):
            r = subprocess.run(['/bin/zsh', p, a], capture_output=True, text=True, env=dict(os.environ, BB_NO_PAUSE='1'), stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual(r.returncode, 4, a)
        self.assertFalse(os.path.exists(os.path.join(d, 'gcs_screens')))


class L_ArmedRead(unittest.TestCase):
    """04.12: 94 трижды отказал (armed/connected=unknown). `ros2 topic echo --once --field ...` бывает печатает ДО значения
    3 строки «A message was lost!!!» (настоящий вид - bench_pi_state_20261125_095749.txt:71-73). Чтение в pg1_node.sh должно
    брать первую строку, равную ровно true|false (без учёта регистра), всё прочее - unknown и СТОП (код 1), как раньше.
    Блок берётся из самого скрипта вместе с его stop(); подменяются только timeout и ros2. Доработка по проверке
    ispravlenie_armed_20261204/ПРОВЕРКА.md (М1, М2, М6)."""

    LOST = 'A message was lost!!!\\n\\ttotal count change:1\\n\\ttotal count: 1---\\n'   # настоящий вид, 3 строки
    LOST1 = 'A message was lost!!!, total count change: 1, total count: 1\\n'           # на случай другой версии ros2

    def run_block(self, fa, fc):
        src = open(os.path.join(ROOT, 'pg1_drone', 'pi', 'pg1_node.sh'), encoding='utf-8').read().split('\n')
        st = [l for l in src if l.startswith('stop() {')]
        self.assertEqual(len(st), 1)
        i = next(k for k, l in enumerate(src) if l.startswith('# 04.12 (Мак)'))
        j = next(k for k, l in enumerate(src) if l.startswith('[ "$c" = true ] && [ "$a" = false ] || stop'))
        stub = (st[0] + '\n'
                'timeout() { shift; "$@"; }\n'
                'ros2() { case "$*" in *"--field armed "*) printf "%b" "$FA";; *"--field connected "*) printf "%b" "$FC";; esac; }\n')
        body = stub + '\n'.join(src[i:j + 1]) + '\necho BLOCK_PASSED\n'
        r = subprocess.run(['/bin/bash', '-c', 'set -u\n' + body], capture_output=True, text=True,
                           env=dict(os.environ, FA=fa, FC=fc), stdin=subprocess.DEVNULL, timeout=30)
        return r.returncode, r.stdout

    def passes(self, fa, fc):
        rc, o = self.run_block(fa, fc)
        self.assertEqual(rc, 0, (fa, fc, o))
        self.assertIn('\nPF_ARMED false connected=true\n', '\n' + o, (fa, fc))
        self.assertNotIn('PF_RAW', o, (fa, fc))
        self.assertNotIn('BB_PG1_STOP', o, (fa, fc))
        self.assertTrue(o.endswith('BLOCK_PASSED\n'), (fa, fc, o))

    def stops(self, fa, fc, want):
        rc, o = self.run_block(fa, fc)
        self.assertEqual(rc, 1, (fa, fc, o))
        lines = o.split('\n')
        self.assertIn('PF_ARMED ' + want, lines, (fa, fc, o))
        self.assertEqual(len([l for l in lines if l.startswith('PF_RAW ')]), 1, (fa, fc, o))
        self.assertTrue(lines[-2].startswith('BB_PG1_STOP '), (fa, fc, o))
        self.assertNotIn('BLOCK_PASSED', o, (fa, fc))
        self.assertFalse([l for l in lines if l.startswith(('BB_PG1_NODE_DONE', 'FF_', 'PF_FILE', 'PF_NODE'))], (fa, fc, o))
        return o

    def test_lost_lines_first_are_skipped(self):
        for lost in (self.LOST, self.LOST1):
            self.passes(lost + 'False\\n---\\n', lost + 'True\\n---\\n')
            self.passes(lost + lost + 'false\\n---\\n', 'true\\n---\\n')

    def test_plain_answers_pass(self):
        self.passes('False\\n---\\n', 'True\\n---\\n')          # как печатает ros2
        self.passes('false\\n---\\n', 'true\\n---\\n')
        self.passes(' False \\r\\n---\\n', 'True\\r\\n---\\n')    # пробелы и CR

    def test_armed_true_stops(self):
        self.stops(self.LOST + 'True\\n---\\n', 'True\\n---\\n', 'true connected=true')
        self.stops('True\\n---\\nFalse\\n---\\n', 'True\\n---\\n', 'true connected=true')   # берётся ПЕРВОЕ значение

    def test_unclear_answers_stop(self):
        for fa, fc, want in (('', 'True\\n', 'unknown connected=true'), (self.LOST, 'True\\n', 'unknown connected=true'),
                             ('falsey\\n---\\n', 'True\\n', 'unknown connected=true'), ('False\\n', '', 'false connected=unknown'),
                             ('False\\n', self.LOST, 'false connected=unknown'), ('False\\n', 'False\\n', 'false connected=false'),
                             ('no\\n', 'yes\\n', 'unknown connected=unknown'), ('False\\n', ' truex\\n', 'false connected=unknown'),
                             ('x\\nBB_PG1_NODE_DONE\\n', 'True\\n', 'unknown connected=true'),
                             ('False\\n', 'FF_STATUS valid=true\\nPF_NODE /floor_frame\\n', 'false connected=unknown')):
            self.stops(fa, fc, want)

    def test_raw_is_one_clean_line(self):
        o = self.stops(self.LOST, 'True\\n---\\n', 'unknown connected=true')
        self.assertIn('amessagewaslost!!!|?totalcountchange:1|', o)
        o = self.stops('x\\033]0;HACKED\\007y\\n', 'True\\n', 'unknown connected=true')
        self.assertNotIn('\033', o)
        self.assertNotIn('\007', o)
        self.assertIn('\nPF_RAW armed=[x?]0;hacked?y] connected=[true]\n', '\n' + o)


def tearDownModule():
    print('\nпесочница (оставлена, ничего не удалено): ' + SB)


if __name__ == '__main__':
    unittest.main(verbosity=2)
