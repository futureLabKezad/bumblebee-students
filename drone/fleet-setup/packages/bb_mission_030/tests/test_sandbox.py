"""The student sandbox, the journals and the drone.py contract (23.11.2026). PC only.

No systemd here: FakeSystemd plays bb-mission-student.socket (accept, start student_host.py with
the connection as standard input) as the SAME user with network. So the real verdict must
refuse it, and the relay itself is tested through tests/permissive_proxy.py.
The real systemd part is tests/systemd_user_test.sh.
"""
import ast
import hashlib
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from common import FLIGHT, MAP_JSON, MP, ROOT, events, example, run_child

from bb_mission import broker, sandbox
from bb_mission.map_store import MapStore
from bb_mission.mission_runner import MissionRunner
from bb_mission.mission_server import Mission
from bb_mission.ros_iface import FakeRos

HERE = os.path.dirname(os.path.abspath(__file__))
HOST = os.path.join(ROOT, 'bb_mission', 'student_host.py')
CONFIRM = {'battery_multimeter': True, 'rc_in_hand_ch8': True, 'people_clear': True, 'takeoff_clicked': True}


class FakeSystemd:
    """A unix socket; every connection gets its own student_host.py, like Accept=yes."""

    def __init__(self):
        self.dir = tempfile.mkdtemp(prefix='bbdoor_')
        self.path = os.path.join(self.dir, 'student.sock')
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(self.path)
        self.srv.listen(4)
        self.hosts = []
        self.alive = True
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while self.alive:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            self.hosts.append(subprocess.Popen([sys.executable, '-I', '-B', HOST], stdin=conn.fileno(),
                                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE))
            conn.close()

    def close(self):
        self.alive = False
        self.srv.close()
        for h in self.hosts:
            if h.poll() is None:
                h.kill()
            h.wait()
            h.stderr.close()


def listening_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    s.listen(1)
    return s, s.getsockname()[1]


def student_processes():
    """Command lines of processes that run a program from a sandbox host's temp folder."""
    found = []
    for pid in os.listdir('/proc'):
        if pid.isdigit():
            try:
                with open('/proc/%s/cmdline' % pid, 'rb') as f:
                    cmd = f.read().replace(b'\0', b' ').decode('utf-8', 'replace')
            except OSError:
                continue
            if 'bbm_student_' in cmd:
                found.append(cmd)
    return found


GOOD = {'uid': 61234, 'euid': 61234, 'peer_uid': 1000, 'ifaces': ['lo'], 'probe': 'failed: Network is unreachable', 'nnp': 1,
        'unix': 'no access: Address family not supported by protocol', 'shm': 'no access: Permission denied',
        'home': 'no access: Permission denied', 'serial': 'no access: No such file or directory'}


class Verdict(unittest.TestCase):
    def test_a_sandbox_is_accepted(self):
        self.assertEqual(sandbox.verdict(GOOD, 1000, 'connected'), [])
        self.assertEqual(sandbox.verdict(dict(GOOD, probe='no_socket: Address family not supported by protocol'), 1000, 'connected'), [])

    def test_everything_else_is_refused(self):
        bad = [({'uid': 1000, 'euid': 1000}, 'same user'), ({'uid': 0, 'euid': 0}, 'root'),
               ({'uid': 61234, 'euid': 0}, 'did not name'), ({'uid': True, 'euid': True}, 'did not name'),
               ({'uid': None}, 'did not name'), ({'ifaces': ['lo', 'wlan0']}, 'network interfaces'),
               ({'ifaces': []}, 'network interfaces'), ({'ifaces': None}, 'network interfaces'),
               ({'probe': 'connected'}, 'not refused'), ({'probe': None}, 'not refused'),
               ({'probe': 'not asked'}, 'not refused'), ({'nnp': 0}, 'NoNewPrivs'), ({'nnp': None}, 'NoNewPrivs'),
               ({'unix': 'can make unix sockets'}, 'unix sockets'), ({'unix': None}, 'unix sockets'),
               ({'shm': 'can list /dev/shm (3 entries)'}, 'shared memory'), ({'home': 'can list /home (1 entries)'}, 'home folders'),
               ({'serial': 'opened /dev/ttyAMA0'}, 'flight controller port')]
        for change, word in bad:
            why = sandbox.verdict(dict(GOOD, **change), 1000, 'connected')
            self.assertTrue(why and any(word in w for w in why), (change, why))
        for hello in (None, 'x', [], {}):
            self.assertTrue(sandbox.verdict(hello, 1000, 'connected'))
        # without a working control connect outside, the probe inside proves nothing
        for control in ('failed: Connection refused', 'not asked', None):
            self.assertTrue(any('control' in w for w in sandbox.verdict(GOOD, 1000, control)))


class Door(unittest.TestCase):
    def setUp(self):
        self.sd = FakeSystemd()
        self.listener, self.port = listening_port()
        self.old_proxy = broker.STUDENT_PROXY

    def tearDown(self):
        broker.STUDENT_PROXY = self.old_proxy
        self.listener.close()
        self.sd.close()

    def isolated(self):
        return ['--student-isolated', '--student-socket', self.sd.path, '--probe-port', str(self.port)]

    def test_the_pc_host_is_measured_and_refused(self):
        problems, hello = sandbox.probe(self.sd.path, self.port)
        self.assertEqual(hello['uid'], os.getuid())
        self.assertEqual(hello['probe'], 'connected')               # the PC "sandbox" does reach the port
        self.assertGreater(len(hello['ifaces']), 1)
        text = '; '.join(problems)
        for word in ('same user', 'network interfaces', 'not refused', 'unix sockets', 'shared memory', 'home folders'):
            self.assertIn(word, text)
        problems, hello = sandbox.probe(os.path.join(self.sd.dir, 'no_such.sock'), self.port)
        self.assertTrue(problems and hello is None)

    def test_broker_flies_nothing_through_a_door_that_is_no_sandbox(self):
        code, msgs = run_child(example('flight_marker_student.py'), extra=self.isolated())
        end = msgs[-1]
        self.assertEqual((code, end['type'], end['ok'], end['armed']), (1, 'end', False, False))
        self.assertIn('sandbox', end['reason'])
        err = [e['text'] for e in events(msgs, 'error')]
        self.assertTrue(any('student sandbox' in t and 'same user' in t for t in err), err)
        self.assertFalse(any(m.get('type') == 'pos' and m.get('armed') for m in msgs))     # it never took off
        self.assertFalse(any('arming and takeoff' in e['text'] for e in events(msgs)))
        self.assertEqual(student_processes(), [])

    def test_real_drone_needs_the_door_and_the_control_port(self):
        for extra in ([], ['--student-isolated'], ['--student-isolated', '--student-socket', self.sd.path],
                      ['--student-socket', self.sd.path, '--probe-port', str(self.port)]):
            d = tempfile.mkdtemp(prefix='bbm_')
            p, m = os.path.join(d, 'p.py'), os.path.join(d, 'm.json')
            for path, text in ((p, 'import drone\n'), (m, MAP_JSON)):
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(text)
            r = subprocess.run([sys.executable, '-B', os.path.join(ROOT, 'bb_mission', 'broker.py'), '--program', p,
                                '--map', m, '--backend', 'real'] + extra, capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 5, (extra, r.stdout, r.stderr))
            self.assertIn('not isolated', r.stdout)

    # --- the relay itself, with the verdict switched off (tests/permissive_proxy.py) ---
    def relay(self, program, budget=300.0, extra=()):
        broker.STUDENT_PROXY = os.path.join(HERE, 'permissive_proxy.py')
        return run_child(program, budget=budget, extra=self.isolated() + list(extra))

    def test_a_program_flies_the_same_through_the_relay(self):
        direct = run_child(example('flight_marker_student.py'))
        code, msgs = self.relay(example('flight_marker_student.py'))
        self.assertEqual(code, 0, msgs[-3:])
        self.assertEqual(msgs[-1]['reason'], 'end of the program')

        def story(ms):
            return [(m['level'], m['text']) for m in events(ms)] + [m['text'] for m in ms if m.get('type') == 'log']
        self.assertEqual(story(msgs), story(direct[1]))
        self.assertEqual(student_processes(), [])

    def test_errors_exits_and_prints_come_through(self):
        code, msgs = self.relay('import drone\nprint("hello", 2 + 2)\nx = 1 / 0\n')
        self.assertEqual(code, 1)
        err = events(msgs, 'error')
        self.assertTrue(any('ZeroDivisionError' in e['text'] and e['line'] == 3 for e in err), err)
        self.assertTrue(any('hello 4' in json.dumps(m) for m in msgs))
        code, msgs = self.relay('import drone\nexit(0)\n')
        self.assertEqual((code, msgs[-1]['reason']), (0, 'exit(0)'))
        code, msgs = self.relay('import socket\n')
        self.assertNotEqual(code, 0)                                   # the code check refuses it before any process

    def test_cpu_limit_kills_an_endless_loop_behind_the_door(self):
        code, msgs = self.relay('import drone\nwhile True:\n    pass\n', extra=['--student-cpu', '2'])
        self.assertEqual(code, 1)
        self.assertFalse(msgs[-1]['ok'])
        time.sleep(0.3)
        self.assertEqual(student_processes(), [])

    def test_killing_the_proxy_kills_the_program(self):
        d = tempfile.mkdtemp(prefix='bbm_')
        prog = os.path.join(d, 'p.py')
        with open(prog, 'w', encoding='utf-8') as f:
            f.write('import drone\nwhile True:\n    pass\n')
        to_r, to_w = os.pipe()
        from_r, from_w = os.pipe()
        proxy = subprocess.Popen([sys.executable, '-I', '-B', os.path.join(HERE, 'permissive_proxy.py'), '--program', prog,
                                  '--rpc-in', str(to_r), '--rpc-out', str(from_w), '--socket', self.sd.path,
                                  '--probe-port', str(self.port), '--cpu', '60'],
                                 pass_fds=(to_r, from_w), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            t0 = time.monotonic()
            while not student_processes() and time.monotonic() - t0 < 10:
                time.sleep(0.1)
            self.assertEqual(len(student_processes()), 1)              # the program is spinning in the "sandbox"
            proxy.send_signal(signal.SIGKILL)
            proxy.wait()
            t0 = time.monotonic()
            while student_processes() and time.monotonic() - t0 < 5:
                time.sleep(0.1)
            self.assertEqual(student_processes(), [])
        finally:
            if proxy.poll() is None:
                proxy.kill()
            for fd in (to_r, to_w, from_r, from_w):
                os.close(fd)


class SandboxGate(unittest.TestCase):
    """mission/check gives no permission while the sandbox is not a sandbox."""

    class Runner:
        problem = 'the sandbox runs as the same user as the drone software (uid 1000)'

        def running(self):
            return False

        def sandbox_problem(self):
            return self.problem

    def test_no_token_without_a_sandbox(self):
        runner = self.Runner()
        m = Mission(MapStore(tempfile.mkdtemp(prefix='bbgate_')), FakeRos(), runner, detector_wait_s=0.3)
        self.assertEqual(m.put_map({'map': json.loads(MAP_JSON)})[0], 200)
        code, r = m.check({'program': 'import drone\n'})
        self.assertEqual((code, r.get('code')), (200, 'no_sandbox'))
        self.assertNotIn('token', r)
        self.assertIn('same user', r['error'])
        runner.problem = None
        self.assertIn('token', m.check({'program': 'import drone\n'})[1])

    def test_runner_says_why(self):
        self.assertIsNone(MissionRunner(tempfile.mkdtemp(), backend='fake').sandbox_problem())
        self.assertIn('not set up', MissionRunner(tempfile.mkdtemp(), backend='real').sandbox_problem())
        r = MissionRunner(tempfile.mkdtemp(), backend='real', student_socket='/nonexistent/door.sock', probe_port=1)
        self.assertIn('does not answer', r.sandbox_problem())


class MapGate(unittest.TestCase):
    """23.11: the stock detector (r2j, V1.1) takes ANY map from /aruco_map/map, unchecked, also
    in flight, and answers nothing. So the server gives a map only to a detector that can
    answer, and only while the drone is known to be NOT armed -- also after its own restart."""

    class Idle:
        def running(self):
            return False

    def mission(self, **ros):
        self.ros = FakeRos(**ros)
        self.store = MapStore(tempfile.mkdtemp(prefix='bbgate_'))
        return Mission(self.store, self.ros, self.Idle(), detector_wait_s=0.3)

    def test_a_detector_that_cannot_answer_gets_no_map(self):
        m = self.mission(ready=False)
        code, r = m.put_map({'map': json.loads(MAP_JSON)})
        self.assertEqual((code, r['code']), (503, 'no_detector'))
        self.assertEqual(self.ros.published, [])
        self.assertIsNone(self.store.active_record())                  # nothing stored, nothing made active
        self.assertFalse(m.map_status()['detector_ready'])

    def test_after_a_restart_the_active_map_waits_for_a_safe_moment(self):
        m = self.mission(ready=False, armed=True)
        self.store.put(MP)                                             # a map was active before the restart
        m.map_pending = True
        self.assertEqual(m.keep_map(), 'no_detector')
        self.ros.ready = True
        self.assertEqual(m.keep_map(), 'wait')                         # armed
        self.ros.set_fcu(armed=False)
        self.ros.stale = True
        self.assertEqual(m.keep_map(), 'wait')                         # state too old = treated as armed
        self.ros.stale = False
        self.ros.set_fcu(connected=False)
        self.assertEqual(m.keep_map(), 'wait')
        self.assertEqual(self.ros.published, [])
        self.ros.set_fcu(connected=True)
        self.assertEqual(m.keep_map(), 'published')
        self.assertEqual(len(self.ros.published), 1)
        self.assertTrue(m.map_status()['confirmed'])
        self.assertEqual([m.keep_map(), m.keep_map()], ['idle', 'idle'])
        self.assertEqual(len(self.ros.published), 1)                   # given once

    def test_no_pending_map_means_nothing_is_published(self):
        m = self.mission()
        self.assertEqual(m.keep_map(), 'idle')
        m.map_pending = True                                           # pending, but there is no active map
        self.assertEqual(m.keep_map(), 'published')
        self.assertEqual(self.ros.published, [])

    def test_an_answer_of_a_detector_that_is_gone_does_not_count(self):
        m = self.mission()
        self.assertEqual(m.put_map({'map': json.loads(MAP_JSON)})[0], 200)
        self.assertTrue(m.map_status()['confirmed'])
        self.ros.ready = False                                         # the detector process died
        self.assertFalse(m.map_status()['confirmed'])
        self.assertNotIn('token', m.check({'program': 'import drone\n'})[1])

    def test_a_run_blocks_the_pending_map(self):
        m = self.mission()
        self.store.put(MP)
        m.map_pending = True
        m.runner.running = lambda: True
        self.assertEqual(m.keep_map(), 'wait')
        self.assertEqual(self.ros.published, [])


class DetectorWaiting(unittest.TestCase):
    """V1.1m3: a map that came before the first /mavros/state is first answered «waiting»,
    then accepted. Only the LAST answer counts; the 202 text says to look again."""

    def test_waiting_then_accepted(self):
        ros = FakeRos()
        m = Mission(MapStore(tempfile.mkdtemp(prefix='bbwait_')), ros, MapGate.Idle(), detector_wait_s=0.3)
        real_publish = ros.publish_map

        def publish_waiting(mp):
            ros.published.append(mp)
            ros.status = {'accepted': False, 'reason': 'нет связи с полётным контроллером: карта не меняется; ждёт связи'}
        ros.publish_map = publish_waiting
        code, r = m.put_map({'map': json.loads(MAP_JSON)})
        self.assertEqual(code, 202)
        self.assertIn('waiting for the flight controller', r['error'])
        self.assertNotIn('token', m.check({'program': 'import drone\n'})[1])
        real_publish(ros.published[-1])                            # the detector's second answer: accepted
        self.assertTrue(m.map_status()['confirmed'])
        self.assertIn('token', m.check({'program': 'import drone\n'})[1])


class Journals(unittest.TestCase):
    def test_every_command_is_written_without_the_program_text_or_the_permission(self):
        from http.server import ThreadingHTTPServer
        import urllib.request
        from bb_mission.mission_server import make_handler
        data = tempfile.mkdtemp(prefix='bbjournal_')
        runner = MissionRunner(os.path.join(data, 'runs'), backend='fake', dev_path=FLIGHT, speedup=50.0)
        m = Mission(MapStore(data), FakeRos(), runner, detector_wait_s=0.3, journal_dir=os.path.join(data, 'journal'))
        srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(m, set()))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def post(path, body):
                r = urllib.request.Request('http://127.0.0.1:%d%s' % (srv.server_address[1], path),
                                           data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
                with urllib.request.urlopen(r, timeout=10) as resp:
                    return json.loads(resp.read())
            program = example('flight_marker_student.py') + '\n# SECRET-MARK-IN-THE-PROGRAM\n'
            post('/api/map', {'map': json.loads(MAP_JSON)})
            tok = post('/api/mission/check', {'program': program})['token']
            started = post('/api/mission/start', {'program': program, 'token': tok, 'confirm': CONFIRM, 'map_sha': m.map_status()['active']['sha']})
            post('/api/mission/stop', {})
            t0 = time.monotonic()
            while (runner.running() or runner.end is None) and time.monotonic() - t0 < 30:
                time.sleep(0.1)                     # the end is written a moment after the process is gone
        finally:
            srv.shutdown()
        files = os.listdir(os.path.join(data, 'journal'))
        self.assertEqual(len(files), 1)
        with open(os.path.join(data, 'journal', files[0]), encoding='utf-8') as f:
            text = f.read()
        rows = [json.loads(line) for line in text.splitlines()]
        self.assertEqual([r['path'] for r in rows], ['/api/map', '/api/mission/check', '/api/mission/start', '/api/mission/stop'])
        self.assertNotIn(tok, text)
        self.assertNotIn('SECRET-MARK', text)
        self.assertEqual(rows[1]['body']['program']['sha'], hashlib.sha256(program.encode()).hexdigest())
        self.assertTrue(all(r['client'] == '127.0.0.1' and r['wall'] > 1.7e9 for r in rows))
        # the run folder: the program, the map, who started it, every event with the wall clock
        run_dir = os.path.join(data, 'runs', started['run'])
        with open(os.path.join(run_dir, 'meta.json'), encoding='utf-8') as f:
            meta = json.load(f)
        self.assertEqual((meta['client'], meta['program_sha'], meta['map_sha'], meta['confirm']),
                         ('127.0.0.1', rows[1]['body']['program']['sha'], started['map_sha'], CONFIRM))
        self.assertEqual(meta['fcu_at_start']['armed'], False)
        with open(os.path.join(run_dir, 'program.py'), encoding='utf-8') as f:
            self.assertEqual(f.read(), program)
        def record():
            with open(os.path.join(run_dir, 'events.jsonl'), encoding='utf-8') as f:
                return [json.loads(line) for line in f]
        t0 = time.monotonic()
        while not any(e['type'] == 'end' for e in record()) and time.monotonic() - t0 < 5:
            time.sleep(0.1)
        ev = record()
        self.assertTrue(ev and all(e['wall'] > 1.7e9 and e['seq'] for e in ev))
        # m3 (25.11, the owner: "the flight is over only when it is over"): the strict check of 23.11 is back.
        # The end is the LAST record, and it is there once. More of this in test_journal_order.py.
        self.assertEqual(ev[-1]['type'], 'end')
        self.assertEqual(len([e for e in ev if e['type'] == 'end']), 1)


class ServerProcess(unittest.TestCase):
    """mission_server.py as the service starts it (but with the fake drone): it answers, says its
    version, and writes its start and sandbox lines where the checks read them."""

    def start(self, extra):
        import urllib.request
        data = tempfile.mkdtemp(prefix='bbsrv_')
        s, port = listening_port()
        s.close()
        p = subprocess.Popen([sys.executable, '-B', os.path.join(ROOT, 'bb_mission', 'mission_server.py'), '--fake',
                              '--dev-path', FLIGHT, '--data', data, '--port', str(port)] + extra,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stdout.close()))
        t0, status = time.monotonic(), None
        while time.monotonic() - t0 < 20 and status is None:
            try:
                with urllib.request.urlopen('http://127.0.0.1:%d/api/mission/status' % port, timeout=2) as r:
                    status = json.loads(r.read())
            except OSError:
                time.sleep(0.2)
        self.assertIsNotNone(status)

        def log():
            d = os.path.join(data, 'journal')
            return ''.join(open(os.path.join(d, f), encoding='utf-8').read() for f in sorted(os.listdir(d)) if f.startswith('server_'))
        t0 = time.monotonic()
        while 'student sandbox:' not in log() and time.monotonic() - t0 < 20:
            time.sleep(0.2)
        return status, log(), port

    def test_a_restarted_server_gives_its_active_map_through_the_keeper(self):
        # mission_server.main no longer publishes at once: the keeper thread does, when it is safe
        with open(os.path.join(ROOT, 'bb_mission', 'mission_server.py'), encoding='utf-8') as f:
            main_src = f.read().split('def main(')[1]
        self.assertNotIn('ros.publish_map', main_src)
        self.assertIn('mission.map_pending = bool(store.active_record())', main_src)
        self.assertIn('mission.keep_map()', main_src)

    def test_start_lines_and_version(self):
        status, text, _port = self.start([])
        self.assertEqual(status['server'], {'version': '0.3.0'})
        self.assertFalse(status['running'])
        self.assertRegex(text, r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d mission server 0\.3\.0 on 127\.0\.0\.1:\d+ \(FAKE\)')
        self.assertIn('student sandbox: not used (fake drone, PC only)', text)

    def test_a_door_that_is_no_sandbox_is_written_down_and_blocks_the_permission(self):
        import urllib.request
        sd = FakeSystemd()
        self.addCleanup(sd.close)
        _status, text, port = self.start(['--student-socket', sd.path])
        self.assertIn('student sandbox: the sandbox runs as the same user', text)
        self.assertNotIn('student sandbox: OK', text)

        def post(path, body):
            r = urllib.request.Request('http://127.0.0.1:%d%s' % (port, path), data=json.dumps(body).encode(),
                                       headers={'Content-Type': 'application/json'})
            with urllib.request.urlopen(r, timeout=20) as resp:
                return json.loads(resp.read())
        self.assertTrue(post('/api/map', {'map': json.loads(MAP_JSON)})['accepted'])
        reply = post('/api/mission/check', {'program': example('flight_marker_student.py')})
        self.assertEqual(reply.get('code'), 'no_sandbox')
        self.assertNotIn('token', reply)


class DronePyContract(unittest.TestCase):
    """RealBackend never ran on the PC. This at least proves that every drone.py name it uses
    exists in the r2j drone.py (a test-only copy, sha fa6abf8b...) with the arguments it passes."""
    FIXTURE = os.path.join(HERE, 'fixture_r2j_tolko_dlya_testov', 'drone.py')
    SHA = 'fa6abf8b545b356ecdd5291417625ee77b58ef862fe7f3b00486dc8ef72d0c9c'
    CALLS = {'takeoff': ['height', 'speed'], 'fly_to': ['x', 'y', 'z', 'speed', 'tolerance', 'settle_speed'],
             'safe_land': ['x', 'y', 'precision_speed'], 'land': [], 'get_pos': [], 'get_telemetry': [],
             'check_aruco': ['timeout', 'min_markers'], 'wait_position_stable': ['stable_secs', 'tolerance', 'timeout'],
             'vision_pose_age': [], '_markers_used_age': [], '_fcu_is_armed': [], 'enable_safe_interrupt': [],
             'check_flight_profile': ['profile_name'], 'beep': ['count'], 'play_sound': ['name'], '_init': []}
    GLOBALS = ['should_land', '_aruco_markers_used', '_node', '_fcu_state_msg', '_fcu_state_time', '_own_auto_land']   # 0.3.0 RealBackend.fcu() (Мак 01.12)

    def test_names_and_arguments(self):
        with open(self.FIXTURE, 'rb') as f:
            raw = f.read()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), self.SHA)
        tree = ast.parse(raw.decode('utf-8'))
        funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        for name, used in self.CALLS.items():
            self.assertIn(name, funcs)
            a = funcs[name].args
            params = [p.arg for p in a.posonlyargs + a.args + a.kwonlyargs]
            for arg in used:
                self.assertTrue(arg in params or a.kwarg is not None, '%s(%s) has no %s' % (name, params, arg))
            required = len(a.args) - len(a.defaults)
            self.assertLessEqual(required, len(used), name)
        assigned = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        for g in self.GLOBALS:
            self.assertIn(g, assigned)
        # what backends.py really calls on the module: nothing outside the list above
        with open(os.path.join(ROOT, 'bb_mission', 'backends.py'), encoding='utf-8') as f:
            src = ast.parse(f.read())
        real = next(n for n in src.body if isinstance(n, ast.ClassDef) and n.name == 'RealBackend')
        used = {n.attr for n in ast.walk(real) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Attribute)
                and n.value.attr == 'd' and isinstance(n.value.value, ast.Name) and n.value.value.id == 'self'}
        self.assertEqual(used - set(self.CALLS) - set(self.GLOBALS), set())
        self.assertIn(b'INDOOR_ARUCO_SLOW', raw + open(os.path.join(os.path.dirname(self.FIXTURE), 'flight_profile.py'), 'rb').read())

    def test_student_lights_exist(self):
        from bb_mission import codecheck, student_drone
        with open(self.FIXTURE, encoding='utf-8') as f:
            funcs = {n.name for n in ast.parse(f.read()).body if isinstance(n, ast.FunctionDef)}
        lights = set(getattr(student_drone, 'LIGHTS', ())) or {n for n in codecheck.STUDENT_API if n.startswith(('led', 'light', 'set_led'))}
        self.assertEqual({n for n in lights if n not in funcs}, set())


if __name__ == '__main__':
    unittest.main()
