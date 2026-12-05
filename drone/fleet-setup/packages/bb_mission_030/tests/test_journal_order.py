"""m3 (25.11.2026): the `end` is ALWAYS the last record of a run's events.jsonl. PC only (WSL).

The owner, 25.11: "the flight is over only when it is over". Before, Stop sent its signal and wrote
"STOP: landing" after it (review 1, C2 -- that order stays); a broker that landed and ended within that
moment had its end recorded first, and "STOP: landing" came after the end (about 1 run in 10).

  S1  Stop still sends the signal BEFORE it writes "STOP: landing" (C2 is not undone)
  D1  the end that arrives between the signal and the record waits for the record   (no timing luck:
      the record is held back on purpose)
  D2  a Stop that fails does not hold the end back
  D3  a Stop whose record hangs does not lose the end: it is recorded after the wait, and stays last
  D4  nothing is recorded after the end (not in the file, not in memory, not as the answer `end`)
  D5  two writers at once: the order in the file is the order of seq
  D1b the same when the broker is gone without an end line (the runner writes the end itself)
  D9  the end does not wait for the whole Stop, only for its record
  D10 more than 20 messages after the end: named 20 times, then only counted
  W1  the wall clock stops like the app does: the signal first, its two records after it
  C1  the end is written even when the file has reached its size limit
  D6  no new start until the record of the last run is finished; that run keeps its end (review С2)
  D7  a Stop thread of an EARLIER run cannot write into the next run, not even while it is being started
  D8  a reader of an EARLIER run can neither write into the next run nor end it
  S2  after a real Stop of a fake-drone mission: exactly one end, exactly one "STOP: landing"
  S3  the end is the last record, "STOP: landing" is before it
  S4  40 Stops in a row, each at its own moment: 10 while the broker starts (where the end used to
      overtake "STOP: landing"), 30 from the start to the flight in the air
      v3: also the reason of the end is "stopped: STOP" and the end comes within 5 s (review 25.11, м7)
      v4 (review 25.11, Н1): "armed after the Stop" goes by the broker's ORDER MARK, not by where the
      server's "STOP: landing" line happens to stand: the stop first -> never armed; the arming first ->
      landed at the end, and only down from where the broker says it has the Stop. The exact instants are
      tested without any timing in test_stop_at_takeoff.py.
  E1  v3, review 25.11 С1: a Stop at every millisecond from 0 to 50 after the start is never lost --
      the first signal ends the broker, the reason is "stopped: STOP", no check, no program, never armed
      v4 (Н3): also ok is false, the broker says why and says nothing after its end
  v4, review 25.11 Н2 and Н3 (what the tests did not notice):
  E2  a SIGTERM in the first 50 ms is not lost either        E3  a SIGTERM reaches a broker that runs
  D7b like D7 for the wall clock's reason                    W2  the end waits for the wall clock's second record
  L1  the count of unrecorded messages is written when the reader is done and on request, once
  L2, L3  a stalled output of the service does not stall status()
  v5, after the independent review of v4 (26.11, П4, П5, П7, П8):
  S4  the order mark line says when the broker got the stop (the clock of the positions): an armed drone is
      seen no longer than LANDS_WITHIN s of flight time after it. (v4 had no limit: a drone that hung for 60 s
      before it landed, and a takeoff shown whole after the Stop, passed.) The words of the second mark
      are "the takeoff command had decided to arm": the mark is written at the decision, not at the answer.
  L4  the next start does not wait for a stalled output either (the server calls it under its own lock)
  L5  two runs in a row with the same counts: each has its count line
  L6  the server writes the count of the last run when it leaves
tests/control_python.py takes each part of the fix out again: these tests must fail then.
"""
import contextlib
import io
import json
import os
import re
import signal
import tempfile
import threading
import time
import unittest
from unittest import mock

from common import FLIGHT, MAP_JSON, example

from bb_mission import mission_runner
from bb_mission.map_store import MapStore
from bb_mission.mission_runner import MissionRunner
from bb_mission.mission_server import Mission, finish_last_run, make_handler
from bb_mission.ros_iface import FakeRos

CONFIRM = {'battery_multimeter': True, 'rc_in_hand_ch8': True, 'people_clear': True, 'takeoff_clicked': True}
STOP_TEXT = 'STOP: landing'
EARLY_TEXT = 'stopped by STOP before the program was started'
# the broker's order mark of a stopped run (review 25.11, Н1); written out, not imported: the words are the test
ORDER_STOP_FIRST = 'the stop came before the arming: this run did not arm the drone'
ORDER_ARMING_FIRST = 'the stop came after the takeoff command had decided to arm'    # v5 (review 26.11, П5)
STOP_AT = re.compile(r'; the broker got the stop at t=(\d+\.\d\d) s$')              # v5 (П4): ... and when
# Flight seconds an armed drone may be seen after the broker got the Stop: the longest landing of the example
# flight (from 0.9 m, one 0.2 s step of a wait before it) takes 3.4 s.
LANDS_WITHIN = 5.0
END_LINE = json.dumps({'type': 'end', 'ok': False, 'reason': 'stopped: STOP', 'armed': False})
STOPS_IN_A_ROW = 40
EARLY_STOPS = 51                       # E1: one Stop at every millisecond from 0 to 50 after the start
PROGRAM = 'import drone'               # D6 never runs it: the broker process is a stand-in there


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f]


def mark_of(text):
    """The order mark a record's text starts with, or None."""
    for m in (ORDER_STOP_FIRST, ORDER_ARMING_FIRST):
        if str(text).startswith(m):
            return m
    return None


def wait(cond, seconds):
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        if cond():
            return True
        time.sleep(0.02)
    return bool(cond())


class FakeBroker:
    """Stands in for the broker process: a real pipe as its stdout, alive until end() is called."""

    pid = 4242

    def __init__(self):
        r, self._w = os.pipe()
        self.stdout = os.fdopen(r, 'r', encoding='utf-8')
        self._gone = threading.Event()
        self.reaped = threading.Event()        # tests may clear it: wait() then hangs, as for a reader that is slow
        self.reaped.set()

    def poll(self):
        return 0 if self._gone.is_set() else None

    def wait(self):
        self._gone.wait()
        self.reaped.wait()
        return 0

    def say(self, line):
        """The broker writes one line and lives on."""
        os.write(self._w, (line + '\n').encode())

    def end(self, line=END_LINE):
        """The broker writes its last line and is gone."""
        if not self._gone.is_set():
            if line:
                self.say(line)
            os.close(self._w)
            self._gone.set()


class Rig:
    """A MissionRunner with a run folder and a FakeBroker, its reader thread running; no process at all."""

    def __init__(self, test):
        self.runner = MissionRunner(tempfile.mkdtemp(prefix='bborder_'), backend='fake', dev_path=FLIGHT)
        self.runner.run_dir = self.runner.runs_dir
        self.path = os.path.join(self.runner.run_dir, 'events.jsonl')
        self.broker = FakeBroker()
        self.runner.proc = self.broker
        self.reader = threading.Thread(target=self.runner._read, args=(self.broker,), daemon=True)
        self.reader.start()
        test.addCleanup(self.broker.end, '')
        self.runner._add({'type': 'started', 'run': 'rig'})

    def texts(self):
        # The end is in memory a moment before it is in the file (memory first: review 1, C2). The reader
        # thread ends right after it has written the end, so give it that moment -- 25.11: without this
        # W1 read the file between the two and failed, twice in a row.
        if self.runner.end is not None:
            self.reader.join(2.0)
        return [e.get('text') or e['type'] for e in read_jsonl(self.path)]


class StopOrder(unittest.TestCase):
    def test_S1_the_signal_first_then_the_record(self):
        rig = Rig(self)
        order = []

        def killpg(pid, sig):
            order.append(('signal', sig))
            rig.broker.end()
        real_add = rig.runner._add

        def add(msg, *a):
            if msg.get('text') == STOP_TEXT:
                order.append(('record', None))
            return real_add(msg, *a)
        with mock.patch('os.killpg', killpg), mock.patch.object(rig.runner, '_add', add):
            self.assertEqual(rig.runner.stop(soft_s=2.0, term_s=0.5), 'stopped (SIGINT)')
        self.assertEqual(order[:2], [('signal', signal.SIGINT), ('record', None)])

    def test_D1_the_end_waits_for_the_stop_record(self):
        rig = Rig(self)
        real_add = rig.runner._add

        def add(msg, *a):
            if msg.get('text') == STOP_TEXT:
                time.sleep(0.6)                # the moment between the signal and the record, made long
            return real_add(msg, *a)

        def killpg(pid, sig):
            rig.broker.end()                   # the broker lands and ends at once: its end is in the pipe now
        with mock.patch('os.killpg', killpg), mock.patch.object(rig.runner, '_add', add):
            rig.runner.stop(soft_s=2.0, term_s=0.5)
        self.assertTrue(wait(lambda: rig.runner.end is not None, 5), 'no end')
        self.assertEqual(rig.texts(), ['started', STOP_TEXT, 'end'])
        self.assertEqual([e.get('text') or e['type'] for e in rig.runner.status()['events']], ['started', STOP_TEXT, 'end'])
        self.assertEqual(rig.runner.late, 0)

    def test_D2_a_stop_that_fails_does_not_hold_the_end_back(self):
        rig = Rig(self)

        def killpg(pid, sig):
            rig.broker.end()
            raise PermissionError('made up: the signal could not be sent')
        with mock.patch('os.killpg', killpg):
            with self.assertRaises(PermissionError):
                rig.runner.stop(soft_s=2.0, term_s=0.5)
        t0 = time.monotonic()
        self.assertTrue(wait(lambda: rig.runner.end is not None, 5), 'the end was lost')
        self.assertLess(time.monotonic() - t0, 1.0, 'the end waited for a Stop that had already failed')
        self.assertEqual(rig.texts(), ['started', 'end'])

    def test_D3_a_stop_record_that_hangs_does_not_lose_the_end(self):
        rig = Rig(self)
        rig.runner.stop_note_wait_s = 0.5
        let_go = threading.Event()
        real_add = rig.runner._add

        def add(msg, *a):
            if msg.get('text') == STOP_TEXT:
                let_go.wait(20)                # the Stop hangs here, before its record
            return real_add(msg, *a)

        def killpg(pid, sig):
            rig.broker.end()
        with mock.patch('os.killpg', killpg), mock.patch.object(rig.runner, '_add', add):
            stopper = threading.Thread(target=rig.runner.stop, args=(2.0, 0.5), daemon=True)
            t0 = time.monotonic()
            stopper.start()
            self.assertTrue(wait(lambda: rig.runner.end is not None, 5), 'the end was lost while the Stop hung')
            waited = time.monotonic() - t0
            self.assertGreaterEqual(waited, 0.4, 'the end did not wait for the Stop record at all')
            self.assertLess(waited, 3.0)
            self.assertEqual(rig.texts(), ['started', 'end'])
            let_go.set()                       # the Stop comes back to life: its record is late now
            stopper.join(10)
            self.assertFalse(stopper.is_alive())
        self.assertEqual(rig.texts(), ['started', 'end'])
        self.assertEqual(rig.runner.late, 1)

    def test_D4_nothing_is_recorded_after_the_end(self):
        rig = Rig(self)
        rig.broker.end()
        self.assertTrue(wait(lambda: rig.runner.end is not None, 5))
        end = dict(rig.runner.end)
        rig.runner._add({'type': 'event', 'level': 'warn', 'text': STOP_TEXT, 'line': 0})
        rig.runner._add({'type': 'pos', 'x': 1.0, 'y': 2.0, 'z': 3.0, 'armed': True})
        rig.runner._add({'type': 'end', 'ok': True, 'reason': 'a second end', 'armed': False})
        self.assertEqual(rig.texts(), ['started', 'end'])
        st = rig.runner.status()
        self.assertEqual([e['type'] for e in st['events']], ['started', 'end'])
        self.assertEqual(st['end'], end)
        self.assertIsNone(st['pos'])
        self.assertEqual(rig.runner.late, 3)

    def test_D5_two_writers_at_once_the_file_keeps_the_order_of_seq(self):
        rig = Rig(self)
        first = []
        real_open = open

        def slow_open(*a, **kw):
            if not first:
                first.append(1)
                time.sleep(0.5)                # the first writer is slow between its seq and its line in the file
            return real_open(*a, **kw)
        with mock.patch.object(mission_runner, 'open', slow_open, create=True):
            a = threading.Thread(target=rig.runner._add, args=({'type': 'event', 'text': 'first'},))
            a.start()
            time.sleep(0.15)
            rig.runner._add({'type': 'event', 'text': 'second'})
            a.join(10)
        ev = read_jsonl(rig.path)
        self.assertEqual([e.get('text') or e['type'] for e in ev], ['started', 'first', 'second'])
        self.assertEqual([e['seq'] for e in ev], sorted(e['seq'] for e in ev))


class MoreOfTheSameRun(unittest.TestCase):
    """Added after the independent review of 25.11 (its м2, м3, м5, м6)."""

    def test_D1b_the_end_the_runner_writes_itself_waits_for_the_stop_record_too(self):
        rig = Rig(self)
        real_add = rig.runner._add

        def add(msg, *a):
            if msg.get('text') == STOP_TEXT:
                time.sleep(0.6)
            return real_add(msg, *a)

        def killpg(pid, sig):
            rig.broker.end('')                 # gone at once, WITHOUT an end line: the runner writes the end
        with mock.patch('os.killpg', killpg), mock.patch.object(rig.runner, '_add', add):
            rig.runner.stop(soft_s=2.0, term_s=0.5)
        self.assertTrue(wait(lambda: rig.runner.end is not None, 5), 'no end')
        self.assertEqual(rig.texts(), ['started', STOP_TEXT, 'end'])
        self.assertIn('the program process ended', rig.runner.end['reason'])

    def test_D9_the_end_waits_for_the_stop_record_not_for_the_whole_stop(self):
        rig = Rig(self)

        def killpg(pid, sig):
            rig.broker.say(END_LINE)           # the broker has landed and said so, but its process lives on for a while
        timer = threading.Timer(1.5, rig.broker.end, args=('',))
        timer.daemon = True
        with mock.patch('os.killpg', killpg):
            timer.start()
            t0 = time.monotonic()
            stopper = threading.Thread(target=rig.runner.stop, args=(5.0, 0.5), daemon=True)
            stopper.start()
            self.assertTrue(wait(lambda: rig.runner.end is not None, 5), 'no end')
            took = time.monotonic() - t0
            stopper.join(10)
        self.assertEqual(rig.texts(), ['started', STOP_TEXT, 'end'])
        self.assertLess(took, 1.0, 'the end waited until the Stop had finished, not only for its record')

    def test_D10_many_messages_after_the_end_are_named_twenty_times_then_counted(self):
        rig = Rig(self)
        rig.broker.end()
        self.assertTrue(wait(lambda: rig.runner.end is not None, 5))
        rig.reader.join(5)                     # v4: the reader writes the count line when it is done -- not into this test
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            for i in range(25):
                rig.runner._add({'type': 'event', 'level': 'info', 'text': 'late %d' % i, 'line': 0})
        self.assertEqual(rig.texts(), ['started', 'end'])
        self.assertEqual(rig.runner.late, 25)
        lines = err.getvalue().splitlines()
        self.assertEqual(len([x for x in lines if 'after the end of the run' in x and 'not recorded: ' in x]), 20, lines)
        self.assertEqual(len([x for x in lines if 'only counted' in x]), 1, lines)

    def test_W1_the_wall_clock_signals_first_and_records_after(self):
        rig = Rig(self)
        order = []

        def killpg(pid, sig):
            order.append('signal')
            rig.broker.end()
        real_add = rig.runner._add

        def add(msg, *a):
            if msg.get('type') == 'event':
                order.append(msg.get('text'))
            return real_add(msg, *a)
        with mock.patch('os.killpg', killpg), mock.patch.object(rig.runner, '_add', add):
            wall = threading.Thread(target=rig.runner._wall, args=(rig.broker, 0.1), daemon=True)
            wall.start()
            wall.join(10)
            self.assertFalse(wall.is_alive())
        self.assertTrue(wait(lambda: rig.runner.end is not None, 5), 'no end')
        self.assertEqual(order[0], 'signal', order)
        self.assertEqual([t for t in rig.texts() if t not in ('started', 'end')],
                         ['the program has run longer than 0 s — stopping', STOP_TEXT])
        self.assertEqual(rig.texts()[-1], 'end')

    def test_W2_the_end_waits_for_the_stop_record_of_the_wall_clock_too(self):
        # review 25.11, Н3: the wall clock writes two records; the end waits for the second one, not the first
        rig = Rig(self)
        real_add = rig.runner._add

        def add(msg, *a):
            if msg.get('text') == STOP_TEXT:
                time.sleep(0.6)
            return real_add(msg, *a)

        def killpg(pid, sig):
            rig.broker.end()
        with mock.patch('os.killpg', killpg), mock.patch.object(rig.runner, '_add', add):
            rig.runner.stop(soft_s=2.0, term_s=0.5, why='too long')
        self.assertTrue(wait(lambda: rig.runner.end is not None, 5), 'no end')
        self.assertEqual(rig.texts(), ['started', 'too long', STOP_TEXT, 'end'])
        self.assertEqual(rig.runner.late, 0)

    def test_L1_the_count_of_unrecorded_messages_is_written_once_when_the_reader_is_done_and_on_request(self):
        # review 25.11, Н2 and Н3: the count was only written at the NEXT start, so never for the last run
        rig = Rig(self)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rig.broker.say(END_LINE)
            rig.broker.say(json.dumps({'type': 'event', 'level': 'info', 'text': 'after the end', 'line': 0}))
            rig.broker.end('')
            rig.reader.join(10)
            self.assertFalse(rig.reader.is_alive())
            count = [x for x in err.getvalue().splitlines() if 'message(s) came after its end' in x]
            self.assertEqual(len(count), 1, err.getvalue())
            self.assertIn(': 1 message(s) came after its end and were not recorded; 0 message(s) of an earlier run', count[0])
            rig.runner.tell_late()             # nothing new: no second line
            rig.runner._add({'type': 'event', 'level': 'info', 'text': 'later still', 'line': 0})
            rig.runner.tell_late()             # (the server calls this when it leaves)
            rig.runner.tell_late()
        count = [x for x in err.getvalue().splitlines() if 'message(s) came after its end' in x]
        self.assertEqual(len(count), 2, err.getvalue())
        self.assertIn(': 2 message(s) came after its end', count[1])
        self.assertEqual(rig.texts(), ['started', 'end'])

    def stuck_stderr(self):
        """A stderr whose write of the count line hangs (an output of the service that has stalled)."""
        entered, let_go = threading.Event(), threading.Event()
        self.addCleanup(let_go.set)

        class Stuck(io.StringIO):
            def write(self, s):
                if 'message(s) came after its end' in s:
                    entered.set()
                    let_go.wait(20)
                return super().write(s)
        return Stuck(), entered, let_go

    def answers(self, runner):
        got = []
        t = threading.Thread(target=lambda: got.append(runner.status()), daemon=True)
        t.start()
        t.join(2.0)
        return bool(got)

    def test_L2_a_stalled_output_does_not_stall_the_answers_to_the_app(self):
        # review 25.11, Н2: the count line was written under the lock that status() needs
        rig = Rig(self)
        rig.broker.end()
        rig.reader.join(10)
        rig.runner._add({'type': 'event', 'level': 'info', 'text': 'after the end', 'line': 0})
        err, entered, let_go = self.stuck_stderr()
        with contextlib.redirect_stderr(err):
            teller = threading.Thread(target=rig.runner.tell_late, daemon=True)
            teller.start()
            self.assertTrue(entered.wait(5), 'the count line was not written')
            self.assertTrue(self.answers(rig.runner), 'status() waits for the output of the service')
            let_go.set()
            teller.join(10)

    def test_L3_the_same_at_the_next_start(self):
        runner = MissionRunner(tempfile.mkdtemp(prefix='bborder_'), backend='fake', dev_path=FLIGHT)
        first, second = FakeBroker(), FakeBroker()
        self.addCleanup(first.end, '')
        self.addCleanup(second.end, '')
        err, entered, let_go = self.stuck_stderr()
        with mock.patch.object(mission_runner.subprocess, 'Popen', side_effect=[first, second]):
            runner.start(PROGRAM, MAP_JSON)
            first.end()
            self.assertTrue(wait(lambda: not runner.running(), 5))
            runner._add({'type': 'event', 'level': 'info', 'text': 'after the end', 'line': 0})
            time.sleep(1.1)                    # the run folder is named by the second
            with contextlib.redirect_stderr(err):
                starter = threading.Thread(target=runner.start, args=(PROGRAM, MAP_JSON), daemon=True)
                starter.start()
                self.assertTrue(entered.wait(5), 'the count of the last run was not written at the next start')
                self.assertTrue(self.answers(runner), 'status() waits for the output of the service')
                let_go.set()
                starter.join(10)
        self.assertIn('1 message(s) came after its end', err.getvalue())
        self.assertEqual((runner.late, runner.strangers), (0, 0))        # the new run starts from nothing

    def test_L4_the_next_start_does_not_wait_for_a_stalled_output(self):
        # review 26.11, П7: the server calls start() under ITS lock, and a Stop of the app waits for that lock
        runner = MissionRunner(tempfile.mkdtemp(prefix='bborder_'), backend='fake', dev_path=FLIGHT)
        first, second = FakeBroker(), FakeBroker()
        self.addCleanup(first.end, '')
        self.addCleanup(second.end, '')
        err, entered, let_go = self.stuck_stderr()
        with mock.patch.object(mission_runner.subprocess, 'Popen', side_effect=[first, second]):
            runner.start(PROGRAM, MAP_JSON)
            first.end()
            self.assertTrue(wait(lambda: not runner.running(), 5))
            runner._add({'type': 'event', 'level': 'info', 'text': 'after the end', 'line': 0})
            time.sleep(1.1)                    # the run folder is named by the second
            with contextlib.redirect_stderr(err):
                starter = threading.Thread(target=runner.start, args=(PROGRAM, MAP_JSON), daemon=True)
                starter.start()
                self.assertTrue(entered.wait(5), 'the count of the last run was not written at the next start')
                starter.join(3.0)
                started = not starter.is_alive()
                let_go.set()
                starter.join(10)
        self.assertTrue(started, 'start() waits for the output of the service')
        self.assertIs(runner.proc, second)

    def test_L5_two_runs_with_the_same_counts_each_has_its_count_line(self):
        # review 26.11, П8: a start that did not forget which counts were written went unnoticed
        runner = MissionRunner(tempfile.mkdtemp(prefix='bborder_'), backend='fake', dev_path=FLIGHT)
        brokers = [FakeBroker(), FakeBroker()]
        err = io.StringIO()
        with mock.patch.object(mission_runner.subprocess, 'Popen', side_effect=list(brokers)), contextlib.redirect_stderr(err):
            for k, b in enumerate(brokers):
                self.addCleanup(b.end, '')
                if k:
                    time.sleep(1.1)            # the run folder is named by the second
                runner.start(PROGRAM, MAP_JSON)
                b.say(END_LINE)
                b.say(json.dumps({'type': 'event', 'level': 'info', 'text': 'after the end', 'line': 0}))
                b.end('')
                self.assertTrue(wait(lambda: not runner.running(), 5), 'run %d never finished' % k)
                runner._reader.join(5)
        count = [x for x in err.getvalue().splitlines() if ': 1 message(s) came after its end' in x]
        self.assertEqual(len(count), 2, err.getvalue())
        self.assertNotEqual(count[0], count[1])                 # each names its own run

    def test_L6_the_server_writes_the_count_of_the_last_run_when_it_leaves(self):
        # review 26.11, П8: a server that left without it went unnoticed (the call was inside main())
        rig = Rig(self)
        rig.broker.end()
        rig.reader.join(10)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rig.runner._add({'type': 'event', 'level': 'info', 'text': 'after the reader was done', 'line': 0})
            before = [x for x in err.getvalue().splitlines() if 'message(s) came after its end' in x]
            finish_last_run(rig.runner, wait_s=0.5)
        count = [x for x in err.getvalue().splitlines() if 'message(s) came after its end' in x]
        self.assertEqual((before, len(count)), ([], 1), err.getvalue())
        self.assertIn(': 1 message(s) came after its end', count[0])

    def test_C1_the_end_is_written_past_the_size_limit_of_the_file(self):
        rig = Rig(self)
        with mock.patch.object(mission_runner, 'FILE_CAP', 150):
            for i in range(10):
                rig.runner._add({'type': 'event', 'level': 'info', 'text': 'line %d of a full file' % i, 'line': 0})
            rig.broker.end()
            self.assertTrue(wait(lambda: rig.runner.end is not None, 5))
            rig.reader.join(5)                 # the end is written to the file a moment after it is in memory
        ev = read_jsonl(rig.path)
        self.assertLess(len(ev), 12, 'the limit did not work: the test proves nothing')
        self.assertEqual(ev[-1]['type'], 'end')
        self.assertEqual(len(rig.runner.status()['events']), 12)      # in memory everything: started, 10 lines, the end


class TwoRuns(unittest.TestCase):
    def test_D6_no_new_start_until_the_record_of_the_last_run_is_finished(self):
        runner = MissionRunner(tempfile.mkdtemp(prefix='bborder_'), backend='fake', dev_path=FLIGHT)
        first, second = FakeBroker(), FakeBroker()
        self.addCleanup(first.end, '')
        self.addCleanup(second.end, '')
        self.addCleanup(first.reaped.set)
        with mock.patch.object(mission_runner.subprocess, 'Popen', side_effect=[first, second]):
            run1 = runner.start(PROGRAM, MAP_JSON)
            path1 = os.path.join(runner.runs_dir, run1, 'events.jsonl')
            first.reaped.clear()
            first.end('')                      # the first broker is gone without an end; its reader is not done yet
            time.sleep(1.1)                    # the run folder is named by the second
            with self.assertRaises(RuntimeError, msg='a new run started before the last one had its end'):
                runner.start(PROGRAM, MAP_JSON)
            st = runner.status()
            self.assertEqual((st['running'], st['end'], st['run']), (True, None, run1))
            first.reaped.set()                 # now the reader of the first run writes its end
            self.assertTrue(wait(lambda: not runner.running(), 5), 'the first run never finished')
            self.assertEqual([e['type'] for e in read_jsonl(path1)], ['started', 'end'])
            self.assertEqual(runner.end['reason'], 'the program process ended (code 0)')
            run2 = runner.start(PROGRAM, MAP_JSON)
        self.assertNotEqual(run1, run2)
        path2 = os.path.join(runner.runs_dir, run2, 'events.jsonl')
        self.assertIsNone(runner.end)
        second.end()
        self.assertTrue(wait(lambda: not runner.running(), 5))
        self.assertEqual([e['type'] for e in read_jsonl(path2)], ['started', 'end'])
        self.assertEqual([e['type'] for e in read_jsonl(path1)], ['started', 'end'])
        self.assertEqual(runner.late, 0)

    def test_D7_a_stop_thread_of_an_earlier_run_cannot_write_into_the_next_run(self):
        runner = MissionRunner(tempfile.mkdtemp(prefix='bborder_'), backend='fake', dev_path=FLIGHT)
        runner.stop_note_wait_s = 0.3
        first, second = FakeBroker(), FakeBroker()
        self.addCleanup(first.end, '')
        self.addCleanup(second.end, '')
        let_go = threading.Event()
        self.addCleanup(let_go.set)
        real_add = runner._add

        def add(msg, *a):
            if msg.get('text') == STOP_TEXT:
                let_go.wait(20)                # the Stop of the first run hangs before its record
            return real_add(msg, *a)

        def killpg(pid, sig):
            first.end('')
        real_makedirs = os.makedirs
        folders = []

        def makedirs(path, *a, **kw):
            real_makedirs(path, *a, **kw)
            folders.append(path)
            if len(folders) == 2:              # inside the SECOND start: the old run is forgotten, the new broker is not there yet
                let_go.set()
                stopper.join(10)
        with mock.patch.object(mission_runner.subprocess, 'Popen', side_effect=[first, second]), \
                mock.patch('os.killpg', killpg), mock.patch.object(runner, '_add', add), \
                mock.patch.object(mission_runner.os, 'makedirs', makedirs):
            run1 = runner.start(PROGRAM, MAP_JSON)
            stopper = threading.Thread(target=runner.stop, args=(2.0, 0.5), daemon=True)
            stopper.start()
            self.assertTrue(wait(lambda: not runner.running(), 5), 'the first run never finished')
            self.assertTrue(stopper.is_alive())
            time.sleep(1.1)                    # the run folder is named by the second
            run2 = runner.start(PROGRAM, MAP_JSON)
            self.assertFalse(stopper.is_alive())
        path2 = os.path.join(runner.runs_dir, run2, 'events.jsonl')
        self.assertEqual([(e['seq'], e['type']) for e in runner.status()['events']], [(1, 'started')])
        self.assertEqual([e.get('text') or e['type'] for e in read_jsonl(path2)], ['started'])
        self.assertIsNone(runner.end)
        # review 25.11, Н2: a message of the earlier run is not counted as "after the end" of this one
        self.assertEqual((runner.late, getattr(runner, 'strangers', None)), (0, 1))
        self.assertEqual([e['type'] for e in read_jsonl(os.path.join(runner.runs_dir, run1, 'events.jsonl'))], ['started', 'end'])

    def test_D7b_the_wall_clock_reason_of_an_earlier_run_cannot_write_into_the_next_run_either(self):
        # review 25.11, Н3: like D7, but the Stop is the wall clock's and hangs before its FIRST record (the reason)
        runner = MissionRunner(tempfile.mkdtemp(prefix='bborder_'), backend='fake', dev_path=FLIGHT)
        runner.stop_note_wait_s = 0.3
        first, second = FakeBroker(), FakeBroker()
        self.addCleanup(first.end, '')
        self.addCleanup(second.end, '')
        let_go = threading.Event()
        self.addCleanup(let_go.set)
        real_add = runner._add

        def add(msg, *a):
            if msg.get('text') == 'too long':
                let_go.wait(20)
            return real_add(msg, *a)

        def killpg(pid, sig):
            first.end('')
        real_makedirs = os.makedirs
        folders = []

        def makedirs(path, *a, **kw):
            real_makedirs(path, *a, **kw)
            folders.append(path)
            if len(folders) == 2:
                let_go.set()
                stopper.join(10)
        with mock.patch.object(mission_runner.subprocess, 'Popen', side_effect=[first, second]), \
                mock.patch('os.killpg', killpg), mock.patch.object(runner, '_add', add), \
                mock.patch.object(mission_runner.os, 'makedirs', makedirs):
            runner.start(PROGRAM, MAP_JSON)
            stopper = threading.Thread(target=runner.stop, args=(2.0, 0.5), kwargs={'why': 'too long'}, daemon=True)
            stopper.start()
            self.assertTrue(wait(lambda: not runner.running(), 5), 'the first run never finished')
            self.assertTrue(stopper.is_alive())
            time.sleep(1.1)                    # the run folder is named by the second
            run2 = runner.start(PROGRAM, MAP_JSON)
            self.assertFalse(stopper.is_alive())
        self.assertEqual([e.get('text') or e['type'] for e in read_jsonl(os.path.join(runner.runs_dir, run2, 'events.jsonl'))], ['started'])
        self.assertEqual([(e['seq'], e['type']) for e in runner.status()['events']], [(1, 'started')])
        self.assertEqual((runner.late, runner.strangers), (0, 2))       # the reason and "STOP: landing"

    def test_D8_a_reader_of_an_earlier_run_can_neither_write_into_the_next_run_nor_end_it(self):
        for last_line in (END_LINE, ''):       # the broker's own end line; no end line (the runner writes the end)
            rig = Rig(self)
            other = FakeBroker()
            self.addCleanup(other.end, '')
            rig.runner.proc = other            # the next run is on; the reader of the earlier one is still there
            rig.broker.say(json.dumps({'type': 'event', 'level': 'info', 'text': 'from the earlier run', 'line': 0}))
            rig.broker.end(last_line)
            rig.reader.join(10)
            self.assertFalse(rig.reader.is_alive())
            self.assertEqual(rig.texts(), ['started'], 'last line %r' % last_line)
            self.assertIsNone(rig.runner.end, 'last line %r: the earlier run ended the next one' % last_line)
            # the message, (the end line,) the runner's own end -- of an earlier run, so not "after the end" of this one (Н2)
            self.assertEqual((rig.runner.late, getattr(rig.runner, 'strangers', None)), (0, 3 if last_line else 2))


class EarlyStops(unittest.TestCase):
    """Review 25.11, С1 (v3): a Stop in the first milliseconds after the start was lost inside the start of
    Python -- the program ran, the fake drone took off, the next signal came 15 s later. Now the signals
    wait until the broker has its handlers; the broker then ends the run before the check and the program."""

    def test_E1_a_stop_in_the_first_50_ms_is_never_lost(self):
        program = example('flight_marker_student.py')
        slowest = 0.0
        for i in range(EARLY_STOPS):
            delay = 0.001 * i
            where = 'Stop %d ms after the start' % i
            runner = MissionRunner(tempfile.mkdtemp(prefix='bbearly_'), backend='fake', dev_path=FLIGHT, speedup=50.0)
            run = runner.start(program, MAP_JSON)
            time.sleep(delay)
            t0 = time.monotonic()
            result = runner.stop(soft_s=3.0, term_s=2.0)       # a lost Stop shows as SIGTERM after 3 s
            self.assertEqual(result, 'stopped (SIGINT)', '%s: the first signal did not stop the broker' % where)
            self.assertTrue(wait(lambda: runner.end is not None and not runner.running(), 10), '%s: no end' % where)
            slowest = max(slowest, time.monotonic() - t0)
            ev = read_jsonl(os.path.join(runner.runs_dir, run, 'events.jsonl'))
            self.assertEqual(ev[-1].get('reason'), 'stopped: STOP', '%s: %r' % (where, ev[-1]))
            self.assertEqual(ev[-1].get('armed'), False, where)
            self.assertIs(ev[-1].get('ok'), False, '%s: a stopped run is not a good one' % where)      # review 25.11, Н3
            self.assertEqual([e for e in ev if e.get('armed')], [], '%s: the drone was armed after the Stop' % where)
            # (one `pos` of the drone standing on the floor is there: the fake drone reports it when it is made)
            self.assertEqual([e['type'] for e in ev if e['type'] in ('preflight', 'log')], [],
                             '%s: the check or the program ran although the Stop was there first' % where)
            self.assertLessEqual(len([e for e in ev if e['type'] == 'pos']), 1, where)
            self.assertEqual([e.get('text') for e in ev if e.get('text') == STOP_TEXT], [STOP_TEXT], where)
            self.assertEqual(ev[-1]['type'], 'end', where)
            # review 25.11, Н3: the broker says why, says the order, and says NOTHING after its end
            self.assertEqual([e.get('text') for e in ev if e.get('text') == EARLY_TEXT], [EARLY_TEXT], where)
            self.assertEqual([mark_of(e.get('text')) for e in ev if mark_of(e.get('text'))], [ORDER_STOP_FIRST], where)
            self.assertEqual((runner.late, runner.strangers), (0, 0), '%s: the broker went on after its end' % where)
        print('%d Stops in the first %d ms: the slowest end came %.2f s after the Stop' % (EARLY_STOPS, EARLY_STOPS - 1, slowest))
        self.assertLess(slowest, 2.0)

    def sigterm_run(self, delay, wait_for=None):
        """One run that gets SIGTERM alone (the second signal of a Stop; what systemd sends): -> the records."""
        runner = MissionRunner(tempfile.mkdtemp(prefix='bbearly_'), backend='fake', dev_path=FLIGHT, speedup=50.0)
        self.addCleanup(runner.stop, 1.0, 1.0)             # if the test fails: do not leave the fake flight running
        run = runner.start(example('flight_marker_student.py'), MAP_JSON)
        path = os.path.join(runner.runs_dir, run, 'events.jsonl')
        if wait_for:
            self.assertTrue(wait(lambda: any(e['type'] == wait_for for e in read_jsonl(path)), 10), 'no %s' % wait_for)
        time.sleep(delay)
        os.killpg(runner.proc.pid, signal.SIGTERM)
        ended = wait(lambda: runner.end is not None and not runner.running(), 10)
        return ended, read_jsonl(path), runner

    def test_E2_a_sigterm_in_the_first_50_ms_is_not_lost_either(self):
        # review 25.11, Н3: both stop signals wait for the broker's handlers, not only SIGINT
        for i in range(0, 50, 5):
            where = 'SIGTERM %d ms after the start' % i
            ended, ev, runner = self.sigterm_run(0.001 * i)
            self.assertTrue(ended, '%s: no end -- the signal never reached the broker' % where)
            self.assertEqual(ev[-1].get('reason'), 'stopped: STOP', '%s: %r' % (where, ev[-1]))
            self.assertEqual([e.get('text') for e in ev if e.get('text') == EARLY_TEXT], [EARLY_TEXT], where)
            self.assertEqual([e for e in ev if e.get('armed')], [], where)
            self.assertEqual([e['type'] for e in ev if e['type'] in ('preflight', 'log')], [], where)

    def test_E3_a_sigterm_reaches_a_broker_that_runs(self):
        # review 25.11, Н3: after its start the broker has BOTH signals open (a Stop sends SIGTERM 15 s after SIGINT)
        ended, ev, runner = self.sigterm_run(0.0, wait_for='preflight')
        self.assertTrue(ended, 'no end: SIGTERM does not reach the broker')
        self.assertEqual(ev[-1].get('reason'), 'stopped: STOP', ev[-1])
        self.assertEqual(ev[-1].get('armed'), False)


class RealStops(unittest.TestCase):
    """S2-S4: the real server, runner, broker and program on the fake drone."""

    def one_run(self, delay_s):
        from http.server import ThreadingHTTPServer
        import urllib.request
        data = tempfile.mkdtemp(prefix='bborder_')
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
            program = example('flight_marker_student.py')
            post('/api/map', {'map': json.loads(MAP_JSON)})
            tok = post('/api/mission/check', {'program': program})['token']
            started = post('/api/mission/start', {'program': program, 'token': tok, 'confirm': CONFIRM,
                                                  'map_sha': m.map_status()['active']['sha']})
            time.sleep(delay_s)
            stopped = post('/api/mission/stop', {})
            t0 = time.monotonic()
            while (runner.running() or runner.end is None) and time.monotonic() - t0 < 30:
                time.sleep(0.05)
            if m.stopper is not None:
                m.stopper.join(30)             # the Stop thread is done: nothing more can come
        finally:
            srv.shutdown()
            srv.server_close()
        time.sleep(0.2)
        return stopped, read_jsonl(os.path.join(data, 'runs', started['run'], 'events.jsonl')), runner

    def test_S2_S3_S4_forty_stops_in_a_row(self):
        seen, took, reasons, armed_at_stop, order = [], [], {}, 0, {ORDER_STOP_FIRST: 0, ORDER_ARMING_FIRST: 0}
        flew_on = []
        for i in range(STOPS_IN_A_ROW):
            # the example flight on the fake drone at speedup 50 (measured 25.11): the broker speaks at 0.2 s,
            # armed at 0.4 s, above 0.5 m at 0.65 s, lands by itself at 2.3 s. So: 10 Stops from 0 to 0.18 s (the
            # broker is starting: the signal waits for its handlers, then it ends the run), then 30 Stops
            # from 0 to 1.74 s.
            delay = 0.02 * i if i < 10 else 0.06 * (i - 10)
            stopped, ev, runner = self.one_run(delay)
            where = 'run %d (Stop %.2f s after the start)' % (i, delay)
            self.assertEqual(stopped, {'result': 'stopping: landing'}, where)
            ends = [k for k, e in enumerate(ev) if e['type'] == 'end']
            stops = [k for k, e in enumerate(ev) if e.get('text') == STOP_TEXT]
            self.assertEqual(len(ends), 1, '%s: %d end records' % (where, len(ends)))                       # S2
            self.assertEqual(len(stops), 1, '%s: %d "STOP: landing" records' % (where, len(stops)))          # S2
            self.assertEqual(ev[-1]['type'], 'end', '%s: the last records are %r' % (where, ev[-3:]))       # S3
            self.assertLess(stops[0], ends[0], where)                                                        # S3
            self.assertEqual([e['seq'] for e in ev], list(range(1, len(ev) + 1)), where)
            self.assertEqual(getattr(runner, 'late', 0), 0, where)     # getattr: the control runs this on the code before the fix
            self.assertEqual(runner.end, ev[-1], where)
            seen.append(ends[0] - stops[0] - 1)
            took.append(round(ev[ends[0]]['wall'] - ev[stops[0]]['wall'], 2))
            reason = ev[-1].get('reason', '')
            reason = 'the program process ended (code N)' if reason.startswith('the program process ended') else reason
            reasons[reason] = reasons.get(reason, 0) + 1
            before = [e for e in ev[:stops[0]] if e['type'] == 'pos']
            armed_at_stop += bool(before and before[-1].get('armed'))
            # review 25.11, м7 (v3, after the С1 fix): the Stop really stopped the program
            self.assertEqual(ev[-1].get('reason'), 'stopped: STOP', where)
            self.assertEqual(ev[-1].get('armed'), False, where)
            self.assertLess(took[-1], 5.0, '%s: the end came %.1f s after "STOP: landing"' % (where, took[-1]))
            # review 25.11, Н1 (v4): "armed after the Stop" is told by the broker's ORDER MARK, not by where the
            # server's "STOP: landing" line stands among the broker's lines (two processes: that order is luck,
            # and v3 was red by it). The broker says which came first in itself, the stop or the decision to arm.
            lines = [e['text'] for e in ev if mark_of(e.get('text'))]
            self.assertEqual(len(lines), 1, '%s: %d order marks' % (where, len(lines)))
            marks = [mark_of(lines[0])]
            order[marks[0]] += 1
            pos = [e for e in ev if e['type'] == 'pos']
            # review 26.11, П4 (v5): how LONG the drone is in the air after the Stop. The mark line says when
            # the broker got the stop, on the clock of the positions (one process: no luck in the order of lines)
            at = STOP_AT.search(lines[0])
            self.assertIsNotNone(at, '%s: the order mark does not say when the stop came: %r' % (where, lines[0]))
            later = [e['t'] for e in pos if e.get('armed') and e['t'] > float(at.group(1))]
            flew_on.append(round(max(later) - float(at.group(1)), 2) if later else 0.0)
            self.assertLessEqual(flew_on[-1], LANDS_WITHIN,
                                 '%s: an armed drone is seen %.1f s of flight time after the broker got the Stop' % (where, flew_on[-1]))
            arming = [e for e in ev if e['type'] == 'event' and str(e.get('text')).startswith('arming and takeoff')]
            if marks[0] == ORDER_STOP_FIRST:
                self.assertEqual([e for e in pos if e.get('armed')], [], '%s: the Stop was first and the drone was armed' % where)
                self.assertEqual(arming, [], where)
            else:
                self.assertEqual(len(arming), 1, where)
                self.assertFalse(pos[-1].get('armed'), '%s: the last position is an armed drone' % where)
                said = [k for k, e in enumerate(ev) if e.get('text') == 'stopped by STOP — landing where it is']
                if said:                       # from where the broker says it has the Stop: only down
                    z = [e['z'] for e in ev[:said[0]] if e['type'] == 'pos'][-1]
                    for e in [e for e in ev[said[0]:] if e['type'] == 'pos']:
                        self.assertLessEqual(e['z'], z + 0.002, '%s: the drone climbed after the broker had the Stop' % where)
                        z = e['z']
        print('%d Stops, armed at the Stop in %d of them; the stop was first in %d, the arming in %d; '
              'records between "STOP: landing" and the end, per run: %s; '
              'seconds from "STOP: landing" to the end (the fake drone flies 50 times faster): %s (the longest %.2f); '
              'reasons of the end: %s; '
              'flight seconds an armed drone was seen after the broker got the Stop: the longest %.2f (limit %.1f)'
              % (STOPS_IN_A_ROW, armed_at_stop, order[ORDER_STOP_FIRST], order[ORDER_ARMING_FIRST], seen, took, max(took), reasons,
                 max(flew_on), LANDS_WITHIN))
        self.assertGreaterEqual(armed_at_stop, STOPS_IN_A_ROW // 4, 'too few Stops in flight: this test did not test the landing')
        self.assertGreaterEqual(order[ORDER_STOP_FIRST], 5, 'too few Stops before the arming')
        self.assertGreaterEqual(order[ORDER_ARMING_FIRST], STOPS_IN_A_ROW // 4, 'too few Stops after the arming')


if __name__ == '__main__':
    unittest.main(verbosity=2)
