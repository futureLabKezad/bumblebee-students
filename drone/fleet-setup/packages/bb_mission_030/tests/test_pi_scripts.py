"""The scripts that run on the Pi (check, stage, install, rollback), on the PC, in a folder that
plays "/" (BBM_TEST_ROOT). 23.11.2026. They are the files run_bb_mission.ps1 -Mode generate wrote
(the newest work/gen_pi_* folder, two generations = two stamps), so the launcher's own filling
of the templates is tested too. systemctl / journalctl / ss / sleep and the server's HTTP answer
are small stand-ins in <root>/bin; no real service, no sudo, no network.

What this cannot show: sudo, a real systemd, ROS, the ssh part of the launcher (first exercised
by the READ ONLY 60 on the drone).
"""
import glob
import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
PAYLOAD = os.path.join(PKG, 'payload')
UNITS = ['bb-mission.service', 'bb-mission-student.socket', 'bb-mission-student@.service']

STUBS = {
    'systemctl': r'''#!/bin/bash
echo "$*" >> "$BBM_TEST_ROOT/systemctl.log"
case "$1" in
    --version) echo "systemd 255 (test)"; exit 0 ;;
    is-active) if [ "$2" = bumblebee.service ]; then cat "$BBM_TEST_ROOT/stack" 2>/dev/null || echo active; else [ -e "$BBM_TEST_ROOT/etc/systemd/system/$2" ] && echo active || echo inactive; fi; exit 0 ;;
    is-enabled) [ -e "$BBM_TEST_ROOT/etc/systemd/system/$2" ] && echo enabled || echo not-found; exit 0 ;;
    show) echo 0; exit 0 ;;
esac
if [ -r "$BBM_TEST_ROOT/fail_systemctl" ] && [ "$*" = "$(cat "$BBM_TEST_ROOT/fail_systemctl")" ]; then exit 1; fi
if [ "$*" = "start bb-mission.service" ]; then          # what the server writes when it starts
    J="$BBM_TEST_ROOT/var/lib/bb_mission/journal"; mkdir -p "$J"
    echo "2026-11-23 10:00:00 mission server 0.2.0 on 0.0.0.0:8766 (REAL), data /var/lib/bb_mission, pid 1" >> "$J/server_20261123.log"
    if [ -e "$BBM_TEST_ROOT/sandbox_bad" ]; then echo "2026-11-23 10:00:02 student sandbox: the sandbox runs as the same user as the drone software (uid 1000)" >> "$J/server_20261123.log"
    else echo "2026-11-23 10:00:02 student sandbox: OK (another user, no network)" >> "$J/server_20261123.log"; fi
fi
exit 0
''',
    'journalctl': '#!/bin/bash\necho "(stand-in journal)"\n',
    'python3': r'''#!/bin/bash
case "$*" in
    *urllib.request.urlopen*) [ -e "$BBM_TEST_ROOT/http_down" ] && { echo "no answer: URLError"; exit 1; }
        echo '{"active": null, "detector": null, "confirmed": false}'; exit 0 ;;
esac
exec /usr/bin/python3 "$@"
''',
    'ss': '#!/bin/bash\nexit 0\n',
    'sleep': '#!/bin/bash\nexit 0\n',
}


def generations():
    dirs = sorted(glob.glob(os.path.join(PKG, 'work', 'gen_pi_*')))
    if not dirs:
        raise unittest.SkipTest('no work/gen_pi_* folder: run tests\\run_pi_tests.ps1')
    gens = []
    for stage in sorted(glob.glob(os.path.join(dirs[-1], '*.stage.generated.sh'))):
        base = stage[:-len('.stage.generated.sh')]
        with open(stage, encoding='utf-8') as f:
            head = f.read(4000)
        gens.append({'stage': stage, 'check': base + '.check.generated.sh', 'rollback': base + '.rollback.sh',
                     'stamp': re.search(r'^STAMP=(\S+)$', head, re.M).group(1), 'want': re.search(r'^WANT=(\S+)$', head, re.M).group(1)})
    if len(gens) < 2:
        raise unittest.SkipTest('two generations are needed')
    return gens


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def tree(root):
    out = {}
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            p = os.path.join(dirpath, name)
            out[os.path.relpath(p, root)] = sha(p)
    return out


class Root:
    def __init__(self):
        self.r = tempfile.mkdtemp(prefix='bbm_root_')
        for d in ('bin', 'home/lb', 'etc/systemd/system', 'var/backups', 'opt', 'etc/bumblebee'):
            os.makedirs(os.path.join(self.r, d))
        for name, text in STUBS.items():
            p = os.path.join(self.r, 'bin', name)
            with open(p, 'w', newline='\n') as f:
                f.write(text)
            os.chmod(p, 0o755)
        self.put('hostname', 'bumblebee-e6b1\n')
        self.put('mac', '2c:cf:67:d7:e6:b1\n')
        self.put('armed', 'false\n')
        self.put('home/lb/start_bumblebee.sh', 'source /opt/ros/jazzy/setup.bash\nsource /home/lb/ros2_ws/install/setup.bash\n')

    def put(self, rel, text):
        with open(os.path.join(self.r, rel), 'w', newline='\n') as f:
            f.write(text)

    def rm(self, rel):
        os.rename(os.path.join(self.r, rel), os.path.join(self.r, rel + '.off'))

    def run(self, script, *args, stdin_script=False):
        env = dict(os.environ, BBM_TEST_ROOT=self.r)
        if stdin_script:
            with open(script, 'rb') as f:
                p = subprocess.run(['bash', '-s'], stdin=f, capture_output=True, env=env, timeout=120)
        else:
            p = subprocess.run(['bash', script] + list(args), capture_output=True, env=env, timeout=120)
        return p.returncode, p.stdout.decode('utf-8', 'replace') + p.stderr.decode('utf-8', 'replace')

    def stage_dir(self, g):
        return os.path.join(self.r, 'home/lb/bb_stage', 'bb_mission_' + g['stamp'])

    def calls(self):
        p = os.path.join(self.r, 'systemctl.log')
        if not os.path.exists(p):
            return []
        with open(p) as f:
            return [line.strip() for line in f if not line.startswith(('is-', '--version', 'show'))]

    def installed(self):
        """Names of package parts that are in place."""
        there = [u for u in UNITS if os.path.exists(os.path.join(self.r, 'etc/systemd/system', u))]
        if os.path.exists(os.path.join(self.r, 'opt/bb_mission')):
            there.append('opt')
        return there


class PiScripts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g1, cls.g2 = generations()[:2]

    def setUp(self):
        self.root = Root()
        self.addCleanup(shutil.rmtree, self.root.r, True)

    def state(self, g=None):
        code, out = self.root.run((g or self.g1)['check'], stdin_script=True)
        m = re.search(r'^BBM_STATE (\S+) manifest=(\S+)$', out, re.M)
        self.assertTrue(code == 0 and m and 'BBM_CHECK_DONE' in out, out)
        self.assertEqual(m.group(2), self.g1['want'])
        return m.group(1), out

    def stage(self, g=None):
        g = g or self.g1
        code, out = self.root.run(g['stage'], stdin_script=True)
        return code, out

    def install(self, g=None):
        g = g or self.g1
        return self.root.run(os.path.join(self.root.stage_dir(g), 'bbm_install.sh'), g['stamp'], g['want'])

    def rollback(self, stamp='20261123_120000'):
        with open(self.g1['rollback'], encoding='utf-8') as f:
            text = f.read()
        env = dict(os.environ, BBM_TEST_ROOT=self.root.r)
        p = subprocess.run(['bash', '-c', text, '_', stamp], capture_output=True, env=env, timeout=120)   # as the launcher does
        return p.returncode, p.stdout.decode('utf-8', 'replace') + p.stderr.decode('utf-8', 'replace')

    # ---------------------------------------------------------------- the good path
    def test_check_stage_install_check_rollback_check(self):
        self.assertEqual(self.state()[0], 'not_installed')
        def files():                                                      # everything but the stand-in's own call log
            return {k: v for k, v in tree(self.root.r).items() if k != 'systemctl.log'}
        before = files()
        self.assertEqual(self.state()[0], 'not_installed')
        self.assertEqual(files(), before)                                 # the check wrote nothing

        code, out = self.stage()
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r'BBM_STAGE_OK %s %s files=24' % (self.g1['stamp'], self.g1['want']))   # 0.3.0: flights.py is one file more than v5
        staged = tree(self.root.stage_dir(self.g1))
        self.assertEqual(staged, tree(PAYLOAD))                           # byte for byte the package
        self.assertEqual(self.root.installed(), [])                       # staging installs nothing
        self.assertEqual(self.root.calls(), [])                           # and touches no service

        code, out = self.install()
        self.assertEqual(code, 0, out)
        self.assertIn('BBM_INSTALL_DONE ' + self.g1['stamp'], out)
        opt = tree(os.path.join(self.root.r, 'opt/bb_mission'))
        self.assertTrue(opt.pop('INSTALLED.txt'))
        self.assertEqual(opt, tree(os.path.join(PAYLOAD, 'opt/bb_mission')))
        for u in UNITS:
            self.assertEqual(sha(os.path.join(self.root.r, 'etc/systemd/system', u)), sha(os.path.join(PAYLOAD, 'systemd', u)))
        mode = lambda rel: stat.S_IMODE(os.stat(os.path.join(self.root.r, rel)).st_mode)
        self.assertEqual(mode('opt/bb_mission/start_bb_mission.sh'), 0o755)
        self.assertEqual(mode('opt/bb_mission/bb_mission/broker.py'), 0o644)
        self.assertEqual(mode('etc/systemd/system/bb-mission.service'), 0o644)
        self.assertEqual(self.root.calls(), ['daemon-reload', 'enable bb-mission-student.socket bb-mission.service',
                                             'start bb-mission-student.socket', 'start bb-mission.service'])
        self.assertTrue(os.path.exists(os.path.join(self.root.r, 'var/backups', 'bb_mission_install_' + self.g1['stamp'], 'log.txt')))
        state, out = self.state()
        self.assertEqual(state, 'installed_same', out)
        self.assertIn('BBM_FILES same=21 have=21 total=21 files_in_opt=18', out)       # 0.3.0: + flights.py (Мак 01.12)
        self.assertIn('student sandbox: OK', out)

        everything = len(tree(os.path.join(self.root.r, 'opt'))) + len(UNITS)
        code, out = self.rollback()
        self.assertEqual(code, 0, out)
        self.assertIn('BBM_ROLLBACK_DONE', out)
        self.assertEqual(self.root.installed(), [])
        moved = tree(os.path.join(self.root.r, 'var/backups/bb_mission_rollback_20261123_120000'))
        self.assertEqual(len(moved), everything + 1)                      # every file moved, plus log.txt: nothing deleted
        self.assertIn('disable --now bb-mission.service bb-mission-student.socket', self.root.calls())
        self.assertEqual(self.state()[0], 'not_installed')
        self.assertEqual(self.rollback('20261123_120001')[0], 11)         # nothing to roll back

    # ---------------------------------------------------------------- refusals before any change
    def test_another_drone_is_refused_by_every_script(self):
        self.stage()
        for name, text in (('hostname', 'bumblebee-20ec\n'), ('mac', '88:a2:9e:57:20:ec\n'), ('hostname', 'bumblebee-2503\n'), ('mac', '88:a2:9e:57:25:03\n')):
            keep = open(os.path.join(self.root.r, name)).read()
            self.root.put(name, text)
            before = tree(self.root.r)
            results = [self.root.run(self.g1['check'], stdin_script=True), self.root.run(self.g2['stage'], stdin_script=True),
                       self.install(), self.rollback(),
                       self.root.run(os.path.join(self.root.stage_dir(self.g1), 'bbm_root_install.sh'), self.g1['stamp'], self.g1['want'])]
            for code, out in results:
                self.assertEqual(code, 4, out)
                self.assertIn('BBM_STOP wrong_host', out)
            self.assertEqual(tree(self.root.r), before)
            self.assertEqual(self.root.calls(), [])
            self.root.put(name, keep)

    def test_armed_or_unknown_is_refused(self):
        for armed in ('true\n', 'unknown\n', 'garbage\n', ''):
            self.root.put('armed', armed)
            code, out = self.stage(self.g2)
            self.assertEqual(code, 13, out)
            self.assertIn('not_disarmed', out)
            self.assertFalse(os.path.exists(self.root.stage_dir(self.g2)))
        self.root.put('armed', 'false\n')
        self.assertEqual(self.stage()[0], 0)
        self.root.put('armed', 'true\n')
        code, out = self.install()
        self.assertEqual(code, 13, out)
        self.assertEqual(self.root.installed(), [])
        self.assertEqual(self.root.calls(), [])
        # armed while the owner was typing the password: read again, refused (review 23.11, m2)
        self.root.put('armed', 'false\n')
        self.root.put('armed_after_password', 'true\n')
        code, out = self.install()
        self.assertEqual(code, 13, out)
        self.assertIn('read again after the password', out)
        self.assertEqual(self.root.installed(), [])
        self.assertEqual(self.root.calls(), [])
        self.root.rm('armed_after_password')
        # rollback: armed -> no; unknown -> no, also with the stack stopped (m3); changed meanwhile -> no
        self.root.put('armed', 'false\n')
        self.assertEqual(self.install()[0], 0)
        n = len(self.root.calls())
        self.root.put('armed', 'true\n')
        self.assertEqual(self.rollback()[0], 13)
        self.root.put('armed', 'unknown\n')
        self.assertEqual(self.rollback()[0], 13)
        self.root.put('stack', 'inactive\n')
        self.assertEqual(self.rollback()[0], 13)
        self.root.put('armed', 'false\n')
        self.root.put('armed_after_password', 'true\n')
        self.assertEqual(self.rollback()[0], 13)
        self.assertEqual(len(self.root.calls()), n)
        self.assertEqual(len(self.root.installed()), 4)
        self.root.rm('armed_after_password')
        self.root.put('armed', 'false\n')
        self.assertEqual(self.rollback()[0], 0)
        self.assertEqual(self.root.installed(), [])

    def test_no_overwrite(self):
        self.assertEqual(self.stage()[0], 0)
        code, out = self.stage()                                          # the same stamp again
        self.assertEqual(code, 4, out)
        self.assertIn('stage_folder_exists', out)
        self.assertEqual(self.install()[0], 0)
        code, out = self.stage(self.g2)                                   # installed: a new stage is refused
        self.assertEqual(code, 4, out)
        self.assertIn('already_there', out)
        root_install = os.path.join(self.root.stage_dir(self.g1), 'bbm_root_install.sh')
        code, out = self.root.run(root_install, self.g1['stamp'], self.g1['want'])
        self.assertEqual(code, 3, out)                                    # the same version: "already", nothing done
        self.assertIn('BBM_ALREADY', out)
        victim = os.path.join(self.root.r, 'opt/bb_mission/bb_mission/guards.py')
        with open(victim, 'a') as f:
            f.write('# changed on the drone\n')
        changed = sha(victim)
        self.assertEqual(self.state()[0], 'installed_other_or_partial')
        n = len(self.root.calls())
        code, out = self.root.run(root_install, self.g1['stamp'], self.g1['want'])
        self.assertEqual(code, 4, out)
        self.assertIn('already_there', out)
        self.assertEqual(sha(victim), changed)                            # not overwritten
        self.assertEqual(len(self.root.calls()), n)
        os.makedirs(os.path.join(self.root.r, 'var/backups/bb_mission_rollback_20261123_120000'))
        code, out = self.rollback()
        self.assertEqual(code, 4, out)                                    # the backup folder exists: refuse
        self.assertEqual(len(self.root.installed()), 4)

    def test_damaged_stage_or_wrong_approval_installs_nothing(self):
        self.assertEqual(self.stage()[0], 0)
        s = self.root.stage_dir(self.g1)
        code, out = self.root.run(os.path.join(s, 'bbm_install.sh'), self.g1['stamp'], '0' * 64)
        self.assertEqual(code, 4, out)
        self.assertIn('manifest_is_not_the_approved_one', out)
        code, out = self.root.run(os.path.join(s, 'bbm_root_install.sh'), self.g1['stamp'], '0' * 64)
        self.assertEqual(code, 4, out)
        with open(os.path.join(s, 'opt/bb_mission/bb_mission/guards.py'), 'a') as f:
            f.write('LIMITS = {}\n')
        for script in ('bbm_install.sh', 'bbm_root_install.sh'):
            code, out = self.root.run(os.path.join(s, script), self.g1['stamp'], self.g1['want'])
            self.assertEqual(code, 4, out)
            self.assertIn('stage_files_damaged', out)
        code, out = self.root.run(os.path.join(s, 'bbm_root_install.sh'), 'not-a-stamp', self.g1['want'])
        self.assertEqual(code, 4, out)
        self.assertEqual(self.root.installed(), [])
        self.assertEqual(self.root.calls(), [])

    def test_stage_refuses_when_the_stack_modules_do_not_import(self):
        self.root.put('imports', 'ModuleNotFoundError: No module named aruco_pose\n')
        code, out = self.stage()
        self.assertEqual(code, 4, out)
        self.assertIn('stack_modules_do_not_import', out)
        self.assertFalse(os.path.exists(self.root.stage_dir(self.g1)))

    # ---------------------------------------------------------------- failures after the first change
    def undone(self, out):
        self.assertIn('BBM_UNDO', out)
        self.assertIn('BBM_STOP undone', out)
        self.assertEqual(self.root.installed(), [])
        undone = os.path.join(self.root.r, 'var/backups', 'bb_mission_install_' + self.g1['stamp'], 'undone')
        self.assertEqual(len(tree(undone)), 22)                           # 18 (0.3.0: + flights.py) + INSTALLED.txt + 3 units: moved, not deleted
        self.assertIn('disable --now bb-mission.service bb-mission-student.socket', self.root.calls())
        self.assertEqual(self.state()[0], 'not_installed')

    def test_a_server_that_does_not_start_is_undone(self):
        self.assertEqual(self.stage()[0], 0)
        self.root.put('fail_systemctl', 'start bb-mission.service')
        code, out = self.install()
        self.assertEqual(code, 5, out)
        self.undone(out)

    def test_a_server_that_does_not_answer_is_undone(self):
        self.assertEqual(self.stage()[0], 0)
        self.root.put('http_down', '')
        code, out = self.install()
        self.assertEqual(code, 5, out)
        self.assertIn('does not answer on port 8766', out)
        self.undone(out)

    def test_a_sandbox_that_fails_its_check_is_reported_not_hidden(self):
        self.assertEqual(self.stage()[0], 0)
        self.root.put('sandbox_bad', '')
        # an OK line of an EARLIER start (the data folder survives a rollback) must not count
        os.makedirs(os.path.join(self.root.r, 'var/lib/bb_mission/journal'))
        self.root.put('var/lib/bb_mission/journal/server_20261122.log',
                      '2026-11-22 10:00:00 mission server 0.2.0 on 0.0.0.0:8766 (REAL)\n2026-11-22 10:00:02 student sandbox: OK (another user, no network)\n')
        code, out = self.install()
        self.assertEqual(code, 7, out)
        self.assertIn('BBM_INSTALL_DONE_SANDBOX_NOT_OK', out)
        self.assertNotIn('BBM_INSTALL_DONE ' + self.g1['stamp'], out)
        self.assertEqual(len(self.root.installed()), 4)                   # left in place for the diagnosis; 62 removes it
        self.assertEqual(self.rollback()[0], 0)

    def test_the_check_shows_the_newest_log_by_its_time_not_by_its_name(self):
        # review 23.11, m6: "rollback_*" sorts after "install_*" by name; the stamp decides
        self.assertEqual(self.stage()[0], 0)
        self.assertEqual(self.install()[0], 0)
        self.assertEqual(self.rollback('20200101_000000')[0], 0)          # an older stamp than the install's
        _state, out = self.state()
        self.assertIn('BBM_LASTLOG bb_mission_install_' + self.g1['stamp'], out)
        self.assertNotIn('BBM_LASTLOG bb_mission_rollback_', out)

    def test_rollback_of_a_half_done_install(self):
        self.assertEqual(self.stage()[0], 0)
        self.assertEqual(self.install()[0], 0)
        self.root.rm('etc/systemd/system/bb-mission.service')
        self.root.rm('opt/bb_mission/bb_mission/broker.py')
        self.assertEqual(self.state()[0], 'installed_other_or_partial')
        code, out = self.rollback()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.root.installed(), [])


class Launchers(unittest.TestCase):
    """The .cmd files: the first line says what they do, and a wrong PC stops them."""

    def test_first_lines_and_guards(self):
        want = {'60_sverka_bb_mission.cmd': 'ТОЛЬКО ЧТЕНИЕ (READ ONLY)', '61_ustanovka_bb_mission.cmd': 'МЕНЯЕТ ДРОН (CHANGES DRONE)',
                '62_otkat_bb_mission.cmd': 'МЕНЯЕТ ДРОН (CHANGES DRONE)'}
        for name, word in want.items():
            with open(os.path.join(PKG, name), 'rb') as f:
                raw = f.read()
            self.assertNotIn(b'\xef\xbb\xbf', raw[:3])
            self.assertEqual(raw.count(b'\n'), raw.count(b'\r\n'), name)      # CRLF only
            lines = raw.decode('utf-8').split('\r\n')
            self.assertEqual(lines[:2], ['@echo off', 'chcp 65001 >nul'])
            self.assertTrue(lines[2].startswith('echo ' + word), lines[2][:60])
            self.assertIn('bumblebee-e6b1', lines[2])
            text = '\n'.join(lines)
            self.assertIn('if /i not "%COMPUTERNAME%"=="DESKTOP-PC"', text)
            if name != '60_sverka_bb_mission.cmd':
                for word2 in ('ЧТО:', 'ЗАЧЕМ:', 'КАК ВЕРНУТЬ', 'STOIT'):
                    self.assertIn(word2, text, name)
        with open(os.path.join(PKG, '61_ustanovka_bb_mission.cmd'), encoding='utf-8') as f:
            self.assertIn('gates\\BB_MISSION_APPROVED.txt', f.read())
        for name in ('run_bb_mission.ps1', 'lib/bb_common_e6b1.ps1'):
            with open(os.path.join(PKG, name), 'rb') as f:
                self.assertEqual(f.read(3), b'\xef\xbb\xbf', name)             # PowerShell 5.1 needs the BOM for Cyrillic
        with open(os.path.join(PKG, 'lib/bb_common_e6b1.ps1'), encoding='utf-8-sig') as f:
            lib = f.read()
        self.assertIn("'192.0.2.26'", lib)                                  # named only to be avoided
        self.assertIn("'192.0.2.72'", lib)                                  # 2503: named only to be avoided
        with open(os.path.join(PKG, 'run_bb_mission.ps1'), encoding='utf-8-sig') as f:
            ps = f.read()
        self.assertNotIn('192.0.2.26', ps)
        self.assertNotIn('192.0.2.72', ps)
        self.assertNotIn('StrictHostKeyChecking', ps)                          # an unknown host key stops the launcher


if __name__ == '__main__':
    unittest.main()
