"""Start and stop one student program in its own process (17.11.2026).

Review 17.11, item 3: a program that never returns must not hang the drone side.
So the program runs in its own process (broker.py -> student_stub.py, `python3 -I`) with:
  * RLIMIT_CPU  = budget + 60 s of CPU time for the program (the kernel kills an endless loop)
  * a wall-clock limit = budget + 90 s (then Stop)
  * Stop = SIGINT (the student layer lands at the next call), after 15 s SIGTERM,
    after 5 more s SIGKILL; then simple_offboard's script lease lands the drone
    (r2j T25) if it is still in OFFBOARD.
  * student_socket (23.11): on the drone the program runs behind the sandbox door
    (sandbox.py: a user of its own, no network); None = a plain child, PC tests only --
    the broker refuses the real drone without it.
  * for the analysis after a flight every run keeps its folder: program.py, map.json,
    meta.json (who, when, which program and map), events.jsonl (every message with the
    wall-clock time), stderr.txt. Nothing is deleted.
  * m3 (25.11.2026, the owner: "the flight is over only when it is over"): the `end` is ALWAYS the
    last record of events.jsonl. Three things together: records are written one at a time, so the
    order in the file is the order of `seq`; the end waits for the "STOP: landing" line of a Stop
    that has sent its signal (Stop still signals first, C2), at most STOP_NOTE_WAIT_S; and a
    message that comes after the end is not recorded (it goes to the server's stderr). The same for a
    message of an EARLIER run: it can neither get into the next run's record nor end that run.
    And a run is "running" until the end is recorded: no new start before that (review 25.11, С2).
Linux only (resource, signals): the drone and WSL.
"""
import json
import os
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FILE_CAP = 32 * 1024 * 1024         # bytes of events.jsonl per run (review 23.11, M1)
STOP_NOTE_WAIT_S = 5.0              # m3: how long the end waits for the "STOP: landing" line of a Stop in progress
LATE_NOTES = 20                     # m3: messages after the end that are named in the server's stderr, per run


class MissionRunner:
    def __init__(self, runs_dir, backend='fake', dev_path='', speedup=5.0, camera='drone', student_socket=None,
                 probe_port=0, python=None, max_events=4000, fake_quirks=''):
        self.runs_dir = runs_dir
        self.backend = backend
        self.dev_path = dev_path
        self.speedup = speedup
        self.camera = camera
        self.student_socket = student_socket
        self.fake_quirks = fake_quirks          # tests only: the fake drone behaves like drone.py (prints, blocks, exits)
        self.probe_port = int(probe_port or 0)
        self._sandbox = (0.0, None)             # (monotonic time of the last look, problem text or None)
        self._probe_lock = threading.Lock()     # one look at the sandbox at a time (the door takes 4 connections)
        self.file_bytes = 0
        self.write_errors = 0
        self.python = python or sys.executable
        self.max_events = max_events
        self.lock = threading.Lock()
        self._wlock = threading.Lock()          # m3: one record at a time (memory and file together)
        self._stop_noted = threading.Event()    # m3: cleared while a Stop owes its "STOP: landing" line
        self._stop_noted.set()
        self.stop_note_wait_s = STOP_NOTE_WAIT_S
        self.flights = None                     # 0.3.0: flights.Flights (names the run folder, closes it after the end)
        self.late = 0                           # m3: messages that came after the end of this run (not recorded)
        self.strangers = 0                      # review 25.11, Н2: messages of an EARLIER run refused during this one
        self._late_told = (0, 0)                # Н2: the two counts as they were last written to the server's stderr
        self._reader = None                    # m3: the thread that reads the broker's lines of this run
        self.proc = None
        self.events = []
        self.seq = 0
        self.last_pos = None
        self.end = None
        self.pilot = None           # 0.3.0: the mode, once the broker of this run said that the pilot flies
        self.ended_at = None        # 0.3.0: time.monotonic() of the end record of the last run
        self.run_dir = None
        self.started_at = None

    def _flights_call(self, what, *args):
        """0.3.0: the flight records are told, never asked: whatever happens in there cannot break a start,
        a Stop or the end of a run."""
        if self.flights is None:
            return None
        try:
            return getattr(self.flights, what)(*args)
        except Exception as e:
            sys.stderr.write('[mission] flight records, %s: %r\n' % (what, e))
            return None

    def running(self):
        # m3 (review С2): a run is on until its record is finished -- the process is alive, or the thread
        # that reads its last lines has not written the end yet. No new start before that.
        return (self.proc is not None and self.proc.poll() is None) or (self._reader is not None and self._reader.is_alive())

    def sandbox_problem(self, max_age_s=30.0):
        """None if programs can run (PC: no sandbox asked; drone: the sandbox answered and is a
        sandbox), else the text for the person. One look per max_age_s; the proxy checks again
        at every start anyway."""
        if not self.student_socket:
            return None if self.backend == 'fake' else 'the student sandbox is not set up on this drone'
        with self._probe_lock:
            with self.lock:
                at, problem = self._sandbox
            if at and time.monotonic() - at < max_age_s:
                return problem
            from bb_mission import sandbox
            problems, _hello = sandbox.probe(self.student_socket, self.probe_port)
            problem = '; '.join(problems) if problems else None
            with self.lock:
                self._sandbox = (time.monotonic(), problem)
            return problem

    def _add(self, msg, proc=None):
        # m3: one record at a time, so the order in events.jsonl is the order of seq. status() does not
        # take this lock: a slow disk does not hold up the answers to the app.
        # proc: the process the message belongs to (the reader, Stop and the wall clock say theirs).
        with self._wlock:
            self._record(msg, proc)

    def _record(self, msg, proc=None):
        with self.lock:
            # m3: the end is the last record of a run; and a thread of an EARLIER run (its process is not
            # the current one) can neither write into this run nor end it
            stranger = proc is not None and proc is not self.proc
            late = self.end is not None or stranger
            if late:
                if stranger:                    # Н2: not this run's message -- counted apart, not as "after its end"
                    self.strangers += 1
                else:
                    self.late += 1
                n_late = self.late + self.strangers
            else:
                self.seq += 1
                msg['seq'] = self.seq
                msg['wall'] = round(time.time(), 3)
                if msg.get('type') == 'pos':
                    self.last_pos = msg
                elif msg.get('type') == 'end':
                    self.end = msg
                    self.ended_at = time.monotonic()
                if msg.get('pilot'):                    # 0.3.0: an event or the end of the broker says who flies
                    self.pilot = str(msg['pilot'])[:40]
                self.events.append(msg)
                if len(self.events) > self.max_events:
                    self.events = self.events[-self.max_events:]
        if late:
            if n_late <= LATE_NOTES:
                sys.stderr.write('[mission] after the end of the run (or from an earlier run), not recorded: %s\n'
                                 % (json.dumps(msg, ensure_ascii=False, default=str)[:300],))
            elif n_late == LATE_NOTES + 1:
                sys.stderr.write('[mission] more messages after the end of the run: only counted from here on\n')
            return
        # review 23.11, C2: the record on disk must never take the reader thread or STOP with it
        # (the end is written past the cap: it is the last record of the file whatever came before)
        if self.run_dir and (self.file_bytes <= FILE_CAP or msg.get('type') == 'end'):
            try:
                line = json.dumps(msg, ensure_ascii=False, default=str) + '\n'
                with open(os.path.join(self.run_dir, 'events.jsonl'), 'a', encoding='utf-8', errors='replace') as f:
                    f.write(line)
                self.file_bytes += len(line)
            except Exception as e:
                self.write_errors += 1
                if self.write_errors == 1:
                    sys.stderr.write('[mission] cannot write events.jsonl (%r): the run goes on, events stay in memory\n' % (e,))

    def _late_note(self):
        """Call under self.lock. The line with the two counts of this run, or None if it was written already."""
        if (self.late, self.strangers) == self._late_told:
            return None
        self._late_told = (self.late, self.strangers)
        return ('[mission] run %s: %d message(s) came after its end and were not recorded; '
                '%d message(s) of an earlier run were refused\n'
                % (os.path.basename(self.run_dir or '?'), self.late, self.strangers))

    def tell_late(self):
        """Review 25.11, Н2: the counts go to the server's stderr when the reader of a run has finished, before
        the next start and when the server leaves. The line is written OUTSIDE self.lock: status() needs that
        lock, and an output of the service that stalls must not stall the answers to the app."""
        with self.lock:
            note = self._late_note()
        if note:
            sys.stderr.write(note)

    def start(self, program, map_json, budget_s=300.0, start_marker=0, start_radius=0.35, cpu_s=None, wall_s=None,
              expected_sha='', meta=None):
        with self.lock:
            if self.running():                  # m3: also while the record of the last run is being finished
                raise RuntimeError('a mission is already running')
            note = self._late_note()            # of the run before this one; written below, outside the lock (Н2)
            self.proc = None                    # m3: from here on a thread of the earlier run is a stranger
            self.events, self.seq, self.last_pos, self.end = [], 0, None, None
            self.pilot, self.ended_at = None, None      # 0.3.0: the broker's word that the pilot flies; when the run ended
            self.file_bytes, self.write_errors, self.late = 0, 0, 0
            self.strangers, self._late_told = 0, (0, 0)
        if note:
            # review 26.11, П7: in a thread of its own. The server calls start() under ITS lock, and a Stop of
            # the app waits for that lock: an output of the service that stalls must not hold either of them.
            threading.Thread(target=sys.stderr.write, args=(note,), daemon=True).start()
        stamp = time.strftime('%Y%m%d_%H%M%S')
        name = self._flights_call('new_name', program)      # 0.3.0: the folder is named by the flight's ID
        self.run_dir = os.path.join(self.runs_dir, name or 'run_' + stamp)
        os.makedirs(self.run_dir, exist_ok=False)
        self._flights_call('started', self.run_dir)
        prog = os.path.join(self.run_dir, 'program.py')
        mapf = os.path.join(self.run_dir, 'map.json')
        with open(prog, 'w', encoding='utf-8') as f:
            f.write(program)
        with open(mapf, 'w', encoding='utf-8') as f:
            f.write(map_json)
        record = {'run': os.path.basename(self.run_dir), 'started_wall': round(time.time(), 3),
                  'started_local': time.strftime('%Y-%m-%d %H:%M:%S %z'), 'backend': self.backend,
                  'budget_s': float(budget_s), 'start_marker': int(start_marker), 'start_radius': float(start_radius),
                  'expected_map_sha': expected_sha, 'sandbox': bool(self.student_socket)}
        record.update(meta or {})
        with open(os.path.join(self.run_dir, 'meta.json'), 'w', encoding='utf-8') as f:
            json.dump(record, f, ensure_ascii=False, indent=1, default=str)
        # the BROKER (trusted, drone stack environment, no -I) runs the student's program in its own
        # child with limits (review #2, item 1); cpu_s is the STUDENT's CPU limit
        cmd = [self.python, os.path.join(HERE, 'broker.py'), '--program', prog, '--map', mapf,
               '--backend', self.backend, '--budget', str(float(budget_s)), '--camera', self.camera,
               '--start-marker', str(int(start_marker)), '--start-radius', str(float(start_radius)),
               '--expected-sha', expected_sha]
        if cpu_s:
            cmd += ['--student-cpu', str(int(cpu_s))]
        if self.backend == 'fake':
            cmd += ['--dev-path', self.dev_path, '--speedup', str(self.speedup)]
            if self.fake_quirks:
                cmd += ['--fake-quirks', self.fake_quirks]
        if self.student_socket:
            cmd += ['--student-isolated', '--student-socket', self.student_socket, '--probe-port', str(self.probe_port)]

        def limits():
            os.setsid()                     # own process group: Stop reaches the broker, not the server
            # review 25.11, С1: a Stop in the first milliseconds was lost inside the start of Python (it took
            # the signal as a KeyboardInterrupt, printed it and went on: the program flew). So the two stop
            # signals WAIT (blocked, the mask goes through exec) until broker.py has its handlers and opens them.
            signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})

        err = open(os.path.join(self.run_dir, 'stderr.txt'), 'w')
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, stdin=subprocess.DEVNULL,
                                         preexec_fn=limits, text=True, encoding='utf-8', errors='replace')
        finally:
            err.close()                     # the child keeps its own copy of the descriptor
        self.started_at = time.monotonic()
        self._reader = threading.Thread(target=self._read, args=(self.proc,), daemon=True)
        self._reader.start()
        threading.Thread(target=self._wall, args=(self.proc, float(wall_s) if wall_s else float(budget_s) + 90.0), daemon=True).start()
        self._add({'type': 'started', 'run': os.path.basename(self.run_dir)})
        return os.path.basename(self.run_dir)

    def _read(self, proc):
        with proc.stdout:
            while True:
                try:                            # review 23.11, C2: this thread survives any single message
                    line = proc.stdout.readline()
                    if not line:
                        break
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        msg = {'type': 'log', 'text': line[:500]}
                    if isinstance(msg, dict):
                        if msg.get('type') == 'end':
                            self._wait_for_stop_note()
                        self._add(msg, proc)
                except Exception as e:
                    sys.stderr.write('[mission] reader: %r\n' % (e,))
                    if proc.poll() is not None:
                        break
        code = proc.wait()
        if self.end is None:
            self._wait_for_stop_note()
            self._add({'type': 'end', 'ok': False, 'reason': 'the program process ended (code %s)' % code}, proc)
        if proc is self.proc:
            self.tell_late()                    # Н2: the counts of this run, without waiting for the next start
            # 0.3.0: the record is complete -> the flight folder is closed by the collector (its own thread).
            # Told from THIS thread, so the runner is still "running" until the hand-over is made.
            self._flights_call('finished', self.run_dir)

    def _wait_for_stop_note(self):
        """m3: called before the end is recorded. A Stop sends its signal first and writes "STOP: landing"
        after it (C2); the end waits for that line, so it stays the last record. Not for ever: a Stop that
        hangs must not lose the end."""
        if not self._stop_noted.wait(self.stop_note_wait_s):
            sys.stderr.write('[mission] "STOP: landing" was not recorded within %.1f s: the end is recorded without waiting longer\n'
                             % self.stop_note_wait_s)

    def _wall(self, proc, limit):
        t0 = time.monotonic()
        while proc.poll() is None:
            if time.monotonic() - t0 > limit:
                # m3 (review м2): like a Stop of the app -- the signal first, the record after it (C2)
                self.stop(why='the program has run longer than %.0f s — stopping' % limit)
                return
            time.sleep(0.5)

    def stop(self, soft_s=15.0, term_s=5.0, why=None, note=None):
        """Stop is always allowed. Returns what was done. why: the wall clock's reason, recorded after the signal.
        note (0.3.0): the text of the stop record when it is not "STOP: landing" -- the server knows the pilot flies."""
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return 'nothing to stop'
        steps = [(signal.SIGINT, soft_s), (signal.SIGTERM, term_s), (signal.SIGKILL, 2.0)]
        told = False
        self._stop_noted.clear()                  # m3: in memory only, nothing here can delay the signal
        try:
            for sig, wait in steps:
                try:
                    os.killpg(proc.pid, sig)          # review 23.11, C2: the signal first, the record after
                except ProcessLookupError:
                    break
                if not told:
                    told = True
                    if why:
                        self._add({'type': 'event', 'level': 'error', 'text': why, 'line': 0}, proc)
                    self._add({'type': 'event', 'level': 'warn', 'text': note or 'STOP: landing', 'line': 0}, proc)
                    self._stop_noted.set()            # m3: the end may be recorded now
                t0 = time.monotonic()
                while time.monotonic() - t0 < wait and proc.poll() is None:
                    time.sleep(0.1)
                if proc.poll() is not None:
                    return 'stopped (%s)' % signal.Signals(sig).name
            return 'stopped (SIGKILL)'
        finally:
            self._stop_noted.set()                # m3: whatever happened in here, the end does not wait any more

    def status(self, since=0):
        with self.lock:
            ev = [e for e in self.events if e['seq'] > since]
            return {'running': self.running(), 'run': os.path.basename(self.run_dir) if self.run_dir else None,
                    'events': ev[-500:], 'last_seq': self.seq, 'pos': self.last_pos, 'end': self.end,
                    'pilot': self.pilot}
