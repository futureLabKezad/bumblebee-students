# -*- coding: utf-8 -*-
"""control_porcha_led_idle.py (Claude, 05.12.2026): контроль «на порчу» тестов tests/test_led_idle.py.
Каждая порча - копия files/notify_manager.py с одной правкой во временной папке; тесты гоняются на ней (LED_IDLE_NEW). Должны упасть."""
import os
import subprocess
import sys
import tempfile

TESTS = os.path.dirname(os.path.abspath(__file__))
NEW = os.path.join(os.path.dirname(TESTS), 'files', 'notify_manager.py')
SPOILS = [
    ("    _idle_static_t = None      # led_idle: any change", "    pass      # led_idle: any change", 'нет сброса при смене картинки или владельца'),
    ("IDLE_STATIC_REFRESH_S = 5.0\n", "IDLE_STATIC_REFRESH_S = 1e9\n", 'нет повторной записи раз в 5 с'),
    ("    if _idle_static_t is None or now - _idle_static_t >= IDLE_STATIC_REFRESH_S:\n", "    if True:\n", 'постоянные ленты пишутся каждый кадр'),
    ("        _idle_static_t = now\n", "", 'время записи не запоминается'),
    ("        drone.set_led(drone.LED_3, drone.LED_ALL, *REAR)\n", "        drone.set_led(drone.LED_3, drone.LED_ALL, *FRONT)\n", 'не тот цвет задней ленты'),
    ("        drone.set_led(drone.LED_6, drone.LED_ALL, *FRONT)\n", "", 'одна передняя лента не пишется'),
    ("    _idle_hue = (_idle_hue + 6) % 360\n", "    _idle_hue = (_idle_hue + 5) % 360\n", 'радуга другая'),
    ("    if _idle_static_t is None or now - _idle_static_t >= IDLE_STATIC_REFRESH_S:\n", "    if _idle_static_t is None or now - _idle_static_t > IDLE_STATIC_REFRESH_S:\n", 'граница 5 с'),
]
src = open(NEW, encoding='utf-8').read()
base = tempfile.mkdtemp(prefix='led_idle_porcha_')
caught = 0
for i, (a, b, what) in enumerate(SPOILS):
    if src.count(a) != 1:
        print('НЕ ПРИМЕНИЛАСЬ %02d %s' % (i, what))
        continue
    p = os.path.join(base, '%02d_notify_manager.py' % i)
    open(p, 'w', encoding='utf-8').write(src.replace(a, b))
    r = subprocess.run([sys.executable, '-W', 'ignore', '-B', os.path.join(TESTS, 'test_led_idle.py')], capture_output=True, text=True,
                       env=dict(os.environ, LED_IDLE_NEW=p))
    ok = r.returncode != 0 and 'FAIL' in r.stderr and 'Error:' not in r.stderr.replace('AssertionError:', '')
    caught += ok
    print(('ПОЙМАНА    ' if ok else 'НЕ ПОЙМАНА ') + '%02d %s' % (i, what))
r = subprocess.run([sys.executable, '-W', 'ignore', '-B', os.path.join(TESTS, 'test_led_idle.py')], capture_output=True, text=True)
print('без порчи: ' + ('тесты проходят' if r.returncode == 0 else 'ПАДАЮТ'))
print('ПОРЧИ ПОЙМАНЫ %d из %d (копии в %s, оставлены)' % (caught, len(SPOILS), base))
sys.exit(0 if caught == len(SPOILS) and r.returncode == 0 else 1)
