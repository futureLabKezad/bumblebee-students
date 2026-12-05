#!/usr/bin/env python3
"""The sandbox PROXY: what the broker starts instead of student_stub.py on the drone (23.11.2026).

Same command line and the same pipes as the stub (the broker's loop does not change), but the
student program does not run here: this process (user lb) opens the sandbox door, checks what
answers (sandbox.verdict: another user, no network, the control connect outside works), and
only then hands the program over and carries the lines both ways. If the check fails, nothing
of the program runs anywhere and the broker gets {"kind": "sandbox", ...}.
When the broker kills this process, the connection closes and the host kills the program.

    python3 -I student_proxy.py --program F --rpc-in FD --rpc-out FD --socket PATH --probe-port N --cpu S
"""
import argparse
import json
import os
import select
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from bb_mission import sandbox  # noqa: E402


NONCE = ['']        # given by the broker: marks THIS process's reports (the program's stderr comes through here too)


def report(kind, text):
    sys.stderr.write(json.dumps({'kind': kind, 'text': text, 'line': 0, 'nonce': NONCE[0]}, ensure_ascii=False) + '\n')
    sys.stderr.flush()


def main(argv=None, judge=sandbox.open_door):
    ap = argparse.ArgumentParser()
    ap.add_argument('--program', required=True)
    ap.add_argument('--rpc-in', type=int, required=True)      # the broker's replies come here
    ap.add_argument('--rpc-out', type=int, required=True)     # the program's requests go there
    ap.add_argument('--socket', required=True)
    ap.add_argument('--probe-port', type=int, default=0)
    ap.add_argument('--cpu', type=int, required=True)
    ap.add_argument('--nonce', default='')
    a = ap.parse_args(argv)
    NONCE[0] = a.nonce
    with open(a.program, encoding='utf-8') as f:
        source = f.read()

    lines, hello, problems = judge(a.socket, a.probe_port)
    if problems:
        if lines is not None:
            lines.sock.close()
        report('sandbox', '; '.join(problems))
        return 4
    try:
        lines.send({'op': 'run', 'program': source, 'cpu_s': int(a.cpu)})
    except OSError:
        report('sandbox', 'the sandbox closed the link before the program started')
        return 4

    sock = lines.sock
    rpc_out = os.fdopen(a.rpc_out, 'w', encoding='utf-8')
    reply_buf = b''
    code = None
    try:
        while code is None:
            ready, _, _ = select.select([sock, a.rpc_in], [], [], 1.0)
            if a.rpc_in in ready:
                chunk = os.read(a.rpc_in, 65536)
                if not chunk:
                    return 4                              # the broker is gone: closing the link kills the program
                reply_buf += chunk
                while b'\n' in reply_buf:
                    raw, reply_buf = reply_buf.split(b'\n', 1)
                    lines.send({'ch': 'rpc', 'line': raw.decode('utf-8', 'replace')})
            for msg in (lines.take() if sock in ready else lines.take_pending()):
                ch, line = msg.get('ch'), msg.get('line')
                if ch == 'exit':
                    code = msg.get('code') if isinstance(msg.get('code'), int) else 4
                    break
                if not isinstance(line, str):
                    continue
                if ch == 'rpc':
                    rpc_out.write(line + '\n')
                    rpc_out.flush()
                elif ch == 'out':
                    sys.stdout.write(line + '\n')
                    sys.stdout.flush()
                elif ch == 'err':
                    sys.stderr.write(line + '\n')
                    sys.stderr.flush()
            if code is None and lines.eof:
                report('sandbox', 'the sandbox closed the link (the program process was killed or the unit stopped)')
                return 4
    except (BrokenPipeError, OSError):
        return 4
    finally:
        sock.close()
    if code < 0:                                          # killed by a signal (CPU limit: SIGXCPU or SIGKILL)
        code = 128 - code
    return code if 0 <= code <= 255 else 4


if __name__ == '__main__':
    sys.exit(main())
