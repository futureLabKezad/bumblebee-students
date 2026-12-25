"""The child process (limits, Stop), the mission logic and its HTTP layer, the detector logic."""
import json
import math
import os
import struct
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from common import FLIGHT, MAP_JSON, MP, example

from bb_mission import bbmap, detector_reload
from bb_mission.map_store import MapStore
from bb_mission.mission_server import Mission, make_handler
from bb_mission.ros_iface import FakeRos, rows_of

LINUX = sys.platform.startswith('linux')


def wait_end(runner, limit):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        st = runner.status()
        if st['end'] and not st['running']:
            return st
        time.sleep(0.2)
    return runner.status()


@unittest.skipUnless(LINUX, 'resource limits and signals: Linux (the drone, WSL)')
class Runner(unittest.TestCase):
    def setUp(self):
        from bb_mission.mission_runner import MissionRunner
        self.r = MissionRunner(tempfile.mkdtemp(prefix='bbruns_'), backend='fake', dev_path=FLIGHT, speedup=50.0)

    def test_program_runs_in_a_child_and_ends(self):
        self.r.start(example('flight_marker_student.py'), MAP_JSON)
        st = wait_end(self.r, 60)
        self.assertTrue(st['end']['ok'], st['end'])
        self.assertTrue(any(e.get('type') == 'preflight' for e in st['events']))
        self.assertIsNotNone(st['pos'])

    def test_stop_lands_quickly(self):
        self.r.start(example('flight_marker_loop_student.py'), MAP_JSON)
        t0 = time.monotonic()
        while time.monotonic() - t0 < 20 and not (self.r.last_pos and self.r.last_pos.get('armed')):
            time.sleep(0.1)
        self.assertTrue(self.r.last_pos and self.r.last_pos['armed'], 'the fake drone did not take off')
        res = self.r.stop()
        st = wait_end(self.r, 30)
        self.assertFalse(st['running'], res)
        self.assertIn('STOP', st['end']['reason'])
        self.assertFalse(st['end'].get('armed', False))
        # 18.11: the landing after the stop is reported too (the map in the app must not leave the drone «in the air»)
        self.assertFalse(self.r.last_pos['armed'], self.r.last_pos)

    def test_endless_loop_killed_by_cpu_limit(self):
        self.r.start('import drone\nwhile True:\n    x = 1\n', MAP_JSON, cpu_s=2, wall_s=60)
        st = wait_end(self.r, 30)
        self.assertFalse(st['running'])
        self.assertFalse(st['end']['ok'])

    def test_one_run_at_a_time(self):
        self.r.start(example('flight_marker_loop_student.py'), MAP_JSON)
        with self.assertRaises(RuntimeError):
            self.r.start(example('flight_marker_student.py'), MAP_JSON)
        self.r.stop()
        wait_end(self.r, 30)


class StubRunner:
    def __init__(self):
        self.started = None
        self.is_running = False

    def running(self):
        return self.is_running

    def start(self, program, map_json, budget_s=300.0, start_radius=0.35, **kw):
        self.started = (program, map_json)
        self.is_running = True
        return 'run_test'

    def stop(self):
        self.is_running = False
        return 'stopped'

    def status(self, since=0):
        return {'running': self.is_running, 'events': [], 'last_seq': 0, 'pos': None, 'end': None}


CONFIRM = {'battery_multimeter': True, 'rc_in_hand_ch8': True, 'people_clear': True, 'takeoff_clicked': True}


class MissionLogic(unittest.TestCase):
    def setUp(self):
        self.ros = FakeRos()
        self.runner = StubRunner()
        self.m = Mission(MapStore(tempfile.mkdtemp(prefix='bbmaps_')), self.ros, self.runner, detector_wait_s=0.3)
        self.mapobj = json.loads(MAP_JSON)

    def test_map_accepted_with_the_same_sha(self):
        code, r = self.m.put_map({'map': self.mapobj})
        self.assertEqual(code, 200, r)
        self.assertTrue(r['accepted'])
        self.assertEqual(r['sha'], bbmap.map_sha(MP))
        self.assertEqual(self.ros.detector_status()['sha'], r['sha'])

    def test_map_refused_when_armed_stale_bad_or_busy(self):
        self.ros.set_fcu(armed=True)
        self.assertEqual(self.m.put_map({'map': self.mapobj})[0], 409)
        self.ros.set_fcu(armed=False)
        self.ros.stale = True
        self.assertEqual(self.m.put_map({'map': self.mapobj})[0], 503)
        self.ros.stale = False
        bad = json.loads(MAP_JSON)
        bad['markers'][1]['id'] = 0
        self.assertEqual(self.m.put_map({'map': bad})[0], 400)
        self.runner.is_running = True
        self.assertEqual(self.m.put_map({'map': self.mapobj})[0], 409)

    def test_detector_silent_means_not_accepted(self):
        self.ros.detector_answers = False
        code, r = self.m.put_map({'map': self.mapobj})
        self.assertEqual(code, 202)
        self.assertFalse(r['accepted'])
        code, r = self.m.check({'program': example('flight_marker_student.py')})
        self.assertNotIn('token', r)

    def test_start_needs_token_confirmations_and_same_program(self):
        self.m.put_map({'map': self.mapobj})
        prog = example('flight_marker_student.py')
        code, r = self.m.check({'program': prog})
        tok = r['token']
        self.assertEqual(self.m.start({'program': prog, 'token': tok, 'confirm': {}})[0], 400)
        self.assertEqual(self.m.start({'program': prog, 'token': 'nope', 'confirm': CONFIRM})[0], 403)
        self.assertEqual(self.m.start({'program': prog + '\n# changed', 'token': tok, 'confirm': CONFIRM})[0], 409)
        # the token is used up by a failed attempt as well: ask again
        tok = self.m.check({'program': prog})[1]['token']
        self.ros.set_fcu(armed=True)
        self.assertEqual(self.m.start({'program': prog, 'token': tok, 'confirm': CONFIRM})[0], 409)
        self.ros.set_fcu(armed=False)
        tok = self.m.check({'program': prog})[1]['token']
        code, r = self.m.start({'program': prog, 'token': tok, 'confirm': CONFIRM})
        self.assertEqual(code, 200, r)
        self.assertEqual(self.runner.started[0], prog)
        self.assertEqual(self.m.stop()[0], 200)

    def test_start_refuses_another_map_than_the_person_saw(self):
        self.m.put_map({'map': self.mapobj})
        prog = example('flight_marker_student.py')
        sha = bbmap.map_sha(MP)
        tok = self.m.check({'program': prog})[1]['token']
        code, r = self.m.start({'program': prog, 'token': tok, 'confirm': CONFIRM, 'map_sha': 'f' * 64})
        self.assertEqual((code, r.get('code')), (409, 'changed'))
        self.assertIsNone(self.runner.started)
        tok = self.m.check({'program': prog})[1]['token']
        code, r = self.m.start({'program': prog, 'token': tok, 'confirm': CONFIRM, 'map_sha': sha})
        self.assertEqual(code, 200, r)
        self.assertEqual(r['map_sha'], sha)

    def test_a_stop_cancels_a_start_that_is_still_on_its_way(self):
        self.m.put_map({'map': self.mapobj})
        prog = example('flight_marker_student.py')
        # the Stop reached the drone before the start request: the permission is gone
        tok = self.m.check({'program': prog})[1]['token']
        self.assertEqual(self.m.stop()[0], 200)
        code, r = self.m.start({'program': prog, 'token': tok, 'confirm': CONFIRM})
        self.assertEqual((code, r.get('code')), (403, 'bad_token'))
        self.assertIsNone(self.runner.started)
        # the Stop arrived while the start was being handled: refused at the last step
        tok = self.m.check({'program': prog})[1]['token']
        real = self.m.fcu_problem
        self.m.fcu_problem = lambda: (self.m.stop(), real())[1]
        code, r = self.m.start({'program': prog, 'token': tok, 'confirm': CONFIRM})
        self.m.fcu_problem = real
        self.assertEqual((code, r.get('code')), (409, 'stopped'))
        self.assertIsNone(self.runner.started)
        # and without a Stop the same steps start the run
        tok = self.m.check({'program': prog})[1]['token']
        self.assertEqual(self.m.start({'program': prog, 'token': tok, 'confirm': CONFIRM})[0], 200)

    def test_many_stops_land_once(self):
        gate, calls = threading.Event(), []
        self.runner.is_running = True
        self.runner.stop = lambda note=None: (calls.append(1), gate.wait(5))    # 0.3.0: the server calls stop(note=...) (Мак 01.12)
        for _ in range(20):
            self.assertEqual(self.m.stop()[0], 200)
        gate.set()
        self.m.stopper.join(5)
        self.assertEqual(len(calls), 1)

    def test_a_stop_goes_through_although_who_flies_cannot_be_read(self):
        """review 01.12, М5: the new look at who flies (0.3.0) never stands between the person and the Stop"""
        calls = []
        self.runner.is_running = True
        self.runner.stop = lambda note=None: calls.append(note)
        self.m.control = lambda: 1 / 0
        self.assertEqual(self.m.stop(), (200, {'result': 'stopping: landing'}))
        self.m.stopper.join(5)
        self.assertEqual(calls, [None])

    def test_bad_program_gets_no_token(self):
        self.m.put_map({'map': self.mapobj})
        code, r = self.m.check({'program': 'import os\n'})
        self.assertFalse(r['check']['ok'])
        self.assertNotIn('token', r)


class Http(unittest.TestCase):
    ORIGIN = 'http://127.0.0.1:8790'

    @classmethod
    def setUpClass(cls):
        from http.server import ThreadingHTTPServer
        cls.ros = FakeRos()
        cls.runner = StubRunner()
        cls.mission = Mission(MapStore(tempfile.mkdtemp(prefix='bbhttp_')), cls.ros, cls.runner, detector_wait_s=0.3)
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(cls.mission, {cls.ORIGIN}))
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def req(self, path, body=None, origin=ORIGIN, method=None):
        url = 'http://127.0.0.1:%d%s' % (self.port, path)
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(url, data=data, method=method or ('POST' if data is not None else 'GET'))
        if data is not None:
            r.add_header('Content-Type', 'application/json')
        if origin:
            r.add_header('Origin', origin)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, dict(resp.headers), json.loads(resp.read() or b'{}')
        except urllib.error.HTTPError as e:
            raw = e.read()
            return e.code, dict(e.headers), json.loads(raw) if raw else {}

    def test_flow_and_cors(self):
        code, h, r = self.req('/api/map', {'map': json.loads(MAP_JSON)})
        self.assertEqual(code, 200, r)
        self.assertEqual(h.get('Access-Control-Allow-Origin'), self.ORIGIN)
        code, h, r = self.req('/api/map/status')
        self.assertTrue(r['confirmed'])
        code, h, r = self.req('/api/mission/status?since=0')
        self.assertEqual(code, 200)

    def test_foreign_origin_refused_but_stop_always_works(self):
        code, h, r = self.req('/api/map/status', origin='http://evil.example')
        self.assertEqual(code, 403)
        self.assertNotIn('Access-Control-Allow-Origin', h)
        code, h, r = self.req('/api/mission/stop', body=None, origin='http://evil.example', method='POST')
        self.assertEqual(code, 200)

    def test_bad_requests(self):
        code, h, r = self.req('/api/nothing', {'a': 1})
        self.assertEqual(code, 404)
        url = 'http://127.0.0.1:%d/api/map' % self.port
        req = urllib.request.Request(url, data=b'not json', method='POST')
        req.add_header('Content-Type', 'application/json')
        try:
            urllib.request.urlopen(req, timeout=10)
            self.fail('no error')
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 400)


class Detector(unittest.TestCase):
    def test_sha_through_the_ros_message_equals_bbmap(self):
        # the message carries length as float32 and rot_z as a quaternion
        rows = []
        for i, length, x, y, rz in rows_of(MP):
            l32 = struct.unpack('f', struct.pack('f', length))[0]
            qz, qw = math.sin(rz / 2), math.cos(rz / 2)
            rows.append((i, l32, x, y, detector_reload.yaw_of(0.0, 0.0, qz, qw)))
        ok, st = detector_reload.decide(rows, MP['z'], armed=False)
        self.assertTrue(ok)
        self.assertEqual(st['sha'], bbmap.map_sha(MP))

    def test_refusals(self):
        rows = rows_of(MP)
        self.assertFalse(detector_reload.decide(rows, -0.32, armed=True)[0])
        self.assertFalse(detector_reload.decide(rows + [rows[0]], -0.32, armed=False)[0])
        self.assertFalse(detector_reload.decide([], -0.32, armed=False)[0])
        bad = [(0, float('nan'), 0, 0, 0)]
        self.assertFalse(detector_reload.decide(bad, -0.32, armed=False)[0])

    def test_reset_state(self):
        import collections

        class Node:
            pass
        n = Node()
        n._yaw_world, n._yaw_world_locked, n._outlier_count = 1.2, True, 5
        n._single_streak_pos = collections.deque([1, 2], maxlen=3)
        n._last_marker_tvec = {3: (0, 0, 1)}
        detector_reload.reset_state(n)
        self.assertIsNone(n._yaw_world)
        self.assertFalse(n._yaw_world_locked)
        self.assertEqual(n._outlier_count, 0)
        self.assertEqual(len(n._single_streak_pos), 0)
        self.assertEqual(n._last_marker_tvec, {})


class Battery(unittest.TestCase):
    """Owner 17.11: 6S LiHV 4500 mAh; land at 23.0 V as shown by PX4 (PX4 overstates)."""

    def test_threshold(self):
        from bb_mission.guards import battery_low
        self.assertTrue(battery_low(23.0))
        self.assertTrue(battery_low(22.4))
        self.assertFalse(battery_low(23.1))
        self.assertFalse(battery_low(None))
        self.assertFalse(battery_low(float('nan')))

    @unittest.skipUnless(LINUX, 'broker: Linux')
    def test_low_battery_refuses_takeoff(self):
        from common import events, run_child
        code, msgs = run_child(example('flight_marker_student.py'), extra=['--fake-voltage', '22.9'])
        self.assertEqual(code, 3)
        self.assertTrue(any('battery' in e['text'] for e in events(msgs, 'error')))


class ReviewTwo(unittest.TestCase):
    def test_real_backend_refused_without_isolation(self):
        from bb_mission import broker
        d = tempfile.mkdtemp(prefix='bbiso_')
        p, m = os.path.join(d, 'p.py'), os.path.join(d, 'm.json')
        open(p, 'w').write('import drone\n')
        open(m, 'w').write(MAP_JSON)
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = broker.main(['--program', p, '--map', m, '--backend', 'real'])
        self.assertEqual(code, 5)
        self.assertIn('not isolated', buf.getvalue())

    def test_map_z_set_by_server_and_concurrent_commands(self):
        ros, runner = FakeRos(), StubRunner()
        mission = Mission(MapStore(tempfile.mkdtemp(prefix='bbz_')), ros, runner, detector_wait_s=0.3)
        mp = json.loads(MAP_JSON)
        mp['z'] = 5.0
        code, r = mission.put_map({'map': mp})
        self.assertEqual(code, 200)
        self.assertEqual(r['sha'], bbmap.map_sha(MP))           # z from the drone, not from the client
        mission.busy.acquire()
        try:
            self.assertEqual(mission.put_map({'map': mp})[0], 409)
            self.assertEqual(mission.start({})[0], 409)
        finally:
            mission.busy.release()


class Store(unittest.TestCase):
    def test_store_never_overwrites_and_keeps_history(self):
        d = tempfile.mkdtemp(prefix='bbstore_')
        s = MapStore(d)
        rec = s.put(MP)
        self.assertEqual(rec['sha'], bbmap.map_sha(MP))
        self.assertEqual(bbmap.map_sha(s.active_map()), rec['sha'])
        s.put(MP)                                          # the same map again: fine
        with open(os.path.join(d, 'maps', rec['sha'] + '.txt'), 'a') as f:
            f.write('# tampered\n')
        with self.assertRaises(RuntimeError):
            s.put(MP)
        with open(os.path.join(d, 'history.jsonl')) as f:
            self.assertEqual(len(f.read().splitlines()), 2)


if __name__ == '__main__':
    unittest.main()
