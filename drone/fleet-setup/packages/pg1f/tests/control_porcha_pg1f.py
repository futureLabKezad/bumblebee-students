#!/usr/bin/env python3
"""control_porcha_pg1f.py (04.12.2026, Claude): контроль на порчу для test_pg1f.py. Каждая порча - копия files/drone.py с одной
ошибкой во временной папке; тесты запускаются на ней (PG1F_DRONE_PY) и ДОЛЖНЫ упасть, причём в названном тесте.
Запуск: /usr/bin/python3 -I -B tests/control_porcha_pg1f.py"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), 'files', 'drone.py')
FLAG = "RC_STREAM = not (getattr(sys, 'argv', None) and sys.argv[0] in RC_STREAM_OFF_FOR)\n"
IF = "    if RC_STREAM:   # pg1f: not in notify_manager.py / wifi_manager.py\n"
LIST = "RC_STREAM_OFF_FOR = ('/home/lb/ros2_ws/src/bumblebee/scripts/notify_manager.py', '/home/lb/ros2_ws/src/bumblebee/scripts/wifi_manager.py')\n"
ARG = "(sys.argv[0] if getattr(sys, 'argv', None) and sys.argv[0] else '')"
SPOILS = [
    ('служба снова подписана (флаг всегда True)', FLAG, 'RC_STREAM = True\n', 'test_services_get_everything_but_the_mavlink_stream'),
    ('программа полёта без пульта (флаг всегда False)', FLAG, 'RC_STREAM = False\n', 'test_flight_program_gets_exactly_what_pg1e_gives'),
    ('проверка «if RC_STREAM» убрана', IF, '    if True:\n', 'test_services_get_everything_but_the_mavlink_stream'),
    ('проверка перевёрнута', IF, '    if not RC_STREAM:\n', 'test_flight_program_gets_exactly_what_pg1e_gives'),
    ('в список попал broker.py (процесс полёта bb_mission)', LIST, LIST[:-2] + ", '/opt/bb_mission/bb_mission/broker.py')\n",
     'test_the_list_and_the_file_are_pinned'),
    ('в список попал broker.py: видит и тест подписок', LIST, LIST[:-2] + ", '/opt/bb_mission/bb_mission/broker.py')\n",
     'test_flight_program_gets_exactly_what_pg1e_gives'),
    ('отбор по одному имени файла (первая редакция)', FLAG,
     "RC_STREAM = os.path.basename" + ARG + " not in ('notify_manager.py', 'wifi_manager.py')\n", 'test_flight_program_gets_exactly_what_pg1e_gives'),
    ('путь сравнивается как часть строки', FLAG, "RC_STREAM = not any(n in " + ARG + " for n in RC_STREAM_OFF_FOR)\n",
     'test_flight_program_gets_exactly_what_pg1e_gives'),
    ('любой файл из папки scripts', FLAG, "RC_STREAM = not os.path.abspath" + ARG + ".startswith('/home/lb/ros2_ws/src/bumblebee/scripts/')\n",
     'test_flight_program_gets_exactly_what_pg1e_gives'),
    ('путь без учёта регистра', FLAG, "RC_STREAM = os.path.abspath" + ARG + ".lower() not in RC_STREAM_OFF_FOR\n",
     'test_flight_program_gets_exactly_what_pg1e_gives'),
    ('возвращён abspath (падает без рабочей папки; ../ и // становятся службой)', FLAG, "RC_STREAM = os.path.abspath" + ARG + " not in RC_STREAM_OFF_FOR\n",
     'test_import_works_without_a_working_directory'),
    ('смотрится последний аргумент, а не главный файл', FLAG, "RC_STREAM = not (getattr(sys, 'argv', None) and sys.argv[-1] in RC_STREAM_OFF_FOR)\n",
     'test_only_argv0_counts'),
    ('пустой argv = служба', FLAG, "RC_STREAM = bool(getattr(sys, 'argv', None)) and sys.argv[0] not in RC_STREAM_OFF_FOR\n",
     'test_no_argv_means_subscribed'),
    ('у службы убрана и /mavros/rc/in', "    _node.create_subscription(RCIn, '/mavros/rc/in', _on_rc_in,",
     "    if RC_STREAM: _node.create_subscription(RCIn, '/mavros/rc/in', _on_rc_in,", 'test_services_get_everything_but_the_mavlink_stream'),
    ('заодно изменён порог сторожа', 'PILOT_GUARD_WAIT_S = 2.5 ', 'PILOT_GUARD_WAIT_S = 0.1 ', 'test_pg1f_is_pg1e_plus_two_inserts'),
    ('сторож в службе не смотрит состояние (всегда «можно»)', 'def _pilot_guard(what):\n', 'def _pilot_guard(what):\n    if not RC_STREAM:\n        return \'\'\n',
     'test_land_after_unreported_takeover_is_not_commanded'),
]


def main():
    s = open(SRC, encoding='utf-8').read()
    bad = 0
    with tempfile.TemporaryDirectory() as td:
        for k, (name, a, b, want) in enumerate(SPOILS, 1):
            if s.count(a) != 1:
                print('ПОРЧА %d «%s»: строка для порчи не найдена ровно 1 раз - контроль не годится' % (k, name))
                bad += 1
                continue
            p = os.path.join(td, 'drone_%d.py' % k)
            with open(p, 'w', encoding='utf-8') as f:
                f.write(s.replace(a, b))
            r = subprocess.run([sys.executable, '-I', '-B', os.path.join(HERE, 'test_pg1f.py')], capture_output=True, text=True,
                               env=dict(os.environ, PG1F_DRONE_PY=p), stdin=subprocess.DEVNULL, timeout=300)
            out = r.stdout + r.stderr
            hit = any(l.startswith(('FAIL: ' + want, 'ERROR: ' + want)) for l in out.split('\n'))
            ok = r.returncode != 0 and hit
            print('ПОРЧА %d «%s»: %s' % (k, name, 'поймана нужным тестом (%s)' % want if ok else 'НЕ ПОЙМАНА нужным тестом %s (код %d)' % (want, r.returncode)))
            bad += 0 if ok else 1
    r = subprocess.run([sys.executable, '-I', '-B', os.path.join(HERE, 'test_pg1f.py')], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300)
    print('БЕЗ ПОРЧИ: ' + ('тесты проходят' if r.returncode == 0 else 'ТЕСТЫ ПАДАЮТ'))
    bad += 0 if r.returncode == 0 else 1
    print('ИТОГ: порч %d, не поймано %d' % (len(SPOILS), bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
