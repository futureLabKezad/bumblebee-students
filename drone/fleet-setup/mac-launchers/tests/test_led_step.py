# -*- coding: utf-8 -*-
"""test_led_step.py (Claude, 05.12.2026): тесты шага led_drone (notify_manager.py проекта 38f2799d -> led_idle fcdbff2e на bumblebee-e6b1) пускачей Мака.
К дрону НЕ подключается: ни ssh, ни сети. Окна .command не запускает (только читает и zsh -n). run_led.py зовётся ТОЛЬКО с --generate-only или --from-raw.
Помощники (замок связи, песочница, подставной «дрон» FakePi) взяты из tests/test_pg1g_step.py (f18d84b8) без изменения логики.
Запуск:  /usr/bin/python3 -I -B tests/test_led_step.py      (из корня папки пускачей)
  A - сборщик make_led_step.py: пересборка = лежащие файлы байт в байт; отказы (изменённый исходник, чужой файл пакета, готовые файлы);
  B - сборка скриптов Pi: строка имени, таблица nm 38f2799d -> fcdbff2e, 7 мест CTX (5 floor_hold + drone.py pg1g + wifi_manager.py), вложенный файл;
  C - разрешение gates/LED_E6B1_APPROVED.txt;  D - вердикты по готовым ответам Pi;
  F - скрипты Pi в /bin/bash Мака на подставном «дроне»: установка, «уже стоит», откат, отказы (drone.py не pg1g, служба работает, чужой notify_manager.py);
  H - окна 91l-93l: текст, первая строка, слова подтверждения.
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
LOCAL = os.environ.get('BB_TEST_LOCAL') or os.path.dirname(SRC)
STEP = os.path.join(SRC, 'led_drone')
NM_OLD = '38f2799d90a3bdbd56733854cedbf76bb7871b7ad76c766775ca63d5fbf0b2bb'
NM_NEW = 'fcdbff2e0ae04796cbc0592a6e85ed068c1ae07ba3a9111bb3b9196c6777d5a3'
PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'
PG1F = 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd'
WIFI = 'eecf9ad43839745b7aa411057b11f799522dcff24b819a89c6516deb34af330a'
CAMERA_FIX = 'e133481dd3c46bb49691bd40716a08b3e2418e3ab80acc7118569c7a8d74d7e1'
DR = 'ros2_ws/src/bumblebee/examples/drone.py'
NM = 'ros2_ws/src/bumblebee/scripts/notify_manager.py'
CTX5 = [('ls', 'ros2_ws/src/bumblebee/launch/bumblebee.launch.py', '9e7c84cc8bbfb7c3bdeb4fc4539d00cd423cbeacb75861382c713407c496ef06'),
        ('li', 'bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py', '4f2d1008e349eb648ca826998963178a1df05a8ac00a8ac51e57c490a2f48f36'),
        ('fs', 'ros2_ws/src/bumblebee/src/python/floor_frame.py', '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959'),
        ('fi', 'bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py', '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959'),
        ('cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554')]
CTX7 = CTX5 + [('dr', DR, PG1G), ('wm', 'ros2_ws/src/bumblebee/scripts/wifi_manager.py', WIFI)]
BUILT = ['91l_sverka_led_e6b1.command', '92l_ustanovka_led_e6b1.command', '93l_otkat_led_e6b1.command', 'SHA256SUMS.txt', 'files/notify_manager.py',
         'gates/README.md', 'pi/led_check.sh', 'pi/led_install.sh', 'pi/led_rollback.sh', 'run_led.py']


def sha_file(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()


def find_file(cands, want):
    for c in cands:
        p = os.path.join(LOCAL, c)
        if os.path.isfile(p) and sha_file(p) == want:
            return p
    raise AssertionError('нет проекта рядом (задайте BB_TEST_LOCAL): не найден файл с sha256 ' + want + ' среди ' + ', '.join(cands))


PKG_NM = find_file(['drone_pkg_led_idle_e6b1_20261205/files/notify_manager.py'], NM_NEW)
FL = 'drone_pkg_floor_hold_e6b1_20261127/files/'
SCR = '/repo/drone/ros2_ws/src/bumblebee/scripts/'
NM_OLD_FILE = find_file([d + SCR + 'notify_manager.py' for d in ('gcs_mac_20261130', 'gh_drone_20261119')], NM_OLD)
PG1F_FILE = find_file(['drone_pkg_pg1f_e6b1_20261204/files/drone.py'], PG1F)
REAL = {NM: NM_OLD_FILE,
        DR: find_file(['drone_pkg_pg1g_e6b1_20261205/files/drone.py'], PG1G),
        CTX5[0][1]: find_file([FL + 'bumblebee.launch_src.py'], CTX5[0][2]), CTX5[1][1]: find_file([FL + 'bumblebee.launch.py'], CTX5[1][2]),
        CTX5[2][1]: find_file([FL + 'floor_frame.py'], CTX5[2][2]), CTX5[3][1]: find_file([FL + 'floor_frame.py'], CTX5[3][2]),
        CTX5[4][1]: find_file([FL + 'CMakeLists.txt'], CTX5[4][2]),
        CTX7[6][1]: find_file([d + SCR + 'wifi_manager.py' for d in ('gcs_mac_20261130', 'gh_drone_20261119')], WIFI),
        'bench_ws/r2j/install/bumblebee/lib/bumblebee/camera_fix.py': find_file(['drone_pkg_r2m_cam_20261117/files/camera_fix.py'], CAMERA_FIX)}

SB = tempfile.mkdtemp(prefix='led step sb ')     # с пробелом в пути, как у папки проекта
ROOT = os.path.join(SB, 'pkg')
shutil.copytree(SRC, ROOT, ignore=shutil.ignore_patterns('tests', 'out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens', '_aside*'))
for d in ('led_drone/out', 'led_drone/gates'):
    os.makedirs(os.path.join(ROOT, d), exist_ok=True)
RSTEP = os.path.join(ROOT, 'led_drone')
sys.path.insert(0, os.path.join(ROOT, 'lib'))
sys.path.insert(0, RSTEP)
sys.dont_write_bytecode = True
bb = importlib.import_module('bb_mac')
rp = importlib.import_module('run_led')
GATE = os.path.join(RSTEP, 'gates', 'LED_E6B1_APPROVED.txt')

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
    """run_led.main() в песочнице, только --generate-only или --from-raw; ответ (код, журнал, папка out, вывод)."""
    assert '--generate-only' in argv or '--from-raw' in argv, 'тест зовёт run_led только с --generate-only или --from-raw'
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
    g = {'ШАГ': '92l', 'ДАТА': '2026-12-05 21:00', 'HOST': 'bumblebee-e6b1', 'IP': '192.0.2.21', 'NM_OLD_SHA256': NM_OLD, 'NM_SHA256': NM_NEW,
         'DRONE_PY_SHA256': PG1G, 'НЕЗАВИСИМАЯ_ПРОВЕРКА': 'тест', 'СЛОВА_ВЛАДЕЛЬЦА': 'тест', 'СОЗДАЛ': 'чат 1'}
    g.update(ov)
    put(GATE, ''.join('%s=%s\n' % (k, v) for k, v in g.items() if v is not None))


def rawfile(text):
    fd, p = tempfile.mkstemp(prefix='raw_', suffix='.txt', dir=SB)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    return p



INSTALL = ['install', '--safety', 'SERVICE-LED']
ROLLBACK = ['rollback', '--safety', 'SERVICE-OTKAT']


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



class FakePi:
    """подставной «дрон»: папка-дом с настоящими файлами проекта и подставные команды Pi, которых нет на Маке. Сеть не нужна."""

    def __init__(self, drone=None):
        self.d = tempfile.mkdtemp(prefix='led_fakepi_')          # без пробелов, как /home/lb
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



class A_Build(unittest.TestCase):
    def build(self, maker, out, pkg=PKG_NM):
        r = REAL_RUN(['/usr/bin/python3', '-I', '-B', maker, '--pkg-file', pkg, '--out', out], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def made(self, root):
        return sorted(os.path.relpath(os.path.join(dp, f), root) for dp, _, fs in os.walk(root) for f in fs)

    def test_rebuild_equals_shipped(self):
        tmp = tempfile.mkdtemp(dir=SB)
        rc, o = self.build(os.path.join(STEP, 'make_led_step.py'), tmp)
        self.assertEqual(rc, 0, o)
        self.assertEqual(self.made(tmp), sorted('led_drone/' + r for r in BUILT))
        for rel in BUILT:
            self.assertEqual(open(os.path.join(tmp, 'led_drone', rel), 'rb').read(), open(os.path.join(STEP, rel), 'rb').read(), rel)
            self.assertEqual(os.access(os.path.join(STEP, rel), os.X_OK), rel.endswith('.command'), rel)

    def test_builder_refusals(self):
        maker = os.path.join(RSTEP, 'make_led_step.py')          # копия в песочнице: исходники pg1g_drone тоже копия
        tmp = tempfile.mkdtemp(dir=SB)
        rc, o = self.build(maker, tmp, pkg=PG1F_FILE)             # чужой файл пакета
        self.assertEqual(rc, 4, o)
        self.assertIn('notify_manager.py пакета', o)
        self.assertEqual(os.listdir(tmp), [])
        for rel in ('pg1g_drone/run_pg1g.py', 'pg1g_drone/pi/pg1g_install.sh', 'pg1g_drone/92g_ustanovka_pg1g_e6b1.command'):
            p = os.path.join(ROOT, rel)
            keep = open(p, 'rb').read()
            open(p, 'wb').write(keep.replace(b'drone', b'dronE', 1))
            try:
                rc, o = self.build(maker, tmp)
            finally:
                open(p, 'wb').write(keep)
            self.assertEqual(rc, 4, rel)
            self.assertIn('sha256', o, rel)
            self.assertEqual(os.listdir(tmp), [], rel)
        self.assertEqual(self.build(maker, tmp)[0], 0)
        rc, o = self.build(maker, tmp)                            # второй раз - файлы уже есть
        self.assertEqual(rc, 4, o)
        self.assertIn('файл уже есть', o)

    def test_no_pg1g_names_left_and_sums(self):
        for rel in BUILT:
            if rel.startswith('files/'):
                continue
            t = open(os.path.join(STEP, rel), encoding='utf-8').read()
            self.assertNotRegex(t, r"pg1g_drone|run_pg1g|pi/pg1g_|PG1G_E6B1|9[1-4]g(?![0-9A-Za-z])|SHA\['drone_(old|new)'\]|files/drone\.py", rel)
        rows = open(os.path.join(STEP, 'SHA256SUMS.txt'), encoding='utf-8').read().splitlines()
        self.assertEqual(len(rows), 3)
        for r in rows:
            h, f = r.split(' *./')
            self.assertEqual(sha_file(os.path.join(STEP, f)), h, f)
        self.assertEqual(sha_file(os.path.join(STEP, 'files', 'notify_manager.py')), NM_NEW)

    def test_table(self):
        self.assertEqual(rp.ROWS, [['nm', NM, NM_OLD, NM_NEW, 'nm', '-']])
        self.assertEqual([tuple(c) for c in rp.CTX], CTX7)
        self.assertEqual(rp.PKG_FILES, [('nm', 'files/notify_manager.py', NM_NEW)])
        self.assertEqual(sorted(rp.TEMPLATES), ['check', 'install', 'rollback'])
        self.assertEqual(rp.name_of(PG1G), 'drone.py pg1g (6972e3c1)')
        self.assertEqual(rp.name_of(NM_NEW), 'notify_manager.py led_idle (fcdbff2e)')


class B_Generation(unittest.TestCase):
    def test_install_script(self):
        gate()
        g, _ = generated(INSTALL)
        t = g.decode('utf-8')
        self.assertEqual(re.findall(r"(?s)\nTABLE='\n(.*?)\n'\n", t), ['nm %s %s %s nm -' % (NM, NM_OLD, NM_NEW)])
        ctx = re.findall(r"(?s)\nCTX='\n(.*?)\n'\n", t)[0].split('\n')
        self.assertEqual([tuple(l.split(' ')) for l in ctx], CTX7)
        f = re.findall(r"(?m)^F_nm='([A-Za-z0-9+/=]+)'$", t)
        self.assertEqual(len(f), 1)
        self.assertEqual(hashlib.sha256(base64.b64decode(f[0])).hexdigest(), NM_NEW)
        self.assertEqual(len(re.findall(r'"bumblebee-e6b1"', t)), 1)      # имя подставлено в строку проверки имени (одно место с кавычками)
        self.assertNotIn('__BB_TARGET_HOST__', t)
        self.assertIn('BK="$H/bb_backup/led_guard_$STAMP"', t)
        self.assertIn('case "$key" in dr|wm) ns=$((ns+1));; esac', t)
        self.assertNotIn('#@@', t)

    def test_check_and_rollback(self):
        for argv in (['check'], ROLLBACK):
            g, _ = generated(argv)
            t = g.decode('utf-8')
            self.assertNotIn('__BB_TARGET_HOST__', t)
            self.assertNotIn('#@@STAMP@@', t)
        g, _ = generated(ROLLBACK)
        t = g.decode('utf-8')
        self.assertEqual(re.findall(r"(?s)\nTABLE='\n(.*?)\n'\n", t), ['nm %s %s %s nm -' % (NM, NM_OLD, NM_NEW)])
        self.assertIn('"$H"/bb_backup/led_guard_[0-9]', t)


class C_Gate(unittest.TestCase):
    def test_good_and_missing(self):
        gate()
        code, log, _, _ = call(INSTALL + ['--generate-only'])
        self.assertEqual(code, 0, log)
        put(GATE, None)
        code, log, _, _ = call(INSTALL + ['--generate-only'])
        self.assertEqual(code, 4)
        self.assertIn('нет разрешения gates/LED_E6B1_APPROVED.txt', log)

    def test_bad_gates(self):
        for ov, why in (({'ШАГ': '92g'}, 'ШАГ не 92l'), ({'HOST': 'bumblebee-20ec'}, 'HOST не'), ({'NM_OLD_SHA256': NM_NEW}, 'NM_OLD_SHA256 не'),
                        ({'NM_SHA256': NM_OLD}, 'NM_SHA256 не'), ({'DRONE_PY_SHA256': PG1F}, 'DRONE_PY_SHA256 не'), ({'СОЗДАЛ': 'чат 2'}, 'СОЗДАЛ не'),
                        ({'НЕЗАВИСИМАЯ_ПРОВЕРКА': ''}, 'пустая НЕЗАВИСИМАЯ_ПРОВЕРКА'), ({'СЛОВА_ВЛАДЕЛЬЦА': None}, 'пустые СЛОВА_ВЛАДЕЛЬЦА')):
            gate(**ov)
            code, log, out, _ = call(INSTALL + ['--generate-only'])
            self.assertEqual(code, 4, ov)
            self.assertIn(why, log, ov)
            self.assertIsNone(gen_of(out), ov)
        gate()


def ctx_lines(shas=None):
    s = dict((k, w) for k, _, w in CTX7)
    s.update(shas or {})
    return ''.join('PF_FILE %s %s %s 644\n' % (k, r, s[k]) for k, r, _ in CTX7)


def check_raw(nm, shas=None):
    return ('PF_HOST bumblebee-e6b1\nPF_FILE nm %s %s 644\n' % (NM, nm) + ctx_lines(shas) + 'PF_SVC bumblebee active\nPF_STACK  1 2\n'
            'PF_PKGPREFIX /home/lb/bench_ws/r2j/install/bumblebee\nBB_PG1_CHECK_DONE\n')


class D_Verdicts(unittest.TestCase):
    def test_check(self):
        code, log, _ = verdict(['check'], check_raw(NM_OLD))
        self.assertEqual(code, 0)
        self.assertIn('ИТОГ СВЕРКИ: notify_manager.py как в проекте (38f2799d); drone.py drone.py pg1g (6972e3c1)', log)
        self.assertIn('Можно ставить led_idle (92l)', log)
        code, log, _ = verdict(['check'], check_raw(NM_NEW))
        self.assertIn('led_idle уже стоит. Вернуть notify_manager.py проекта - 93l.', log)
        code, log, _ = verdict(['check'], check_raw(NM_OLD, {'dr': PG1F}))
        self.assertIn('НЕ ТАК: ' + DR + ' на дроне: ' + PG1F, log)
        self.assertIn('ставить нельзя (led_idle ставится при drone.py pg1g)', log)
        self.assertNotIn('Можно ставить', log)
        code, log, _ = verdict(['check'], check_raw('0' * 64))
        self.assertIn('Состояние не то', log)

    def test_install_and_rollback(self):
        gate()
        ok = 'PF_HOST bumblebee-e6b1\n' + ''.join('PF_CTX %s %s OK\n' % (k, r) for k, r, _ in CTX7)
        done = ok + 'PF_STATE files=1 old=1 target=0 other=0\nPF_BEGIN_REPLACE\nPF_DONE nm %s\nPF_CHECK nm %s OK\nBB_PG1_INSTALL_DONE replaced=1 backup=x\n' % (NM, NM)
        code, log, o = verdict(INSTALL, done)
        self.assertEqual(code, 0, log)
        self.assertIn('Готово: led_idle стоит на bumblebee-e6b1: notify_manager.py 38f2799d -> fcdbff2e', o)
        code, log, o = verdict(INSTALL, done.replace('PF_CTX dr ' + DR + ' OK\n', 'PF_CTX dr ' + DR + ' BAD\n'))
        self.assertEqual(code, 6, log)
        code, log, o = verdict(INSTALL, ok + 'BB_PG1_ALREADY notify_manager.py led_idle уже стоит\n')
        self.assertEqual(code, 3)
        code, log, o = verdict(INSTALL, 'BB_PG1_STOP drone.py не pg1g\n')
        self.assertEqual(code, 4)
        rb = 'PF_STATE files=1 old=0 target=1 other=0\nPF_BEGIN_REPLACE\nPF_CHECK nm %s OK\nBB_PG1_ROLLBACK_DONE restored=1 source=x saved_led=y\n' % NM
        code, log, o = verdict(ROLLBACK, rb)
        self.assertEqual(code, 0, log)
        self.assertIn('Готово: notify_manager.py проекта (38f2799d) возвращён на bumblebee-e6b1', o)


class F_FakePi(unittest.TestCase):
    def setUp(self):
        gate()

    def test_install_already_rollback_round_trip(self):
        fp = FakePi()
        g, _ = generated(['check'])
        code, out = fp.run(g)
        self.assertEqual(code, 0, out)
        c, log, _ = verdict(['check'], out)
        self.assertIn('Можно ставить led_idle (92l)', log)
        g, _ = generated(INSTALL)
        code, out = fp.run(g)
        self.assertEqual(code, 0, out)
        self.assertIn('BB_PG1_INSTALL_DONE replaced=1', out)
        self.assertEqual(fp.sha(NM), NM_NEW)
        self.assertEqual(fp.sha(DR), PG1G)                       # drone.py не тронут
        c, log, o = verdict(INSTALL, out)
        self.assertEqual(c, 0, log)
        bk = [b for b in fp.backups() if b.startswith('led_guard_')]
        self.assertEqual(len(bk), 1)
        self.assertEqual(sha_file(os.path.join(fp.home, 'bb_backup', bk[0], 'old', NM)), NM_OLD)
        g, _ = generated(INSTALL)
        code, out = fp.run(g)
        self.assertIn('BB_PG1_ALREADY notify_manager.py led_idle уже стоит', out)
        self.assertEqual(verdict(INSTALL, out)[0], 3)
        g, _ = generated(ROLLBACK)
        code, out = fp.run(g)
        self.assertEqual(code, 0, out)
        self.assertIn('BB_PG1_ROLLBACK_DONE restored=1', out)
        self.assertEqual(fp.sha(NM), NM_OLD)
        self.assertEqual(verdict(ROLLBACK, out)[0], 0)
        g, _ = generated(ROLLBACK)
        code, out = fp.run(g)
        self.assertIn('BB_PG1_ALREADY_OLD notify_manager.py уже 38f2799d', out)

    def test_install_refusals(self):
        for what, prep, want in (
                ('drone.py pg1f', lambda fp: fp.put(DR, PG1F_FILE), 'drone.py не pg1g или wifi_manager.py не как в проекте'),
                ('служба работает', lambda fp: fp.svc('bumblebee', 'active'), 'служба bumblebee запущена'),
                ('чужой notify_manager.py', lambda fp: fp.put(NM, PG1F_FILE), 'notify_manager.py на дроне не 38f2799d'),
                ('чужое имя', None, 'это не третий дрон')):
            fp = FakePi()
            if prep:
                prep(fp)
            g, _ = generated(INSTALL)
            code, out = fp.run(g, **({} if prep else {'FAKE_HOST': 'bumblebee-20ec'}))
            self.assertNotEqual(code, 0, what)
            self.assertIn(want, out, what)
            self.assertNotIn('PF_BEGIN_REPLACE', out, what)
            self.assertEqual(fp.sha(NM), sha_file(PG1F_FILE) if what == 'чужой notify_manager.py' else NM_OLD, what)
            self.assertEqual(verdict(INSTALL, out)[0], 4, what)

    def test_rollback_takes_only_own_backup(self):
        fp = FakePi()
        fp.put(NM, PKG_NM)                                       # led_idle стоит, а своего резерва нет
        os.makedirs(os.path.join(fp.home, 'bb_backup', 'pg1g_guard_20261205_185502', 'old', os.path.dirname(NM)))
        shutil.copyfile(NM_OLD_FILE, os.path.join(fp.home, 'bb_backup', 'pg1g_guard_20261205_185502', 'old', NM))
        g, _ = generated(ROLLBACK)
        code, out = fp.run(g)
        self.assertNotEqual(code, 0, out)
        self.assertIn('нет папки резерва ~/bb_backup/led_guard_<метка>', out)
        self.assertEqual(fp.sha(NM), NM_NEW)


class H_Commands(unittest.TestCase):
    W = {'91l': ('91l_sverka_led_e6b1.command', False), '92l': ('92l_ustanovka_led_e6b1.command', True), '93l': ('93l_otkat_led_e6b1.command', True)}

    def test_static(self):
        self.assertEqual(sorted(os.path.basename(p) for p in glob.glob(os.path.join(STEP, '*.command'))), sorted(w[0] for w in self.W.values()))
        for k, (name, ch) in self.W.items():
            p = os.path.join(STEP, name)
            a = open(p, encoding='utf-8').read().split('\n')
            self.assertEqual(a[0], '#!/bin/zsh')
            self.assertTrue(os.access(p, os.X_OK))
            self.assertEqual(REAL_RUN(['/bin/zsh', '-n', p]).returncode, 0, k)
            self.assertTrue(a[1].startswith('echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (' if ch else 'echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 ('), k)
            self.assertTrue(a[1].endswith('"') and a[1].count('"') == 2 and '$' not in a[1], k)
            body = '\n'.join(a)
            self.assertEqual('[[ -t 0 && -t 1 ]]' in body, ch, k)
            m = re.search(r'(?m)^for f in (.*); do \[\[ -f \$f \]\] \|\| die "нет файла \$f рядом\."; done$', body)
            for f in m.group(1).split(' '):
                self.assertTrue(os.path.isfile(os.path.join(STEP, f)), (k, f))
            self.assertEqual(re.findall(r'run_\w+\.py', body), ['run_led.py', 'run_led.py'], k)
        a = open(os.path.join(STEP, self.W['92l'][0]), encoding='utf-8').read()
        self.assertIn('[[ "${A1:u}" == "SERVICE" ]]', a)
        self.assertIn('[[ "${A2:u}" == "LED" ]]', a)
        self.assertIn('run_led.py install --safety SERVICE-LED', a)
        self.assertIn('[[ -f gates/LED_E6B1_APPROVED.txt ]]', a)
        b = open(os.path.join(STEP, self.W['93l'][0]), encoding='utf-8').read()
        self.assertIn('[[ "${A2:u}" == "OTKAT" ]]', b)
        self.assertIn('run_led.py rollback --safety SERVICE-OTKAT', b)

    def test_safety_words(self):
        for argv, why in ((['install', '--safety', 'SERVICE-PG1G'], 'ставить led_idle'), (['rollback', '--safety', 'X'], 'откат'), (['node'], 'режим не')):
            code, log, _, o = call(argv + ['--generate-only'])
            self.assertEqual(code, 4, argv)


if __name__ == '__main__':
    try:
        unittest.main(verbosity=1)
    finally:
        print('песочница (оставлена, ничего не удалено): ' + SB)
