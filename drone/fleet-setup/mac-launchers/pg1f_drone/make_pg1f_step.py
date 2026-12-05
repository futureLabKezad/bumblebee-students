# -*- coding: utf-8 -*-
"""make_pg1f_step.py (Claude, 04.12.2026) - СБОРЩИК шага pg1f_drone пускачей Мака (drone.py pg1e -> pg1f на bumblebee-e6b1).
К дрону не подключается, ничего не запускает: только читает файлы проверенного шага pg1_drone и пишет новые файлы.

Зачем так: шаг pg1_drone (91-94) проверен независимо и 04.12 отработал на дроне. Новый шаг - ТОТ ЖЕ код, отличия - только
список замен ниже. Каждая замена проверяет, что старый текст встречается ровно столько раз, сколько записано; исходники
сверяются по sha256; готовые файлы не перезаписываются. Тест tests/test_pg1f_step.py пересобирает шаг во временную папку и
сверяет с лежащими здесь файлами байт в байт.

Запуск (один раз, уже сделан):  /usr/bin/python3 -I make_pg1f_step.py
Для тестов:                      /usr/bin/python3 -I make_pg1f_step.py --out ПАПКА [--pkg-drone ФАЙЛ]
Коды: 0 собрано; 4 отказ (ничего не записано).

Что собирает: run_pg1f.py; pi/pg1f_check.sh, pi/pg1f_install.sh, pi/pg1f_rollback.sh, pi/pg1f_node.sh; files/drone.py
(копия drone_pkg_pg1f_e6b1_20261204/files/drone.py, sha сверяется); SHA256SUMS.txt (4 скрипта Pi); окна 91f-94f.
Руками написаны и сборщиком не трогаются: gates/README.md, ИТОГ.md."""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
SRC = os.path.join(KIT, 'pg1_drone')
PKG_DRONE = os.path.join(os.path.dirname(KIT), 'drone_pkg_pg1f_e6b1_20261204', 'files', 'drone.py')

PG1E = 'dab1b608c81607f295b8363cb85b35b80e13aa1251bfe55bec2d00fd85a445b9'      # стоит на e6b1 с 04.12 10:21
PG1F = 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd'      # третья редакция 04.12 12:36
FH = '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738'        # drone.py floor_hold без сторожа (только подпись)
NOTIFY = '38f2799d90a3bdbd56733854cedbf76bb7871b7ad76c766775ca63d5fbf0b2bb'    # scripts/notify_manager.py в проекте (С1)
WIFI = 'eecf9ad43839745b7aa411057b11f799522dcff24b819a89c6516deb34af330a'      # scripts/wifi_manager.py в проекте (С1)

# ---------------------------------------------------------------------------------------------------------------------
# run_pg1.py -> run_pg1f.py
# ---------------------------------------------------------------------------------------------------------------------
MAVSUB_FN = r'''def mavsub_note(raw, log):
    """К СВЕДЕНИЮ (С2 проверки pg1f 04.12): кто слушает поток полётника /uas1/mavlink_source - строка PF_MAVSUB скрипта Pi.
    Только печатает: в список «не так» и в код итога НЕ входит. Ответ True, если среди подписчиков есть узел flight."""
    m = re.search(r'(?m)^PF_MAVSUB (.*)$', raw)
    body = re.sub(r'[^\x20-\x7e]', '?', m.group(1).strip()) if m else ''
    mm = re.fullmatch(r'count=([0-9]{1,6}) nodes=([A-Za-z0-9_./,?-]{0,300})', body) if m else None
    if not mm:
        why = ('нет строки PF_MAVSUB' if not m else 'ros2 topic info ничего не ответил' if body == 'none'
               else 'ответ ros2 topic info не разобран' if body == 'unparsed' else body[:80])
        log.say('  К СВЕДЕНИЮ (не отказ): подписчики /uas1/mavlink_source не прочитаны (' + why + ')')
        return False
    names = [n for n in mm.group(2).split(',') if n]
    log.say('  К СВЕДЕНИЮ: поток полётника /uas1/mavlink_source слушают ' + mm.group(1) + ': ' + (', '.join(names) if names else 'имён нет')
            + ('' if int(mm.group(1)) == len(names) else ' (имён прочитано ' + str(len(names)) + ' - смотреть вывод Pi)'))
    if 'flight' in names:
        log.say('  К СВЕДЕНИЮ (важно): узел flight слушает поток полётника — если программа полёта сейчас не запущена, службы работают на старом drone.py: была ли перезагрузка?')
        return True
    return False


'''

RUN = [
    # --- шапка ---
    (r'''# run_pg1.py (Claude, 30.11.2026) - перенос run_pg1.ps1 (drone_pkg_e6b1_vse_20261130\pg1_drone, сторож «пилот» pg1e) на Мак. Те же таблица, разрешение,
# сборка скрипта Pi и вердикты. Только третий дрон bumblebee-e6b1. Claude сам запускает только 91 и 94 (ТОЛЬКО ЧТЕНИЕ).
''',
     r'''# run_pg1f.py (Claude, 04.12.2026) - шаг pg1f_drone пускачей Мака: drone.py pg1e -> pg1f (сторож «пилот» остаётся; службы notify-manager и wifi-manager
# больше не разбирают поток полётника). СОБРАН из pg1_drone/run_pg1.py сборщиком make_pg1f_step.py (все отличия - список замен в нём): руками не править.
# Те же сборка скрипта Pi, разрешение и вердикты. Только третий дрон bumblebee-e6b1. Claude сам запускает только 91f и 94f (ТОЛЬКО ЧТЕНИЕ).
''', 1),
    ('# check   (91): что стоит сейчас - drone.py (61e9bd87 floor_hold / dab1b608 сторож), 5 мест floor_hold, оверлей, службы, стек, резервы. Ничего не меняет.\n',
     '# check   (91f): что стоит сейчас - drone.py (dab1b608 pg1e / cead4e98 pg1f), 5 мест floor_hold, 2 файла служб (notify_manager.py, wifi_manager.py - С1), оверлей, службы, стек, резервы. Ничего не меняет.\n', 1),
    ('# install (92): ОДНА замена drone.py 61e9bd87 -> dab1b608 (pg1e). Нужен gates/PG1_E6B1_APPROVED.txt (пишет чат 1) и журнал 81 HB4 в ../hb4/out.\n',
     '# install (92f): ОДНА замена drone.py dab1b608 (pg1e) -> cead4e98 (pg1f). Нужен gates/PG1F_E6B1_APPROVED.txt (пишет чат 1) и журнал 81 HB4 в ../hb4/out. После - ПЕРЕЗАГРУЗКА дрона (С2).\n', 1),
    ('# rollback(93): drone.py -> 61e9bd87 из резерва pg1_guard_<метка>; текущий - в ~/bb_backup/pg1_guard_rollback_<метка>. Ничего не удаляет.\n',
     '# rollback(93f): drone.py -> dab1b608 (pg1e) из резерва pg1f_guard_<метка>; текущий - в ~/bb_backup/pg1f_guard_rollback_<метка>. Ничего не удаляет. После - ПЕРЕЗАГРУЗКА дрона.\n', 1),
    ('# node    (94): ТОЛЬКО ЧТЕНИЕ после установки и запуска службы: узел floor_frame, статус, TF, камера, sha файлов (drone.py = pg1e).\n',
     '# node    (94f): ТОЛЬКО ЧТЕНИЕ после установки и перезагрузки: узел floor_frame, статус, TF, камера, sha файлов (drone.py = pg1f); к сведению - кто слушает /uas1/mavlink_source.\n', 1),
    # --- таблица: было pg1e, станет pg1f; суммы двух файлов служб (С1) ---
    ('# ---- таблица (как в run_pg1.ps1; копия для людей - gates/README.md) ----\n',
     '# ---- таблица (суммы - только здесь; копия для людей - gates/README.md) ----\n', 1),
    ("    'drone_old': '" + FH + "', 'drone_new': '" + PG1E + "',\n",
     "    'drone_old': '" + PG1E + "', 'drone_new': '" + PG1F + "',      # pg1e -> pg1f\n"
     "    'drone_fh': '" + FH + "',      # только подпись: drone.py floor_hold без сторожа (стоял до 04.12)\n", 1),
    ("'cmake_fh': 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554',\n}\n",
     "'cmake_fh': 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554',\n"
     "    # С1 (проверка pg1f 04.12): файлы двух служб, которые правило pg1f называет по полному пути; на дроне должны быть ровно эти\n"
     "    'notify_mgr': '" + NOTIFY + "', 'wifi_mgr': '" + WIFI + "',\n}\n", 1),
    ("       ['cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', SHA['cmake_fh']]]\n",
     "       ['cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', SHA['cmake_fh']]]\n"
     "CTX_FH = list(CTX)      # 5 мест floor_hold - как в pg1_drone\n"
     "CTX_SVC = [['nm', 'ros2_ws/src/bumblebee/scripts/notify_manager.py', SHA['notify_mgr']],      # С1: 2 файла служб\n"
     "           ['wm', 'ros2_ws/src/bumblebee/scripts/wifi_manager.py', SHA['wifi_mgr']]]\n"
     "CTX = CTX_FH + CTX_SVC      # 7 мест: все должны быть ровно такими ДО установки\n", 1),
    ("'pi/pg1_", "'pi/pg1f_", 4),
    ("NAMES = {SHA['drone_old']: 'drone.py floor_hold, без сторожа (61e9bd87)', SHA['drone_new']: 'drone.py со сторожем pg1e', SHA['drone_r2j']",
     "NAMES = {SHA['drone_old']: 'drone.py pg1e (dab1b608)', SHA['drone_new']: 'drone.py pg1f (cead4e98)', SHA['drone_fh']: 'drone.py floor_hold, без сторожа (61e9bd87)',\n"
     "         SHA['drone_r2j']", 1),
    ("         SHA['cmake_fh']: 'после floor_hold (CMakeLists)'}\n",
     "         SHA['cmake_fh']: 'после floor_hold (CMakeLists)', SHA['notify_mgr']: 'notify_manager.py как в проекте', SHA['wifi_mgr']: 'wifi_manager.py как в проекте'}\n", 1),
    # --- разрешение: свой файл, ШАГ=92f ---
    ('PG1_E6B1_APPROVED', 'PG1F_E6B1_APPROVED', 3),
    ("Его пишет чат 1 только после «да» владельца на общую установку на ' + ctx.name",
     "Его пишет чат 1 только после «да» владельца на установку pg1f на ' + ctx.name", 1),
    ("    if g.get('ШАГ') != '92':\n        why.append('ШАГ не 92')\n",
     "    if g.get('ШАГ') != '92f':\n        why.append('ШАГ не 92f')\n", 1),
    # --- сверка 91f: + файлы служб ---
    ("def ctx_ok(m):\n    return all(m.get(c[0]) == c[2] for c in CTX)\n",
     "def ctx_ok(m, rows):\n    return all(m.get(c[0]) == c[2] for c in rows)\n", 1),
    ("    fh = ctx_ok(fsha)\n",
     "    fh = ctx_ok(fsha, CTX_FH)\n    files_svc = ctx_ok(fsha, CTX_SVC)      # С1: файлы двух служб на дроне - как в проекте (имя svc ниже занято состоянием службы)\n", 1),
    ("+ ('стоит целиком' if fh else 'НЕ целиком') + ', пакет bumblebee '\n",
     "+ ('стоит целиком' if fh else 'НЕ целиком') + ', файлы служб notify_manager.py и wifi_manager.py '\n"
     "         + ('как в проекте' if files_svc else 'НЕ как в проекте') + ', пакет bumblebee '\n", 1),
    ("    if fh and pp_ok and fsha.get('dr') == SHA['drone_old']:\n"
     "        log.say('Можно ставить сторож (92) - после «да» владельца, 81 HB4 и разрешения чата 1; службу перед этим останавливает владелец.')\n"
     "    elif fh and fsha.get('dr') == SHA['drone_new']:\n"
     "        log.say('Сторож уже стоит. Вернуть drone.py floor_hold - 93.')\n"
     "    else:\n"
     "        log.say('Состояние не то (drone.py не 61e9bd87/pg1e, floor_hold не целиком или оверлей не тот): ставить нельзя. Скажите Claude.')\n",
     "    if not files_svc:\n"
     "        for c in CTX_SVC:\n"
     "            if fsha.get(c[0]) != c[2]:\n"
     "                log.say('  НЕ ТАК: файл службы ' + c[1] + ' на дроне: ' + fsha.get(c[0], 'не прочитан') + ', в проекте ' + c[2])\n"
     "        log.say('Файл службы на дроне другой, чем в проекте: ставить нельзя, разбор у Claude. Скажите Claude.')\n"
     "    elif fh and pp_ok and fsha.get('dr') == SHA['drone_old']:\n"
     "        log.say('Можно ставить pg1f (92f) - после «да» владельца и разрешения чата 1; службу перед этим останавливает владелец. После установки - перезагрузка дрона.')\n"
     "    elif fh and fsha.get('dr') == SHA['drone_new']:\n"
     "        log.say('pg1f уже стоит. Вернуть drone.py pg1e - 93f.')\n"
     "    else:\n"
     "        log.say('Состояние не то (drone.py не pg1e/pg1f, floor_hold не целиком или оверлей не тот): ставить нельзя. Скажите Claude.')\n", 1),
    # --- узел 94f: drone.py = pg1f; + К СВЕДЕНИЮ о подписчиках потока полётника ---
    ("def verdict_node(raw, rc, log):\n", MAVSUB_FN + "def verdict_node(raw, rc, log):\n", 1),
    ("        bad.append('drone.py не pg1e (сторож)')\n",
     "        bad.append('drone.py не pg1f (на дроне: ' + name_of(sh.get('dr', '')) + ')')\n", 1),
    ("    if not bad:\n        log.add('# VERDICT READ OK')\n",
     "    mavsub_note(raw, log)      # К СВЕДЕНИЮ: в список bad и в код итога не входит\n"
     "    if not bad:\n        log.add('# VERDICT READ OK')\n", 1),
    ("floor, rate_hz 8-12, файлы «после», пакет из оверлея", "floor, rate_hz 8-12, drone.py pg1f, файлы «после», пакет из оверлея", 1),
    ("Если установка свежая - откат 93, решает чат 1.", "Если установка свежая - откат 93f, решает чат 1.", 1),
    # --- установка / откат: тексты и ПЕРЕЗАГРУЗКА (С2) ---
    ("            bb.banner('Готово: сторож стоит на ' + host_name + ': drone.py 61e9bd87 -> dab1b608 (pg1e), sha256 сверен; 5 мест floor_hold не тронуты и сверены.')\n"
     "            log.say('Дальше (владелец, по ПОРЯДОК_ВСЁ): перезагрузить дрон целиком (не взведён, винты сняты). Потом главный чат: 91, 94, 83, 90 (старые 73 и 09 r17f сторожа не знают). Скажите Claude.')\n",
     "            bb.banner('Готово: pg1f стоит на ' + host_name + ': drone.py dab1b608 (pg1e) -> cead4e98 (pg1f), sha256 сверен; 5 мест floor_hold и 2 файла служб не тронуты и сверены.')\n"
     "            log.say('ВАЖНО: исправление заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона - работающие службы держат в памяти прежний drone.py. Без перезагрузки замер покажет «ничего не изменилось».')\n"
     "            log.say('Дальше (владелец): перезагрузить дрон целиком (не взведён, винты сняты). Потом главный чат сам: 99 «ПРОВЕРКА ДРОНА», 95 и 94f. Скажите Claude.')\n", 1),
    ("            bb.banner('Готово: drone.py floor_hold (61e9bd87) возвращён на ' + host_name + ', sha256 сверен; drone.py сторожа сохранён в резерве отката.')\n"
     "            log.say('Дальше (владелец): запустить службу или перезагрузить дрон. Потом 91 (только чтение): ожидается drone.py floor_hold 61e9bd87. Скажите Claude.')\n",
     "            bb.banner('Готово: drone.py pg1e (dab1b608) возвращён на ' + host_name + ', sha256 сверен; drone.py pg1f сохранён в резерве отката.')\n"
     "            log.say('ВАЖНО: откат заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона - работающие службы держат в памяти прежний drone.py.')\n"
     "            log.say('Дальше (владелец): перезагрузить дрон целиком (не взведён, винты сняты). Потом 91f (только чтение): ожидается drone.py pg1e dab1b608. Скажите Claude.')\n", 1),
    ("('сторож (pg1e)' if mode == 'install' else 'drone.py floor_hold 61e9bd87')", "('drone.py pg1f' if mode == 'install' else 'drone.py pg1e dab1b608')", 1),
    ("    log.say('Вернуть drone.py floor_hold можно 93_otkat_pg1_e6b1.command (он сам сверяет файл). Журнал: ' + log.path)\n",
     "    log.say('Вернуть drone.py pg1e можно 93f_otkat_pg1f_e6b1.command (он сам сверяет файл). Журнал: ' + log.path)\n", 1),
    # --- main: слова подтверждения, имена файлов, список сумм шага ---
    ("    if mode == 'install' and safety.upper() != 'SERVICE-PG1':\n"
     "        bb.stop('нет подтверждений (служба остановлена, ставить сторож). Запускайте только через 92_ustanovka_pg1_e6b1.command.', 4)\n",
     "    if mode == 'install' and safety.upper() != 'SERVICE-PG1F':\n"
     "        bb.stop('нет подтверждений (служба остановлена, ставить pg1f). Запускайте только через 92f_ustanovka_pg1f_e6b1.command.', 4)\n", 1),
    ("Запускайте только через 93_otkat_pg1_e6b1.command.", "Запускайте только через 93f_otkat_pg1f_e6b1.command.", 1),
    ("    name = 'pg1_' + mode + '_' + stamp\n", "    name = 'pg1f_' + mode + '_' + stamp\n", 1),
    ("' (пускачи Мака mac_puskachi_e6b1_20261130 = шаг pg1_drone общего пакета drone_pkg_e6b1_vse_20261130, третий дрон '\n",
     "' (пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone: drone.py pg1e -> pg1f, третий дрон '\n", 1),
    ("        log.say('Файл пакета drone.py (pg1e) совпал по sha256.')\n", "        log.say('Файл пакета drone.py (pg1f) совпал по sha256.')\n", 1),
    ("    # С1 (проверка 30.11): скрипты Pi шага - по списку сумм ПК (там пути с ./); на ПК этой сверки не было, на Маке она строже\n",
     "    # С1 (проверка 30.11): скрипты Pi шага - по списку сумм шага SHA256SUMS.txt (пути с ./, как в SHA256SUMS_ПК.txt шага pg1_drone)\n", 1),
    ("        ok, g = bb.sums_ok(HERE, './' + rel)\n", "        ok, g = bb.sums_ok(HERE, './' + rel, 'SHA256SUMS.txt')\n", 1),
    ("' не совпал с SHA256SUMS_ПК.txt (sha256 '", "' не совпал с SHA256SUMS.txt (sha256 '", 1),
    ("    log.say('Скрипты Pi шага (pi/pg1_*.sh) совпали с SHA256SUMS_ПК.txt.')\n", "    log.say('Скрипты Pi шага (pi/pg1f_*.sh) совпали с SHA256SUMS.txt.')\n", 1),
    ("'install': 'Ставлю сторож (drone.py pg1e)',", "'install': 'Ставлю drone.py pg1f',", 1),
    ("'rollback': 'Возвращаю drone.py floor_hold (61e9bd87)',", "'rollback': 'Возвращаю drone.py pg1e (dab1b608)',", 1),
]
RUN_POST = [('61e9bd87', 2), ("'SERVICE-PG1'", 0), ('PG1_E6B1_APPROVED', 0), ('SHA256SUMS_ПК.txt', 1), ("'pi/pg1_", 0), ("'pg1_'", 0), ('_pg1_e6b1', 0),
            ('pg1_guard', 0), ('сторож (92)', 0), (PG1E, 1), (PG1F, 1), (NOTIFY, 1), (WIFI, 1), ('mavsub_note(', 2)]

# ---------------------------------------------------------------------------------------------------------------------
# pi/pg1_check.sh -> pi/pg1f_check.sh
# ---------------------------------------------------------------------------------------------------------------------
CHECK = [
    ('# ТОЛЬКО ЧТЕНИЕ (Claude, 30.11.2026, общий пакет drone_pkg_e6b1_vse_20261130, шаг pg1_drone; = floor_check.sh пакета floor_hold v2 27.11, другие метки).\n',
     '# ТОЛЬКО ЧТЕНИЕ (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone; собран из pg1_drone/pi/pg1_check.sh сборщиком make_pg1f_step.py: + 2 файла служб, + резервы pg1f_guard_*).\n', 1),
    ('# Сверка третьего дрона bumblebee-e6b1: drone.py и 5 мест floor_hold, детектор и камера (для справки), службы, стек, оверлей, пакет bumblebee, резервы floor_hold_* и pg1_guard_*, bb_mission.\n',
     '# Сверка третьего дрона bumblebee-e6b1 перед pg1f: drone.py (pg1e или pg1f), 5 мест floor_hold, файлы служб notify_manager.py и wifi_manager.py (С1 проверки pg1f), детектор и камера (для справки), службы, стек, оверлей, пакет bumblebee, резервы floor_hold_*, pg1_guard_* и pg1f_guard_*, bb_mission.\n', 1),
    ('cm ros2_ws/src/bumblebee/CMakeLists.txt\nad bench_ws/',
     'cm ros2_ws/src/bumblebee/CMakeLists.txt\nnm ros2_ws/src/bumblebee/scripts/notify_manager.py\nwm ros2_ws/src/bumblebee/scripts/wifi_manager.py\nad bench_ws/', 1),
    ('for d in "$H"/bb_backup/floor_hold_* "$H"/bb_backup/pg1_guard_*; do',
     'for d in "$H"/bb_backup/floor_hold_* "$H"/bb_backup/pg1_guard_* "$H"/bb_backup/pg1f_guard_*; do', 1),
]
CHECK_POST = [('61e9bd87', 0), ('.cmd', 0), ('scripts/notify_manager.py\n', 1), ('scripts/wifi_manager.py\n', 1), ('BB_PG1_CHECK_DONE', 2)]

# ---------------------------------------------------------------------------------------------------------------------
# pi/pg1_install.sh -> pi/pg1f_install.sh
# ---------------------------------------------------------------------------------------------------------------------
INSTALL = [
    ('# МЕНЯЕТ ДРОН (Claude, 30.11.2026, общий пакет drone_pkg_e6b1_vse_20261130, шаг pg1_drone; из floor_install.sh пакета floor_hold v2 27.11).\n',
     '# МЕНЯЕТ ДРОН (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone; собран из pg1_drone/pi/pg1_install.sh сборщиком make_pg1f_step.py: pg1e -> pg1f, CTX 7 мест, резерв pg1f_guard).\n', 1),
    ('# Третий дрон bumblebee-e6b1 (имя подставляет ПК из target.conf): ОДНА замена ~/ros2_ws/src/bumblebee/examples/drone.py 61e9bd87 (floor_hold) -> dab1b608 (pg1e, сторож «пилот»).\n',
     '# Третий дрон bumblebee-e6b1 (имя подставляет Мак из target.conf): ОДНА замена ~/ros2_ws/src/bumblebee/examples/drone.py dab1b608 (pg1e) -> cead4e98 (pg1f: сторож «пилот» остаётся, службы не разбирают поток полётника).\n', 1),
    ('# Только если служба bumblebee остановлена, стек не работает, оверлей r2j в start_bumblebee.sh и все 5 остальных мест floor_hold ровно «после» (CTX).\n',
     '# Только если служба bumblebee остановлена, стек не работает, оверлей r2j в start_bumblebee.sh, все 5 остальных мест floor_hold ровно «после» и 2 файла служб (notify_manager.py, wifi_manager.py) как в проекте (CTX, 7 мест).\n', 1),
    ('# Резерв: ~/bb_backup/pg1_guard_<метка> (свой; резерв floor_hold не трогает).',
     '# Резерв: ~/bb_backup/pg1f_guard_<метка> (свой; резервы floor_hold и pg1_guard не трогает). После установки нужна перезагрузка дрона: службы держат прежний drone.py в памяти (С2).', 1),
    ('BK="$H/bb_backup/pg1_guard_$STAMP"\n', 'BK="$H/bb_backup/pg1f_guard_$STAMP"\n', 1),
    ('# ---- floor_hold должен стоять целиком (5 мест «после» floor_hold v2, 27.11): этот шаг меняет только drone.py ----\n',
     '# ---- floor_hold должен стоять целиком (5 мест «после» floor_hold v2, 27.11), файлы двух служб - как в проекте (С1; ключи nm и wm): этот шаг меняет только drone.py ----\n', 1),
    ('nctx=0; nc=0\n', 'nctx=0; nc=0; nsvc=0; ns=0\n', 1),
    ('  nc=$((nc+1)); f="$H/$rel"\n'
     '  if [ -f "$f" ] && [ ! -L "$f" ] && [ "$(sha256sum "$f" | cut -c1-64)" = "$want" ]; then echo "PF_CTX $key $rel OK"; else echo "PF_CTX $key $rel BAD"; nctx=$((nctx+1)); fi\n',
     '  nc=$((nc+1)); f="$H/$rel"\n'
     '  case "$key" in nm|wm) ns=$((ns+1));; esac\n'
     '  if [ -f "$f" ] && [ ! -L "$f" ] && [ "$(sha256sum "$f" | cut -c1-64)" = "$want" ]; then echo "PF_CTX $key $rel OK"; else echo "PF_CTX $key $rel BAD"; case "$key" in nm|wm) nsvc=$((nsvc+1));; *) nctx=$((nctx+1));; esac; fi\n', 1),
    ('[ "$nc" -eq 5 ] || stop "в CTX не 5 мест floor_hold ($nc). Ничего не сделано."\n',
     '[ "$nc" -eq 7 ] && [ "$ns" -eq 2 ] || stop "в CTX не 7 мест (5 мест floor_hold и 2 файла служб): всего $nc, файлов служб $ns. Ничего не сделано."\n', 1),
    ('строки PF_CTX выше). Сторож ставится только поверх floor_hold v2. Ничего не сделано. Скажите Claude."\n',
     'строки PF_CTX выше). pg1f ставится только поверх floor_hold v2. Ничего не сделано. Скажите Claude."\n'
     '[ "$nsvc" -eq 0 ] || stop "файл службы на дроне другой: разбор у Claude ($nsvc из 2 файлов notify_manager.py / wifi_manager.py не как в проекте; строки PF_CTX выше). Ничего не сделано. Скажите Claude."\n', 1),
    ('echo "BB_PG1_ALREADY сторож (pg1e) уже стоит, ничего не сделано"', 'echo "BB_PG1_ALREADY drone.py pg1f уже стоит, ничего не сделано"', 1),
    ('stop "drone.py на дроне не 61e9bd87 (floor_hold) и не pg1e (строка PF_FILE выше): этот шаг ставит сторож только поверх drone.py floor_hold 61e9bd87. Ничего не сделано. Скажите Claude."',
     'stop "drone.py на дроне не dab1b608 (pg1e) и не pg1f (строка PF_FILE выше): этот шаг ставит pg1f только поверх drone.py pg1e dab1b608. Ничего не сделано. Скажите Claude."', 1),
    ("printf '# pg1_guard (сторож «пилот», drone.py) резерв %s, дрон %s:", "printf '# pg1f_guard (drone.py pg1e -> pg1f) резерв %s, дрон %s:", 1),
    ('вернуть всё: 93_otkat_pg1_e6b1.cmd."', 'вернуть всё: 93f_otkat_pg1f_e6b1.command."', 1),
]
INSTALL_POST = [('61e9bd87', 0), ('.cmd', 0), ('-eq 5 ]', 0), ('bb_backup/pg1_guard_', 0), ('BB_PG1_INSTALL_DONE', 2), ('nm|wm', 2), ('#@@CTX@@\n', 1),
                ('#@@TABLE@@\n', 1), ('#@@FILES@@\n', 1), ('#@@STAMP@@\n', 1)]

# ---------------------------------------------------------------------------------------------------------------------
# pi/pg1_rollback.sh -> pi/pg1f_rollback.sh
# ---------------------------------------------------------------------------------------------------------------------
ROLLBACK = [
    ('# МЕНЯЕТ ДРОН (Claude, 30.11.2026, общий пакет drone_pkg_e6b1_vse_20261130, шаг pg1_drone; из floor_rollback.sh пакета floor_hold v2 27.11).\n',
     '# МЕНЯЕТ ДРОН (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone; собран из pg1_drone/pi/pg1_rollback.sh сборщиком make_pg1f_step.py: pg1f -> pg1e, резерв pg1f_guard).\n', 1),
    ('# Откат сторожа на третьем дроне bumblebee-e6b1: drone.py dab1b608 (pg1e) -> 61e9bd87 (floor_hold) из самого нового целого резерва ~/bb_backup/pg1_guard_<метка>.\n',
     '# Откат pg1f на третьем дроне bumblebee-e6b1: drone.py cead4e98 (pg1f) -> dab1b608 (pg1e) из самого нового целого резерва ~/bb_backup/pg1f_guard_<метка>.\n', 1),
    ('# Остальные места floor_hold не трогает. Текущий drone.py сначала копируется в ~/bb_backup/pg1_guard_rollback_<метка>/cur (ничего не удаляется).\n',
     '# Остальные места floor_hold и файлы служб не трогает. Текущий drone.py сначала копируется в ~/bb_backup/pg1f_guard_rollback_<метка>/cur (ничего не удаляется). После отката нужна перезагрузка дрона.\n', 1),
    ('RB="$H/bb_backup/pg1_guard_rollback_$STAMP"\n', 'RB="$H/bb_backup/pg1f_guard_rollback_$STAMP"\n', 1),
    ('Остановите стек и запустите 93 снова.', 'Остановите стек и запустите 93f снова.', 1),
    ('echo "BB_PG1_ALREADY_OLD drone.py уже 61e9bd87 (floor_hold без сторожа), ничего не сделано"', 'echo "BB_PG1_ALREADY_OLD drone.py уже dab1b608 (pg1e), ничего не сделано"', 1),
    ('"$H"/bb_backup/pg1_guard_[0-9]', '"$H"/bb_backup/pg1f_guard_[0-9]', 1),
    ('stop "нет папки резерва ~/bb_backup/pg1_guard_<метка> с целым drone.py 61e9bd87 (резерв floor_hold и других пакетов этот откат не берёт).',
     'stop "нет папки резерва ~/bb_backup/pg1f_guard_<метка> с целым drone.py dab1b608 (pg1e) (резервы pg1_guard, floor_hold и других пакетов этот откат не берёт).', 1),
    ('saved_pg1=$RB"', 'saved_pg1f=$RB"', 1),
]
ROLLBACK_POST = [('61e9bd87', 0), ('.cmd', 0), ('bb_backup/pg1_guard_', 0), ('bb_backup/pg1f_guard_', 5), ('BB_PG1_ROLLBACK_DONE', 2)]

# ---------------------------------------------------------------------------------------------------------------------
# pi/pg1_node.sh -> pi/pg1f_node.sh  (чтение «взведён»/«связь» 04.12 не трогается; + одна строка PF_MAVSUB)
# ---------------------------------------------------------------------------------------------------------------------
MAVSUB_SH = r'''# pg1f (С2 проверки 04.12): кто слушает поток полётника /uas1/mavlink_source. Только чтение, к сведению, на итог не влияет. Вид ответа ros2 (Jazzy):
# строки «Subscription count: N», «Node name: <имя>», «Endpoint type: SUBSCRIPTION» (настоящий вид - s0b/step24_t0_2573213354.log проекта).
# count - число из строки «Subscription count» самого ros2, nodes - имена узлов-подписчиков. Ответа нет - none; ответ без этой строки - unparsed.
mi=$(timeout 20 ros2 topic info -v /uas1/mavlink_source < /dev/null 2>/dev/null | tr -d '\r')
mc=""; ms=""; nn=""
while IFS= read -r l; do
  case "$l" in
    "Subscription count: "*) mc="${l#Subscription count: }";;
    "Node name: "*) nn="${l#Node name: }";;
    "Endpoint type: SUBSCRIPTION"*) ms="$ms,$nn"; nn="";;
  esac
done <<< "$mi"
case "$mc" in ''|*[!0-9]*|???????*) mc="";; esac
if [ -z "$mi" ]; then echo "PF_MAVSUB none"
elif [ -z "$mc" ]; then echo "PF_MAVSUB unparsed"
else echo "PF_MAVSUB count=$mc nodes=$(printf '%s' "${ms#,}" | LC_ALL=C tr -c 'A-Za-z0-9_./,-' '?' | cut -c1-300)"; fi
'''

NODE = [
    ('# ТОЛЬКО ЧТЕНИЕ (Claude, 30.11.2026, общий пакет drone_pkg_e6b1_vse_20261130, шаг pg1_drone; = floor_node.sh пакета floor_hold v2 27.11, другие метки).\n',
     '# ТОЛЬКО ЧТЕНИЕ (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone; собран из pg1_drone/pi/pg1_node.sh сборщиком make_pg1f_step.py: + строка PF_MAVSUB).\n', 1),
    ('sha файлов (drone.py должен быть pg1e), пакет bumblebee.\n',
     'sha файлов (drone.py должен быть pg1f), пакет bumblebee, подписчики /uas1/mavlink_source (к сведению).\n', 1),
    ('# stdout: PF_HOST, PF_ARMED, PF_SVC, PF_NODE, FF_STATUS,', '# stdout: PF_HOST, PF_ARMED, PF_SVC, PF_NODE, PF_MAVSUB, FF_STATUS,', 1),
    ('echo "PF_NODE $nodes"\n', 'echo "PF_NODE $nodes"\n' + MAVSUB_SH, 1),
]
NODE_POST = [('61e9bd87', 0), ('.cmd', 0), ('pg1e', 0), ("grep -m1 -xE 'true|false'", 2), ('echo "PF_RAW armed=', 1), ('BB_PG1_NODE_DONE', 2), ('PF_MAVSUB', 5)]

# ---------------------------------------------------------------------------------------------------------------------
# окна .command
# ---------------------------------------------------------------------------------------------------------------------
FILES_LINE = ('for f in run_pg1.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/pg1_check.sh pi/pg1_install.sh pi/pg1_rollback.sh pi/pg1_node.sh files/drone.py; do',
              'for f in run_pg1f.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/pg1f_check.sh pi/pg1f_install.sh pi/pg1f_rollback.sh pi/pg1f_node.sh files/drone.py SHA256SUMS.txt; do', 1)

W91 = [
    ('сверка шага «сторож»: drone.py (61e9bd87 floor_hold или dab1b608 сторож pg1e), 5 мест floor_hold, оверлей,',
     'сверка шага «pg1f»: drone.py (dab1b608 pg1e или cead4e98 pg1f), 5 мест floor_hold, sha256 файлов двух служб (notify_manager.py, wifi_manager.py), оверлей,', 1),
    ('# 91_sverka_pg1_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 91_sverka_pg1_e6b1.cmd общего пакета drone_pkg_e6b1_vse_20261130). Разрешение не нужно. Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 91_sverka_pg1_e6b1.command < /dev/null\n',
     '# 91f_sverka_pg1f_e6b1.command (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone; собран из pg1_drone/91 сборщиком make_pg1f_step.py). Только на Маке. Разрешение не нужно. Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 91f_sverka_pg1f_e6b1.command < /dev/null\n', 1),
    FILES_LINE,
    ('/usr/bin/python3 -I run_pg1.py check\n', '/usr/bin/python3 -I run_pg1f.py check\n', 1),
]
W92 = [
    ('ставит сторож «пилот» - ОДНА замена drone.py 61e9bd87 (floor_hold) на dab1b608 (pg1e), чтобы «Стоп» не командовал, когда управление у пилота. floor_hold не трогает. Резерв на дроне: ~/bb_backup/pg1_guard_метка. Откат: 93. Дрон на земле,',
     'ставит drone.py pg1f - ОДНА замена drone.py dab1b608 (pg1e) на cead4e98 (pg1f), чтобы службы notify-manager и wifi-manager не разбирали поток полётника и не грузили Pi; сторож «пилот» остаётся. floor_hold и файлы служб не трогает. Резерв на дроне: ~/bb_backup/pg1f_guard_метка. Откат: 93f. После установки нужна ПОЛНАЯ ПЕРЕЗАГРУЗКА дрона. Дрон на земле,', 1),
    ('# 92_ustanovka_pg1_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 92_ustanovka_pg1_e6b1.cmd). Нужен gates/PG1_E6B1_APPROVED.txt (пишет чат 1 после «да» владельца и 81 HB4). Claude сам не запускает.\n',
     '# 92f_ustanovka_pg1f_e6b1.command (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone; собран из pg1_drone/92 сборщиком make_pg1f_step.py). Нужен gates/PG1F_E6B1_APPROVED.txt (пишет чат 1 после «да» владельца). Claude сам не запускает.\n', 1),
    FILES_LINE,
    ('[[ -f gates/PG1_E6B1_APPROVED.txt ]] || die "нет разрешения gates/PG1_E6B1_APPROVED.txt: нет «да» владельца на общую установку на третий дрон. Ничего не сделано."\n',
     '[[ -f gates/PG1F_E6B1_APPROVED.txt ]] || die "нет разрешения gates/PG1F_E6B1_APPROVED.txt: нет «да» владельца на установку pg1f на третий дрон. Ничего не сделано."\n', 1),
    ('read -r "A2?2 из 2. Ставить сторож (drone.py pg1e) на третий дрон (около 20 секунд). Наберите PG1 и Enter: "\n[[ "${A2:u}" == "PG1" ]] || die',
     'read -r "A2?2 из 2. Ставить drone.py pg1f на третий дрон (около 20 секунд). Наберите PG1F и Enter: "\n[[ "${A2:u}" == "PG1F" ]] || die', 1),
    ('/usr/bin/python3 -I run_pg1.py install --safety SERVICE-PG1\n', '/usr/bin/python3 -I run_pg1f.py install --safety SERVICE-PG1F\n', 1),
    ('"Готово: сторож стоит. Дальше: перезагрузить дрон целиком, он не взведён и винты сняты, потом проверки главного чата. Скажите Claude."',
     '"Готово: pg1f стоит. ВАЖНО: исправление заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона (службы держат прежний drone.py в памяти). Перезагрузите дрон целиком, он не взведён и винты сняты; потом проверки главного чата (99, 95). Скажите Claude."', 1),
    ('"Ничего не сделано: сторож уже стоит. Скажите Claude."', '"Ничего не сделано: pg1f уже стоит. Скажите Claude."', 1),
    ('Службу не запускать. Откат: 93. Скажите Claude. Код $RC."', 'Службу не запускать. Откат: 93f. Скажите Claude. Код $RC."', 1),
]
W93 = [
    ('откат сторожа - возвращает drone.py floor_hold 61e9bd87 из резерва ~/bb_backup/pg1_guard_метка, drone.py сторожа копирует в ~/bb_backup/pg1_guard_rollback_метка (ничего не удаляет). floor_hold остаётся. Дрон на земле,',
     'откат pg1f (если с pg1f что-то не так) - возвращает drone.py pg1e dab1b608 из резерва ~/bb_backup/pg1f_guard_метка, drone.py pg1f копирует в ~/bb_backup/pg1f_guard_rollback_метка (ничего не удаляет). Сторож «пилот» и floor_hold остаются. Вернуть pg1f снова: 92f. После отката нужна ПОЛНАЯ ПЕРЕЗАГРУЗКА дрона. Дрон на земле,', 1),
    ('# 93_otkat_pg1_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 93_otkat_pg1_e6b1.cmd). Разрешение не нужно (откат).',
     '# 93f_otkat_pg1f_e6b1.command (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone; собран из pg1_drone/93 сборщиком make_pg1f_step.py). Разрешение не нужно (откат).', 1),
    FILES_LINE,
    ('Откатить сторож (вернуть drone.py floor_hold) на третьем дроне', 'Откатить pg1f (вернуть drone.py pg1e) на третьем дроне', 1),
    ('/usr/bin/python3 -I run_pg1.py rollback --safety SERVICE-OTKAT\n', '/usr/bin/python3 -I run_pg1f.py rollback --safety SERVICE-OTKAT\n', 1),
    ('"Готово: drone.py floor_hold возвращён. Дальше: запустить службу (02) или перезагрузить дрон, потом 91. Скажите Claude."',
     '"Готово: drone.py pg1e возвращён. ВАЖНО: откат заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона (службы держат прежний drone.py в памяти). Перезагрузите дрон целиком, потом 91f. Скажите Claude."', 1),
    ('"Ничего не сделано: drone.py уже floor_hold 61e9bd87. Скажите Claude."', '"Ничего не сделано: drone.py уже pg1e dab1b608. Скажите Claude."', 1),
]
W94 = [
    ('состояние ПОСЛЕ установки сторожа и запуска службы: узел floor_frame, его статус, TF, камера, sha файлов (drone.py должен быть pg1e dab1b608), пакет bumblebee. Дрон не взведён.',
     'состояние ПОСЛЕ установки pg1f и перезагрузки дрона (служба работает): узел floor_frame, его статус, TF, камера, sha файлов (drone.py должен быть pg1f cead4e98), пакет bumblebee, кто слушает поток полётника /uas1/mavlink_source (к сведению). Дрон не взведён.', 1),
    ('# 94_sostoyanie_uzla_pg1_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 94_sostoyanie_uzla_pg1_e6b1.cmd). Разрешение не нужно. Главный чат может запускать сам: BB_NO_PAUSE=1 /bin/zsh 94_sostoyanie_uzla_pg1_e6b1.command < /dev/null\n',
     '# 94f_sostoyanie_uzla_pg1f_e6b1.command (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1f_drone; собран из pg1_drone/94 сборщиком make_pg1f_step.py). Только на Маке. Разрешение не нужно. Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 94f_sostoyanie_uzla_pg1f_e6b1.command < /dev/null\n', 1),
    FILES_LINE,
    ('/usr/bin/python3 -I run_pg1.py node\n', '/usr/bin/python3 -I run_pg1f.py node\n', 1),
]
W_POST = [('61e9bd87', 0), ('run_pg1.py', 0), ('pi/pg1_', 0), ('PG1_E6B1_APPROVED', 0), ('.cmd', 0), ('_pg1_e6b1', 0)]

# (исходник в pg1_drone, его sha256, что получится, права, замены, проверки готового текста: (текст, сколько раз должен встретиться))
PLAN = [
    ('run_pg1.py', '7bbb8cbc523ceebd2e6a5b7ad670b60b799df074373fdb8785f33dc285f868ea', 'run_pg1f.py', 0o644, RUN, RUN_POST),
    ('pi/pg1_check.sh', 'c4683d44433bd61a0dc082f3242cd5ed624331f2cb8ab20e39d7ca8c23d6f1b2', 'pi/pg1f_check.sh', 0o644, CHECK, CHECK_POST),
    ('pi/pg1_install.sh', '387ad10897f646d6fbafee74beb9fcdb458412a0a1cae2286760aeb63b61a9f3', 'pi/pg1f_install.sh', 0o644, INSTALL, INSTALL_POST),
    ('pi/pg1_rollback.sh', '1adf8d845540f701fdd41e17ba4a269384c781f97e7012d573599d8fa0d1effe', 'pi/pg1f_rollback.sh', 0o644, ROLLBACK, ROLLBACK_POST),
    ('pi/pg1_node.sh', '341f16fc9afcd0255697e0c4ec6ca32b80eebd9c730577e583c1dec8f5af9eea', 'pi/pg1f_node.sh', 0o644, NODE, NODE_POST),
    ('91_sverka_pg1_e6b1.command', '76cb7aaf00466922ca224d7f323bb26d33520ea75da97608c89a5806e1a46d71', '91f_sverka_pg1f_e6b1.command', 0o755, W91,
     W_POST + [('echo "ТОЛЬКО ЧТЕНИЕ, ', 1), ('[[ -t 0 && -t 1 ]]', 0), ('торож', 0)]),
    ('92_ustanovka_pg1_e6b1.command', 'ed108207fee7c55a5802f45b73ac686af8d305185a4f31e9d47124fdbf9e2cd0', '92f_ustanovka_pg1f_e6b1.command', 0o755, W92,
     W_POST + [('echo "МЕНЯЕТ ДРОН: ', 1), ('[[ -t 0 && -t 1 ]] || die', 1), ('SERVICE-PG1', 1), ('SERVICE-PG1F', 1), ('ПЕРЕЗАГРУЗК', 2), ('торож', 1)]),
    ('93_otkat_pg1_e6b1.command', '6607c37865947f2d9482b79347ce6ca8b478461765fe3a338058cd56fec0bebd', '93f_otkat_pg1f_e6b1.command', 0o755, W93,
     W_POST + [('echo "МЕНЯЕТ ДРОН: ', 1), ('[[ -t 0 && -t 1 ]] || die', 1), ('SERVICE-OTKAT', 1), ('ПЕРЕЗАГРУЗК', 2), ('торож', 1)]),
    ('94_sostoyanie_uzla_pg1_e6b1.command', 'a946df32dd0ba16ddf67933212094c09c2764bc27f508db525c5607eb0cc41d2', '94f_sostoyanie_uzla_pg1f_e6b1.command', 0o755, W94,
     W_POST + [('echo "ТОЛЬКО ЧТЕНИЕ, ', 1), ('[[ -t 0 && -t 1 ]]', 0), ('торож', 0)]),
]
PI_OUT = ['pi/pg1f_check.sh', 'pi/pg1f_install.sh', 'pi/pg1f_node.sh', 'pi/pg1f_rollback.sh']      # по алфавиту, как строки SHA256SUMS.txt


def sha(b):
    return hashlib.sha256(b).hexdigest()


def stop(msg):
    print('СТОП: ' + msg + ' Ничего не записано.')
    raise SystemExit(4)


def build(src_dir, pkg_drone):
    """Все готовые файлы в памяти: {путь: (байты, права)}. Любое несовпадение - СТОП."""
    out = {}
    for src_rel, src_sha, dst_rel, mode, repl, post in PLAN:
        p = os.path.join(src_dir, src_rel)
        if not os.path.isfile(p):
            stop('нет исходника ' + p + '.')
        b = open(p, 'rb').read()
        if sha(b) != src_sha:
            stop('исходник pg1_drone/' + src_rel + ' не тот, что проверен (sha256 ' + sha(b) + ', ждали ' + src_sha + '): замены писались под проверенный файл.')
        t = b.decode('utf-8')
        if '\r' in t:
            stop('в исходнике ' + src_rel + ' есть CR.')
        for i, (old, new, count) in enumerate(repl):
            n = t.count(old)
            if n != count:
                stop('замена %d для %s: старый текст встретился %d раз, ждали %d: «%s…».' % (i + 1, dst_rel, n, count, old[:70].replace('\n', '\\n')))
            if old == new:
                stop('замена %d для %s ничего не меняет.' % (i + 1, dst_rel))
            t = t.replace(old, new)
        for needle, count in post:
            if t.count(needle) != count:
                stop('проверка готового %s: «%s» встретилось %d раз, ждали %d.' % (dst_rel, needle.replace('\n', '\\n'), t.count(needle), count))
        out[dst_rel] = (t.encode('utf-8'), mode)
    if not os.path.isfile(pkg_drone):
        stop('нет файла пакета ' + pkg_drone + '.')
    d = open(pkg_drone, 'rb').read()
    if sha(d) != PG1F:
        stop('drone.py пакета не pg1f (sha256 ' + sha(d) + ', ждали ' + PG1F + ').')
    out['files/drone.py'] = (d, 0o644)
    sums = ''.join(sha(out[rel][0]) + ' *./' + rel + '\n' for rel in PI_OUT)
    out['SHA256SUMS.txt'] = (sums.encode('utf-8'), 0o644)
    return out


def main(argv):
    out_dir = argv[argv.index('--out') + 1] if '--out' in argv else HERE
    pkg_drone = argv[argv.index('--pkg-drone') + 1] if '--pkg-drone' in argv else PKG_DRONE
    out = build(SRC, pkg_drone)
    have = [rel for rel in sorted(out) if os.path.lexists(os.path.join(out_dir, rel))]
    if have:
        stop('готовые файлы уже есть, не перезаписываю: ' + ', '.join(have) + ' (в ' + out_dir + ').')
    for rel in sorted(out):
        b, mode = out[rel]
        p = os.path.join(out_dir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'xb') as f:
            f.write(b)
        os.chmod(p, mode)
        print(sha(b) + ' *./' + rel)
    print('Собрано файлов: ' + str(len(out)) + ' в ' + out_dir)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
