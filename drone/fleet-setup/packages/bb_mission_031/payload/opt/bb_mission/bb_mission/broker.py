#!/usr/bin/env python3
"""The BROKER: the trusted process between a student program and the drone (17.11.2026).

Independent review #2, item 1: guards inside the student's process can be reached
with plain Python (generator frames). So:
  * this process holds drone.py (RealBackend) or the fake drone, and the guards
    (StudentDrone); it runs with the drone stack's environment (rclpy), no -I;
  * the student program runs in a CHILD (student_stub.py, `python3 -I`, own session,
    CPU / memory / open-file limits, killed when this process dies) and can only send
    JSON requests {fn, args, kw}; names outside STUDENT_API are refused here;
  * a watchdog thread raises the stop flag on Stop, the time budget, lost vision and a
    detector map that is not the active one -- also while the student only computes or
    sleeps (review #2, item 3); the main loop then lands and kills the child.
Messages to the mission runner: JSON lines on stdout (same as before).

    broker.py --program F --map F --backend fake|real --budget S [--expected-sha SHA]
              [--dev-path DIR --speedup K] [--camera NAME] [--start-marker N --start-radius R]
"""
import argparse
import json
import math
import os
import queue
import secrets
import select
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from bb_mission import bbmap, codecheck  # noqa: E402
from bb_mission.guards import ProgramStopped, battery_low  # noqa: E402
from bb_mission.backends import land_anyway, pilot_mode, who_flies  # noqa: E402
from bb_mission.sandbox import child_limits, write_all  # noqa: E402
from bb_mission.student_drone import StudentDrone  # noqa: E402

LOG_CAP = 256 * 1024        # bytes of student print() kept (review #2: a print flood fills the Pi)
ERR_CAP = 64 * 1024


OUT_TEXT_CAP = 4 * 1024 * 1024      # bytes of events and prints one run may send (review 23.11, M1)
REPLY_DEADLINE_S = 0.5              # second review N3, third review r1: an honest stub never has more than one
#                                     unread reply; one reply may wait a moment (a pipe shrunk to one page), not more
READ_LIMIT = 256 * 1024             # third review R2: no more is read from a pipe while this much waits unhandled
LINES_PER_PASS = 50                 # request lines handled before the loop looks at STOP and the guards again
ERROR_RESERVE = 200                 # error events still sent after the cap (the guards' and the landing's own)
QUEUE_SOFT = 4000                   # lines waiting for the server; beyond it prints and positions are dropped
DETECTOR_WAIT_S = 5.0               # 0.3.1, B-01: how long the preflight waits for the detector's map answer
STOPPED_GRACE_S = 5.0               # after a landing by a guard the program may end by itself this long


class Out:
    """Messages to the mission server (JSON lines on stdout). Review 23.11, C1-C3: reporting must
    never stop the process that lands the drone. So: a bounded queue and a writer thread --
    put() never raises and never waits; when the server's pipe is gone (`broken`), the lines go
    to <run folder>/events_after_server_loss.jsonl and the watchdog lands."""

    def __init__(self, chan=None):
        self.q = queue.Queue()                  # put() bounds it itself: see QUEUE_SOFT
        self.chan = chan                        # a private copy of the pipe to the server (see main), or None in tests
        self.broken = False
        self.dropped = 0
        self.text_bytes = 0
        self.late_errors = 0
        self.fallback = None
        self.fallback_bytes = 0
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def put(self, msg):
        try:
            try:
                line = json.dumps(msg, ensure_ascii=False, allow_nan=False, default=str)
            except ValueError:
                line = json.dumps(json.loads(json.dumps(msg, default=str), parse_constant=lambda c: None), ensure_ascii=False)
            if msg.get('type') in ('event', 'log'):
                self.text_bytes += len(line)
                if self.text_bytes > OUT_TEXT_CAP:
                    if self.text_bytes - len(line) <= OUT_TEXT_CAP:
                        line = json.dumps({'type': 'event', 't': msg.get('t', 0), 'level': 'warn', 'line': 0,
                                           'text': 'too many messages — further events and prints of this run are not kept'})
                    elif msg.get('level') in ('error', 'warn') and self.late_errors < ERROR_RESERVE:
                        self.late_errors += 1   # n4: what a guard or the landing says still gets through
                    else:
                        self.dropped += 1
                        return
            if msg.get('type') in ('log', 'pos') and self.q.qsize() >= QUEUE_SOFT:
                self.dropped += 1               # the writer is behind: prints and positions go first
                return
            self.q.put_nowait(line)             # events, preflight, end: always (their size is capped above)
        except Exception:                       # anything at all: drop, never raise
            self.dropped += 1

    def _run(self):
        while True:
            line = self.q.get()
            if line is None:
                return
            if not self.broken:
                try:
                    if self.chan is not None:
                        data = (line + '\n').encode('utf-8', 'replace')    # n1: no text can make this fail
                        while data:
                            data = data[os.write(self.chan, data):]
                    else:
                        sys.stdout.write(line.encode('utf-8', 'replace').decode('utf-8') + '\n')
                        sys.stdout.flush()
                    continue
                except (OSError, ValueError):   # the pipe is gone (ValueError: a closed file); nothing else means that
                    self.broken = True
                except Exception:
                    self.dropped += 1
                    continue
            try:
                if self.fallback and self.fallback_bytes < OUT_TEXT_CAP:
                    with open(self.fallback, 'a', encoding='utf-8') as f:
                        f.write(line + '\n')
                    self.fallback_bytes += len(line) + 1
            except Exception:
                pass

    def close(self, timeout=3.0):
        self.q.put(None)
        self.thread.join(timeout)


OUT = None


def emit(msg):
    if OUT is not None:
        OUT.put(msg)


def jsonable(v):
    if isinstance(v, tuple):
        return [jsonable(x)[0] for x in v], True
    if isinstance(v, float) and not math.isfinite(v):
        return None, False
    if v is None or isinstance(v, (bool, int, float, str)):
        return v, False
    if isinstance(v, list):
        return [jsonable(x)[0] for x in v], False
    return str(v), False


STUDENT_STUB = os.path.join(HERE, 'student_stub.py')      # the program runs in this child (PC, fake drone)
STUDENT_PROXY = os.path.join(HERE, 'student_proxy.py')    # ... or behind the sandbox door (the drone)


def main(argv=None):
    global OUT
    chan = None
    if sys.stdout is sys.__stdout__:
        # Second review 23.11, N1. As a real process, stdout is the pipe to the mission server, and
        # drone.py (60 print() calls) and rclpy write to stdout too: a print to a dead pipe raised
        # inside safe_land and took the landing with it. So the JSON lines get a private copy of
        # that pipe, and descriptor 1 is pointed at stderr (the run's stderr.txt): nothing anybody
        # prints can break or mix into the channel. (Tests call main() with stdout replaced: no change.)
        try:
            sys.stdout.flush()
            chan = os.dup(1)
            os.dup2(2, 1)
        except OSError:
            chan = None
    OUT = Out(chan)
    try:
        return run(argv)
    except Exception as e:
        # 0.3.1 (audit 15.12, B-02): an exception that escaped the main loop used to end this process before its
        # landing block; only the script lease of simple_offboard landed the drone. Now: land, kill, report.
        return crash_landing(e)
    finally:
        OUT.close()


LIVE = {'backend': None, 'child': None, 'speed': 0.5}   # 0.3.1: what crash_landing needs (set by run)


def crash_landing(e):
    """0.3.1 (B-02): never raises. Lands an armed drone (pilot wins: land_anyway decides), kills the program."""
    b, child = LIVE['backend'], LIVE['child']
    mode = None
    if b is not None:
        try:
            mode = land_anyway(b, LIVE['speed'])
        except BaseException:
            pass
    if child is not None:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except BaseException:
            pass
    reason = 'broker error: %s: %s' % (type(e).__name__, str(e)[:200])
    if mode:
        reason += '; %s has the drone (mode=%s)' % (who_flies(mode), mode)
    try:
        emit({'type': 'end', 'ok': False, 'reason': reason, 'armed': armed_or_none(b) if b is not None else None})
    except BaseException:
        pass
    return 1


def run(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--program', required=True)
    ap.add_argument('--map', required=True)
    ap.add_argument('--backend', choices=('fake', 'real'), default='fake')
    ap.add_argument('--budget', type=float, default=300.0)
    ap.add_argument('--expected-sha', default='')
    ap.add_argument('--dev-path', default='')
    ap.add_argument('--speedup', type=float, default=5.0)
    ap.add_argument('--camera', default='drone')
    ap.add_argument('--start-marker', type=int, default=0)
    ap.add_argument('--start-radius', type=float, default=0.35)
    ap.add_argument('--student-cpu', type=int, default=0)
    ap.add_argument('--fake-detector-sha', default='', help='tests only: what the fake detector answers')
    ap.add_argument('--fake-voltage', type=float, default=0.0, help='tests only: PX4 voltage of the fake drone')
    ap.add_argument('--fake-quirks', default='', help='tests only: print,exit,slow_stable -- the fake drone behaves like drone.py; '
                                                      'pilot:at=12;mode=POSCTL;hb=0.9;stop=0.3 -- a pilot takes over (0.3.0)')
    ap.add_argument('--student-isolated', action='store_true',
                    help='run the program behind the sandbox door (--student-socket): a separate user WITHOUT network')
    ap.add_argument('--student-socket', default='', help='the sandbox door, /run/bb-mission/student.sock on the drone')
    ap.add_argument('--probe-port', type=int, default=0, help='a port that listens on 127.0.0.1 outside the sandbox (the mission server)')
    a = ap.parse_args(argv)
    LIVE.update(backend=None, child=None, speed=0.5)     # 0.3.1: nothing of an earlier run (tests run main() twice)
    OUT.fallback = os.path.join(os.path.dirname(os.path.abspath(a.program)), 'events_after_server_loss.jsonl')
    parent = os.getppid()
    if a.backend == 'real' and not (a.student_isolated and a.student_socket and a.probe_port):
        # Fail closed (review #2): without OS isolation a student program can open a socket to
        # rosbridge / MAVROS on localhost and command the flight controller directly.
        emit({'type': 'end', 'ok': False, 'armed': False,
              'reason': 'the student program is not isolated (a separate user without network) — start on the drone refused'})
        return 5

    with open(a.program, encoding='utf-8') as f:
        source = f.read()
    with open(a.map, encoding='utf-8') as f:
        mp = bbmap.from_json(f.read())
    chk = codecheck.check(source)
    if not chk['ok']:
        emit({'type': 'end', 'ok': False, 'reason': 'the code check failed', 'check': chk, 'armed': False})
        return 2

    if a.backend == 'fake':
        sys.path.insert(0, a.dev_path)
        from bb_mission.backends import FakeBackend
        from bbflight import coverage
        backend = FakeBackend(mp, coverage.camera(a.camera), speedup=a.speedup, report=emit)
        if a.fake_detector_sha:
            backend.fake_detector_sha = a.fake_detector_sha
        if a.fake_voltage:
            backend.fake_voltage = a.fake_voltage
        backend.quirks = {q for q in a.fake_quirks.split(',') if q}
        for q in backend.quirks:
            if q.startswith('pilot:'):
                backend.set_pilot(q[6:])
    else:                                                 # pragma: no cover -- the drone
        sys.path.insert(0, '/home/lb/ros2_ws/src/bumblebee/examples')
        import drone as real_drone
        from bb_mission.backends import RealBackend
        backend = RealBackend(real_drone)
    LIVE['backend'] = backend
    sd = StudentDrone(backend, mp, out=emit, limits={'time_budget_s': a.budget})
    LIVE['speed'] = sd.guard.lim['speed_max']
    expected = a.expected_sha or sd.sha

    stop = {'reason': None}

    def request_stop(reason):
        sd.order.setdefault('first', 'stop')              # review 25.11, Н1: the order mark (student_drone.takeoff)
        if stop['reason'] is None or (stop['reason'] == PILOT_STOP and reason != PILOT_STOP):
            stop['reason'] = reason                       # 0.3.0: a real stop request is named even when the
        backend.request_stop()                            # watchdog's "the pilot has control" was there first
        stamp_stop(stop, backend)                         # review 26.11, П4: after the request, never before it

    backend.interrupt_handler()
    signal.signal(signal.SIGINT, lambda s, f: request_stop('STOP'))
    signal.signal(signal.SIGTERM, lambda s, f: request_stop('STOP'))
    # review 25.11, С1: the mission server starts this process with the two stop signals blocked, so that a
    # Stop cannot get lost while Python starts. The handlers are there now: open them. A Stop that has been
    # waiting arrives at once -- then nothing has flown and nothing will: no check, no program.
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT, signal.SIGTERM})
    if stop['reason']:
        sd.event('warn', 'stopped by STOP before the program was started')
        order_note(sd, backend, stop)
        emit({'type': 'end', 'ok': False, 'reason': 'stopped: %s' % stop['reason'], 'armed': armed_or_none(backend)})
        return 1

    # preflight (read only)
    m0 = sd.ids.get(a.start_marker)
    problem = None
    waited = getattr(backend, 'wait_detector', None)
    answered = waited(DETECTOR_WAIT_S) if waited is not None else True    # 0.3.1, B-01
    if backend.detector_sha() != expected:
        if getattr(backend, 'init_error', ''):                             # 0.3.1, B-18
            problem = 'the drone software did not start (%s)' % backend.init_error
        elif not answered:
            problem = 'the detector did not answer about its map in %.0f s (is the drone stack running?)' % DETECTOR_WAIT_S
        else:
            problem = 'the detector works with another map (expected sha %s)' % expected[:12]
    elif m0 is None:
        problem = 'start marker %d is not in the map' % a.start_marker
    elif battery_low(backend.voltage(), sd.guard.lim):
        problem = 'battery: PX4 shows ≤ %.1f V — takeoff refused (charge it; check with the multimeter)' % sd.guard.lim['land_voltage_px4']
    elif a.backend == 'real' and not profile_ok(backend):
        problem = 'PX4 settings do not match the INDOOR_ARUCO_SLOW profile (read only; the owner sets them in QGC)'
    elif not (backend.check_aruco(10.0, 1) and backend.wait_stable(3.0, 0.15, 30.0)):
        problem = 'before takeoff the camera sees no marker or the position is not stable'
    else:
        p = backend.pos()
        d = math.hypot(p[0] - m0['x'], p[1] - m0['y']) if all(math.isfinite(v) for v in p[:2]) else float('inf')
        if d > a.start_radius:
            problem = ('before takeoff the drone is %.2f m from marker %d but must stand on it (≤ %.2f m): '
                       'the map does not match the floor or the drone stands in the wrong place' % (d, a.start_marker, a.start_radius))
    if problem:
        sd.event('error', problem)
        emit({'type': 'end', 'ok': False, 'reason': 'the pre-takeoff check failed', 'armed': armed_or_none(backend)})
        return 3
    emit({'type': 'preflight', 'ok': True, 'map_sha': sd.sha})

    # the student's process
    to_child_r, to_child_w = os.pipe()
    from_child_r, from_child_w = os.pipe()
    cpu = a.student_cpu or int(a.budget) + 60
    child_cmd = [sys.executable, '-I', '-B', '-u', STUDENT_STUB, '--program', a.program,
                 '--rpc-in', str(to_child_r), '--rpc-out', str(from_child_w)]
    nonce = secrets.token_hex(8)                          # marks the proxy's own reports on stderr
    if a.student_isolated:
        # 23.11: the program does not run in this user's process at all. The proxy checks the sandbox
        # (another user, no network) and refuses otherwise; the pipes and limits stay the same.
        child_cmd = [sys.executable, '-I', '-B', STUDENT_PROXY, '--program', a.program,
                     '--rpc-in', str(to_child_r), '--rpc-out', str(from_child_w),
                     '--socket', a.student_socket, '--probe-port', str(a.probe_port), '--cpu', str(cpu),
                     '--nonce', nonce]
    child = subprocess.Popen(
        child_cmd,
        pass_fds=(to_child_r, from_child_w), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, preexec_fn=child_limits(cpu))
    LIVE['child'] = child
    os.close(to_child_r)
    os.close(from_child_w)
    os.set_blocking(to_child_w, False)                    # replies never wait for the program (review 23.11, C3)

    # watchdog: only raises the flag; the main loop flies
    def watchdog():
        while child.poll() is None:
            try:
                if OUT.broken or os.getppid() != parent:  # review 23.11, C1: nobody can press STOP any more
                    request_stop('the mission server is gone')
                elif sd.guard.over_budget(backend.now()):
                    request_stop('time guard: more than %.0f s' % sd.guard.lim['time_budget_s'])
                elif sd.vision_lost():
                    request_stop('vision guard: no markers for %.0f s' % sd.guard.lim['vision_timeout_s'])
                elif pilot_mode(backend):
                    # 0.3.0, pilot wins: the program is over. Only the flag is raised here; the main loop then
                    # finds the pilot again (land_and_kill) and commands nothing.
                    request_stop(PILOT_STOP)
                elif backend.armed() and backend.detector_sha() != expected:
                    request_stop('the detector changed its map in flight')
                elif backend.armed() and battery_low(backend.voltage(), sd.guard.lim):
                    request_stop('battery: PX4 shows ≤ %.1f V — landing (PX4 reads high)' % sd.guard.lim['land_voltage_px4'])
            except Exception:
                pass
            time.sleep(0.2)
    threading.Thread(target=watchdog, daemon=True).start()

    bufs = {from_child_r: b'', child.stdout.fileno(): b'', child.stderr.fileno(): b''}
    log_bytes, err_text, log_capped = 0, '', False
    open_fds = set(bufs)

    def kill_program():
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def land_and_kill(reason):
        # review 23.11, C1: act first, report after
        # 0.3.0, pilot wins: the pilot (or a failsafe) flies -- land_anyway sends NOTHING and says so; the
        # program is ended all the same, and the record says who has the drone.
        first = not sd.guard.stopped
        sd.guard.stopped = True
        mode = None
        try:
            mode = land_anyway(backend, sd.guard.lim['speed_max'])
        finally:
            kill_program()
            if mode:
                sd.pilot_took(mode, '' if reason == PILOT_STOP else reason)
            elif first:
                sd.event('error', reason + ' — landing')

    last_pos = 0.0
    stopped_at = None
    at_eof = set()
    while open_fds:
        if stop['reason'] and not sd.guard.stopped:
            land_and_kill(stop['reason'])
        if sd.guard.stopped and child.poll() is None:     # a guard landed inside a command: the program is over
            if stopped_at is None:
                stopped_at = time.monotonic()
            elif time.monotonic() - stopped_at > STOPPED_GRACE_S:
                kill_program()
        if a.backend == 'real' and time.monotonic() - last_pos > 0.5:   # live position for the GCS (main thread)
            last_pos = time.monotonic()
            try:
                p = backend.pos()
                n, _age = backend.markers()
                emit({'type': 'pos', 't': round(backend.now(), 2), 'x': p[0], 'y': p[1], 'z': p[2], 'markers': n,
                      'armed': int(backend.armed()), 'vis_age': round(float(backend.vision_age()), 2)})
            except Exception:
                pass
        # second review, N3: a bounded number of lines per pass, and STOP is looked at after every
        # request -- a flood of requests can no longer keep this thread away from the landing
        if stop['reason']:
            # third review R2: the program is killed; its unhandled requests and prints are of no use.
            # Drop them and only read the pipes to their end (stderr is kept: it holds the program's error).
            bufs[from_child_r] = b''
            bufs[child.stdout.fileno()] = b''
        waiting = [fd for fd in open_fds if b'\n' in bufs[fd]]
        readable = [fd for fd in open_fds if fd not in at_eof and len(bufs[fd]) < READ_LIMIT]
        ready, _, _ = select.select(readable, [], [], 0.0 if waiting else 0.2)
        for fd in set(ready) | set(waiting):
            if fd in ready:
                chunk = os.read(fd, 65536)
                if not chunk:
                    at_eof.add(fd)
                elif stop['reason'] and fd != child.stderr.fileno():
                    pass                                   # read and dropped (R2)
                else:
                    bufs[fd] += chunk
            done, start, buf = 0, 0, bufs[fd]
            while done < LINES_PER_PASS:
                end_i = buf.find(b'\n', start)            # R2: an index, not a split that copies the buffer per line
                if end_i < 0:
                    break
                done += 1
                raw, start = buf[start:end_i], end_i + 1
                line = raw.decode('utf-8', 'replace')
                if fd == from_child_r:
                    if stop['reason']:
                        start = len(buf)                   # nothing more is answered
                        break
                    reply = handle(sd, line, stop)
                    if not write_all(to_child_w, (json.dumps(reply, ensure_ascii=True) + '\n').encode('ascii'), REPLY_DEADLINE_S):
                        request_stop('the program does not take the replies of the drone')
                    if stop['reason']:
                        if not sd.guard.stopped:
                            land_and_kill(stop['reason'])
                        kill_program()                    # also when a guard had landed already: never wait twice
                elif fd == child.stdout.fileno():
                    log_bytes += len(raw) + 1              # R2: empty lines count too
                    if log_bytes <= LOG_CAP:
                        sd.say(line[:500])
                    elif not log_capped:
                        log_capped = True
                        sd.event('warn', 'the program prints too much — further output is not kept')
                elif len(err_text) < ERR_CAP:
                    err_text += line + '\n'
            bufs[fd] = buf[start:] if fd in bufs and bufs[fd] is buf else bufs[fd]
            if len(bufs[fd]) >= READ_LIMIT and b'\n' not in bufs[fd]:    # a "line" without an end: drop it (review 4: same limit as reading)
                bufs[fd] = b''
            if fd in at_eof and b'\n' not in bufs[fd]:
                open_fds.discard(fd)
    code = child.wait()
    LIVE['child'] = None                                  # 0.3.1: reaped -- its pid may belong to another process now
    try:
        os.close(to_child_w)
    except OSError:
        pass

    reason, ok, sandbox_failed = 'end of the program', code == 0, False
    for line in err_text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):                      # 0.3.1, B-02: '[1]' is JSON too
            continue
        if e.get('kind') == 'error':
            emit({'type': 'event', 't': round(backend.now(), 2), 'level': 'error',
                  'text': 'error: ' + str(e.get('text', ''))[:300], 'line': e.get('line', 0)})
            reason = 'error in the program'
        elif e.get('kind') == 'exit':
            reason = 'exit(%s)' % e.get('text', '')
        elif e.get('kind') == 'stopped':
            reason = 'stopped: %s' % e.get('text', '')
        elif e.get('kind') == 'sandbox' and a.student_isolated and e.get('nonce') == nonce:   # the proxy's own word, not the program's
            emit({'type': 'event', 't': round(backend.now(), 2), 'level': 'error',
                  'text': 'student sandbox: ' + str(e.get('text', ''))[:600], 'line': 0})
            reason, ok, sandbox_failed = 'the student sandbox refused or failed — the program did not run to its end', False, True
    if stop['reason'] and stop['reason'] != PILOT_STOP:
        reason, ok = 'stopped: %s' % stop['reason'], False
    elif sd.guard.stopped:                       # a guard landed, even if the program caught it (review #2, item 11)
        reason, ok = 'stopped by a guard', False
    elif sandbox_failed:
        ok = False
    elif code not in (0, 1, 3):
        reason, ok = 'the program process was ended (code %s): CPU limit, memory limit or an error' % code, False
    try:
        flying = bool(backend.armed())
    except BaseException:
        flying = True
    if flying:
        # 0.3.0, pilot wins: an armed drone at the end of the program is landed by the broker -- unless the
        # pilot (or a failsafe) flies it: seen before (sd.pilot), or land_anyway finds it now and sends nothing.
        mode = sd.pilot or land_anyway(backend, sd.guard.lim['speed_max'])
        if mode:
            sd.pilot_took(mode, 'the program ended')
        elif armed_or_none(backend) is False:
            sd.event('error', 'the program ended but the drone was in the air — the broker landed it')
            if ok:                                # third review r5: the app shows ok=false in red; say why
                reason = 'the program ended in the air — the broker landed the drone'
        else:                                     # 0.3.0: never "landed it" about a drone that is still armed
            sd.event('error', 'the program ended with the drone in the air; the broker asked for a landing, '
                              'and the drone is still armed — look at the drone')
            if ok:
                reason = 'the program ended in the air — the landing is not confirmed'
    if stop['reason'] and stop['reason'] != PILOT_STOP:
        order_note(sd, backend, stop)
    end = {'type': 'end', 'ok': ok and not flying, 'reason': reason, 'armed': armed_or_none(backend)}
    if sd.pilot:
        # 0.3.0: whatever else happened in this run, the drone was (or is) in the pilot's hands: that is the
        # result. A stop request that came as well is named after it.
        end['pilot'] = sd.pilot
        end['reason'] = PILOT_END % (who_flies(sd.pilot), sd.pilot)
        if stop['reason'] and stop['reason'] != PILOT_STOP:
            end['reason'] += '; stop request: %s' % stop['reason']
    emit(end)
    return 0 if end['ok'] else 1


def armed_or_none(backend):
    """For the end record (review 25.11, Н5): a drone that cannot say whether it is armed must not
    cost the run its end line. None = not known."""
    try:
        return bool(backend.armed())
    except BaseException:
        return None


# 0.3.0, pilot wins. The reason of a run that ended with the pilot's RC (or a PX4 failsafe) flying the drone.
PILOT_END = 'stopped by %s (mode=%s)'              # 'stopped by the pilot (mode=POSCTL)'
PILOT_STOP = 'the pilot has control'               # the watchdog's stop request (not a Stop of a person)

ORDER_STOP_FIRST = 'the stop came before the arming: this run did not arm the drone'
# review 26.11, П5: the mark is written when the takeoff command DECIDES to arm, not when the drone answers. It
# said "the arming was accepted" also for runs the drone never armed in (the drone itself refused, or the stop
# came between the decision and the request). Whether the drone was armed: the `armed` of the positions.
ORDER_ARMING_FIRST = 'the stop came after the takeoff command had decided to arm'
ORDER_STOP_AT = '; the broker got the stop at t=%.2f s'


def stamp_stop(stop, backend):
    """Review 26.11, П4: when the FIRST stop request came, on the clock of the `pos` records. It goes into the
    order mark line: how long the drone flew on after the stop can then be read from one process's records.
    Called from a signal handler too: it must never raise."""
    if 't' not in stop:
        try:
            stop['t'] = float(backend.stop_clock())
        except Exception:
            stop['t'] = None


def order_note(sd, backend, stop=None):
    """Review 25.11, Н1: one line per stopped run that says which came first IN THIS PROCESS, the stop
    or the decision to arm -- the order mark, not a time (the server's "STOP: landing" line is written by
    another process and proves nothing about the order here). A run that never decided to arm: the stop was
    first. Review 26.11, П4: and when the stop came (stamp_stop), if that is known."""
    try:
        t = round(backend.now(), 2)
    except BaseException:
        t = 0
    first = sd.order.setdefault('first', 'stop')
    text = ORDER_STOP_FIRST if first == 'stop' else ORDER_ARMING_FIRST
    at = (stop or {}).get('t')
    if isinstance(at, float) and math.isfinite(at):
        text += ORDER_STOP_AT % at
    emit({'type': 'event', 't': t, 'level': 'warn', 'line': 0, 'text': text})


def profile_ok(backend):
    try:
        matched, total, _problems = backend.check_flight_profile('INDOOR_ARUCO_SLOW')
        return total > 0 and matched == total
    except Exception:
        return False


def handle(sd, line, stop):
    """One request from the student process -> the reply (a dict)."""
    if stop['reason'] or sd.guard.stopped:
        return {'stop': stop['reason'] or 'the program was stopped by a guard'}
    try:
        req = json.loads(line)
        fn, args, kw = req['fn'], req.get('args') or [], req.get('kw') or {}
        if not isinstance(fn, str) or not isinstance(args, list) or not isinstance(kw, dict):
            raise ValueError('bad request')
        if any(not isinstance(k, str) or k.startswith('_') for k in kw):
            raise ValueError('bad argument names')
        line = req.get('line', 0)
        sd.cur_line = line if isinstance(line, int) and 0 <= line < 10 ** 6 else 0
        value, as_tuple = jsonable(sd.dispatch(fn, args, kw))
        return {'ok': value, 'tuple': as_tuple}
    except ProgramStopped as e:
        return {'stop': str(e)}
    except (ValueError, TypeError, RuntimeError, KeyError) as e:
        return {'err': type(e).__name__ if type(e).__name__ in ('ValueError', 'TypeError', 'RuntimeError') else 'ValueError',
                'msg': str(e)[:300]}
    except Exception as e:                                # never let a request kill the broker
        return {'err': 'RuntimeError', 'msg': 'broker error: %s' % type(e).__name__}
    except BaseException as e:
        # second review, N4: drone.py calls sys.exit() from inside its own functions (safe_land's
        # descent watch). That ends the program, not the broker: the main loop lands and reports.
        if stop['reason'] is None:
            stop['reason'] = 'drone.py gave up inside %s (%s)' % (str(locals().get('fn', '?'))[:30], type(e).__name__)
        stamp_stop(stop, sd.b)
        return {'stop': stop['reason']}


if __name__ == '__main__':
    sys.exit(main())
