# -*- coding: utf-8 -*-
"""test_led_idle.py (Claude, 05.12.2026): тесты notify_manager.py «led_idle» на Маке, без дрона и без ROS.
Вместо drone - подставной модуль, который записывает каждый set_led/led_off; время - подставное (time.monotonic).
Сравнивается с исходным notify_manager.py 38f2799d: что пишется на ленты в каждом кадре.
Запуск: /usr/bin/python3 -B tests/test_led_idle.py   (переменная LED_IDLE_NEW - другой файл вместо files/notify_manager.py, для порчи)"""
import hashlib
import importlib.util
import os
import sys
import types
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(TESTS)
PROJECT = os.path.dirname(PKG)
ORIG = os.path.join(PROJECT, 'gcs_mac_20261130', 'repo', 'drone', 'ros2_ws', 'src', 'bumblebee', 'scripts', 'notify_manager.py')
NEW = os.environ.get('LED_IDLE_NEW') or os.path.join(PKG, 'files', 'notify_manager.py')
BASE = '38f2799d90a3bdbd56733854cedbf76bb7871b7ad76c766775ca63d5fbf0b2bb'


class FakeDrone(types.ModuleType):
    LED_1, LED_2, LED_3, LED_4, LED_5, LED_6 = 0, 1, 2, 3, 4, 5
    STRIP_ALL = 255
    LED_ALL = 255

    def __init__(self):
        super().__init__('drone')
        self.calls = []

    def set_led(self, strip, led, r, g, b):
        self.calls.append((strip, led, r, g, b))

    def led_off(self):
        self.calls.append(('off',))


class Clock:
    def __init__(self):
        self.ms = 1000000      # целые миллисекунды: 5 с между кадрами ровно 5,0

    def monotonic(self):
        return self.ms / 1000.0


def load(path, tag):
    fake = FakeDrone()
    clock = Clock()
    sys.modules['drone'] = fake
    spec = importlib.util.spec_from_file_location('nm_' + tag, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    # подставное время только для этого модуля
    m.time = types.SimpleNamespace(monotonic=clock.monotonic, sleep=lambda s: None, time=clock.monotonic)
    m._lock_seen = getattr(m, '_lock_seen', {'pid': None})
    return m, fake, clock


def frames(m, fake, clock, states, lock=None, dt_ms=50):
    """Прогон step() по списку состояний: что записано на ленты в каждом кадре."""
    out = []
    lock = lock or ['free'] * len(states)
    for st, lk in zip(states, lock):
        m.resolve_state = lambda st=st: st
        m.handle_sound = lambda s, p: None
        m.lock_status = lambda lk=lk: lk
        m._raise_alarm_flag = m._lower_alarm_flag = lambda: None
        fake.calls.clear()
        m.step(None)
        out.append(list(fake.calls))
        clock.ms += dt_ms
    return out


STATIC = {0, 2, 1, 5}       # LED_1, LED_3 (сзади), LED_2, LED_6 (спереди)


class T(unittest.TestCase):
    def setUp(self):
        self.o, self.fo, self.co = load(ORIG, 'orig')
        self.n, self.fn, self.cn = load(NEW, 'new')

    def test_base_file_is_the_one_on_the_drone(self):
        self.assertEqual(hashlib.sha256(open(ORIG, 'rb').read()).hexdigest(), BASE)

    def test_only_idle_render_and_reset_changed(self):
        a = open(ORIG, encoding='utf-8').read().split('\n')
        b = open(NEW, encoding='utf-8').read().split('\n')
        import difflib
        changed = [l for l in difflib.unified_diff(a, b, lineterm='', n=0) if l[:1] in '+-' and not l.startswith(('+++', '---'))]
        removed = [l for l in changed if l.startswith('-')]
        self.assertEqual(removed, ['-    global _idle_hue',
                                   '-    drone.set_led(drone.LED_1, drone.LED_ALL, *REAR)', '-    drone.set_led(drone.LED_3, drone.LED_ALL, *REAR)',
                                   '-    drone.set_led(drone.LED_2, drone.LED_ALL, *FRONT)', '-    drone.set_led(drone.LED_6, drone.LED_ALL, *FRONT)',
                                   '-    global _conn_pos'])
        self.assertEqual(len(changed) - len(removed), 14)      # +4 константа и комментарий, +1 global, +7 условие, +2 сброс

    def test_first_idle_frame_is_the_same_picture(self):
        fo = frames(self.o, self.fo, self.co, ['IDLE'])[0]
        fn = frames(self.n, self.fn, self.cn, ['IDLE'])[0]
        self.assertEqual(sorted(fo), sorted(fn))
        self.assertEqual(len(fn), 6)

    def test_idle_writes_static_strips_once_then_every_5_s(self):
        fr = frames(self.n, self.fn, self.cn, ['IDLE'] * 200)          # 10 с по 50 мс
        stat = [i for i, f in enumerate(fr) if any(c[0] in STATIC for c in f)]
        self.assertEqual(stat, [0, 100])
        for f in fr:
            side = [c for c in f if c[0] in (3, 4)]
            self.assertEqual(len(side), 2)                              # радуга - каждый кадр, как раньше
        self.assertEqual(sum(len(f) for f in fr), 200 * 2 + 2 * 4)
        fo = frames(self.o, self.fo, self.co, ['IDLE'] * 200)
        self.assertEqual(sum(len(f) for f in fo), 200 * 6)
        self.assertEqual([[c for c in f if c[0] in (3, 4)] for f in fr], [[c for c in f if c[0] in (3, 4)] for f in fo])   # радуга та же

    def test_static_strips_return_after_any_other_picture(self):
        for other in ('CONNECTING', 'HOTSPOT', 'ARUCO_SEARCH', 'ARUCO_LOCK', 'LOW_BATTERY', 'ERROR'):
            m, fake, clock = load(NEW, 'x')
            fr = frames(m, fake, clock, ['IDLE'] * 5 + [other] * 3 + ['IDLE'] * 3)
            self.assertTrue(all(any(c[0] in STATIC for c in f) for f in (fr[0], fr[8])), other)
            self.assertFalse(any(c[0] in STATIC for f in fr[1:5] + fr[9:] for c in f), other)

    def test_static_strips_return_after_a_lock_owner(self):
        fr = frames(self.n, self.fn, self.cn, ['IDLE'] * 10, lock=['free'] * 3 + ['held'] * 4 + ['free'] * 3)
        self.assertTrue(any(c[0] in STATIC for c in fr[0]))
        self.assertEqual(fr[3:7], [[], [], [], []])                     # владелец замка: служба не пишет
        self.assertTrue(any(c[0] in STATIC for c in fr[7]), fr[7])       # ленты вернулись - постоянные снова записаны
        self.assertFalse(any(c[0] in STATIC for f in fr[8:] for c in f))

    def test_other_states_unchanged(self):
        for st in ('CONNECTING', 'HOTSPOT', 'ARUCO_SEARCH', 'ARUCO_LOCK', 'LOW_BATTERY', 'ERROR'):
            o, fo, co = load(ORIG, 'o')
            n, fn, cn = load(NEW, 'n')
            self.assertEqual(frames(o, fo, co, [st] * 80), frames(n, fn, cn, [st] * 80), st)

    def test_mixed_sequence_same_picture_at_every_frame(self):
        """Что видно на лентах (последний цвет каждой ленты) после каждого кадра - как у исходного файла."""
        seq = ['IDLE'] * 30 + ['CONNECTING'] * 10 + ['IDLE'] * 150 + ['ERROR'] * 5 + ['IDLE'] * 20
        lock = ['free'] * 60 + ['held'] * 10 + ['free'] * (len(seq) - 70)
        o, fo, co = load(ORIG, 'o')
        n, fn, cn = load(NEW, 'n')
        so, sn = {}, {}
        for a, b in zip(frames(o, fo, co, seq, lock), frames(n, fn, cn, seq, lock)):
            for c in a:
                self._apply(so, c)
            for c in b:
                self._apply(sn, c)
            self.assertEqual(so, sn)

    @staticmethod
    def _apply(state, c):
        if c[0] == 'off':
            state.clear()
        elif c[0] == 255:
            for k in range(6):
                state[k] = c[2:]
        else:
            state[c[0]] = c[2:]


if __name__ == '__main__':
    unittest.main(verbosity=1)
