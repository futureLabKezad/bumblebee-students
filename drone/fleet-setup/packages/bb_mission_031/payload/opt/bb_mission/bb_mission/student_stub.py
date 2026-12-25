#!/usr/bin/env python3
"""The STUDENT process (independent review 17.11 #2, item 1): no drone, no guards here.

`drone` in this process is a stub: each call becomes one JSON line to the broker
(the trusted process that holds the guards and drone.py) and waits for the reply.
Only JSON values cross: numbers, strings, lists. Whatever the program does to
this process (frames, builtins, objects with __float__), the drone is reachable
only through the broker, which checks every request.

Started by broker.py: python3 -I student_stub.py --program F --rpc-in FD --rpc-out FD
(isolated mode, own session, CPU/memory/file limits set by the broker; on the
drone also as a separate user without network -- to be set up on the drone).
"""
import argparse
import builtins
import json
import math
import os
import random
import sys
import traceback
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from bb_mission import codecheck  # noqa: E402

PROGRAM_FILE = '<program>'


class ProgramStopped(BaseException):
    pass


ERRORS = {'ValueError': ValueError, 'RuntimeError': RuntimeError, 'TypeError': TypeError}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--program', required=True)
    ap.add_argument('--rpc-in', type=int, required=True)
    ap.add_argument('--rpc-out', type=int, required=True)
    a = ap.parse_args(argv)
    rin = os.fdopen(a.rpc_in, 'r', encoding='utf-8')
    rout = os.fdopen(a.rpc_out, 'w', encoding='utf-8')
    with open(a.program, encoding='utf-8') as f:
        source = f.read()

    def program_line():
        f = sys._getframe(2)
        while f is not None:
            if f.f_code.co_filename == PROGRAM_FILE:
                return f.f_lineno
            f = f.f_back
        return 0

    def call(fn, *args, **kw):
        try:
            line = json.dumps({'fn': fn, 'args': list(args), 'kw': kw, 'line': program_line()})
        except (TypeError, ValueError):
            raise TypeError('drone.%s: only numbers, strings and lists can be passed' % fn)
        rout.write(line + '\n')
        rout.flush()
        reply = rin.readline()
        if not reply:
            raise ProgramStopped('the link to the broker is closed')
        r = json.loads(reply)
        if 'stop' in r:
            raise ProgramStopped(r['stop'])
        if 'err' in r:
            raise ERRORS.get(r['err'], RuntimeError)(r.get('msg', ''))
        v = r.get('ok')
        return tuple(v) if r.get('tuple') and isinstance(v, list) else v

    drone = types.ModuleType('drone')
    for name in sorted(codecheck.STUDENT_API):
        if name == 'should_land':
            continue

        def make(n):
            def api(*args, **kw):
                return call(n, *args, **kw)
            api.__name__ = api.__qualname__ = n
            return api
        setattr(drone, name, make(name))
    drone.should_land = False

    tmod = types.ModuleType('time')
    tmod.sleep = lambda s: call('sleep', s)
    tmod.time = lambda: call('wallclock')
    tmod.monotonic = lambda: call('now')
    tmod.perf_counter = tmod.monotonic
    mods = {'drone': drone, 'time': tmod, 'math': math, 'random': random}

    def importer(name, globals=None, locals=None, fromlist=(), level=0):
        root = name.split('.')[0]
        if level or root not in mods or '.' in name:
            raise ImportError('import of “%s” is forbidden' % name)
        return mods[root]

    safe = {k: getattr(builtins, k) for k in dir(builtins) if not k.startswith('_')}
    for k in codecheck.FORBIDDEN_BUILTINS:
        safe.pop(k, None)
    safe['__import__'] = importer
    safe['__build_class__'] = builtins.__build_class__
    glb = {'__builtins__': safe, '__name__': '__main__'}

    def report(kind, text, line=0):
        sys.stderr.write(json.dumps({'kind': kind, 'text': text, 'line': line}, ensure_ascii=False) + '\n')
        sys.stderr.flush()

    try:
        exec(compile(source, PROGRAM_FILE, 'exec'), glb)
    except ProgramStopped as e:
        report('stopped', str(e))
        return 3
    except SystemExit as e:
        report('exit', str(e.code if e.code is not None else ''))
        return 0 if e.code in (None, 0) else 1
    except BaseException as e:
        tb = sys.exc_info()[2]
        line = 0
        while tb is not None:
            if tb.tb_frame.f_code.co_filename == PROGRAM_FILE:
                line = tb.tb_lineno
            tb = tb.tb_next
        report('error', '%s: %s' % (type(e).__name__, e), line)
        return 1
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(4)
