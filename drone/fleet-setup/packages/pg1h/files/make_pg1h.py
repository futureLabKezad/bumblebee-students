#!/usr/bin/env python3
"""make_pg1h.py (15.12.2026, Claude, сессия «шаг 3 плана исправлений»): drone.py pg1h = pg1g (6972e3c1, стоит на e6b1) + правки
аудита 12-15.12 (audit_shmel_code_20261212/ОТЧЁТ.md, ПЛАН_ИСПРАВЛЕНИЙ.md шаг 3). Каждая правка - точная замена строки, которая
в pg1g встречается ровно один раз (assert). Пороги сторожей не меняются (tests/test_pg1h.py: test_thresholds_unchanged).

  A-03  посадка по потере пола: флаг «посадка начата» только после подтверждения (AUTO.LAND или разоружён); иначе повтор раз в 2 с;
        при потерянном поле navigate() не шлёт новую цель
  A-06  свежий CH8 > 1700 во взводе у процесса, который командует полётом: /release (поток setpoint-ов остановлен) и конец программы
        (KillSwitchStop, код 4); дальше этот процесс ничем не командует до разоружения
  A-04  land() помечает свою посадку (_own_auto_land); при отказе - прежнее значение
  A-12  time.monotonic() во всех сроках и в стороже скачка (time.time() в файле не остаётся)
  A-14  исключение LandingNotConfirmed (наследник SystemExit, коды 2 и 3 те же) вместо sys.exit; без высоты взвода порог «упал» не
        применяется
  A-08  fcu_armed(): да / нет / неизвестно (connected и свежесть); _fcu_is_armed(): «взведён» последнего State со связью
  A-01  перед взлётом (auto_arm) - у темы аренды должен быть подписчик (до 3 с), иначе взлёт отклонён
  A-10  повтор navigate только на 'No local position'
  A-15  flock с тайм-аутом 2 с (TimeoutError)

Пишет files/drone.py рядом (новый файл; существующий не перезаписывает). build(text) используют тесты."""
import hashlib
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', '..', 'drone_pkg_pg1g_e6b1_20261205', 'files', 'drone.py')
OUT = os.path.join(HERE, 'drone.py')
SHA_PG1G = '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11'

EDITS = []


def edit(name, old, new):
    EDITS.append((name, old, new))


# ---------------------------------------------------------------- A-15 flock с тайм-аутом
edit('A-15 const', "_I2C_LOCK_FILE = '/tmp/i2c_bus.lock'\n_i2c_lock_fd = None\n",
     "_I2C_LOCK_FILE = '/tmp/i2c_bus.lock'\n_i2c_lock_fd = None\n"
     "_I2C_LOCK_TIMEOUT_S = 2.0   # pg1h (A-15): the longest wait for the lock; then TimeoutError (an OSError, like a bus error)\n")
edit('A-15 flock',
     "        _i2c_lock_fd = os.open(_I2C_LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o666)\n"
     "    fcntl.flock(_i2c_lock_fd, fcntl.LOCK_EX)\n",
     "        _i2c_lock_fd = os.open(_I2C_LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o666)\n"
     "    # pg1h (A-15): a holder stuck in the kernel (RP1 bus wedged, D-state) no longer hangs this caller forever -- e.g. the\n"
     "    # mission broker's only thread in flight: after _I2C_LOCK_TIMEOUT_S a TimeoutError is raised (callers that already\n"
     "    # catch the OSError of a bus error catch it too)\n"
     "    deadline = time.monotonic() + _I2C_LOCK_TIMEOUT_S\n"
     "    while True:\n"
     "        try:\n"
     "            fcntl.flock(_i2c_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)\n"
     "            break\n"
     "        except BlockingIOError:\n"
     "            if time.monotonic() >= deadline:\n"
     "                raise TimeoutError('I2C bus lock %s busy for %.1f s (another process stuck in an I2C write?)'\n"
     "                                   % (_I2C_LOCK_FILE, _I2C_LOCK_TIMEOUT_S))\n"
     "            time.sleep(0.005)\n")

# ---------------------------------------------------------------- новые имена pg1h (после переменных удержания пола)
edit('pg1h globals',
     "_floor_watch_timer = None      # r2jv11m3fl3c: the watcher's timer (False: none in the unit tests' fake node)\n",
     "_floor_watch_timer = None      # r2jv11m3fl3c: the watcher's timer (False: none in the unit tests' fake node)\n"
     "\n"
     "\n"
     "# pg1h (15.12.2026, code audit 12-15.12: audit_shmel_code_20261212/ОТЧЁТ.md, ПЛАН_ИСПРАВЛЕНИЙ.md step 3) ----------------------\n"
     "class FlightStop(SystemExit):\n"
     "    \"\"\"pg1h: drone.py ends the flight program (pg1g: a bare sys.exit). A subclass of SystemExit on purpose: an\n"
     "    `except Exception` in a flight script or in the mission broker's request handler must not swallow it and fly on after\n"
     "    a fall or the pilot's kill switch. The exit status stays the old one; str(e) / e.reason say why.\"\"\"\n"
     "\n"
     "    def __init__(self, code, reason):\n"
     "        SystemExit.__init__(self, code)\n"
     "        self.reason = reason\n"
     "\n"
     "    def __str__(self):\n"
     "        return self.reason\n"
     "\n"
     "\n"
     "class LandingNotConfirmed(FlightStop):\n"
     "    \"\"\"pg1h (A-14): safe_land could not confirm the landing: a disarm high above the height at arm (a fall, code 2) or\n"
     "    no touchdown within its timeout (code 3). pg1g called sys.exit(2) / sys.exit(3) there.\"\"\"\n"
     "\n"
     "\n"
     "class KillSwitchStop(FlightStop):\n"
     "    \"\"\"pg1h (A-06): the pilot's kill switch (RC CH8 > 1700) in this flight: the Pi released the vehicle (/release: no\n"
     "    more setpoints) and the program ends (code 4).\"\"\"\n"
     "\n"
     "\n"
     "_FLOOR_LAND_RETRY_S = 2.0      # pg1h (A-03): a floor-loss landing not confirmed yet is asked again this often\n"
     "_FLOOR_LAND_CONFIRM_S = 1.5    # pg1h (A-03): how long one attempt waits for AUTO.LAND or the disarm in /mavros/state\n"
     "_floor_land_pending = None     # pg1h (A-03): why a floor-loss landing was asked in this flight (cleared on disarm)\n"
     "_floor_land_try_t = None       # pg1h (A-03): time.monotonic() of the last attempt (cleared on disarm)\n"
     "_floor_land_busy = False       # pg1h (A-03): an attempt runs now (the floor watcher and navigate_wait share it)\n"
     "_flight_seq = 0                # pg1h (A-03, review Н1): disarm edges seen; an attempt confirms only its own flight\n"
     "FLOOR_LOST_REFUSAL = 'navigate refused: floor hold lost: '   # pg1h (A-03): navigate() sends no new target then\n"
     "_commanded = False             # pg1h (A-06): this process called navigate() (a flight program, not a service)\n"
     "_kill_seen = None              # pg1h (A-06): e.g. 'kill switch CH8=1999' once seen armed in this flight; cleared on disarm\n"
     "_kill_lock = threading.Lock()\n"
     "_kill_thread = None            # pg1h (A-06): the /release thread of this flight\n"
     "_kill_release_report = None    # pg1h (A-06): what /release answered\n"
     "_release_client = None         # pg1h (A-06): simple_offboard's /release (std_srvs/Trigger), created on first use\n"
     "RELEASE_SERVICE = '/release'\n"
     "PILOT_RC_KILL_US = 1700        # pg1h (A-06): CH8 above this = kill switch on (the threshold _rc_takeover uses)\n"
     "_fcu_armed_link_up = None      # pg1h (A-08): `armed` of the last /mavros/state with the FCU link up (None: none yet)\n"
     "_LEASE_SUB_WAIT_S = 3.0        # pg1h (A-01): how long a takeoff waits for simple_offboard's script-lease subscription\n")

# ---------------------------------------------------------------- _init(): клиент /release создаётся до запуска executor
edit('init release client',
     "    global _get_telemetry_client, _navigate_client, _land_client\n"
     "    global _arming_client, _set_mode_client, _gate_param_client, _param_pull_client\n",
     "    global _get_telemetry_client, _navigate_client, _land_client, _release_client\n"
     "    global _arming_client, _set_mode_client, _gate_param_client, _param_pull_client\n")
edit('init release create',
     "    _land_client          = _node.create_client(Trigger,          '/land')\n",
     "    _land_client          = _node.create_client(Trigger,          '/land')\n"
     "    _release_client       = _node.create_client(Trigger,          RELEASE_SERVICE)   # pg1h (A-06): only on the kill switch\n")

# ---------------------------------------------------------------- _on_fcu_state: A-08, сбросы A-03 / A-06 на разоружении
edit('state globals',
     "    global _fcu_state_seq, _rc_arm_base   # pg1\n"
     "    prev = _fcu_state_msg\n",
     "    global _fcu_state_seq, _rc_arm_base   # pg1\n"
     "    global _floor_land_pending, _floor_land_try_t, _kill_seen, _fcu_armed_link_up, _flight_seq   # pg1h\n"
     "    prev = _fcu_state_msg\n"
     "    if msg.connected:   # pg1h (A-08): a link-loss State (connected=False, armed=False) is not a disarm\n"
     "        _fcu_armed_link_up = bool(msg.armed)\n")
edit('state disarm edge',
     "        _floor_landing = False   # r2jv11m3fl3c: the next flight may land on a lost floor again\n"
     "        _own_auto_land = False\n",
     "        with _floor_land_lock:   # pg1h (review Н1): one step with _floor_lost's confirmation\n"
     "            _floor_landing = False   # r2jv11m3fl3c: the next flight may land on a lost floor again\n"
     "            _floor_land_pending = None   # pg1h (A-03)\n"
     "            _floor_land_try_t = None     # pg1h (A-03)\n"
     "            _flight_seq += 1             # pg1h (review Н1)\n"
     "        _kill_seen = None            # pg1h (A-06): the kill switch belongs to that flight\n"
     "        _own_auto_land = False\n")

# ---------------------------------------------------------------- A-06: стоп-тумблер = пилот
edit('A-06 no control reason',
     "    if not known:\n"
     "        return 'FCU state unknown (no fresh /mavros/state or FCU link down)'\n",
     "    if not known:\n"
     "        return 'FCU state unknown (no fresh /mavros/state or FCU link down)'\n"
     "    if armed and _kill_seen is not None:   # pg1h (A-06)\n"
     "        return 'pilot has control (RC %s in this flight; the Pi released the vehicle)' % _kill_seen\n")
edit('A-06 rc callback',
     "    global _rc_msg, _rc_time\n"
     "    _rc_msg = msg\n"
     "    _rc_time = time.monotonic()\n"
     "\n"
     "\n"
     "def _on_mavlink_source(msg):\n",
     "    global _rc_msg, _rc_time\n"
     "    _rc_msg = msg\n"
     "    _rc_time = time.monotonic()\n"
     "    _kill_poll()   # pg1h (A-06): the kill switch is acted on at once, also while the program sleeps\n"
     "\n"
     "\n"
     "def _on_mavlink_source(msg):\n")
edit('A-06 functions',
     "    t, tb = c(3), b(3)\n"
     "    if t is not None and tb is not None and abs(t - tb) > PILOT_RC_STICK_US:\n"
     "        return 'throttle CH3 %d -> %d' % (tb, t)\n"
     "    return ''\n",
     "    t, tb = c(3), b(3)\n"
     "    if t is not None and tb is not None and abs(t - tb) > PILOT_RC_STICK_US:\n"
     "        return 'throttle CH3 %d -> %d' % (tb, t)\n"
     "    return ''\n"
     "\n"
     "\n"
     "def _kill_poll():\n"
     "    \"\"\"pg1h (A-06, audit 12-15.12): the pilot's kill switch in flight. Returns _kill_seen (None: not seen).\n"
     "\n"
     "    PX4 stops the motors at once and disarms only after COM_KILL_DISARM (5 s on e6b1); simple_offboard went on streaming\n"
     "    the last target, so a switch put back within 5 s sent the motors to that old target (ОТЧЁТ A-06). Now a FRESH RC\n"
     "    (<= PILOT_RC_FRESH_S) with CH8 > PILOT_RC_KILL_US, while the FCU is armed with the link up, in a process that\n"
     "    commanded flight (navigate()), is remembered for this flight and /release is called once in a thread (it stops\n"
     "    simple_offboard's setpoint stream; PX4 then leaves OFFBOARD after COM_OF_LOSS_T for its failsafe, COM_OBL_RC_ACT 4 =\n"
     "    Land). From then on this process commands nothing (pilot_has_control, _no_control_reason) and its flight calls end\n"
     "    the program (KillSwitchStop). A switch already on at the arming edge is not counted (as _rc_takeover).\n"
     "    Runs in the executor (RC callback) and in the program's thread: no service call here.\"\"\"\n"
     "    global _kill_seen, _kill_thread\n"
     "    if _kill_seen is not None or not _commanded:\n"
     "        return _kill_seen\n"
     "    rc, rc_t, m = _rc_msg, _rc_time, _fcu_state_msg\n"
     "    if rc is None or rc_t is None or not 0.0 <= time.monotonic() - rc_t <= PILOT_RC_FRESH_S:\n"
     "        return None\n"
     "    if m is None or not m.connected or not m.armed:\n"
     "        return None\n"
     "    ch, base, n = list(rc.channels), _rc_arm_base, PILOT_RC_KILL_CH\n"
     "    k = ch[n - 1] if len(ch) >= n and 800 <= ch[n - 1] <= 2200 else None\n"
     "    kb = base[n - 1] if base is not None and len(base) >= n and 800 <= base[n - 1] <= 2200 else None\n"
     "    if k is None or k <= PILOT_RC_KILL_US or (kb is not None and kb > PILOT_RC_KILL_US):\n"
     "        return None\n"
     "    with _kill_lock:\n"
     "        if _kill_seen is not None:\n"
     "            return _kill_seen\n"
     "        _kill_seen = 'kill switch CH%d=%d' % (n, k)\n"
     "        try:\n"
     "            _node.get_logger().error('Pilot kill switch (%s): releasing the vehicle (/release), the program ends' % _kill_seen)\n"
     "        except Exception:\n"
     "            pass\n"
     "        _kill_thread = threading.Thread(target=_kill_release, name='kill-release', daemon=True)\n"
     "        _kill_thread.start()\n"
     "    return _kill_seen\n"
     "\n"
     "\n"
     "def _kill_release():\n"
     "    \"\"\"pg1h (A-06): simple_offboard's /release, once per flight; never raises. If it fails, the program still ends:\n"
     "    then the script lease falls silent and simple_offboard lands by itself (while armed in OFFBOARD).\"\"\"\n"
     "    global _release_client, _kill_release_report\n"
     "    try:\n"
     "        if _release_client is None:\n"
     "            _release_client = _node.create_client(Trigger, RELEASE_SERVICE)\n"
     "        res = _call(_release_client, Trigger.Request(), timeout=3.0, wait=1.0)\n"
     "        _kill_release_report = ('/release: setpoint stream stopped' if res.success\n"
     "                                else '/release refused: %s' % (res.message or '?'))\n"
     "    except Exception as e:\n"
     "        _kill_release_report = '/release failed: %s' % e\n"
     "    try:\n"
     "        _node.get_logger().warn('Pilot kill switch: ' + _kill_release_report)\n"
     "    except Exception:\n"
     "        pass\n"
     "\n"
     "\n"
     "def _raise_if_killed(where):\n"
     "    \"\"\"pg1h (A-06): in the program's thread -- the kill switch was seen in this flight: wait for the /release thread\n"
     "    (bounded), then end the program.\"\"\"\n"
     "    why = _kill_poll()\n"
     "    if why is None:\n"
     "        return\n"
     "    t = _kill_thread\n"
     "    if t is not None and t is not threading.current_thread():\n"
     "        t.join(timeout=5.0)\n"
     "    text = 'pilot %s: the Pi released the vehicle (%s) -- %s ended, program stopped' % (\n"
     "        why, _kill_release_report or '/release still pending', where)\n"
     "    print(text)\n"
     "    raise KillSwitchStop(4, text)\n")
edit('A-06 pilot_has_control',
     "    if not s.armed:\n"
     "        return False, ''\n"
     "    if s.mode == 'AUTO.LAND' and _own_auto_land:\n"
     "        return False, ''\n",
     "    if not s.armed:\n"
     "        return False, ''\n"
     "    if _kill_poll() is not None:   # pg1h (A-06): seen in this flight -> the pilot's until the disarm\n"
     "        return True, 'RC: ' + _kill_seen\n"
     "    if s.mode == 'AUTO.LAND' and _own_auto_land:\n"
     "        return False, ''\n")

# ---------------------------------------------------------------- A-03: посадка по потере пола до подтверждения
edit('A-03 floor_lost',
     "def _floor_lost(why, where):\n"
     "    \"\"\"r2jv11m3fl3c (В2): the floor hold is lost -- land once per flight (navigate_wait, hover and the floor watcher\n"
     "    share it, so the landing is not sent twice). True if this call asked for the landing.\"\"\"\n"
     "    global _floor_landing\n"
     "    with _floor_land_lock:\n"
     "        if _floor_landing:\n"
     "            return False\n"
     "        _floor_landing = True\n"
     "    _node.get_logger().error('Floor hold lost: %s -- landing (%s)' % (why, where))\n"
     "    _land_if_offboard()\n"
     "    return True\n",
     "def _floor_land_reason():\n"
     "    \"\"\"pg1h (A-03): why this flight must land because of the floor: the floor is lost now, or a floor-loss landing was\n"
     "    asked in this flight and is not confirmed yet (the floor coming back does not cancel it). None otherwise.\"\"\"\n"
     "    why = _floor_flight_reason()\n"
     "    if why is None and _floor_land_pending is not None and not _floor_landing:\n"
     "        why = 'floor-loss landing not confirmed yet (%s)' % _floor_land_pending\n"
     "    return why\n"
     "\n"
     "\n"
     "def _floor_lost(why, where):\n"
     "    \"\"\"r2jv11m3fl3c (В2): the floor hold is lost -- land (navigate_wait, hover and the floor watcher share it, so the\n"
     "    landing is not sent twice). True if this call asked for the landing.\n"
     "\n"
     "    pg1h (A-03, audit 12-15.12): pg1g set _floor_landing BEFORE its single attempt, so an attempt that was refused (the\n"
     "    pilot guard had no fresh state, set_mode failed) was never repeated and the program flew on. Now _floor_landing (no\n"
     "    more attempts in this flight) is set only once /mavros/state CONFIRMS the landing in AUTO.LAND (a disarm ends the\n"
     "    flight: its disarm edge clears everything, nothing is marked -- review Н1). Until then\n"
     "    the landing is asked again every _FLOOR_LAND_RETRY_S while the drone is armed in OFFBOARD (each attempt goes through\n"
     "    _land_if_offboard and the pilot guard: another mode is never touched), and navigate() sends no new target.\"\"\"\n"
     "    global _floor_landing, _floor_land_pending, _floor_land_try_t, _floor_land_busy\n"
     "    with _floor_land_lock:\n"
     "        now = time.monotonic()\n"
     "        if _floor_landing or _floor_land_busy:\n"
     "            return False\n"
     "        if _floor_land_try_t is not None and 0.0 <= now - _floor_land_try_t < _FLOOR_LAND_RETRY_S:\n"
     "            return False\n"
     "        _floor_land_busy = True\n"
     "        _floor_land_try_t = now\n"
     "        seq = _flight_seq\n"
     "        if _floor_land_pending is None:\n"
     "            _floor_land_pending = why\n"
     "    try:\n"
     "        _node.get_logger().error('Floor hold lost: %s -- landing (%s)' % (why, where))\n"
     "        _land_if_offboard()\n"
     "        end = time.monotonic() + _FLOOR_LAND_CONFIRM_S\n"
     "        while True:\n"
     "            known, armed, mode = _fcu_mode_state()\n"
     "            if known and not armed:   # review Н1: disarmed -- that flight is over and its disarm edge cleared the flags;\n"
     "                return True           # nothing is marked, or the mark would leak into the next flight of this process\n"
     "            if known and mode == 'AUTO.LAND':\n"
     "                with _floor_land_lock:\n"
     "                    if _flight_seq == seq:   # still the same flight\n"
     "                        _floor_landing = True\n"
     "                return True\n"
     "            if time.monotonic() >= end:\n"
     "                break\n"
     "            time.sleep(0.1)\n"
     "        _node.get_logger().warn('Floor-loss landing not confirmed (%s) -- asked again in %.0f s while armed in OFFBOARD'\n"
     "                                % ('armed=%s mode=%s' % (armed, mode or '?') if known else 'FCU state unknown',\n"
     "                                   _FLOOR_LAND_RETRY_S))\n"
     "        return True\n"
     "    finally:\n"
     "        with _floor_land_lock:\n"
     "            _floor_land_busy = False\n")
edit('A-03 watcher',
     "    if not (s['ok'] and s['connected'] and s['armed'] and s['mode'] == 'OFFBOARD'):\n"
     "        return None\n"
     "    return _floor_flight_reason()\n",
     "    if not (s['ok'] and s['connected'] and s['armed'] and s['mode'] == 'OFFBOARD'):\n"
     "        return None\n"
     "    return _floor_land_reason()   # pg1h (A-03): also a landing asked before and not confirmed\n")

# ---------------------------------------------------------------- navigate(): A-06 отметка, A-01 аренда, A-03 нет новой цели
edit('navigate head',
     "def navigate(**kwargs):\n"
     "    global _arm_ref_z, _auto_arm_ok_t, _floor_target_sent\n"
     "    _init()\n",
     "def navigate(**kwargs):\n"
     "    global _arm_ref_z, _auto_arm_ok_t, _floor_target_sent, _commanded\n"
     "    _init()\n"
     "    _commanded = True       # pg1h (A-06): this process commands flight -- its kill-switch watch is on\n")
edit('navigate lease and floor',
     "        res.message = 'navigate refused: ' + reason\n"
     "        return res\n"
     "    # r2jv11m3fl: floor hold. A takeoff from the ground",
     "        res.message = 'navigate refused: ' + reason\n"
     "        return res\n"
     "    # pg1h (A-01): no takeoff unless simple_offboard listens to this process's script lease (the last insurance when\n"
     "    # the program dies). Only a refusal: nothing is sent.\n"
     "    if req.auto_arm and not armed:\n"
     "        why = _lease_listener_missing()\n"
     "        if why is not None:\n"
     "            res = srv.Navigate.Response()\n"
     "            res.success = False\n"
     "            res.message = 'navigate refused: ' + why\n"
     "            print('takeoff refused: ' + res.message)\n"
     "            return res\n"
     "    # pg1h (A-03): the floor hold is lost in this flight (or its landing is not confirmed yet): no new target --\n"
     "    # navigate_wait asks for the landing again instead.\n"
     "    if FLOOR_HOLD and _floor_ref is not None and armed:\n"
     "        why = _floor_land_reason()\n"
     "        if why is not None:\n"
     "            res = srv.Navigate.Response()\n"
     "            res.success = False\n"
     "            res.message = FLOOR_LOST_REFUSAL + why\n"
     "            return res\n"
     "    # r2jv11m3fl: floor hold. A takeoff from the ground")
edit('A-01 lease function',
     "def _stop_script_lease():\n",
     "def _lease_listener_missing():\n"
     "    \"\"\"pg1h (A-01, audit 12-15.12): None when simple_offboard subscribes to LEASE_TOPIC, else why a takeoff is refused.\n"
     "    The lease is the last insurance when the program dies (simple_offboard lands); the repository's simple_offboard\n"
     "    (c8c180d1) has no lease, so an image built from it would leave a dead program's drone flying. Waits up to\n"
     "    _LEASE_SUB_WAIT_S for the ROS graph (discovery). Fails closed: no answer = no subscriber.\"\"\"\n"
     "    end = time.monotonic() + _LEASE_SUB_WAIT_S\n"
     "    err = ''\n"
     "    while True:\n"
     "        try:\n"
     "            if int(_node.count_subscribers(LEASE_TOPIC)) > 0:\n"
     "                return None\n"
     "        except Exception as e:\n"
     "            err = ' (%s)' % e\n"
     "        if should_land or time.monotonic() >= end:\n"
     "            break\n"
     "        time.sleep(0.1)\n"
     "    return ('nobody listens to the script lease %s%s: simple_offboard without the lease would leave the drone flying '\n"
     "            'if this program died -- takeoff refused' % (LEASE_TOPIC, err))\n"
     "\n"
     "\n"
     "def _stop_script_lease():\n")

edit('A-06 navigate send (review Н2)',
     "        return result\n"
     "    return _call(_navigate_client, req, timeout=5.0)\n",
     "        return result\n"
     "    # pg1h (A-06, review Н2): the kill switch may have come after the check above (the floor rewrite reads telemetry):\n"
     "    # look again right before the request; one seen while it was out gets /release once more, AFTER it\n"
     "    if _kill_poll() is not None:\n"
     "        res = srv.Navigate.Response()\n"
     "        res.success = False\n"
     "        res.message = 'navigate refused: ' + _no_control_reason(True, True, 'OFFBOARD')\n"
     "        return res\n"
     "    res = _call(_navigate_client, req, timeout=5.0)\n"
     "    if _kill_seen is not None:\n"
     "        _kill_release()\n"
     "    return res\n")

# ---------------------------------------------------------------- A-04 land() помечает свою посадку
edit('A-04 land',
     "def land():\n"
     "    _init()\n"
     "    why = _pilot_guard('/land')   # pg1\n"
     "    if why:\n"
     "        res = Trigger.Response()\n"
     "        res.success = False\n"
     "        res.message = 'pilot/failsafe has control (%s), not landing' % why   # 'has control' -> _LAND_NOT_OURS\n"
     "        return res\n"
     "    return _call(_land_client, Trigger.Request(), timeout=15.0)\n",
     "def land():\n"
     "    global _own_auto_land\n"
     "    _init()\n"
     "    why = _pilot_guard('/land')   # pg1\n"
     "    if why:\n"
     "        res = Trigger.Response()\n"
     "        res.success = False\n"
     "        res.message = 'pilot/failsafe has control (%s), not landing' % why   # 'has control' -> _LAND_NOT_OURS\n"
     "        return res\n"
     "    # pg1h (A-04, audit 12-15.12): the AUTO.LAND this /land switches to is this script's own landing (texts, and the mission\n"
     "    # broker's \"pilot or failsafe?\" question). Set first, so the disarm edge of a ground-hold DISARM clears it; a refusal\n"
     "    # puts the old value back; a call that timed out keeps it only if AUTO.LAND came (as _land_if_offboard).\n"
     "    before = _own_auto_land\n"
     "    _own_auto_land = True\n"
     "    try:\n"
     "        res = _call(_land_client, Trigger.Request(), timeout=15.0)\n"
     "    except Exception as e:\n"
     "        known, armed, mode = _fcu_mode_state()\n"
     "        _own_auto_land = before or ('timed out' in str(e) and known and armed and mode == 'AUTO.LAND')\n"
     "        raise\n"
     "    if not res.success:\n"
     "        _own_auto_land = before\n"
     "    return res\n")

# ---------------------------------------------------------------- A-08 «взведён»: да / нет / неизвестно
edit('A-08 fcu_is_armed',
     "def _fcu_is_armed():\n"
     "    m = _fcu_state_msg\n"
     "    return bool(m is not None and getattr(m, 'armed', False))\n",
     "def fcu_armed(max_age=3.0):\n"
     "    \"\"\"pg1h (A-08, audit 12-15.12): is the vehicle armed -- True / False / None (not known: no /mavros/state within\n"
     "    max_age s, or the FCU link down). MAVROS reports a lost link (and its own start) as connected=False, armed=False:\n"
     "    that is \"not known\", never \"disarmed\". Cached data only, no service call.\"\"\"\n"
     "    s = get_fcu_status(max_age)\n"
     "    if not (s['ok'] and s['connected']):\n"
     "        return None\n"
     "    return bool(s['armed'])\n"
     "\n"
     "\n"
     "def _fcu_is_armed():\n"
     "    \"\"\"A bool for older callers (the mission broker 0.3.0 reads it as RealBackend.armed()). pg1h (A-08): `armed` of the\n"
     "    last State WITH the FCU link up -- a link-loss State no longer reads as \"disarmed\" while the drone may be in the air\n"
     "    (pg1g: False, so the broker neither tried a landing nor recorded the flight). Yes / no / not known: fcu_armed().\"\"\"\n"
     "    return bool(_fcu_armed_link_up)\n")

# ---------------------------------------------------------------- navigate_wait: A-06, A-03, A-10, A-12
edit('navigate_wait head',
     "    global _vision_abort\n"
     "    _init()\n"
     "    if tolerance_adaptive:\n",
     "    global _vision_abort\n"
     "    _init()\n"
     "    _raise_if_killed(phase)   # pg1h (A-06)\n"
     "    if tolerance_adaptive:\n")
edit('navigate_wait retry',
     "        if res.success:\n"
     "            break\n"
     "        if 'No local position' in res.message or 'position' in res.message.lower():\n",
     "        if res.success:\n"
     "            break\n"
     "        if res.message.startswith(FLOOR_LOST_REFUSAL):   # pg1h (A-03): no new target went out; ask for the landing (again)\n"
     "            _node.get_logger().error('Navigate failed: ' + res.message)\n"
     "            _floor_lost(res.message[len(FLOOR_LOST_REFUSAL):], phase)\n"
     "            return False\n"
     "        _raise_if_killed(phase)   # pg1h (A-06)\n"
     "        # pg1h (A-10): only simple_offboard's \"No local position\" is retried (the pose comes a moment after a mode switch);\n"
     "        # an arming failure (\"Arming timed out: <PX4 text>\") or another text that merely contains \"position\" is final\n"
     "        if 'No local position' in res.message:\n")
edit('navigate_wait loop',
     "    while rclpy.ok() and not should_land:\n"
     "        telem = get_telemetry(frame_id='navigate_target')\n",
     "    while rclpy.ok() and not should_land:\n"
     "        _raise_if_killed(phase)   # pg1h (A-06)\n"
     "        telem = get_telemetry(frame_id='navigate_target')\n")
edit('navigate_wait last_t', "    last_t = None      # wall time of previous sample\n",
     "    last_t = None      # time of the previous sample (pg1h A-12: monotonic, was wall time)\n")
edit('navigate_wait floor',
     "        floor_why = _floor_flight_reason()\n"
     "        if t.armed and floor_why is not None:\n",
     "        floor_why = _floor_land_reason()   # pg1h (A-03): also a landing asked before and not confirmed\n"
     "        if t.armed and floor_why is not None:\n")
edit('wait_watching_vision',
     "        time.sleep(min(_VISION_WD_PERIOD, left))\n"
     "        silence = _vision_silence_age()\n",
     "        time.sleep(min(_VISION_WD_PERIOD, left))\n"
     "        if _kill_poll() is not None:   # pg1h (A-06): the caller's loop ends the program at once\n"
     "            return\n"
     "        silence = _vision_silence_age()\n")

# ---------------------------------------------------------------- hover: A-06, A-03
edit('hover head',
     "    _init()\n"
     "    if not _set_mode_client.wait_for_service(timeout_sec=5.0):\n"
     "        raise Exception('Service %s not available' % _set_mode_client.srv_name)\n"
     "    reason = _no_control_reason(*_fcu_mode_state(wait=_FCU_STATE_WAIT))\n",
     "    _init()\n"
     "    _raise_if_killed('hover')   # pg1h (A-06)\n"
     "    if not _set_mode_client.wait_for_service(timeout_sec=5.0):\n"
     "        raise Exception('Service %s not available' % _set_mode_client.srv_name)\n"
     "    reason = _no_control_reason(*_fcu_mode_state(wait=_FCU_STATE_WAIT))\n")
edit('hover loop',
     "    while time.time() < deadline and not should_land:\n"
     "        known, armed, mode = _fcu_mode_state()\n"
     "        if known and armed and mode != 'OFFBOARD':\n"
     "            print('hover: pilot/failsafe has control (armed, mode=%s) -- stopped' % mode)\n",
     "    while time.time() < deadline and not should_land:\n"
     "        _raise_if_killed('hover')   # pg1h (A-06)\n"
     "        known, armed, mode = _fcu_mode_state()\n"
     "        if known and armed and mode != 'OFFBOARD':\n"
     "            print('hover: pilot/failsafe has control (armed, mode=%s) -- stopped' % mode)\n")
edit('hover floor', "        floor_why = _floor_flight_reason() if known and armed else None   # r2jv11m3fl\n",
     "        floor_why = _floor_land_reason() if known and armed else None   # r2jv11m3fl; pg1h (A-03)\n")

# ---------------------------------------------------------------- safe_land / _watch_descent: A-06, A-14
edit('safe_land doc',
     "    (sys.exit(2)). An unknown state cannot confirm touchdown. On timeout we\n"
     "    exit(3).\n",
     "    (pg1h A-14: LandingNotConfirmed, code 2; was sys.exit(2)) -- only when the\n"
     "    height at arm is known. An unknown state cannot confirm touchdown. On\n"
     "    timeout: LandingNotConfirmed, code 3 (was exit(3)).\n")
edit('safe_land kill',
     "    ref_z = _arm_ref_z\n"
     "    last_ref_z = _last_arm_ref_z\n"
     "\n",
     "    ref_z = _arm_ref_z\n"
     "    last_ref_z = _last_arm_ref_z\n"
     "    if _kill_poll() is not None:   # pg1h (A-06): the pilot's kill switch in this flight\n"
     "        print('safe_land: pilot %s -- the Pi released the vehicle, no commands sent' % _kill_seen)\n"
     "        return False\n"
     "\n")
edit('watch_descent doc',
     "    armed vehicle out of AUTO.LAND/OFFBOARD; exits the script on a fall\n"
     "    (sys.exit(2)) or when it does not land within timeout s (sys.exit(3)).\n",
     "    armed vehicle out of AUTO.LAND/OFFBOARD. pg1h (A-14): raises\n"
     "    LandingNotConfirmed (a SystemExit: the program still ends; pg1g called\n"
     "    sys.exit) on a fall (code 2) or when it does not land within timeout s\n"
     "    (code 3). Without the height at arm (ref_z None) a disarm cannot be told\n"
     "    from a fall: no fall verdict; a disarm that z < 0.20 does not confirm\n"
     "    returns False after 0.5 s.\n")
edit('watch_descent init', "    descent_ok_since = None\n    t0 = time.monotonic()\n",
     "    descent_ok_since = None\n    noref_since = None   # pg1h (A-14)\n    t0 = time.monotonic()\n")
edit('watch_descent fall',
     "        # Failsafe-disarm at altitude == drone fell.\n"
     "        if disarmed and (z == z) and z > 0.50 and not on_takeoff_level:\n"
     "            print('CRITICAL: failsafe disarm at altitude z=%.2f vz=%s -- drone fell from height'\n"
     "                  % (z, ('%.2f' % vz) if vz == vz else 'nan'))\n"
     "            sys.exit(2)\n"
     "\n"
     "        if (now - t0) > timeout:\n"
     "            z_str = ('%.2f' % z) if z == z else 'nan'\n"
     "            print('LAND TIMEOUT: drone failed to descend, z=%s' % z_str)\n"
     "            sys.exit(3)\n",
     "        # Failsafe-disarm at altitude == drone fell. pg1h (A-14): only against the height at arm -- without it a disarmed\n"
     "        # drone on the ground with a high EKF z (e6b1 26.11: 1.27 m) was called a fall\n"
     "        if disarmed and ref_z is not None and (z == z) and z > 0.50 and not on_takeoff_level:\n"
     "            text = ('CRITICAL: failsafe disarm at altitude z=%.2f vz=%s -- drone fell from height'\n"
     "                    % (z, ('%.2f' % vz) if vz == vz else 'nan'))\n"
     "            print(text)\n"
     "            raise LandingNotConfirmed(2, text)\n"
     "\n"
     "        # pg1h (A-14): disarmed, the height at arm unknown, z not under 0.20: neither landed nor fell can be said\n"
     "        if disarmed and ref_z is None and not (z == z and z < 0.20):   # under 0.20: the old landed check decides (review М2)\n"
     "            if noref_since is None:\n"
     "                noref_since = now\n"
     "            elif now - noref_since >= 0.5:\n"
     "                print('safe_land: disarmed, but the height at arm is unknown (this script did not arm the drone) -- '\n"
     "                      'touchdown not confirmed (z=%s)' % (('%.2f' % z) if z == z else 'nan'))\n"
     "                return False\n"
     "        else:\n"
     "            noref_since = None\n"
     "\n"
     "        if (now - t0) > timeout:\n"
     "            z_str = ('%.2f' % z) if z == z else 'nan'\n"
     "            text = 'LAND TIMEOUT: drone failed to descend, z=%s' % z_str\n"
     "            print(text)\n"
     "            raise LandingNotConfirmed(3, text)\n")


def build(text):
    """pg1g text -> pg1h text. Every replaced string occurs exactly once at its turn; then A-12: time.time() -> time.monotonic()."""
    for name, old, new in EDITS:
        n = text.count(old)
        assert n == 1, '%s: found %d times' % (name, n)
        text = text.replace(old, new)
    n = text.count('time.time()')
    assert n == 19, 'A-12: time.time() found %d times (pg1g: 19)' % n
    text = text.replace('time.time()', 'time.monotonic()')   # pg1h (A-12): a wall-clock step no longer moves deadlines or the jump guard
    assert 'time.time' not in text and 'sys.exit(' not in text.split('def _watch_descent', 1)[1]
    return text


def main():
    raw = open(SRC, 'rb').read()
    assert hashlib.sha256(raw).hexdigest() == SHA_PG1G, 'base is not pg1g 6972e3c1'
    s = build(raw.decode('utf-8'))
    assert not os.path.lexists(OUT), 'files/drone.py already exists - not overwriting'
    with open(OUT, 'xb') as f:
        f.write(s.encode('utf-8'))
    print('pg1h drone.py', hashlib.sha256(s.encode('utf-8')).hexdigest())


if __name__ == '__main__':
    main()
