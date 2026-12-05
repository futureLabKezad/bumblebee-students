#!/usr/bin/env python3
"""test_pg1f.py (04.12.2026, Claude, главный чат Мака) - тесты drone.py pg1f (files/drone.py) против pg1e (dab1b608).
pg1f: службы notify_manager.py и wifi_manager.py (ровно по полному пути /home/lb/ros2_ws/src/bumblebee/scripts/...) не подписываются на
/uas1/mavlink_source; для всех остальных программ - как pg1e. Вторая редакция после проверки review_pg1f_20261204 (М1-М3).

Что проверяется:
 A. Исходник: pg1f = pg1e + ровно две вставки (обратная замена даёт dab1b608).
 B. Настоящий _init() на подставном узле: у программы полёта список подписок и клиентов pg1f = pg1e; у двух служб - тот же
    список без /uas1/mavlink_source; похожие, но другие имена файла подписку получают.
 C. Сторож в службе (без потока пульта) по-прежнему не командует после перехвата пилотом и говорит «no fresh RC».
 D. Старые тесты: test_pilot_guard.py (23) на pg1f проходят; тесты test_drone_flight_guards.py (образ r2j, 17.11 - старее drone.py,
    часть из них на pg1e не проходит) дают на pg1f ТОТ ЖЕ итог по каждому тесту, что на pg1e.
Запуск: /usr/bin/python3 -I -B tests/test_pg1f.py   (ROS не нужен)"""
import hashlib
import io
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROJ = os.path.dirname(ROOT)
PG1F = os.environ.get('PG1F_DRONE_PY') or os.path.join(ROOT, 'files', 'drone.py')   # PG1F_DRONE_PY - только для контроля на порчу
PG1E = os.path.join(PROJ, 'mac_puskachi_e6b1_20261130', 'pg1_drone', 'files', 'drone.py')
BASE = os.path.join(PROJ, 'drone_pkg_floor_hold_e6b1_20261127', 'files', 'drone.py')
SHA_PG1E = 'dab1b608c81607f295b8363cb85b35b80e13aa1251bfe55bec2d00fd85a445b9'
SHA_BASE = '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738'
SCRIPTS = '/home/lb/ros2_ws/src/bumblebee/scripts/'
OFF_FOR = (SCRIPTS + 'notify_manager.py', SCRIPTS + 'wifi_manager.py')      # ровно этот список должен стоять в drone.py
SHA_PG1F = 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd'
SERVICES = OFF_FOR                                                          # ровно строки запуска systemd, без приведения пути
OTHERS = ('/home/lb/flight.py', 'student_program.py', '', '-c',
          '/opt/bb_mission/bb_mission/broker.py', '/opt/bb_mission/bb_mission/mission_server.py', '/opt/bb_mission/bb_mission/student_host.py',
          'notify_manager.py', './wifi_manager.py', '/home/lb/notify_manager.py', '/home/lb/student/wifi_manager.py', 'my_notify_manager.py',
          SCRIPTS + 'notify_manager.pyc', SCRIPTS + 'Notify_Manager.py', SCRIPTS + 'wifi_manager.py.bak', SCRIPTS + 'servo_rc.py',
          SCRIPTS + 'notify_manager.py/flight.py', '/home/lb/ros2_ws/install/bumblebee/lib/bumblebee/notify_manager.py',
          '/tmp' + SCRIPTS + 'notify_manager.py', SCRIPTS + '../scripts/notify_manager.py', '/home/lb/ros2_ws/src/bumblebee/scripts//wifi_manager.py')

sys.path.insert(0, HERE)
os.environ['BASE_DRONE_PY'] = BASE
import test_drone_flight_guards as H  # noqa: E402
import test_pilot_guard as PG  # noqa: E402


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def sha(path):
    return hashlib.sha256(read(path)).hexdigest()


def load(path, argv0):
    """Свежий модуль drone из файла path, как будто главный файл процесса - argv0."""
    old_argv, old_path = sys.argv, H.DRONE_PY
    sys.argv = [argv0]
    H.DRONE_PY = path
    try:
        return H.load_drone()
    finally:
        sys.argv, H.DRONE_PY = old_argv, old_path


def real_init(d):
    """Запускает настоящий _init() на подставном узле (как ArmingD3.test_arming_service_name); возвращает (подписки, клиенты)."""
    subs, clients = [], []

    class Node:
        def __init__(self, name):
            pass

        def create_client(self, srv_type, name):
            clients.append((str(srv_type), name))
            return H.FakeClient(name, None)

        def create_subscription(self, msg_type, topic, cb, qos):
            subs.append((str(msg_type), topic, getattr(cb, '__name__', '?'), repr(qos)))

        def create_publisher(self, *a, **k):
            return types.SimpleNamespace(publish=lambda m: None)

    executor = types.SimpleNamespace(add_node=lambda n: None, spin=lambda: None, shutdown=lambda timeout_sec=None: None)
    d._ros2_import = lambda: None
    d.rclpy = types.SimpleNamespace(init=lambda **kw: None, ok=lambda: False,
                                    executors=types.SimpleNamespace(MultiThreadedExecutor=lambda: executor,
                                                                    SingleThreadedExecutor=lambda: executor))
    d.Node = Node
    d.atexit = types.SimpleNamespace(register=lambda fn: None)
    d.srv = types.SimpleNamespace(GetTelemetry='GetTelemetry', Navigate='Navigate', SetParam='SetParam')
    d.Trigger, d.CommandBool, d.SetMode, d.ParamPull = 'Trigger', 'CommandBool', 'SetMode', 'ParamPull'
    d.Int32, d.Bool, d.State, d.BatteryState = 'Int32', 'Bool', 'State', 'BatteryState'
    d.RCIn, d.Mavlink = 'RCIn', 'Mavlink'
    d.QoSProfile = lambda **kw: tuple(sorted(kw.items()))
    d.ReliabilityPolicy = types.SimpleNamespace(RELIABLE=1, BEST_EFFORT=2)
    d.DurabilityPolicy = types.SimpleNamespace(TRANSIENT_LOCAL=1, VOLATILE=2)
    d._init()
    return subs, clients


class A_Source(unittest.TestCase):

    def test_inputs_are_the_expected_files(self):
        self.assertEqual(sha(PG1E), SHA_PG1E)
        self.assertEqual(sha(BASE), SHA_BASE)

    def test_pg1f_is_pg1e_plus_two_inserts(self):
        e = read(PG1E).decode('utf-8')
        f = read(PG1F).decode('utf-8')
        el, fl = e.split('\n'), f.split('\n')
        new = [l for l in fl if 'pg1f' in l or 'RC_STREAM' in l or l.startswith(('# command flight.', '# that cost about', '# (flight scripts', '# FCU state only'))]
        self.assertEqual(len(fl) - len(el), 10)                     # 9 строк блока RC_STREAM + строка «if RC_STREAM:»
        back = f
        i = back.index('# pg1f (04.12.2026)')
        j = back.index('RC_STREAM = not (')
        j = back.index('\n', j) + 1
        back = back[:i] + back[j:]
        a = ("    if RC_STREAM:   # pg1f: not in notify_manager.py / wifi_manager.py\n"
             "        _node.create_subscription(Mavlink, '/uas1/mavlink_source', _on_mavlink_source,\n"
             "                                  QoSProfile(depth=100, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE))   # pg1c: RC_CHANNELS\n")
        b = ("    _node.create_subscription(Mavlink, '/uas1/mavlink_source', _on_mavlink_source,\n"
             "                              QoSProfile(depth=100, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE))   # pg1c: RC_CHANNELS\n")
        self.assertEqual(back.count(a), 1)
        back = back.replace(a, b)
        self.assertEqual(hashlib.sha256(back.encode('utf-8')).hexdigest(), SHA_PG1E)
        self.assertEqual(f.count('RC_STREAM'), 4)                    # кортеж имён, флаг, его вычисление, одна проверка
        self.assertEqual(f.count('if RC_STREAM:'), 1)
        self.assertTrue(new)


    def test_the_list_and_the_file_are_pinned(self):
        """М2 проверки: список исключений и сам файл закреплены - лишнее имя в списке или другой файл тест видит."""
        d = load(PG1F, '/home/lb/flight.py')
        self.assertEqual(d.RC_STREAM_OFF_FOR, OFF_FOR)
        self.assertIs(d.RC_STREAM, True)
        if not os.environ.get('PG1F_DRONE_PY'):
            self.assertEqual(sha(PG1F), SHA_PG1F)
            sums = read(os.path.join(ROOT, 'SHA256SUMS.txt')).decode('utf-8')
            self.assertIn(SHA_PG1F + ' *files/drone.py\n', sums)


class B_Subscriptions(unittest.TestCase):

    def test_flight_program_gets_exactly_what_pg1e_gives(self):
        for argv0 in OTHERS:
            se, ce = real_init(load(PG1E, argv0))
            d = load(PG1F, argv0)
            self.assertTrue(d.RC_STREAM, argv0)
            sf, cf = real_init(d)
            self.assertEqual(sf, se, argv0)
            self.assertEqual(cf, ce, argv0)
            self.assertEqual([t for _, t, _, _ in sf].count('/uas1/mavlink_source'), 1, argv0)

    def test_services_get_everything_but_the_mavlink_stream(self):
        for argv0 in SERVICES:
            se, ce = real_init(load(PG1E, argv0))
            d = load(PG1F, argv0)
            self.assertFalse(d.RC_STREAM, argv0)
            sf, cf = real_init(d)
            self.assertEqual(cf, ce, argv0)
            self.assertEqual(sf, [x for x in se if x[1] != '/uas1/mavlink_source'], argv0)
            self.assertEqual(len(se) - len(sf), 1, argv0)
            topics = [t for _, t, _, _ in sf]
            self.assertIn('/mavros/state', topics)
            self.assertIn('/mavros/rc/in', topics)                   # дешёвая подписка остаётся
            self.assertNotIn('/uas1/mavlink_source', topics)

    def test_pg1e_subscribes_everyone(self):
        """Контроль: на pg1e служба подписку получает - тест видит именно ту нагрузку, которую убирает pg1f."""
        for argv0 in SERVICES:
            se, _ = real_init(load(PG1E, argv0))
            self.assertIn('/uas1/mavlink_source', [t for _, t, _, _ in se], argv0)

    def test_no_argv_means_subscribed(self):
        old = sys.argv
        for bad in ([], None):
            try:
                H.DRONE_PY, keep = PG1F, H.DRONE_PY
                if bad is None:
                    del sys.argv
                else:
                    sys.argv = bad
                d = H.load_drone()
            finally:
                sys.argv = old
                H.DRONE_PY = keep
            self.assertTrue(d.RC_STREAM, bad)


    def test_only_argv0_counts(self):
        """Н3 повторной проверки: смотрится только главный файл процесса, не его аргументы."""
        old, keep = sys.argv, H.DRONE_PY
        H.DRONE_PY = PG1F
        try:
            for argv, want in ((['/home/lb/flight.py', OFF_FOR[0]], True), (['/home/lb/flight.py', '--x', OFF_FOR[1]], True),
                               ([OFF_FOR[0], '--verbose'], False), ([OFF_FOR[1], '/home/lb/flight.py'], False)):
                sys.argv = argv
                self.assertIs(H.load_drone().RC_STREAM, want, argv)
        finally:
            sys.argv, H.DRONE_PY = old, keep

    def test_import_works_without_a_working_directory(self):
        """Н1 повторной проверки: относительный argv[0] и удалённая рабочая папка - импорт проходит, как в pg1e, поток пульта есть."""
        import tempfile
        here = os.getcwd()
        td = tempfile.mkdtemp(prefix='pg1f cwd ')
        try:
            os.chdir(td)
            os.rmdir(td)
            for argv0 in ('x.py', '-c', 'notify_manager.py'):
                self.assertIs(load(PG1F, argv0).RC_STREAM, True, argv0)
        finally:
            os.chdir(here)


class C_GuardInAService(PG.Base):
    """Служба (RC_STREAM False, пульта в памяти нет): сторож решает по свежему состоянию полётника, как pg1c при выключенном пульте.
    Стенд ставит _initialized = True, поэтому сама подписка здесь не участвует (её проверяет класс B) - это те же тесты «пульта нет»,
    что у pg1e, но на модуле, загруженном как служба."""
    drone_path = PG1F

    def make(self, **kw):
        old = sys.argv
        sys.argv = [SERVICES[0]]
        try:
            d, fcu = super().make(**kw)
        finally:
            sys.argv = old
        self.assertFalse(d.RC_STREAM)
        return d, fcu

    def test_land_after_unreported_takeover_is_not_commanded(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.takeover_unreported('POSCTL', 0.25)
        res = self.run_quiet(d.land)
        self.assertFalse(res.success)
        self.assertEqual(self.calls('land'), [])
        self.assertEqual(fcu.mode, 'POSCTL')

    def test_set_mode_after_unreported_takeover_is_not_sent(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        self.takeover_unreported('POSCTL', 0.25)
        res = self.run_quiet(d.set_mode, 'AUTO.LAND')
        self.assertFalse(res.mode_sent)
        self.assertEqual(self.calls('set_mode'), [])

    def test_says_no_fresh_rc(self):
        d, fcu = self.make(armed=True, mode='OFFBOARD', z=1.0)
        has, why = d.pilot_has_control()
        self.assertFalse(has)
        self.assertIn('no fresh RC', why)


def outcomes(module, path):
    """Итог каждого теста модуля на drone.py из path: {имя: 'ok'|'fail'|'error'|'skip'}."""
    old = H.DRONE_PY
    H.DRONE_PY = path
    try:
        suite = unittest.defaultTestLoader.loadTestsFromModule(module)
        res = unittest.TestResult()
        out = io.StringIO()
        import contextlib
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            suite.run(res)
    finally:
        H.DRONE_PY = old
    got = {}

    def walk(s):
        for t in s:
            if isinstance(t, unittest.TestSuite):
                walk(t)
            else:
                got[t.id()] = 'ok'
    walk(unittest.defaultTestLoader.loadTestsFromModule(module))
    for kind, items in (('fail', res.failures), ('error', res.errors), ('skip', res.skipped)):
        for t, _ in items:
            got[str(t)] = kind                                        # подтесты (subTest) идут отдельными строками
            base = getattr(t, 'test_case', t)
            if base.id() in got and kind != 'skip':
                got[base.id()] = kind
            elif kind == 'skip':
                got[base.id()] = 'skip'
    return got, res.testsRun


class D_OldTests(unittest.TestCase):

    def test_pilot_guard_tests_pass_on_pg1f(self):
        got, n = outcomes(PG, PG1F)
        self.assertEqual(n, 23)
        self.assertEqual(sorted(k for k, v in got.items() if v != 'ok'), [])

    def test_flight_guard_tests_give_the_same_result_as_on_pg1e(self):
        ge, ne = outcomes(H, PG1E)
        gf, nf = outcomes(H, PG1F)
        self.assertEqual(ne, nf)
        self.assertGreaterEqual(ne, 87)
        self.assertEqual(gf, ge)
        self.assertGreater(sum(1 for v in ge.values() if v == 'ok'), 60)


if __name__ == '__main__':
    unittest.main(verbosity=2)
