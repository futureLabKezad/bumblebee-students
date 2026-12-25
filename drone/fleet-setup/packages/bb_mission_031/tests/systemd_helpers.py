"""Helpers of systemd_user_test.sh (PC only)."""
import io
import json
import os
import socket
import sys
import tempfile
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))


def listen():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    s.listen(8)
    print(s.getsockname()[1], flush=True)
    while True:
        c, _ = s.accept()
        c.close()


def expect(kind):
    h = json.load(sys.stdin)
    if kind == 'outside':
        return h['probe'] == 'connected' and len(h['ifaces']) > 1
    if kind == 'private_network':
        return h['probe'].startswith('failed: ') and h['ifaces'] == ['lo'] and h['nnp'] == 1
    if kind == 'restricted':
        return h['probe'].startswith('failed: ') and h['ifaces'] == ['lo'] and h['nnp'] == 1
    return False


def probe(pkg, sock, port):
    sys.path.insert(0, pkg)
    from bb_mission import sandbox
    problems, hello = sandbox.probe(sock, int(port))
    print('   hello:', hello)
    print('   problems:', problems)
    # a user manager cannot give another user; everything else the verdict asks for must hold
    return (bool(hello) and hello['ifaces'] == ['lo'] and hello['nnp'] == 1 and hello['unix'].startswith('no access: ')
            and hello['probe'].startswith('no_socket: ') and len(problems) == 1 and 'same user' in problems[0])


def fly(pkg, sock, port):
    sys.path.insert(0, pkg)
    sys.path.insert(0, HERE)
    from common import FLIGHT, MAP_JSON, example
    from bb_mission import broker

    def run(proxy):
        if proxy:
            broker.STUDENT_PROXY = proxy
        d = tempfile.mkdtemp(prefix='bbm_')
        p, m = os.path.join(d, 'program.py'), os.path.join(d, 'map.json')
        with open(p, 'w', encoding='utf-8') as f:
            f.write(example('flight_marker_student.py'))
        with open(m, 'w', encoding='utf-8') as f:
            f.write(MAP_JSON)
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = broker.main(['--program', p, '--map', m, '--backend', 'fake', '--dev-path', FLIGHT, '--speedup', '0',
                                '--student-isolated', '--student-socket', sock, '--probe-port', port])
        return code, [json.loads(x) for x in buf.getvalue().splitlines() if x.strip()]

    code, msgs = run(None)                                         # the installed proxy: must refuse (same user)
    print('   strict proxy: code', code, msgs[-1])
    bad = code != 1 or 'sandbox' not in msgs[-1]['reason'] or any(m.get('type') == 'pos' and m.get('armed') for m in msgs)
    code, msgs = run(os.path.join(HERE, 'permissive_proxy.py'))    # the relay through the real systemd socket
    print('   relay: code', code, msgs[-1])
    return not bad and code == 0 and msgs[-1]['reason'] == 'end of the program'


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'listen':
        listen()
    ok = {'expect': expect, 'probe': probe, 'fly': fly}[cmd](*sys.argv[2:])
    sys.exit(0 if ok else 1)
