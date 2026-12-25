# -*- coding: utf-8 -*-
"""make_pg1i_step.py (Claude, 17.12.2026) - СБОРЩИК шага pg1i_drone пускачей Мака (drone.py pg1g -> pg1i на bumblebee-e6b1).
К дрону не подключается, ничего не запускает: только читает файлы шага pg1h_drone (15.12, независимая проверка ГОДЕН С ЗАМЕЧАНИЯМИ) и пишет новые.

Почему из pg1h_drone и почему «pg1g -> pg1i»: pg1h на e6b1 НЕ ставился (у pg1h_drone нет out/, разрешения нет); последнее чтение
e6b1 (pg1g_drone/out/pg1g_node_20261211_113326.txt, 11.12) - drone.py pg1g 6972e3c1, notify_manager.py led_idle fcdbff2e. Шаг pg1h уже
делает ровно «pg1g -> новый drone.py» с этими 7 местами вокруг. Поэтому код тот же; меняются только (1) новый drone.py и его сумма
(pg1h ebf11068 -> pg1i edc2c854), папка пакета, имена pg1h -> pg1i и окна 91h..94h -> 91i..94i (pg1g - прежний, не меняется), (2) шапки
(откуда собрано), (3) короткий список правок описаний (SPECIFIC). Откат 93i возвращает pg1g из своего резерва ~/bb_backup/pg1i_guard_<метка>.
Каждая правка проверяет точное число вхождений; исходники сверяются по sha256; готовые файлы не перезаписываются. Тесты шага
(tests/test_pg1i_step.py, tests/control_porcha_pg1i_step.py) собираются тем же способом из тестов pg1h и пересобирают шаг байт в байт.

Запуск (один раз):  /usr/bin/python3 -I make_pg1i_step.py
Для тестов:          /usr/bin/python3 -I make_pg1i_step.py --out ПАПКА [--pkg-drone ФАЙЛ] [--no-tests]
Коды: 0 собрано; 4 отказ (ничего не записано)."""
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
PKG_DRONE = os.path.join(os.path.dirname(KIT), 'drone_pkg_pg1i_e6b1_20261217', 'files', 'drone.py')

PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'      # стоит на e6b1 с 05.12 18:55 (чтение 11.12 11:33)
PG1H = 'ebf1106831a3c5a4389c564278499b0bcb29e11c735d6bf7fd43a98855306608'      # на e6b1 НЕ ставился
PG1I = 'edc2c854693e397ced47e8a09f73d1269c0a883e3abe45a831a4da7692c8a88f'      # drone_pkg_pg1i_e6b1_20261217 ред. 2 (проверка: ГОДЕН С ЗАМЕЧАНИЯМИ)

# исходник (путь от KIT) -> (sha256, путь результата от KIT)
SOURCES = [
    ('pg1h_drone/run_pg1h.py', '4414650b4363fbf2d6020533c05d77d57c0bfa18cafe1c9de7580967b878f95d', 'pg1i_drone/run_pg1i.py'),
    ('pg1h_drone/pi/pg1h_check.sh', '8975f1364675536767d917b8059ee8edb2af7df89285315ac309fcce8711b639', 'pg1i_drone/pi/pg1i_check.sh'),
    ('pg1h_drone/pi/pg1h_install.sh', '89d77d92880f62340f105dfeccf6e5ea2cc5a1b45273b1830b28b795e1bb6d5c', 'pg1i_drone/pi/pg1i_install.sh'),
    ('pg1h_drone/pi/pg1h_rollback.sh', '4da7c5a5622cc4828fb6a6662e2f13da8949e83ef76d20555c4a318fd2ef2c92', 'pg1i_drone/pi/pg1i_rollback.sh'),
    ('pg1h_drone/pi/pg1h_node.sh', '1af15f7cf0fef580ff4cce5e7c405584831452bba34fd0097593c6ec43fc9f95', 'pg1i_drone/pi/pg1i_node.sh'),
    ('pg1h_drone/91h_sverka_pg1h_e6b1.command', '3687fc4c1c751325d28fe1ce1ff9793b83af20087e6e810b9b006964188b8914', 'pg1i_drone/91i_sverka_pg1i_e6b1.command'),
    ('pg1h_drone/92h_ustanovka_pg1h_e6b1.command', 'ff7c5a3ca01a80cde6c3878296becd6876f43457970070995c953f7b0b349309', 'pg1i_drone/92i_ustanovka_pg1i_e6b1.command'),
    ('pg1h_drone/93h_otkat_pg1h_e6b1.command', '6cf54f66e3b46652ab24bfd4bc02123d068134b72fd560434060050fcba16437', 'pg1i_drone/93i_otkat_pg1i_e6b1.command'),
    ('pg1h_drone/94h_sostoyanie_uzla_pg1h_e6b1.command', '4ba0b1981ef96a84a290b422856d8ab18e635c921596ef6b71201332c3869d59', 'pg1i_drone/94i_sostoyanie_uzla_pg1i_e6b1.command'),
    ('pg1h_drone/gates/README.md', 'fbfa707bf2b766860786afcce262ca9999fc93764f5d6ec8f3a39785bd96f1e3', 'pg1i_drone/gates/README.md'),
]
TEST_SOURCES = [
    ('tests/test_pg1h_step.py', '7c212b0765470826db3ff6bc4aa3811c2f85d79784e5e134c76cf33db8c92f7b', 'tests/test_pg1i_step.py'),
    ('tests/control_porcha_pg1h_step.py', '7a13f8f014eb3730e6497d997895b3a37b9c93a12cc051241101360d44fa7cd9', 'tests/control_porcha_pg1i_step.py'),
]
PI_OUT = ['pi/pg1i_check.sh', 'pi/pg1i_install.sh', 'pi/pg1i_rollback.sh', 'pi/pg1i_node.sh']

# Замена имён: pg1g остаётся (это прежний drone.py на дроне), pg1h -> pg1i. (шаблон, итог)
TOKENS = [
    (re.escape(PG1H), PG1I),
    ('ebf11068', PG1I[:8]),
    ('drone_pkg_pg1h_e6b1_20261215', 'drone_pkg_pg1i_e6b1_20261217'),
    ('PG1H', 'PG1I'),
    ('pg1h', 'pg1i'),
    (r'(?<![0-9A-Za-z])9([1-4])h(?![0-9A-Za-z])', r'9\1i'),      # окна 91h..94h (не внутри сумм)
]

# Шапки (откуда собрано), только pg1i_drone/*: (шаблон после замены имён, замена, сколько раз во всех файлах шага)
PROVENANCE = [
    (r'\(Claude, 15\.12\.2026 по шагу pg1g от 05\.12', '(Claude, 17.12.2026 по шагу pg1h от 15.12', 9),
    (r'собран из шага pg1g_drone \(а тот из pg1f_drone и pg1_drone/(\S+)\) сборщиком make_pg1i_step\.py',
     r'собран из шага pg1h_drone (а тот из pg1g_drone, pg1f_drone и pg1_drone/\1) сборщиком make_pg1i_step.py', 8),
    (r'СОБРАН из pg1g_drone/run_pg1g\.py \(а тот из pg1f_drone/run_pg1f\.py и pg1_drone/run_pg1\.py\) сборщиком make_pg1i_step\.py',
     'СОБРАН из pg1h_drone/run_pg1h.py (а тот из pg1g_drone/run_pg1g.py, pg1f_drone/run_pg1f.py и pg1_drone/run_pg1.py) сборщиком make_pg1i_step.py', 1),
]

PORCHA_MK = open(os.path.join(HERE, 'porcha_builder_pg1i.py.txt'), encoding='utf-8').read()      # порчи этого сборщика вместо порч сборщика pg1h
A_BUILD_OLD_COPY = """        for rel in ('run_pg1g.py', 'pi/pg1g_check.sh', 'pi/pg1g_install.sh', 'pi/pg1g_rollback.sh', 'pi/pg1g_node.sh', 'gates/README.md',
                    '91g_sverka_pg1g_e6b1.command', '92g_ustanovka_pg1g_e6b1.command', '93g_otkat_pg1g_e6b1.command', '94g_sostoyanie_uzla_pg1g_e6b1.command'):
            os.makedirs(os.path.dirname(os.path.join(k, 'pg1g_drone', rel)), exist_ok=True)
            shutil.copy(os.path.join(OLD, rel), os.path.join(k, 'pg1g_drone', rel))
        os.makedirs(os.path.join(k, 'tests'))
        for rel in ('test_pg1g_step.py', 'control_porcha_pg1g_step.py'):
"""
A_BUILD_NEW_COPY = """        for rel in ('run_pg1h.py', 'pi/pg1h_check.sh', 'pi/pg1h_install.sh', 'pi/pg1h_rollback.sh', 'pi/pg1h_node.sh', 'gates/README.md',
                    '91h_sverka_pg1h_e6b1.command', '92h_ustanovka_pg1h_e6b1.command', '93h_otkat_pg1h_e6b1.command', '94h_sostoyanie_uzla_pg1h_e6b1.command'):
            os.makedirs(os.path.dirname(os.path.join(k, 'pg1h_drone', rel)), exist_ok=True)
            shutil.copy(os.path.join(SRC, 'pg1h_drone', rel), os.path.join(k, 'pg1h_drone', rel))
        os.makedirs(os.path.join(k, 'tests'))
        for rel in ('test_pg1h_step.py', 'control_porcha_pg1h_step.py'):
"""
TOK_OLD = r"pg1[efgh]|PG1[EFGH]|dab1b608|cead4e98|6972e3c1|edc2c854|9[1-4][fgh](?![0-9A-Za-z])|Claude, (?:0[45]|15)\.12|pg1_drone"
TOK_NEW = r"pg1[efghi]|PG1[EFGHI]|dab1b608|cead4e98|6972e3c1|ebf11068|edc2c854|9[1-4][fghi](?![0-9A-Za-z])|Claude, (?:0[45]|1[57])\.12|pg1_drone"

# Правки описаний после замены имён: (файл результата, старый текст, новый текст, сколько раз)
SPECIFIC = [
    # --- что делает pg1i ---
    ('pg1i_drone/run_pg1i.py', "(ошибки сторожей по аудиту 12-15.12: посадка\n# по потере пола до подтверждения,",
     "(pg1h + A-02: спуск больше 0,6 м одной командой\n# не сажает; правки pg1h по аудиту 12-15.12: посадка по потере пола до подтверждения,", 1),
    ('pg1i_drone/pi/pg1i_install.sh', "(pg1i: ошибки сторожей по аудиту 12-15.12; пульт по-прежнему из /mavros/mavros/in)",
     "(pg1i: правки pg1h по аудиту 12-15.12 + A-02, спуск > 0,6 м одной командой; пульт по-прежнему из /mavros/mavros/in)", 1),
    ('pg1i_drone/92i_ustanovka_pg1i_e6b1.command', "чтобы исправить ошибки сторожей по аудиту: посадка при потере пола повторяется до подтверждения,",
     "чтобы исправить ошибки сторожей по аудиту (как pg1h) и A-02 (спуск больше 0,6 м одной командой больше не сажает дрон): посадка при потере пола повторяется до подтверждения,", 1),
    # --- разрешение ---
    ('pg1i_drone/gates/README.md', "(pg1i, drone_pkg_pg1i_e6b1_20261217, ред. 3 15.12 16:22)", "(pg1i, drone_pkg_pg1i_e6b1_20261217, ред. 2 17.12 14:50)", 1),
    ('pg1i_drone/gates/README.md', "| ИТОГ_GAZEBO | не пусто. Для pg1i — итог Gazebo на ПК (С1–С8 и S2/S3 на pg1i + floor_hold + bb_mission 0.3.1, план аудита шаг 3) или дословно решение владельца о Gazebo |",
     "| ИТОГ_GAZEBO | не пусто. Для pg1i — решение владельца 17.12 о Gazebo на ПК (пропустить; Gazebo на pg1i не гонялся) или итог Gazebo на ПК на pg1i |", 1),
    ('pg1i_drone/gates/README.md', "`drone_pkg_pg1i_e6b1_20261217/ПРОВЕРКА.md` (две проверки, итог ГОДЕН К ШАГУ УСТАНОВКИ) + проверка этого шага (`pg1i_drone/ПРОВЕРКА_ШАГА.md`)",
     "`drone_pkg_pg1i_e6b1_20261217/ПРОВЕРКА.md` (ред. 2: ГОДЕН С ЗАМЕЧАНИЯМИ) + проверка этого шага (`pg1i_drone/ПРОВЕРКА_ШАГА.md`)", 1),
    # --- тесты: шаг собран из pg1h_drone ---
    ('tests/test_pg1i_step.py', A_BUILD_OLD_COPY, A_BUILD_NEW_COPY, 1),
    ('tests/test_pg1i_step.py', "        \"\"\"копия исходников сборщика: pg1g_drone, тесты pg1g, сам сборщик и вставка тестов\"\"\"",
     "        \"\"\"копия исходников сборщика: pg1h_drone, тесты pg1h, сам сборщик и вставка тестов\"\"\"", 1),
    ('tests/test_pg1i_step.py', "        \"\"\"исходник pg1g_drone или тестов pg1g изменён хоть на байт, или drone.py не pg1i - сборщик ничего не пишет\"\"\"",
     "        \"\"\"исходник pg1h_drone или тестов pg1h изменён хоть на байт, или drone.py не pg1i - сборщик ничего не пишет\"\"\"", 1),
    ('tests/test_pg1i_step.py', "        for rel in ('pg1g_drone/run_pg1g.py', 'pg1g_drone/pi/pg1g_install.sh', 'pg1g_drone/pi/pg1g_node.sh', 'pg1g_drone/92g_ustanovka_pg1g_e6b1.command',\n                    'tests/test_pg1g_step.py'):",
     "        for rel in ('pg1h_drone/run_pg1h.py', 'pg1h_drone/pi/pg1h_install.sh', 'pg1h_drone/pi/pg1h_node.sh', 'pg1h_drone/92h_ustanovka_pg1h_e6b1.command',\n                    'tests/test_pg1h_step.py', 'tests/control_porcha_pg1h_step.py'):", 1),
    ('tests/test_pg1i_step.py', "        \"\"\"сборщик из проверенных файлов pg1g_drone даёт ровно лежащие файлы шага и тесты - байт в байт\"\"\"",
     "        \"\"\"сборщик из проверенных файлов pg1h_drone даёт ровно лежащие файлы шага и тесты - байт в байт\"\"\"", 1),
    ('tests/test_pg1i_step.py', TOK_OLD, TOK_NEW, 2),
    ('tests/test_pg1i_step.py', "new.replace('h_', 'g_', 1).replace('pg1i', 'pg1g')", "new.replace('i_', 'g_', 1).replace('pg1i', 'pg1g')", 1),
    ('tests/test_pg1i_step.py', "# ---- pg1i (05.12): классы ниже ЗАМЕНЯЮТ A_Build и H_Commands.test_static из тестов pg1g - шаг pg1i собран из pg1g_drone, а не из pg1_drone ----",
     "# ---- pg1i (17.12): классы ниже ЗАМЕНЯЮТ A_Build и H_Commands.test_static из тестов pg1g - шаг pg1i собран из pg1h_drone (код = pg1g_drone), а не из pg1_drone ----", 1),
]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def stop(msg):
    print('ОТКАЗ: ' + msg + ' Ничего не записано.')
    sys.exit(4)


def rename(text):
    for pat, final in TOKENS:
        text = re.sub(pat, final, text)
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
        c = sum(len(re.findall(pat, v)) for k, v in out.items() if k.startswith('pg1i_drone/'))
        if c != n:
            stop('шапки: «' + pat + '» найдено ' + str(c) + ' раз, ждали ' + str(n) + '.')
        for k in out:
            if k.startswith('pg1i_drone/'):
                out[k] = re.sub(pat, rep, out[k])
    k = 'tests/control_porcha_pg1i_step.py'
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
    if sha(db) != PG1I:
        stop('drone.py пакета: sha256 ' + sha(db) + ', ждали ' + PG1I + '.')
    res = {k: v.encode('utf-8') for k, v in out.items()}
    res['pg1i_drone/files/drone.py'] = db
    res['pg1i_drone/SHA256SUMS.txt'] = ''.join(sha(res['pg1i_drone/' + r]) + ' *./' + r + '\n' for r in PI_OUT).encode('ascii')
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
