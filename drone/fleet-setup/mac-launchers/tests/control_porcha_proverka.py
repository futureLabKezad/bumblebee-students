# -*- coding: utf-8 -*-
"""control_porcha_proverka.py (Claude, 04.12.2026): контроль «на порчу» тестов шага proverka (tests/test_proverka.py).
Каждая порча - одна правка в КОПИИ папки пускачей; после неё запускается ОДИН названный тест, и он должен упасть (именно он, FAIL, а не
ошибка запуска). В конце - все тесты на копии без порчи: они должны пройти.
Запуск:  /usr/bin/python3 -I -B tests/control_porcha_proverka.py      Итог: «ПОРЧИ ПОЙМАНЫ n из m».
Сама папка не меняется, к дрону не подключается, настоящие окна .command не запускает (в тестах - только подставные окна)."""
import os
import re
import shutil
import subprocess
import sys
import tempfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL = os.environ.get('BB_TEST_LOCAL') or os.path.dirname(SRC)
RP = 'proverka/run_proverka.py'
W99 = 'proverka/99_PROVERKA_DRONA_e6b1.command'
# (файл, было, стало, что это значит, тест, который должен упасть)
SPOILS = [
    # --- Б-С1: три вида ответа ---
    (RP, "        return 'read', 'прочитано (без оценки)', [], None\n", "        return 'norm', 'в норме', [], None\n",
     'Б-С1: шаг, который только читает, снова «в норме»', 'A_Kinds.test_read_only_steps_alone_are_not_all_ok'),
    (RP, "    if bad or not norm:\n", "    if bad:\n", 'итог «всё в норме» без единого оценённого шага', 'A_Kinds.test_read_only_steps_alone_are_not_all_ok'),
    (RP, "    if rc != 0:\n        return 'bad', bad_of(rc), [], None\n", "    if rc not in (0, 5):\n        return 'bad', bad_of(rc), [], None\n",
     'код 5 окна («не так») прячется', 'A_Kinds.test_codes_are_not_hidden'),
    (RP, "' + names(norm) + '. Только прочитано, без оценки: ' + names(read)\n        + '. На дроне ничего не менялось.')",
     "' + names(norm + read)\n        + '. На дроне ничего не менялось.')", 'итог не различает оценённые и только прочитанные шаги',
     'A_Kinds.test_final_line_names_judged_and_read_steps'),
    (RP, "        ok, why = judge_bbm(text)\n", "        ok, why = True, []\n", '60: код 0 снова значит «в норме»', 'A_Kinds.test_one_bad_step_spoils_the_total'),
    (RP, "+ ('получено ' + sq.group(1) + ', пропущено ' + sq.group(2) if sq else 'нет данных'))", "+ 'нет данных')",
     '95: нет строки про потерянные пакеты', 'A_Kinds.test_notes_90_95'),
    # --- 91f: оценка сторожа ---
    (RP, "        return ('norm' if ok else 'bad'), ('в норме' if ok else 'НЕ ТАК') + ' (' + name + ')', ['НЕ ТАК: ' + w for w in why], guard\n",
     "        return 'norm', 'в норме (' + name + ')', [], guard\n", '91f: код 0 снова значит «в норме»', 'B_Guard.test_foreign_drone_py'),
    (RP, "        if got is not None and got != want:\n", "        if False:\n", '91f: 7 мест не сверяются', 'B_Guard.test_each_of_7_places_is_checked'),
    (RP, "    if len(pp) != 1 or pp[0].strip() != t['prefix']:\n", "    if False:\n", '91f: оверлей r2j не сверяется', 'B_Guard.test_prefix_service_and_done_line'),
    (RP, "    if len(sv) != 1 or sv[0].strip() != 'active':\n", "    if False:\n", '91f: служба bumblebee не сверяется', 'B_Guard.test_prefix_service_and_done_line'),
    (RP, "    if not re.search(r'(?m)^BB_PG1_CHECK_DONE\\s*$', text):\n", "    if False:\n", '91f: недочитанная сверка годится',
     'B_Guard.test_prefix_service_and_done_line'),
    (RP, "        t = {'pg1e': pf.SHA['drone_old'], 'pg1f': pf.SHA['drone_new'],", "        t = {'pg1e': pf.SHA['drone_new'], 'pg1f': pf.SHA['drone_old'],",
     '91f: pg1e и pg1f перепутаны', 'B_Guard.test_table_comes_from_run_pg1f_and_is_what_the_task_says'),
    (RP, "    ('91f', 'сторож и floor_hold: файлы', 'pg1f_drone/91f_sverka_pg1f_e6b1.command', 'guard'),",
     "    ('91f', 'сторож и floor_hold: файлы', 'pg1_drone/91_sverka_pg1_e6b1.command', 'guard'),", 'в списке старое окно 91',
     'B_Guard.test_table_comes_from_run_pg1f_and_is_what_the_task_says'),
    (RP, "        got = files.get(key, [])\n        if len(got) != 1:\n", "        got = files.get(key, [])\n        if len(got) < 1:\n",
     '91f: две строки про один файл годятся (берётся первая)', 'B_Guard.test_duplicate_and_wrong_path_lines'),
    (RP, "and [c[0] for c in t['ctx']] == CTX_KEYS and", "and", '91f: таблица из 5 мест вместо 7 годится', 'B_Guard.test_broken_table_is_refused'),
    # --- Б-С2: выбор окна узла ---
    (RP, "                num, rel = node[guard]\n", "                num, rel = node['pg1e']\n", 'Б-С2: узел всегда проверяется окном 94 (pg1e)',
     'C_Node.test_pg1e_runs_94_and_pg1f_runs_94f'),
    (RP, "        guard = 'pg1e' if dr == t['pg1e'] else 'pg1f' if dr == t['pg1f'] else 'pg1g' if dr == t['pg1g'] else None\n", "        guard = 'pg1f' if dr == t['pg1f'] else 'pg1e'\n",
     'Б-С2: чужой drone.py считается сторожем pg1e, окно узла запускается', 'C_Node.test_unknown_guard_runs_no_node_window'),
    (RP, "NODE = {'pg1e': ('94', 'pg1_drone/94_sostoyanie_uzla_pg1_e6b1.command'),\n        'pg1f': ('94f', 'pg1f_drone/94f_sostoyanie_uzla_pg1f_e6b1.command'),",
     "NODE = {'pg1f': ('94', 'pg1_drone/94_sostoyanie_uzla_pg1_e6b1.command'),\n        'pg1e': ('94f', 'pg1f_drone/94f_sostoyanie_uzla_pg1f_e6b1.command'),",
     'Б-С2: окна узла перепутаны', 'C_Node.test_real_plan'),
    (RP, " else 'pg1g' if dr == t['pg1g'] else None\n", " else None\n", '05.12: сторож pg1g не опознан - окно 94g не запускается', 'C_Node.test_pg1e_runs_94_and_pg1f_runs_94f'),
    (RP, "and t['pg1g_old'] == t['pg1f']\n", "\n", '05.12: не проверено, что pg1g ставится поверх pg1f', 'B_Guard.test_broken_table_is_refused'),
    # --- 60 ---
    (RP, "    if ar is not None and ar != 'false':\n", "    if False:\n", '60: «взведён» не сверяется', 'D_Bbm.test_each_condition'),
    (RP, "    if un is not None and un != BBM_GOOD_UNITS:\n", "    if False:\n", '60: службы не сверяются', 'D_Bbm.test_each_condition'),
    (RP, "        if not m or not (int(m.group(1)) == int(m.group(2)) == int(m.group(3)) > 0):\n", "        if not srv.startswith('СТОИТ'):\n",
     '60: «СТОИТ ДРУГОЕ» годится', 'D_Bbm.test_each_condition'),
    # --- Б-М1: правило «ТОЛЬКО ЧТЕНИЕ» ---
    (RP, "    if not READ_ONLY_LINE.match(l2) or not l2.endswith('\"') or l2.count('\"') != 2:\n", "    if not READ_ONLY_LINE.match(l2):\n",
     'Б-М1: вторая строка не обязана кончаться кавычкой', 'E_ReadOnlyRule.test_refused_windows_are_never_run'),
    (RP, "    if re.search(r'[$`\\\\]', l2) or 'МЕНЯЕТ ДРОН' in l2:\n", "    if False:\n", 'Б-М1: во второй строке можно $( ) и «МЕНЯЕТ ДРОН»',
     'E_ReadOnlyRule.test_refused_windows_are_never_run'),
    (RP, "    if len(lines) < 2 or lines[0] != '#!/bin/zsh':\n", "    if len(lines) < 2 or lines[0].strip() != '#!/bin/zsh':\n",
     'Б-М1: первая строка сверяется нестрого', 'E_ReadOnlyRule.test_refused_windows_are_never_run'),
    (RP, "    return not FORBIDDEN.search(text)\n", "    return True\n", 'Б-М1: тело окна не смотрится (install, --safety, [[ -t 0, bb_tools)',
     'E_ReadOnlyRule.test_change_window_with_read_only_first_lines_is_refused_by_its_body'),
    (RP, "|run_\\w+\\.py (install|rollback)')", "')", 'Б-М1: вызов install/rollback в теле окна годится',
     'E_ReadOnlyRule.test_refused_windows_are_never_run'),
    (RP, "        with open(path, encoding='utf-8', newline='') as f:\n", "        with open(path, encoding='utf-8') as f:\n",
     'Б-М1: концы строк CRLF снова проходят', 'E_ReadOnlyRule.test_raw_bytes_and_links'),
    # --- Б-М2, Б-М3: строки итога ---
    (RP, "    keep = [l for l in keep if FIRST.match(l)] + [l for l in keep if not FIRST.match(l)]\n", "",
     'Б-М2: «НЕ ТАК» не идут первыми', 'F_Lines.test_bad_lines_first_and_the_rest_is_counted'),
    (RP, "    if len(keep) > len(out):\n", "    if False:\n", 'Б-М2: нет слов «и ещё N строк»', 'F_Lines.test_bad_lines_first_and_the_rest_is_counted'),
    (RP, "(0x7f, 0x9f), ", "(0x7f, 0x7f), ", 'Б-М3: знаки C1 проходят в окно', 'F_Lines.test_control_characters_do_not_reach_the_terminal'),
    (RP, "(0x2028, 0x202e), ", "", 'Б-М3: знаки разворота текста проходят в окно', 'F_Lines.test_control_characters_do_not_reach_the_terminal'),
    (RP, "((0x00, 0x1f), ", "((0x00, 0x08), (0x0b, 0x1f), ", 'Б-М3: табуляция проходит в окно', 'F_Lines.test_control_characters_do_not_reach_the_terminal'),
    (RP, "    return s if len(s) <= MAX_LEN else s[:MAX_LEN - 1] + '…'\n", "    return s\n", 'Б-М3: длина строки не ограничена',
     'F_Lines.test_long_lines_are_cut_to_300'),
    # --- Б-М4: зависания ---
    (RP, "            if rc is not None and now - t_exit >= drain_s:\n", "            if False:\n",
     'Б-М4а: после выхода окна кнопка ждёт конца его трубы без предела', 'G_Hangs.test_grandchild_holding_the_pipe_does_not_hold_the_button'),
    (RP, "        if held or hung:                                # остатки группы окна - остановить, прочитанное сохранить\n", "        if False:\n",
     'Б-М4а: остатки группы окна не останавливаются', 'G_Hangs.test_grandchild_in_the_same_group_is_stopped_after_the_window_left'),
    (RP, "            if rc is None and not hung and now - t0 >= timeout_s:\n", "            if False:\n",
     'предел времени окна не действует (зависшее окно не останавливается)', 'G_Hangs.test_hang_is_reported_children_are_killed_and_next_runs'),
    (RP, "        stopped = _stop_running()                       # сначала", "        stopped = False                       # сначала",
     'Б-М4б: по сигналу окно шага не останавливается', 'G_Hangs.test_sigterm_stops_the_running_window'),
    (RP, "    old = _handlers(say)\n", "    old = {}\n", 'Б-М4б: обработчики сигналов не ставятся', 'G_Hangs.test_sighup_stops_the_running_window'),
    (RP, "    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):\n        try:\n            old[s] = signal.signal(s, on_signal)",
     "    for s in (signal.SIGTERM, signal.SIGHUP):\n        try:\n            old[s] = signal.signal(s, on_signal)",
     'Б-М4б: SIGINT (Ctrl-C) не обрабатывается', 'G_Hangs.test_sigint_stops_the_running_window'),
    (RP, "            if PARENT[0] is not None and os.getppid() != PARENT[0]:\n", "            if False:\n",
     'Б-М4б: окно кнопки убито - шаг остаётся работать в фоне', 'G_Hangs.test_killed_parent_window_stops_the_running_window'),
    # --- main и окно ---
    (RP, "    log.add('# VERDICT ' + ('ALL_OK' if code == 0 else", "    log.add('# VERDICT ' + ('ALL_OK' if True else", 'в журнале ALL_OK при плохом итоге',
     'H_MainAndWindow.test_main_on_a_fake_kit'),
    (W99, '83, 91f, 94, 94f или 94g (по тому, какой сторож стоит: pg1e, pg1f или pg1g), 90, 95, 60', '83, 91, 94, 90, 95, 60', 'окно 99 называет старые шаги 91 и 94',
     'H_MainAndWindow.test_window_99'),
]
IGNORE = shutil.ignore_patterns('out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens', '_aside*')
INFRA = ('нет проекта рядом', 'ModuleNotFoundError', 'SyntaxError', 'IndentationError', 'ImportError', 'NameError')


def run_tests(root, name=None):
    argv = ['/usr/bin/python3', '-I', '-B', '-W', 'ignore', os.path.join(root, 'tests', 'test_proverka.py')] + ([name] if name else [])
    r = subprocess.run(argv, capture_output=True, text=True, cwd=root, env=dict(os.environ, BB_TEST_LOCAL=LOCAL), stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


def main():
    base = tempfile.mkdtemp(prefix='proverka_porcha_')
    caught = 0
    for i, (rel, a, b, what, test) in enumerate(SPOILS):
        root = os.path.join(base, '%02d' % i)
        shutil.copytree(SRC, root, ignore=IGNORE, symlinks=True)
        p = os.path.join(root, rel)
        with open(p, encoding='utf-8', newline='') as f:
            s = f.read()
        if s.count(a) != 1:
            print('НЕ ПРИМЕНИЛАСЬ %02d %s (вхождений %d)' % (i, what, s.count(a)))
            continue
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(s.replace(a, b))
        rc, out = run_tests(root, test)
        how = re.findall(r'(?m)^(FAIL|ERROR): (\w+) ', out)
        ok = rc != 0 and how == [('FAIL', test.split('.')[1])] and not any(x in out for x in INFRA)
        caught += ok
        print(('ПОЙМАНА    ' if ok else 'НЕ ПОЙМАНА ') + '%02d %s  [%s]' % (i, what, test) + ('' if ok else '   итог: ' + (out.strip().splitlines() or ['?'])[-1] + ' ' + str(how)))
        sys.stdout.flush()
    root = os.path.join(base, 'clean')     # контроль на КОПИИ без порчи: падение копий должно быть только от порчи
    shutil.copytree(SRC, root, ignore=IGNORE, symlinks=True)
    rc, out = run_tests(root)
    m = re.search(r'(?m)^Ran (\d+) tests', out)
    clean = rc == 0 and bool(re.search(r'(?m)^OK\s*$', out))
    print('БЕЗ ПОРЧИ (копия): ' + ('все %s тестов прошли' % (m.group(1) if m else '?') if clean else 'ТЕСТЫ НЕ ПРОШЛИ: ' + (out.strip().splitlines() or ['?'])[-1]))
    print('ПОРЧИ ПОЙМАНЫ %d из %d. Копии (оставлены, ничего не удалено): %s' % (caught, len(SPOILS), base))
    return 0 if caught == len(SPOILS) and clean else 1


if __name__ == '__main__':
    sys.exit(main())
