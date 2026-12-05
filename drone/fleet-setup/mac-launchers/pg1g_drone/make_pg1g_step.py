# -*- coding: utf-8 -*-
"""make_pg1g_step.py (Claude, 05.12.2026) - СБОРЩИК шага pg1g_drone пускачей Мака (drone.py pg1f -> pg1g на bumblebee-e6b1).
К дрону не подключается, ничего не запускает: только читает файлы шага pg1f_drone (проверен независимо, 05.12 отработал на дроне:
92f 14:49, 94f 14:56) и пишет новые файлы.

Как: тот же код, что pg1f_drone. Отличия - (1) замена имён версий и сумм (pg1e->pg1f, pg1f->pg1g, 91f..94f->91g..94g, суммы drone.py,
папка пакета), (2) короткий список правок описаний ниже (SPECIFIC). Каждая правка проверяет точное число вхождений; исходники сверяются
по sha256; готовые файлы не перезаписываются. Тесты шага (tests/test_pg1g_step.py, tests/control_porcha_pg1g_step.py) собираются тем же
способом из тестов pg1f и пересобирают шаг во временную папку байт в байт.

Запуск (один раз):  /usr/bin/python3 -I make_pg1g_step.py
Для тестов:          /usr/bin/python3 -I make_pg1g_step.py --out ПАПКА [--pkg-drone ФАЙЛ] [--no-tests]
Коды: 0 собрано; 4 отказ (ничего не записано)."""
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
SRC = os.path.join(KIT, 'pg1f_drone')
PKG_DRONE = os.path.join(os.path.dirname(KIT), 'drone_pkg_pg1g_e6b1_20261205', 'files', 'drone.py')

PG1E = 'dab1b608c81607f295b8363cb85b35b80e13aa1251bfe55bec2d00fd85a445b9'
PG1F = 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd'      # стоит на e6b1 с 05.12 14:49
PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'      # drone_pkg_pg1g_e6b1_20261205

# исходник (путь от KIT) -> (sha256, путь результата от KIT)
SOURCES = [
    ('pg1f_drone/run_pg1f.py', '5a60a93d725f7fe3cfaa102d8fb2dc0185d424c2d7b8ca259a9bb128ec3a8094', 'pg1g_drone/run_pg1g.py'),
    ('pg1f_drone/pi/pg1f_check.sh', 'e47ea9814c5967705026e2a408566ee397ebeb28fefbadb6df336b969f127cd5', 'pg1g_drone/pi/pg1g_check.sh'),
    ('pg1f_drone/pi/pg1f_install.sh', '7f31b585c61fd54663de474a87d8c988eb0e8171ac67039842f80c4107ec5152', 'pg1g_drone/pi/pg1g_install.sh'),
    ('pg1f_drone/pi/pg1f_rollback.sh', '6b78d917870c8b01c7a4831591fb0e3ce9d2ac755193b5187de71a0d9ac9d2e6', 'pg1g_drone/pi/pg1g_rollback.sh'),
    ('pg1f_drone/pi/pg1f_node.sh', '27dff2d3d1a1f678cd3deb96bbd39d747ddb853f33c2f3d4f53475a0132ab985', 'pg1g_drone/pi/pg1g_node.sh'),
    ('pg1f_drone/91f_sverka_pg1f_e6b1.command', 'a326dfb49f7384f8f4ad652726e4b7ed5651f5a761eb217579121563ee0946f9', 'pg1g_drone/91g_sverka_pg1g_e6b1.command'),
    ('pg1f_drone/92f_ustanovka_pg1f_e6b1.command', 'b84507e95a9a7c73946e1b90487685e4e251ff90295bf81a5c9d1447f27d1dcc', 'pg1g_drone/92g_ustanovka_pg1g_e6b1.command'),
    ('pg1f_drone/93f_otkat_pg1f_e6b1.command', '09a0293083578a201c37c5efc05838950bb209f68c9b75f1f9688dd265c06e48', 'pg1g_drone/93g_otkat_pg1g_e6b1.command'),
    ('pg1f_drone/94f_sostoyanie_uzla_pg1f_e6b1.command', '6897a520b475a6c3af288c4495cb3d997ee4ff47954148489d9357f71ca5652f', 'pg1g_drone/94g_sostoyanie_uzla_pg1g_e6b1.command'),
    ('pg1f_drone/gates/README.md', 'b5d95300711552420b75e6781fee626171647e77eab504a56cac33c4981a29b4', 'pg1g_drone/gates/README.md'),
]
TEST_SOURCES = [
    ('tests/test_pg1f_step.py', '5ed737f351e98571e426b35744bc0aa804c8f48c98bbec63bec31a1433cea233', 'tests/test_pg1g_step.py'),
    ('tests/control_porcha_pg1f_step.py', '443cdd44d7df993b9fac604268bd003a023fc5d3192c7684c4457c5b68d6b560', 'tests/control_porcha_pg1g_step.py'),
]
PI_OUT = ['pi/pg1g_check.sh', 'pi/pg1g_install.sh', 'pi/pg1g_rollback.sh', 'pi/pg1g_node.sh']

# Замена имён: сначала в метки (чтобы pg1f->pg1g и pg1e->pg1f не наложились), потом метки в итог. (шаблон, метка, итог)
TOKENS = [
    (re.escape(PG1F), '\x01NEWH\x01', PG1G),
    (re.escape(PG1E), '\x01OLDH\x01', PG1F),
    ('cead4e98', '\x01NEWS\x01', PG1G[:8]),
    ('dab1b608', '\x01OLDS\x01', PG1F[:8]),
    ('drone_pkg_pg1f_e6b1_20261204', '\x01PKG\x01', 'drone_pkg_pg1g_e6b1_20261205'),
    ('review_pg1f_step_20261204', '\x01RVS\x01', 'review_pg1g_step_20261205'),
    ('review_pg1f_20261204', '\x01RV\x01', 'review_pg1g_20261205'),
    ('PG1F', '\x01PG1G\x01', 'PG1G'),
    ('pg1f', '\x01pg1g\x01', 'pg1g'),
    ('PG1E', '\x01PG1F\x01', 'PG1F'),
    ('pg1e', '\x01pg1f\x01', 'pg1f'),
    (r'(?<![0-9A-Za-z])9([1-4])f(?![0-9A-Za-z])', None, r'9\1g'),      # окна 91f..94f (не внутри сумм)
]

# Происхождение в шапках файлов шага (только pg1g_drone/*): (шаблон, замена, сколько раз во всех файлах шага)
PROVENANCE = [
    (r'собран из pg1_drone/(\S+) сборщиком make_pg1g_step\.py', r'собран из шага pg1f_drone (а тот из pg1_drone/\1) сборщиком make_pg1g_step.py', 8),
    (r'СОБРАН из pg1_drone/run_pg1\.py сборщиком make_pg1g_step\.py', r'СОБРАН из pg1f_drone/run_pg1f.py (а тот из pg1_drone/run_pg1.py) сборщиком make_pg1g_step.py', 1),
    (r'\(Claude, 04\.12\.2026([,)])', r'(Claude, 05.12.2026 по шагу pg1f от 04.12\1', 9),
]

# Правки описаний после замены имён: (файл результата, старый текст, новый текст, сколько раз)
PORCHA_MK = open(os.path.join(HERE, 'porcha_builder_pg1g.py.txt'), encoding='utf-8').read()      # порчи сборщика pg1g вместо порч сборщика pg1f
TEST_OVERRIDE = open(os.path.join(HERE, 'test_override_pg1g.py.txt'), encoding='utf-8').read()      # замена классов A_Build и H_Commands.test_static (сборка из pg1f_drone)
SPECIFIC = [
    ('tests/test_pg1g_step.py', "OLD = os.path.join(SRC, 'pg1_drone')", "OLD = os.path.join(SRC, 'pg1f_drone')", 1),
    ('tests/test_pg1g_step.py', "REAL = {DR: find_file(['mac_puskachi_e6b1_20261130/pg1_drone/files/drone.py', ", "REAL = {DR: find_file(['mac_puskachi_e6b1_20261130/pg1f_drone/files/drone.py', ", 1),
    ('pg1g_drone/run_pg1g.py', "(сторож «пилот» остаётся; службы notify-manager и wifi-manager\n# больше не разбирают поток полётника)",
     "(пульт сторож берёт из MAVROS /mavros/mavros/in -\n# поток полётника /uas1/mavlink_source не разбирает ни одна программа drone.py)", 1),
    ('pg1g_drone/pi/pg1g_install.sh', "(pg1g: сторож «пилот» остаётся, службы не разбирают поток полётника)",
     "(pg1g: пульт сторожа из /mavros/mavros/in, поток полётника не разбирает ни одна программа drone.py)", 1),
    ('pg1g_drone/92g_ustanovka_pg1g_e6b1.command', "чтобы службы notify-manager и wifi-manager не разбирали поток полётника и не грузили Pi; сторож «пилот» остаётся.",
     "чтобы сторож брал пульт из MAVROS и ни одна программа не разбирала поток полётника (меньше нагрузка на Pi); сторож «пилот» остаётся.", 1),
    ('pg1g_drone/gates/README.md', "(pg1f, стоит на e6b1 с 04.12 10:21)", "(pg1f, стоит на e6b1 с 05.12 14:49)", 1),
    ('pg1g_drone/gates/README.md', "(pg1g, третья редакция 04.12 12:36)", "(pg1g, drone_pkg_pg1g_e6b1_20261205, 05.12 15:44)", 1),
    ('tests/test_pg1g_step.py', "\n\nif __name__ == '__main__':", "\n\n" + TEST_OVERRIDE + "\n\nif __name__ == '__main__':", 1),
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
        c = sum(len(re.findall(pat, v)) for k, v in out.items() if k.startswith('pg1g_drone/'))
        if c != n:
            stop('шапки: «' + pat + '» найдено ' + str(c) + ' раз, ждали ' + str(n) + '.')
        for k in out:
            if k.startswith('pg1g_drone/'):
                out[k] = re.sub(pat, rep, out[k])
    k = 'tests/control_porcha_pg1g_step.py'
    if k in out:
        blocks = re.findall(r'(?s)    # --- сборщик ---\n.*?\n\]\n', out[k])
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
    if sha(db) != PG1G:
        stop('drone.py пакета: sha256 ' + sha(db) + ', ждали ' + PG1G + '.')
    res = {k: v.encode('utf-8') for k, v in out.items()}
    res['pg1g_drone/files/drone.py'] = db
    res['pg1g_drone/SHA256SUMS.txt'] = ''.join(sha(res['pg1g_drone/' + r]) + ' *./' + r + '\n' for r in PI_OUT).encode('ascii')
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
