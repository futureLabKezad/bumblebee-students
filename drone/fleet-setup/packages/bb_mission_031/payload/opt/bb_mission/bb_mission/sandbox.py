"""The student SANDBOX: what both sides of its door share (23.11.2026).

Review 17.11 #2: with the real drone a student program must run as a separate user WITHOUT
network, or it could reach rosbridge / MAVROS on localhost. On the drone systemd does that:

    bb-mission-student.socket     /run/bb-mission/student.sock, only user lb may connect
    bb-mission-student@.service   one process per connection: DynamicUser (a user of its own),
                                  PrivateNetwork (an empty network namespace), read-only system

    broker.py (lb, drone.py, guards)
      -> student_proxy.py (lb)  == unix socket ==  student_host.py (sandbox user)
                                                     -> student_stub.py (the student program)

Nothing here trusts a flag: the proxy asks the host what it IS (user, network interfaces, a
connect to a port that is known to listen outside) and refuses unless the answer shows a
different user and no network. JSON lines on the socket:

    proxy -> host   {"op": "hello", "probe_port": N}
    host  -> proxy  {"hello": {"uid", "peer_uid", "ifaces", "probe", "nnp"}}
    proxy -> host   {"op": "run", "program": "<text>", "cpu_s": N}
    host  -> proxy  {"ch": "rpc" | "out" | "err", "line": "..."}   ...   {"ch": "exit", "code": N}
    proxy -> host   {"ch": "rpc", "line": "..."}     |    {"op": "kill"}    |    end of file = kill
"""
import json
import os
import select
import signal
import socket
import struct
import time

MAX_LINE = 1024 * 1024          # one JSON line on the socket
MAX_PROGRAM = 100000            # characters, the same limit as mission_server.check
HELLO_TIMEOUT_S = 15.0          # systemd starts the unit and Python inside it


def child_limits(cpu_s, nproc=0):
    """preexec_fn for the student's process: own session, CPU / memory / files limits,
    killed when its parent dies. nproc > 0 only inside the sandbox (a user of its own)."""
    def apply():
        import ctypes
        import resource
        os.setsid()
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 2))
        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024))
        resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
        resource.setrlimit(resource.RLIMIT_FSIZE, (1024 * 1024, 1024 * 1024))
        if nproc:
            resource.setrlimit(resource.RLIMIT_NPROC, (nproc, nproc))
        try:                                     # die with the parent: PR_SET_PDEATHSIG = 1
            ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0)
        except Exception:
            pass
    return apply


def write_all(fd, data, deadline_s=2.0):
    """Write bytes to a NON-BLOCKING pipe. False if the reader did not take them in time
    (review 23.11, C3: whoever lands the drone never waits for a student program).
    True also when the reader is gone: its end is seen elsewhere."""
    view = memoryview(data)
    t_end = time.monotonic() + deadline_s
    while len(view):
        try:
            view = view[os.write(fd, view):]
        except BlockingIOError:
            if time.monotonic() >= t_end:
                return False
            select.select([], [fd], [], 0.1)
        except OSError:
            return True
    return True


def reach(what):
    """'no access: <why>' or what was reached -- for things a sandboxed process must NOT reach."""
    try:
        if what == 'unix':
            socket.socket(socket.AF_UNIX, socket.SOCK_STREAM).close()
            return 'can make unix sockets'
        if what == 'serial':
            os.close(os.open('/dev/ttyAMA0', os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY))
            return 'opened /dev/ttyAMA0'
        return 'can list %s (%d entries)' % (what, len(os.listdir(what)))
    except OSError as e:
        return 'no access: %s' % (e.strerror or type(e).__name__)


def connect_probe(port, timeout=1.0):
    """'connected' if a TCP connect to 127.0.0.1:port works, else why not. Outside the sandbox
    the mission server listens there (the control); inside, the connect must fail."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    except OSError as e:
        return 'no_socket: %s' % (e.strerror or e.errno)
    try:
        s.settimeout(timeout)
        s.connect(('127.0.0.1', int(port)))
        return 'connected'
    except OSError as e:
        return 'failed: %s' % (e.strerror or type(e).__name__)
    finally:
        s.close()


def interfaces():
    """Network interfaces of THIS network namespace (None if unreadable)."""
    try:
        with open('/proc/self/net/dev', encoding='ascii') as f:
            return sorted(line.split(':')[0].strip() for line in f.read().splitlines()[2:] if ':' in line)
    except OSError:
        return None


def no_new_privs():
    try:
        with open('/proc/self/status', encoding='ascii') as f:
            for line in f:
                if line.startswith('NoNewPrivs:'):
                    return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return None


def facts(sock, probe_port):
    """What the host is, measured by the host (trusted code, run before any student code)."""
    try:
        peer_uid = struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))[1]
    except (OSError, AttributeError):
        peer_uid = None
    return {'uid': os.getuid(), 'euid': os.geteuid(), 'peer_uid': peer_uid, 'ifaces': interfaces(),
            'probe': connect_probe(probe_port) if probe_port else 'not asked', 'nnp': no_new_privs(),
            # review 23.11, M2: "no network" is not "no way out" -- unix sockets of the host, the host's
            # shared memory (Fast DDS), the home folders, the flight controller's serial port
            'unix': reach('unix'), 'shm': reach('/dev/shm'), 'home': reach('/home'), 'serial': reach('serial')}


def verdict(hello, own_uid, control):
    """[] if the host's facts show a sandbox, else the list of reasons (fail closed).
    `control` is the same connect probe made OUTSIDE the sandbox: it must connect, or the
    probe inside proves nothing."""
    if not isinstance(hello, dict):
        return ['no answer from the sandbox']
    why = []
    uid = hello.get('uid')
    if not isinstance(uid, int) or isinstance(uid, bool) or uid != hello.get('euid'):
        why.append('the sandbox did not name its user')
    elif uid == 0:
        why.append('the sandbox runs as root')
    elif uid == own_uid:
        why.append('the sandbox runs as the same user as the drone software (uid %d)' % uid)
    if hello.get('ifaces') != ['lo']:
        why.append('the sandbox has network interfaces: %s' % (hello.get('ifaces'),))
    if control != 'connected':
        why.append('the control connect outside the sandbox did not work (%s)' % (control,))
    probe = hello.get('probe')
    if not isinstance(probe, str) or not probe.startswith(('failed: ', 'no_socket: ')):
        why.append('a connect from inside the sandbox was not refused (%s)' % (probe,))
    if hello.get('nnp') != 1:
        why.append('the sandbox may gain privileges (NoNewPrivs is not 1)')
    for key, what in (('unix', 'can open unix sockets of the drone'), ('shm', 'sees the shared memory of the drone'),
                      ('home', 'sees the home folders'), ('serial', 'can open the flight controller port')):
        got = hello.get(key)
        if not isinstance(got, str) or not got.startswith('no access: '):
            why.append('the sandbox %s (%s)' % (what, got))
    return why


SEND_DEADLINE_S = 5.0          # 0.3.1, B-17


class Lines:
    """JSON lines over a stream socket."""

    def __init__(self, sock):
        self.sock = sock
        self.buf = b''
        self.eof = False
        self.pending = []          # messages read but not yet taken

    def send(self, obj, deadline_s=None):
        """0.3.1 (audit 15.12, B-17): the proxy and the host both sent with a blocking sendall and did not read
        the socket meanwhile; a program that floods requests without reading replies filled both directions and
        the two waited for each other for ever (the hang of the relay test 25.11). Now a send that cannot finish
        in SEND_DEADLINE_S raises ConnectionError (an OSError): the proxy then ends with code 4 (the broker lands),
        the host ends and kills the program."""
        data = memoryview(json.dumps(obj, ensure_ascii=True).encode('ascii') + b'\n')
        end = time.monotonic() + (SEND_DEADLINE_S if deadline_s is None else deadline_s)
        while data:
            left = end - time.monotonic()
            if left <= 0:
                raise ConnectionError('the other side of the sandbox link does not read')
            _, w, _ = select.select([], [self.sock], [], left)
            if not w:
                continue
            try:
                n = self.sock.send(data, socket.MSG_DONTWAIT)
            except (BlockingIOError, InterruptedError):
                continue
            data = data[n:]

    def feed(self):
        """Read once; returns the complete messages (dicts). Sets eof at the end of the stream."""
        try:
            chunk = self.sock.recv(65536)
        except (ConnectionError, socket.timeout):
            chunk = b''
        if not chunk:
            self.eof = True
            return []
        self.buf += chunk
        out = []
        while b'\n' in self.buf:
            raw, self.buf = self.buf.split(b'\n', 1)
            try:
                msg = json.loads(raw.decode('utf-8', 'replace'))
            except ValueError:
                continue
            if isinstance(msg, dict):
                out.append(msg)
        if len(self.buf) > MAX_LINE:             # a "line" without an end: drop it
            self.buf = b''
        return out

    def next(self, timeout):
        """The next message or None (timeout or end of stream)."""
        if self.pending:
            return self.pending.pop(0)
        self.sock.settimeout(timeout)
        try:
            while not self.eof:
                self.pending = self.feed()
                if self.pending:
                    return self.pending.pop(0)
        finally:
            self.sock.settimeout(None)
        return None

    def take(self):
        """After select() said the socket is readable: everything that is complete now."""
        msgs, self.pending = self.pending + self.feed(), []
        return msgs

    def take_pending(self):
        msgs, self.pending = self.pending, []
        return msgs


def open_door(path, probe_port, own_uid=None, timeout=HELLO_TIMEOUT_S):
    """Connect to the sandbox door and judge what answers.
    Returns (lines or None, hello or None, problems). The caller closes lines.sock."""
    control = connect_probe(probe_port) if probe_port else 'not asked'
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(5.0)
        s.connect(path)
        s.settimeout(None)
    except OSError as e:
        s.close()
        return None, None, ['the student sandbox does not answer at %s (%s)' % (path, e.strerror or type(e).__name__)]
    lines = Lines(s)
    try:
        lines.send({'op': 'hello', 'probe_port': int(probe_port or 0)})
        msg = lines.next(timeout)
    except OSError:
        msg = None
    hello = msg.get('hello') if isinstance(msg, dict) else None
    problems = verdict(hello, os.getuid() if own_uid is None else own_uid, control)
    return lines, hello, problems


def probe(path, probe_port):
    """One look at the sandbox without running anything in it: (problems, hello)."""
    lines, hello, problems = open_door(path, probe_port)
    if lines is not None:
        try:
            lines.send({'op': 'kill'})
        except OSError:
            pass
        lines.sock.close()
    return problems, hello
