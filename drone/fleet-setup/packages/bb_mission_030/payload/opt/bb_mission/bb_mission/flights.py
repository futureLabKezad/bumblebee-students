"""Flight records (bb_mission 0.3.0, 30.11.2026). The owner: "flight records must be done, through the GCS,
so that a file can be downloaded or deleted there".

One flight = ONE folder (the run folder of the mission runner, no copy), named by its ID
    YYYYMMDD-HHMMSS_<drone>_<first 8 hex of the program's sha256>_<NNNN>
(NNNN: a counter kept on disk -- the Pi's clock may be wrong without a network, two flights never share an ID).
The folder is written ONLY on the drone; nothing here depends on Wi-Fi.

State of a folder (file STATE, one word, written atomically):
    running     the mission is on (the runner writes program.py, map.json, meta.json, events.jsonl, stderr.txt)
    collecting  the run is over; the collector adds the PX4 log (if it can) and the server journal lines
    closed      manifest.json (every file with size and sha256) and manifest.sha256 are written;
                from here on NO file named in the manifest ever changes
    received    the GCS has told the drone it holds a verified copy (it names the sha256 of manifest.json)

The GCS pulls: list -> manifest -> files in pieces (offset, length: an interrupted transfer goes on from where it
stopped) -> it checks every sha256 -> "received". The drone is a buffer: when space is short the OLDEST received
flights are moved to <data>/trash, and removed from the trash only after KEEP hours or when a start would otherwise be
refused for lack of space. A flight that was not received is never moved or removed. Too little space and nothing to
clean: a warning in the list and NO start of a new mission (before arming).

Nothing in here may hold up a Stop or the status answers: the collector is a thread of its own with its own lock,
it never takes the locks of Mission or MissionRunner, and every wait has a limit.
"""
import hashlib
import json
import os
import queue
import re
import shutil
import sys
import threading
import time

ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,79}\Z')          # \Z: '$' would let 'x\n' through (review 01.12, М7)
NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}\Z')
STATES = ('running', 'collecting', 'closed', 'received')
NOT_IN_MANIFEST = ('STATE', 'manifest.json', 'manifest.sha256', 'received.json')
ULOG_NAME = 'flight.ulg'
MIB = 1024 * 1024

# Defaults; <data>/flights_settings.json may override any of them (numbers only; a bad file = these defaults).
DEFAULTS = {
    'ulog_fetch': 1,                        # 0 = never ask the flight controller for its log
    'ulog_timeout_s': 120.0,                # the whole download of one PX4 log, at most
    'ulog_max_bytes': 64 * MIB,             # a bigger log is not fetched (it stays on the flight controller's card)
    'disarm_wait_s': 30.0,                  # after the end of a run: wait this long for "disarmed" before the log is asked
    'close_blocks_start_s': 150.0,          # a new mission is refused while the last flight is being closed, at most this long
    'free_clean_below': 1024 * MIB,         # P1: less free space than this -> received flights go to the trash, oldest first
    'free_clean_until': 2048 * MIB,         # P2: ... and the trash is emptied (oldest first) until this much is free
    'free_refuse_start_below': 300 * MIB,   # P3: less than this and nothing left to clean -> no start of a new mission
    'trash_keep_s': 24 * 3600.0,            # a flight stays in the trash this long (unless P3 is hit)
    'chunk_max': MIB,                       # the biggest piece of a file one request gets
    'journal_max_bytes': 256 * 1024,        # of the server journal copied into a flight
}


def age_key(name):
    """Oldest first: by the date and time of the ID, then by its counter (several flights may start in one second;
    the sha of the program, which stands between them in the name, says nothing about the order)."""
    m = re.match(r'^(\d{8})-(\d{6})_[a-z0-9]+_[0-9a-f]{8}_(\d+)$', name) or re.match(r'^run_(\d{8})_(\d{6})()$', name)
    return (m.group(1) + m.group(2), int(m.group(3) or 0), name) if m else ('', 0, name)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def atomic_write(path, data):
    """Whole or not at all: tmp file -> fsync -> rename (a power cut never leaves half a file under this name)."""
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_state(folder):
    try:
        with open(os.path.join(folder, 'STATE'), encoding='ascii') as f:
            s = f.read(40).strip()
    except (OSError, UnicodeDecodeError):
        return None
    return s if s in STATES else None


def write_state(folder, state):
    assert state in STATES
    atomic_write(os.path.join(folder, 'STATE'), (state + '\n').encode('ascii'))


def load_settings(path, note=None):
    s = dict(DEFAULTS)
    try:
        with open(path, encoding='utf-8') as f:
            got = json.load(f)
    except FileNotFoundError:
        return s
    except (OSError, ValueError) as e:
        if note:
            note('flights: cannot read %s (%r) -- the defaults are used' % (path, e))
        return s
    bad = [k for k, v in (got.items() if isinstance(got, dict) else [('?', None)])
           if k not in DEFAULTS or isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < 1e15]
    if bad or not isinstance(got, dict):
        if note:
            note('flights: bad values in %s (%s) -- the defaults are used' % (path, ', '.join(map(str, bad))[:200]))
        return s
    s.update(got)
    if not (s['free_refuse_start_below'] <= s['free_clean_below'] <= s['free_clean_until']):
        if note:
            note('flights: %s must hold free_refuse_start_below <= free_clean_below <= free_clean_until -- the defaults are used' % path)
        return dict(DEFAULTS)
    return s


class Flights:
    def __init__(self, data_dir, runs_dir, ros, running=None, settings=None, drone=None, note=None, ulog=None,
                 journal_dir=None, start_collector=True):
        self.data_dir, self.runs_dir, self.ros = data_dir, runs_dir, ros
        self.trash_dir = os.path.join(data_dir, 'trash')
        self.journal_dir = journal_dir
        self.running = running or (lambda: False)       # is a mission on (MissionRunner.running)
        self.s = dict(DEFAULTS)
        self.s.update(settings or {})
        self.drone = re.sub(r'[^a-z0-9]', '', str(drone or 'drone').lower().split('-')[-1])[:12] or 'drone'
        self.note = note or (lambda text: sys.stderr.write('[flights] %s\n' % text))
        self.ulog = ulog                                 # an object with fetch(...), or None (no PX4 log)
        self.disk_usage = shutil.disk_usage              # tests replace it
        self._lock = threading.Lock()                    # the small state below only; never held while a disk is touched
        self._closing = None                             # (folder name, monotonic time it was handed over)
        self._counter_lock = threading.Lock()
        self._q = queue.Queue()
        self._thread = None
        if start_collector:
            self._thread = threading.Thread(target=self._collector, daemon=True)
            self._thread.start()

    # --- the three hooks of the mission runner (each is called inside try/except there) -----------------------
    def new_name(self, program):
        """The name of the next run folder = the flight's ID."""
        with self._counter_lock:
            path = os.path.join(self.runs_dir, '.counter')
            try:
                with open(path, encoding='ascii') as f:
                    n = int(f.read(20).strip())
            except (OSError, ValueError):
                n = 0
            sha8 = hashlib.sha256(program.encode('utf-8', 'replace')).hexdigest()[:8]
            while True:
                n = n + 1 if n < 999999 else 1
                name = '%s_%s_%s_%04d' % (time.strftime('%Y%m%d-%H%M%S'), self.drone, sha8, n)
                if not os.path.lexists(os.path.join(self.runs_dir, name)) and not os.path.lexists(os.path.join(self.trash_dir, name)):
                    break
            os.makedirs(self.runs_dir, exist_ok=True)
            atomic_write(path, ('%d\n' % n).encode('ascii'))
            return name

    def started(self, run_dir):
        write_state(run_dir, 'running')

    def finished(self, run_dir):
        """The run's record is complete (its `end` is written). Called by the runner's reader thread BEFORE the
        runner stops being "running": from this instant a new start sees that a flight is being closed."""
        with self._lock:
            self._closing = (os.path.basename(run_dir), time.monotonic())
        reset = getattr(self.ulog, 'reset_yield', None)
        if reset is not None:
            reset()                                       # a new closing: the PX4 log of this flight may be read again
        self._q.put((run_dir, False))

    # --- closing a flight ---------------------------------------------------------------------------------------
    def recover(self):
        """At the server's start: every folder that is not closed (a crash, a power cut, a run of bb_mission 0.2.0)
        is closed now, without asking the flight controller for a log (nobody knows which log would be its)."""
        n = 0
        for name in self._names(self.runs_dir):
            folder = os.path.join(self.runs_dir, name)
            if read_state(folder) not in ('closed', 'received'):
                self._q.put((folder, True))
                n += 1
        return n

    def _collector(self):
        while True:
            folder, recovered = self._q.get()
            try:
                self.close(folder, recovered)
            except Exception as e:                       # a flight that cannot be closed never stops the next one
                self.note('flights: closing %s failed: %r' % (os.path.basename(folder), e))
            finally:
                with self._lock:
                    if self._closing and self._closing[0] == os.path.basename(folder):
                        self._closing = None
                self._q.task_done()
            try:
                self.cleanup()
            except Exception as e:
                self.note('flights: cleanup failed: %r' % (e,))

    def close(self, folder, recovered=False):
        name = os.path.basename(folder)
        if read_state(folder) in ('closed', 'received') and os.path.isfile(os.path.join(folder, 'manifest.sha256')):
            return
        write_state(folder, 'collecting')
        for stale in ('manifest.json', 'manifest.sha256', 'manifest.json.tmp', 'manifest.sha256.tmp', ULOG_NAME + '.part'):
            try:                                         # leftovers of a closing that was cut off: made again below
                os.unlink(os.path.join(folder, stale))
            except OSError:
                pass
        facts = self._facts(folder)
        ulog = {'present': False, 'reason': 'recovered after a restart: the log was not asked for' if recovered else 'not asked'}
        if not recovered:
            ulog = self._ulog(folder, facts)
        self._journal_lines(folder, facts)
        files, total = [], 0
        for fn in sorted(os.listdir(folder)):
            p = os.path.join(folder, fn)
            if fn in NOT_IN_MANIFEST or fn.endswith('.tmp') or fn.endswith('.part'):
                continue
            if not NAME_RE.match(fn) or os.path.islink(p) or not os.path.isfile(p):
                self.note('flights: %s: "%s" is not a plain file with a plain name -- left out of the manifest' % (name, fn[:80]))
                continue
            size = os.path.getsize(p)
            files.append({'path': fn, 'size': size, 'sha256': sha256_file(p)})
            total += size
        manifest = {'format': 1, 'id': name, 'drone': self.drone, 'server_version': _version(),
                    'recovered': bool(recovered), 'closed_wall': round(time.time(), 3),
                    'started_wall': facts['started_wall'], 'ended_wall': facts['ended_wall'], 'duration_s': facts['duration_s'],
                    'armed_in_run': facts['armed'], 'end': facts['end'], 'events_complete': facts['events_complete'],
                    'ulog': ulog, 'files': files, 'total_size': total}
        data = (json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True) + '\n').encode('utf-8')
        atomic_write(os.path.join(folder, 'manifest.json'), data)
        atomic_write(os.path.join(folder, 'manifest.sha256'), (hashlib.sha256(data).hexdigest() + '\n').encode('ascii'))
        write_state(folder, 'closed')                    # the last step: only now the GCS may take the folder
        self.note('flights: %s closed: %d files, %d bytes, PX4 log %s' % (name, len(files), total, 'yes' if ulog.get('present') else 'no (%s)' % ulog.get('reason')))

    def _facts(self, folder):
        """What events.jsonl says: start, end, duration from the takeoff to the end, was the drone armed."""
        f = {'started_wall': None, 'ended_wall': None, 'duration_s': None, 'armed': False, 'end': None, 'events_complete': False}
        t_takeoff = None
        try:
            with open(os.path.join(folder, 'events.jsonl'), encoding='utf-8', errors='replace') as fh:
                for line in fh:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(e, dict):
                        continue
                    w = e.get('wall') if isinstance(e.get('wall'), (int, float)) else None
                    if f['started_wall'] is None and w is not None:
                        f['started_wall'] = w
                    if e.get('type') == 'pos' and e.get('armed'):
                        f['armed'] = True
                    if e.get('type') == 'event' and str(e.get('text', '')).startswith('arming and takeoff') and t_takeoff is None:
                        t_takeoff = w
                    if e.get('type') == 'end':
                        f['end'] = {'ok': e.get('ok'), 'reason': str(e.get('reason', ''))[:300], 'armed': e.get('armed')}
                        f['ended_wall'] = w
                        f['events_complete'] = True
        except OSError:
            pass
        if t_takeoff is not None and f['ended_wall'] is not None:
            f['duration_s'] = round(max(0.0, f['ended_wall'] - t_takeoff), 1)
        return f

    def _disarmed(self):
        st = self.ros.fcu_state()
        return st.get('connected') and st.get('age', 1e9) <= 3.0 and st.get('armed') is False

    def _ulog(self, folder, facts):
        if not self.s['ulog_fetch'] or self.ulog is None:
            return {'present': False, 'reason': 'the PX4 log is not fetched on this drone (setting or no way to read it)'}
        if not facts['armed']:
            return {'present': False, 'reason': 'the run did not arm the drone: there is no log of it'}
        t_end = time.monotonic() + self.s['disarm_wait_s']
        while not self._disarmed():
            if time.monotonic() >= t_end or self.running():
                return {'present': False, 'reason': 'the drone was not seen disarmed within %.0f s: the log stays on the flight controller' % self.s['disarm_wait_s']}
            time.sleep(0.2)

        def abort():                                     # never a transfer in flight or during the next mission
            return self.running() or not self._disarmed()
        try:
            res = self.ulog.fetch(os.path.join(folder, ULOG_NAME), time.monotonic() + self.s['ulog_timeout_s'],
                                  abort, int(self.s['ulog_max_bytes']))
        except Exception as e:
            res = {'present': False, 'reason': 'error while reading the log: %r' % (e,)}
        try:
            os.unlink(os.path.join(folder, ULOG_NAME + '.part'))
        except OSError:
            pass
        if not res.get('present'):
            try:
                os.unlink(os.path.join(folder, ULOG_NAME))
            except OSError:
                pass
        return res

    def _journal_lines(self, folder, facts):
        """The server's own journal lines of the time of this run (what was said about the sandbox, the map, a stop)."""
        if not self.journal_dir or facts['started_wall'] is None:
            return
        t0, t1 = facts['started_wall'] - 5.0, (facts['ended_wall'] or time.time()) + 5.0
        out, size = [], 0
        try:
            for day in sorted({time.strftime('%Y%m%d', time.localtime(t)) for t in (t0, t1)}):
                path = os.path.join(self.journal_dir, 'server_%s.log' % day)
                if not os.path.isfile(path):
                    continue
                with open(path, encoding='utf-8', errors='replace') as f:
                    for line in f:
                        try:
                            t = time.mktime(time.strptime(line[:19], '%Y-%m-%d %H:%M:%S'))
                        except ValueError:
                            continue
                        if t0 <= t <= t1 and size < self.s['journal_max_bytes']:
                            out.append(line)
                            size += len(line)
            if out:
                atomic_write(os.path.join(folder, 'server_journal.txt'), ''.join(out).encode('utf-8'))
        except OSError as e:
            self.note('flights: %s: the server journal was not copied: %r' % (os.path.basename(folder), e))

    # --- what the GCS asks ---------------------------------------------------------------------------------------
    def _names(self, base):
        try:
            names = os.listdir(base)
        except OSError:
            return []
        return sorted((n for n in names if ID_RE.match(n) and not os.path.islink(os.path.join(base, n)) and os.path.isdir(os.path.join(base, n))),
                      key=age_key)

    def space(self):
        try:
            u = self.disk_usage(self.runs_dir)
            return int(u.free), int(u.total)
        except OSError:
            return None, None

    def listing(self):
        flights = []
        for name in self._names(self.runs_dir)[-500:]:
            folder = os.path.join(self.runs_dir, name)
            st = read_state(folder) or 'running'
            row = {'id': name, 'state': st}
            if st in ('closed', 'received'):
                try:
                    with open(os.path.join(folder, 'manifest.json'), 'rb') as f:
                        m = json.loads(f.read(4 * MIB))
                    with open(os.path.join(folder, 'manifest.sha256'), encoding='ascii') as f:
                        row['manifest_sha256'] = f.read(80).strip()
                    row.update(started_wall=m.get('started_wall'), ended_wall=m.get('ended_wall'), duration_s=m.get('duration_s'),
                               end=m.get('end'), total_size=m.get('total_size'), files=len(m.get('files') or []),
                               ulog=bool((m.get('ulog') or {}).get('present')), recovered=bool(m.get('recovered')))
                except (OSError, ValueError) as e:
                    row['state'], row['problem'] = 'damaged', 'the manifest cannot be read: %s' % type(e).__name__
            flights.append(row)
        free, total = self.space()
        with self._lock:
            closing = self._closing[0] if self._closing else None
        warn = None
        if free is not None and free < self.s['free_refuse_start_below']:
            warn = 'the drone is short of space: connect the GCS so that it takes the flights'
        return {'flights': flights, 'free_bytes': free, 'total_bytes': total, 'closing': closing, 'warning': warn,
                'limits': {k: self.s[k] for k in ('free_clean_below', 'free_clean_until', 'free_refuse_start_below', 'chunk_max')}}

    def _closed_folder(self, flight_id):
        if not isinstance(flight_id, str) or not ID_RE.match(flight_id):
            return None
        folder = os.path.join(self.runs_dir, flight_id)
        if os.path.islink(folder) or not os.path.isdir(folder) or read_state(folder) not in ('closed', 'received'):
            return None
        return folder

    def manifest_bytes(self, flight_id):
        folder = self._closed_folder(flight_id)
        if folder is None:
            return None
        try:
            with open(os.path.join(folder, 'manifest.json'), 'rb') as f:
                return f.read(4 * MIB)
        except OSError:
            return None

    def file_piece(self, flight_id, name, offset, length):
        """-> (bytes, total size) of a file NAMED IN THE MANIFEST, or (None, why)."""
        folder = self._closed_folder(flight_id)
        if folder is None:
            return None, 'no such closed flight'
        if not isinstance(name, str) or not NAME_RE.match(name):
            return None, 'no such file'
        try:
            with open(os.path.join(folder, 'manifest.json'), 'rb') as f:
                listed = {x['path']: x['size'] for x in json.loads(f.read(4 * MIB))['files']}
        except (OSError, ValueError, KeyError, TypeError):
            return None, 'the manifest cannot be read'
        if name not in listed:
            return None, 'no such file'
        size = listed[name]
        if not (isinstance(offset, int) and isinstance(length, int) and 0 <= offset <= size and 0 < length <= self.s['chunk_max']):
            return None, 'bad offset or length'
        fd = os.open(os.path.join(folder, name), os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        try:
            os.lseek(fd, offset, os.SEEK_SET)
            data = os.read(fd, min(length, size - offset))
        finally:
            os.close(fd)
        return data, size

    def received(self, flight_id, manifest_sha):
        """The GCS holds a verified copy. Only the right sha256 of manifest.json counts; a repeat changes nothing."""
        folder = self._closed_folder(flight_id)
        if folder is None:
            return 404, {'error': 'no such closed flight', 'code': 'not_found'}
        try:
            with open(os.path.join(folder, 'manifest.sha256'), encoding='ascii') as f:
                want = f.read(80).strip()
            with open(os.path.join(folder, 'manifest.json'), 'rb') as f:
                real = hashlib.sha256(f.read(4 * MIB + 1)).hexdigest()
        except OSError:
            return 500, {'error': 'the manifest cannot be read', 'code': 'damaged'}
        if want != real:
            return 500, {'error': 'the manifest on the drone does not match its own sha256', 'code': 'damaged'}
        if not isinstance(manifest_sha, str) or manifest_sha.strip().lower() != want:
            return 409, {'error': 'this is not the sha256 of the manifest of that flight -- not marked as received', 'code': 'bad_sha'}
        if read_state(folder) != 'received':
            atomic_write(os.path.join(folder, 'received.json'),
                         (json.dumps({'manifest_sha256': want, 'received_wall': round(time.time(), 3)}) + '\n').encode('ascii'))
            write_state(folder, 'received')
            self.note('flights: %s is in the GCS archive (manifest %s)' % (flight_id, want[:12]))
        return 200, {'id': flight_id, 'state': 'received'}

    # --- space ---------------------------------------------------------------------------------------------------
    def _verified_received(self, folder):
        """True only for a folder that is closed, marked received, and whose mark names its own manifest."""
        try:
            if read_state(folder) != 'received':
                return False
            with open(os.path.join(folder, 'received.json'), encoding='ascii') as f:
                got = json.load(f).get('manifest_sha256')
            with open(os.path.join(folder, 'manifest.sha256'), encoding='ascii') as f:
                want = f.read(80).strip()
            with open(os.path.join(folder, 'manifest.json'), 'rb') as f:
                real = hashlib.sha256(f.read(4 * MIB + 1)).hexdigest()
            return bool(want) and got == want == real
        except (OSError, ValueError, AttributeError):
            return False

    def cleanup(self):
        """Only on the ground and with no mission on. Never touches a flight the GCS has not received."""
        free, _total = self.space()
        if free is None or free >= self.s['free_clean_below']:
            return 'enough'
        if self.running() or self.ros.fcu_state().get('armed') is True:
            return 'not now'
        did = []
        for name in self._names(self.runs_dir):          # oldest first: the ID starts with the date and time
            folder = os.path.join(self.runs_dir, name)
            if self._verified_received(folder):
                os.makedirs(self.trash_dir, exist_ok=True)
                dst = os.path.join(self.trash_dir, name)
                if os.path.lexists(dst):
                    continue
                os.rename(folder, dst)
                atomic_write(os.path.join(dst, 'trashed.json'), (json.dumps({'trashed_wall': round(time.time(), 3)}) + '\n').encode('ascii'))
                did.append('to trash ' + name)
        hard = free < self.s['free_refuse_start_below']
        for name in self._names(self.trash_dir):
            free, _total = self.space()
            if free is None or free >= self.s['free_clean_until']:
                break
            folder = os.path.join(self.trash_dir, name)
            if not self._verified_received(folder):
                continue                                 # something else lies there: not ours to remove
            try:
                with open(os.path.join(folder, 'trashed.json'), encoding='ascii') as f:
                    age = time.time() - float(json.load(f)['trashed_wall'])
            except (OSError, ValueError, KeyError, TypeError):
                age = 0.0
            if not hard and age < self.s['trash_keep_s']:
                continue
            shutil.rmtree(folder)
            did.append('removed %s (in the GCS archive; %.0f h in the trash)' % (name, age / 3600.0))
        if did:
            self.note('flights: space was short (%d MiB free): %s' % (free // MIB if free is not None else -1, '; '.join(did)))
        return did or 'nothing to clean'

    def start_problem(self):
        """None, or (http code, code, text) why a new mission may not start now. Called before arming."""
        with self._lock:
            closing = self._closing
        if closing:
            left = self.s['close_blocks_start_s'] - (time.monotonic() - closing[1])
            if left > 0:
                return 409, 'closing', ('the record of the last flight is being closed (the PX4 log is read on the ground) -- '
                                        'try again in a moment (at most %.0f s more)' % left)
            # review 01.12, С1 (and the second review, Н2/Н3): after the limit a start asks the transfer to give way --
            # from this instant no new request goes to the flight controller (the same lock as the count of requests);
            # a request that is already on its way is not cut: the start waits for that one request only
            ask = getattr(self.ulog, 'request_yield', None)
            if ask is not None and ask():
                return 409, 'closing', ('the record of the last flight is being closed: one request for the PX4 log is still on its '
                                        'way to the flight controller -- try again in a moment')
        free, _total = self.space()
        if free is not None and free < self.s['free_refuse_start_below']:
            try:
                self.cleanup()
            except Exception as e:
                self.note('flights: cleanup failed: %r' % (e,))
            free, _total = self.space()
            if free is not None and free < self.s['free_refuse_start_below']:
                return 507, 'disk', ('the drone is short of space for flight records (%d MiB free, %d needed) -- no start. '
                                     'Connect the GCS and let it take the flights; received flights are cleaned by the drone itself'
                                     % (free // MIB, int(self.s['free_refuse_start_below']) // MIB))
        return None

    def idle(self, timeout=30.0):
        """Tests: wait until everything handed over is closed."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            with self._lock:
                closing = self._closing
            if self._q.unfinished_tasks == 0 and closing is None:
                return True
            time.sleep(0.02)
        return False


class _Aborted(Exception):
    """UlogFtp: a mission started or the drone is armed -- no further request to the flight controller."""


class UlogFtp:
    """The PX4 log through MAVROS (MAVLink FTP), READ ONLY: list, open for reading, read, close. No PX4 parameter is
    touched, nothing is removed from the flight controller's card. Which file: the newest *.ulg whose size does not
    change (the logger has closed it) and that no earlier flight has taken (index <runs>/.ulog_taken.json)."""

    ROOT = '/fs/microsd/log'
    PIECE = 32 * 1024

    def __init__(self, ros, index_path, note=None, settle_s=1.5):
        self.ros, self.index_path, self.settle_s = ros, index_path, settle_s
        self.note = note or (lambda text: None)
        self._calls = 0                                   # requests to the flight controller on their way now (С1)
        self._yield = False                               # a start asked for the channel: no new request (С1, Н3)
        self._calls_lock = threading.Lock()

    def in_call(self):
        """True while one FTP request (list, open, read, close) is on its way to the flight controller (review 01.12, С1)."""
        with self._calls_lock:
            return self._calls > 0

    def request_yield(self):
        """A start wants the channel (after close_blocks_start_s): from now on no new request goes out. True while one
        request is still on its way (the start must wait for it); False when none is (the start may go)."""
        with self._calls_lock:
            self._yield = True
            return self._calls > 0

    def reset_yield(self):
        with self._calls_lock:
            self._yield = False

    def _ftp(self, fn, *args, abort=None):
        """One request to the flight controller. With abort (list, open, read): not sent when a mission is on, the drone
        is armed or a start asked for the channel -- the last looked at under the same lock as the count, so a start
        either sees this request on its way or this request sees the start (review 01.12, С1, Н3). close has no abort."""
        if abort is not None and abort():
            raise _Aborted()
        with self._calls_lock:
            if abort is not None and self._yield:
                raise _Aborted()
            self._calls += 1
        try:
            return fn(*args)
        finally:
            with self._calls_lock:
                self._calls -= 1

    def _taken(self):
        try:
            with open(self.index_path, encoding='utf-8') as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _newest(self, abort):
        """abort is looked at before EVERY request (review 01.12, С1): a mission, an arming or a start stops the listing."""
        dirs = sorted(n for n, is_dir, _s in (self._ftp(self.ros.ftp_list, self.ROOT, abort=abort) or []) if is_dir and n not in ('.', '..'))
        for d in reversed(dirs[-3:]):
            files = sorted((n, s) for n, is_dir, s in (self._ftp(self.ros.ftp_list, '%s/%s' % (self.ROOT, d), abort=abort) or [])
                           if not is_dir and n.endswith('.ulg'))
            if files:
                return '%s/%s/%s' % (self.ROOT, d, files[-1][0]), int(files[-1][1])
        return None, 0

    def fetch(self, dest, deadline, abort, max_bytes):
        if not self.ros.ftp_available():
            return {'present': False, 'reason': 'MAVROS on this drone has no file service (ftp plugin)'}
        try:
            path, size = self._newest(abort)
            if path is None:
                return {'present': False, 'reason': 'no log file on the flight controller card'}
            time.sleep(self.settle_s)
            path2, size2 = self._newest(abort)
        except _Aborted:
            return {'present': False, 'reason': 'not disarmed or a mission is on: the log was not read'}
        if (path2, size2) != (path, size) or size <= 0:
            return {'present': False, 'reason': 'the newest log is still being written', 'source': path}
        taken = self._taken()
        if taken.get(path) == size:
            return {'present': False, 'reason': 'no new log since the flight before', 'source': path}
        if size > max_bytes:
            return {'present': False, 'reason': 'the log is %d bytes, more than the limit %d: it stays on the card' % (size, max_bytes), 'source': path}
        try:
            opened = self._ftp(self.ros.ftp_open, path, abort=abort)
        except _Aborted:
            return {'present': False, 'reason': 'not disarmed or a mission is on: the log was not read', 'source': path}
        if not opened:
            return {'present': False, 'reason': 'the flight controller did not open the log', 'source': path}
        got, why = 0, None
        try:
            with open(dest + '.part', 'wb') as f:
                while got < size:
                    if time.monotonic() >= deadline:
                        why = 'not finished in the time allowed (%d of %d bytes)' % (got, size)
                        break
                    try:
                        data = self._ftp(self.ros.ftp_read, path, got, min(self.PIECE, size - got), abort=abort)
                    except _Aborted:
                        why = 'stopped: the drone is armed again, a mission started or a start asked for the channel'
                        break
                    if not data:
                        why = 'the flight controller stopped answering at byte %d of %d' % (got, size)
                        break
                    f.write(data)
                    got += len(data)
                f.flush()
                os.fsync(f.fileno())
        finally:
            self._ftp(self.ros.ftp_close, path)
        if why or got != size:
            return {'present': False, 'reason': why or 'size mismatch', 'source': path, 'source_size': size}
        os.replace(dest + '.part', dest)
        taken[path] = size
        try:
            atomic_write(self.index_path, json.dumps(taken, indent=0, sort_keys=True).encode('utf-8'))
        except OSError as e:
            self.note('flights: the list of taken logs was not written: %r' % (e,))
        return {'present': True, 'source': path, 'size': size}


def _version():
    try:
        from bb_mission import __version__
        return __version__
    except Exception:
        return '?'
