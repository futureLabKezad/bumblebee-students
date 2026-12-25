#!/usr/bin/env python3
"""Mission server: the 6 GCS commands (owner 17.11: «Да, 6 команд»), 17.11.2026.

    GET  /api/map/status        active map (sha, name, N) and the detector's answer
    POST /api/map               {"map": {...}} -> check, store, publish on /aruco_map/map,
                                wait for the detector's "accepted <sha>"
    POST /api/mission/check     {"program": "..."} -> layer-1 check + a start token (120 s)
    POST /api/mission/start     {"program", "token", "confirm": {...}} -> preflight in the child, then the program
    POST /api/mission/stop      always allowed, no token: land and end the program
    GET  /api/mission/status    ?since=N -> new events, last position, the end

Safety (plan R4):
  * the GCS never arms or sends setpoints; this server only starts the guarded runner;
  * takeoff only with a fresh start token AND four confirmations clicked by a person:
    battery checked with the multimeter, RC in hand with CH8 checked, people clear,
    and the explicit "ВЗЛЁТ" click;
  * map changes and starts are refused while the FCU state is unknown, stale or armed;
  * Stop needs nothing and always works.
  * PIN (and rosbridge read-only) come before classes with students -- owner 17.11 09:49
    (plan step 11): `pin` is not set now. Until then: only the owner's own network.

Standard library only (http.server). Default bind 127.0.0.1.
"""
import argparse
import hashlib
import json
import os
import secrets
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
if __package__ in (None, ''):
    sys.path.insert(0, os.path.dirname(HERE))
from bb_mission import __version__, bbmap, codecheck  # noqa: E402
from bb_mission.backends import MANUAL_MODES, OUR_LANDING, OUR_MODE, who_flies  # noqa: E402

CONFIRMS = {
    'battery_multimeter': 'battery checked with the multimeter',
    'rc_in_hand_ch8': 'RC in hand, CH8 (stop) checked',
    'people_clear': 'people are away from the field',
    'takeoff_clicked': 'a person pressed TAKEOFF',
}
FCU_MAX_AGE_S = 3.0
OUR_LANDING_AFTER_END_S = 60.0     # 0.3.0: an AUTO.LAND this long after a run of ours ended is still its landing
TOKEN_TTL_S = 120.0
MAX_BUDGET_S = 360.0               # 0.3.1, B-19: budget + 90 s of wall time must stay under the unit's RuntimeMaxSec=450
MAX_BODY = 256 * 1024


def sha_text(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def same_sha_through_ros(mp):
    """The detector computes the sha from what the ROS message carries: length as float32,
    rot_z through a quaternion (review #2, item 14). Refuse a map whose sha would differ."""
    import math
    import struct
    from bb_mission import detector_reload
    rows = []
    for m in mp['markers']:
        l32 = struct.unpack('f', struct.pack('f', float(m['length'])))[0]
        rz = float(m['rot_z'])
        rows.append((m['id'], l32, float(m['x']), float(m['y']),
                     detector_reload.yaw_of(0.0, 0.0, math.sin(rz / 2), math.cos(rz / 2))))
    return detector_reload.canonical_sha(rows, mp.get('z', bbmap.DEFAULT_Z)) == bbmap.map_sha(mp)


class Mission:
    """The logic, without HTTP (tested directly)."""

    def __init__(self, store, ros, runner, budget_s=300.0, start_radius=0.35, detector_wait_s=3.0, journal_dir=None,
                 flights=None):
        self.store, self.ros, self.runner = store, ros, runner
        self.flights = flights                # 0.3.0: flight records (None: the server works as 0.2.0 did)
        self.journal_dir = journal_dir        # 23.11: every command is written down for the analysis after a flight
        self.journal_lock = threading.Lock()
        self.closing = False                  # the server got a stop signal: no new start
        self.budget_s, self.start_radius, self.detector_wait_s = budget_s, start_radius, detector_wait_s
        self.tokens = {}
        self.lock = threading.Lock()
        self.busy = threading.Lock()          # one map change or start at a time (review #2)
        # 18.11 (GCS review 2, N1 and N2): every Stop is counted and cancels the permissions given
        # so far, so a start that is still on its way is refused; one landing thread at a time.
        self.stop_seq = 0
        self.stopper = None
        # 23.11: the active map still has to be given to the detector (set at the server's start;
        # keep_map() gives it only to a detector that can answer and only while NOT armed)
        self.map_pending = False

    # --- the journal (23.11) ------------------------------------------------
    def journal(self, client, path, body, code, reply):
        """One line per command in <data>/journal/requests_YYYYMMDD.jsonl. The program text and the
        permission itself are not written: the text of a started program is in its run folder."""
        if not self.journal_dir:
            return
        try:
            src = body if isinstance(body, dict) else {}
            b = {}                            # review 23.11, m11: only the known keys, never as they came
            if 'program' in src:
                p = src['program']
                b['program'] = {'sha': sha_text(p), 'chars': len(p)} if isinstance(p, str) else '(not a text)'
            if 'token' in src:
                b['token'] = bool(src['token'])
            if 'map' in src:
                b['map'] = '(map, see the reply sha)'
            if isinstance(src.get('map_sha'), str):
                b['map_sha'] = src['map_sha'][:64]
            if isinstance(src.get('confirm'), dict):
                b['confirm'] = {k: src['confirm'].get(k) is True for k in CONFIRMS}
            b['other_keys'] = len([k for k in src if k not in ('program', 'token', 'map', 'map_sha', 'confirm')])
            r = dict(reply or {})
            if 'token' in r:
                r['token'] = True
            if isinstance(r.get('check'), dict):
                r['check'] = {k: (v if not isinstance(v, list) else v[:5]) for k, v in r['check'].items()}
            r.pop('summary', None)
            line = json.dumps({'wall': round(time.time(), 3), 'local': time.strftime('%Y-%m-%d %H:%M:%S'),
                               'client': client, 'path': path, 'http': code, 'body': b, 'reply': r},
                              ensure_ascii=False, default=str)
            if len(line) > 4096:
                line = json.dumps({'wall': round(time.time(), 3), 'local': time.strftime('%Y-%m-%d %H:%M:%S'),
                                   'client': client, 'path': path, 'http': code, 'body': b,
                                   'reply': {'code': r.get('code'), 'error': str(r.get('error', ''))[:500], 'cut': True}},
                                  ensure_ascii=False, default=str)
            with self.journal_lock:
                os.makedirs(self.journal_dir, exist_ok=True)
                with open(os.path.join(self.journal_dir, time.strftime('requests_%Y%m%d.jsonl')), 'a', encoding='utf-8') as f:
                    f.write(line + '\n')
        except Exception as e:                # the journal never breaks a command
            sys.stderr.write('[mission] journal error: %r\n' % (e,))

    def sandbox_problem(self):
        fn = getattr(self.runner, 'sandbox_problem', None)
        return fn() if fn else None

    # --- state checks ------------------------------------------------------
    def fcu_problem(self):
        st = self.ros.fcu_state()
        if not st.get('connected') or st.get('age', 1e9) > FCU_MAX_AGE_S:
            return 503, 'fc_unknown', 'no fresh flight controller state — treated as armed'
        if st.get('armed') is not False:
            return 409, 'armed', 'the drone is armed — land and disarm first'
        return None

    def control(self):
        """Who flies the drone now (0.3.0, for the app: "RC controller is operating"). Read only.
        who: 'unknown' (no fresh state of the flight controller), 'nobody' (not armed), 'program' (armed in
        OFFBOARD, or in the AUTO.LAND of a run of this server), 'pilot' (armed in any other mode: the pilot's RC
        or a PX4 failsafe chose it -- `manual` says whether only an RC switch gives that mode).
        The mode comes with PX4's HEARTBEAT: up to a second late (a quarter with the hb4 package)."""
        st = self.ros.fcu_state()
        if not st.get('connected') or st.get('age', 1e9) > FCU_MAX_AGE_S:
            return {'who': 'unknown', 'mode': ''}
        mode = str(st.get('mode') or '')
        if st.get('armed') is not True:
            return {'who': 'nobody', 'mode': mode}
        if mode == OUR_MODE:
            return {'who': 'program', 'mode': mode}
        if mode == OUR_LANDING and not getattr(self.runner, 'pilot', None):
            ended = getattr(self.runner, 'ended_at', None)
            if self.runner.running() or (ended is not None and time.monotonic() - ended < OUR_LANDING_AFTER_END_S):
                return {'who': 'program', 'mode': mode, 'landing': True}
        return {'who': 'pilot', 'mode': mode or '?', 'manual': mode in MANUAL_MODES}

    def map_status(self):
        rec = self.store.active_record()
        det = self.ros.detector_status()
        confirmed = bool(rec and det and det.get('accepted') and det.get('sha') == rec['sha'])
        return {'active': rec, 'detector': det, 'confirmed': confirmed, 'detector_ready': bool(self.ros.detector_ready())}

    def keep_map(self):
        """Called about once a second. Gives the active map to the detector after a (re)start of
        this server -- never to a detector that cannot answer, never while the drone is armed
        or its state is unknown, never during a run. Returns what it did (tests, the log)."""
        if not self.map_pending:
            return 'idle'
        if not self.ros.detector_ready():
            return 'no_detector'
        if not self.busy.acquire(blocking=False):
            return 'busy'
        try:                                  # second review, n3: looked at under the same lock as a start
            if self.runner.running() or self.fcu_problem():
                return 'wait'
            mp = self.store.active_map()
            if mp is not None:
                self.ros.publish_map(mp)
            self.map_pending = False
        finally:
            self.busy.release()
        return 'published'

    # --- commands ----------------------------------------------------------------
    def put_map(self, body):
        if not self.busy.acquire(blocking=False):
            return 409, {'error': 'the drone is busy with another command — try again', 'code': 'busy'}
        try:
            return self._put_map(body)
        finally:
            self.busy.release()

    def _put_map(self, body):
        try:
            mp = bbmap.from_json(body.get('map'))
        except bbmap.MapError as e:
            return 400, {'error': str(e), 'code': 'bad_map'}
        mp['z'] = bbmap.DEFAULT_Z            # the marker plane comes from the drone, not from the client (review #2, item 15)
        chk = bbmap.check(mp)
        if not chk['errors'] and not same_sha_through_ros(mp):
            chk['errors'].append('after the transfer to ROS (float32, quaternion) the map sha would change — '
                                 'move the numbers 1 mm away from the rounding edge')
        if chk['errors']:
            return 400, {'error': 'the map has errors', 'code': 'bad_map', 'check': chk}
        if self.runner.running():
            return 409, {'error': 'a mission is running — the map cannot be changed', 'code': 'busy'}
        prob = self.fcu_problem()
        if prob:
            return prob[0], {'error': prob[2], 'code': prob[1]}
        if not self.ros.detector_ready():
            # the stock detector would take the map without checking it and without an answer
            return 503, {'error': 'the detector on this drone cannot take a map from the app '
                                  '(nothing answers on /aruco_detect/map_status) — nothing changed', 'code': 'no_detector'}
        rec = self.store.put(mp)
        self.ros.publish_map(mp)
        self.map_pending = False
        t0 = time.monotonic()
        st = self.map_status()
        while not st['confirmed'] and time.monotonic() - t0 < self.detector_wait_s:
            time.sleep(0.1)
            st = self.map_status()
        reply = {'sha': rec['sha'], 'n': rec['n'], 'name': rec['name'], 'summary': bbmap.summary(mp),
                 'accepted': st['confirmed'], 'detector': st['detector'], 'warnings': chk['warnings']}
        if not st['confirmed']:
            reason = str((st.get('detector') or {}).get('reason', ''))
            if 'ждёт связи' in reason or 'waiting' in reason or 'нет связи' in reason:
                reply['error'] = 'the detector is waiting for the flight controller — check the map status again in a few seconds'
            else:
                reply['error'] = 'the detector did not confirm the map — takeoff with this map will be refused'
        return (200 if st['confirmed'] else 202), reply

    def check(self, body):
        program = body.get('program')
        if not isinstance(program, str) or len(program) > 100000:
            return 400, {'error': 'a program is needed (text up to 100 000 characters)', 'code': 'bad_program'}
        res = codecheck.check(program)
        ms = self.map_status()
        reply = {'check': res, 'map': ms['active'], 'map_confirmed': ms['confirmed']}
        sandbox = self.sandbox_problem() if res['ok'] and ms['confirmed'] else None
        if sandbox:                           # 23.11: no permission while the student sandbox is not a sandbox
            reply['error'] = 'the drone cannot run student programs safely now: ' + sandbox
            reply['code'] = 'no_sandbox'
        elif res['ok'] and ms['confirmed']:
            tok = secrets.token_hex(16)
            with self.lock:
                now = time.monotonic()
                self.tokens = {k: v for k, v in self.tokens.items() if v['until'] > now}
                self.tokens[tok] = {'until': now + TOKEN_TTL_S, 'program': sha_text(program), 'map': ms['active']['sha']}
            reply['token'] = tok
            reply['token_ttl_s'] = TOKEN_TTL_S
        elif not ms['confirmed']:
            reply['error'] = 'the map on the drone is not confirmed by the detector — first “Send the map to the drone”'
        return 200, reply

    def start(self, body, client=None):
        if not self.busy.acquire(blocking=False):
            return 409, {'error': 'the drone is busy with another command — try again', 'code': 'busy'}
        try:
            return self._start(body, client)
        finally:
            self.busy.release()

    def _start(self, body, client=None):
        if self.closing:
            return 503, {'error': 'the mission server is stopping — no takeoff', 'code': 'closing'}
        with self.lock:
            stop_seq = self.stop_seq          # a Stop that arrives from here on cancels this start
        program, tok, confirm = body.get('program'), body.get('token'), body.get('confirm') or {}
        if not isinstance(confirm, dict):
            confirm = {}
        if not isinstance(program, str):
            return 400, {'error': 'a program is needed', 'code': 'bad_program'}
        missing = [text for key, text in CONFIRMS.items() if confirm.get(key) is not True]
        if missing:
            return 400, {'error': 'not confirmed: ' + '; '.join(missing), 'code': 'not_confirmed'}
        ms = self.map_status()
        with self.lock:
            t = self.tokens.pop(tok, None) if isinstance(tok, str) else None
        if not t or t['until'] < time.monotonic():
            return 403, {'error': 'no valid permission — press “Check the program on the drone” again', 'code': 'bad_token'}
        if t['program'] != sha_text(program) or not ms['confirmed'] or t['map'] != ms['active']['sha']:
            return 409, {'error': 'the program or the map changed after the check', 'code': 'changed'}
        # 18.11 (GCS review, M1): the client names the map the person saw in its «Взлёт?» window;
        # checked here, under the same lock as a map change.
        seen = body.get('map_sha')
        if seen is not None and seen != ms['active']['sha']:
            return 409, {'error': 'the map on the drone is not the one shown before takeoff', 'code': 'changed'}
        if self.runner.running():
            return 409, {'error': 'a mission is already running', 'code': 'busy'}
        prob = self.fcu_problem()
        if prob:
            return prob[0], {'error': prob[2], 'code': prob[1]}
        if self.flights is not None:          # 0.3.0: the last flight is still being closed, or no space for a record
            prob = self.flights.start_problem()
            if prob:
                return prob[0], {'error': prob[2], 'code': prob[1]}
        mp = self.store.active_map()
        with self.lock:                       # the same lock as stop(): a Stop is either seen here or finds the run
            if self.stop_seq != stop_seq:
                return 409, {'error': 'a STOP arrived during the start — no takeoff', 'code': 'stopped'}
            if self.closing:                  # second review, n3: the stop signal came while this start was on its way
                return 503, {'error': 'the mission server is stopping — no takeoff', 'code': 'closing'}
            run = self.runner.start(program, bbmap.to_json(mp), budget_s=self.budget_s, start_radius=self.start_radius,
                                    expected_sha=ms['active']['sha'],
                                    meta={'client': client, 'program_sha': sha_text(program), 'map_sha': ms['active']['sha'],
                                          'map_name': ms['active'].get('name'), 'confirm': confirm,
                                          'fcu_at_start': self.ros.fcu_state(), 'detector_at_start': ms['detector'],
                                          'server_version': __version__})
        return 200, {'started': True, 'run': run, 'map_sha': ms['active']['sha']}

    def stop(self):
        """Never waits for the landing: the soft/term/kill sequence runs in its own thread
        (review #2, item 18), one at a time. A Stop also cancels every permission given so
        far: a start that reaches the drone after it is refused."""
        try:                                  # review 01.12, М5: nothing new may stand between the person and the Stop
            ctl = self.control()
        except Exception:
            ctl = {'who': 'unknown', 'mode': ''}
        # 0.3.0, pilot wins: the pilot (or a failsafe) flies -- the Stop ends the PROGRAM and commands nothing
        # (the broker decides that by itself, with its own look; here is only what the person is told)
        theirs = ctl['who'] == 'pilot'
        told = '%s has control (mode=%s)' % (who_flies(ctl['mode']), ctl['mode']) if theirs else ''
        with self.lock:
            self.stop_seq += 1
            self.tokens = {}
            if not self.runner.running():
                return 200, ({'result': 'nothing to stop', 'pilot': ctl['mode'], 'note': told + ' — the drone is not commanded'}
                             if theirs else {'result': 'nothing to stop'})
            if self.stopper is None or not self.stopper.is_alive():
                note = 'STOP: %s — the program is stopped, the drone is not commanded' % told if theirs else None
                self.stopper = threading.Thread(target=self.runner.stop, kwargs={'note': note}, daemon=True)
                self.stopper.start()
        if theirs:
            return 200, {'result': 'stopping the program: %s — the drone is not commanded' % told, 'pilot': ctl['mode']}
        return 200, {'result': 'stopping: landing'}

    # --- flight records (0.3.0): the GCS pulls them, on the ground and with no mission on -------------------
    def flights_busy(self):
        if self.runner.running():
            return 409, {'error': 'a mission is running — flight records are given after it', 'code': 'busy'}
        if self.ros.fcu_state().get('armed') is True:
            return 409, {'error': 'the drone is armed — flight records are given on the ground', 'code': 'armed'}
        return None

    def flights_list(self):
        if self.flights is None:
            return 404, {'error': 'no such path', 'code': 'not_found'}
        return 200, self.flights.listing()

    def flights_manifest(self, flight_id):
        """-> (code, bytes of manifest.json exactly as on disk | dict with the error)."""
        if self.flights is None:
            return 404, {'error': 'no such path', 'code': 'not_found'}
        busy = self.flights_busy()
        if busy:
            return busy
        data = self.flights.manifest_bytes(flight_id)
        if data is None:
            return 404, {'error': 'no such closed flight', 'code': 'not_found'}
        return 200, data

    def flights_file(self, flight_id, name, offset, length):
        """-> (code, bytes, total size) or (code, dict with the error, None)."""
        if self.flights is None:
            return 404, {'error': 'no such path', 'code': 'not_found'}, None
        busy = self.flights_busy()
        if busy:
            return busy[0], busy[1], None
        try:
            data, size = self.flights.file_piece(flight_id, name, offset, length)
        except OSError as e:
            return 500, {'error': 'the file cannot be read: %s' % type(e).__name__, 'code': 'damaged'}, None
        if data is None:
            return (400 if 'offset' in size else 404), {'error': size, 'code': 'bad_request' if 'offset' in size else 'not_found'}, None
        return 200, data, size

    def flights_received(self, body):
        if self.flights is None:
            return 404, {'error': 'no such path', 'code': 'not_found'}
        busy = self.flights_busy()
        if busy:
            return busy
        return self.flights.received(body.get('id'), body.get('manifest_sha256'))

    def status(self, since):
        st = self.runner.status(since)
        st['map'] = self.map_status()
        st['fcu'] = self.ros.fcu_state()
        st['control'] = self.control()        # 0.3.0: who flies (the app's "RC controller is operating")
        st['server'] = {'version': __version__}
        return 200, st


def finish_last_run(runner, wait_s=5.0):
    """When the server leaves: let the reader thread write the end of the last run down, then write that run's
    count of unrecorded messages (review 25.11, Н2). A function of its own since 26.11 (П8): a test calls it."""
    t0 = time.monotonic()
    while runner.end is None and runner.started_at is not None and time.monotonic() - t0 < wait_s:
        time.sleep(0.1)
    runner.tell_late()


def make_handler(mission, origins):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'bb-mission/' + __version__

        def log_message(self, fmt, *args):
            sys.stderr.write('[mission] %s %s\n' % (self.address_string(), fmt % args))

        def _cors(self):
            origin = self.headers.get('Origin')
            if origin and origin in origins:
                self.send_header('Access-Control-Allow-Origin', origin)
                self.send_header('Vary', 'Origin')
                self.send_header('Access-Control-Allow-Headers', 'Content-Type')
                self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')

        def _send(self, code, obj):
            data = json.dumps(obj, ensure_ascii=False, default=str).encode('utf-8', 'replace')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self._cors()
            self.end_headers()
            self.wfile.write(data)

        def _send_bytes(self, data, ctype, total=None):
            self.send_response(200)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            if total is not None:
                self.send_header('X-BB-File-Size', str(total))
            self._cors()
            self.end_headers()
            self.wfile.write(data)

        def _origin_ok(self):
            origin = self.headers.get('Origin')
            return origin is None or origin in origins

        def _body(self):
            try:
                n = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                return None, 'bad Content-Length'
            if n < 0 or n > MAX_BODY:
                return None, 'the request is too big or bad'
            if 'application/json' not in (self.headers.get('Content-Type') or ''):
                return None, 'Content-Type: application/json is needed'
            try:
                body = json.loads(self.rfile.read(n) or b'{}')
            except ValueError:
                return None, 'bad JSON'
            return (body, None) if isinstance(body, dict) else (None, 'a JSON object is needed')

        def do_OPTIONS(self):
            self.send_response(204 if self._origin_ok() else 403)
            self._cors()
            self.end_headers()

        def do_GET(self):
            if not self._origin_ok():
                return self._send(403, {'error': 'foreign page origin', 'code': 'origin'})
            u = urlparse(self.path)
            if u.path == '/api/map/status':
                return self._send(200, mission.map_status())
            if u.path == '/api/mission/status':
                try:
                    since = int(parse_qs(u.query).get('since', ['0'])[0])
                except ValueError:
                    since = 0
                return self._send(*mission.status(since))
            if u.path == '/api/flights':
                return self._send(*mission.flights_list())
            if u.path == '/api/flights/manifest':
                code, got = mission.flights_manifest(parse_qs(u.query).get('id', [''])[0])
                return self._send_bytes(got, 'application/json; charset=utf-8') if code == 200 else self._send(code, got)
            if u.path == '/api/flights/file':
                q = parse_qs(u.query)
                try:
                    offset, length = int(q.get('offset', ['0'])[0]), int(q.get('length', ['0'])[0])
                except ValueError:
                    return self._send(400, {'error': 'bad offset or length', 'code': 'bad_request'})
                code, got, total = mission.flights_file(q.get('id', [''])[0], q.get('name', [''])[0], offset, length)
                return self._send_bytes(got, 'application/octet-stream', total) if code == 200 else self._send(code, got)
            return self._send(404, {'error': 'no such path', 'code': 'not_found'})

        def do_POST(self):
            u = urlparse(self.path)
            if u.path == '/api/mission/stop':           # Stop: always, from anyone, without a body
                code, reply = mission.stop()
                mission.journal(self.client_address[0], u.path, None, code, reply)
                return self._send(code, reply)
            if not self._origin_ok():
                return self._send(403, {'error': 'foreign page origin', 'code': 'origin'})
            body, err = self._body()
            if err:
                return self._send(400, {'error': err, 'code': 'bad_request'})
            client = self.client_address[0]
            routes = {'/api/map': mission.put_map, '/api/mission/check': mission.check,
                      '/api/mission/start': lambda b: mission.start(b, client=client),
                      '/api/flights/received': mission.flights_received}
            fn = routes.get(u.path)
            if fn is None:
                return self._send(404, {'error': 'no such path', 'code': 'not_found'})
            try:
                code, reply = fn(body)
            except Exception as e:                       # never a traceback to the client
                self.log_message('error %s: %r', u.path, e)
                code, reply = 500, {'error': 'server error: %s' % type(e).__name__, 'code': 'internal'}
            mission.journal(client, u.path, body, code, reply)
            return self._send(code, reply)
    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(description='bb mission server (PC demo: --fake)')
    ap.add_argument('--bind', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8766)
    ap.add_argument('--data', required=True, help='folder for maps and runs')
    ap.add_argument('--fake', action='store_true', help='FakeRos + FakeBackend (PC only)')
    ap.add_argument('--dev-path', default='', help='flight_module (for --fake)')
    ap.add_argument('--speedup', type=float, default=5.0)
    ap.add_argument('--origin', action='append', default=[], help='allowed page origin (repeat)')
    ap.add_argument('--budget', type=float, default=300.0)
    ap.add_argument('--fake-quirks', default='', help='tests only, with --fake: print,exit,slow_stable')
    ap.add_argument('--fake-ulog-bytes', type=int, default=0,
                    help='tests only, with --fake: the fake flight controller card holds one PX4 log of this size')
    ap.add_argument('--fake-fcu', default='',
                    help='tests only, with --fake: the state of the fake flight controller, "armed:POSCTL" or "disarmed:POSCTL"')
    ap.add_argument('--student-socket', default='',
                    help='the sandbox door (/run/bb-mission/student.sock). The real drone flies no program without it')
    a = ap.parse_args(argv)
    if not 0 < a.budget <= MAX_BUDGET_S:                 # 0.3.1, B-19: the sandbox unit ends a program at 450 s
        ap.error('--budget must be in (0, %.0f] s: the sandbox unit has RuntimeMaxSec=450 and the wall limit is '
                 'budget + 90 s' % MAX_BUDGET_S)
    from bb_mission.map_store import MapStore
    from bb_mission.mission_runner import MissionRunner
    if a.fake:
        from bb_mission.ros_iface import FakeRos
        ros = FakeRos()
        if a.fake_fcu:                                   # tests only: e.g. a pilot who flies the drone by the RC
            ros.set_fcu(armed=a.fake_fcu.partition(':')[0] == 'armed', mode=a.fake_fcu.partition(':')[2])
        if a.fake_ulog_bytes > 0:                        # tests only: a card with one closed log
            ros.ftp_fs = {'/fs/microsd/log': [('2026-11-30', True, 0)],
                          '/fs/microsd/log/2026-11-30': [('10_00_00.ulg', False, a.fake_ulog_bytes)],
                          '/fs/microsd/log/2026-11-30/10_00_00.ulg': bytes((i * 7 + 3) % 251 for i in range(a.fake_ulog_bytes))}
        runner = MissionRunner(os.path.join(a.data, 'runs'), backend='fake', dev_path=a.dev_path, speedup=a.speedup,
                               student_socket=a.student_socket or None, probe_port=a.port, fake_quirks=a.fake_quirks)
    else:                                                # pragma: no cover -- the drone
        from bb_mission.ros_iface import RealRos
        ros = RealRos()
        runner = MissionRunner(os.path.join(a.data, 'runs'), backend='real',
                               student_socket=a.student_socket or None, probe_port=a.port)
    os.makedirs(os.path.join(a.data, 'runs'), exist_ok=True)
    store = MapStore(a.data)
    mission = Mission(store, ros, runner, budget_s=a.budget, journal_dir=os.path.join(a.data, 'journal'))
    mission.map_pending = bool(store.active_record())    # after a (re)start: give the active map again, when it is safe
    srv = ThreadingHTTPServer((a.bind, a.port), make_handler(mission, set(a.origin)))
    def note(text):
        """To the service journal and to <data>/journal/server_YYYYMMDD.log (the checks read that file)."""
        print(text, flush=True)
        try:
            os.makedirs(os.path.join(a.data, 'journal'), exist_ok=True)
            with open(os.path.join(a.data, 'journal', time.strftime('server_%Y%m%d.log')), 'a', encoding='utf-8') as f:
                f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), text))
        except OSError as e:
            print('cannot write the server log: %r' % (e,), flush=True)

    note('mission server %s on %s:%d (%s), data %s, origins %s, ROS_DOMAIN_ID=%s, pid %d' % (
        __version__, a.bind, a.port, 'FAKE' if a.fake else 'REAL', a.data, sorted(a.origin),
        os.environ.get('ROS_DOMAIN_ID', '(not set)'), os.getpid()))

    # 0.3.0: flight records. Settings: <data>/flights_settings.json (numbers only; none or a bad one = the defaults)
    import socket
    from bb_mission import flights as flights_mod
    runs = os.path.join(a.data, 'runs')
    fl = flights_mod.Flights(a.data, runs, ros, running=runner.running,
                             settings=flights_mod.load_settings(os.path.join(a.data, 'flights_settings.json'), note),
                             drone=socket.gethostname(), note=note,
                             ulog=flights_mod.UlogFtp(ros, os.path.join(runs, '.ulog_taken.json'), note),
                             journal_dir=os.path.join(a.data, 'journal'))
    runner.flights = fl
    mission.flights = fl
    n_open = fl.recover()
    free, total = fl.space()
    note('flight records: %d folder(s) are closed now after the restart; free %s of %s MiB; clean below %d, no start below %d MiB' % (
        n_open, '?' if free is None else free // flights_mod.MIB, '?' if total is None else total // flights_mod.MIB,
        fl.s['free_clean_below'] // flights_mod.MIB, fl.s['free_refuse_start_below'] // flights_mod.MIB))

    def first_look():                                    # after the port listens: the control connect needs it
        time.sleep(1.0)
        problem = runner.sandbox_problem()
        note('student sandbox: %s' % ('OK (another user, no network)' if problem is None and a.student_socket
                                      else problem or 'not used (fake drone, PC only)'))
    threading.Thread(target=first_look, daemon=True).start()

    def map_keeper():
        last = None
        while True:
            try:
                did = mission.keep_map()
            except Exception as e:                       # never let the keeper die
                did = 'error %r' % (e,)
            if did != last and did != 'idle':
                note('active map: %s' % {'published': 'given to the detector',
                                         'no_detector': 'NOT given: no detector that can answer (/aruco_detect/map_status)',
                                         'wait': 'NOT given yet: the drone is armed, its state is unknown, or a run is on',
                                         'busy': 'NOT given yet: another command'}.get(did, did))
            last = did
            time.sleep(1.0)
    threading.Thread(target=map_keeper, daemon=True).start()

    # review 23.11, C1: systemctl stop / restart / shutdown sends SIGTERM. Before, this process died
    # at once and the broker died with it (broken pipe) with the drone in the air. Now: no new start,
    # a running program is stopped like STOP (the broker lands), and only then the server leaves.
    def bye():
        note('stop signal: no new start; a running program is landed first')
        mission.closing = True
        try:
            if runner.running():
                runner.stop(soft_s=75.0, term_s=5.0)
            finish_last_run(runner)
        except Exception as e:
            note('stop signal: %r' % (e,))
        note('mission server leaves')
        srv.shutdown()

    def on_signal(signum, frame):
        if not mission.closing:
            mission.closing = True
            threading.Thread(target=bye, daemon=True).start()
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    srv.serve_forever()
    closer = getattr(ros, 'close', None)                 # 0.3.1, B-12
    if closer is not None:
        closer()


if __name__ == '__main__':
    main()
