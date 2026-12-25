# -*- coding: utf-8 -*-
"""test_proverka.py (Claude, 04.12.2026; переписан по независимой проверке review_pg1f_step_20261204, часть B): тесты шага proverka
(«ПРОВЕРКА ДРОНА» одной кнопкой). К дрону не подключаются: подставные окна .command во временной папке. Настоящие окна набора
не запускаются (только читаются). run_pg1f.py зовётся только с --from-raw (ответ Pi из файла, до связи не доходит).
Запуск: /usr/bin/python3 -I -B tests/test_proverka.py

Что проверяется:
  A - три вида ответа: «в норме» (оценено), «прочитано», плохие; коды не прячутся; общий итог и его код;
  B - 91f: оценка по sha drone.py, 7 местам, оверлею и службе (ожидаемое - из pg1f_drone/run_pg1f.py); подпись «сторож pg1e/pg1f»;
  C - шаг узла выбирается по сторожу (94, 94f, 94g, 94h или 94i), при неизвестном стороже не запускается;
  D - 60 (bb_mission): три строки окна; якоря на тексты run_bb_mission.py; 15.12: два пакета (0.3.0, 0.3.1) по порядку -
      к 0.3.1 только после «СТОИТ ДРУГОЕ или не всё» у 0.3.0;
  E - правило «ТОЛЬКО ЧТЕНИЕ» (is_read_only) и все 26 окон настоящего набора;
  F - строки в итоге: порядок, «и ещё N строк», очистка знаков, длина;
  G - зависания: зависшее окно, внук держит вывод, кнопку прерывают сигналом;
  H - main() на подставном наборе; текст окна 99.
"""
import glob
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True
TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
LOCAL = os.environ.get('BB_TEST_LOCAL') or os.path.dirname(ROOT)     # контроль «на порчу» гоняет копию в другом месте
sys.path.insert(0, os.path.join(ROOT, 'lib'))
sys.path.insert(0, os.path.join(ROOT, 'proverka'))
import run_proverka as rp  # noqa: E402

pf = rp.pf
# суммы записаны здесь ещё раз, независимо от таблицы run_pg1f.py (в самой кнопке их нет)
PG1E = 'dab1b608c81607f295b8363cb85b35b80e13aa1251bfe55bec2d00fd85a445b9'
PG1F = 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd'
PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'      # 05.12
PG1H = 'ebf1106831a3c5a4389c564278499b0bcb29e11c735d6bf7fd43a98855306608'      # 15.12 (= drone_pkg_pg1h_e6b1_20261215/SHA256SUMS.txt)
PG1I = 'edc2c854693e397ced47e8a09f73d1269c0a883e3abe45a831a4da7692c8a88f'      # 17.12 (= drone_pkg_pg1i_e6b1_20261217/README.md, ред. 2)
FOREIGN = '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738'      # drone.py floor_hold без сторожа
DR_REL = 'ros2_ws/src/bumblebee/examples/drone.py'
RO = 'echo "ТОЛЬКО ЧТЕНИЕ, подставное окно"'
CH = 'echo "МЕНЯЕТ ДРОН: подставное окно"'
# три строки окна 60 из настоящего журнала bb_mission_check_20261204_104007.log (e6b1, 04.12)
BBM_REAL = ('  Сервер заданий на дроне: СТОИТ, все файлы равны пакету.  Файлы: same=21 have=21 total=21 files_in_opt=18\n'
            '  Службы: active=active enabled=enabled | дверь песочницы: active=active enabled=enabled\n'
            '  Порт 8766: listeners=1.  Ответ сервера: {"active": {"name": "field_real", "n": 20}}\n'
            '  Песочница (строка последнего старта сервера, со временем): 2026-12-04 10:27:17 student sandbox: OK (another user, no network)\n'
            '  Дрон: взведён=false; система: os=24.04 kernel=6.8.0-1065-raspi arch=aarch64 systemd=255 Python 3.12.3\n')
# строки окна 95 из настоящего вывода 04.12 12:15
R95 = ('RATE DISTANCE_SENSOR(132)down /uas1/mavlink_source 10.00 n=178 max_gap=0.11\nRATE /floor_frame/status 10.02 n=199 max_gap=0.12\n'
       'SEQ_SYS1_COMP1 got=6675 lost=0\nFF_RATE_HZ n=200 min=8.10 max=10.54 last=10.00\n'
       'FR_TOPB| %Cpu(s): 75.7 us, 12.0 sy,  0.0 ni, 11.5 id,  0.1 wa,  0.0 hi,  0.8 si,  0.0 st \n')


def guard_out(dr=PG1F, over=None, prefix=None, svc='active', done=True, drop=(), extra=()):
    """Вывод окна 91f, как его печатает run_pg1f.py (строки Pi + подпись «(это ...)»); ожидаемое - из таблицы run_pg1f.py."""
    over = over or {}
    lines = ['PF_HOST bumblebee-e6b1']
    if 'dr' not in drop:
        lines.append('PF_FILE dr %s %s 644  (это %s)' % (DR_REL, dr, pf.name_of(dr)))
    for key, rel, sha in pf.CTX:
        if key not in drop:
            lines.append('PF_FILE %s %s %s 644  (это %s)' % (key, rel, over.get(key, sha), pf.name_of(over.get(key, sha))))
    lines += ['PF_FILE ad bench_ws/r2j/install/bumblebee/lib/bumblebee/aruco_detect.py 5eb50c0792d24032e7adcd457a760bf950981ad50b7223de10d78eedcd46756e 755  (это чужое)',
              'PF_SVC bumblebee ' + svc, 'PF_SVC wifi-manager active', 'PF_SVC notify-manager active', 'PF_SVC led-default inactive', 'PF_STACK  1896 1899',
              'PF_PKGPREFIX ' + (pf.PKGPREFIX if prefix is None else prefix), 'PF_BBM opt=yes service=active']
    lines += list(extra)
    if done:
        lines.append('BB_PG1_CHECK_DONE')
    return '\n'.join(lines) + '\n'


class Kit:
    """Подставной набор: окна во временной папке (с пробелом в пути, как у проекта)."""

    def __init__(self):
        self.td = tempfile.mkdtemp(prefix='proverka test ')
        self.out = os.path.join(self.td, 'out')
        os.makedirs(self.out)
        self.items = []
        self.node = {}
        self.bbm = []
        self.said = []
        self.n = 0

    def window(self, name, first, body, shebang='#!/bin/zsh'):
        rel = 'd%s/%s_okno.command' % (name, name)
        p = os.path.join(self.td, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(shebang + '\n' + first + '\n' + body + '\n')
        return rel

    def add(self, num, body, kind='code', first=RO, shebang='#!/bin/zsh'):
        self.items.append((num, 'шаг ' + num, self.window(num, first, body, shebang), kind))
        return os.path.join(self.td, 'mark_' + num)

    def mark(self, num):
        return os.path.join(self.td, 'mark_' + num)

    def text(self, text):
        """Файл с готовым выводом; тело окна - cat этого файла."""
        self.n += 1
        p = os.path.join(self.td, 'text_%02d.txt' % self.n)
        with open(p, 'w', encoding='utf-8', newline='') as f:
            f.write(text)
        return 'cat "%s"' % p

    def add_node(self):
        """Шаг узла: два окна (94 для pg1e, 94f для pg1f), каждое оставляет свою метку."""
        for g, num in (('pg1e', '94'), ('pg1f', '94f'), ('pg1g', '94g'), ('pg1h', '94h'), ('pg1i', '94i')):
            self.node[g] = (num, self.window(num, RO, 'touch "%s"; echo "ИТОГ: узел %s"; exit 0' % (self.mark(num), num)))
        self.items.append(('94', 'узел', '', 'node'))

    def add_bbm(self, *bodies):
        """15.12: шаг 60 по списку пакетов: окно на каждую версию (0.3.0, 0.3.1, ...), каждое оставляет метку bbm<i>."""
        vers = ['0.3.0', '0.3.1', '0.3.2']
        for i, body in enumerate(bodies):
            rel = self.window('60v%d' % i, RO, 'touch "%s"\n%s' % (self.mark('bbm%d' % i), body))
            self.bbm.append((vers[i], rel))
        self.items.append(('60', 'сервер заданий', '', 'bbm'))

    def run(self, timeout_s=30, drain_s=5):
        return rp.run_items(self.td, self.items, self.out, self.said.append, timeout_s, node=self.node, drain_s=drain_s, bbm=self.bbm)


def rd(p):
    with open(p, encoding='utf-8') as f:
        return f.read()


def final(rows):
    said = []
    code = rp.report(rows, said.append)
    return code, '\n'.join(said)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def wait_dead(pid, s=6.0):
    t = time.time()
    while time.time() - t < s:
        if not alive(pid):
            return True
        time.sleep(0.1)
    return not alive(pid)


def kill_left(pids):
    """уборка после теста: что осталось от подставного окна - остановить (чтобы при упавшем тесте ничего не висело в фоне)"""
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def pids_of(p):
    try:
        return [int(x) for x in rd(p).split()]
    except (OSError, ValueError):
        return []


def wait_file(p, s=10.0):
    t = time.time()
    while time.time() - t < s:
        if os.path.exists(p) and os.path.getsize(p) > 0:
            return True
        time.sleep(0.05)
    return False


class A_Kinds(unittest.TestCase):

    def test_code_step_is_norm_and_read_step_is_only_read(self):
        k = Kit()
        m1 = k.add('83', 'touch "%s"; echo "ИТОГ: строка на месте"; exit 0' % k.mark('83'), 'code')
        k.add('90', 'echo "RC_LAST chancount=16 rssi=255 ch1-8=0,0,0,0,0,0,0,0"; exit 0', 'read')
        rows = k.run()
        self.assertEqual([(r.num, r.state, r.verdict) for r in rows], [('83', 'norm', 'в норме'), ('90', 'read', 'прочитано (без оценки)')])
        self.assertTrue(os.path.exists(m1))
        self.assertIn('ИТОГ: строка на месте', rows[0].lines)
        self.assertIn('пульт: выключен или не привязан (каналы 0)', rows[1].lines)
        code, t = final(rows)
        self.assertEqual(code, 0)
        self.assertIn('ИТОГ ПРОВЕРКИ ДРОНА: ВСЁ В НОРМЕ. Оценено и в норме: 83 (1). Только прочитано, без оценки: 90 (1).', t)
        self.assertIn('  ✓ 83 шаг 83: в норме', t)
        self.assertIn('  • 90 шаг 90: прочитано (без оценки)', t)
        self.assertEqual(sorted(os.listdir(k.out)), ['83_83_okno.command.txt', '90_90_okno.command.txt'])

    def test_read_only_steps_alone_are_not_all_ok(self):
        """Б-С1: код 0 у окна, которое только читает, не даёт «в норме»; без единого оценённого шага итог - не «всё в норме»."""
        k = Kit()
        k.add('90', 'exit 0', 'read')
        k.add('95', 'exit 0', 'read')
        rows = k.run()
        self.assertEqual([r.state for r in rows], ['read', 'read'])
        self.assertNotIn('в норме', ' '.join(r.verdict for r in rows))
        code, t = final(rows)
        self.assertEqual(code, 5)
        self.assertIn('НЕ ВСЁ В НОРМЕ - нет ни одного оценённого шага', t)
        self.assertNotIn('ИТОГ ПРОВЕРКИ ДРОНА: ВСЁ В НОРМЕ', t)
        self.assertEqual(final([])[0], 5)

    def test_codes_are_not_hidden(self):
        for kind in ('code', 'read', 'guard', 'bbm'):
            k = Kit()
            k.add('83', 'exit 0', 'code')
            k.add('94', 'echo "  НЕ ТАК: rate_hz 6.2 (ждали 8-12)"; exit 5', kind)
            k.add('60', 'echo "СТОП: не прочитано"; exit 4', kind)
            k.add('91', 'exit 7', kind)
            k.add('95', 'kill -9 $$', kind)
            rows = k.run()
            self.assertEqual([(r.num, r.state) for r in rows], [('83', 'norm'), ('94', 'bad'), ('60', 'bad'), ('91', 'bad'), ('95', 'bad')], kind)
            self.assertEqual([r.verdict for r in rows[1:]], ['НЕ ТАК', 'ОТКАЗ, не прочитано', 'ОШИБКА, код 7', 'ОШИБКА, код -9'], kind)
            self.assertIn('НЕ ТАК: rate_hz 6.2 (ждали 8-12)', rows[1].lines)
            code, t = final(rows)
            self.assertEqual(code, 5)
            self.assertIn('ИТОГ ПРОВЕРКИ ДРОНА: НЕ ВСЁ В НОРМЕ - 94, 60, 91, 95 (4). Оценено и в норме: 83 (1). Только прочитано, без оценки: нет.', t)
            self.assertNotIn('ИТОГ ПРОВЕРКИ ДРОНА: ВСЁ В НОРМЕ', t)

    def test_final_line_names_judged_and_read_steps(self):
        k = Kit()
        k.add('83', 'exit 0', 'code')
        k.add('91f', k.text(guard_out(PG1F)), 'guard')
        k.add_node()
        k.add('90', 'exit 0', 'read')
        k.add('95', k.text(R95), 'read')
        k.add('60', k.text(BBM_REAL), 'bbm')
        rows = k.run()
        self.assertEqual([(r.num, r.state) for r in rows], [('83', 'norm'), ('91f', 'norm'), ('94f', 'norm'), ('90', 'read'), ('95', 'read'), ('60', 'norm')])
        code, t = final(rows)
        self.assertEqual(code, 0)
        self.assertIn('ИТОГ ПРОВЕРКИ ДРОНА: ВСЁ В НОРМЕ. Оценено и в норме: 83, 91f, 94f, 60 (4). Только прочитано, без оценки: 90, 95 (2). На дроне ничего не менялось.', t)

    def test_one_bad_step_spoils_the_total(self):
        for bad_kind, body in (('read', 'exit 4'), ('bbm', 'echo "  Сервер заданий на дроне: НЕ СТОИТ.  Файлы: same=0 have=0 total=21 files_in_opt=0"; exit 0')):
            k = Kit()
            k.add('83', 'exit 0', 'code')
            k.add('90', body, bad_kind)
            rows = k.run()
            self.assertEqual(rows[1].state, 'bad', bad_kind)
            self.assertEqual(final(rows)[0], 5, bad_kind)

    def test_unknown_kind_is_never_norm(self):
        k = Kit()
        k.add('83', 'exit 0', 'чтото')
        rows = k.run()
        self.assertEqual(rows[0].state, 'bad')
        self.assertIn('неизвестный вид шага', rows[0].verdict)

    def test_notes_90_95(self):
        self.assertEqual(rp.notes('90', 'RC_LAST chancount=16 rssi=90 ch1-8=1500,1500,1000,1500,1000,1000,1500,1000\n'),
                         ['пульт: на связи (каналы 1500,1500,1000,1500,1000,1000,1500,1000)'])
        self.assertEqual(rp.notes('90', 'RC_LAST none\n'), ['пульт: сообщений нет'])
        self.assertEqual(rp.notes('95', R95), ['дальномер на входе Pi 10,00 Гц; floor_frame считает 10,00 Гц (статус 10,02 Гц); пакетов автопилота: получено 6675, пропущено 0',
                                               'процессор Pi свободен на 11,5 %'])
        self.assertEqual(rp.notes('95', 'FLOOR_RATES_DONE\n'),
                         ['дальномер на входе Pi нет данных Гц; floor_frame считает нет данных Гц (статус нет данных Гц); пакетов автопилота: нет данных'])
        k = Kit()
        k.add('95', k.text(R95 + 'ИТОГ (только цифры, без вывода о причине):\n  ВНИМАНИЕ: дальномера на входе нет или служба не active - цифры выше не годятся для разбора.\n'), 'read')
        rows = k.run()
        self.assertEqual(rows[0].state, 'read')                      # порогов для 95 нет: «прочитано», но предупреждение окна показано первым
        self.assertEqual(rows[0].lines[0], 'ВНИМАНИЕ: дальномера на входе нет или служба не active - цифры выше не годятся для разбора.')
        self.assertIn('пропущено 0', rows[0].lines[2])


class B_Guard(unittest.TestCase):

    def test_table_comes_from_run_pg1f_and_is_what_the_task_says(self):
        try:
            t = rp.guard_table()
        except ValueError as e:
            self.fail('таблица не принята: ' + str(e))
        self.assertEqual((t['pg1e'], t['pg1f'], t['pg1g'], t['pg1h']), (PG1E, PG1F, PG1G, PG1H))
        self.assertEqual((rp.pgh.SHA['drone_old'], rp.pgh.SHA['drone_new']), (PG1G, PG1H))      # pg1h ставится поверх pg1g
        self.assertEqual((t['pg1i'], rp.pgi.SHA['drone_old'], rp.pgi.SHA['drone_new']), (PG1I, PG1G, PG1I))      # 17.12: pg1i тоже поверх pg1g (pg1h не ставился)
        self.assertEqual((t['pg1e'], t['pg1f']), (pf.SHA['drone_old'], pf.SHA['drone_new']))
        self.assertEqual(t['dr_rel'], DR_REL)
        self.assertEqual(t['ctx'], [tuple(c) for c in pf.CTX])
        self.assertEqual(len(t['ctx']), 7)
        self.assertEqual(t['prefix'], '/home/lb/bench_ws/r2j/install/bumblebee')
        src = rd(os.path.join(ROOT, 'proverka', 'run_proverka.py'))
        self.assertNotRegex(src, r'[0-9a-f]{64}')                    # суммы в кнопке руками не повторены
        self.assertEqual([i[2] for i in rp.ITEMS if i[3] == 'guard'], ['pg1f_drone/91f_sverka_pg1f_e6b1.command'])

    def test_broken_table_is_refused(self):
        keep = (pf.CTX, pf.SHA)
        try:
            pf.CTX = pf.CTX[:5]
            self.assertRaises(ValueError, rp.guard_table)
            self.assertEqual(rp.judge_guard(guard_out(PG1F))[:2], (False, None))
            pf.CTX = keep[0]
            pf.SHA = dict(keep[1], drone_new=keep[1]['drone_old'])
            self.assertRaises(ValueError, rp.guard_table)
            pf.SHA = dict(keep[1], drone_new='cead4e98')
            self.assertRaises(ValueError, rp.guard_table)
            pf.SHA = keep[1]
            kg = rp.pgg.SHA
            try:
                rp.pgg.SHA = dict(kg, drone_old=PG1E)      # 05.12: pg1g ставится только поверх pg1f
                self.assertRaises(ValueError, rp.guard_table)
            finally:
                rp.pgg.SHA = kg
            kh = rp.pgh.SHA
            try:
                rp.pgh.SHA = dict(kh, drone_old=PG1F)      # 15.12: pg1h ставится только поверх pg1g
                self.assertRaises(ValueError, rp.guard_table)
                rp.pgh.SHA = dict(kh, drone_new=PG1G)      # pg1h не может совпасть с прежним сторожем
                self.assertRaises(ValueError, rp.guard_table)
                rp.pgh.SHA = dict(kh, drone_new='ebf11068')
                self.assertRaises(ValueError, rp.guard_table)
            finally:
                rp.pgh.SHA = kh
            ki = rp.pgi.SHA
            try:
                rp.pgi.SHA = dict(ki, drone_old=PG1H)      # 17.12: pg1i ставится только поверх pg1g
                self.assertRaises(ValueError, rp.guard_table)
                rp.pgi.SHA = dict(ki, drone_new=PG1H)      # pg1i не может совпасть с прежним сторожем
                self.assertRaises(ValueError, rp.guard_table)
                rp.pgi.SHA = dict(ki, drone_new='edc2c854')
                self.assertRaises(ValueError, rp.guard_table)
            finally:
                rp.pgi.SHA = ki
        finally:
            pf.CTX, pf.SHA = keep
        self.assertEqual(rp.judge_guard(guard_out(PG1F))[:2], (True, 'pg1f'))

    def test_led_idle_notify_manager_is_accepted(self):
        """05.12: место nm (notify_manager.py) годится и как в проекте, и как led_idle; любое другое - не так"""
        NEW = 'fcdbff2e0ae04796cbc0592a6e85ed068c1ae07ba3a9111bb3b9196c6777d5a3'
        self.assertEqual(rp.judge_guard(guard_out(PG1G, over={'nm': NEW})), (True, 'pg1g', []))
        ok, g, why = rp.judge_guard(guard_out(PG1G, over={'nm': PG1F}))
        self.assertEqual((ok, g), (False, 'pg1g'))
        self.assertTrue(any('notify_manager.py' in w for w in why), why)
        ok, g, why = rp.judge_guard(guard_out(PG1G, over={'wm': NEW}))      # led_idle только на месте nm
        self.assertFalse(ok)

    def test_good_pg1e_and_pg1f(self):
        self.assertEqual(rp.judge_guard(guard_out(PG1E)), (True, 'pg1e', []))
        self.assertEqual(rp.judge_guard(guard_out(PG1F)), (True, 'pg1f', []))
        self.assertEqual(rp.judge_guard(guard_out(PG1G)), (True, 'pg1g', []))
        self.assertEqual(rp.judge_guard(guard_out(PG1H)), (True, 'pg1h', []))
        NEW = 'fcdbff2e0ae04796cbc0592a6e85ed068c1ae07ba3a9111bb3b9196c6777d5a3'      # pg1h стоит вместе с led_idle
        self.assertEqual(rp.judge_guard(guard_out(PG1H, over={'nm': NEW})), (True, 'pg1h', []))
        self.assertEqual(rp.judge_guard(guard_out(PG1I)), (True, 'pg1i', []))
        self.assertEqual(rp.judge_guard(guard_out(PG1I, over={'nm': NEW})), (True, 'pg1i', []))
        for dr, name in ((PG1E, 'pg1e'), (PG1F, 'pg1f'), (PG1G, 'pg1g'), (PG1H, 'pg1h'), (PG1I, 'pg1i')):
            k = Kit()
            k.add('91f', k.text(guard_out(dr)), 'guard')
            rows = k.run()
            self.assertEqual((rows[0].state, rows[0].verdict), ('norm', 'в норме (сторож ' + name + ')'))

    def test_foreign_drone_py(self):
        for dr in (FOREIGN, '1' * 64, 'MISSING', 'SYMLINK'):
            ok, guard, why = rp.judge_guard(guard_out(dr))
            self.assertEqual((ok, guard), (False, None), dr)
            self.assertEqual(why, ['drone.py не pg1e, не pg1f, не pg1g, не pg1h и не pg1i: на дроне ' + dr])
        k = Kit()
        k.add('91f', k.text(guard_out(FOREIGN)), 'guard')
        rows = k.run()
        self.assertEqual((rows[0].state, rows[0].verdict), ('bad', 'НЕ ТАК (сторож не опознан)'))
        self.assertEqual(rows[0].lines[0], 'НЕ ТАК: drone.py не pg1e, не pg1f, не pg1g, не pg1h и не pg1i: на дроне ' + FOREIGN)
        self.assertEqual(final(rows)[0], 5)

    def test_each_of_7_places_is_checked(self):
        self.assertEqual([c[0] for c in pf.CTX], ['ls', 'li', 'fs', 'fi', 'cm', 'nm', 'wm'])
        for key, rel, sha in pf.CTX:
            ok, guard, why = rp.judge_guard(guard_out(PG1F, over={key: '0' * 64}))
            self.assertEqual((ok, guard), (False, 'pg1f'), key)                 # сторож опознан, но место другое - «не так»
            self.assertEqual(why, ['файл ' + rel + ': на дроне ' + '0' * 64 + ', ждали ' + sha])
            ok, guard, why = rp.judge_guard(guard_out(PG1E, drop=(key,)))
            self.assertEqual((ok, guard), (False, 'pg1e'), key)
            self.assertEqual(why, ['строка PF_FILE ' + key + ' (' + rel + ') встречается 0 раз, ждали 1'])
            ok, guard, why = rp.judge_guard(guard_out(PG1F, over={key: 'MISSING'}))
            self.assertFalse(ok, key)

    def test_prefix_service_and_done_line(self):
        ok, guard, why = rp.judge_guard(guard_out(PG1F, prefix='/home/lb/ros2_ws/install/bumblebee'))
        self.assertEqual((ok, guard, why), (False, 'pg1f', ['пакет bumblebee не из оверлея r2j: /home/lb/ros2_ws/install/bumblebee']))
        self.assertFalse(rp.judge_guard(guard_out(PG1F, prefix='нет ответа'))[0])
        for svc in ('inactive', 'failed', 'activating', ''):
            ok, guard, why = rp.judge_guard(guard_out(PG1E, svc=svc))
            self.assertEqual((ok, guard), (False, 'pg1e'), svc)
            self.assertEqual(why, ['служба bumblebee не active: ' + (svc or 'нет ответа')])
        ok, guard, why = rp.judge_guard(guard_out(PG1F, done=False))
        self.assertEqual((ok, guard, why), (False, None, ['сверка не дошла до конца (нет строки BB_PG1_CHECK_DONE)']))
        self.assertEqual(rp.judge_guard('')[:2], (False, None))

    def test_duplicate_and_wrong_path_lines(self):
        ok, guard, why = rp.judge_guard(guard_out(PG1E, extra=['PF_FILE dr %s %s 644' % (DR_REL, PG1F)]))
        self.assertEqual((ok, guard), (False, None))                             # две строки про drone.py: сторож не называем
        self.assertIn('встречается 2 раз, ждали 1', why[0])
        ok, guard, why = rp.judge_guard(guard_out(PG1F, drop=('dr',), extra=['PF_FILE dr home/other/drone.py %s 644' % PG1F]))
        self.assertEqual((ok, guard), (False, None))
        self.assertIn('про другой файл', why[0])
        self.assertFalse(rp.judge_guard(guard_out(PG1F, extra=['PF_PKGPREFIX /x']))[0])
        self.assertFalse(rp.judge_guard(guard_out(PG1F, extra=['PF_SVC bumblebee active']))[0])

    def test_on_text_of_the_real_91f_window(self):
        """Вывод настоящего run_pg1f.py check --from-raw (ответ Pi из файла, к дрону не идёт): кнопка судит его, а не код 0."""
        cases = [('good pg1f', guard_out(PG1F), 'norm', 'в норме (сторож pg1f)'),
                 ('good pg1e', guard_out(PG1E), 'norm', 'в норме (сторож pg1e)'),
                 ('service file differs', guard_out(PG1F, over={'nm': '0' * 64}), 'bad', 'НЕ ТАК (сторож pg1f)'),
                 ('foreign drone.py', guard_out('1' * 64), 'bad', 'НЕ ТАК (сторож не опознан)'),
                 ('floor_hold not whole', guard_out(PG1F, over={'cm': '2' * 64}), 'bad', 'НЕ ТАК (сторож pg1f)')]
        for what, raw, state, verdict in cases:
            k = Kit()
            rawf = os.path.join(k.td, 'raw.txt')
            # в ответе Pi подписей «(это ...)» нет - их добавляет run_pg1f.py
            with open(rawf, 'w', encoding='utf-8') as f:
                f.write(re.sub(r'  \(это [^\n]*\)', '', raw))
            o = os.path.join(k.td, 'o')
            os.makedirs(o)
            k.add('91f', 'BB_KIT_OUT="%s" /usr/bin/python3 -I -B "%s" check --from-raw "%s"\nexit $?'
                  % (o, os.path.join(ROOT, 'pg1f_drone', 'run_pg1f.py'), rawf), 'guard')
            rows = k.run()
            win = rd(os.path.join(k.out, '91f_91f_okno.command.txt'))
            self.assertIn('ТЕСТ НА МАКЕ: вывод Pi читается из файла', win, what)
            self.assertIn('ИТОГ СВЕРКИ:', win, what)                              # окно дошло до своего итога и вышло с кодом 0
            self.assertEqual((rows[0].state, rows[0].verdict), (state, verdict), what)
            self.assertEqual(final(rows)[0], 0 if state == 'norm' else 5, what)


class C_Node(unittest.TestCase):

    def run_with(self, text=None, body=None):
        k = Kit()
        k.add('91f', k.text(text) if text is not None else body, 'guard')
        k.add_node()
        return k, k.run()

    def test_pg1e_runs_94_and_pg1f_runs_94f(self):
        for dr, num, other in ((PG1E, '94', '94f'), (PG1F, '94f', '94g'), (PG1G, '94g', '94h'), (PG1H, '94h', '94i'), (PG1I, '94i', '94h')):
            k, rows = self.run_with(guard_out(dr))
            self.assertEqual((rows[1].num, rows[1].state, rows[1].verdict), (num, 'norm', 'в норме'))
            self.assertTrue(os.path.exists(k.mark(num)))
            self.assertFalse(os.path.exists(k.mark(other)))
            self.assertEqual([n for n in ('94', '94f', '94g', '94h', '94i') if n != num and os.path.exists(k.mark(n))], [])      # 17.12: ни одно другое окно узла
            self.assertIn('ИТОГ: узел ' + num, rows[1].lines)
            self.assertEqual(final(rows)[0], 0)

    def test_unknown_guard_runs_no_node_window(self):
        cases = [(guard_out(FOREIGN), None), (guard_out(PG1F, done=False), None), (None, 'exit 4'), (None, 'exit 0'),
                 (None, 'echo "PF_FILE dr %s %s 644"; exit 5' % (DR_REL, PG1F)),
                 (guard_out(PG1E, extra=['PF_FILE dr %s %s 644' % (DR_REL, PG1F)]), None)]
        for text, body in cases:
            k, rows = self.run_with(text, body)
            body = body or text
            self.assertEqual((rows[1].state, rows[1].verdict), ('bad', 'НЕ ЗАПУЩЕН: неизвестно, какой сторож стоит'), body)
            self.assertFalse(any(os.path.exists(k.mark(n)) for n in ('94', '94f', '94g', '94h', '94i')), body)
            code, t = final(rows)
            self.assertEqual(code, 5)
            self.assertIn('✗ 94 узел: НЕ ЗАПУЩЕН: неизвестно, какой сторож стоит', t)

    def test_node_without_guard_step_is_not_run(self):
        k = Kit()
        k.add_node()
        rows = k.run()
        self.assertEqual(rows[0].state, 'bad')
        self.assertIn('НЕ ЗАПУЩЕН', rows[0].verdict)
        self.assertEqual(rows[0].lines, ['шаг сверки сторожа перед этим шагом не выполнялся'])
        self.assertFalse(os.path.exists(k.mark('94')) or os.path.exists(k.mark('94f')))

    def test_guard_known_but_state_bad_still_picks_node_by_sha(self):
        k, rows = self.run_with(guard_out(PG1F, svc='inactive'))
        self.assertEqual((rows[0].state, rows[0].verdict), ('bad', 'НЕ ТАК (сторож pg1f)'))
        self.assertEqual(rows[1].num, '94f')
        self.assertTrue(os.path.exists(k.mark('94f')))
        self.assertEqual(final(rows)[0], 5)

    def test_real_plan(self):
        self.assertEqual(rp.NODE, {'pg1e': ('94', 'pg1_drone/94_sostoyanie_uzla_pg1_e6b1.command'),
                                   'pg1f': ('94f', 'pg1f_drone/94f_sostoyanie_uzla_pg1f_e6b1.command'),
                                   'pg1g': ('94g', 'pg1g_drone/94g_sostoyanie_uzla_pg1g_e6b1.command'),
                                   'pg1h': ('94h', 'pg1h_drone/94h_sostoyanie_uzla_pg1h_e6b1.command'),
                                   'pg1i': ('94i', 'pg1i_drone/94i_sostoyanie_uzla_pg1i_e6b1.command')})
        self.assertEqual([(i[0], i[3]) for i in rp.ITEMS], [('83', 'code'), ('91f', 'guard'), ('94', 'node'), ('90', 'read'), ('95', 'read'), ('60', 'bbm')])
        self.assertEqual([i[2] for i in rp.ITEMS], ['hb4/83_proverka_hb4_e6b1.command', 'pg1f_drone/91f_sverka_pg1f_e6b1.command', '',
                                                    'pg1_chtenie/90_chastoty_e6b1.command', 'diag_floor/95_chastota_floor_e6b1.command', ''])
        self.assertEqual(rp.BBM, [('0.3.0', 'bb_mission/60_sverka_bb_mission_e6b1.command'),
                                  ('0.3.1', 'bb_mission_031/60_sverka_bb_mission_031_e6b1.command')])
        # окно 94 ждёт pg1e, окно 94f ждёт pg1f - по их собственным программам
        self.assertIn("bad.append('drone.py не pg1f (на дроне: '", rd(os.path.join(ROOT, 'pg1f_drone', 'run_pg1f.py')))
        self.assertIn("bad.append('drone.py не pg1e (сторож)')", rd(os.path.join(ROOT, 'pg1_drone', 'run_pg1.py')))
        self.assertIn("bad.append('drone.py не pg1g (на дроне: '", rd(os.path.join(ROOT, 'pg1g_drone', 'run_pg1g.py')))
        self.assertIn("bad.append('drone.py не pg1h (на дроне: '", rd(os.path.join(ROOT, 'pg1h_drone', 'run_pg1h.py')))
        self.assertIn("bad.append('drone.py не pg1i (на дроне: '", rd(os.path.join(ROOT, 'pg1i_drone', 'run_pg1i.py')))
        for g, (num, rel) in rp.NODE.items():
            body = rd(os.path.join(ROOT, rel))
            self.assertRegex(body, r'(?m)^/usr/bin/python3 -I run_pg1%s\.py node$' % {'pg1e': '', 'pg1f': 'f', 'pg1g': 'g', 'pg1h': 'h', 'pg1i': 'i'}[g])
        for ver, rel in rp.BBM:      # окно 60 каждой версии зовёт свой run_bb_mission.py в режиме check, и его пакет - этой версии
            body = rd(os.path.join(ROOT, rel))
            self.assertRegex(body, r'(?m)^/usr/bin/python3 -I run_bb_mission\.py check$', rel)
            self.assertIn('сервер заданий bb_mission ' + ver + ' ', body.split('\n')[1], rel)
            self.assertIn("PKG_NAME = 'drone_pkg_bb_mission_%s_" % ver.replace('.', ''), rd(os.path.join(ROOT, os.path.dirname(rel), 'run_bb_mission.py')), rel)


class D_Bbm(unittest.TestCase):

    def test_real_lines_are_norm(self):
        self.assertEqual(rp.judge_bbm(BBM_REAL), (True, []))
        k = Kit()
        k.add('60', k.text(BBM_REAL), 'bbm')
        rows = k.run()
        self.assertEqual((rows[0].state, rows[0].verdict, rows[0].lines), ('norm', 'в норме', []))

    def test_each_condition(self):
        srv = '  Сервер заданий на дроне: СТОИТ, все файлы равны пакету.  Файлы: same=21 have=21 total=21 files_in_opt=18\n'
        un = '  Службы: active=active enabled=enabled | дверь песочницы: active=active enabled=enabled\n'
        ar = '  Дрон: взведён=false; система: os=24.04\n'
        self.assertEqual(rp.judge_bbm(srv + un + ar), (True, []))
        bad = [('  Сервер заданий на дроне: НЕ СТОИТ.  Файлы: same=0 have=0 total=21 files_in_opt=0\n' + un + ar, 'сервер заданий: НЕ СТОИТ.'),
               ('  Сервер заданий на дроне: СТОИТ ДРУГОЕ или не всё (строки BBM_FILE в журнале).  Файлы: same=20 have=21 total=21 files_in_opt=18\n' + un + ar,
                'сервер заданий: СТОИТ ДРУГОЕ'),
               ('  Сервер заданий на дроне: СТОИТ, все файлы равны пакету.  Файлы: same=20 have=21 total=21 files_in_opt=18\n' + un + ar, 'сервер заданий: СТОИТ, все'),
               ('  Сервер заданий на дроне: СТОИТ, все файлы равны пакету.  Файлы: same=0 have=0 total=0 files_in_opt=0\n' + un + ar, 'сервер заданий: СТОИТ, все'),
               ('  Сервер заданий на дроне: СТОИТ, все файлы равны пакету.  Файлы: \n' + un + ar, 'сервер заданий: СТОИТ, все'),
               (srv + '  Службы: active=inactive enabled=enabled | дверь песочницы: active=active enabled=enabled\n' + ar, 'службы не обе active и enabled'),
               (srv + '  Службы: active=active enabled=enabled | дверь песочницы: active=active enabled=disabled\n' + ar, 'службы не обе active и enabled'),
               (srv + '  Службы: active=active enabled=enabled | дверь песочницы: \n' + ar, 'службы не обе active и enabled'),
               (srv + un + '  Дрон: взведён=true; система: os=24.04\n', 'взведён=true (ждали false)'),
               (srv + un + '  Дрон: взведён=unknown; система: os=24.04\n', 'взведён=unknown (ждали false)'),
               (srv + un + '  Дрон: взведён=; система: os=24.04\n', 'взведён=пусто (ждали false)'),
               (un + ar, 'строка «Сервер заданий на дроне» встречается 0 раз, ждали 1'),
               (srv + ar, 'строка «Службы» встречается 0 раз, ждали 1'),
               (srv + un, 'строка «Дрон: взведён=» встречается 0 раз, ждали 1'),
               (srv + srv + un + ar, 'строка «Сервер заданий на дроне» встречается 2 раз, ждали 1'),
               (srv + un + ar + '  Дрон: взведён=true; система: x\n', 'строка «Дрон: взведён=» встречается 2 раз, ждали 1'),
               ('  Сверка не дошла до конца (код ssh 0). Подробности в журнале.\n', 'встречается 0 раз'),
               ('', 'встречается 0 раз')]
        for text, want in bad:
            ok, why = rp.judge_bbm(text)
            self.assertFalse(ok, text)
            self.assertTrue(any(want in w for w in why), (text, why))
        k = Kit()
        k.add('60', k.text(bad[8][0]), 'bbm')
        rows = k.run()
        self.assertEqual((rows[0].state, rows[0].verdict), ('bad', 'НЕ ТАК'))
        self.assertEqual(rows[0].lines, ['НЕ ТАК: взведён=true (ждали false)'])

    def test_anchors_in_run_bb_mission(self):
        """Тексты, по которым судит кнопка, - те, что печатает run_bb_mission.py в режиме check (файл только читается)."""
        src = rd(os.path.join(ROOT, 'bb_mission', 'run_bb_mission.py'))
        for a in ("'installed_same': 'СТОИТ, все файлы равны пакету'",
                  "say('  Сервер заданий на дроне: ' + STATE_TEXT[r['State']] + '.  Файлы: ' + bbm_line(raw, 'BBM_FILES'))",
                  "say('  Службы: ' + bbm_line(raw, 'BBM_UNIT bb-mission.service') + ' | дверь песочницы: ' + bbm_line(raw, 'BBM_UNIT bb-mission-student.socket'))",
                  "say('  Дрон: взведён=' + bbm_line(raw, 'BBM_ARMED') + '; система: ' + bbm_line(raw, 'BBM_SYS'))"):
            self.assertEqual(src.count(a), 1, a)
        pi = os.path.join(LOCAL, 'drone_pkg_bb_mission_030_e6b1_mac_20261204', 'pi', 'bbm_check.sh')
        self.assertTrue(os.path.isfile(pi), 'нет проекта рядом: задайте BB_TEST_LOCAL')
        sh = rd(pi)
        self.assertIn('echo "BBM_FILES same=$same have=$have total=$total files_in_opt=$extra"', sh)
        self.assertIn('echo "BBM_UNIT $u active=$(systemctl is-active "$u" 2> /dev/null) enabled=$(systemctl is-enabled "$u" 2> /dev/null)"', sh)
        self.assertIn('echo "BBM_ARMED $a"', sh)


class D2_BbmVersions(unittest.TestCase):
    """15.12: шаг 60 по списку пакетов (0.3.0, потом 0.3.1). К следующему - только после «СТОИТ ДРУГОЕ или не всё»; в итоге названо, что стоит."""
    OTHER = ('  Сервер заданий на дроне: СТОИТ ДРУГОЕ или не всё (строки BBM_FILE в журнале).  Файлы: same=18 have=21 total=21 files_in_opt=18\n'
             '  Службы: active=active enabled=enabled | дверь песочницы: active=active enabled=enabled\n'
             '  Дрон: взведён=false; система: os=24.04\n')
    NOT = '  Сервер заданий на дроне: НЕ СТОИТ.  Файлы: same=0 have=0 total=21 files_in_opt=0\n'

    def go(self, *bodies):
        k = Kit()
        k.add_bbm(*[(k.text(b[0]) + '\nexit %d' % b[1]) if isinstance(b, tuple) else b for b in bodies])
        rows = k.run()
        self.assertEqual(len(rows), 1)
        return k, rows[0], [os.path.exists(k.mark('bbm%d' % i)) for i in range(len(bodies))]

    def test_old_package_same_new_is_not_run(self):
        k, r, ran = self.go((BBM_REAL, 0), (BBM_REAL, 0))
        self.assertEqual((r.num, r.state, r.verdict, r.lines), ('60', 'norm', 'в норме (стоит bb_mission 0.3.0)', []))
        self.assertEqual(ran, [True, False])
        self.assertEqual(final([r])[0], 0)

    def test_other_then_new_package_same(self):
        k, r, ran = self.go((self.OTHER, 0), (BBM_REAL, 0))
        self.assertEqual((r.num, r.state, r.verdict), ('60', 'norm', 'в норме (стоит bb_mission 0.3.1)'))
        self.assertEqual(r.lines, ['К СВЕДЕНИЮ: с пакетом bb_mission 0.3.0 не совпало (на дроне СТОИТ ДРУГОЕ или не всё) - сверяю со следующим'])
        self.assertEqual(ran, [True, True])
        self.assertEqual(sorted(os.listdir(k.out)), ['60_60v0_okno.command.txt', '60_60v1_okno.command.txt'])      # оба вывода сохранены
        self.assertEqual(final([r])[0], 0)

    def test_new_package_same_but_new_state_bad(self):
        bad = BBM_REAL.replace('взведён=false', 'взведён=true')
        k, r, ran = self.go((self.OTHER, 0), (bad, 0))
        self.assertEqual((r.state, r.verdict), ('bad', 'НЕ ТАК (сверка с bb_mission 0.3.1)'))
        self.assertIn('НЕ ТАК: взведён=true (ждали false)', r.lines)
        self.assertEqual(final([r])[0], 5)

    def test_other_for_both_is_bad(self):
        k, r, ran = self.go((self.OTHER, 0), (self.OTHER, 0))
        self.assertEqual((r.state, r.verdict), ('bad', 'НЕ ТАК (сверка с bb_mission 0.3.1)'))
        self.assertEqual(r.lines[0], 'К СВЕДЕНИЮ: с пакетом bb_mission 0.3.0 не совпало (на дроне СТОИТ ДРУГОЕ или не всё) - сверяю со следующим')
        self.assertTrue(any(l.startswith('НЕ ТАК: сервер заданий: СТОИТ ДРУГОЕ') for l in r.lines), r.lines)
        self.assertEqual(final([r])[0], 5)

    def test_new_window_refuses(self):
        k, r, ran = self.go((self.OTHER, 0), ('  СТОП: нет файла bb_mission_031/gates/BB_MISSION_PACKAGE.txt\n', 4))
        self.assertEqual((r.state, r.verdict), ('bad', 'ОТКАЗ, не прочитано (сверка с bb_mission 0.3.1)'))
        self.assertEqual(final([r])[0], 5)

    def test_no_next_window_unless_other(self):
        """«не стоит», отказ, «не так», нет ответа, две строки сервера - к 0.3.1 не переходим"""
        cases = [((self.NOT, 0), 'НЕ ТАК (сверка с bb_mission 0.3.0)'),
                 ((self.OTHER, 4), 'ОТКАЗ, не прочитано (сверка с bb_mission 0.3.0)'),
                 ((self.OTHER, 5), 'НЕ ТАК (сверка с bb_mission 0.3.0)'),
                 ((self.OTHER, 3), 'ОШИБКА, код 3 (сверка с bb_mission 0.3.0)'),
                 ((self.OTHER + self.OTHER, 0), 'НЕ ТАК (сверка с bb_mission 0.3.0)'),
                 ((self.OTHER.replace('СТОИТ ДРУГОЕ или не всё ', 'СТОИТ ДРУГОЕ или не всёё '), 0), 'НЕ ТАК (сверка с bb_mission 0.3.0)'),
                 (('  Сверка не дошла до конца (код ssh 255). Подробности в журнале.\n', 4), 'ОТКАЗ, не прочитано (сверка с bb_mission 0.3.0)')]
        for first, verdict in cases:
            k, r, ran = self.go(first, (BBM_REAL, 0))
            self.assertEqual((r.state, r.verdict), ('bad', verdict), first)
            self.assertEqual(ran, [True, False], first)
            self.assertFalse(any(l.startswith('К СВЕДЕНИЮ: с пакетом') for l in r.lines), first)

    def test_last_package_other_is_final(self):
        k, r, ran = self.go((self.OTHER, 0))
        self.assertEqual((r.state, r.verdict), ('bad', 'НЕ ТАК (сверка с bb_mission 0.3.0)'))
        self.assertEqual(ran, [True])

    def test_refused_or_missing_window_in_the_list(self):
        k = Kit()
        k.add_bbm('exit 0')
        k.bbm.insert(0, ('0.3.0', 'd60/net.command'))
        rows = k.run()
        self.assertEqual((rows[0].state, rows[0].verdict), ('bad', 'НЕТ ФАЙЛА d60/net.command (сверка с bb_mission 0.3.0)'))
        self.assertFalse(os.path.exists(k.mark('bbm0')))
        k = Kit()
        k.add_bbm(k.text(self.OTHER))
        k.bbm.append(('0.3.1', k.window('60ch', CH, 'touch "%s"' % k.mark('ch'))))
        rows = k.run()
        self.assertEqual((rows[0].state, rows[0].verdict), ('bad', 'НЕ ЗАПУЩЕН: окно не проходит правило «ТОЛЬКО ЧТЕНИЕ» (сверка с bb_mission 0.3.1)'))
        self.assertFalse(os.path.exists(k.mark('ch')))

    def test_anchors_in_both_run_bb_mission(self):
        """«СТОИТ ДРУГОЕ или не всё» - текст STATE_TEXT обеих версий; строка сервера печатается так же"""
        for ver, rel in rp.BBM:
            src = rd(os.path.join(ROOT, os.path.dirname(rel), 'run_bb_mission.py'))
            self.assertEqual(src.count("'installed_other_or_partial': '" + rp.BBM_OTHER + " (строки BBM_FILE в журнале)'"), 1, rel)
            self.assertEqual(src.count("'installed_same': 'СТОИТ, все файлы равны пакету'"), 1, rel)
            self.assertEqual(src.count("say('  Сервер заданий на дроне: ' + STATE_TEXT[r['State']] + '.  Файлы: ' + bbm_line(raw, 'BBM_FILES'))"), 1, rel)
            self.assertEqual(src.count("say('  Дрон: взведён=' + bbm_line(raw, 'BBM_ARMED') + '; система: ' + bbm_line(raw, 'BBM_SYS'))"), 1, rel)
            self.assertRegex(src, r"(?m)^        verdict\('CHECK ' \+ r\['State'\]\)\n        say\('Готово \(файлы и службы дрона не менялись\)\. Журнал: ' \+ log\.path\)\n        return 0$")


class E_ReadOnlyRule(unittest.TestCase):

    def test_refused_windows_are_never_run(self):
        mark = [None]
        t = lambda: 'touch "%s"; exit 0' % mark[0]
        cases = [
            ('окно «меняет дрон»', CH, None, '#!/bin/zsh'),
            ('нет пометки', 'echo "что-то"', None, '#!/bin/zsh'),
            ('пометка в комментарии', '# ТОЛЬКО ЧТЕНИЕ', None, '#!/bin/zsh'),
            ('«НЕ ТОЛЬКО ЧТЕНИЕ»', 'echo "НЕ ТОЛЬКО ЧТЕНИЕ"', None, '#!/bin/zsh'),
            ('«ТОЛЬКО ЧТЕНИЕМ»', 'echo "ТОЛЬКО ЧТЕНИЕМ не обойтись"', None, '#!/bin/zsh'),
            ('bash', RO, None, '#!/bin/bash'),
            ('zsh -f', RO, None, '#!/bin/zsh -f'),
            ('пробел после #!/bin/zsh', RO, None, '#!/bin/zsh '),
            ('после echo ещё команда', RO + '; touch "MARK"', None, '#!/bin/zsh'),
            ('после echo ещё команда без кавычек', RO + '; exit 0', None, '#!/bin/zsh'),
            ('вторая строка не кончается кавычкой', 'echo "ТОЛЬКО ЧТЕНИЕ, x" ', None, '#!/bin/zsh'),
            ('нет закрывающей кавычки', 'echo "ТОЛЬКО ЧТЕНИЕ, x', None, '#!/bin/zsh'),
            ('подстановка команды во второй строке', 'echo "ТОЛЬКО ЧТЕНИЕ, $(touch MARK)"', None, '#!/bin/zsh'),
            ('обратные кавычки во второй строке', 'echo "ТОЛЬКО ЧТЕНИЕ, `touch MARK`"', None, '#!/bin/zsh'),
            ('обратная косая во второй строке', 'echo "ТОЛЬКО ЧТЕНИЕ, \\x"', None, '#!/bin/zsh'),
            ('обе пометки в одной строке', 'echo "ТОЛЬКО ЧТЕНИЕ: шутка. МЕНЯЕТ ДРОН"', None, '#!/bin/zsh'),
            ('пустая строка перед echo', '\n' + RO, None, '#!/bin/zsh'),
            ('пробел перед echo', ' ' + RO, None, '#!/bin/zsh'),
            ('латинские буквы в слове', 'echo "ТOЛЬКO ЧТЕНИЕ, x"', None, '#!/bin/zsh'),
            ('неразрывный пробел после слова', 'echo "ТОЛЬКО ЧТЕНИЕ' + chr(0xa0) + 'x"', None, '#!/bin/zsh'),
            ('ниже - вызов установки', RO, '/usr/bin/python3 -I run_pg1f.py install --safety SERVICE-PG1F', '#!/bin/zsh'),
            ('ниже - вызов отката', RO, '/usr/bin/python3 -I run_hb4.py rollback', '#!/bin/zsh'),
            ('ниже - проверка окна Терминала', RO, '[[ -t 0 && -t 1 ]] || exit 4', '#!/bin/zsh'),
            ('ниже - слово --safety', RO, 'X="--safety"', '#!/bin/zsh'),
            ('ниже - bb_tools', RO, '/usr/bin/python3 -I ../lib/bb_tools.py service stop', '#!/bin/zsh'),
        ]
        for what, first, extra, shebang in cases:
            k = Kit()
            mark[0] = k.mark('81')
            k.add('81', ((extra + '\n') if extra else '') + t(), 'code', first.replace('MARK', mark[0]), shebang)
            p = os.path.join(k.td, k.items[0][2])
            self.assertFalse(rp.is_read_only(p), what)
            rows = k.run()
            self.assertFalse(os.path.exists(mark[0]), what)
            self.assertEqual((rows[0].state, rows[0].verdict), ('bad', 'НЕ ЗАПУЩЕН: окно не проходит правило «ТОЛЬКО ЧТЕНИЕ»'), what)
            self.assertEqual(os.listdir(k.out), [], what)
            self.assertEqual(final(rows)[0], 5, what)

    def test_raw_bytes_and_links(self):
        k = Kit()
        mark = k.mark('x')
        body = 'touch "%s"\n' % mark

        def raw(name, data):
            p = os.path.join(k.td, name)
            with open(p, 'wb') as f:
                f.write(data)
            return p
        ro = raw('ro.command', ('#!/bin/zsh\n' + RO + '\nexit 0\n').encode('utf-8'))
        ch = raw('ch.command', ('#!/bin/zsh\n' + CH + '\n' + body).encode('utf-8'))
        self.assertTrue(rp.is_read_only(ro))
        self.assertFalse(rp.is_read_only(ch))
        self.assertFalse(rp.is_read_only(raw('crlf.command', ('#!/bin/zsh\r\n' + RO + '\r\n' + body).encode('utf-8'))))
        self.assertFalse(rp.is_read_only(raw('crlf2.command', ('#!/bin/zsh\n' + RO + '\r\n' + body).encode('utf-8'))))
        self.assertFalse(rp.is_read_only(raw('cr.command', ('#!/bin/zsh\r' + RO + '\r' + body).encode('utf-8'))))
        self.assertFalse(rp.is_read_only(raw('bom.command', b'\xef\xbb\xbf' + ('#!/bin/zsh\n' + RO + '\n').encode('utf-8'))))
        self.assertFalse(rp.is_read_only(raw('cp1251.command', b'#!/bin/zsh\necho "\xd2\xce\xcb\xdc\xca\xce \xd7\xd2\xc5\xcd\xc8\xc5, x"\n')))
        self.assertFalse(rp.is_read_only(raw('one_line.command', b'#!/bin/zsh')))
        self.assertFalse(rp.is_read_only(raw('empty.command', b'')))
        self.assertFalse(rp.is_read_only(os.path.join(k.td, 'net.command')))
        ln1 = os.path.join(k.td, 'link_ch.command')
        os.symlink(ch, ln1)
        self.assertFalse(rp.is_read_only(ln1))
        ln2 = os.path.join(k.td, 'link_ro.command')
        os.symlink(ro, ln2)
        self.assertTrue(rp.is_read_only(ln2))
        self.assertFalse(os.path.exists(mark))

    def test_real_kit_marks(self):
        """Настоящие окна набора (45): все, что может запустить кнопка, и остальные «ТОЛЬКО ЧТЕНИЕ» правило проходят;
        каждое окно «МЕНЯЕТ ДРОН» (22, в том числе 92h, 93h, 92i, 93i и 61, 62 пакета 0.3.1) - нет. Окна только читаются."""
        runs = [i[2] for i in rp.ITEMS if i[2]] + [v[1] for v in rp.NODE.values()] + [v[1] for v in rp.BBM]
        self.assertEqual(len(runs), 11)      # 83, 91f, 90, 95 + окна узла 94, 94f, 94g, 94h, 94i + 60 (0.3.0, 0.3.1)
        for rel in runs:
            self.assertTrue(rp.is_read_only(os.path.join(ROOT, rel)), rel)
        allw = sorted(glob.glob(os.path.join(ROOT, '*.command')) + glob.glob(os.path.join(ROOT, '*', '*.command')))
        self.assertEqual(len(allw), 45)      # + pg1g_drone/91g-94g, diag_watchdog/97 и led_drone/91l-93l (05.12); + bb_mission_031/60-62, pg1h_drone/91h-94h (15.12); + pg1i_drone/91i-94i (17.12)
        change, read = [], []
        for p in allw:
            l2 = rd(p).split('\n')[1]
            if l2.startswith('echo "МЕНЯЕТ ДРОН'):
                change.append(os.path.relpath(p, ROOT))
                self.assertFalse(rp.is_read_only(p), p)
            else:
                self.assertTrue(l2.startswith('echo "ТОЛЬКО ЧТЕНИЕ'), p)
                read.append(os.path.relpath(p, ROOT))
                self.assertTrue(rp.is_read_only(p), p)
        self.assertEqual(len(change), 22)
        self.assertEqual(len(read), 23)
        for rel in ('hb4/81_ustanovka_hb4_e6b1.command', 'hb4/82_otkat_hb4_e6b1.command', 'pg1_drone/92_ustanovka_pg1_e6b1.command',
                    'pg1_drone/93_otkat_pg1_e6b1.command', 'pg1f_drone/92f_ustanovka_pg1f_e6b1.command', 'pg1f_drone/93f_otkat_pg1f_e6b1.command',
                    'pg1g_drone/92g_ustanovka_pg1g_e6b1.command', 'pg1g_drone/93g_otkat_pg1g_e6b1.command',
                    'led_drone/92l_ustanovka_led_e6b1.command', 'led_drone/93l_otkat_led_e6b1.command',
                    'pg1h_drone/92h_ustanovka_pg1h_e6b1.command', 'pg1h_drone/93h_otkat_pg1h_e6b1.command',
                    'pg1i_drone/92i_ustanovka_pg1i_e6b1.command', 'pg1i_drone/93i_otkat_pg1i_e6b1.command',
                    'bb_mission_031/61_ustanovka_bb_mission_031_e6b1.command', 'bb_mission_031/62_otkat_bb_mission_031_e6b1.command',
                    'bb_mission/61_ustanovka_bb_mission_e6b1.command', 'bb_mission/62_otkat_bb_mission_e6b1.command', '00_klyuch_maka_e6b1.command',
                    '00b_otmena_klyucha_maka_e6b1.command', '01_STOP_sluzhba_bumblebee_e6b1.command', '02_START_sluzhba_bumblebee_e6b1.command'):
            self.assertIn(rel, change)
        self.assertTrue(set(runs) <= set(read))

    def test_change_window_with_read_only_first_lines_is_refused_by_its_body(self):
        """Каждое настоящее окно «МЕНЯЕТ ДРОН» не прошло бы правило, даже если бы его вторую строку подменили на «ТОЛЬКО ЧТЕНИЕ»."""
        k = Kit()
        for p in sorted(glob.glob(os.path.join(ROOT, '*.command')) + glob.glob(os.path.join(ROOT, '*', '*.command'))):
            lines = rd(p).split('\n')
            if not lines[1].startswith('echo "МЕНЯЕТ ДРОН'):
                continue
            q = os.path.join(k.td, os.path.basename(p))
            with open(q, 'w', encoding='utf-8', newline='') as f:
                f.write('\n'.join([lines[0], RO] + lines[2:]))
            self.assertFalse(rp.is_read_only(q), p)

    def test_missing_file(self):
        k = Kit()
        k.items.append(('83', 'шаг 83', 'd83/net.command', 'code'))
        rows = k.run()
        self.assertEqual(rows[0].state, 'bad')
        self.assertIn('НЕТ ФАЙЛА', rows[0].verdict)


class F_Lines(unittest.TestCase):

    def test_bad_lines_first_and_the_rest_is_counted(self):
        k = Kit()
        k.add('94', 'echo "ИТОГ: общий"; for i in 1 2 3 4 5; do echo "  К СВЕДЕНИЮ: строка $i"; done; echo "  НЕ ТАК: важная строка 1"; '
              'echo "  НЕ ТАК: важная строка 2"; echo "СТОП: и это важно"; echo "просто строка"; exit 5', 'code')
        rows = k.run()
        self.assertEqual(rows[0].lines, ['НЕ ТАК: важная строка 1', 'НЕ ТАК: важная строка 2', 'СТОП: и это важно', 'ИТОГ: общий',
                                         'К СВЕДЕНИЮ: строка 1', 'К СВЕДЕНИЮ: строка 2', '… и ещё 3 строк (см. файл 94_94_okno.command.txt)'])
        k = Kit()
        k.add('94', 'for i in 1 2 3 4 5 6; do echo "  К СВЕДЕНИЮ: строка $i"; done; echo "  К СВЕДЕНИЮ: строка 1"; exit 0', 'code')
        rows = k.run()
        self.assertEqual(len(rows[0].lines), 6)                                   # ровно 6 разных строк: приписки «и ещё» нет
        self.assertNotIn('и ещё', ' '.join(rows[0].lines))

    def test_control_characters_do_not_reach_the_terminal(self):
        k = Kit()
        k.add('83', 'printf "ИТОГ: a\\033]0;X\\007b\\n"; printf "ИТОГ: c1 \\302\\233[31m x\\n"; printf "ИТОГ: bidi \\342\\200\\256 x \\342\\201\\246 y\\n"; '
              'printf "ИТОГ: tab\\there\\rcr\\n"; printf "ИТОГ: sep \\342\\200\\250 x \\302\\205 y\\n"; exit 0', 'code')
        rows = k.run()
        self.assertEqual(rows[0].lines, ['ИТОГ: a?]0;X?b', 'ИТОГ: c1 ?[31m x', 'ИТОГ: bidi ? x ? y', 'ИТОГ: tab?here?cr', 'ИТОГ: sep ? x ? y'])
        for ch in [chr(c) for c in (0x00, 0x07, 0x09, 0x1b, 0x7f, 0x80, 0x9b, 0x9f, 0x200e, 0x200f, 0x2028, 0x2029, 0x202a, 0x202e, 0x2066, 0x2069)]:
            self.assertEqual(rp.clean('a' + ch + 'b'), 'a?b', repr(ch))
        self.assertEqual(rp.clean('кириллица «ё» — ✓ 10,0 Гц'), 'кириллица «ё» — ✓ 10,0 Гц')

    def test_long_lines_are_cut_to_300(self):
        k = Kit()
        k.add('94', 'printf "  НЕ ТАК: %s\\n" "$(printf "x%.0s" {1..3000})"; exit 5', 'code')
        rows = k.run()
        self.assertEqual(len(rows[0].lines), 1)
        self.assertEqual(len(rows[0].lines[0]), 300)
        self.assertTrue(rows[0].lines[0].endswith('x…'))
        self.assertEqual(len(rp.clean('y' * 300)), 300)
        self.assertEqual(rp.clean('y' * 300), 'y' * 300)
        k = Kit()
        k.add('91f', k.text(guard_out('\x1b]0;' + 'z' * 5000)), 'guard')         # и свои строки кнопки («НЕ ТАК: ...») идут через ту же очистку
        rows = k.run()
        self.assertTrue(all(len(l) <= 300 and '\x1b' not in l for l in rows[0].lines))


class G_Hangs(unittest.TestCase):

    def test_hang_is_reported_children_are_killed_and_next_runs(self):
        k = Kit()
        pidf = os.path.join(k.td, 'pids')
        k.add('83', 'echo "ИТОГ: до зависания"; /bin/sleep 30 & echo "$$ $!" > "%s"; wait; touch "%s"' % (pidf, k.mark('83')), 'code')
        m = k.add('90', 'touch "%s"; exit 0' % k.mark('90'), 'read')
        self.addCleanup(lambda: kill_left(pids_of(pidf)))
        t = time.time()
        rows = k.run(timeout_s=2)
        dt = time.time() - t
        self.assertEqual((rows[0].state, rows[0].verdict), ('bad', 'НЕ ОТВЕТИЛ'))
        self.assertIn('ИТОГ: до зависания', rows[0].lines)                       # прочитанное до зависания сохранено
        self.assertLess(dt, 12)
        self.assertEqual(len(pids_of(pidf)), 2)
        for pid in pids_of(pidf):
            self.assertTrue(wait_dead(pid), pid)
        self.assertFalse(os.path.exists(k.mark('83')))
        self.assertTrue(os.path.exists(m))
        self.assertEqual(rows[1].state, 'read')
        self.assertEqual(final(rows)[0], 5)

    def test_grandchild_holding_the_pipe_does_not_hold_the_button(self):
        """Б-М4а: окно вышло с кодом 0, а его внук (в своей сессии) держит вывод 20 с: кнопка ждёт не его, а предел drain_s."""
        k = Kit()
        pidf = os.path.join(k.td, 'pid')
        k.add('83', '/usr/bin/python3 -I -c "import os,subprocess; p=subprocess.Popen([\'/bin/sleep\',\'20\'], preexec_fn=os.setsid); '
              'open(\'%s\',\'w\').write(str(p.pid))"\necho "ИТОГ: окно закончило"; exit 0' % pidf, 'code')
        k.add('90', 'exit 0', 'read')
        self.addCleanup(lambda: kill_left(pids_of(pidf)))                        # внук в своей сессии: кнопка его достать не может, убирает тест
        t = time.time()
        rows = k.run(timeout_s=30, drain_s=1)
        dt = time.time() - t
        self.assertLess(dt, 12)                                                  # не 20 с и не предел окна 30 с
        self.assertEqual((rows[0].state, rows[0].verdict), ('norm', 'в норме'))  # код окна 0 не превращается в «НЕ ОТВЕТИЛ»
        self.assertIn('ИТОГ: окно закончило', rows[0].lines)
        self.assertTrue(any('вывод кто-то держал дольше 1 с' in l for l in rows[0].lines))
        self.assertEqual(rows[1].state, 'read')
        self.assertIn('ИТОГ: окно закончило', rd(os.path.join(k.out, '83_83_okno.command.txt')))

    def test_grandchild_in_the_same_group_is_stopped_after_the_window_left(self):
        k = Kit()
        pidf = os.path.join(k.td, 'pid')
        k.add('83', '/bin/sleep 40 & echo $! > "%s"; echo "ИТОГ: окно закончило"; exit 0' % pidf, 'code')
        self.addCleanup(lambda: kill_left(pids_of(pidf)))
        t = time.time()
        rows = k.run(timeout_s=30, drain_s=1)
        self.assertLess(time.time() - t, 12)
        self.assertEqual(rows[0].state, 'norm')
        self.assertEqual(len(pids_of(pidf)), 1)
        self.assertTrue(wait_dead(pids_of(pidf)[0]))

    def test_no_stdin_and_no_pause(self):
        k = Kit()
        k.add('83', '[[ -n $BB_NO_PAUSE ]] || exit 9; read -r -t 5 x && exit 8; exit 0', 'code')
        rows = k.run()
        self.assertEqual(rows[0].verdict, 'в норме')

    def signal_case(self, sig):
        k = Kit()
        pidf = os.path.join(k.td, 'pids')
        k.add('83', 'echo "$$" > "%s.tmp"; /bin/sleep 300 & echo "$$ $!" > "%s"; wait; touch "%s"' % (pidf, pidf, k.mark('83')), 'code')
        k.add('90', 'touch "%s"; exit 0' % k.mark('90'), 'read')
        helper = os.path.join(k.td, 'helper.py')
        with open(helper, 'w', encoding='utf-8') as f:
            f.write('import sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, %r)\nsys.path.insert(0, %r)\nimport run_proverka as rp\n'
                    'rows = rp.run_items(%r, %r, %r, lambda s: print(s, flush=True), 120)\nprint("ROWS", len(rows), flush=True)\n'
                    % (os.path.join(ROOT, 'lib'), os.path.join(ROOT, 'proverka'), k.td, k.items, k.out))
        h = subprocess.Popen(['/usr/bin/python3', '-I', '-B', helper], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(lambda: kill_left(pids_of(pidf)))
        try:
            self.assertTrue(wait_file(pidf), 'окно не запустилось')
            pids = pids_of(pidf)
            self.assertEqual(len(pids), 2)
            self.assertTrue(alive(pids[0]) and alive(pids[1]))
            h.send_signal(sig)
            try:
                out = h.communicate(timeout=20)[0].decode('utf-8', 'replace')
            except subprocess.TimeoutExpired:
                h.kill()
                self.fail('кнопка не вышла по сигналу %d: %s' % (sig, h.communicate()[0].decode('utf-8', 'replace')))
        finally:
            if h.poll() is None:
                h.kill()
                h.communicate()
        self.assertEqual(h.returncode, 128 + sig, out)
        self.assertIn('ПРОВЕРКА ПРЕРВАНА (сигнал %d): окно текущего шага остановлено' % sig, out)
        self.assertNotIn('ROWS', out)
        for pid in pids:
            self.assertTrue(wait_dead(pid), (sig, pid))                          # окно и его потомок не остались в фоне
        time.sleep(0.3)
        self.assertFalse(os.path.exists(k.mark('83')))
        self.assertFalse(os.path.exists(k.mark('90')))                           # следующий шаг не начат

    def test_sigterm_stops_the_running_window(self):
        self.signal_case(signal.SIGTERM)

    def test_sighup_stops_the_running_window(self):
        self.signal_case(signal.SIGHUP)

    def test_sigint_stops_the_running_window(self):
        self.signal_case(signal.SIGINT)

    def test_killed_parent_window_stops_the_running_window(self):
        """Б-М4б: убито само окно, из которого запущена кнопка (kill -9, сигнал до кнопки не дошёл): шаг не остаётся работать в фоне."""
        k = Kit()
        pidf = os.path.join(k.td, 'pids')
        k.add('83', 'echo "$$" > "%s.tmp"; /bin/sleep 300 & echo "$$ $!" > "%s"; wait; touch "%s"' % (pidf, pidf, k.mark('83')), 'code')
        k.add('90', 'touch "%s"; exit 0' % k.mark('90'), 'read')
        helper = os.path.join(k.td, 'helper.py')
        hpid = os.path.join(k.td, 'helper.pid')
        with open(helper, 'w', encoding='utf-8') as f:
            f.write('import os, sys\nsys.dont_write_bytecode = True\nsys.path.insert(0, %r)\nsys.path.insert(0, %r)\nimport run_proverka as rp\n'
                    'open(%r, "w").write(str(os.getpid()))\n'
                    'rows = rp.run_items(%r, %r, %r, lambda s: print(s, flush=True), 120)\nprint("ROWS", len(rows), flush=True)\n'
                    % (os.path.join(ROOT, 'lib'), os.path.join(ROOT, 'proverka'), hpid, k.td, k.items, k.out))
        # «окно»: zsh, который запускает кнопку и ждёт её (как 99...command)
        mid = subprocess.Popen(['/bin/zsh', '-c', '/usr/bin/python3 -I -B "%s"\nRC=$?\nexit $RC' % helper], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(lambda: kill_left(pids_of(pidf) + pids_of(hpid)))
        try:
            self.assertTrue(wait_file(pidf), 'окно не запустилось')
            pids = pids_of(pidf)
            helper_pid = pids_of(hpid)
            self.assertEqual((len(pids), len(helper_pid)), (2, 1))
            self.assertNotEqual(helper_pid[0], mid.pid)                           # кнопка - потомок «окна», а не оно само
            os.kill(mid.pid, signal.SIGKILL)
            try:
                out = mid.communicate(timeout=20)[0].decode('utf-8', 'replace')
            except subprocess.TimeoutExpired:
                self.fail('кнопка не заметила, что её окна больше нет')
        finally:
            if mid.poll() is None:
                mid.kill()
        self.assertIn('ПРОВЕРКА ПРЕРВАНА: окна, из которого её запустили, больше нет; окно текущего шага остановлено.', out)
        self.assertNotIn('ROWS', out)
        for pid in pids + helper_pid:
            self.assertTrue(wait_dead(pid), pid)
        time.sleep(0.3)
        self.assertFalse(os.path.exists(k.mark('83')))
        self.assertFalse(os.path.exists(k.mark('90')))

    def test_handlers_are_restored(self):
        before = [signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)]
        k = Kit()
        k.add('83', 'exit 0', 'code')
        k.run()
        self.assertEqual([signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)], before)
        self.assertIsNone(rp.RUNNING[0])
        self.assertIsNone(rp.PARENT[0])


class H_MainAndWindow(unittest.TestCase):

    def call_main(self, k):
        out = tempfile.mkdtemp(prefix='proverka main ')
        os.environ['BB_KIT_OUT'] = out
        keep, said = sys.stdout, []

        class W:
            def write(self, s):
                said.append(s)

            def flush(self):
                pass

            def isatty(self):
                return False
        sys.stdout = W()
        try:
            try:
                code = rp.main([], kit_root=k.td, items=k.items, node=k.node, timeout_s=30, bbm=k.bbm)
            except SystemExit as e:
                code = e.code
        finally:
            sys.stdout = keep
            del os.environ['BB_KIT_OUT']
        d = glob.glob(os.path.join(out, 'proverka_*'))
        self.assertEqual(len(d), 1)
        return code, ''.join(said), rd(os.path.join(d[0], 'ИТОГ.log')), d[0]

    def test_main_on_a_fake_kit(self):
        """main() целиком, но окна - подставные (kit_root - временная папка): настоящие окна не запускаются."""
        k = Kit()
        k.add('83', 'exit 0', 'code')
        k.add('91f', k.text(guard_out(PG1F)), 'guard')
        k.add_node()
        k.add('90', 'exit 0', 'read')
        k.add('60', k.text(BBM_REAL), 'bbm')
        code, said, log, d = self.call_main(k)
        self.assertEqual(code, 0, said)
        self.assertIn('ИТОГ ПРОВЕРКИ ДРОНА: ВСЁ В НОРМЕ. Оценено и в норме: 83, 91f, 94f, 60 (4). Только прочитано, без оценки: 90 (1).', said)
        self.assertTrue(log.rstrip('\n').endswith('# VERDICT ALL_OK judged_ok=83,91f,94f,60 read_only=90'))
        self.assertEqual(sorted(os.listdir(d)), ['60_60_okno.command.txt', '83_83_okno.command.txt', '90_90_okno.command.txt', '91f_91f_okno.command.txt',
                                                 '94f_94f_okno.command.txt', 'ИТОГ.log'])
        k = Kit()
        k.add('83', 'exit 0', 'code')
        k.add('91f', k.text(guard_out(FOREIGN)), 'guard')
        k.add_node()
        k.add('90', 'exit 0', 'read')
        code, said, log, d = self.call_main(k)
        self.assertEqual(code, 5, said)
        self.assertIn('ИТОГ ПРОВЕРКИ ДРОНА: НЕ ВСЁ В НОРМЕ - 91f, 94 (2). Оценено и в норме: 83 (1). Только прочитано, без оценки: 90 (1).', said)
        self.assertTrue(log.rstrip('\n').endswith('# VERDICT NOT_OK 91f,94 judged_ok=83 read_only=90'))
        k = Kit()      # 15.12: pg1h и сервер заданий 0.3.1 (0.3.0 сказал «СТОИТ ДРУГОЕ»)
        k.add('91f', k.text(guard_out(PG1H)), 'guard')
        k.add_node()
        k.add_bbm(k.text(D2_BbmVersions.OTHER), k.text(BBM_REAL))
        code, said, log, d = self.call_main(k)
        self.assertEqual(code, 0, said)
        self.assertIn('✓ 60 сервер заданий: в норме (стоит bb_mission 0.3.1)', said)
        self.assertIn('ИТОГ ПРОВЕРКИ ДРОНА: ВСЁ В НОРМЕ. Оценено и в норме: 91f, 94h, 60 (3).', said)
        self.assertTrue(log.rstrip('\n').endswith('# VERDICT ALL_OK judged_ok=91f,94h,60 read_only='))

    def test_window_99(self):
        p = os.path.join(ROOT, 'proverka', '99_PROVERKA_DRONA_e6b1.command')
        lines = rd(p).split('\n')
        self.assertTrue(rp.is_read_only(p))
        self.assertTrue(os.access(p, os.X_OK))
        self.assertEqual(subprocess.run(['/bin/zsh', '-n', p]).returncode, 0)   # только разбор текста, окно не выполняется
        self.assertIn('83, 91f, 94, 94f, 94g, 94h или 94i (по тому, какой сторож стоит: pg1e, pg1f, pg1g, pg1h или pg1i), 90, 95, 60 (сервер заданий: '
                      'сначала сверка с пакетом 0.3.0, если на дроне стоит другое - с 0.3.1;', lines[1])
        for f in ('../pg1f_drone/run_pg1f.py', '../pg1g_drone/run_pg1g.py', '../pg1h_drone/run_pg1h.py', '../pg1i_drone/run_pg1i.py', '../led_drone/run_led.py'):
            self.assertRegex(lines[8], r'^for f in .* ' + re.escape(f) + r'[ ;]')
        self.assertIn('«в норме» (шаг оценён), «прочитано» (цифры без оценки)', lines[1])
        self.assertNotRegex(lines[1], r'\b91,|\b91 ')
        self.assertIn('../pg1f_drone/run_pg1f.py', lines[8])
        self.assertIn('/usr/bin/python3 -I run_proverka.py', lines)
        self.assertEqual(lines[-2:], ['exit $RC', ''])


if __name__ == '__main__':
    unittest.main(verbosity=2, warnings='ignore')
