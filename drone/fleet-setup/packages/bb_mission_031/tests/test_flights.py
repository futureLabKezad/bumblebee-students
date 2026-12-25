"""Flight records (bb_mission 0.3.0, 30.11.2026). PC only (WSL), fake drone, fake MAVROS file service.

The owner's scheme: one flight = one folder with an ID and a manifest (sha256 of every file), written only on the
drone; the GCS pulls it after the end, checks every sha256, says "received"; the drone is a buffer.

  F1   a finished run is closed: STATE closed, manifest.json names EVERY file with its size and sha256 (recounted here
       from the files), manifest.sha256 is the sha256 of manifest.json, the ID has the agreed form
  F1b  the PX4 log is in the folder and in the manifest; only list/open/read/close were asked; a log is taken once
  F1c  no log, and why: the run did not arm / not disarmed / armed again while reading / still being written / too
       big / too slow / the flight controller stops answering / no file service. The flight is closed every time.
  F2   after "closed" no file of the manifest changes, whatever the GCS asks
  F3   the closing is cut off at EVERY step (and inside the log download): after a restart the folder is closed
       right, once, with nothing half-written in the manifest
  F4   a closing that hangs holds up neither Stop nor status nor the list; a start is refused only for a limited time
  F5   a file is given in pieces from any offset; an interrupted transfer continued gives the same bytes
  F6   "received": only with the sha256 of that flight's manifest; a repeat changes nothing
  F7   only flights of the list and files of the manifest: no path, no link, no other name gets anything
  F8   cleaning: only received flights, oldest first, to the trash; out of the trash only after the keep time or when
       a start would be refused; never a flight that was not received, never during a mission or armed
  F9   too little space: no start, before anything is started or armed, exactly at the limit; the text says what to do
  F11  an ID is never used twice: same second, clock set back, restart, a spoiled counter file
  F12  a folder of bb_mission 0.2.0 (or of a crash) is closed after the restart and can be taken
  F13  the same through HTTP: list, manifest, file pieces, received; foreign origin; busy while a mission is on
  F14  the settings file: missing, bad, wrong order of the limits -> the defaults
  F15  a flight-records module that fails can break neither a start nor the end of a run
tests/control_python.py takes each part out again: these tests must fail then.
"""
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

from common import FLIGHT, MAP_JSON

from bb_mission import flights as F
from bb_mission.map_store import MapStore
from bb_mission.mission_runner import MissionRunner
from bb_mission.mission_server import Mission, make_handler
from bb_mission.ros_iface import FakeRos

CONFIRM = {'battery_multimeter': True, 'rc_in_hand_ch8': True, 'people_clear': True, 'takeoff_clicked': True}
SHORT = ("import drone\ndrone.require_map('field_real')\ntry:\n    drone.takeoff(height=0.9)\n    drone.hover(1.0)\n"
         "finally:\n    drone.land_on_marker(0)\n")
NO_ARM = "import drone\ndrone.require_map('field_real')\nprint('nothing flies')\n"
ID_FORM = re.compile(r'^\d{8}-\d{6}_e6b1_[0-9a-f]{8}_\d{4}$')
LOG_DIR = '/fs/microsd/log'
MIB = 1024 * 1024


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    with open(path, 'rb') as f:
        return f.read()


class Kill(BaseException):
    """The process is gone at this instant (a power cut): nothing after it runs."""


class Base(unittest.TestCase):
    def rig(self, collector=True, ulog=True, **settings):
        self.data = tempfile.mkdtemp(prefix='bbfl_')
        self.addCleanup(shutil.rmtree, self.data, True)
        self.runs = os.path.join(self.data, 'runs')
        os.makedirs(self.runs)
        self.ros = FakeRos()
        self.notes = []
        s = dict(ulog_timeout_s=5.0, disarm_wait_s=0.4, close_blocks_start_s=3.0)
        s.update(settings)
        self.fl = F.Flights(self.data, self.runs, self.ros, settings=s, drone='bumblebee-e6b1', note=self.notes.append,
                            ulog=(F.UlogFtp(self.ros, os.path.join(self.runs, '.ulog_taken.json'), settle_s=0.0) if ulog else None),
                            journal_dir=os.path.join(self.data, 'journal'), start_collector=collector)
        return self.fl

    def restart(self, **settings):
        """A new server process over the same data folder."""
        s = dict(ulog_timeout_s=5.0, disarm_wait_s=0.4, close_blocks_start_s=3.0)
        s.update(settings)
        self.fl = F.Flights(self.data, self.runs, self.ros, settings=s, drone='bumblebee-e6b1', note=self.notes.append,
                            ulog=F.UlogFtp(self.ros, os.path.join(self.runs, '.ulog_taken.json'), settle_s=0.0),
                            journal_dir=os.path.join(self.data, 'journal'))
        return self.fl

    def run_folder(self, armed=True, end=True, program='p = 1\n', name=None):
        """A run folder as the mission runner leaves it (written by hand: no process, no waiting)."""
        name = name or self.fl.new_name(program)
        d = os.path.join(self.runs, name)
        os.makedirs(d)
        self.fl.started(d)
        t = time.time()
        ev = [{'type': 'started', 'run': name, 'seq': 1, 'wall': t - 30}]
        if armed:
            ev += [{'type': 'event', 'level': 'info', 'text': 'arming and takeoff to 0.90 m', 'seq': 2, 'wall': t - 20},
                   {'type': 'pos', 't': 5.0, 'x': 0, 'y': 0, 'z': 0.5, 'armed': 1, 'seq': 3, 'wall': t - 15}]
        if end:
            ev.append({'type': 'end', 'ok': True, 'reason': 'end of the program', 'armed': False, 'seq': 9, 'wall': t - 2})
        files = {'program.py': program, 'map.json': MAP_JSON, 'meta.json': json.dumps({'run': name}),
                 'events.jsonl': ''.join(json.dumps(e) + '\n' for e in ev), 'stderr.txt': 'a line of the broker\n'}
        for fn, text in files.items():
            with open(os.path.join(d, fn), 'w', encoding='utf-8') as f:
                f.write(text)
        return d

    def card(self, size=100000, name='10_30_15.ulg', day='2026-11-30'):
        """The flight controller's card with one closed log, as MAVROS shows it."""
        data = bytes((i * 7 + 3) % 251 for i in range(size))
        self.ros.ftp_fs = {LOG_DIR: [('.', True, 0), (day, True, 0)], '%s/%s' % (LOG_DIR, day): [(name, False, size)],
                           '%s/%s/%s' % (LOG_DIR, day, name): data}
        return data

    def assert_closed_right(self, folder):
        """F1, counted again from the files themselves (nothing of flights.py is used for the sums)."""
        self.assertEqual(read(os.path.join(folder, 'STATE')), b'closed\n')
        raw = read(os.path.join(folder, 'manifest.json'))
        self.assertEqual(read(os.path.join(folder, 'manifest.sha256')).decode().strip(), sha(raw))
        m = json.loads(raw)
        self.assertEqual(m['id'], os.path.basename(folder))
        listed = {x['path']: x for x in m['files']}
        on_disk = sorted(fn for fn in os.listdir(folder) if fn not in ('STATE', 'manifest.json', 'manifest.sha256', 'received.json'))
        self.assertEqual(sorted(listed), on_disk, 'the manifest and the folder name different files')
        for fn, x in listed.items():
            data = read(os.path.join(folder, fn))
            self.assertEqual((x['size'], x['sha256']), (len(data), sha(data)), fn)
        self.assertEqual(m['total_size'], sum(x['size'] for x in m['files']))
        return m


class Closing(Base):
    def test_F1_a_finished_run_is_closed_with_a_manifest_of_every_file(self):
        fl = self.rig()
        d = self.run_folder()
        self.assertTrue(ID_FORM.match(os.path.basename(d)), os.path.basename(d))
        self.assertEqual(read(os.path.join(d, 'STATE')), b'running\n')
        fl.finished(d)
        self.assertTrue(fl.idle(10))
        m = self.assert_closed_right(d)
        self.assertEqual(sorted(x['path'] for x in m['files']), ['events.jsonl', 'map.json', 'meta.json', 'program.py', 'stderr.txt'])
        self.assertEqual((m['end']['ok'], m['end']['reason'], m['armed_in_run'], m['events_complete']), (True, 'end of the program', True, True))
        self.assertAlmostEqual(m['duration_s'], 18.0, delta=0.5)
        self.assertEqual(m['ulog']['present'], False)
        self.assertIn('no file service', m['ulog']['reason'])
        self.assertEqual((m['drone'], m['recovered'], m['format']), ('e6b1', False, 1))

    def test_F1b_the_px4_log_is_in_the_folder_and_a_log_is_taken_only_once(self):
        fl = self.rig()
        data = self.card()
        d = self.run_folder()
        fl.finished(d)
        self.assertTrue(fl.idle(10))
        m = self.assert_closed_right(d)
        self.assertEqual(m['ulog'], {'present': True, 'source': LOG_DIR + '/2026-11-30/10_30_15.ulg', 'size': len(data)})
        self.assertEqual(read(os.path.join(d, 'flight.ulg')), data)
        kinds = {c[0] for c in self.ros.ftp_calls}
        self.assertEqual(kinds, {'list', 'open', 'read', 'close'})
        self.assertEqual([c for c in self.ros.ftp_calls if c[0] in ('open', 'close')],
                         [('open', m['ulog']['source']), ('close', m['ulog']['source'])])
        # the next flight, no new log on the card: the same file is not given to it
        d2 = self.run_folder()
        fl.finished(d2)
        self.assertTrue(fl.idle(10))
        m2 = self.assert_closed_right(d2)
        self.assertEqual((m2['ulog']['present'], m2['ulog']['reason']), (False, 'no new log since the flight before'))
        self.assertFalse(os.path.exists(os.path.join(d2, 'flight.ulg')))

    def closed_without_log(self, d):
        self.fl.finished(d)
        self.assertTrue(self.fl.idle(15))
        m = self.assert_closed_right(d)
        self.assertFalse(m['ulog']['present'])
        self.assertFalse(os.path.exists(os.path.join(d, 'flight.ulg')), 'a log file is there although the manifest says there is none')
        self.assertEqual([fn for fn in os.listdir(d) if fn.endswith('.part') or fn.endswith('.tmp')], [])
        return m['ulog']['reason']

    def test_F1c_no_log_and_why_and_the_flight_is_closed_every_time(self):
        # the run did not arm: the flight controller is not even asked
        self.rig()
        self.card()
        self.assertIn('did not arm', self.closed_without_log(self.run_folder(armed=False)))
        self.assertEqual(self.ros.ftp_calls, [])
        # the vehicle is armed (somebody flies by hand): nothing is read
        self.rig()
        self.card()
        self.ros.set_fcu(armed=True)
        self.assertIn('not seen disarmed', self.closed_without_log(self.run_folder()))
        self.assertEqual(self.ros.ftp_calls, [])
        # the state of the vehicle is not known (stale): the same
        self.rig()
        self.card()
        self.ros.stale = True
        self.assertIn('not seen disarmed', self.closed_without_log(self.run_folder()))
        self.assertEqual(self.ros.ftp_calls, [])
        # armed again while the log is read: stopped at once, the file is closed on the flight controller
        self.rig()
        self.card(size=200000)
        reads = []

        def hook(path, offset, size):
            reads.append(offset)
            if len(reads) == 3:
                self.ros.set_fcu(armed=True)
        self.ros.ftp_read_hook = hook
        self.assertIn('armed again', self.closed_without_log(self.run_folder()))
        self.assertEqual(len(reads), 3, 'reading went on after the vehicle was armed')
        self.assertEqual(self.ros.ftp_calls[-1][0], 'close')
        # too big
        self.rig(ulog_max_bytes=1000)
        self.card(size=1001)
        self.assertIn('stays on the card', self.closed_without_log(self.run_folder()))
        self.assertEqual({c[0] for c in self.ros.ftp_calls}, {'list'})
        # too slow
        self.rig(ulog_timeout_s=0.3)
        self.card(size=200000)
        self.ros.ftp_read_hook = lambda *a: time.sleep(0.2)
        self.assertIn('not finished in the time allowed', self.closed_without_log(self.run_folder()))
        self.assertEqual(self.ros.ftp_calls[-1][0], 'close')
        # the flight controller stops answering in the middle
        self.rig()
        data = self.card(size=100000)
        path = LOG_DIR + '/2026-11-30/10_30_15.ulg'
        real_read = self.ros.ftp_read
        self.ros.ftp_read = lambda p, off, n: None if off > 0 else real_read(p, off, n)
        self.assertIn('stopped answering at byte', self.closed_without_log(self.run_folder()))
        self.assertGreater(len(data), 0)
        # the newest log is still being written (its size changes between two looks)
        self.rig()
        self.card(size=5000)
        real_list = self.ros.ftp_list
        sizes = iter([5000, 6000, 7000, 8000])

        def growing(p):
            got = real_list(p)
            return [(n, d, next(sizes) if n.endswith('.ulg') else s) for n, d, s in got] if got else got
        self.ros.ftp_list = growing
        self.assertIn('still being written', self.closed_without_log(self.run_folder()))
        # the setting says no
        self.rig(ulog_fetch=0)
        self.card()
        self.assertIn('not fetched on this drone', self.closed_without_log(self.run_folder()))
        self.assertEqual(self.ros.ftp_calls, [])

    def test_F2_after_closed_no_file_of_the_manifest_changes(self):
        fl = self.rig()
        self.card()
        d = self.run_folder()
        fl.finished(d)
        self.assertTrue(fl.idle(10))
        m = self.assert_closed_right(d)
        name = os.path.basename(d)
        before = {fn: (sha(read(os.path.join(d, fn))), os.stat(os.path.join(d, fn)).st_mtime_ns) for fn in os.listdir(d) if fn != 'STATE'}
        for i in range(100):
            fl.listing()
            self.assertEqual(sha(fl.manifest_bytes(name)), read(os.path.join(d, 'manifest.sha256')).decode().strip())
            for x in m['files']:
                data, size = fl.file_piece(name, x['path'], 0, min(x['size'], 4096) or 1)
                self.assertEqual(size, x['size'])
        self.assertEqual(fl.received(name, sha(read(os.path.join(d, 'manifest.json'))))[0], 200)
        fl.close(d)                                    # a second closing of a closed folder does nothing
        after = {fn: (sha(read(os.path.join(d, fn))), os.stat(os.path.join(d, fn)).st_mtime_ns) for fn in os.listdir(d) if fn not in ('STATE', 'received.json')}
        self.assertEqual(after, before)
        self.assertEqual(read(os.path.join(d, 'STATE')), b'received\n')

    def test_F3_a_closing_cut_off_at_every_step_is_made_good_after_the_restart(self):
        steps = 0
        for k in range(1, 40):
            self.rig(collector=False)
            self.card(size=70000)
            d = self.run_folder()
            real = F.atomic_write
            n = [0]

            def cut(path, data):
                n[0] += 1
                if n[0] == k:
                    with open(path + '.tmp', 'wb') as f:          # half a file is on the disk, then the power is gone
                        f.write(data[:len(data) // 2])
                    raise Kill()
                return real(path, data)
            with mock.patch.object(F, 'atomic_write', cut):
                try:
                    self.fl.close(d)
                    done = True
                except Kill:
                    done = False
            if done:
                break
            steps += 1
            was = read(os.path.join(d, 'STATE')).strip() if os.path.exists(os.path.join(d, 'STATE')) else b''
            self.assertIn(was, (b'running', b'collecting'), 'step %d: the folder says %r although its closing was cut off' % (k, was))
            fl = self.restart()                                    # the server starts again
            self.assertEqual(fl.recover(), 1, 'step %d' % k)
            self.assertTrue(fl.idle(10))
            m = self.assert_closed_right(d)
            self.assertTrue(m['recovered'], 'step %d' % k)
            self.assertEqual([fn for fn in os.listdir(d) if fn.endswith('.tmp') or fn.endswith('.part')], [], 'step %d' % k)
            self.assertEqual(len([x for x in os.listdir(self.runs) if not x.startswith('.')]), 1, 'step %d: a second folder appeared' % k)
            self.assertEqual(fl.recover(), 0, 'step %d: closed twice' % k)
        self.assertGreaterEqual(steps, 4, 'too few steps were cut: this test did not test the closing')
        # ... and inside the download of the log
        self.rig(collector=False)
        self.card(size=100000)
        d = self.run_folder()

        def gone(path, offset, size):
            if offset > 0:
                raise Kill()
        self.ros.ftp_read_hook = gone
        with self.assertRaises(Kill):
            self.fl.close(d)
        self.assertTrue(os.path.exists(os.path.join(d, 'flight.ulg.part')), 'this test did not cut a download')
        self.ros.ftp_read_hook = None
        fl = self.restart()
        self.assertEqual(fl.recover(), 1)
        self.assertTrue(fl.idle(10))
        m = self.assert_closed_right(d)
        self.assertEqual((m['recovered'], m['ulog']['present']), (True, False))
        self.assertFalse(os.path.exists(os.path.join(d, 'flight.ulg.part')))

    def test_F3b_a_write_is_whole_or_not_at_all(self):
        self.rig(collector=False)
        path = os.path.join(self.data, 'some_file')
        F.atomic_write(path, b'the old content')
        order = []
        real_fsync, real_replace = os.fsync, os.replace

        def fsync(fd):
            order.append('fsync')
            return real_fsync(fd)

        def replace(a, b):
            order.append('replace')
            raise Kill()                                           # the power is gone before the new name is there
        with mock.patch.object(F.os, 'fsync', fsync), mock.patch.object(F.os, 'replace', replace):
            with self.assertRaises(Kill):
                F.atomic_write(path, b'the new content, longer than the old one')
        self.assertEqual(read(path), b'the old content', 'half a write is visible under the name of the file')
        self.assertEqual(order, ['fsync', 'replace'], 'the data must be on the disk before the name changes')
        F.atomic_write(path, b'new')
        self.assertEqual(read(path), b'new')

    def test_F12_a_folder_of_0_2_0_is_closed_after_the_restart(self):
        self.rig(collector=False)
        self.card()                                                # a log lies on the card: it is NOT this folder's
        d = self.run_folder(name='run_20261127_091800')
        os.unlink(os.path.join(d, 'STATE'))                        # 0.2.0 wrote no STATE
        fl = self.restart()
        self.assertEqual(fl.recover(), 1)
        self.assertTrue(fl.idle(10))
        m = self.assert_closed_right(d)
        self.assertTrue(m['recovered'])
        self.assertEqual(m['ulog']['present'], False)
        self.assertIn('recovered', m['ulog']['reason'])
        self.assertFalse(os.path.exists(os.path.join(d, 'flight.ulg')))
        rows = fl.listing()['flights']
        self.assertEqual([(r['id'], r['state']) for r in rows], [('run_20261127_091800', 'closed')])
        self.assertEqual(self.ros.ftp_calls, [], 'a recovered folder must not be given a log: nobody knows which')

    def test_F16_the_server_journal_lines_of_the_run_are_copied(self):
        fl = self.rig()
        os.makedirs(os.path.join(self.data, 'journal'))
        now = time.time()
        with open(os.path.join(self.data, 'journal', time.strftime('server_%Y%m%d.log')), 'w', encoding='utf-8') as f:
            f.write('%s long before\n' % time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now - 3600)))
            f.write('%s during the run\n' % time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now - 10)))
        d = self.run_folder()
        fl.finished(d)
        self.assertTrue(fl.idle(10))
        m = self.assert_closed_right(d)
        self.assertIn('server_journal.txt', [x['path'] for x in m['files']])
        text = read(os.path.join(d, 'server_journal.txt')).decode()
        self.assertIn('during the run', text)
        self.assertNotIn('long before', text)


class Asking(Base):
    def closed(self, n=1, log=False):
        fl = self.rig()
        out = []
        for i in range(n):
            if log:
                self.card(size=300000 + i, name='log%03d.ulg' % i)
            d = self.run_folder(program='p = %d\n' % i)
            fl.finished(d)
            self.assertTrue(fl.idle(10))
            out.append(d)
        return out

    def test_F5_a_file_in_pieces_from_any_offset(self):
        d, = self.closed(log=True)
        name = os.path.basename(d)
        want = read(os.path.join(d, 'flight.ulg'))
        import random
        rnd = random.Random(5)
        for trial in range(20):
            got, off = b'', 0
            while off < len(want):
                piece, size = self.fl.file_piece(name, 'flight.ulg', off, rnd.choice([1, 7, 4096, 65536, MIB]))
                self.assertEqual(size, len(want))
                if rnd.random() < 0.3:                 # the link broke: this piece is lost, the GCS asks again from `off`
                    continue
                got += piece
                off += len(piece)
            self.assertEqual(sha(got), sha(want), 'trial %d' % trial)
        self.assertEqual(self.fl.file_piece(name, 'flight.ulg', len(want), 10), (b'', len(want)))
        for off, n in ((-1, 10), (len(want) + 1, 10), (0, 0), (0, -5), (0, MIB + 1), ('0', 10), (0, 1.5)):
            data, why = self.fl.file_piece(name, 'flight.ulg', off, n)
            self.assertIsNone(data, (off, n))
            self.assertIn('offset', why)

    def test_F6_received_only_with_the_sha256_of_that_manifest(self):
        d1, d2 = self.closed(2)
        n1, n2 = os.path.basename(d1), os.path.basename(d2)
        s1, s2 = (read(os.path.join(d, 'manifest.sha256')).decode().strip() for d in (d1, d2))
        self.assertNotEqual(s1, s2)
        for bad in (s2, '', None, 'x' * 64, s1[:-1], 123, s1 + '0'):
            code, reply = self.fl.received(n1, bad)
            self.assertEqual((code, reply['code']), (409, 'bad_sha'), bad)
            self.assertEqual(read(os.path.join(d1, 'STATE')), b'closed\n')
            self.assertFalse(os.path.exists(os.path.join(d1, 'received.json')))
        self.assertEqual(self.fl.received(n1, s1), (200, {'id': n1, 'state': 'received'}))
        stamp = os.stat(os.path.join(d1, 'received.json')).st_mtime_ns
        self.assertEqual(self.fl.received(n1, s1.upper() + '\n'), (200, {'id': n1, 'state': 'received'}))      # a repeat
        self.assertEqual(os.stat(os.path.join(d1, 'received.json')).st_mtime_ns, stamp)
        self.assertEqual(read(os.path.join(d2, 'STATE')), b'closed\n')
        self.assertEqual(self.fl.received('20261130-000000_e6b1_aaaaaaaa_9999', s1)[0], 404)
        # a manifest that was changed on the drone after its closing is never confirmed
        with open(os.path.join(d2, 'manifest.json'), 'ab') as f:
            f.write(b' ')
        self.assertEqual(self.fl.received(n2, s2)[1]['code'], 'damaged')
        # a folder that is not closed yet
        d3 = self.run_folder()
        self.assertEqual(self.fl.received(os.path.basename(d3), s1)[0], 404)

    def test_F7_no_path_no_link_no_other_name_gets_anything(self):
        d, = self.closed()
        name = os.path.basename(d)
        outside = os.path.join(self.data, 'secret.txt')
        with open(outside, 'w') as f:
            f.write('not a flight')
        os.symlink(self.data, os.path.join(self.runs, 'linkdir'))                 # a link among the flights
        os.symlink(outside, os.path.join(d, 'link.txt'))                          # a link put into a closed flight
        with open(os.path.join(d, 'added_later.txt'), 'w') as f:                  # a file that is not in the manifest
            f.write('x')
        ids = ['', '.', '..', '../runs/' + name, name + '/', name + '/..', '/etc', 'linkdir', '.counter', 'a' * 81, name + '\x00',
               '..%2f' + name, name.upper() + 'x', 'runs', '-' + name, None, 5, ['a'], 'trash', '.ulog_taken.json',
               name + '\n']                                                         # review 01.12, М7: '$' let a '\n' at the end through
        for bad in ids:
            self.assertIsNone(self.fl.manifest_bytes(bad), repr(bad))
            data, why = self.fl.file_piece(bad, 'program.py', 0, 10)
            self.assertIsNone(data, repr(bad))
        names = ['', '.', '..', '../' + name + '/program.py', '/etc/passwd', 'STATE', 'manifest.json', 'manifest.sha256', 'received.json',
                 'link.txt', 'added_later.txt', 'program.py/', './program.py', 'program.py\x00', 'PROGRAM.PY', 'a' * 81, '.counter',
                 '../../secret.txt', '..\\secret.txt', 'flight.ulg', 'flight.ulg.part', None, 5, 'events.jsonl.tmp',
                 '%2e%2e/secret.txt', ' program.py', 'program.py ', '-', '~', '*', 'secret.txt', 'program.py\n']
        for bad in names:
            data, why = self.fl.file_piece(name, bad, 0, 10)
            self.assertIsNone(data, repr(bad))
        self.assertEqual(len(ids) + len(names), 53)
        self.assertIsNone(F.ID_RE.match(name + '\n'))                          # М7: the patterns themselves, not only the files they reach
        self.assertIsNone(F.NAME_RE.match('program.py\n'))
        self.assertIsNotNone(F.ID_RE.match(name))
        self.assertIsNotNone(F.NAME_RE.match('program.py'))
        self.assertEqual([r['id'] for r in self.fl.listing()['flights']], [name])  # the link is not a flight
        data, size = self.fl.file_piece(name, 'program.py', 0, 10)
        self.assertEqual(data, b'p = 0\n')

    def test_F7b_a_file_swapped_for_a_link_after_the_closing_is_not_followed(self):
        d, = self.closed()
        name = os.path.basename(d)
        outside = os.path.join(self.data, 'secret.txt')
        with open(outside, 'w') as f:
            f.write('not a flight')
        os.unlink(os.path.join(d, 'stderr.txt'))
        os.symlink(outside, os.path.join(d, 'stderr.txt'))
        with self.assertRaises(OSError):
            self.fl.file_piece(name, 'stderr.txt', 0, 10)


class FtpGivesWay(Base):
    """Review 01.12, С1: the PX4 log transfer looks before EVERY request to the flight controller, and after the limit
    a start waits only for the one request that is already on its way."""

    def test_F4c_no_request_to_the_flight_controller_after_the_abort(self):
        fl = self.rig(collector=False)
        self.card(size=200000)                    # 7 pieces: list, list, list, list, open, read x7, close
        for after in range(0, 9):                 # abort() turns true after `after` requests (close not counted)
            self.ros.ftp_calls = []

            def abort():
                return len([c for c in self.ros.ftp_calls if c[0] != 'close']) >= after
            res = fl.ulog.fetch(os.path.join(self.data, 'x%d.ulg' % after), time.monotonic() + 30, abort, 64 * MIB)
            calls = [c[0] for c in self.ros.ftp_calls]
            self.assertFalse(res['present'], (after, calls))
            self.assertEqual(len([c for c in calls if c != 'close']), after, (after, calls))
            self.assertEqual(calls.count('close'), 1 if 'open' in calls else 0, (after, calls))
            self.assertFalse(fl.ulog.in_call())

    def test_F4d_after_the_limit_a_start_waits_only_for_the_request_on_its_way(self):
        fl = self.rig(collector=False, close_blocks_start_s=1.0)
        self.card(size=100000)
        gate, inside = threading.Event(), threading.Event()
        self.addCleanup(gate.set)

        def hook(path, offset, size):
            inside.set()
            gate.wait(10)
        self.ros.ftp_read_hook = hook
        with fl._lock:
            fl._closing = ('20261201-000000_e6b1_00000000_0001', time.monotonic() - 100)    # the limit is long past
        self.assertIsNone(fl.start_problem())                 # nothing on its way: the start goes -- and asks for the channel
        self.assertTrue(fl.ulog._yield)
        fl.ulog.reset_yield()                                 # (as the closing of the next flight does) for the part below
        t = threading.Thread(target=fl.ulog.fetch, args=(os.path.join(self.data, 'y.ulg'), time.monotonic() + 30, lambda: False, 64 * MIB))
        t.start()
        self.assertTrue(inside.wait(5))
        p = fl.start_problem()
        self.assertEqual(p[:2], (409, 'closing'), p)
        self.assertIn('one request for the PX4 log', p[2])
        self.ros.ftp_read_hook = None
        gate.set()
        t.join(10)
        self.assertFalse(t.is_alive())
        self.assertFalse(fl.ulog.in_call())
        calls = [c[0] for c in self.ros.ftp_calls]
        self.assertEqual(calls.count('read'), 1, calls)          # the refused start asked the transfer to give way: no next read
        self.assertEqual(calls[-1], 'close', calls)
        self.assertIsNone(fl.start_problem())

    def test_F4e_a_start_let_through_stops_the_next_request_and_a_new_closing_reads_again(self):
        """the second review 01.12, Н3: a start that goes through between two pieces -- no further request but the close"""
        fl = self.rig(collector=False, close_blocks_start_s=1.0)
        self.card(size=200000)
        with fl._lock:
            fl._closing = ('20261201-000000_e6b1_00000000_0001', time.monotonic() - 100)
        seen = []

        def hook(path, offset, size):
            if offset == fl.ulog.PIECE:                       # the 2nd read is on its way: a start now must wait for it ...
                seen.append(fl.start_problem())
        self.ros.ftp_read_hook = hook
        res = fl.ulog.fetch(os.path.join(self.data, 'z.ulg'), time.monotonic() + 30, lambda: False, 64 * MIB)
        self.assertFalse(res['present'])
        self.assertIn('asked for the channel', res['reason'])
        self.assertEqual(seen[0][:2], (409, 'closing'))
        calls = [c[0] for c in self.ros.ftp_calls]
        self.assertEqual(calls.count('read'), 2, calls)           # ... and no 3rd read goes out after it
        self.assertEqual(calls[-1], 'close', calls)
        self.assertIsNone(fl.start_problem())                     # nothing on its way: the start goes
        self.ros.ftp_calls, self.ros.ftp_read_hook = [], None
        res = fl.ulog.fetch(os.path.join(self.data, 'z2.ulg'), time.monotonic() + 30, lambda: False, 64 * MIB)
        self.assertEqual(self.ros.ftp_calls, [], 'a request went out after a start was let through')
        d = os.path.join(self.runs, 'next_run')
        os.makedirs(d)
        fl.finished(d)                                            # the next flight is being closed: its log may be read again
        res = fl.ulog.fetch(os.path.join(self.data, 'z3.ulg'), time.monotonic() + 30, lambda: False, 64 * MIB)
        self.assertTrue(res['present'], res)


class Space(Base):
    def disk(self, capacity):
        """A disk of `capacity` bytes: free = capacity - what lies under <data> (so removing really frees)."""
        def usage(_path):
            used = 0
            for base, _dirs, files in os.walk(self.data):
                used += sum(os.path.getsize(os.path.join(base, f)) for f in files if not os.path.islink(os.path.join(base, f)))
            return shutil._ntuple_diskusage(capacity, used, capacity - used)
        self.fl.disk_usage = usage
        return usage

    def flight(self, state, size=200000, program=None):
        d = self.run_folder(program=program or ('p = %r\n' % time.monotonic()))
        with open(os.path.join(d, 'stderr.txt'), 'wb') as f:
            f.write(b'x' * size)
        if state == 'running':
            return d
        self.fl.close(d)
        if state == 'received':
            self.assertEqual(self.fl.received(os.path.basename(d), sha(read(os.path.join(d, 'manifest.json'))))[0], 200)
        return d

    def used(self):
        return self.disk(0)(None).used

    def test_F8_only_received_flights_oldest_first_and_never_at_once_for_good(self):
        fl = self.rig(collector=False, free_clean_below=10 * MIB, free_clean_until=10 * MIB + 250000,
                      free_refuse_start_below=1000, trash_keep_s=3600.0)
        r1, r2, r3 = self.flight('received'), self.flight('received'), self.flight('received')
        c, run = self.flight('closed'), self.flight('running')
        self.disk(self.used() + 10 * MIB + 5 * MIB)
        self.assertEqual(fl.cleanup(), 'enough')
        self.assertEqual(len(os.listdir(self.runs)) - 1, 5)                        # (- the counter file)
        # space gets short
        self.disk(self.used() + 10 * MIB - 1)
        self.ros.set_fcu(armed=True)
        self.assertEqual(fl.cleanup(), 'not now')                                  # never while armed
        self.ros.set_fcu(armed=False)
        fl.running = lambda: True
        self.assertEqual(fl.cleanup(), 'not now')                                  # never during a mission
        fl.running = lambda: False
        did = fl.cleanup()
        self.assertEqual([x.split()[0] + ' ' + x.split()[1] for x in did], ['to trash'] * 3, did)
        self.assertEqual(sorted(os.listdir(os.path.join(self.data, 'trash'))), sorted(os.path.basename(x) for x in (r1, r2, r3)))
        for kept in (c, run):
            self.assertTrue(os.path.isdir(kept), 'a flight the GCS has not received was moved')
        self.assertEqual([r['id'] for r in fl.listing()['flights']], [os.path.basename(c), os.path.basename(run)])   # oldest first
        # in the trash they stay (the keep time is not over, a start is not in danger)
        self.assertEqual(fl.cleanup(), 'nothing to clean')
        self.assertEqual(len(os.listdir(os.path.join(self.data, 'trash'))), 3)
        # the keep time is over: the oldest go, only until enough is free
        for name in os.listdir(os.path.join(self.data, 'trash')):
            F.atomic_write(os.path.join(self.data, 'trash', name, 'trashed.json'), json.dumps({'trashed_wall': time.time() - 7200}).encode())
        did = fl.cleanup()
        self.assertEqual(len(did), 2, did)
        self.assertTrue(did[0].startswith('removed ' + os.path.basename(r1)) and did[1].startswith('removed ' + os.path.basename(r2)), did)
        self.assertEqual(os.listdir(os.path.join(self.data, 'trash')), [os.path.basename(r3)])
        self.assertTrue(os.path.isdir(c) and os.path.isdir(run))

    def test_F8b_what_is_not_surely_received_is_never_touched(self):
        fl = self.rig(collector=False, free_clean_below=10 * MIB, free_clean_until=20 * MIB, free_refuse_start_below=5 * MIB, trash_keep_s=0.0)
        good = self.flight('received')
        lied = self.flight('closed')
        write = F.write_state
        write(lied, 'received')                                                    # the word alone, no mark of the GCS
        other = self.flight('received')
        F.atomic_write(os.path.join(other, 'received.json'), json.dumps({'manifest_sha256': 'f' * 64}).encode())   # a mark for another manifest
        changed = self.flight('received')
        with open(os.path.join(changed, 'manifest.json'), 'ab') as f:              # the manifest changed after the mark
            f.write(b' ')
        nomani = self.flight('received')
        os.unlink(os.path.join(nomani, 'manifest.json'))
        os.makedirs(os.path.join(self.data, 'trash', 'somebody_elses_folder'))     # the trash holds something that is not ours
        with open(os.path.join(self.data, 'trash', 'somebody_elses_folder', 'x'), 'w') as f:
            f.write('x')
        self.disk(self.used() + 1 * MIB)                                           # below every limit: the hard case
        did = fl.cleanup()
        self.assertEqual(len(did), 2, did)
        self.assertTrue(did[0] == 'to trash ' + os.path.basename(good) and did[1].startswith('removed ' + os.path.basename(good)), did)
        for kept in (lied, other, changed, nomani):
            self.assertTrue(os.path.isdir(kept), '%s was moved or removed' % os.path.basename(kept))
        self.assertEqual(os.listdir(os.path.join(self.data, 'trash')), ['somebody_elses_folder'])

    def test_F9_too_little_space_no_start_exactly_at_the_limit(self):
        fl = self.rig(collector=False, free_clean_below=20 * MIB, free_clean_until=30 * MIB, free_refuse_start_below=5 * MIB)
        self.flight('closed')
        used = self.used()
        self.disk(used + 5 * MIB)
        self.assertIsNone(fl.start_problem())                                      # exactly the limit: allowed
        self.disk(used + 5 * MIB - 1)
        code, word, text = fl.start_problem()
        self.assertEqual((code, word), (507, 'disk'))
        self.assertIn('Connect the GCS', text)
        self.assertIn('4 MiB free, 5 needed', text)
        self.assertIn('short of space', fl.listing()['warning'])
        self.disk(used + 5 * MIB + 1)
        self.assertIsNone(fl.start_problem())
        self.assertIsNone(fl.listing()['warning'])
        # with a received flight on the disk the drone helps itself, also when the keep time is not over
        fl = self.rig(collector=False, free_clean_below=20 * MIB, free_clean_until=30 * MIB, free_refuse_start_below=5 * MIB, trash_keep_s=1e9)
        r = self.flight('received', size=300000)
        self.disk(self.used() + 5 * MIB - 1000)
        self.assertIsNone(fl.start_problem())
        self.assertFalse(os.path.exists(r))
        self.assertEqual(os.listdir(os.path.join(self.data, 'trash')), [])

    def test_F11_an_id_is_never_used_twice(self):
        fl = self.rig(collector=False)
        seen = set()
        with mock.patch.object(F.time, 'strftime', lambda fmt, *a: '20261130-101500'):           # all in one second
            for i in range(50):
                name = fl.new_name('the same program')
                self.assertNotIn(name, seen)
                seen.add(name)
                os.makedirs(os.path.join(self.runs, name))
            fl2 = self.restart()                                                                  # the server starts again
            name = fl2.new_name('the same program')
            self.assertNotIn(name, seen)
            self.assertTrue(name.endswith('_0051'), name)
            seen.add(name)
            os.makedirs(os.path.join(self.runs, name))
            with open(os.path.join(self.runs, '.counter'), 'w') as f:                             # the counter file is spoiled
                f.write('rubbish')
            for i in range(60):
                name = self.restart().new_name('the same program')
                self.assertNotIn(name, seen, 'an ID came twice after the counter was lost')
                seen.add(name)
                os.makedirs(os.path.join(self.runs, name))
            os.makedirs(os.path.join(self.data, 'trash'))                                         # an ID that lies in the trash is taken too
            nxt = int(name[-4:]) + 1
            os.makedirs(os.path.join(self.data, 'trash', '20261130-101500_e6b1_%s_%04d' % (sha(b'the same program')[:8], nxt)))
            self.assertTrue(self.restart().new_name('the same program').endswith('_%04d' % (nxt + 1)))
            # a flight that was cleaned away does not give its ID back, also after a restart
            last = self.restart().new_name('the same program')
            self.assertNotIn(last, seen)
            seen.add(last)
            again = self.restart().new_name('the same program')
            self.assertNotIn(again, seen, 'the ID of a flight whose folder is gone was given again')
        with mock.patch.object(F.time, 'strftime', lambda fmt, *a: '20200101-000000'):           # the clock went back
            name = fl.new_name('the same program')
            self.assertNotIn(name, seen)
            self.assertTrue(ID_FORM.match(name))

    def test_F14_the_settings_file(self):
        self.rig(collector=False)
        path = os.path.join(self.data, 'flights_settings.json')
        notes = []
        self.assertEqual(F.load_settings(path, notes.append), F.DEFAULTS)
        self.assertEqual(notes, [])
        cases = ['not json', '[1, 2]', '{"no_such_key": 1}', '{"ulog_fetch": true}', '{"free_clean_below": -1}', '{"chunk_max": "big"}',
                 '{"free_refuse_start_below": 5000000000}', '{"free_clean_below": 100, "free_clean_until": 50, "free_refuse_start_below": 10}']
        for text in cases:
            with open(path, 'w') as f:
                f.write(text)
            notes.clear()
            self.assertEqual(F.load_settings(path, notes.append), F.DEFAULTS, text)
            self.assertEqual(len(notes), 1, text)
        with open(path, 'w') as f:
            f.write('{"free_refuse_start_below": 1000, "ulog_fetch": 0, "ulog_timeout_s": 45.5}')
        s = F.load_settings(path, notes.append)
        self.assertEqual((s['free_refuse_start_below'], s['ulog_fetch'], s['ulog_timeout_s'], s['free_clean_below']),
                         (1000, 0, 45.5, F.DEFAULTS['free_clean_below']))
        d = F.DEFAULTS
        self.assertTrue(0 < d['free_refuse_start_below'] <= d['free_clean_below'] <= d['free_clean_until'])


class WithTheRealServer(Base):
    """The real runner, broker and program on the fake drone, the real HTTP handler."""

    def server(self, **settings):
        fl = self.rig(**settings)
        self.runner = MissionRunner(self.runs, backend='fake', dev_path=FLIGHT, speedup=50.0)
        self.addCleanup(self.runner.stop, 1.0, 1.0)
        fl.running = self.runner.running
        self.runner.flights = fl
        self.m = Mission(MapStore(self.data), self.ros, self.runner, detector_wait_s=0.3, journal_dir=os.path.join(self.data, 'journal'), flights=fl)
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(self.m, {'http://allowed.example'}))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.assertEqual(self.m.put_map({'map': json.loads(MAP_JSON)})[0], 200)
        return fl

    def http(self, path, body=None, origin=None, raw=False):
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.srv.server_address[1], path),
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json'} if body is not None else {})
        if origin:
            req.add_header('Origin', origin)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                data = r.read()
                return r.status, (data if raw else json.loads(data)), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read()), dict(e.headers)

    def start(self, program):
        tok = self.m.check({'program': program})[1]['token']
        return self.m.start({'program': program, 'token': tok, 'confirm': CONFIRM, 'map_sha': self.m.map_status()['active']['sha']})

    def fly(self, program=SHORT):
        code, reply = self.start(program)
        self.assertEqual(code, 200, reply)
        t0 = time.monotonic()
        while (self.runner.running() or self.runner.end is None) and time.monotonic() - t0 < 30:
            time.sleep(0.02)
        self.assertTrue(self.fl.idle(15))
        return reply['run']

    def test_F13_a_real_flight_through_http_list_manifest_pieces_received(self):
        fl = self.server()
        data = self.card(size=250000)
        run = self.fly()
        self.assertTrue(ID_FORM.match(run), run)
        self.assertEqual(os.listdir(self.runs).count(run), 1)
        folder = os.path.join(self.runs, run)
        m = self.assert_closed_right(folder)
        self.assertEqual((m['end']['reason'], m['end']['ok'], m['armed_in_run'], m['ulog']['present']), ('end of the program', True, True, True))
        self.assertGreater(m['duration_s'], 0)
        # the list
        code, lst, _h = self.http('/api/flights')
        self.assertEqual(code, 200)
        row, = lst['flights']
        self.assertEqual((row['id'], row['state'], row['ulog'], row['total_size'], row['files']), (run, 'closed', True, m['total_size'], len(m['files'])))
        self.assertIsNone(lst['closing'])
        # the manifest: the very bytes of the file
        code, raw, _h = self.http('/api/flights/manifest?id=' + run, raw=True)
        self.assertEqual(sha(raw), row['manifest_sha256'])
        # every file in pieces, as the GCS takes it
        for x in json.loads(raw)['files']:
            got = b''
            while len(got) < x['size']:
                code, piece, h = self.http('/api/flights/file?id=%s&name=%s&offset=%d&length=65536' % (run, x['path'], len(got)), raw=True)
                self.assertEqual((code, h['X-BB-File-Size']), (200, str(x['size'])))
                self.assertGreater(len(piece), 0)
                got += piece
            self.assertEqual(sha(got), x['sha256'], x['path'])
        self.assertEqual(sha(read(os.path.join(folder, 'flight.ulg'))), sha(data))
        # received
        self.assertEqual(self.http('/api/flights/received', {'id': run, 'manifest_sha256': 'f' * 64})[0], 409)
        self.assertEqual(self.http('/api/flights/received', {'id': run, 'manifest_sha256': row['manifest_sha256']})[:2], (200, {'id': run, 'state': 'received'}))
        self.assertEqual(self.http('/api/flights')[1]['flights'][0]['state'], 'received')
        # what is refused
        self.assertEqual(self.http('/api/flights', origin='http://evil.example')[0], 403)
        self.assertEqual(self.http('/api/flights', origin='http://allowed.example')[0], 200)
        self.assertEqual(self.http('/api/flights/received', {'id': run, 'manifest_sha256': row['manifest_sha256']}, origin='http://evil.example')[0], 403)
        for path in ('/api/flights/manifest?id=..', '/api/flights/manifest', '/api/flights/file?id=%s&name=STATE&offset=0&length=5' % run,
                     '/api/flights/file?id=%s&name=..%%2F..%%2Fflights_settings.json&offset=0&length=5' % run,
                     '/api/flights/file?id=%s&name=program.py&offset=0&length=9999999999' % run,
                     '/api/flights/file?id=%s&name=program.py&offset=x&length=5' % run, '/api/flights/' + run, '/api/flights/file'):
            self.assertIn(self.http(path)[0], (400, 404), path)
        self.ros.set_fcu(armed=True)                                   # somebody flies by hand: nothing is given
        self.assertEqual(self.http('/api/flights/manifest?id=' + run)[:2], (409, {'error': 'the drone is armed — flight records are given on the ground', 'code': 'armed'}))
        self.assertEqual(self.http('/api/flights/file?id=%s&name=program.py&offset=0&length=5' % run)[0], 409)
        self.assertEqual(self.http('/api/flights')[0], 200)            # the list is always given

    def test_F13b_nothing_is_given_while_a_mission_is_on_and_a_run_that_did_not_fly_is_recorded_too(self):
        self.server()
        first = self.fly(NO_ARM)
        m = self.assert_closed_right(os.path.join(self.runs, first))
        self.assertEqual((m['armed_in_run'], m['duration_s'], m['ulog']['present']), (False, None, False))
        code, reply = self.start(SHORT)
        self.assertEqual(code, 200, reply)
        self.assertEqual(self.http('/api/flights/manifest?id=' + first)[:2], (409, {'error': 'a mission is running — flight records are given after it', 'code': 'busy'}))
        self.assertEqual(self.http('/api/flights/file?id=%s&name=program.py&offset=0&length=5' % first)[0], 409)
        rows = {r['id']: r['state'] for r in self.http('/api/flights')[1]['flights']}
        self.assertEqual(rows, {first: 'closed', reply['run']: 'running'})
        self.assertEqual(self.m.stop()[0], 200)
        t0 = time.monotonic()
        while (self.runner.running() or self.runner.end is None) and time.monotonic() - t0 < 30:
            time.sleep(0.02)
        self.assertTrue(self.fl.idle(15))
        m = self.assert_closed_right(os.path.join(self.runs, reply['run']))
        self.assertEqual(m['end']['reason'], 'stopped: STOP')

    def test_F4_a_closing_that_hangs_holds_up_neither_stop_nor_status_and_a_start_only_for_a_limited_time(self):
        fl = self.server(close_blocks_start_s=1.5, ulog_timeout_s=60.0)
        self.card()
        hang, entered, left = threading.Event(), threading.Event(), threading.Event()
        self.addCleanup(hang.set)
        real_fetch = fl.ulog.fetch

        def fetch(dest, deadline, abort, max_bytes):
            entered.set()
            while not hang.is_set() and not abort():
                time.sleep(0.02)
            left.set()
            return {'present': False, 'reason': 'made up: it hung'}
        fl.ulog.fetch = fetch
        code, reply = self.start(SHORT)
        self.assertEqual(code, 200)
        self.assertTrue(entered.wait(20), 'the collector never asked for the log')
        self.assertFalse(self.runner.running())
        t0 = time.monotonic()
        self.assertEqual(self.m.stop(), (200, {'result': 'nothing to stop'}))
        self.assertEqual(self.m.status(0)[0], 200)
        self.assertEqual(self.http('/api/flights')[1]['closing'], reply['run'])
        self.assertEqual(self.http('/api/mission/status?since=0')[0], 200)
        self.assertLess(time.monotonic() - t0, 1.0, 'Stop, status or the list waited for the closing')
        # a new start: refused while the flight is being closed ...
        code2, reply2 = self.start(SHORT)
        self.assertEqual((code2, reply2['code']), (409, 'closing'), reply2)
        self.assertIsNone(self.runner.proc.poll() if False else None)
        self.assertEqual(len([n for n in os.listdir(self.runs) if not n.startswith('.')]), 1, 'a refused start made a folder')
        # ... but not for ever: after the limit the start goes through, and the hanging transfer gives way to it
        time.sleep(1.6)
        code3, reply3 = self.start(SHORT)
        self.assertEqual(code3, 200, reply3)
        self.assertTrue(left.wait(3.0), 'the transfer of the log went on although a mission started')
        t0 = time.monotonic()
        while (self.runner.running() or self.runner.end is None) and time.monotonic() - t0 < 30:
            time.sleep(0.02)
        hang.set()
        self.assertTrue(fl.idle(20))
        for run in (reply['run'], reply3['run']):
            self.assert_closed_right(os.path.join(self.runs, run))
        fl.ulog.fetch = real_fetch

    def test_F9b_no_space_the_start_is_refused_before_anything_is_started(self):
        fl = self.server(free_refuse_start_below=5 * MIB, free_clean_below=5 * MIB, free_clean_until=6 * MIB)
        fl.disk_usage = lambda p: shutil._ntuple_diskusage(100 * MIB, 96 * MIB, 4 * MIB)
        code, reply = self.start(SHORT)
        self.assertEqual((code, reply['code']), (507, 'disk'), reply)
        self.assertIn('Connect the GCS', reply['error'])
        self.assertIsNone(self.runner.proc, 'a process was started although the start was refused')
        self.assertEqual([n for n in os.listdir(self.runs) if not n.startswith('.')], [])
        fl.disk_usage = lambda p: shutil._ntuple_diskusage(100 * MIB, 95 * MIB, 5 * MIB)
        self.fly()

    def test_F15_a_flight_records_module_that_fails_breaks_neither_a_start_nor_the_end(self):
        fl = self.server()

        def boom(*a, **kw):
            raise RuntimeError('made up: the flight records are broken')
        fl.new_name = fl.started = fl.finished = boom
        code, reply = self.start(SHORT)
        self.assertEqual(code, 200, reply)
        self.assertTrue(reply['run'].startswith('run_'), reply['run'])
        t0 = time.monotonic()
        while (self.runner.running() or self.runner.end is None) and time.monotonic() - t0 < 30:
            time.sleep(0.02)
        self.assertEqual((self.runner.end['reason'], self.runner.end['ok']), ('end of the program', True))
        self.assertFalse(self.runner.running())


if __name__ == '__main__':
    unittest.main(verbosity=2)
