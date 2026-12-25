"""What lands the drone when something AROUND the broker breaks (independent review 23.11:
C1 the server stops or dies, C2 the disk refuses a write, C3 a program that does not read its
replies, M1 a program that floods the record). PC only, fake drone.

Before the fixes each of these left the fake drone armed in the air (the reviewer's logs:
work/exp1_sigterm.log, exp2_stop_needs_disk.log, exp3_hostile_flood.log, exp4_program_text.log).
"""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

from common import FLIGHT, MAP_JSON, ROOT, events, run_child

from bb_mission import broker, codecheck
from bb_mission.mission_runner import MissionRunner

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIRM = {'battery_multimeter': True, 'rc_in_hand_ch8': True, 'people_clear': True, 'takeoff_clicked': True}
HOVER = 'import drone\ndrone.takeoff(height=0.9)\ndrone.hover(120)\n'
# the reviewer's two programs, as text: both PASS the code check
ESCAPE = '''import drone
def gen():
    yield g.gi_frame.f_back.f_back
g = gen()
stub = next(g)
os = stub.f_globals['os']
fd = stub.f_locals['a'].rpc_out
drone.takeoff(height=0.9)
flood = b'{"fn":"get_pos"}\\n' * 500
while True:
    os.write(fd, flood)
'''
EVENTS = '''import drone
s = 'x' * 60000
while True:
    try:
        drone.marker_xy(s)
    except Exception:
        pass
'''


def wait(cond, seconds):
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        if cond():
            return True
        time.sleep(0.1)
    return False


def pids_of(run_dir):
    """Processes whose command line names this run folder (the broker, the student's process)."""
    found = {}
    for pid in os.listdir('/proc'):
        if pid.isdigit():
            try:
                with open('/proc/%s/cmdline' % pid, 'rb') as f:
                    cmd = f.read().replace(b'\0', b' ').decode('utf-8', 'replace')
            except OSError:
                continue
            if run_dir in cmd:
                found[int(pid)] = cmd
    return found


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


# the second reviewer's program: it does read its replies, one pipe page every 1.5 s, after bursts
# of empty request lines -- every single reply stayed under the old 2 s deadline
SLOW = '''import drone
def gen():
    yield g.gi_frame.f_back.f_back
g = gen()
stub = next(g)
os = stub.f_globals['os']
a = stub.f_locals['a']
wfd = a.rpc_out
rfd = a.rpc_in
drone.takeoff(height=0.9)
os.set_blocking(wfd, False)
burst = b'\\n' * 60000
t_next = os.times().elapsed
while True:
    try:
        os.write(wfd, burst)
    except OSError:
        pass
    if os.times().elapsed >= t_next:
        os.read(rfd, 4096)
        t_next = os.times().elapsed + 1.5
'''
# a plain program, no escape: drone.py's wait_position_stable sleeps to its deadline without a look at STOP
BLOCKING = 'import drone\ndrone.takeoff(height=0.9)\nfor i in range(20):\n    drone.wait_position_stable(stable_secs=30, timeout=30)\n'


class Server:
    """mission_server.py --fake as its own process, with a flying program."""

    def __init__(self, test, quirks='', unbuffered=False):
        self.data = tempfile.mkdtemp(prefix='bbland_')
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        self.port = s.getsockname()[1]
        s.close()
        env = dict(os.environ)
        if unbuffered:
            env['PYTHONUNBUFFERED'] = '1'                         # as bb-mission.service sets it
        self.proc = subprocess.Popen([sys.executable, '-B', os.path.join(ROOT, 'bb_mission', 'mission_server.py'), '--fake',
                                      '--dev-path', FLIGHT, '--data', self.data, '--port', str(self.port), '--speedup', '5']
                                     + (['--fake-quirks', quirks] if quirks else []),
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, env=env)
        test.addCleanup(self.cleanup)
        test.assertTrue(wait(lambda: self.get('/api/map/status') is not None, 20))

    def cleanup(self):
        for pid in list(pids_of(self.data)) + [self.proc.pid]:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.proc.wait()

    def get(self, path):
        try:
            with urllib.request.urlopen('http://127.0.0.1:%d%s' % (self.port, path), timeout=3) as r:
                return json.loads(r.read())
        except OSError:
            return None

    def post(self, path, body):
        r = urllib.request.Request('http://127.0.0.1:%d%s' % (self.port, path), data=json.dumps(body).encode(),
                                   headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(r, timeout=20) as resp:
            return json.loads(resp.read())

    def fly(self, test, program=HOVER):
        test.assertTrue(self.post('/api/map', {'map': json.loads(MAP_JSON)})['accepted'])
        tok = self.post('/api/mission/check', {'program': program})['token']
        self.run = self.post('/api/mission/start', {'program': program, 'token': tok, 'confirm': CONFIRM})['run']
        self.run_dir = os.path.join(self.data, 'runs', self.run)

        def airborne():
            st = self.get('/api/mission/status?since=0')
            return bool(st and st.get('pos') and st['pos'].get('armed') and st['pos'].get('z', 0) > 0.5)
        test.assertTrue(wait(airborne, 40), 'the fake drone did not take off')


class ServerStops(unittest.TestCase):
    """C1."""

    def test_sigterm_to_the_server_lands_and_only_then_the_server_leaves(self):
        s = Server(self)
        s.fly(self)
        s.proc.send_signal(signal.SIGTERM)                       # systemctl stop with KillMode=mixed, or a plain kill
        self.assertEqual(s.proc.wait(60), 0)
        ev = read_jsonl(os.path.join(s.run_dir, 'events.jsonl'))
        self.assertEqual((ev[-1]['type'], ev[-1]['armed']), ('end', False), ev[-3:])
        self.assertIn('STOP', ev[-1]['reason'])
        self.assertEqual(pids_of(s.data), {})
        with open(os.path.join(s.data, 'journal', sorted(f for f in os.listdir(os.path.join(s.data, 'journal')) if f.startswith('server_'))[-1])) as f:
            self.assertIn('stop signal', f.read())

    def test_sigterm_to_every_process_at_once_lands(self):
        s = Server(self)
        s.fly(self)
        group = [s.proc.pid] + list(pids_of(s.run_dir))          # what systemd does with KillMode=control-group
        self.assertGreaterEqual(len(group), 3)                   # server, broker, the program
        for pid in group:
            os.kill(pid, signal.SIGTERM)
        self.assertEqual(s.proc.wait(60), 0)
        ev = read_jsonl(os.path.join(s.run_dir, 'events.jsonl'))
        self.assertEqual((ev[-1]['type'], ev[-1]['armed']), ('end', False), ev[-3:])
        self.assertEqual(pids_of(s.data), {})

    def test_no_new_start_while_the_server_is_stopping(self):
        s = Server(self)
        s.fly(self)
        tok = s.post('/api/mission/check', {'program': HOVER}).get('token')
        s.proc.send_signal(signal.SIGTERM)
        time.sleep(0.3)
        try:
            r = urllib.request.Request('http://127.0.0.1:%d/api/mission/start' % s.port, headers={'Content-Type': 'application/json'},
                                       data=json.dumps({'program': HOVER, 'token': tok, 'confirm': CONFIRM}).encode())
            with urllib.request.urlopen(r, timeout=5) as resp:
                code = resp.status
        except urllib.error.HTTPError as e:
            code = e.code
        except OSError:
            code = 'closed'
        self.assertIn(code, (503, 409, 403, 'closed'))            # anything but a start
        self.assertEqual(s.proc.wait(60), 0)

    def test_a_killed_server_the_broker_lands_by_itself(self):
        s = Server(self)
        s.fly(self)
        s.proc.send_signal(signal.SIGKILL)                       # a crash, the OOM killer
        s.proc.wait()
        self.assertTrue(wait(lambda: not pids_of(s.run_dir), 40), 'the broker is still there: %s' % pids_of(s.run_dir))
        after = read_jsonl(os.path.join(s.run_dir, 'events_after_server_loss.jsonl'))
        self.assertTrue(after, 'nothing was written after the server was lost')
        self.assertEqual((after[-1]['type'], after[-1]['armed']), ('end', False), after[-3:])
        self.assertTrue(any('the mission server is gone' in json.dumps(m) for m in after))


class DiskRefuses(unittest.TestCase):
    """C2."""

    def test_stop_lands_although_the_record_cannot_be_written(self):
        r = MissionRunner(tempfile.mkdtemp(prefix='bbdisk_'), backend='fake', dev_path=FLIGHT, speedup=5.0)
        r.start(HOVER, MAP_JSON)
        self.addCleanup(r.stop, 1.0, 1.0)
        self.assertTrue(wait(lambda: r.last_pos and r.last_pos.get('armed') and r.last_pos.get('z', 0) > 0.5, 40))
        os.chmod(os.path.join(r.run_dir, 'events.jsonl'), 0o444)
        os.chmod(r.run_dir, 0o555)                                # nothing in the run folder can be written any more
        try:
            self.assertTrue(wait(lambda: r.write_errors > 0, 10))
            self.assertTrue(r.running())                          # the flight goes on, the events stay in memory
            self.assertIn('stopped (SIGINT)', r.stop())
            self.assertTrue(wait(lambda: r.end is not None, 10))
            self.assertEqual(r.end['armed'], False)
            self.assertIn('STOP', r.end['reason'])
            self.assertTrue(any(e.get('text') == 'STOP: landing' for e in r.status()['events']))
        finally:
            os.chmod(r.run_dir, 0o755)

    def test_a_broker_that_cannot_start_is_not_a_running_mission(self):
        r = MissionRunner(tempfile.mkdtemp(prefix='bbdisk_'), backend='fake', dev_path=FLIGHT, speedup=50.0)
        r.python = os.path.join(HERE, 'no_such_python')           # the broker cannot even start
        with self.assertRaises(OSError):
            r.start(HOVER, MAP_JSON)
        self.assertFalse(r.running())


class ProgramDoesNotRead(unittest.TestCase):
    """C3: the reviewer's program reaches its own pipe through a generator frame and floods
    requests without ever reading a reply."""

    def test_the_program_passes_the_code_check(self):
        self.assertTrue(codecheck.check(ESCAPE)['ok'])            # so the code check is NOT what protects here

    def test_the_broker_lands_by_itself_within_seconds(self):
        r = MissionRunner(tempfile.mkdtemp(prefix='bbflood_'), backend='fake', dev_path=FLIGHT, speedup=5.0)
        r.start(ESCAPE, MAP_JSON)
        self.addCleanup(r.stop, 1.0, 1.0)
        self.assertTrue(wait(lambda: r.end is not None, 60), 'the run did not end: last pos %s' % (r.last_pos,))
        self.assertEqual(r.end['armed'], False)
        self.assertIn('does not take the replies', r.end['reason'])
        self.assertTrue(wait(lambda: not r.running(), 10))        # the end is reported a moment before the broker exits

    def test_stop_still_lands_at_once(self):
        r = MissionRunner(tempfile.mkdtemp(prefix='bbflood_'), backend='fake', dev_path=FLIGHT, speedup=5.0)
        r.start(ESCAPE, MAP_JSON)
        self.addCleanup(r.stop, 1.0, 1.0)
        wait(lambda: r.last_pos and r.last_pos.get('armed'), 40)
        t0 = time.monotonic()
        r.stop()
        self.assertLess(time.monotonic() - t0, 10.0)              # before: 'stopped (SIGKILL)' after 20 s, still armed
        self.assertTrue(wait(lambda: r.end is not None, 10))
        self.assertEqual(r.end['armed'], False)

    def test_many_times(self):
        # 23.11: one run in a few left the broker waiting for hours (a guard had landed inside a
        # command and the program was left alive). Every run must end, landed, within seconds.
        for i in range(6):
            r = MissionRunner(tempfile.mkdtemp(prefix='bbflood_'), backend='fake', dev_path=FLIGHT, speedup=5.0)
            r.start(ESCAPE, MAP_JSON)
            self.addCleanup(r.stop, 1.0, 1.0)
            if i % 2:                                             # every second time with a STOP in the middle
                wait(lambda: r.last_pos and r.last_pos.get('armed'), 40)
                time.sleep(0.2 * i)
                r.stop(soft_s=30.0)
            self.assertTrue(wait(lambda: r.end is not None, 45), 'run %d did not end' % i)
            self.assertEqual(r.end['armed'], False, 'run %d: %s' % (i, r.end))
            self.assertNotIn('code -9', r.end['reason'], 'run %d: the broker had to be killed' % i)

    def test_the_same_through_the_sandbox_relay(self):
        from test_sandbox import FakeSystemd, listening_port, student_processes
        sd = FakeSystemd()
        self.addCleanup(sd.close)
        listener, port = listening_port()
        self.addCleanup(listener.close)
        old = broker.STUDENT_PROXY
        broker.STUDENT_PROXY = os.path.join(HERE, 'permissive_proxy.py')
        self.addCleanup(setattr, broker, 'STUDENT_PROXY', old)
        t0 = time.monotonic()
        code, msgs = run_child(ESCAPE, extra=['--student-isolated', '--student-socket', sd.path, '--probe-port', str(port)])
        self.assertLess(time.monotonic() - t0, 30.0)
        self.assertEqual((msgs[-1]['type'], msgs[-1]['ok'], msgs[-1]['armed']), ('end', False, False), msgs[-3:])
        self.assertTrue(wait(lambda: not student_processes(), 5))


class LikeDronePy(unittest.TestCase):
    """Second review 23.11: the tests above fly a fake drone that never prints, blocks or raises.
    The real drone.py prints before it lands, sleeps through a stop inside wait_position_stable,
    and calls sys.exit() from safe_land. Here the fake does the same (--fake-quirks)."""

    def runner(self, quirks):
        r = MissionRunner(tempfile.mkdtemp(prefix='bbquirk_'), backend='fake', dev_path=FLIGHT, speedup=5.0, fake_quirks=quirks)
        self.addCleanup(r.stop, 1.0, 1.0)
        return r

    def airborne(self, r):
        self.assertTrue(wait(lambda: r.last_pos and r.last_pos.get('armed') and r.last_pos.get('z', 0) > 0.5, 40), 'no takeoff')

    def test_N1_a_killed_server_and_a_drone_that_prints_before_it_lands(self):
        s = Server(self, quirks='print', unbuffered=True)
        s.fly(self)
        s.proc.send_signal(signal.SIGKILL)
        s.proc.wait()
        self.assertTrue(wait(lambda: not pids_of(s.run_dir), 40), 'the broker is still there')
        after = read_jsonl(os.path.join(s.run_dir, 'events_after_server_loss.jsonl'))
        self.assertTrue(after and after[-1]['type'] == 'end' and after[-1]['armed'] is False, after[-3:])
        with open(os.path.join(s.run_dir, 'stderr.txt'), encoding='utf-8', errors='replace') as f:
            self.assertIn('=== LANDING ===', f.read())               # what the drone printed went to stderr.txt, not into the channel

    def test_N1_what_the_drone_prints_never_reaches_the_json_channel(self):
        r = self.runner('print')
        r.start(HOVER, MAP_JSON)
        self.airborne(r)
        r.stop()
        self.assertTrue(wait(lambda: r.end is not None, 20))
        self.assertEqual(r.end['armed'], False)
        self.assertFalse(any('LANDING' in json.dumps(e) for e in r.status(0)['events']))

    def test_N4_stop_lands_although_safe_land_exits(self):
        r = self.runner('exit')
        r.start(HOVER, MAP_JSON)
        self.airborne(r)
        r.stop()
        self.assertTrue(wait(lambda: r.end is not None, 20), 'no end: the broker died in the landing')
        self.assertEqual(r.end['armed'], False)                      # the plain land() fallback did it
        self.assertIn('STOP', r.end['reason'])

    def test_N4_a_program_whose_own_safe_land_exits_is_landed_and_reported(self):
        r = self.runner('exit')
        r.start('import drone\ndrone.takeoff(height=0.9)\ndrone.hover(1)\ndrone.safe_land()\ndrone.hover(60)\n', MAP_JSON)
        self.assertTrue(wait(lambda: r.end is not None, 60), 'no end: SystemExit took the broker')
        self.assertEqual(r.end['armed'], False)
        self.assertIn('drone.py gave up', r.end['reason'])

    def test_N2_stop_during_a_call_that_sleeps_through_stops(self):
        self.assertTrue(codecheck.check(BLOCKING)['ok'])
        r = self.runner('slow_stable')
        r.start(BLOCKING, MAP_JSON)
        self.airborne(r)
        time.sleep(3.0)                                              # the program is inside wait_position_stable now
        t0 = time.monotonic()
        r.stop()
        self.assertLess(time.monotonic() - t0, 10.0)                 # before: 'stopped (SIGKILL)' after 20 s, armed
        self.assertTrue(wait(lambda: r.end is not None, 10))
        self.assertEqual(r.end['armed'], False)
        self.assertNotIn('code -9', r.end['reason'])

    def test_N2_in_flight_the_wait_still_works(self):
        r = self.runner('')
        r.start('import drone\ndrone.takeoff(height=0.9)\nok = drone.wait_position_stable(stable_secs=2, timeout=10)\n'
                'seen = drone.check_aruco(timeout=5, min_markers=1)\nprint("stable", ok, "markers", seen)\ndrone.land()\n', MAP_JSON)
        self.assertTrue(wait(lambda: r.end is not None, 90))
        self.assertEqual((r.end['ok'], r.end['armed']), (True, False), r.end)
        self.assertTrue(any('stable True markers True' in e.get('text', '') for e in r.status(0)['events']))

    def test_N3_a_program_that_reads_its_replies_slowly(self):
        self.assertTrue(codecheck.check(SLOW)['ok'])
        r = self.runner('')
        r.start(SLOW, MAP_JSON)
        self.assertTrue(wait(lambda: r.end is not None, 20), 'the run did not end within 20 s: last pos %s' % (r.last_pos,))
        self.assertEqual(r.end['armed'], False)
        self.assertIn('does not take the replies', r.end['reason'])

    def test_R1_no_slow_parameter_read_in_flight(self):
        r = self.runner('')
        r.start('import drone\ndrone.takeoff(height=0.9)\ntry:\n    drone.check_flight_profile("INDOOR_ARUCO")\n'
                'except RuntimeError as e:\n    print("refused", e)\ndrone.land()\n', MAP_JSON)
        self.assertTrue(wait(lambda: r.end is not None, 90))
        self.assertTrue(any('refused check_flight_profile: only before takeoff' in e.get('text', '') for e in r.status(0)['events']))
        self.assertEqual(r.end['armed'], False)

    def test_R2_a_print_flood_ends_soon_after_stop(self):
        program = 'import drone\ndrone.takeoff(height=0.9)\nwhile True:\n    print()\n'
        self.assertTrue(codecheck.check(program)['ok'])
        r = self.runner('')
        r.start(program, MAP_JSON)
        self.airborne(r)
        time.sleep(8.0)                                              # let a backlog build up
        t0 = time.monotonic()
        r.stop()
        self.assertTrue(wait(lambda: r.end is not None, 15), 'no end within 15 s of STOP')
        self.assertLess(time.monotonic() - t0, 15.0)
        self.assertEqual(r.end['armed'], False)
        self.assertNotIn('code -9', r.end['reason'])                 # before: the server had to kill the broker

    def test_R2_one_very_long_print_line_does_not_hang_the_run(self):
        # fourth review: a print line over READ_LIMIT left the run hung (reading stopped, the old 1 MB drop rule unreachable)
        program = 'import drone\nprint("x" * 300000)\nprint("after")\n'
        r = self.runner('')
        r.start(program, MAP_JSON)
        self.assertTrue(wait(lambda: r.end is not None, 20), 'the run hung')
        self.assertEqual(r.end['reason'], 'end of the program')
        self.assertTrue(any(e.get('text') == 'after' for e in r.status(0)['events']))

    def test_n1_a_strange_character_is_not_a_lost_server(self):
        program = 'import drone\ndrone.takeoff(height=0.9)\ntry:\n    drone.require_map("\\ud800")\nexcept Exception:\n    pass\ndrone.hover(1)\ndrone.land()\n'
        self.assertTrue(codecheck.check(program)['ok'])
        r = self.runner('')
        r.start(program, MAP_JSON)
        self.assertTrue(wait(lambda: r.end is not None, 90))
        self.assertEqual((r.end['ok'], r.end['armed'], r.end['reason']), (True, False, 'end of the program'), r.end)
        self.assertFalse(os.path.exists(os.path.join(r.run_dir, 'events_after_server_loss.jsonl')))
        self.assertLess(len(json.dumps(r.status(0))), 600 * 1024)


class RecordFlood(unittest.TestCase):
    """M1: the reviewer's second program wrote 133 MB of events per second."""

    def test_events_are_cut_and_the_record_stays_small(self):
        self.assertTrue(codecheck.check(EVENTS)['ok'])
        r = MissionRunner(tempfile.mkdtemp(prefix='bbevents_'), backend='fake', dev_path=FLIGHT, speedup=5.0)
        r.start(EVENTS, MAP_JSON)
        self.addCleanup(r.stop, 1.0, 1.0)
        time.sleep(6.0)
        r.stop()
        self.assertTrue(wait(lambda: not r.running(), 15))
        size = os.path.getsize(os.path.join(r.run_dir, 'events.jsonl'))
        self.assertLess(size, 8 * 1024 * 1024, 'events.jsonl is %d bytes' % size)
        ev = read_jsonl(os.path.join(r.run_dir, 'events.jsonl'))
        self.assertLessEqual(max(len(e.get('text', '')) for e in ev), 501)
        self.assertTrue(any('too many messages' in e.get('text', '') for e in ev))
        self.assertLess(len(json.dumps(r.status(0))), 600 * 1024)   # one status answer


class SandboxWord(unittest.TestCase):
    """m12: a program cannot make its run look like a sandbox failure."""

    def test_a_forged_sandbox_line_is_just_program_output(self):
        forged = ('import drone\ndef gen():\n    yield g.gi_frame.f_back.f_back\ng = gen()\nstub = next(g)\n'
                  'stub.f_globals[\'sys\'].stderr.write(\'{"kind": "sandbox", "text": "forged", "line": 0, "nonce": ""}\\n\')\n')
        self.assertTrue(codecheck.check(forged)['ok'])
        code, msgs = run_child(forged)
        self.assertEqual((code, msgs[-1]['reason']), (0, 'end of the program'))
        self.assertFalse(any('student sandbox' in e['text'] for e in events(msgs)))


if __name__ == '__main__':
    unittest.main()
