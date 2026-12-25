# -*- coding: utf-8 -*-
"""control_porcha_led_step.py (Claude, 05.12.2026): контроль «на порчу» тестов шага led_drone (tests/test_led_step.py).
Каждая порча - в своей копии папки пускачей во временной папке; после порчи скрипта Pi в копии пересчитывается led_drone/SHA256SUMS.txt
(чтобы порчу ловил названный тест, а не сверка сумм). Названный тест должен упасть (FAIL), без ошибок инфраструктуры.
Запуск: /usr/bin/python3 -I -B tests/control_porcha_led_step.py     Итог: «ПОРЧИ ПОЙМАНЫ n из m»."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

TESTS = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(TESTS)
LOCAL = os.path.dirname(SRC)
RP = 'led_drone/run_led.py'
IN = 'led_drone/pi/led_install.sh'
RB = 'led_drone/pi/led_rollback.sh'
MK = 'led_drone/make_led_step.py'
W92 = 'led_drone/92l_ustanovka_led_e6b1.command'
SPOILS = [
    (RP, "    if g.get('DRONE_PY_SHA256') != SHA['drone_pg1g']:\n", "    if False:\n", 'разрешение не сверяет drone.py pg1g', 'C_Gate.test_bad_gates'),
    (RP, "    if g.get('NM_SHA256') != SHA['nm_new']:\n", "    if False:\n", 'разрешение не сверяет sha led_idle', 'C_Gate.test_bad_gates'),
    (RP, "CTX = CTX_FH + CTX_SVC", "CTX = CTX_FH + CTX_SVC[1:]", 'drone.py выпал из 7 мест', 'A_Build.test_table'),
    (RP, "    elif fh and pp_ok and fsha.get('nm') == SHA['nm_old']:\n", "    elif fh and pp_ok:\n", '«можно ставить» без сверки notify_manager.py', 'D_Verdicts.test_check'),
    (RP, "    if not rest:\n", "    if False:\n", '«можно ставить» при drone.py не pg1g', 'D_Verdicts.test_check'),
    (IN, '  case "$key" in dr|wm) ns=$((ns+1));; esac\n', '  case "$key" in nm|wm) ns=$((ns+1));; esac\n', 'Pi: drone.py не считается особым местом', 'F_FakePi.test_install_refusals'),
    (IN, '[ "$nsvc" -eq 0 ] || stop "drone.py не pg1g', 'true || stop "drone.py не pg1g', 'Pi: ставит при drone.py не pg1g', 'F_FakePi.test_install_refusals'),
    (IN, 'svc=$(systemctl is-active bumblebee 2>/dev/null); case "$svc" in inactive|failed) ;;', 'svc=$(systemctl is-active bumblebee 2>/dev/null); case "$svc" in *) ;;', 'Pi: ставит при работающей службе', 'F_FakePi.test_install_refusals'),
    (IN, 'BK="$H/bb_backup/led_guard_$STAMP"', 'BK="$H/bb_backup/pg1g_guard_$STAMP"', 'Pi: резерв в чужой папке', 'B_Generation.test_install_script'),
    (RB, 'for d in $(ls -1d "$H"/bb_backup/led_guard_[0-9]', 'for d in $(ls -1d "$H"/bb_backup/*_guard_[0-9]', 'Pi: откат из чужого резерва', 'F_FakePi.test_rollback_takes_only_own_backup'),
    (W92, '[[ "${A2:u}" == "LED" ]]', '[[ 1 ]]', '92l без второго слова', 'H_Commands.test_static'),
    (MK, "    if sha(pb) != NM_NEW:\n", "    if False:\n", 'сборщик берёт любой файл пакета', 'A_Build.test_builder_refusals'),
]
IGNORE = shutil.ignore_patterns('out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens', '_aside*')
INFRA = ('нет проекта рядом', 'ModuleNotFoundError', 'SyntaxError', 'IndentationError', 'ImportError')


def run_tests(root, name=None):
    argv = ['/usr/bin/python3', '-I', '-B', '-W', 'ignore', os.path.join(root, 'tests', 'test_led_step.py')] + ([name] if name else [])
    r = subprocess.run(argv, capture_output=True, text=True, cwd=root, env=dict(os.environ, BB_TEST_LOCAL=LOCAL))
    return r.returncode, r.stdout + r.stderr


def resum(root):
    step = os.path.join(root, 'led_drone')
    rows = [hashlib.sha256(open(os.path.join(step, r), 'rb').read()).hexdigest() + ' *./' + r + '\n' for r in ('pi/led_check.sh', 'pi/led_install.sh', 'pi/led_rollback.sh')]
    open(os.path.join(step, 'SHA256SUMS.txt'), 'w', encoding='utf-8').write(''.join(rows))


def main():
    base = tempfile.mkdtemp(prefix='led_porcha_')
    caught = 0
    for i, (rel, a, b, what, test) in enumerate(SPOILS):
        root = os.path.join(base, '%02d' % i)
        shutil.copytree(SRC, root, ignore=IGNORE, symlinks=True)
        p = os.path.join(root, rel)
        s = open(p, encoding='utf-8').read()
        if s.count(a) != 1:
            print('НЕ ПРИМЕНИЛАСЬ %02d %s (вхождений %d)' % (i, what, s.count(a)))
            continue
        open(p, 'w', encoding='utf-8').write(s.replace(a, b))
        if '/pi/' in rel:
            resum(root)
        rc, out = run_tests(root, test)
        how = re.findall(r'(?m)^(FAIL|ERROR): (\w+) ', out)
        ok = rc != 0 and how == [('FAIL', test.split('.')[1])] and not any(x in out for x in INFRA)
        caught += ok
        print(('ПОЙМАНА    ' if ok else 'НЕ ПОЙМАНА ') + '%02d %s  [%s]' % (i, what, test) + ('' if ok else '   итог: ' + (out.strip().splitlines() or ['?'])[-1] + ' ' + str(how)))
    root = os.path.join(base, 'clean')
    shutil.copytree(SRC, root, ignore=IGNORE, symlinks=True)
    rc, out = run_tests(root)
    m = re.search(r'(?m)^Ran (\d+) tests', out)
    print('контроль: все тесты на копии без порчи - ' + (('проходят (' + m.group(1) + ')') if rc == 0 and m else 'ПАДАЮТ: ' + out[-400:]))
    print('ПОРЧИ ПОЙМАНЫ %d из %d (копии в %s, оставлены)' % (caught, len(SPOILS), base))
    return 0 if caught == len(SPOILS) and rc == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
