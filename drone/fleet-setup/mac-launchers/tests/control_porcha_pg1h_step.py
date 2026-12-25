# -*- coding: utf-8 -*-
"""control_porcha_pg1h_step.py (Claude, 04.12.2026): контроль «на порчу» тестов шага pg1h_drone (tests/test_pg1h_step.py).
Каждая порча - одна правка в КОПИИ папки пускачей; после неё запускается ОДИН названный тест, и он должен упасть (именно он, а не сверка сумм:
после порчи скрипта Pi в копии заново считается pg1h_drone/SHA256SUMS.txt, иначе любую порчу ловила бы только сверка сумм и контроль
ничего бы не доказывал). В конце - все тесты на копии без порчи: они должны пройти.
Запуск:  /usr/bin/python3 -I -B tests/control_porcha_pg1h_step.py      Итог: «ПОРЧИ ПОЙМАНЫ n из m».
Сама папка не меняется, к дрону не подключается, окна .command не запускает."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL = os.environ.get('BB_TEST_LOCAL') or os.path.dirname(SRC)
PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'
PG1H = 'ebf1106831a3c5a4389c564278499b0bcb29e11c735d6bf7fd43a98855306608'
RP = 'pg1h_drone/run_pg1h.py'
MK = 'pg1h_drone/make_pg1h_step.py'
IN = 'pg1h_drone/pi/pg1h_install.sh'
RB = 'pg1h_drone/pi/pg1h_rollback.sh'
ND = 'pg1h_drone/pi/pg1h_node.sh'
CK = 'pg1h_drone/pi/pg1h_check.sh'
W92 = 'pg1h_drone/92h_ustanovka_pg1h_e6b1.command'
W93 = 'pg1h_drone/93h_otkat_pg1h_e6b1.command'
W94 = 'pg1h_drone/94h_sostoyanie_uzla_pg1h_e6b1.command'
# (файл, было, стало, что это значит, тест, который должен упасть)
SPOILS = [
    # --- таблица и сборка скрипта Pi ---
    (RP, "CTX = CTX_FH + CTX_SVC ", "CTX = CTX_FH ", '92h: в CTX 5 мест вместо 7 (нет файлов служб)', 'B_Generation.test_install_script'),
    (RP, "'drone_old': '" + PG1G + "', 'drone_new': '" + PG1H + "',", "'drone_old': '" + PG1H + "', 'drone_new': '" + PG1G + "',",
     'таблица: «было» и «станет» переставлены', 'B_Generation.test_install_script'),
    (RP, "    name = 'pg1h_' + mode + '_' + stamp\n", "    name = 'pg1_' + mode + '_' + stamp\n", 'имена журналов как у шага 92', 'B_Generation.test_out_file_names'),
    # --- разрешение ---
    (RP, "    if g.get('ШАГ') != '92h':\n", "    if False:\n", 'разрешение не сверяет ШАГ', 'C_Gate.test_bad_gates'),
    (RP, "    if g.get('DRONE_PY_SHA256') != SHA['drone_new']:\n", "    if False:\n", 'разрешение не сверяет sha pg1h', 'C_Gate.test_bad_gates'),
    (RP, "    if g.get('DRONE_PY_OLD_SHA256') != SHA['drone_old']:\n", "    if False:\n", 'разрешение не сверяет sha pg1g', 'C_Gate.test_bad_gates'),
    (RP, "    if not g.get('ИТОГ_GAZEBO'):\n", "    if False:\n", 'пустой ИТОГ_GAZEBO годится', 'C_Gate.test_bad_gates'),
    (RP, "    if dup:\n", "    if False:\n", 'повтор ключей разрешения годится', 'C_Gate.test_duplicate_keys'),
    (RP, "    gate = os.path.join(HERE, 'gates', 'PG1H_E6B1_APPROVED.txt')\n", "    gate = os.path.join(HERE, 'gates', 'PG1_E6B1_APPROVED.txt')\n",
     'берётся разрешение шага 92', 'C_Gate.test_missing_gate'),
    # --- вердикты ---
    (RP, "    files_svc = ctx_ok(fsha, CTX_SVC)", "    files_svc = True", '91h: файлы служб не сверяются', 'D_Verdicts.test_check_service_file_differs'),
    (RP, "    elif fh and pp_ok and fsha.get('dr') == SHA['drone_old']:\n", "    elif fh and pp_ok:\n", '91h: «можно ставить» при любом drone.py',
     'D_Verdicts.test_check_foreign_drone_py'),
    (RP, "log.say('ВАЖНО: исправление заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона", "log.add('исправление стоит, перезагрузка не нужна",
     '92h: нет слов о перезагрузке после установки', 'D_Verdicts.test_install_done_says_reboot'),
    (RP, "log.say('ВАЖНО: откат заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона", "log.add('откат сделан, перезагрузка не нужна",
     '93h: нет слов о перезагрузке после отката', 'D_Verdicts.test_rollback_done_says_reboot'),
    (RP, "(mode != 'install' or ctx_n == len(CTX))", "True", '92h: «Готово» без сверки 7 мест CTX', 'D_Verdicts.test_install_needs_all_7_ctx'),
    (RP, "    mavsub_note(raw, log)      # К СВЕДЕНИЮ: в список bad и в код итога не входит\n",
     "    if mavsub_note(raw, log):\n        bad.append('узел flight слушает поток полётника')\n", '94h: PF_MAVSUB меняет код итога',
     'D_Verdicts.test_node_mavsub_flight_does_not_change_exit_code'),
    (RP, "    if 'flight' in names:\n", "    if False:\n", '94h: нет строки «важно» про узел flight', 'D_Verdicts.test_node_mavsub_texts'),
    (RP, "    if sh.get('dr') != SHA['drone_new']:\n", "    if False:\n", '94h: drone.py не сверяется с pg1h', 'D_Verdicts.test_node_wrong_drone_py'),
    # --- отказы ---
    (RP, "safety.upper() != 'SERVICE-PG1H'", "safety.upper() not in ('SERVICE-PG1H', 'SERVICE-PG1')", '92h: годится слово подтверждения шага 92',
     'E_Refusals.test_safety_words'),
    (RP, "        ok, g = bb.sums_ok(HERE, './' + rel, 'SHA256SUMS.txt')\n", "        ok, g = True, ''\n", 'скрипты Pi не сверяются с SHA256SUMS.txt',
     'E_Refusals.test_spoiled_pi_script'),
    (RP, "            if g != want:\n", "            if False:\n", 'files/drone.py не сверяется по sha256', 'E_Refusals.test_spoiled_drone_py'),
    # --- скрипты Pi (на подставном «дроне») ---
    (IN, '[ "$nc" -eq 7 ] && [ "$ns" -eq 2 ] || stop', '[ "$nc" -eq 5 ] || stop', 'Pi: установка ждёт 5 мест CTX вместо 7', 'F_FakePi.test_install_demands_7_ctx_rows'),
    (IN, '[ "$nc" -eq 7 ] && [ "$ns" -eq 2 ] || stop', '[ "$nc" -eq 7 ] || stop', 'Pi: 7 мест CTX без двух файлов служб годятся',
     'F_FakePi.test_install_demands_7_ctx_rows'),
    (IN, '[ "$nsvc" -eq 0 ] || stop "файл службы на дроне другой', 'true || stop "файл службы на дроне другой', 'Pi: другой файл службы не останавливает установку',
     'F_FakePi.test_install_stops_on_other_service_file'),
    (IN, 'case "$key" in nm|wm) nsvc=$((nsvc+1));; *) nctx=$((nctx+1));; esac; fi', 'nctx=$((nctx+1)); fi',
     'Pi: другой файл службы назван «floor_hold не целиком», а не «разбор у Claude»', 'F_FakePi.test_install_stops_on_other_service_file'),
    (IN, 'BK="$H/bb_backup/pg1h_guard_$STAMP"', 'BK="$H/bb_backup/pg1_guard_$STAMP"', 'Pi: резерв пишется в папку шага 92', 'F_FakePi.test_install_already_rollback_round_trip'),
    (RB, '"$H"/bb_backup/pg1h_guard_[0-9]', '"$H"/bb_backup/pg1_guard_[0-9]', 'Pi: откат ищет резерв шага 92', 'F_FakePi.test_rollback_takes_only_its_own_intact_backup'),
    (RB, ' || [ "$(sha256sum "$d/old/$rel" | cut -c1-64)" != "$old" ]; then ok=0; fi', '; then ok=0; fi', 'Pi: откат не сверяет sha файла в резерве',
     'F_FakePi.test_rollback_takes_only_its_own_intact_backup'),
    (CK, 'nm ros2_ws/src/bumblebee/scripts/notify_manager.py\n', '', 'Pi: сверка не снимает sha notify_manager.py', 'F_FakePi.test_check_end_to_end'),
    (ND, '"Endpoint type: SUBSCRIPTION"*) ms=', '"Endpoint type: "*) ms=', 'Pi: в подписчики попадают и издатели', 'G_Node.test_mavsub_line'),
    (ND, "| LC_ALL=C tr -c 'A-Za-z0-9_./,-' '?' | cut -c1-300", "| cut -c1-300", 'Pi: имена узлов печатаются без очистки', 'G_Node.test_mavsub_line'),
    (ND, "| LC_ALL=C tr -c 'A-Za-z0-9_./,-' '?' | cut -c1-300", "| LC_ALL=C tr -c 'A-Za-z0-9_./,-' '?'", 'Pi: строка PF_MAVSUB без предела длины', 'G_Node.test_mavsub_line'),
    (ND, 'if [ -z "$mi" ]; then echo "PF_MAVSUB none"', 'if [ -z "$mi" ]; then stop "нет ответа ros2 topic info"', 'Pi: нет ответа о подписчиках = отказ 94h',
     'G_Node.test_whole_node_script_on_fake_pi'),
    (ND, "c=$(printf '%s\\n' \"$rr\" | grep -m1 -xE 'true|false')", "c=$(printf '%s\\n' \"$rr\" | grep -m1 -E 'true|false')", 'Pi: чтение «связь» не как в исправленном pg1_node.sh',
     'G_Node.test_armed_reading_is_untouched'),
    # --- окна ---
    (W92, '[[ -t 0 && -t 1 ]] || die', '[[ 1 ]] || die', '92h без проверки окна Терминала', 'H_Commands.test_static'),
    (W92, '[[ "${A2:u}" == "PG1H" ]] || die', '[[ 1 ]] || die', '92h без второго слова', 'H_Commands.test_92h_flow'),
    (W92, '[[ -f gates/PG1H_E6B1_APPROVED.txt ]] || die', '[[ 1 ]] || die', '92h не смотрит, есть ли разрешение', 'H_Commands.test_92h_flow'),
    (W92, 'ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона (службы держат', 'перезагрузки (службы держат', '92h: окно не говорит о полной перезагрузке', 'H_Commands.test_92h_flow'),
    (W93, '[[ "${A2:u}" == "OTKAT" ]] || die', '[[ 1 ]] || die', '93h без второго слова', 'H_Commands.test_93h_flow'),
    (W94, 'echo "ТОЛЬКО ЧТЕНИЕ, ', 'echo "ЧТЕНИЕ, ', '94h: первая строка без «ТОЛЬКО ЧТЕНИЕ»', 'H_Commands.test_static'),
    # --- сборщик pg1h (15.12: шаг собран из pg1g_drone) ---
    (MK, '"(pg1g, стоит на e6b1 с 05.12 18:55)", 1),\n', '"(pg1g, стоит на e6b1 с 05.12 18:54)", 1),\n',
     'сборщик собирает не то, что лежит', 'A_Build.test_rebuild_equals_shipped'),
    (MK, "    (re.escape(NM_OLD), '\\x01NMH\\x01', NM_NEW),\n", "", 'сборщик: сумма notify_manager.py не заменена (38f2799d вместо led_idle)',
     'A_Build.test_rebuild_equals_shipped'),
    (MK, "    ('6972e3c1', '\\x01NEWS\\x01', PG1H[:8]),\n", "", 'сборщик: одна замена имён пропущена', 'A_Build.test_rebuild_equals_shipped'),
    (MK, "        if sha(b) != want:\n", "        if False:\n", 'сборщик не сверяет исходники pg1g_drone', 'A_Build.test_builder_refuses_other_sources'),
    (MK, "    if sha(db) != PG1H:\n", "    if False:\n", 'сборщик берёт любой drone.py пакета', 'A_Build.test_builder_refuses_other_sources'),
    (MK, "        if os.path.exists(os.path.join(root, k)):\n", "        if False:\n", 'сборщик не отказывает при готовых файлах', 'A_Build.test_builder_refuses_to_overwrite'),
]
IGNORE = shutil.ignore_patterns('out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens', '_aside*')
INFRA = ('нет проекта рядом', 'ModuleNotFoundError', 'SyntaxError', 'IndentationError', 'ImportError')


def run_tests(root, name=None):
    argv = ['/usr/bin/python3', '-I', '-B', '-W', 'ignore', os.path.join(root, 'tests', 'test_pg1h_step.py')] + ([name] if name else [])
    r = subprocess.run(argv, capture_output=True, text=True, cwd=root, env=dict(os.environ, BB_TEST_LOCAL=LOCAL))
    return r.returncode, r.stdout + r.stderr


def resum(root):
    """после порчи скрипта Pi - заново список сумм шага В КОПИИ (чтобы порчу ловил названный тест, а не сверка сумм)"""
    step = os.path.join(root, 'pg1h_drone')
    rows = []
    for rel in ('pi/pg1h_check.sh', 'pi/pg1h_install.sh', 'pi/pg1h_node.sh', 'pi/pg1h_rollback.sh'):
        rows.append(hashlib.sha256(open(os.path.join(step, rel), 'rb').read()).hexdigest() + ' *./' + rel + '\n')
    with open(os.path.join(step, 'SHA256SUMS.txt'), 'w', encoding='utf-8') as f:
        f.write(''.join(rows))


def main():
    base = tempfile.mkdtemp(prefix='pg1h_porcha_')
    caught = 0
    for i, (rel, a, b, what, test) in enumerate(SPOILS):
        root = os.path.join(base, '%02d' % i)
        shutil.copytree(SRC, root, ignore=IGNORE, symlinks=True)
        p = os.path.join(root, rel)
        s = open(p, encoding='utf-8').read()
        if s.count(a) != 1:
            print('НЕ ПРИМЕНИЛАСЬ %02d %s (вхождений %d)' % (i, what, s.count(a)))
            continue
        with open(p, 'w', encoding='utf-8') as f:
            f.write(s.replace(a, b))
        if '/pi/' in rel:
            resum(root)
        rc, out = run_tests(root, test)
        how = re.findall(r'(?m)^(FAIL|ERROR): (\w+) ', out)
        ok = rc != 0 and how == [('FAIL', test.split('.')[1])] and not any(x in out for x in INFRA)
        caught += ok
        print(('ПОЙМАНА    ' if ok else 'НЕ ПОЙМАНА ') + '%02d %s  [%s]' % (i, what, test) + ('' if ok else '   итог: ' + (out.strip().splitlines() or ['?'])[-1] + ' ' + str(how)))
    root = os.path.join(base, 'clean')     # контроль на КОПИИ без порчи: падение копий должно быть только от порчи
    shutil.copytree(SRC, root, ignore=IGNORE, symlinks=True)
    rc, out = run_tests(root)
    m = re.search(r'(?m)^Ran (\d+) tests', out)
    print('контроль: все тесты на копии без порчи - ' + (('проходят (' + m.group(1) + ')') if rc == 0 and m else 'ПАДАЮТ: ' + out[-400:]))
    print('ПОРЧИ ПОЙМАНЫ %d из %d (копии в %s, оставлены)' % (caught, len(SPOILS), base))
    return 0 if caught == len(SPOILS) and rc == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
