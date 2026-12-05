# -*- coding: utf-8 -*-
"""control_porcha_opis.py (Claude, 04.12.2026): контроль «на порчу» тестов шага diag_opis (tests/test_opis.py).
Каждая порча - одна правка в КОПИИ папки пускачей; после неё запускается ОДИН названный тест, и он должен упасть (именно он, FAIL, а не
ошибка запуска и не сверка сумм: после порчи pi/opis.sh в копии заново считается diag_opis/SHA256SUMS.txt, иначе любую порчу скрипта
ловила бы только сверка сумм и контроль ничего бы не доказывал). В конце - все тесты на копии без порчи: они должны пройти.
Запуск:  /usr/bin/python3 -I -B tests/control_porcha_opis.py      Итог: «ПОРЧИ ПОЙМАНЫ n из m».
Сама папка не меняется, к дрону не подключается, окна .command не запускает."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OP = 'diag_opis/pi/opis.sh'
RO = 'diag_opis/run_opis.py'
W96 = 'diag_opis/96_opis_karty_e6b1.command'
# (файл, было, стало, что это значит, тест, который должен упасть)
SPOILS = [
    # --- главные свойства: содержимое не печатается, ничего не пишется, ввод не съедается ---
    (OP, 'else v=""; IFS= read -r v < "$f" || true; q "${v:0:160}"; echo "OP_VERSION $Q"; st version ok; fi',
     'else q "$(tr \'\\n\' \' \' < "$f")"; echo "OP_VERSION $Q"; st version ok; fi', 'печатается весь файл версии, а не первая строка',
     'B_FakeRoot.test_no_content_marker_in_the_output'),
    (OP, "grep -vc -e '^[[:space:]]*#' -e '^[[:space:]]*$')\"; st crontab ok", "grep -v -e '^[[:space:]]*#' -e '^[[:space:]]*$' | tr '\\n' ' ')\"; st crontab ok",
     'печатаются сами строки crontab, а не их число', 'B_FakeRoot.test_no_content_marker_in_the_output'),
    (OP, '" shell=" $7 " name=" $1 }\'', '" shell=" $7 " name=" $1 " gecos=" $5 }\'', 'из /etc/passwd печатается поле с настоящим именем',
     'B_FakeRoot.test_no_content_marker_in_the_output'),
    (OP, 'sec need_sudo\n', 'sec need_sudo\nnames root OP_ROOT "$R/root" 100 n\n', 'Ц-М6: /root перечисляется', 'B_FakeRoot.test_no_content_marker_in_the_output'),
    (OP, '  walk bb_mission OP_BBM "$d" "$d" 3 400 s\n', '  walk bb_mission OP_BBM "$d" "$d" 9 400 s\n', '/var/lib/bb_mission читается глубже 3 уровней',
     'B_FakeRoot.test_no_content_marker_in_the_output'),
    (OP, 'H="$HOME"\n', 'H="$HOME"\n: > "$H/.opis_was_here"\n', 'скрипт создаёт файл на Pi', 'B_FakeRoot.test_nothing_is_created_changed_or_deleted'),
    (OP, '  echo "OP_TEST_ROOT set"\n', '  :\n', 'подставной корень не объявлен в выводе', 'B_FakeRoot.test_reaches_done'),
    (OP, '-f NAME,TYPE connection show', '-f NAME,TYPE,UUID connection show', 'у nmcli спрашивается больше, чем имя и тип', 'B_FakeRoot.test_sections_and_values'),
    (OP, 'if command -v nice > /dev/null 2>&1; then NICE="nice -n 19"; fi\n', '', 'Ц-М5: du идёт без nice',
     'B_FakeRoot.test_stdin_of_every_command_is_dev_null_and_heavy_ones_are_niced'),
    (OP, 'exec < /dev/null\n', ':\n', 'Ц-М2: ввод оболочки не закрыт', 'B2_Stdin.test_nothing_after_main_is_read'),
    # --- Ц-С1: «нет» / «не прочитано» / «обрезано» ---
    (OP, "  *) st wifi_profiles no_answer; cnt wifi_profiles '?' 0;;", "  *) st wifi_profiles ok; cnt wifi_profiles 0 0;;", 'Ц-С1а: nmcli не ответил = «профилей 0»',
     'C_NotReadNoneCut.test_nmcli_missing_slow_failed_empty'),
    (OP, '  if [ ! -r "$2" ] || [ ! -x "$2" ]; then st "$1" no_access; cnt "$1" \'?\' 0; return 1; fi', '  if [ ! -r "$2" ] || [ ! -x "$2" ]; then st "$1" absent; cnt "$1" 0 0; return 1; fi',
     'Ц-С1г: папка без доступа = «нет»', 'C_NotReadNoneCut.test_folder_without_access_absent_and_empty'),
    (OP, '      else WP=1; q "${e#"$base"/}"; printf \'OP_NOACCESS| %s %s\\n\' "$sec" "$Q"; fi', '      fi', 'Ц-С1г: вложенная папка без доступа пропускается молча',
     'C_NotReadNoneCut.test_folder_without_access_absent_and_empty'),
    (OP, ' if [ "$2" != "?" ] && [ "$2" -gt "$3" ]; then echo "OP_TRUNC $1 total=$2 shown=$3"; fi; }', ' }', 'Ц-С1б: список обрезается без строки OP_TRUNC',
     'C_NotReadNoneCut.test_more_entries_than_the_cap'),
    (OP, '  dirok "$sec" "$dir" || return 0\n  for e in "$dir"/.[!.]* "$dir"/..?* "$dir"/*; do\n', '  dirok "$sec" "$dir" || return 0\n  for e in "$dir"/* "$dir"/.[!.]* "$dir"/..?*; do\n',
     'Ц-С1б: скрытые имена идут последними и обрезаются первыми', 'C_NotReadNoneCut.test_more_entries_than_the_cap'),
    (OP, 'names home OP_HOME "$H" 2000 n\n', 'names home OP_HOME "$H" 120 n\n', 'Ц-С1б: домашняя папка снова режется на 120 записях',
     'C_NotReadNoneCut.test_more_entries_than_the_cap'),
    (OP, "  if [ \"$rc\" -eq 124 ] || [ \"$rc\" -eq 137 ]; then S='?'; D=timeout\n", "  if [ \"$rc\" -eq 124 ] || [ \"$rc\" -eq 137 ]; then S=0; D=ok\n",
     'Ц-С1в: du не уложился = 0 МБ', 'C_NotReadNoneCut.test_slow_failed_and_partial_du'),
    (OP, 'elif [ -n "$d" ]; then echo "OP_DF $d"; st df ok\nelse st df no_answer; fi', 'else echo "OP_DF 0M 0M 0M"; st df ok; fi', 'df не ответил = «карта 0 МБ»',
     'C_NotReadNoneCut.test_slow_failed_and_partial_du'),
    (OP, '  if over; then S=-; D=skipped; SKIPPED=$((SKIPPED + 1)); return 0; fi\n', '', 'Ц-М5: общий предел времени перед du не проверяется',
     'C_NotReadNoneCut.test_total_deadline'),
    # --- Ц-М4: имена ---
    (OP, 'q() { Q=${1//[[:cntrl:]]/?}; }', 'q() { Q=$1; }', 'Ц-М4: имена печатаются без очистки (перевод строки подделывает OP_DONE)',
     'D_Names.test_pi_side_names_are_one_clean_line_each'),
    (OP, "  LC_ALL=C tr '\\001-\\011\\013-\\037\\177' '[?*]' | awk -v sec", "  awk -v sec", 'Ц-М4: строки nmcli и passwd печатаются без очистки',
     'D_Names.test_pi_side_names_are_one_clean_line_each'),
    (RO, "(0x7f, 0x9f), ", "(0x7f, 0x7f), ", 'Ц-М4: Мак не убирает знаки C1', 'D_Names.test_mac_side_cleans_c1_and_bidi'),
    (RO, "    top = ', '.join(clean(n, NAME_LEN) + ' '", "    top = ', '.join(n + ' '", 'Ц-М4: имена папок идут в окно без очистки и обрезки',
     'D_Names.test_folder_names_in_the_window_are_cleaned_and_cut'),
    # --- сторона Мака ---
    (RO, "        return 'не прочитано (' + WHY.get(st, clean(st, 40)) + ')', False\n", "        return '0', True\n", 'Ц-С1: Мак пишет 0 вместо «не прочитано»',
     'E_Mac.test_none_not_read_and_cut_are_different_words'),
    (RO, "    if shown < total:\n", "    if False:\n", 'Ц-С1: Мак не говорит «обрезано»', 'E_Mac.test_none_not_read_and_cut_are_different_words'),
    (RO, "    if not st and not cn:\n        return 'не прочитано (нет строк раздела)', False\n", "    if not st and not cn:\n        return str(p['tag'].get(tag, 0)), True\n",
     'Ц-С1: раздела нет в выводе - Мак считает строки и пишет число', 'E_Mac.test_none_not_read_and_cut_are_different_words'),
    (RO, "    if not ls or ls[-1] != 'OP_DONE' or ls.count('OP_DONE') != 1:\n", "    if not any(l.startswith('OP_DONE') for l in ls):\n",
     'Ц-М4: годится OP_DONE где угодно', 'E_Mac.test_odd_input_is_never_taken_for_a_read_inventory'),
    (RO, "r'OP_DF\\s+(\\d+)M\\s+(\\d+)M\\s+(\\d+)M\\s*'", "r'OP_DF (\\d+)M (\\d+)M (\\d+)M'", 'Ц-М1: OP_DF разбирается только с одним пробелом', 'E_Mac.test_df_with_any_spaces'),
    (RO, "    if not test_ok and any(l.startswith('OP_TEST_ROOT') for l in ls):\n", "    if False:\n", 'опись подставного корня принимается за настоящую', 'E_Mac.test_reasons'),
    (RO, "    if rc != 0:\n        return 'код ssh ' + str(rc)\n", "    if False:\n        return 'код ssh ' + str(rc)\n", 'код ssh не смотрится', 'E_Mac.test_reasons'),
    (RO, "            log.say('  stderr: ' + clean(l))\n", "            pass\n", 'Ц-М7: при отказе хвост stderr не показывается', 'E_Mac.test_failure_shows_ssh_code_and_stderr_tail'),
    (RO, "        log.say('Код ssh: ' + ", "        log.add('Код ssh: ' + ", 'Ц-М7: при отказе код ssh не показывается', 'E_Mac.test_failure_shows_ssh_code_and_stderr_tail'),
    (RO, "            if types.get(name) == 'd':\n                unknown.append(name)\n            else:\n                unknown_other += 1\n        elif types.get(name) == 'd':\n",
     "            if types.get(name) == 'd':\n                unknown.append(name)\n            else:\n                unknown_other += 1\n        elif True:\n",
     'Ц-М3: в окно попадают имена файлов', 'B_FakeRoot.test_mac_side_on_this_output'),
    (RO, "    if not ok:\n        bb.stop('файл pi/opis.sh не совпал с '", "    if False:\n        bb.stop('файл pi/opis.sh не совпал с '", 'pi/opis.sh не сверяется с SHA256SUMS.txt',
     'A_Build.test_refusal_when_script_differs_from_sums'),
    # --- окно ---
    (W96, 'Дрон на столе, не взведён, не в полёте (опись нагружает карту). ', '', 'Ц-М5: окно 96 не говорит «не в полёте»', 'F_Window.test_window_96'),
    (W96, 'Скрипт печатает ИМЕНА файлов и папок, имена сетей Wi-Fi, размеры, число строк, версию и hostname; содержимое файлов (ключи, пароли) не печатает. ',
     'Только имена и размеры: содержимое файлов (ключи, пароли) не читается. ', 'Ц-М3: окно 96 обещает меньше, чем печатается', 'F_Window.test_window_96'),
]
IGNORE = shutil.ignore_patterns('out', '__pycache__', 'known_hosts_e6b1', 'flight_*', 'gcs_screens', '_aside*')
INFRA = ('нет проекта рядом', 'ModuleNotFoundError', 'SyntaxError', 'IndentationError', 'ImportError', 'NameError', 'TimeoutExpired')


def run_tests(root, name=None):
    argv = ['/usr/bin/python3', '-I', '-B', '-W', 'ignore', os.path.join(root, 'tests', 'test_opis.py')] + ([name] if name else [])
    r = subprocess.run(argv, capture_output=True, text=True, cwd=root, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


def resum(root):
    """после порчи скрипта Pi - заново список сумм шага В КОПИИ (чтобы порчу ловил названный тест, а не сверка сумм)"""
    step = os.path.join(root, 'diag_opis')
    with open(os.path.join(step, 'pi', 'opis.sh'), 'rb') as f:
        h = hashlib.sha256(f.read()).hexdigest()
    with open(os.path.join(step, 'SHA256SUMS.txt'), 'w', encoding='utf-8', newline='') as f:
        f.write(h + ' *pi/opis.sh\n')


def main():
    base = tempfile.mkdtemp(prefix='opis_porcha_')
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
        if rel == OP:
            resum(root)
            if subprocess.run(['/bin/bash', '-n', p], capture_output=True).returncode != 0:
                print('НЕ ПРИМЕНИЛАСЬ %02d %s (после порчи скрипт не разбирается bash)' % (i, what))
                continue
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
