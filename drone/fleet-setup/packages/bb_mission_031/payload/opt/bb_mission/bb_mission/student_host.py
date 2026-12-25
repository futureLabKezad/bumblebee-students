#!/usr/bin/env python3
"""The sandbox HOST: the first process inside bb-mission-student@.service (23.11.2026).

systemd starts one for every connection to /run/bb-mission/student.sock, as a user of its
own (DynamicUser), in an empty network namespace (PrivateNetwork), with the connection as
standard input. This file is trusted code (root-owned in /opt/bb_mission); the student
program runs in its CHILD (student_stub.py), so this process can always kill it:
  * it says what it is (sandbox.facts) BEFORE any student code runs, and only then takes a program;
  * it carries JSON lines between the socket and the child (see sandbox.py);
  * "kill", the end of the connection or its own end kill the child's whole process group.

    python3 -I student_host.py              the connection is file descriptor 0
    python3 -I student_host.py --selftest   print the facts and stop (checks, PC tests)
"""
import json
import os
import select
import signal
import socket
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from bb_mission import sandbox  # noqa: E402

OUT_LINE = 64 * 1024            # longest line of student output passed on


def kill_group(child):
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def serve(sock):
    lines = sandbox.Lines(sock)
    first = lines.next(30.0)
    if not first or first.get('op') != 'hello':
        return 2
    try:
        port = int(first.get('probe_port') or 0)
    except (TypeError, ValueError):
        port = 0
    lines.send({'hello': sandbox.facts(sock, port)})
    run = lines.next(60.0)
    if not run or run.get('op') != 'run':
        return 0                                  # a look without a program (sandbox.probe), or the proxy refused us
    program, cpu = run.get('program'), run.get('cpu_s')
    if not isinstance(program, str) or len(program) > sandbox.MAX_PROGRAM or not isinstance(cpu, int) or not 1 <= cpu <= 3600:
        lines.send({'ch': 'err', 'line': json.dumps({'kind': 'sandbox', 'text': 'bad run request', 'line': 0})})
        lines.send({'ch': 'exit', 'code': 4})
        return 2

    d = tempfile.mkdtemp(prefix='bbm_student_')
    prog = os.path.join(d, 'program.py')
    with open(prog, 'w', encoding='utf-8') as f:
        f.write(program)
    to_child_r, to_child_w = os.pipe()
    from_child_r, from_child_w = os.pipe()
    child = subprocess.Popen(
        [sys.executable, '-I', '-B', '-u', os.path.join(HERE, 'student_stub.py'), '--program', prog,
         '--rpc-in', str(to_child_r), '--rpc-out', str(from_child_w)],
        pass_fds=(to_child_r, from_child_w), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, preexec_fn=sandbox.child_limits(cpu, nproc=16))
    os.close(to_child_r)
    os.close(from_child_w)
    os.set_blocking(to_child_w, False)                # never wait for a program that does not read (review 23.11, C3)
    names = {from_child_r: 'rpc', child.stdout.fileno(): 'out', child.stderr.fileno(): 'err'}
    bufs = {fd: b'' for fd in names}
    open_fds = set(names)
    try:
        while open_fds:
            ready, _, _ = select.select(list(open_fds) + [sock], [], [], 1.0)
            if sock in ready or lines.pending:
                for msg in (lines.take() if sock in ready else lines.take_pending()):
                    if msg.get('op') == 'kill':
                        return 0
                    if msg.get('ch') == 'rpc' and isinstance(msg.get('line'), str):
                        if not sandbox.write_all(to_child_w, (msg['line'] + '\n').encode('utf-8'), 0.0):
                            return 0                  # the program does not take replies: kill it (finally)
                if lines.eof:
                    return 0
            for fd in [f for f in ready if f is not sock]:
                chunk = os.read(fd, 65536)
                if not chunk:
                    open_fds.discard(fd)
                    continue
                bufs[fd] += chunk
                while b'\n' in bufs[fd]:
                    raw, bufs[fd] = bufs[fd].split(b'\n', 1)
                    lines.send({'ch': names[fd], 'line': raw[:OUT_LINE].decode('utf-8', 'replace')})
                if len(bufs[fd]) > sandbox.MAX_LINE:
                    bufs[fd] = b''
        lines.send({'ch': 'exit', 'code': child.wait()})
        return 0
    except OSError:                               # the proxy is gone
        return 0
    finally:
        kill_group(child)
        try:
            os.unlink(prog)
            os.rmdir(d)
        except OSError:
            pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ['--selftest']:
        port = int(argv[1]) if len(argv) > 1 else 0
        print(json.dumps(sandbox.facts(None, port)))  # no socket of our own: the unit forbids making any
        return 0
    signal.signal(signal.SIGPIPE, signal.SIG_IGN)
    sock = socket.socket(fileno=os.dup(0))
    try:
        return serve(sock)
    except OSError:                                   # the proxy closed the link
        return 0
    finally:
        sock.close()


if __name__ == '__main__':
    sys.exit(main())
