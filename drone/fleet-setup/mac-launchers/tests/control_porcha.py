# -*- coding: utf-8 -*-
"""control_porcha.py (Claude, 30.11.2026): контроль «на порчу» тестов пускачей Мака. Каждая порча - одна правка в КОПИИ папки; тесты должны упасть.
Запуск:  /usr/bin/python3 -I tests/control_porcha.py      Итог: «ПОРЧИ ПОЙМАНЫ n из m». Сама папка не меняется, к дрону не подключается."""
import os
import shutil
import subprocess
import sys
import tempfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# (файл, было, стало, что это значит)
SPOILS = [
    ('hb4/run_hb4.py', "if g.get('ШАГ') != '81':", "if False:", 'разрешение 81 не сверяет ШАГ'),
    ('hb4/run_hb4.py', r"'(?m)^# VERDICT OK_FOR_INSTALL\s*$'", r"'VERDICT'", '81 принимает любой журнал 80'),
    ('hb4/run_hb4.py', "if match and re.match(r'^ours ', x, re.I):", "if re.match(r'^ours ', x, re.I):", '80: «уже стоит» без сверки платы'),
    ('hb4/run_hb4.py', "3.5 <= r <= 4.5", "3.0 <= r <= 4.5", '83: порог частоты ослаблен'),
    ('hb4/run_hb4.py', "' --stamp ' + px_stamp", "' --stamp ' + stamp", 'метка полётника не ДДЧЧММ'),
    ('pg1_drone/run_pg1.py', "text = text.replace('#@@CTX@@\\n', '\\n'.join(' '.join(c) for c in ctx_rows) + '\\n')", "text = text.replace('#@@CTX@@\\n', '\\n')", '92 без CTX (5 мест floor_hold)'),
    ('pg1_drone/run_pg1.py', "(mode != 'install' or ctx_n == len(CTX))", "True", '92: DONE без сверки CTX'),
    ('pg1_drone/run_pg1.py', "elif not re.search(r'(?m)^# RESULT (installed", "elif not re.search(r'(?mi)^# RESULT (installed", '92: журнал 81 без учёта регистра'),
    ('pg1_drone/run_pg1.py', "if sh.get('cf') != CAMERA_FIX:", "if False:", '94 не сверяет camera_fix'),
    ('pg1_drone/run_pg1.py', "files_text = '\\n'\n", "files_text = ''\n", '93: строка #@@FILES@@ не как на ПК'),
    ('pg1_chtenie/run_rates.py', "py.rstrip('\\n') + '\\n'", "py + '\\n'", '90: вставка кода Python не как на ПК'),
    ('lib/bb_mac.py', "if n == k:", "if False:", 'target.conf пускает bumblebee-20ec/2503'),
    ('lib/bb_mac.py', "and fingerprint_of(line) == E6B1_ED25519_FP", "", 'ключ дрона не сверяется с отпечатком 24.11'),
    ('lib/bb_mac.py', "if os.path.lexists(p):\n        stop('файл уже есть", "if False:\n        stop('файл уже есть", 'журналы перезаписываются'),
    ('lib/bb_mac.py', "if m != EXPECT_MAC or u != EXPECT_UUID:", "if False:", 'нет проверки Мака (ни имени, ни UUID)'),
    ('lib/bb_tools.py', '[ "$r" -le 1 ] ||', 'true ||', '00b: ошибка grep не останавливает'),
    ('lib/bb_tools.py', "if [ -s \"$F\" ] && [ -n \"$(tail -c1 \"$F\")\" ]; then printf \\'\\\\n\\' >> \"$F\"; fi", "", '00: ключ слипается с последней строкой'),
    ('hb4/81_ustanovka_hb4_e6b1.command', '[[ -t 0 && -t 1 ]] || die', '[[ 1 ]] || die', '81 без проверки окна Терминала'),
    ('pg1_drone/run_pg1.py', "ok, g = bb.sums_ok(HERE, './' + rel)", "ok, g = True, ''", 'С1: скрипты Pi шага pg1 не сверяются'),
    ('lib/bb_mac.py', "if k.casefold() in seen:", "if k in seen:", 'М1: повтор ключа разрешения с другим регистром пропущен'),
    ('lib/bb_mac.py', "        t = net_trim(l)\n", "        t = l.strip()\n", 'М1: разбор разрешения - strip() Python вместо Trim .NET'),
    ('hb4/run_hb4.py', "and code not in (0, 3, 4, 6):", "and False:", 'М2: код итога 256/7 не считается «неизвестен»'),
    ('hb4/run_hb4.py', "^HB4_DONE (\\S+) ([0-9]+)", "^HB4_DONE (\\S+) (\\d+)", 'М2: не латинские цифры в коде итога'),
    ('lib/bb_mac.py', "if m != EXPECT_MAC or u != EXPECT_UUID:", "if m != EXPECT_MAC:", 'М3: нет проверки UUID Мака'),
    ('hb4/run_hb4.py', "        if mode in ('install', 'rollback'):\n            bb.require_terminal(log)\n", "", 'М4: 81/82 без проверки окна внутри Python'),
    ('lib/bb_tools.py', "want = ('inactive', 'failed') if action == 'stop' else ('active',)", "want = ('inactive',) if action == 'stop' else ('active',)", 'М5: failed после stop - «не получилось»'),
    ('lib/bb_tools.py', "        'B=\"$F.bak_mac_' + stamp + '\"',\n", "        'B=\"$F.bak_mac_' + stamp + '\"; rm -f \"$F\"',\n", '00: файл ключей стирается перед резервом'),
    ('posle_poleta/run_after_flight.py', "if not m or m.group(1) != PC_SHA or bb.sha256_file(p) != PC_SHA:", "if False:", '60: скрипт дрона не сверяется с суммой ПК'),
    ('posle_poleta/run_after_flight.py', "ok = have['состояние дрона'] > 0 and have['журнал служб (эта загрузка)'] > 0", "ok = have['состояние дрона'] > 0 or have['журнал служб (эта загрузка)'] > 0", '60: «собрано» без журнала служб'),
    ('posle_poleta/run_after_flight.py', "'bash -c \"$(echo ' + b64 + ' | base64 -d)\"'", "'bash -s'", '60: скрипт дрона не уходит'),
    ('ekran_gcs/ekran_gcs_mac.command', 'REST=$(( 0.5 - (EPOCHREALTIME - T0) ))', 'REST=$(( 1.0 - (EPOCHREALTIME - T0) ))', 'экран: 1 раз в секунду вместо 2'),
    ('ekran_gcs/ekran_gcs_mac.command', '[[ $MIN == <1-180> ]] ||', '[[ 1 ]] ||', 'экран: любые минуты'),
    ('lib/bb_tools.py', "if not undo and not works and 'Permission denied' not in why:", "if False:", '00: пароль спрашивается, хотя дрон не в сети'),
    ('ekran_gcs/ekran_gcs_mac.command', 'then N=$(( N + 1 )); else BAD=$(( BAD + 1 )); fi', 'then :; fi; N=$(( N + 1 ))', 'экран: считает попытки, а не снимки (С3)'),
    ('posle_poleta/run_after_flight.py', "if not m or m.group(1) != PC_SHA or bb.sha256_file(p) != PC_SHA:", "if not m or bb.sha256_file(p) != m.group(1):", '60: сумма ПК не зашита в код (М12)'),
]


LOCAL = os.path.dirname(SRC)


def run_tests(root):
    r = subprocess.run(['/usr/bin/python3', '-I', '-W', 'ignore', os.path.join(root, 'tests', 'test_mac_puskachi.py')], capture_output=True, text=True, cwd=root,
                       env=dict(os.environ, BB_TEST_LOCAL=LOCAL))
    return r.returncode, (r.stdout + r.stderr)[-300:]


def main():
    base = tempfile.mkdtemp(prefix='mac_porcha_')
    caught = 0
    for i, (rel, a, b, what) in enumerate(SPOILS):
        root = os.path.join(base, '%02d' % i)
        shutil.copytree(SRC, root, ignore=shutil.ignore_patterns('out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens'), symlinks=True)
        p = os.path.join(root, rel)
        s = open(p, encoding='utf-8').read()
        if s.count(a) != 1:
            print('НЕ ПРИМЕНИЛАСЬ %02d %s (вхождений %d)' % (i, what, s.count(a)))
            continue
        open(p, 'w', encoding='utf-8').write(s.replace(a, b))
        rc, tail = run_tests(root)
        ok = rc != 0 and 'FileNotFoundError' not in tail and 'нет проекта рядом' not in tail
        caught += ok
        print(('ПОЙМАНА  ' if ok else 'НЕ ПОЙМАНА ') + '%02d %s' % (i, what) + ('' if ok else '   [' + tail.strip().splitlines()[-1] + ']'))
    root = os.path.join(base, 'clean')     # контроль на КОПИИ без порчи: падение копий должно быть только от порчи
    shutil.copytree(SRC, root, ignore=shutil.ignore_patterns('out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens'), symlinks=True)
    rc, tail = run_tests(root)
    print('контроль: тесты на копии без порчи - ' + ('проходят' if rc == 0 else 'ПАДАЮТ: ' + tail))
    print('ПОРЧИ ПОЙМАНЫ %d из %d (копии в %s, оставлены)' % (caught, len(SPOILS), base))
    return 0 if caught == len(SPOILS) and rc == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
