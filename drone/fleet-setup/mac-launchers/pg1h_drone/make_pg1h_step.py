# -*- coding: utf-8 -*-
"""make_pg1h_step.py (Claude, 15.12.2026) - СБОРЩИК шага pg1h_drone пускачей Мака (drone.py pg1g -> pg1h на bumblebee-e6b1).
К дрону не подключается, ничего не запускает: только читает файлы шага pg1g_drone (проверен независимо, 05.12 18:55 поставил pg1g на e6b1)
и пишет новые файлы.

Как: тот же код, что pg1g_drone (как pg1g собран из pg1f). Отличия - (1) замена имён версий и сумм (pg1f->pg1g, pg1g->pg1h, 91g..94g->91h..94h,
суммы drone.py, папка пакета), (2) сумма notify_manager.py в местах «вокруг» (CTX): на e6b1 с 11.12 стоит led_idle fcdbff2e
(led_drone/out/led_install_20261211_111815.txt), а не 38f2799d, (3) короткий список правок описаний ниже (SPECIFIC). Каждая правка проверяет
точное число вхождений; исходники сверяются по sha256; готовые файлы не перезаписываются. Тесты шага (tests/test_pg1h_step.py,
tests/control_porcha_pg1h_step.py) собираются тем же способом из тестов pg1g и пересобирают шаг во временную папку байт в байт.

Запуск (один раз):  /usr/bin/python3 -I make_pg1h_step.py
Для тестов:          /usr/bin/python3 -I make_pg1h_step.py --out ПАПКА [--pkg-drone ФАЙЛ] [--no-tests]
Коды: 0 собрано; 4 отказ (ничего не записано)."""
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
SRC = os.path.join(KIT, 'pg1g_drone')
PKG_DRONE = os.path.join(os.path.dirname(KIT), 'drone_pkg_pg1h_e6b1_20261215', 'files', 'drone.py')

PG1F = 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd'
PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'      # стоит на e6b1 с 05.12 18:55
PG1H = 'ebf1106831a3c5a4389c564278499b0bcb29e11c735d6bf7fd43a98855306608'      # drone_pkg_pg1h_e6b1_20261215 (проверка: ГОДЕН К ШАГУ УСТАНОВКИ)
NM_OLD = '38f2799d90a3bdbd56733854cedbf76bb7871b7ad76c766775ca63d5fbf0b2bb'    # notify_manager.py до 11.12
NM_NEW = 'fcdbff2e0ae04796cbc0592a6e85ed068c1ae07ba3a9111bb3b9196c6777d5a3'    # led_idle, на e6b1 с 11.12 11:18 (92l)

# исходник (путь от KIT) -> (sha256, путь результата от KIT)
SOURCES = [
    ('pg1g_drone/run_pg1g.py', '1d3b958af39144e11228c3fa54fb3d7d4079d75a465c5b15aba5d049cd90d5fa', 'pg1h_drone/run_pg1h.py'),
    ('pg1g_drone/pi/pg1g_check.sh', '7048a6d74b0ece9255c1f3d2b560016e891dde02b9ab5ea579e235bcbd9abe7a', 'pg1h_drone/pi/pg1h_check.sh'),
    ('pg1g_drone/pi/pg1g_install.sh', '86e48ca357ef7baf819cdd8f8a6d1a1a9f1b75261342e8ea6d0ee2b75ef406c6', 'pg1h_drone/pi/pg1h_install.sh'),
    ('pg1g_drone/pi/pg1g_rollback.sh', '6778bf92efb650ce71ba849acfb455542a2d6a73072eb0746635513d2e41436b', 'pg1h_drone/pi/pg1h_rollback.sh'),
    ('pg1g_drone/pi/pg1g_node.sh', 'b687d3ce8089af1047dfebeab52c4ef03203729b08b615b512379e4fd9dfbe92', 'pg1h_drone/pi/pg1h_node.sh'),
    ('pg1g_drone/91g_sverka_pg1g_e6b1.command', 'c4f38e058d01bebf544d33f70b91b6d77f26120cb9ba9736afcec6cf3c549271', 'pg1h_drone/91h_sverka_pg1h_e6b1.command'),
    ('pg1g_drone/92g_ustanovka_pg1g_e6b1.command', 'fd6b0a8df4ad3fc7b6cef0acdb898efe0ce62bd8290d1393d6872f2278caa69b', 'pg1h_drone/92h_ustanovka_pg1h_e6b1.command'),
    ('pg1g_drone/93g_otkat_pg1g_e6b1.command', '1f13f13e8d05f09bada3c0620eaf541e9b98bfbb63bb0bb629b13b3f1cfb7cc1', 'pg1h_drone/93h_otkat_pg1h_e6b1.command'),
    ('pg1g_drone/94g_sostoyanie_uzla_pg1g_e6b1.command', '6d80fbffa357ea2c049d78f10c68afae2ca3991076564da1d0bb4ac79dc9a8d4', 'pg1h_drone/94h_sostoyanie_uzla_pg1h_e6b1.command'),
    ('pg1g_drone/gates/README.md', '3ea03aef3fb101069e40e0c2aa2bd0bde4be0054a66271788d9d3a90f682619e', 'pg1h_drone/gates/README.md'),
]
TEST_SOURCES = [
    ('tests/test_pg1g_step.py', '6732f85e4fe2346ea26d1f67b1173a7aa6133d27323617155076a00fa2caaa57', 'tests/test_pg1h_step.py'),
    ('tests/control_porcha_pg1g_step.py', 'e86cf81371431f165f1c0a21177e0816fb4f79dcfe32cb20957de587ffa9b9fa', 'tests/control_porcha_pg1h_step.py'),
]
PI_OUT = ['pi/pg1h_check.sh', 'pi/pg1h_install.sh', 'pi/pg1h_rollback.sh', 'pi/pg1h_node.sh']

# Замена имён: сначала в метки (чтобы pg1g->pg1h и pg1f->pg1g не наложились), потом метки в итог. (шаблон, метка, итог)
TOKENS = [
    (re.escape(PG1G), '\x01NEWH\x01', PG1H),
    (re.escape(PG1F), '\x01OLDH\x01', PG1G),
    (re.escape(NM_OLD), '\x01NMH\x01', NM_NEW),
    ('6972e3c1', '\x01NEWS\x01', PG1H[:8]),
    ('cead4e98', '\x01OLDS\x01', PG1G[:8]),
    ('drone_pkg_pg1g_e6b1_20261205', '\x01PKG\x01', 'drone_pkg_pg1h_e6b1_20261215'),
    ('drone_pkg_pg1f_e6b1_20261204', '\x01PKGO\x01', 'drone_pkg_pg1g_e6b1_20261205'),
    ('PG1G', '\x01PG1H\x01', 'PG1H'),
    ('pg1g', '\x01pg1h\x01', 'pg1h'),
    ('PG1F', '\x01PG1G\x01', 'PG1G'),
    ('pg1f', '\x01pg1g\x01', 'pg1g'),
    (r'(?<![0-9A-Za-z])9([1-4])g(?![0-9A-Za-z])', None, r'9\1h'),      # окна 91g..94g (не внутри сумм)
]

# Происхождение в шапках файлов шага (только pg1h_drone/*): (шаблон после замены имён, замена, сколько раз во всех файлах шага)
PROVENANCE = [
    (r'собран из шага pg1g_drone \(а тот из pg1_drone/(\S+)\) сборщиком make_pg1h_step\.py',
     r'собран из шага pg1g_drone (а тот из pg1f_drone и pg1_drone/\1) сборщиком make_pg1h_step.py', 8),
    (r'СОБРАН из pg1g_drone/run_pg1g\.py \(а тот из pg1_drone/run_pg1\.py\) сборщиком make_pg1h_step\.py',
     r'СОБРАН из pg1g_drone/run_pg1g.py (а тот из pg1f_drone/run_pg1f.py и pg1_drone/run_pg1.py) сборщиком make_pg1h_step.py', 1),
    (r'\(Claude, 05\.12\.2026 по шагу pg1g от 04\.12([,)])', r'(Claude, 15.12.2026 по шагу pg1g от 05.12\1', 9),
]

TOK_OLD = r"pg1[efg]|PG1[EFG]|dab1b608|6972e3c1|ebf11068|9[1-4][fg](?![0-9A-Za-z])|Claude, 0[45]\.12|pg1_drone"
TOK_NEW = r"pg1[efgh]|PG1[EFGH]|dab1b608|cead4e98|6972e3c1|ebf11068|9[1-4][fgh](?![0-9A-Za-z])|Claude, (?:0[45]|15)\.12|pg1_drone"

# Правки описаний после замены имён: (файл результата, старый текст, новый текст, сколько раз)
PORCHA_MK = open(os.path.join(HERE, 'porcha_builder_pg1h.py.txt'), encoding='utf-8').read()      # порчи сборщика pg1h вместо порч сборщика pg1g
SPECIFIC = [
    # --- что делает pg1h (описания) ---
    ('pg1h_drone/run_pg1h.py', "(пульт сторож берёт из MAVROS /mavros/mavros/in -\n# поток полётника /uas1/mavlink_source не разбирает ни одна программа drone.py)",
     "(ошибки сторожей по аудиту 12-15.12: посадка\n# по потере пола до подтверждения, стоп-тумблер CH8 -> /release, своя посадка, monotonic, взлёт только при слушателе аренды)", 1),
    ('pg1h_drone/pi/pg1h_install.sh', "(pg1h: пульт сторожа из /mavros/mavros/in, поток полётника не разбирает ни одна программа drone.py)",
     "(pg1h: ошибки сторожей по аудиту 12-15.12; пульт по-прежнему из /mavros/mavros/in)", 1),
    ('pg1h_drone/92h_ustanovka_pg1h_e6b1.command', "чтобы сторож брал пульт из MAVROS и ни одна программа не разбирала поток полётника (меньше нагрузка на Pi); сторож «пилот» остаётся.",
     "чтобы исправить ошибки сторожей по аудиту: посадка при потере пола повторяется до подтверждения, стоп-тумблер CH8 останавливает поток уставок, без слушателя аренды взлёта нет; сторож «пилот» остаётся.", 1),
    # --- история: замечание С2 было в проверке pg1f 04.12 (замена имён сделала бы его «pg1h») ---
    ('pg1h_drone/run_pg1h.py', "К СВЕДЕНИЮ (С2 проверки pg1h 04.12)", "К СВЕДЕНИЮ (С2 проверки pg1f 04.12)", 1),
    ('pg1h_drone/pi/pg1h_node.sh', "# pg1h (С2 проверки 04.12)", "# pg1f (С2 проверки 04.12)", 1),
    # --- notify_manager.py с 11.12 - led_idle ---
    ('pg1h_drone/run_pg1h.py', "    # С1 (проверка pg1h 04.12): файлы двух служб, которые правило pg1h называет по полному пути;",
     "    # С1 (проверка pg1g 04.12): файлы двух служб, которые правило pg1f называет по полному пути;", 1),      # только имена: тест «код = код pg1g»
    ('pg1h_drone/gates/README.md', "- 2 файла служб (замечание С1 проверки pg1h): `~/ros2_ws/src/bumblebee/scripts/notify_manager.py`\n",
     "- 2 файла служб (замечание С1 проверки pg1g): `~/ros2_ws/src/bumblebee/scripts/notify_manager.py` (led_idle, на e6b1 с 11.12, шаг led_drone)\n", 1),
    # --- разрешение ---
    ('pg1h_drone/gates/README.md', "(pg1g, стоит на e6b1 с 05.12 14:49)", "(pg1g, стоит на e6b1 с 05.12 18:55)", 1),
    ('pg1h_drone/gates/README.md', "(pg1h, drone_pkg_pg1h_e6b1_20261215, 05.12 15:44)", "(pg1h, drone_pkg_pg1h_e6b1_20261215, ред. 3 15.12 16:22)", 1),
    ('pg1h_drone/gates/README.md', "| ИТОГ_GAZEBO | не пусто. Для pg1h — дословно решение владельца о Gazebo (серия перехватов на pg1h не гонялась: на Маке нет Linux) |",
     "| ИТОГ_GAZEBO | не пусто. Для pg1h — итог Gazebo на ПК (С1–С8 и S2/S3 на pg1h + floor_hold + bb_mission 0.3.1, план аудита шаг 3) или дословно решение владельца о Gazebo |", 1),
    ('pg1h_drone/gates/README.md', "`review_pg1h_20261205/ПРОВЕРКА_PG1H.md` + `review_pg1h_20261205/ПОВТОРНАЯ_ПРОВЕРКА_PG1H.md` + проверка этого шага (пускачей pg1h_drone)",
     "`drone_pkg_pg1h_e6b1_20261215/ПРОВЕРКА.md` (две проверки, итог ГОДЕН К ШАГУ УСТАНОВКИ) + проверка этого шага (`pg1h_drone/ПРОВЕРКА_ШАГА.md`)", 1),
    ('pg1h_drone/gates/README.md', "ДАТА=<2026-12-04 ЧЧ:ММ>", "ДАТА=<2026-12-ДД ЧЧ:ММ>", 1),
    # --- тесты: где взять файлы «как на дроне» ---
    ('tests/test_pg1h_step.py', "('make_pg1h_step.py', 'test_override_pg1h.py.txt', 'porcha_builder_pg1h.py.txt')",
     "('make_pg1h_step.py', 'porcha_builder_pg1h.py.txt')", 1),      # вставка тестов уже внутри test_pg1g_step.py
    ('tests/test_pg1h_step.py', "        CTX7[5][1]: find_file([d + SCR + 'notify_manager.py' for d in ('gcs_mac_20261130', 'gh_drone_20261119')], NOTIFY),\n",
     "        CTX7[5][1]: find_file(['drone_pkg_led_idle_e6b1_20261205/files/notify_manager.py'], NOTIFY),      # led_idle, на e6b1 с 11.12\n", 1),
    ('tests/test_pg1h_step.py', "'91f_sverka_pg1g_e6b1.command', '92f_ustanovka_pg1g_e6b1.command', '93f_otkat_pg1g_e6b1.command', '94f_sostoyanie_uzla_pg1g_e6b1.command'",
     "'91g_sverka_pg1g_e6b1.command', '92g_ustanovka_pg1g_e6b1.command', '93g_otkat_pg1g_e6b1.command', '94g_sostoyanie_uzla_pg1g_e6b1.command'", 1),
    ('tests/test_pg1h_step.py', "'pg1g_drone/92f_ustanovka_pg1g_e6b1.command'", "'pg1g_drone/92g_ustanovka_pg1g_e6b1.command'", 1),
    ('tests/test_pg1h_step.py', TOK_OLD, TOK_NEW, 2),
    ('tests/test_pg1h_step.py', "new.replace('g_', 'f_', 1).replace('pg1h', 'pg1g')", "new.replace('h_', 'g_', 1).replace('pg1h', 'pg1g')", 1),
]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def stop(msg):
    print('ОТКАЗ: ' + msg + ' Ничего не записано.')
    sys.exit(4)


def rename(text):
    for pat, mark, _ in TOKENS:
        if mark is not None:
            text = re.sub(pat, mark, text)
    for pat, mark, final in TOKENS:
        if mark is None:
            text = re.sub(pat, final, text)
        else:
            text = text.replace(mark, final)
    if '\x01' in text:
        stop('осталась метка замены.')
    return text


def build(pkg_drone, with_tests):
    out = {}
    for rel, want, dst in SOURCES + (TEST_SOURCES if with_tests else []):
        p = os.path.join(KIT, rel)
        b = open(p, 'rb').read()
        if sha(b) != want:
            stop(rel + ': sha256 ' + sha(b) + ', ждали ' + want + '.')
        out[dst] = rename(b.decode('utf-8'))
    for pat, rep, n in PROVENANCE:
        c = sum(len(re.findall(pat, v)) for k, v in out.items() if k.startswith('pg1h_drone/'))
        if c != n:
            stop('шапки: «' + pat + '» найдено ' + str(c) + ' раз, ждали ' + str(n) + '.')
        for k in out:
            if k.startswith('pg1h_drone/'):
                out[k] = re.sub(pat, rep, out[k])
    k = 'tests/control_porcha_pg1h_step.py'
    if k in out:
        blocks = re.findall(r'(?s)    # --- сборщик[^\n]*---\n.*?\n\]\n', out[k])
        if len(blocks) != 1:
            stop(k + ': блок порч сборщика найден ' + str(len(blocks)) + ' раз, ждали 1.')
        out[k] = out[k].replace(blocks[0], PORCHA_MK)
    for dst, old, new, n in SPECIFIC:
        if dst not in out:
            if dst.startswith('tests/') and not with_tests:
                continue
            stop('нет файла ' + dst + ' для правки.')
        c = out[dst].count(old)
        if c != n:
            stop(dst + ': текст «' + old[:70] + '» найден ' + str(c) + ' раз, ждали ' + str(n) + '.')
        out[dst] = out[dst].replace(old, new)
    db = open(pkg_drone, 'rb').read()
    if sha(db) != PG1H:
        stop('drone.py пакета: sha256 ' + sha(db) + ', ждали ' + PG1H + '.')
    res = {k: v.encode('utf-8') for k, v in out.items()}
    res['pg1h_drone/files/drone.py'] = db
    res['pg1h_drone/SHA256SUMS.txt'] = ''.join(sha(res['pg1h_drone/' + r]) + ' *./' + r + '\n' for r in PI_OUT).encode('ascii')
    return res


def main(argv):
    root = KIT
    if '--out' in argv:
        root = argv[argv.index('--out') + 1]
    pkg = argv[argv.index('--pkg-drone') + 1] if '--pkg-drone' in argv else PKG_DRONE
    res = build(pkg, '--no-tests' not in argv)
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
