#!/usr/bin/env python3
"""TEST ONLY (never installed): student_proxy.py with the sandbox verdict switched off, so the
PC tests can drive a program through the real proxy <-> host <-> stub chain although the PC
"sandbox" is the same user with network. The installed proxy has no such switch."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'payload', 'opt', 'bb_mission'))
from bb_mission import sandbox, student_proxy  # noqa: E402


def judge(path, probe_port):
    lines, hello, _problems = sandbox.open_door(path, probe_port)
    return lines, hello, ([] if lines is not None and hello else ['no sandbox host'])


if __name__ == '__main__':
    sys.exit(student_proxy.main(judge=judge))
