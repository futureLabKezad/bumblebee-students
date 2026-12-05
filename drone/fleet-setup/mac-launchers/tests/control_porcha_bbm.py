# -*- coding: utf-8 -*-
"""control_porcha_bbm.py (Claude, чат GCS на Маке, 01.12.2026): контроль «на порчу» тестов пускачей bb_mission Мака (tests/test_bb_mission_mac.py).
Каждая порча - одна правка в КОПИИ папки; после неё в копии заново считается bb_mission/SHA256SUMS_ПУСКАЧИ.txt (иначе любая порча ловилась бы
только сверкой сумм кода пускача, и контроль ничего бы не доказывал); тесты должны упасть.
Запуск:  /usr/bin/python3 -I tests/control_porcha_bbm.py      Итог: «ПОРЧИ ПОЙМАНЫ n из m». Сама папка не меняется, к дрону не подключается."""
import os
import shutil
import subprocess
import sys
import tempfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = 'bb_mission/run_bb_mission.py'
F = 'bb_mission/run_flights_measure.py'
# (файл, было, стало, что это значит)
SPOILS = [
    (R, "if rc == 0 and r['Done'] and len(states) == 1", "if r['Done'] and len(states) == 1", 'сверка принимается при коде ssh не 0'),
    (R, "and states[0][1] == want and", "and", 'сверка другого MANIFEST принимается'),
    (R, "and bool(re.search(r'(?i)^active=active enabled=enabled$', bbm_line(raw, 'BBM_UNIT bb-mission-student.socket')))", "",
     'DONE без двери песочницы'),
    (R, "return bool(re.search(r'(?i)student sandbox: OK', bbm_line(raw, 'BBM_SANDBOX')))", "return True", 'песочница всегда «OK»'),
    (R, "    if g.get('ШАГ') != '61':\n", "    if False:\n", 'разрешение не сверяет ШАГ'),
    (R, "    if g.get('ПУСКАЧИ_МАК_SHA256') != launch_sha:\n        why.append('ПУСКАЧИ_МАК_SHA256 не ' + launch_sha + ' (код пускача Мака изменился после разрешения)')",
     "    if False:\n        pass", 'разрешение не сверяет код пускача Мака'),
    (R, "        why.append('ПАКЕТ_SHA256SUMS не ' + sums_sha + ' (пакет изменился после проверки или закрепление от другого пакета)')", "        pass",
     'закрепление не сверяет пакет'),
    (R, "if irc == 0 and st == 'installed_same' and s_ok and sb_ok:", "if irc == 0 and st == 'installed_same' and s_ok:", 'DONE без проверки песочницы'),
    (R, "if rrc == 0 and after['State'] == 'not_installed' and port_free:", "if rrc == 0 and after['State'] == 'not_installed':", 'откат DONE, хотя порт занят'),
    (R, "            if rel not in listed:\n                bad.append('нет в списке: ' + rel)", "            pass", 'файлы вне SHA256SUMS.txt не замечаются'),
    (R, "'\\n'.join(s[i:i + 76] for i in range(0, len(s), 76))", "'\\n'.join(s[i:i + 64] for i in range(0, len(s), 64))", 'base64 не по 76 знаков, как ПК'),
    (R, "files = ''.join(parts).rstrip('\\n')", "files = ''.join(parts)", '#@@FILES@@ не как на ПК (TrimEnd)'),
    (R, "            text = text.replace(mk + '\\n', val + '\\n')", "            text = text.replace(mk + '\\n', val + '\\n\\n')", 'метки заполняются не как на ПК'),
    (R, "    if mode in ('install', 'rollback'):\n        bb.require_terminal(log)\n", "", '61/62 без проверки окна внутри Python'),
    (R, "' files=' + str(len(rows) + 1)", "' files=' + str(len(rows))", 'шаг 2: другое число файлов'),
    (R, "    if stray:\n", "    if False:\n", 'лишние файлы в payload/ не замечаются'),
    (R, "    if b'\\r' in mbytes:\n", "    if False:\n", 'MANIFEST с CR принимается'),
    (R, "        opts = ['ServerAliveCountMax=6' if o == 'ServerAliveCountMax=3' else o for o in opts]\n", "", 'шаг с паролем: связь не как $ttyOpts ПК'),
    (R, "    b64 = base64.b64encode(rb_text.encode('utf-8')).decode('ascii')", "    b64 = base64.b64encode((rb_text + '\\n').encode('utf-8')).decode('ascii')",
     'откат шлёт не тот скрипт'),
    (R, "        drone.sleep(3)\n", "", 'нет паузы 3 с перед сверкой после установки'),
    (R, "        rc = drone.run_script(gen_check, o, e, 120)", "        rc = drone.run_script(gen_check, o, e, 60)", 'сверка ждёт не 120 с'),
    (R, "            if k.casefold() in seen:\n", "            if k in seen:\n", 'повтор ключа разрешения с другим регистром пропущен'),
    (R, "'НЕ СТОИТ'", "'НЕ УСТАНОВЛЕН'", 'строки журнала не как у ПК'),
    (R, "        if rel.startswith('/') or '..' in rel.split('/') or '\\\\' in rel:\n", "        if False:\n", 'путь списка сумм с «..» принимается'),
    (F, "    if not ok or g != PC_SHA:\n", "    if False:\n", '80: скрипт замера не сверяется'),
    (F, "not any(l.casefold() == 'fm_done' for l in lines)", "not any('fm_done' in l.casefold() for l in lines)", '80: FM_DONE внутри другой строки считается'),
    (F, "    rc = drone.run_script(script, o, e, 200)", "    rc = drone.run_script(script, o, e, 120)", '80: замер ждёт не 200 с'),
    ('bb_mission/61_ustanovka_bb_mission_e6b1.command', '[[ -t 0 && -t 1 ]] || die', '[[ 1 ]] || die', '61 без проверки окна Терминала'),
    ('bb_mission/62_otkat_bb_mission_e6b1.command', '[[ "${A2:u}" == "OTKAT" ]]', '[[ 1 ]]', '62 без второго слова'),
    ('bb_mission/60_sverka_bb_mission_e6b1.command', 'echo "ТОЛЬКО ЧТЕНИЕ,', 'echo "ЧТЕНИЕ,', '60: первая строка без «ТОЛЬКО ЧТЕНИЕ»'),
    # независимая проверка 01.12: С2, М1, М2
    (R, "    if lib not in sys.path:\n        sys.path.append(lib)\n", "    sys.path.insert(0, lib)\n", 'С2: lib/ раньше стандартной библиотеки'),
    (R, "    if want is None or hashlib.sha256(data).hexdigest() != want:", "    if False:", 'С2: bb_mac.py выполняется без сверки'),
    (R, "            elif f != '.DS_Store' and rel not in listed and rel not in LAUNCHER_FREE:", "            elif False:", 'С2: лишние файлы в bb_mission/ не замечаются'),
    # запрет ЗАПИСИ кэша (sys.dont_write_bytecode) порчей не проверить: /usr/bin/python3 этого Мака и так не пишет кэш (доказано 01.12)
    (F, "sys.pycache_prefix = tempfile.mkdtemp(prefix='bbm_nopyc_')    # и чужой .pyc рядом не читается\n", "",
     'С2: 80 читает подложенный .pyc рядом с run_bb_mission.py'),
    (F, "    if lbad:\n", "    if False:\n", 'М1: 80 не сверяет код пускача'),
    (R, "    if irc == 3 and st == 'installed_same':", "    if irc == 3:", 'М2: код 3 без «стоит» после шага'),
    (R, "    if irc == 17 and st == 'not_installed':", "    if irc == 17:", 'М2: код 17 без «не стоит» после шага'),
    (R, "    if irc == 4 and st == 'not_installed':", "    if irc == 4:", 'М2: код 4 без «не стоит» после шага'),
    (R, "re.search(r'(?i)student sandbox: OK'", "re.search(r'student sandbox: OK'", 'М2: песочница с учётом регистра (ПК без)'),
    (R, "    if n < 5:\n", "    if False:\n", 'М2: список кода пускача из 4 строк годится'),
    (R, "        if not m or '..' in m.group(2).split('/') or m.group(2).startswith('/'):", "        if not m:", 'М2: путь наружу в списке кода пускача'),
    (R, "r'(?mi)^BBM_STAGE_OK '", "r'(?mi)BBM_STAGE_OK '", 'М2: BBM_STAGE_OK не с начала строки'),
    (R, "        if re.search(r'(?m)^#@@', text):", "        if False:", 'М2: незаполненная метка в скрипте Pi'),
    (R, "    if len(rows) < 10:", "    if False:", 'М2: MANIFEST из 3 строк годится'),
    (R, "    if utf16_len(rb_text) > 9000:", "    if False:", 'М2: откат длиннее 9000 знаков'),
    (R, "            if os.path.islink(os.path.join(dirpath, d)):", "            if False:", 'Н7: папка-ссылка в bb_mission/ не замечается'),
    (R, "PKG_NAME = 'drone_pkg_bb_mission_030_e6b1_mac_20261204'", "PKG_NAME = 'drone_pkg_bb_mission_030_e6b1_mac_20261201'",
     '04.12: пускач берёт старую папку (чтение «взведён» не исправлено)'),
    ('bb_mission/62_otkat_bb_mission_e6b1.command', "../../drone_pkg_bb_mission_030_e6b1_mac_20261204/pi/bbm_rollback.sh",
     "../../drone_pkg_bb_mission_030_e6b1_mac_20261201/pi/bbm_rollback.sh", '04.12: окно 62 проверяет файл старой папки'),
    (R, "            if os.path.islink(os.path.join(dirpath, f)):\n                bad.append('ссылка ' + rel)\n            elif",
     "            if False:\n                pass\n            elif", 'Н7: файл-ссылка в bb_mission/ не замечается'),
]

LOCAL = os.path.dirname(SRC)
IGNORE = shutil.ignore_patterns('out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens', '_aside')


def run_tests(root):
    r = subprocess.run(['/usr/bin/python3', '-I', '-W', 'ignore', os.path.join(root, 'tests', 'test_bb_mission_mac.py')], capture_output=True, text=True,
                       cwd=root, env=dict(os.environ, BB_TEST_LOCAL=LOCAL))
    return r.returncode, (r.stdout + r.stderr)[-300:]


def resum(root):
    r = subprocess.run(['/usr/bin/python3', '-I', os.path.join(root, 'bb_mission', 'make_sums_puskachi.py')], capture_output=True, text=True)
    return r.returncode == 0


def main():
    base = tempfile.mkdtemp(prefix='mac_porcha_bbm_')
    caught = 0
    for i, (rel, a, b, what) in enumerate(SPOILS):
        root = os.path.join(base, '%02d' % i)
        shutil.copytree(SRC, root, ignore=IGNORE, symlinks=True)
        p = os.path.join(root, rel)
        s = open(p, encoding='utf-8').read()
        if s.count(a) != 1:
            print('НЕ ПРИМЕНИЛАСЬ %02d %s (вхождений %d)' % (i, what, s.count(a)))
            continue
        with open(p, 'w', encoding='utf-8') as f:
            f.write(s.replace(a, b))
        if not resum(root):
            print('НЕ ПЕРЕСЧИТАНЫ СУММЫ %02d %s' % (i, what))
            continue
        rc, tail = run_tests(root)
        ok = rc != 0 and 'FileNotFoundError' not in tail and 'нет пакетов рядом' not in tail
        caught += ok
        print(('ПОЙМАНА  ' if ok else 'НЕ ПОЙМАНА ') + '%02d %s' % (i, what) + ('' if ok else '   [' + tail.strip().splitlines()[-1] + ']'), flush=True)
    root = os.path.join(base, 'clean')     # контроль на КОПИИ без порчи (с тем же пересчётом сумм): падение копий - только от порчи
    shutil.copytree(SRC, root, ignore=IGNORE, symlinks=True)
    resum(root)
    rc, tail = run_tests(root)
    print('контроль: тесты на копии без порчи - ' + ('проходят' if rc == 0 else 'ПАДАЮТ: ' + tail))
    print('ПОРЧИ ПОЙМАНЫ %d из %d (копии в %s, оставлены)' % (caught, len(SPOILS), base))
    return 0 if caught == len(SPOILS) and rc == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
