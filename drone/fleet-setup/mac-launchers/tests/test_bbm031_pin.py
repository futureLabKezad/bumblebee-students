# -*- coding: utf-8 -*-
# test_bbm031_pin.py (Claude, 15.12.2026): закрепление bb_mission_031/gates/BB_MISSION_PACKAGE.txt проверяется ТЕМ ЖЕ кодом,
# что и пускач 60/61/62 (run_bb_mission.sums_problems, launcher_sums, pin_problems). К дрону не обращается, сеть не нужна.
# Запуск: cd mac_puskachi_e6b1_20261130 ; /usr/bin/python3 -B tests/test_bbm031_pin.py -v
import hashlib
import importlib.util
import os
import sys
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEP = os.path.join(KIT, 'bb_mission_031')
PIN = os.path.join(STEP, 'gates', 'BB_MISSION_PACKAGE.txt')
APPROVED = os.path.join(STEP, 'gates', 'BB_MISSION_APPROVED.txt')
OLD_PIN = os.path.join(KIT, 'bb_mission', 'gates', 'BB_MISSION_PACKAGE.txt')
OLD_APPROVED = os.path.join(KIT, 'bb_mission', 'gates', 'BB_MISSION_APPROVED.txt')
OLD_PIN_SHA = 'ac6836b75440c2f45bb68ce63ee66e03462162febfd007dbee6e1fdd5351246a'        # 0.3.0, 04.12 14:07 - не трогать
OLD_APPROVED_SHA = '532a6db1c1f0595da6e8d5b3f7af6d81f50b135baaa1f65187c9c2ad39fba594'   # 0.3.0, 04.12 09:42 - не трогать
# Суммы, проверенные повторной проверкой 15.12 (drone_pkg_bb_mission_031_e6b1_20261215/work/audit031/ПОВТОРНАЯ_ПРОВЕРКА.md)
SUMS_SHA = '415e1ef0b709cbc3f3be705e83fa609dae5d29f2796741e6242a0848d192419d'
LAUNCH_SHA = '74105275387c9de7a3e70b8265e9d2128688586262e8ebe3949678ff2ac2152d'
MANIFEST_SHA = '75e46f383a08020ae7a49dbe8a98e9f263027c8b993bc9b0783cf56d0c830ba6'


def sha(p):
    with open(p, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def load_launcher():
    spec = importlib.util.spec_from_file_location('run_bb_mission_031_pintest', os.path.join(STEP, 'run_bb_mission.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


R = load_launcher()
PKG = R.PKG_DEFAULT


class Pin031(unittest.TestCase):
    def lines(self):
        return R.bb.read_lines(PIN)

    def test_package_and_launcher_equal_their_lists(self):
        self.assertEqual(R.sums_problems(PKG), [])
        bad, launch = R.launcher_sums(KIT)
        self.assertEqual(bad, [])
        self.assertEqual(launch, LAUNCH_SHA)
        self.assertEqual(sha(os.path.join(PKG, 'SHA256SUMS.txt')), SUMS_SHA)
        self.assertEqual(sha(os.path.join(PKG, 'payload', 'MANIFEST')), MANIFEST_SHA)

    def test_pin_accepted_by_launcher_code(self):
        self.assertTrue(os.path.isfile(PIN), 'нет закрепления')
        self.assertEqual(R.pin_problems(self.lines(), SUMS_SHA, LAUNCH_SHA), [])

    def test_pin_text(self):
        with open(PIN, 'rb') as f:
            raw = f.read()
        self.assertNotIn(b'\r', raw)
        raw.decode('utf-8')
        keys = [l.split('=', 1)[0] for l in self.lines() if '=' in l]
        self.assertEqual(sorted(keys), sorted(['ПАКЕТ_SHA256SUMS', 'ПУСКАЧИ_МАК_SHA256', 'НЕЗАВИСИМАЯ_ПРОВЕРКА', 'ДАТА', 'СОЗДАЛ']))
        g = dict(l.split('=', 1) for l in self.lines() if '=' in l)
        for rel in ('ПОВТОРНАЯ_ПРОВЕРКА.md', 'ПРОВЕРКА.md', 'ПРОВЕРКА_ШАГА.md'):
            self.assertIn(rel, g['НЕЗАВИСИМАЯ_ПРОВЕРКА'])
            self.assertTrue(os.path.isfile(os.path.join(PKG, 'work', 'audit031', rel)), rel)

    def test_no_install_approval(self):
        # «да» владельца на установку 0.3.1 ещё нет: разрешение НЕ пишется (61 обязана отказать)
        self.assertFalse(os.path.exists(APPROVED))

    def test_old_030_gates_untouched(self):
        self.assertEqual(sha(OLD_PIN), OLD_PIN_SHA)
        self.assertEqual(sha(OLD_APPROVED), OLD_APPROVED_SHA)

    def test_old_030_pin_refused_for_031(self):
        self.assertNotEqual(R.pin_problems(R.bb.read_lines(OLD_PIN), SUMS_SHA, LAUNCH_SHA), [])

    # ---- порча: каждая должна дать отказ ----
    def spoil(self, f):
        return R.pin_problems(f(list(self.lines())), SUMS_SHA, LAUNCH_SHA)

    def test_spoil_package_sha(self):
        self.assertNotEqual(R.pin_problems(self.lines(), SUMS_SHA[:-1] + '0', LAUNCH_SHA), [])

    def test_spoil_launcher_sha(self):
        self.assertNotEqual(R.pin_problems(self.lines(), SUMS_SHA, LAUNCH_SHA[:-1] + '0'), [])

    def test_spoil_duplicate_key(self):
        self.assertNotEqual(self.spoil(lambda ls: ls + ['ПАКЕТ_SHA256SUMS=' + SUMS_SHA]), [])

    def test_spoil_creator(self):
        self.assertNotEqual(self.spoil(lambda ls: [l if not l.startswith('СОЗДАЛ=') else 'СОЗДАЛ=кто-то' for l in ls]), [])

    def test_spoil_no_review(self):
        self.assertNotEqual(self.spoil(lambda ls: [l for l in ls if not l.startswith('НЕЗАВИСИМАЯ_ПРОВЕРКА=')]), [])


if __name__ == '__main__':
    unittest.main()
