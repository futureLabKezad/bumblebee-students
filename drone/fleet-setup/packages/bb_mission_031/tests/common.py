import io
import json
import os
import sys
import tempfile
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(os.path.dirname(HERE), 'payload', 'opt', 'bb_mission')   # what goes to /opt/bb_mission
ROOT = os.environ.get('BBM_CONTROL_PAYLOAD') or ROOT    # tests/control_python.py: a deliberately spoiled copy
FLIGHT = os.path.join(HERE, 'dev')                              # test-only copy of the app's bbflight (fake drone, examples, map)
sys.path.insert(0, ROOT)
sys.path.insert(0, FLIGHT)

from bb_mission import bbmap  # noqa: E402

with open(os.path.join(FLIGHT, 'testdata', 'map_final.txt'), encoding='utf-8') as f:
    MP = bbmap.from_map_txt(f.read(), name='field_real')
MAP_JSON = bbmap.to_json(MP)


def example(name):
    with open(os.path.join(FLIGHT, 'examples', name), encoding='utf-8') as f:
        return f.read()


def run_child(program, budget=300.0, mp_json=MAP_JSON, extra=()):
    """broker.main in this process (fake backend, no sleeping); the student program runs in
    its own child process (student_stub.py). Returns (exit code, the JSON messages). Linux."""
    from bb_mission import broker
    d = tempfile.mkdtemp(prefix='bbm_')
    p, m = os.path.join(d, 'program.py'), os.path.join(d, 'map.json')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(program)
    with open(m, 'w', encoding='utf-8') as f:
        f.write(mp_json)
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = broker.main(['--program', p, '--map', m, '--backend', 'fake', '--budget', str(budget),
                            '--dev-path', FLIGHT, '--speedup', '0'] + list(extra))
    msgs = [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()]
    return code, msgs


def events(msgs, level=None):
    return [m for m in msgs if m.get('type') == 'event' and (level is None or m['level'] == level)]
