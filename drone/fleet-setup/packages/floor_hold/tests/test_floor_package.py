#!/usr/bin/env python3
"""test_floor_package.py (Claude, 26.11.2026): PC tests of drone_pkg_floor_hold_e6b1_20261126. To the drone: nothing, no ssh, no network.
Run in WSL:  nice -n 19 python3 -B tests/test_floor_package.py       (needs Windows PowerShell through interop: powershell.exe)

What is under test (all real code of the package):
  * run_floor.ps1 itself (Windows PowerShell): the table, the gate file, the substitution into the Pi scripts (-GenerateOnly), the verdicts
    (-FromRaw: the Pi output is read from a file instead of ssh);
  * pi/floor_check.sh, floor_install.sh, floor_rollback.sh, floor_node.sh: run in WSL on a FAKE "home of lb" with the REAL old files of the drone
    (r2j drone.py fa6abf8b; launch r2j 62be01db in ros2_ws/src and r2m_cam 5c867929 in the overlay -- as the drone's own reading 27.11 09:02; CMakeLists f4b45d19), with stub hostname / systemctl / mv / ros2 in PATH
    and a fake /proc (BB_TEST_PROC).
A case is a fresh fake home. The sandbox copy of the package lives under the scratchpad (the real package folder gets no gate file, no out/).
"""
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
LOCAL = os.path.dirname(PKG)
KIT = os.path.join(LOCAL, 'bench_kit_20261124_r17e_e6b1')
OLD_SRC = {
    'drone': os.path.join(KIT, 'image_r2j/payload/ros2_ws/src/bumblebee/examples/drone.py'),
    'launch': os.path.join(LOCAL, 'drone_pkg_r2m_cam_20261117/files/bumblebee.launch.py'),      # the overlay's launch: r2m_cam
    'launchsrc': os.path.join(KIT, 'image_r2j/payload/ros2_ws/src/bumblebee/launch/bumblebee.launch.py'),   # ros2_ws/src: r2j
    'camfix': os.path.join(LOCAL, 'drone_pkg_r2m_cam_20261117/files/camera_fix.py'),
    'cmake': os.path.join(KIT, 'image_r2j/payload/ros2_ws/src/bumblebee/CMakeLists.txt'),
}
OLD_SHA = {'drone': 'fa6abf8b545b356ecdd5291417625ee77b58ef862fe7f3b00486dc8ef72d0c9c',
           'launch': '5c867929421f7b5fa4d8f4a6d4816258afe7d0d9e196c04a612ee9a97b4ca483',
           'launchsrc': '62be01dbb13305bca321d538690252863dedadb8a376e65e54d9f6c15116bf15',
           'camfix': 'e133481dd3c46bb49691bd40716a08b3e2418e3ab80acc7118569c7a8d74d7e1',
           'cmake': 'f4b45d19dd6a62d58490724fcafcfe56ee45bc1963838b671d17d333bf70d59a'}
NEW_SHA = {'drone': '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738',
           'launch': '4f2d1008e349eb648ca826998963178a1df05a8ac00a8ac51e57c490a2f48f36',
           'launchsrc': '9e7c84cc8bbfb7c3bdeb4fc4539d00cd423cbeacb75861382c713407c496ef06',
           'floor': '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959',
           'cmake': 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554'}
PLACES = {  # key: (relative path from HOME, kind)
    'dr': ('ros2_ws/src/bumblebee/examples/drone.py', 'drone'),
    'ls': ('ros2_ws/src/bumblebee/launch/bumblebee.launch.py', 'launchsrc'),
    'li': ('bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py', 'launch'),
    'fs': ('ros2_ws/src/bumblebee/src/python/floor_frame.py', 'floor'),
    'fi': ('bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py', 'floor'),
    'cm': ('ros2_ws/src/bumblebee/CMakeLists.txt', 'cmake'),
}
STAMP0 = int(time.time())
SCRATCH = os.environ.get('FLOOR_TEST_HOMES') or os.path.join(tempfile.gettempdir(), 'floor_pkg_homes_%d' % STAMP0)       # fake homes: ext4, real file modes
SBROOT = os.environ.get('FLOOR_TEST_SB') or '/mnt/c/Users/User/AppData/Local/Temp/floor_pkg_sb_%d' % STAMP0              # sandbox copy of the package + raw files: Windows side, PowerShell reads it
RESULTS = []


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        h.update(f.read())
    return h.hexdigest()


def win(p):
    return subprocess.run(['wslpath', '-w', p], capture_output=True, text=True, check=True).stdout.strip()


def tree_hash(root):
    """hash of every file's relative path, mode, sha (symlinks by target) -- to prove that nothing changed"""
    h = hashlib.sha256()
    for d, dirs, files in os.walk(root):
        dirs.sort()
        for n in sorted(files + [x for x in dirs if os.path.islink(os.path.join(d, x))]):
            p = os.path.join(d, n)
            rel = os.path.relpath(p, root)
            if os.path.islink(p):
                h.update(('L %s -> %s\n' % (rel, os.readlink(p))).encode())
            else:
                h.update(('F %s %o %s\n' % (rel, stat.S_IMODE(os.stat(p).st_mode), sha(p))).encode())
    return h.hexdigest()


class Sandbox:
    """A copy of the package (no tests, no out) + a gate file; PowerShell runs from it."""
    def __init__(self):
        os.makedirs(SCRATCH, exist_ok=True)
        os.makedirs(SBROOT, exist_ok=True)
        self.root = os.path.join(SBROOT, 'pkg')
        if os.path.exists(self.root):
            raise RuntimeError('sandbox exists: ' + self.root)
        shutil.copytree(PKG, self.root, ignore=shutil.ignore_patterns('tests', 'out', '__pycache__'))
        os.makedirs(os.path.join(self.root, 'out'))
        self.out = os.path.join(self.root, 'out')

    def gate_text(self, **ov):
        g = {'ШАГ': '71', 'ДАТА': '2026-11-26 17:00', 'HOST': 'bumblebee-e6b1', 'IP': '192.0.2.21',
             'DRONE_PY_SHA256': NEW_SHA['drone'], 'LAUNCH_SHA256': NEW_SHA['launch'], 'LAUNCH_SRC_SHA256': NEW_SHA['launchsrc'], 'FLOOR_FRAME_SHA256': NEW_SHA['floor'],
             'CMAKELISTS_SHA256': NEW_SHA['cmake'],
             'ОСТАТОК': 'ПРИНЯТО ВЛАДЕЛЬЦЕМ: ЗАПАС ПО ДРЕЙФУ x1,3-1,4; ЗАЛИПАНИЕ БЛИЖЕ 2,2 СМ И СКАЧОК ДАЛЬНОСТИ НЕ ЛОВЯТСЯ; ПЕРВЫЕ ПОЛЁТЫ 60-90 С С ПИЛОТОМ НА ПУЛЬТЕ',
             'ИТОГ_GAZEBO': 'тест', 'НЕЗАВИСИМАЯ_ПРОВЕРКА': 'тест', 'СЛОВА_ВЛАДЕЛЬЦА': 'тест', 'СОЗДАЛ': 'чат 1'}
        g.update(ov)
        return ''.join('%s=%s\n' % (k, v) for k, v in g.items() if v is not None)

    def put_gate(self, text=None, **ov):
        d = os.path.join(self.root, 'gates')
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'FLOOR_HOLD_E6B1_APPROVED.txt'), 'w', encoding='utf-8') as f:
            f.write(text if text is not None else self.gate_text(**ov))

    def drop_gate(self):
        p = os.path.join(self.root, 'gates', 'FLOOR_HOLD_E6B1_APPROVED.txt')
        if os.path.exists(p):
            os.replace(p, p + '.aside_%d' % time.time_ns())

    def ps(self, mode, safety='', generate=True, fromraw=None):
        """returns (rc, text of the window, log text, generated.sh path or None)"""
        time.sleep(1.1)   # the log names carry the second: two runs in one second would refuse to overwrite
        before = set(os.listdir(self.out))
        args = '-Mode %s' % mode
        if safety:
            args += ' -SafetyConfirmed %s' % safety
        if generate:
            args += ' -GenerateOnly'
        if fromraw:
            args += " -FromRaw '%s'" % win(fromraw)
        cmd = "$env:BB_KIT_OUT='%s'; & '%s' %s; exit $LASTEXITCODE" % (win(self.out), win(os.path.join(self.root, 'run_floor.ps1')), args)
        r = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', cmd], capture_output=True, text=True, encoding='utf-8', errors='replace')
        new = sorted(set(os.listdir(self.out)) - before)
        logs = [n for n in new if n.endswith('.log')]
        gens = [n for n in new if n.endswith('.generated.sh')]
        log = open(os.path.join(self.out, logs[0]), encoding='utf-8-sig').read() if logs else ''
        return r.returncode, r.stdout + r.stderr, log, (os.path.join(self.out, gens[0]) if gens else None)


class Home:
    """A fake home of lb with the REAL old files, a fake /proc, stub commands."""
    def __init__(self, base, name, hostname='bumblebee-e6b1', service='inactive'):
        self.root = os.path.join(base, name)
        self.home = os.path.join(self.root, 'home')
        self.stub = os.path.join(self.root, 'stub')
        self.proc = os.path.join(self.root, 'proc')
        for d in (self.home, self.stub, self.proc):
            os.makedirs(d)
        for key, (rel, kind) in PLACES.items():
            p = os.path.join(self.home, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            if kind in OLD_SRC:
                shutil.copyfile(OLD_SRC[kind], p)
                os.chmod(p, 0o644)
        shutil.copyfile(OLD_SRC['camfix'], os.path.join(self.home, 'bench_ws/r2j/install/bumblebee/lib/bumblebee/camera_fix.py'))   # the drone's overlay camera_fix: r2m_cam e133481d
        os.makedirs(os.path.join(self.home, 'bench_ws/r2j/install/bumblebee/lib/bumblebee'), exist_ok=True)
        # a few other files that must never change
        for rel, txt in (('bench_ws/r2j/install/bumblebee/lib/bumblebee/aruco_detect.py', 'detector\n'), ('ros2_ws/src/bumblebee/src/cpp/simple_offboard.cpp', 'cpp\n'), ('.ros/keep.txt', 'keep\n')):
            p = os.path.join(self.home, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, 'w').write(txt)
        open(os.path.join(self.home, 'start_bumblebee.sh'), 'w').write(
            '#!/bin/bash\nsource /home/lb/ros2_ws/install/setup.bash\nsource /home/lb/bench_ws/mavros/install/local_setup.bash\nsource /home/lb/bench_ws/r2j/install/local_setup.bash\nros2 launch bumblebee bumblebee.launch.py\n')
        self.set_stubs(hostname, service)

    def set_stubs(self, hostname='bumblebee-e6b1', service='inactive'):
        real_mv = shutil.which('mv')
        stubs = {
            'hostname': '#!/bin/bash\necho "${FAKE_HOSTNAME:-%s}"\n' % hostname,
            'systemctl': '#!/bin/bash\n[ "$1" = is-active ] || exit 0\nf="%s/svc_$2"\nif [ -f "$f" ]; then cat "$f"; else echo "${FAKE_SVC_DEFAULT:-%s}"; fi\n' % (self.stub, service),
            'mv': '#!/bin/bash\nif [ -n "${FAKE_MV_FAIL:-}" ]; then for a in "$@"; do case "$a" in *"$FAKE_MV_FAIL") exit 1;; esac; done; fi\nexec %s "$@"\n' % real_mv,
        }
        for n, t in stubs.items():
            p = os.path.join(self.stub, n)
            open(p, 'w').write(t)
            os.chmod(p, 0o755)

    def svc(self, name, state):
        open(os.path.join(self.stub, 'svc_' + name), 'w').write(state)

    def fake_proc(self, pid, cmdline):
        d = os.path.join(self.proc, str(pid))
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, 'cmdline'), 'wb').write(cmdline.replace(' ', '\0').encode() + b'\0')

    def path(self, key):
        return os.path.join(self.home, PLACES[key][0])

    def run(self, script, env=None, use_proc=True):
        e = dict(os.environ, HOME=self.home, PATH=self.stub + ':' + os.environ['PATH'])
        if use_proc:
            e['BB_TEST_PROC'] = self.proc
        e.update(env or {})
        r = subprocess.run(['bash', script], capture_output=True, text=True, env=e, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout, r.stderr

    def state(self):
        out = {}
        for key in PLACES:
            p = self.path(key)
            out[key] = sha(p) if os.path.isfile(p) and not os.path.islink(p) else ('LINK' if os.path.islink(p) else None)
        return out

    def backups(self, prefix='floor_hold_'):
        """install backups only: floor_hold_<date>_<time>; the rollback folders are floor_hold_rollback_<stamp>"""
        d = os.path.join(self.home, 'bb_backup')
        return sorted(n for n in os.listdir(d) if re.fullmatch(prefix + r'\d{8}_\d{6}', n)) if os.path.isdir(d) else []

    def leftovers(self):
        left = []
        for d, _, files in os.walk(self.home):
            left += [os.path.join(d, n) for n in files if n.startswith('.floor_hold_tmp_')]
        return left


S = None
case_n = 0


def sandbox():
    global S
    if S is None:
        S = Sandbox()
        S.put_gate()
    return S


def new_home(**kw):
    global case_n
    case_n += 1
    return Home(SCRATCH, 'case%03d' % case_n, **kw)


OLD_STATE = {'dr': OLD_SHA['drone'], 'ls': OLD_SHA['launchsrc'], 'li': OLD_SHA['launch'], 'fs': None, 'fi': None, 'cm': OLD_SHA['cmake']}
NEW_STATE = {'dr': NEW_SHA['drone'], 'ls': NEW_SHA['launchsrc'], 'li': NEW_SHA['launch'], 'fs': NEW_SHA['floor'], 'fi': NEW_SHA['floor'], 'cm': NEW_SHA['cmake']}


def rawfile(text):
    os.makedirs(SBROOT, exist_ok=True)
    p = os.path.join(SBROOT, 'raw_%d.txt' % time.time_ns())
    with open(p, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return p


def gen(mode, safety=''):
    rc, win_txt, log, sh = sandbox().ps(mode, safety)
    assert rc == 0 and sh, (mode, rc, win_txt[-600:])
    return sh


def last(out):
    ls = [l for l in out.splitlines() if l.strip()]
    return ls[-1] if ls else ''


class A_Static(unittest.TestCase):
    def test_sources_present_and_sha(self):
        for n, want in (('drone.py', NEW_SHA['drone']), ('bumblebee.launch.py', NEW_SHA['launch']), ('bumblebee.launch_src.py', NEW_SHA['launchsrc']), ('floor_frame.py', NEW_SHA['floor']), ('CMakeLists.txt', NEW_SHA['cmake'])):
            self.assertEqual(sha(os.path.join(PKG, 'files', n)), want, n)
        for k, want in OLD_SHA.items():
            self.assertEqual(sha(OLD_SRC[k]), want, 'old ' + k)

    def test_old_files_of_the_kit_are_what_the_drone_had(self):
        # the kit's own install lists (24.11 install_check) name these shas for the drone's files
        # 70 on the drone, 27.11 09:02: src launch r2j 62be01db, overlay launch r2m_cam 5c867929, camera_fix r2m_cam e133481d (the kit's R2M_CAM list names the last two)
        t = open(os.path.join(LOCAL, 'bench_kit_20261117_r14/image_r2j/R2M_CAM_20261117.tsv'), encoding='utf-8').read()
        self.assertIn(OLD_SHA['launch'], t)
        self.assertIn(OLD_SHA['camfix'], t)
        self.assertEqual(OLD_SHA['launchsrc'], sha(os.path.join(KIT, 'image_r2j/payload/ros2_ws/src/bumblebee/launch/bumblebee.launch.py')))

    def test_launch_has_camera_variant_and_floor_block(self):
        import difflib
        for fn, base in (('bumblebee.launch.py', OLD_SRC['launch']), ('bumblebee.launch_src.py', OLD_SRC['launchsrc'])):
            t = open(os.path.join(PKG, 'files', fn), encoding='utf-8').read()
            b = open(base, encoding='utf-8').read()
            self.assertIn("executable='floor_frame.py'", t, fn)
            self.assertEqual(t.count('        floor_frame,\n'), 1, fn)
            added = [l for l in difflib.ndiff(b.splitlines(), t.splitlines()) if l[:1] in '+-']
            self.assertEqual([l for l in added if l[0] == '-'], [], fn + ': the base file lost lines')       # only additions: the floor block and its list entry
            self.assertEqual(len([l for l in added if l[0] == '+']), 22, fn)
        self.assertIn("'max_rate_hz': 5.0", open(os.path.join(PKG, 'files/bumblebee.launch.py'), encoding='utf-8').read())       # r2m_cam kept in the overlay launch
        self.assertNotIn('max_rate_hz', open(os.path.join(PKG, 'files/bumblebee.launch_src.py'), encoding='utf-8').read())        # r2j kept in src
        self.assertNotIn('full_rows', open(os.path.join(PKG, 'files/bumblebee.launch.py'), encoding='utf-8').read())       # a different camera variant (image_r2j_cam) is NOT this drone's

    def test_pi_scripts_syntax_and_marks(self):
        for n, mark in (('floor_check.sh', 'BB_FLOOR_CHECK_MARK'), ('floor_install.sh', 'BB_FLOOR_INSTALL_MARK'), ('floor_rollback.sh', 'BB_FLOOR_ROLLBACK_MARK'), ('floor_node.sh', 'BB_FLOOR_NODE_MARK')):
            p = os.path.join(PKG, 'pi', n)
            r = subprocess.run(['bash', '-n', p], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, n + r.stderr)
            self.assertIn(mark, open(p, encoding='utf-8').read())
            self.assertFalse(b'\r' in open(p, 'rb').read(), n + ' has CR')

    def test_cmd_first_line_and_encoding(self):
        for n, word in (('70_sverka_floor_e6b1.cmd', 'ТОЛЬКО ЧТЕНИЕ'), ('73_sostoyanie_uzla_floor_e6b1.cmd', 'ТОЛЬКО ЧТЕНИЕ'), ('71_ustanovka_floor_e6b1.cmd', 'МЕНЯЕТ ДРОН'), ('72_otkat_floor_e6b1.cmd', 'МЕНЯЕТ ДРОН')):
            raw = open(os.path.join(PKG, n), 'rb').read()
            self.assertFalse(raw.startswith(b'\xef\xbb\xbf'), n + ' BOM')
            self.assertIn(b'\r\n', raw)
            lines = raw.decode('utf-8').split('\r\n')
            self.assertEqual(lines[0], '@echo off')
            self.assertTrue(lines[2].startswith('echo ' + word), (n, lines[2][:40]))
            self.assertIn('DESKTOP-PC', raw.decode('utf-8'))
        self.assertTrue(open(os.path.join(PKG, 'run_floor.ps1'), 'rb').read().startswith(b'\xef\xbb\xbf'))

    def test_read_only_scripts_have_no_write_commands(self):
        bad = re.compile(r'(^|[\s;|&(])(rm|mv|cp|chmod|chown|mkdir|touch|tee|sed -i|systemctl (start|stop|restart|enable|disable)|sudo|ssh|scp|apt|pip|kill|pkill)\s', re.M)
        for n in ('floor_check.sh', 'floor_node.sh'):
            body = '\n'.join(l.split(' # ')[0] for l in open(os.path.join(PKG, 'pi', n), encoding='utf-8').read().splitlines() if not l.lstrip().startswith('#'))
            self.assertIsNone(bad.search(body), n + ': ' + str(bad.search(body)))


class B_Gate(unittest.TestCase):
    def test_gate_ok_and_refusals(self):
        sb = sandbox()
        rc, out, log, sh = sb.ps('install', 'SERVICE-FLOOR')
        self.assertEqual(rc, 0, out[-500:])
        self.assertTrue(sh)
        for what, ov in (('ШАГ', {'ШАГ': '51'}), ('HOST', {'HOST': 'bumblebee-2503'}), ('IP', {'IP': '192.0.2.72'}), ('drone sha', {'DRONE_PY_SHA256': OLD_SHA['drone']}),
                         ('launch sha', {'LAUNCH_SHA256': OLD_SHA['launch']}), ('launch src sha', {'LAUNCH_SRC_SHA256': OLD_SHA['launchsrc']}), ('launch src missing', {'LAUNCH_SRC_SHA256': None}), ('floor sha', {'FLOOR_FRAME_SHA256': '0' * 64}), ('cmake sha', {'CMAKELISTS_SHA256': OLD_SHA['cmake']}),
                         ('residual', {'ОСТАТОК': 'ПРИНЯТО'}), ('residual missing', {'ОСТАТОК': None}), ('gazebo', {'ИТОГ_GAZEBO': ''}), ('review', {'НЕЗАВИСИМАЯ_ПРОВЕРКА': ''}),
                         ('words', {'СЛОВА_ВЛАДЕЛЬЦА': ''}), ('who', {'СОЗДАЛ': 'чат 2'})):
            sb.put_gate(**ov)
            rc, out, log, sh = sb.ps('install', 'SERVICE-FLOOR')
            self.assertEqual(rc, 4, (what, rc, out[-300:]))
            self.assertIsNone(sh, what)
        sb.put_gate(text=sb.gate_text() + 'ШАГ=71\n')
        rc, out, log, sh = sb.ps('install', 'SERVICE-FLOOR')
        self.assertEqual(rc, 4)
        sb.drop_gate()
        rc, out, log, sh = sb.ps('install', 'SERVICE-FLOOR')
        self.assertEqual(rc, 4)
        self.assertIn('нет разрешения', log)
        sb.put_gate()

    def test_safety_words_and_modes_without_gate(self):
        sb = sandbox()
        rc, *_ = sb.ps('install', '')
        self.assertEqual(rc, 4)
        rc, *_ = sb.ps('rollback', 'SERVICE-FLOOR')
        self.assertEqual(rc, 4)
        sb.drop_gate()
        try:
            for mode, safety in (('check', ''), ('node', ''), ('rollback', 'SERVICE-OTKAT')):
                rc, out, log, sh = sb.ps(mode, safety)
                self.assertEqual(rc, 0, (mode, out[-300:]))
        finally:
            sb.put_gate()


class C_Substitution(unittest.TestCase):
    def test_generated_scripts(self):
        for mode, safety in (('check', ''), ('node', ''), ('install', 'SERVICE-FLOOR'), ('rollback', 'SERVICE-OTKAT')):
            t = open(gen(mode, safety), encoding='utf-8').read()
            self.assertNotIn('__BB_TARGET_HOST__', t, mode)
            self.assertEqual(len(re.findall(r'(?m)^case .* \[ "\$\(hostname\)" = "bumblebee-e6b1" \] \|\| stop "hostname \$\(hostname\), нужен bumblebee-e6b1\. ', t)), 1, mode)
            self.assertNotRegex(t, r'(?m)^#@@(STAMP|TABLE|FILES)@@$')
            self.assertNotIn('\r', t)
        t = open(gen('install', 'SERVICE-FLOOR'), encoding='utf-8').read()
        tab = re.search(r"(?s)TABLE='\n(.*?)\n'\n", t).group(1).splitlines()
        self.assertEqual(len(tab), 6)
        want = ['dr ros2_ws/src/bumblebee/examples/drone.py %s %s drone -' % (OLD_SHA['drone'], NEW_SHA['drone']),
                'ls ros2_ws/src/bumblebee/launch/bumblebee.launch.py %s %s launchsrc -' % (OLD_SHA['launchsrc'], NEW_SHA['launchsrc']),
                'li bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py %s %s launch -' % (OLD_SHA['launch'], NEW_SHA['launch']),
                'fs ros2_ws/src/bumblebee/src/python/floor_frame.py - %s floor 755' % NEW_SHA['floor'],
                'fi bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py - %s floor 755' % NEW_SHA['floor'],
                'cm ros2_ws/src/bumblebee/CMakeLists.txt %s %s cmake -' % (OLD_SHA['cmake'], NEW_SHA['cmake'])]
        self.assertEqual(tab, want)
        for k in ('drone', 'launch', 'launchsrc', 'floor', 'cmake'):
            self.assertEqual(len(re.findall(r"(?m)^F_%s='[A-Za-z0-9+/=]+'$" % k, t)), 1, k)
        self.assertRegex(t, r'(?m)^STAMP=\d{8}_\d{6}$')
        t = open(gen('rollback', 'SERVICE-OTKAT'), encoding='utf-8').read()
        self.assertEqual(len(re.search(r"(?s)TABLE='\n(.*?)\n'\n", t).group(1).splitlines()), 6)
        self.assertNotIn("F_drone='", t)


class D_Install(unittest.TestCase):
    def setUp(self):
        self.sh = gen('install', 'SERVICE-FLOOR')
        time.sleep(1.1)   # another stamp for the next generated script

    def test_install_ok_and_idempotent(self):
        h = new_home()
        self.assertEqual(h.state(), OLD_STATE)
        other0 = {k: tree_hash(os.path.join(h.home, p)) for k, p in (('cpp', 'ros2_ws/src/bumblebee/src/cpp'), ('keep', '.ros'))}
        modes0 = {k: stat.S_IMODE(os.stat(h.path(k)).st_mode) for k in ('dr', 'ls', 'li', 'cm')}
        rc, out, err = h.run(self.sh)
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(last(out).startswith('BB_FLOOR_INSTALL_DONE replaced=6'), last(out))
        self.assertEqual(h.state(), NEW_STATE)
        self.assertEqual(len(re.findall(r'(?m)^PF_CHECK \w+ \S+ OK$', out)), 6)
        self.assertEqual(h.leftovers(), [])
        for k in ('dr', 'ls', 'li', 'cm'):
            self.assertEqual(stat.S_IMODE(os.stat(h.path(k)).st_mode), modes0[k], k)
        for k in ('fs', 'fi'):
            self.assertEqual(stat.S_IMODE(os.stat(h.path(k)).st_mode), 0o755, k)
        self.assertEqual({k: tree_hash(os.path.join(h.home, p)) for k, p in (('cpp', 'ros2_ws/src/bumblebee/src/cpp'), ('keep', '.ros'))}, other0)
        for n in ('aruco_detect.py', 'camera_fix.py'):
            self.assertTrue(os.path.isfile(os.path.join(h.home, 'bench_ws/r2j/install/bumblebee/lib/bumblebee', n)))
        bk = h.backups()
        self.assertEqual(len(bk), 1)
        b = os.path.join(h.home, 'bb_backup', bk[0])
        self.assertEqual(sha(os.path.join(b, 'old', PLACES['dr'][0])), OLD_SHA['drone'])
        self.assertEqual(sha(os.path.join(b, 'old', PLACES['cm'][0])), OLD_SHA['cmake'])
        self.assertFalse(os.path.exists(os.path.join(b, 'old', PLACES['fs'][0])))
        self.assertEqual(sorted(os.listdir(os.path.join(b, 'new'))), ['cmake', 'drone', 'floor', 'launch', 'launchsrc'])
        self.assertEqual(len(open(os.path.join(b, 'MANIFEST.tsv'), encoding='utf-8').read().strip().splitlines()), 7)
        t1 = tree_hash(h.home)
        rc, out, err = h.run(self.sh)           # second run: the same script (same STAMP) -- already there
        self.assertEqual(rc, 0, out)
        self.assertIn('BB_FLOOR_ALREADY', last(out))
        self.assertEqual(tree_hash(h.home), t1)

    def refusal(self, h, want, env=None, use_proc=True):
        t0 = tree_hash(h.home)
        rc, out, err = h.run(self.sh, env, use_proc)
        self.assertEqual(rc, 1, out + err)
        self.assertIn('BB_FLOOR_STOP', last(out))
        self.assertIn(want, last(out))
        self.assertEqual(tree_hash(h.home), t0, 'refusal changed the home')
        self.assertEqual(h.backups(), [])

    def test_refusals_before_any_change(self):
        h = new_home(service='active'); self.refusal(h, 'служба bumblebee запущена')
        h = new_home(); h.svc('bumblebee', 'activating'); self.refusal(h, 'служба bumblebee запущена')
        h = new_home(); h.fake_proc(4242, 'python3 /x/mavros_node --ros-args'); self.refusal(h, 'стек полёта работает')
        h = new_home(); h.fake_proc(4243, 'python3 /home/lb/x/floor_frame.py'); self.refusal(h, 'стек полёта работает')
        h = new_home(); self.refusal(h, 'это не третий дрон', env={'FAKE_HOSTNAME': 'bumblebee-2503'})
        h = new_home(); self.refusal(h, 'это не третий дрон', env={'FAKE_HOSTNAME': 'bumblebee-20ec'})
        h = new_home(); self.refusal(h, 'нужен bumblebee-e6b1', env={'FAKE_HOSTNAME': 'bumblebee-1a2b'})
        h = new_home(); open(os.path.join(h.home, 'start_bumblebee.sh'), 'w').write('source /home/lb/ros2_ws/install/setup.bash\n'); self.refusal(h, 'нет строки оверлея r2j')
        h = new_home(); open(os.path.join(h.home, 'start_bumblebee.sh'), 'w').write('source /home/lb/bench_ws/r2j/install/local_setup.bash\nsource /home/lb/ros2_ws/install/setup.bash\n'); self.refusal(h, 'строка ros2_ws ниже')
        h = new_home(); os.remove(os.path.join(h.home, 'start_bumblebee.sh')); self.refusal(h, 'нет ~/start_bumblebee.sh')
        # "before" is not exactly before
        h = new_home(); open(h.path('dr'), 'a').write('# edited\n'); self.refusal(h, 'не ровно «до»')
        h = new_home(); open(h.path('ls'), 'a').write('# edited\n'); self.refusal(h, 'не ровно «до»')
        h = new_home(); open(h.path('cm'), 'a').write('# edited\n'); self.refusal(h, 'не ровно «до»')
        h = new_home(); open(h.path('fs'), 'w').write('# a foreign floor_frame\n'); self.refusal(h, 'не ровно «до»')
        h = new_home(); os.remove(h.path('li')); self.refusal(h, 'не ровно «до»')
        h = new_home(); shutil.copyfile(os.path.join(PKG, 'files/floor_frame.py'), h.path('fs')); self.refusal(h, 'не ровно «до»')   # one of two places already new
        h = new_home(); os.remove(h.path('dr')); os.symlink(OLD_SRC['drone'], h.path('dr')); self.refusal(h, 'не ровно «до»')
        h = new_home(); d = os.path.dirname(h.path('fi')); os.chmod(d, 0o555)
        try:
            self.refusal(h, 'не ровно «до»')
        finally:
            os.chmod(d, 0o755)
        h = new_home(); os.makedirs(os.path.join(h.home, 'bb_backup'))
        # an existing backup folder with the same stamp
        stamp = re.search(r'(?m)^STAMP=(\S+)$', open(self.sh, encoding='utf-8').read()).group(1)
        os.makedirs(os.path.join(h.home, 'bb_backup', 'floor_hold_' + stamp))
        t0 = tree_hash(h.home); rc, out, err = h.run(self.sh)
        self.assertEqual(rc, 1); self.assertIn('уже есть', last(out)); self.assertEqual(tree_hash(h.home), t0)

    def test_partial_then_rollback(self):
        h = new_home()
        rc, out, err = h.run(self.sh, env={'FAKE_MV_FAIL': 'bumblebee/launch/bumblebee.launch.py'})
        self.assertEqual(rc, 2, out + err)
        self.assertIn('BB_FLOOR_PARTIAL', last(out))
        st = h.state()
        self.assertEqual(st['dr'], NEW_SHA['drone'])      # the first row was replaced
        self.assertEqual(st['ls'], OLD_SHA['launchsrc'])
        self.assertEqual(len(h.backups()), 1)
        # rollback brings everything back
        time.sleep(1.1)
        rb = gen('rollback', 'SERVICE-OTKAT')
        rc, out, err = h.run(rb)
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(last(out).startswith('BB_FLOOR_ROLLBACK_DONE'), last(out))
        self.assertEqual(h.state(), OLD_STATE)

    def test_service_check_uses_state_failed_ok(self):
        h = new_home(service='failed')
        rc, out, err = h.run(self.sh)
        self.assertEqual(rc, 0, out)
        self.assertEqual(h.state(), NEW_STATE)


class E_Rollback(unittest.TestCase):
    def installed(self):
        sh = gen('install', 'SERVICE-FLOOR'); time.sleep(1.1)
        h = new_home()
        rc, out, err = h.run(sh)
        assert rc == 0, out
        self.assertEqual(h.state(), NEW_STATE)
        return h

    def test_rollback_restores_and_moves_aside(self):
        h = self.installed()
        rb = gen('rollback', 'SERVICE-OTKAT')
        stamp = re.search(r'(?m)^STAMP=(\S+)$', open(rb, encoding='utf-8').read()).group(1)
        rc, out, err = h.run(rb)
        self.assertEqual(rc, 0, out + err)
        self.assertTrue(last(out).startswith('BB_FLOOR_ROLLBACK_DONE'), last(out))
        self.assertEqual(h.state(), OLD_STATE)
        self.assertEqual(len(re.findall(r'(?m)^PF_CHECK \w+ \S+ OK$', out)), 6)
        rdir = os.path.join(h.home, 'bb_backup', 'floor_hold_rollback_' + stamp)
        self.assertEqual(sha(os.path.join(rdir, 'cur', PLACES['fs'][0])), NEW_SHA['floor'])      # nothing deleted: copies of the new files
        self.assertEqual(sha(os.path.join(rdir, 'cur', PLACES['dr'][0])), NEW_SHA['drone'])
        self.assertEqual(sha(os.path.join(rdir, 'moved_fs')), NEW_SHA['floor'])                 # floor_frame.py moved, not deleted
        self.assertEqual(sha(os.path.join(rdir, 'moved_fi')), NEW_SHA['floor'])
        self.assertEqual(h.leftovers(), [])
        modes = {k: stat.S_IMODE(os.stat(h.path(k)).st_mode) for k in ('dr', 'ls', 'li', 'cm')}
        self.assertTrue(all(m == 0o644 for m in modes.values()), modes)
        t1 = tree_hash(h.home)
        time.sleep(1.1)
        rc, out, err = h.run(gen('rollback', 'SERVICE-OTKAT'))
        self.assertEqual(rc, 0, out)
        self.assertIn('BB_FLOOR_ALREADY_OLD', last(out))
        self.assertEqual(tree_hash(h.home), t1)
        # and the install again works over the rolled-back drone (a new stamp, a new backup folder)
        time.sleep(1.1)
        rc, out, err = h.run(gen('install', 'SERVICE-FLOOR'))
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(h.state(), NEW_STATE)
        self.assertEqual(len(h.backups()), 2)

    def test_rollback_refusals(self):
        h = self.installed(); h.svc('bumblebee', 'active')
        t0 = tree_hash(h.home); rc, out, err = h.run(gen('rollback', 'SERVICE-OTKAT'))
        self.assertEqual(rc, 1); self.assertIn('служба bumblebee запущена', last(out)); self.assertEqual(tree_hash(h.home), t0)
        h = self.installed(); h.fake_proc(77, 'x floor_frame.py')
        t0 = tree_hash(h.home); rc, out, err = h.run(gen('rollback', 'SERVICE-OTKAT'))
        self.assertEqual(rc, 1); self.assertIn('стек полёта работает', last(out)); self.assertEqual(tree_hash(h.home), t0)
        h = self.installed(); open(h.path('dr'), 'a').write('# edited after install\n')
        t0 = tree_hash(h.home); rc, out, err = h.run(gen('rollback', 'SERVICE-OTKAT'))
        self.assertEqual(rc, 1); self.assertIn('ни «до», ни «после»', last(out)); self.assertEqual(tree_hash(h.home), t0)
        h = self.installed(); shutil.rmtree(os.path.join(h.home, 'bb_backup'))
        t0 = tree_hash(h.home); rc, out, err = h.run(gen('rollback', 'SERVICE-OTKAT'))
        self.assertEqual(rc, 1); self.assertIn('нет папки резерва', last(out)); self.assertEqual(tree_hash(h.home), t0)
        h = self.installed(); b = os.path.join(h.home, 'bb_backup', h.backups()[0], 'old', PLACES['dr'][0]); open(b, 'a').write('# corrupt\n')
        t0 = tree_hash(h.home); rc, out, err = h.run(gen('rollback', 'SERVICE-OTKAT'))
        self.assertEqual(rc, 1); self.assertIn('PF_SOURCE_SKIP', out); self.assertIn('нет папки резерва', last(out)); self.assertEqual(tree_hash(h.home), t0)
        h = self.installed()
        sh = gen('rollback', 'SERVICE-OTKAT'); stamp = re.search(r'(?m)^STAMP=(\S+)$', open(sh, encoding='utf-8').read()).group(1)
        os.makedirs(os.path.join(h.home, 'bb_backup', 'floor_hold_rollback_' + stamp))
        t0 = tree_hash(h.home); rc, out, err = h.run(sh)
        self.assertEqual(rc, 1); self.assertIn('уже есть', last(out)); self.assertEqual(tree_hash(h.home), t0)

    def test_rollback_takes_the_newest_good_backup(self):
        h = self.installed()
        b = os.path.join(h.home, 'bb_backup')
        good = h.backups()[0]
        newer = 'floor_hold_29991231_235959'
        shutil.copytree(os.path.join(b, good), os.path.join(b, newer))
        open(os.path.join(b, newer, 'old', PLACES['cm'][0]), 'a').write('# corrupt\n')
        rc, out, err = h.run(gen('rollback', 'SERVICE-OTKAT'))
        self.assertEqual(rc, 0, out + err)
        self.assertIn('PF_SOURCE_SKIP', out)
        self.assertIn('PF_SOURCE ' + os.path.join(b, good), out)
        self.assertEqual(h.state(), OLD_STATE)

    def test_rollback_fails_midway_reports_partial(self):
        h = self.installed()
        rc, out, err = h.run(gen('rollback', 'SERVICE-OTKAT'), env={'FAKE_MV_FAIL': 'bumblebee/launch/bumblebee.launch.py'})
        self.assertEqual(rc, 2, out + err)
        self.assertIn('BB_FLOOR_PARTIAL', last(out))
        self.assertEqual(h.state()['dr'], OLD_SHA['drone'])
        self.assertEqual(h.state()['ls'], NEW_SHA['launchsrc'])
        time.sleep(1.1)
        rc, out, err = h.run(gen('rollback', 'SERVICE-OTKAT'))     # a second rollback finishes the job
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(h.state(), OLD_STATE)


class F_ReadOnly(unittest.TestCase):
    def test_check_reads_and_changes_nothing(self):
        sh = gen('check')
        for installed in (False, True):
            if installed:
                time.sleep(1.1)
                h = new_home(); rc, out, err = h.run(gen('install', 'SERVICE-FLOOR')); assert rc == 0
                time.sleep(1.1)
                sh = gen('check')
            else:
                h = new_home()
            t0 = tree_hash(h.home)
            rc, out, err = h.run(sh)
            self.assertEqual(rc, 0, out + err)
            self.assertEqual(last(out), 'BB_FLOOR_CHECK_DONE')
            self.assertEqual(tree_hash(h.home), t0)
            files = dict(re.findall(r'(?m)^PF_FILE (\w+) \S+ (\S+)', out))
            for k in PLACES:
                self.assertEqual(files[k], (NEW_STATE if installed else OLD_STATE)[k] or 'MISSING', k)
            self.assertRegex(out, r'(?m)^PF_STACK\s+none$')
            self.assertEqual(len(re.findall(r'(?m)^PF_OVERLAY \d+:source ', out)), 3)

    def test_real_ros_setup_sourcing_survives_the_scripts_pattern(self):
        """the node/check scripts run under `set -u`; the ROS setup.bash does not tolerate it: they switch it off around the sourcing"""
        if not os.path.exists('/opt/ros/jazzy/setup.bash'):
            self.skipTest('no ROS in this WSL')
        r = subprocess.run(['bash', '-c', 'set -u; set +u; . /opt/ros/jazzy/setup.bash < /dev/null 2>/dev/null; set -u; echo ok:${AMENT_PREFIX_PATH:+prefix}'], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), 'ok:prefix', r.stderr)
        r = subprocess.run(['bash', '-c', 'set -u; . /opt/ros/jazzy/setup.bash < /dev/null 2>&1 | head -2; echo done'], capture_output=True, text=True)
        self.assertIn('unbound variable', r.stdout + r.stderr)      # the control: without `set +u` it really fails
        for n in ('floor_check.sh', 'floor_node.sh'):
            t = open(os.path.join(PKG, 'pi', n), encoding='utf-8').read()
            self.assertIn('set +u', t, n)

    def test_check_refuses_on_a_foreign_drone(self):
        h = new_home(); t0 = tree_hash(h.home)
        rc, out, err = h.run(gen('check'), env={'FAKE_HOSTNAME': 'bumblebee-20ec'})
        self.assertEqual(rc, 1); self.assertIn('BB_FLOOR_STOP', last(out)); self.assertEqual(tree_hash(h.home), t0)

    def test_check_pkgprefix_branch_with_a_stub_ros2(self):
        h = new_home()
        os.makedirs(os.path.join(h.home, 'bench_ws/r2j/install'), exist_ok=True)
        open(os.path.join(h.stub, 'ros2'), 'w').write('#!/bin/bash\n[ "$1 $2" = "pkg prefix" ] && echo /home/lb/bench_ws/r2j/install/bumblebee\n')
        os.chmod(os.path.join(h.stub, 'ros2'), 0o755)
        rc, out, err = h.run(gen('check'), env={'BB_TEST_ROS_SETUP': '/dev/null'}, use_proc=False)      # the real /proc of WSL: no mavros_node there
        self.assertEqual(rc, 0, out + err)
        self.assertIn('PF_PKGPREFIX /home/lb/bench_ws/r2j/install/bumblebee', out)

    def node_home(self, **kw):
        h = new_home(); st = dict(version='r2jv11m3fl3f', valid=True, reason='', ground=True, land_now=False, floor=-0.31, surface=0.0, rule='ground', rate_hz=10.1, armed=False,
                                  sensor={'id': [1, 1, 0], 'min': 0.08, 'max': 30.0, 'r_raw': 0.19, 'signal_quality': 100})
        st.update(kw.get('status', {}))
        import json
        js = json.dumps(st)
        ros2 = r'''#!/bin/bash
args="$*"
case "$args" in
  *"--field armed /mavros/state"*) echo %(armed)s ;;
  *"--field connected /mavros/state"*) echo %(connected)s ;;
  "node list") printf '%(nodes)s' ;;
  *"--field data /floor_frame/status"*) %(status_cmd)s ;;
  "run tf2_ros tf2_echo map floor") %(tf)s ;;
  "param get /second_camera/second_camera_fix max_rate_hz") echo "%(max_rate)s" ;;
  "pkg prefix bumblebee") echo %(prefix)s ;;
esac
''' % dict(armed=kw.get('armed', 'false'), connected=kw.get('connected', 'true'), nodes=kw.get('nodes', '/floor_frame\\n/main_camera/main_camera_fix\\n/qos_relay\\n'),
           status_cmd=('cat %s/status.txt' % h.stub) if not kw.get('no_status') else 'true',
           tf=kw.get('tf', "printf 'At time 1.0\\n- Translation: [0.000, 0.000, -0.310]\\n- Rotation: in Quaternion [0,0,0,1]\\n'"),
           max_rate=kw.get('max_rate', 'Double value is: 5.0'), prefix=kw.get('prefix', '/home/lb/bench_ws/r2j/install/bumblebee'))
        with open(os.path.join(h.stub, 'status.txt'), 'w', encoding='utf-8') as fh:
            if kw.get('status_format') == 'yaml':      # a YAML single-quoted scalar (older ros2)
                fh.write("'" + js.replace("'", "''") + "'\n")
            else:                                       # the real jazzy `ros2 topic echo --field data`: the raw string, then a line of ---
                fh.write(js + "\n---\n")
        p = os.path.join(h.stub, 'ros2'); open(p, 'w').write(ros2); os.chmod(p, 0o755)
        for s in ('bumblebee', 'wifi-manager', 'notify-manager', 'led-default'):
            h.svc(s, kw.get('svc', {}).get(s, 'active'))
        if kw.get('camera_changed'):
            open(os.path.join(h.home, 'bench_ws/r2j/install/bumblebee/lib/bumblebee/camera_fix.py'), 'a').write('# edited\n')
        if kw.get('installed', True):
            for k in PLACES:
                if PLACES[k][1] in NEW_SHA:
                    os.makedirs(os.path.dirname(h.path(k)), exist_ok=True)
                    fn = {'drone': 'drone.py', 'launch': 'bumblebee.launch.py', 'launchsrc': 'bumblebee.launch_src.py', 'floor': 'floor_frame.py', 'cmake': 'CMakeLists.txt'}[PLACES[k][1]]
                    shutil.copyfile(os.path.join(PKG, 'files', fn), h.path(k))
        return h

    def run_node(self, h, extra_env=None):
        sh = gen('node')
        env = {'BB_TEST_ROS_SETUP': '/dev/null', 'BB_TEST_ROS_ENV': '/dev/null'}
        env.update(extra_env or {})
        rc, out, err = h.run(sh, env=env, use_proc=True)
        raw = rawfile(out)
        r2 = sandbox().ps('node', generate=False, fromraw=raw)
        return rc, out, err, r2

    def test_node_good(self):
        h = self.node_home(); t0 = tree_hash(h.home)
        rc, out, err, r2 = self.run_node(h)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(last(out), 'BB_FLOOR_NODE_DONE')
        self.assertIn('FF_STATUS version="r2jv11m3fl3f"', out)
        self.assertIn('FF_STATUS rate_hz=10.1', out)
        self.assertEqual(tree_hash(h.home), t0)
        self.assertEqual(r2[0], 0, r2[1][-900:])
        self.assertIn('# VERDICT READ OK', r2[2])

    def test_node_each_failure_is_reported(self):
        for what, kw, need in (
                ('valid false', dict(status=dict(valid=False, reason='no rangefinder sample yet')), 'НЕ ТАК: valid'),
                ('flying', dict(status=dict(ground=False)), 'НЕ ТАК: ground'),
                ('land_now', dict(status=dict(land_now=True)), 'НЕ ТАК: land_now'),
                ('floor null', dict(status=dict(floor=None)), 'НЕ ТАК: floor не число'),
                ('rate low', dict(status=dict(rate_hz=2.0)), 'НЕ ТАК: rate_hz'),
                ('old version', dict(status=dict(version='r2jv11m3fl3d')), 'НЕ ТАК: version'),
                ('no tf', dict(tf='true'), 'НЕ ТАК: нет TF'),
                ('no node', dict(nodes='/qos_relay\\n'), 'НЕ ТАК: нет узла /floor_frame'),
                ('camera_fix changed', dict(camera_changed=True), 'НЕ ТАК: camera_fix.py оверлея не r2m_cam'),
                ('wrong prefix', dict(prefix='/home/lb/ros2_ws/install/bumblebee'), 'НЕ ТАК: пакет bumblebee не из оверлея r2j'),
                ('service down', dict(svc={'bumblebee': 'failed'}), 'НЕ ТАК: служба bumblebee'),
                ('not installed', dict(installed=False), 'НЕ ТАК: drone.py не «после»')):
            h = self.node_home(**kw)
            rc, out, err, r2 = self.run_node(h)
            self.assertEqual(r2[0], 5, (what, r2[1][-700:], out[-500:]))
            self.assertIn(need, r2[2], what)
            self.assertIn('CONDITIONS_NOT_MET', r2[2], what)

    def test_node_yaml_status_format_and_informational_services(self):
        h = self.node_home(status_format='yaml', svc={'led-default': 'inactive', 'wifi-manager': 'inactive'})
        rc, out, err, r2 = self.run_node(h)
        self.assertEqual(rc, 0, out + err)
        self.assertIn('FF_STATUS version="r2jv11m3fl3f"', out)
        self.assertEqual(r2[0], 0, r2[1][-600:])
        self.assertIn('К СВЕДЕНИЮ (не отказ): служба led-default', r2[2])

    def test_node_refuses_without_connection(self):
        h = self.node_home(connected='false'); t0 = tree_hash(h.home)
        rc, out, err, r2 = self.run_node(h)
        self.assertEqual(rc, 1); self.assertIn('BB_FLOOR_STOP', last(out)); self.assertNotIn('FF_STATUS', out); self.assertEqual(tree_hash(h.home), t0)

    def test_node_refuses_when_armed_or_foreign(self):
        h = self.node_home(armed='true'); t0 = tree_hash(h.home)
        rc, out, err, r2 = self.run_node(h)
        self.assertEqual(rc, 1); self.assertIn('BB_FLOOR_STOP', last(out)); self.assertNotIn('FF_STATUS', out); self.assertEqual(r2[0], 4); self.assertEqual(tree_hash(h.home), t0)
        h = self.node_home(); rc, out, err = h.run(gen('node'), env={'FAKE_HOSTNAME': 'bumblebee-2503'})
        self.assertEqual(rc, 1); self.assertNotIn('PF_ARMED', out)


class H_Cmd(unittest.TestCase):
    """the last lines of every .cmd (the part after `set RC=`) run for real under cmd.exe with a fixed RC: no drone is contacted"""
    def tail_run(self, name, rc):
        t = open(os.path.join(PKG, name), encoding='utf-8').read().replace('\r\n', '\n')
        marker = 'set RC=%ERRORLEVEL%\n'
        i = t.index(marker)
        body = '@echo off\nchcp 65001 >nul\nset RC=%d\n' % rc + t[i + len(marker):]
        d = os.path.join(SBROOT, 'cmdtail')
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, 'tail_%d.cmd' % time.time_ns())
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(body.replace('\n', '\r\n'))
        r = subprocess.run(['cmd.exe', '/c', win(p)], capture_output=True, env=dict(os.environ, BB_NO_PAUSE='1'), stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout + r.stderr).decode('utf-8', errors='replace')

    def test_every_final_block_parses_and_returns_the_code(self):
        for name in ('70_sverka_floor_e6b1.cmd', '71_ustanovka_floor_e6b1.cmd', '72_otkat_floor_e6b1.cmd', '73_sostoyanie_uzla_floor_e6b1.cmd'):
            for rc in (0, 3, 4, 5, 6):
                code, out = self.tail_run(name, rc)
                self.assertEqual(code, rc, (name, rc, out))
                self.assertNotIn('unexpected', out.lower(), (name, rc, out))


class G_Verdicts(unittest.TestCase):
    """PowerShell verdicts on outputs of the Pi scripts (-FromRaw)"""
    def run_raw(self, mode, safety, home_after):
        sb = sandbox()
        sh = gen(mode, safety)
        h = new_home()
        if mode == 'rollback':
            rc, out, err = h.run(gen('install', 'SERVICE-FLOOR')); assert rc == 0; time.sleep(1.1)
            sh = gen(mode, safety)
        rc, out, err = h.run(sh)
        raw = rawfile(out)
        return sb.ps(mode, safety, generate=False, fromraw=raw), out

    def test_install_done_verdict(self):
        (rc, win_txt, log, sh), out = self.run_raw('install', 'SERVICE-FLOOR', None)
        self.assertEqual(rc, 0, win_txt[-600:]); self.assertIn('# VERDICT DONE', log)

    def test_rollback_done_verdict(self):
        (rc, win_txt, log, sh), out = self.run_raw('rollback', 'SERVICE-OTKAT', None)
        self.assertEqual(rc, 0, win_txt[-600:]); self.assertIn('# VERDICT DONE', log)

    def test_refused_partial_and_unknown_verdicts(self):
        sb = sandbox()
        for text, want_rc, want in (('PF_HOST bumblebee-e6b1\nBB_FLOOR_STOP служба bumblebee запущена\n', 4, 'REFUSED'),
                                    ('PF_HOST bumblebee-e6b1\nPF_STATE files=6 old=6 target=0 other=0\nPF_BEGIN_REPLACE\nPF_DONE dr x\nBB_FLOOR_PARTIAL не заменить\n', 6, 'PARTIAL_OR_UNKNOWN'),
                                    ('PF_HOST bumblebee-e6b1\n', 6, 'PARTIAL_OR_UNKNOWN'),
                                    ('PF_HOST bumblebee-e6b1\nPF_STATE files=6 old=0 target=6 other=0\nBB_FLOOR_ALREADY floor_hold уже стоит\n', 3, 'ALREADY')):
            raw = rawfile(text)
            rc, w, log, sh = sb.ps('install', 'SERVICE-FLOOR', generate=False, fromraw=raw)
            self.assertEqual(rc, want_rc, (text, w[-300:])); self.assertIn(want, log)
        # a DONE line with fewer than 6 OK checks is not DONE
        raw = rawfile('PF_STATE files=6 old=6 target=0 other=0\nPF_CHECK dr x OK\nBB_FLOOR_INSTALL_DONE replaced=6 backup=/x\n')
        rc, w, log, sh = sb.ps('install', 'SERVICE-FLOOR', generate=False, fromraw=raw)
        self.assertEqual(rc, 6)

    def test_real_reading_of_the_drone_27_11_is_before(self):
        """70 on e6b1, 27.11 09:02 (the real output, kept in tests/data): src launch r2j 62be01db, overlay launch r2m_cam 5c867929, camera_fix r2m_cam,
        drone.py r2j, CMakeLists r2j, no floor_frame.py = exactly 'before' -> the install is allowed (the first package version called this 'foreign')"""
        sb = sandbox()
        src = os.path.join(HERE, 'data', 'floor_check_e6b1_real_20261127_090253.txt')
        raw = rawfile(open(src, encoding='utf-8').read())
        rc, w, log, sh = sb.ps('check', generate=False, fromraw=raw)
        self.assertEqual(rc, 0, w[-500:])
        self.assertIn('ДО (прежние файлы', log)
        self.assertIn('Можно ставить floor_hold', log)
        self.assertNotIn('смесь или чужое', log)

    def test_check_verdict_old_and_new(self):
        sb = sandbox()
        h = new_home(); rc, out, err = h.run(gen('check'))
        raw = rawfile(out.replace('PF_PKGPREFIX не читался (тест на ПК)', 'PF_PKGPREFIX /home/lb/bench_ws/r2j/install/bumblebee'))
        rc, w, log, sh = sb.ps('check', generate=False, fromraw=raw)
        self.assertEqual(rc, 0, w[-500:]); self.assertIn('ДО (прежние файлы', log); self.assertIn('Можно ставить floor_hold', log)


def tearDownModule():
    print('\nsandbox and fake homes (kept, nothing deleted): ' + SCRATCH)


if __name__ == '__main__':
    unittest.main(verbosity=2)
