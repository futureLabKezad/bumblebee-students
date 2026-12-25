# -*- coding: utf-8 -*-
"""Контроль «на порчу» для tests/test_audit_031.py (bb_mission 0.3.1, 15.12.2026).
Для каждой правки делается испорченная копия payload/opt/bb_mission (одна правка возвращена назад),
и test_audit_031 запускается на ней (BBM_CONTROL_PAYLOAD). Порча должна быть ПОЙМАНА (тест упал).
    python3 -B control_audit_031.py [--python ПУТЬ_К_PYTHON]
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), 'payload', 'opt', 'bb_mission')
PY = sys.argv[sys.argv.index('--python') + 1] if '--python' in sys.argv else sys.executable

SPOILS = [
    ('01 B-01 не ждать ответа детектора', 'backends.py',
     "        while not self._det_seen and time.monotonic() < end:\n            time.sleep(0.05)\n", ''),
    ('02 B-01 брокер не зовёт ожидание', 'broker.py',
     "answered = waited(DETECTOR_WAIT_S) if waited is not None else True",
     "answered = True"),
    ('03 B-18 причина ошибки не сохраняется', 'backends.py',
     "            self.init_error = ('%s: %s' % (type(e).__name__, e))[:200]\n", ''),
    ('04 B-04 своя посадка снова «пилот»', 'backends.py',
     "if said and not (said == OUR_LANDING and getattr(b, 'land_asked', False)):", "if said:"),
    ('05 B-03 числа снова float', 'student_drone.py',
     "args = [as_int_if_whole(finite_or(v, None))", "args = [(finite_or(v, None))"),
    ('06 B-02 ответ снова utf-8 без экранирования', 'broker.py',
     "(json.dumps(reply, ensure_ascii=True) + '\\n').encode('ascii')",
     "(json.dumps(reply, ensure_ascii=False) + '\\n').encode('utf-8')"),
    ('07 B-02 нет проверки «словарь»', 'broker.py',
     "        if not isinstance(e, dict):                      # 0.3.1, B-02: '[1]' is JSON too\n            continue\n", ''),
    ('08 B-02 аварийный выход не сажает', 'broker.py',
     "            mode = land_anyway(b, LIVE['speed'])", "            mode = None"),
    ('09 B-05 без -u в брокере', 'broker.py',
     "[sys.executable, '-I', '-B', '-u', STUDENT_STUB", "[sys.executable, '-I', '-B', STUDENT_STUB"),
    ('10 B-05 без -u у хозяина', 'student_host.py',
     "[sys.executable, '-I', '-B', '-u', os.path.join", "[sys.executable, '-I', '-B', os.path.join"),
    ('11 B-17 слепой sendall', 'sandbox.py',
     "        data = memoryview(json.dumps(obj, ensure_ascii=True).encode('ascii') + b'\\n')\n",
     "        return self.sock.sendall(json.dumps(obj, ensure_ascii=False).encode('utf-8') + b'\\n')\n"),
    ('12 B-12 ROS не закрывается', 'mission_server.py',
     "    closer = getattr(ros, 'close', None)                 # 0.3.1, B-12\n    if closer is not None:\n        closer()\n", ''),
    ('13 B-19 бюджет не проверяется', 'mission_server.py',
     "    if not 0 < a.budget <= MAX_BUDGET_S:", "    if False:"),
    ('14 B-01 ожидание 0 с', 'broker.py', 'DETECTOR_WAIT_S = 5.0', 'DETECTOR_WAIT_S = 0.0'),
    ('15 B-01 старый текст отказа', 'broker.py',
     "problem = 'the detector did not answer about its map in %.0f s", "problem = 'the detector works with another map %.0f s"),
    ('16 B-02 main() без сетки', 'broker.py', '        return crash_landing(e)\n', '        raise\n'),
    ('17 B-02 сетка не убивает программу', 'broker.py',
     "            os.killpg(child.pid, signal.SIGKILL)\n        except BaseException:\n            pass\n    reason = 'broker error",
     "            pass\n        except BaseException:\n            pass\n    reason = 'broker error"),
    ('18 B-12 пустой close()', 'ros_iface.py', '            try:\n                step()', '            try:\n                pass'),
    ('19 B-17 Lines без ensure_ascii', 'sandbox.py',
     "memoryview(json.dumps(obj, ensure_ascii=True).encode('ascii')", "memoryview(json.dumps(obj, ensure_ascii=False).encode('utf-8')"),
]


def main():
    bad = 0
    for name, fname, old, new in SPOILS:
        d = tempfile.mkdtemp(prefix='bbm031_ctl_')
        dst = os.path.join(d, 'bb_mission_payload')
        shutil.copytree(SRC, dst)
        p = os.path.join(dst, 'bb_mission', fname)
        s = open(p, encoding='utf-8').read()
        if s.count(old) != 1:
            print('НЕ ПРИМЕНИЛАСЬ', name, '(%d совпадений)' % s.count(old))
            bad += 1
            shutil.rmtree(d, ignore_errors=True)
            continue
        open(p, 'w', encoding='utf-8').write(s.replace(old, new))
        env = dict(os.environ, BBM_CONTROL_PAYLOAD=dst, PYTHONDONTWRITEBYTECODE='1')
        try:
            r = subprocess.run([PY, '-B', '-m', 'unittest', 'test_audit_031'], cwd=HERE, env=env,
                               capture_output=True, text=True, timeout=180)
            caught = r.returncode != 0
        except subprocess.TimeoutExpired:          # a test that hangs (B-17: the blind sendall) is caught too
            caught = True
            name += ' (зависание, 180 с)'
        print('ПОЙМАНА ' if caught else 'ПРОПУЩЕНА', name)
        bad += 0 if caught else 1
        shutil.rmtree(d, ignore_errors=True)
    print('ИТОГ: %d из %d поймано' % (len(SPOILS) - bad, len(SPOILS)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
