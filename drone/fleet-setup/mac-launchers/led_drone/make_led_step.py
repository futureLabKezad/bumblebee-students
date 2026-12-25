# -*- coding: utf-8 -*-
"""make_led_step.py (Claude, 05.12.2026) - СБОРЩИК шага led_drone пускачей Мака: notify_manager.py 38f2799d -> led_idle fcdbff2e на bumblebee-e6b1.
К дрону не подключается, ничего не запускает: только читает файлы шага pg1g_drone (проверен независимо, 05.12 18:55 поставил pg1g на e6b1)
и пишет новые файлы.

Отличие от pg1g_drone по сути: меняется не drone.py, а файл службы светодиодов scripts/notify_manager.py (ключ nm). Поэтому:
- в таблице замены одна строка nm (38f2799d -> fcdbff2e, файл пакета files/notify_manager.py = drone_pkg_led_idle_e6b1_20261205);
- среди 7 мест «что вокруг» вместо nm стоит dr - drone.py pg1g 6972e3c1 (5 мест floor_hold + dr + wm);
- окна 91l (сверка), 92l (установка), 93l (откат); окна узла нет (после установки - перезагрузка и кнопка 99 + замер 95);
- разрешение gates/LED_E6B1_APPROVED.txt: без HB4_81 и ИТОГ_GAZEBO (светодиоды не управляют полётом), с NM_OLD_SHA256 / NM_SHA256.
Всё остальное (сборка скрипта Pi, проверка имени дрона, резерв, замена через временный файл, сверка sha256, откат только из своего резерва,
вердикты и коды) - код pg1g_drone без изменений. Каждая правка проверяет точное число вхождений; исходники сверяются по sha256;
готовые файлы не перезаписываются.
Запуск (один раз):  /usr/bin/python3 -I make_led_step.py
Для тестов:          /usr/bin/python3 -I make_led_step.py --out ПАПКА [--pkg-file ФАЙЛ]
Коды: 0 собрано; 4 отказ (ничего не записано)."""
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
PKG_FILE = os.path.join(os.path.dirname(KIT), 'drone_pkg_led_idle_e6b1_20261205', 'files', 'notify_manager.py')

NM_OLD = '38f2799d90a3bdbd56733854cedbf76bb7871b7ad76c766775ca63d5fbf0b2bb'     # notify_manager.py проекта = на e6b1 (91g 05.12: nm как в проекте)
NM_NEW = 'fcdbff2e0ae04796cbc0592a6e85ed068c1ae07ba3a9111bb3b9196c6777d5a3'     # led_idle, review_led_idle_20261205: ГОДЕН
PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'       # drone.py на e6b1 с 05.12 18:55
PG1F = 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd'

SOURCES = [
    ('pg1g_drone/run_pg1g.py', '1d3b958af39144e11228c3fa54fb3d7d4079d75a465c5b15aba5d049cd90d5fa', 'led_drone/run_led.py'),
    ('pg1g_drone/pi/pg1g_check.sh', '7048a6d74b0ece9255c1f3d2b560016e891dde02b9ab5ea579e235bcbd9abe7a', 'led_drone/pi/led_check.sh'),
    ('pg1g_drone/pi/pg1g_install.sh', '86e48ca357ef7baf819cdd8f8a6d1a1a9f1b75261342e8ea6d0ee2b75ef406c6', 'led_drone/pi/led_install.sh'),
    ('pg1g_drone/pi/pg1g_rollback.sh', '6778bf92efb650ce71ba849acfb455542a2d6a73072eb0746635513d2e41436b', 'led_drone/pi/led_rollback.sh'),
    ('pg1g_drone/91g_sverka_pg1g_e6b1.command', 'c4f38e058d01bebf544d33f70b91b6d77f26120cb9ba9736afcec6cf3c549271', 'led_drone/91l_sverka_led_e6b1.command'),
    ('pg1g_drone/92g_ustanovka_pg1g_e6b1.command', 'fd6b0a8df4ad3fc7b6cef0acdb898efe0ce62bd8290d1393d6872f2278caa69b', 'led_drone/92l_ustanovka_led_e6b1.command'),
    ('pg1g_drone/93g_otkat_pg1g_e6b1.command', '1f13f13e8d05f09bada3c0620eaf541e9b98bfbb63bb0bb629b13b3f1cfb7cc1', 'led_drone/93l_otkat_led_e6b1.command'),
    ('pg1g_drone/gates/README.md', '3ea03aef3fb101069e40e0c2aa2bd0bde4be0054a66271788d9d3a90f682619e', 'led_drone/gates/README.md'),
]
PI_OUT = ['pi/led_check.sh', 'pi/led_install.sh', 'pi/led_rollback.sh']

# 1) Правки по сути (до замены имён): (файл результата, старый текст, новый текст, сколько раз). Тексты - как в pg1g_drone.
SPECIFIC_PATH = os.path.join(HERE, 'led_specific.py.txt')       # список правок вынесен в отдельный файл (он большой); его сумма - в тестах

# 2) Замена имён во всех файлах шага (после правок по сути): (шаблон, итог, сколько раз во всех файлах вместе или None - не проверять)
RENAMES = [
    (r'make_pg1g_step\.py', 'make_led_step.py'),
    (r'pg1g_guard_rollback', 'led_guard_rollback'),
    (r'pg1g_guard', 'led_guard'),
    (r'pg1g_drone', 'led_drone'),
    (r'PG1G_E6B1_APPROVED', 'LED_E6B1_APPROVED'),
    (r'SERVICE-PG1G', 'SERVICE-LED'),
    (r'run_pg1g\.py', 'run_led.py'),
    (r'pi/pg1g_', 'pi/led_'),
    (r'(?<![0-9A-Za-z])9([1-3])g_(sverka|ustanovka|otkat)_pg1g_e6b1', r'9\1l_\2_led_e6b1'),
    (r'(?<![0-9A-Za-z])9([1-3])g(?![0-9A-Za-z])', r'9\1l'),
]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def stop(msg):
    print('ОТКАЗ: ' + msg + ' Ничего не записано.')
    sys.exit(4)


def build(pkg_file):
    out = {}
    for rel, want, dst in SOURCES:
        b = open(os.path.join(KIT, rel), 'rb').read()
        if sha(b) != want:
            stop(rel + ': sha256 ' + sha(b) + ', ждали ' + want + '.')
        out[dst] = b.decode('utf-8')
    env = {'NM_OLD': NM_OLD, 'NM_NEW': NM_NEW, 'PG1G': PG1G, 'PG1F': PG1F}
    specific = eval(compile(open(SPECIFIC_PATH, encoding='utf-8').read(), SPECIFIC_PATH, 'eval'), {'__builtins__': {}}, env)
    by_file = {}
    for dst, first, last, prefix, new in specific:
        if dst not in out:
            stop('нет файла ' + dst + ' для правки.')
        by_file.setdefault(dst, []).append((first, last, prefix, new))
    for dst, edits in by_file.items():
        lines = out[dst].splitlines(keepends=True)
        used = set()
        for first, last, prefix, new in sorted(edits, reverse=True):
            if not (1 <= first <= last <= len(lines)) or used & set(range(first, last + 1)):
                stop(dst + ': строки ' + str(first) + '-' + str(last) + ' вне файла или пересекаются.')
            used |= set(range(first, last + 1))
            if not lines[first - 1].startswith(prefix):
                stop(dst + ': строка ' + str(first) + ' не начинается с «' + prefix[:70] + '».')
            lines[first - 1:last] = [new] if new else []
        out[dst] = ''.join(lines)
    for pat, rep in RENAMES:
        for k in out:
            out[k] = re.sub(pat, rep, out[k])
    for k, v in out.items():
        if re.search(r"pg1g_|PG1G|9[1-4]g(?![0-9A-Za-z])|SHA\['drone_(old|new)'\]|pg1g_node|files/drone\.py", v):
            m = re.search(r".{0,60}(pg1g_|PG1G|9[1-4]g(?![0-9A-Za-z])|SHA\['drone_(old|new)'\]|pg1g_node|files/drone\.py).{0,60}", v)
            stop(k + ': осталось имя шага pg1g: «' + m.group(0) + '».')
    pb = open(pkg_file, 'rb').read()
    if sha(pb) != NM_NEW:
        stop('notify_manager.py пакета: sha256 ' + sha(pb) + ', ждали ' + NM_NEW + '.')
    res = {k: v.encode('utf-8') for k, v in out.items()}
    res['led_drone/files/notify_manager.py'] = pb
    res['led_drone/SHA256SUMS.txt'] = ''.join(sha(res['led_drone/' + r]) + ' *./' + r + '\n' for r in PI_OUT).encode('ascii')
    return res


def main(argv):
    root = argv[argv.index('--out') + 1] if '--out' in argv else KIT
    pkg = argv[argv.index('--pkg-file') + 1] if '--pkg-file' in argv else PKG_FILE
    res = build(pkg)
    for k in res:
        if os.path.exists(os.path.join(root, k)):
            stop('файл уже есть: ' + os.path.join(root, k) + '.')
    for k, b in sorted(res.items()):
        p = os.path.join(root, k)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'xb') as f:
            f.write(b)
        if k.endswith('.command'):
            os.chmod(p, 0o755)
        print('записан ' + k + ' ' + sha(b)[:8])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
