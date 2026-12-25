# -*- coding: utf-8 -*-
# run_proverka.py (Claude, 04.12.2026, пускачи Мака, шаг proverka; правка по независимой проверке review_pg1f_step_20261204, часть B).
# ТОЛЬКО ЧТЕНИЕ: «ПРОВЕРКА ДРОНА» одной кнопкой - запускает подряд готовые пускачи «только чтение» и пишет один итог.
# Сам к дрону не подключается и ничего не меняет: всё делают те же пускачи, что запускались по одному.
# Запуск - 99_PROVERKA_DRONA_e6b1.command (главный чат может сам; предел времени у чата - не меньше 10 минут).
#
# Три вида ответа по шагу (Б-С1):
#   «в норме»   - шаг ОЦЕНЁН: либо само окно судит состояние кодом выхода (83, 94/94f), либо кнопка сверила вывод с ожидаемым (91f, 60);
#   «прочитано» - прочитано, оценки нет, показаны цифры (90, 95): порогов здесь никто не придумывал;
#   плохие      - НЕ ТАК / ОТКАЗ / НЕ ОТВЕТИЛ / ОШИБКА / НЕ ЗАПУЩЕН.
# Шаги:
#   83  - код окна;
#   91f - код 0 значит только «прочитано», поэтому судит кнопка: drone.py = pg1e или pg1f, все 7 мест (5 floor_hold + 2 файла служб),
#         пакет из оверлея r2j, служба bumblebee active. Ожидаемые суммы - из pg1f_drone/run_pg1f.py (здесь не повторяются);
#   94, 94f, 94g, 94h или 94i (Б-С2) - по сумме drone.py из 91f: pg1e -> pg1_drone/94, pg1f -> pg1f_drone/94f, pg1g -> pg1g_drone/94g (05.12),
#         pg1h -> pg1h_drone/94h (15.12), pg1i -> pg1i_drone/94i (17.12; pg1i ставится поверх pg1g, как pg1h); сторож не опознан -> шаг не запускается;
#   90, 95 - «прочитано» и цифры;
#   60  - судит кнопка: сервер стоит и равен пакету, обе службы active+enabled, взведён=false. 15.12: пакетов два - 0.3.0 (bb_mission/60) и
#         0.3.1 (bb_mission_031/60), по порядку BBM. К следующему окну - только если предыдущее дочитало сверку и сказало ровно
#         «СТОИТ ДРУГОЕ или не всё»; любой другой ответ (не стоит, отказ, нет ответа) - итог шага. В итоге названо, с каким пакетом совпало.
# Окно, которое не проходит правило «ТОЛЬКО ЧТЕНИЕ» (is_read_only), не запускается. Повторов нет: что не прочиталось - так и написано.
# Коды: 0 всё в норме (все оценённые шаги в норме, все остальные прочитаны); 5 есть «не так», отказ или шаг не запущен; 4 отказ до начала;
#       128+N - кнопку прервали сигналом N; 129 - также если не стало окна, которое её запустило (окно текущего шага при этом остановлено).
import collections
import os
import re
import select
import signal
import subprocess
import sys
import time

sys.dont_write_bytecode = True      # не оставлять __pycache__ в lib/ и pg1f_drone/
HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(KIT, 'lib'))
import bb_mac as bb  # noqa: E402
sys.path.insert(0, os.path.join(KIT, 'pg1f_drone'))
import run_pg1f as pf  # noqa: E402      таблица сумм сторожа и 7 мест - только оттуда
sys.path.insert(0, os.path.join(KIT, 'pg1g_drone'))
import run_pg1g as pgg  # noqa: E402     05.12: сумма pg1g - только оттуда
sys.path.insert(0, os.path.join(KIT, 'pg1h_drone'))
import run_pg1h as pgh  # noqa: E402     15.12: сумма pg1h - только оттуда
sys.path.insert(0, os.path.join(KIT, 'pg1i_drone'))
import run_pg1i as pgi  # noqa: E402     17.12: сумма pg1i - только оттуда
sys.path.insert(0, os.path.join(KIT, 'led_drone'))
import run_led as pled  # noqa: E402     05.12: notify_manager.py led_idle - второе допустимое значение места nm (сумма только оттуда)

# (номер, что, окно, вид): code - судит код окна; guard, bbm - судит кнопка; read - только прочитано; node - окно выбирается по сторожу
ITEMS = [
    ('83', 'HEARTBEAT 4 Гц на полётнике', 'hb4/83_proverka_hb4_e6b1.command', 'code'),
    ('91f', 'сторож и floor_hold: файлы', 'pg1f_drone/91f_sverka_pg1f_e6b1.command', 'guard'),
    ('94', 'узел floor_frame работает', '', 'node'),
    ('90', 'частоты состояния и пульта', 'pg1_chtenie/90_chastoty_e6b1.command', 'read'),
    ('95', 'дальномер и загрузка Pi', 'diag_floor/95_chastota_floor_e6b1.command', 'read'),
    ('60', 'сервер заданий bb_mission', '', 'bbm'),
]
NODE = {'pg1e': ('94', 'pg1_drone/94_sostoyanie_uzla_pg1_e6b1.command'),
        'pg1f': ('94f', 'pg1f_drone/94f_sostoyanie_uzla_pg1f_e6b1.command'),
        'pg1g': ('94g', 'pg1g_drone/94g_sostoyanie_uzla_pg1g_e6b1.command'),      # 05.12
        'pg1h': ('94h', 'pg1h_drone/94h_sostoyanie_uzla_pg1h_e6b1.command'),      # 15.12
        'pg1i': ('94i', 'pg1i_drone/94i_sostoyanie_uzla_pg1i_e6b1.command')}      # 17.12
# 15.12: окна 60 по порядку (версия, окно); пустое окно в ITEMS у шага bbm - значит «по этому списку»
BBM = [('0.3.0', 'bb_mission/60_sverka_bb_mission_e6b1.command'),
       ('0.3.1', 'bb_mission_031/60_sverka_bb_mission_031_e6b1.command')]
BBM_OTHER = 'СТОИТ ДРУГОЕ или не всё'      # = STATE_TEXT['installed_other_or_partial'] в run_bb_mission.py (обеих версий)
CTX_KEYS = ['ls', 'li', 'fs', 'fi', 'cm', 'nm', 'wm']      # 5 мест floor_hold + 2 файла служб (суммы - в run_pg1f.py)

READ_ONLY_LINE = re.compile(r'^echo "ТОЛЬКО ЧТЕНИЕ[,: ]')
FORBIDDEN = re.compile(r'\[\[ -t 0|--safety|bb_tools|run_\w+\.py (install|rollback)')      # так устроены окна «МЕНЯЕТ ДРОН»
KEEP = re.compile(r'^\s*(ИТОГ|НЕ ТАК|СТОП|ВНИМАНИЕ|К СВЕДЕНИЮ)')
FIRST = re.compile(r'^(НЕ ТАК|СТОП|ВНИМАНИЕ)')
# в окно Терминала не пускаем: управляющие знаки (и табуляцию), C1, знаки разворота текста и разделители строк Юникода
CTRL = re.compile('[' + ''.join(chr(a) + '-' + chr(b) for a, b in ((0x00, 0x1f), (0x7f, 0x9f), (0x200e, 0x200f), (0x2028, 0x202e), (0x2066, 0x2069))) + ']')      # коды знаков - числами, без самих знаков в тексте
MAX_LEN = 300
MAX_LINES = 6
TIMEOUT_S = 600      # предел одного окна
KILL_WAIT_S = 10     # после SIGTERM зависшему окну - столько до SIGKILL
DRAIN_S = 5          # окно вышло, а его вывод кто-то держит: ждём не дольше этого
RUNNING = [None]     # окно, которое работает сейчас (для остановки по сигналу)
PARENT = [None]      # кто запустил кнопку (окно 99): если его не стало, шаг не должен остаться работать в фоне

Row = collections.namedtuple('Row', 'num what state verdict lines')      # state: norm (оценено, в норме) | read (прочитано) | bad


def clean(s):
    """Строка для окна: без управляющих знаков, не длиннее MAX_LEN."""
    s = CTRL.sub('?', s)
    return s if len(s) <= MAX_LEN else s[:MAX_LEN - 1] + '…'


def is_read_only(path):
    """Правило 6 CLAUDE.md и Б-М1: первая строка ровно #!/bin/zsh; вторая - echo "ТОЛЬКО ЧТЕНИЕ..." и больше ничего (ровно две кавычки,
    кончается кавычкой, без $ ` \\ и без слов «МЕНЯЕТ ДРОН»); в файле нет того, чем отличаются окна «МЕНЯЕТ ДРОН»."""
    try:
        with open(path, encoding='utf-8', newline='') as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return False
    lines = text.split('\n')
    if len(lines) < 2 or lines[0] != '#!/bin/zsh':
        return False
    l2 = lines[1]
    if not READ_ONLY_LINE.match(l2) or not l2.endswith('"') or l2.count('"') != 2:
        return False
    if re.search(r'[$`\\]', l2) or 'МЕНЯЕТ ДРОН' in l2:
        return False
    return not FORBIDDEN.search(text)


class ParentGone(Exception):
    """Процесса, запустившего кнопку, больше нет (окно 99 убито или закрыто)."""


def _killpg(pid, sig):
    try:
        os.killpg(pid, sig)
    except OSError:
        pass


def run_one(path, out_file, timeout_s, drain_s=DRAIN_S):
    """Запускает одно окно без вопросов (BB_NO_PAUSE=1, ввод закрыт, своя группа процессов).
    Ответ (код | None при зависании, текст, держал ли кто-то вывод после выхода окна). Б-М4а: ждём выхода ОКНА, а не конца его трубы:
    если после выхода вывод держит внук, ждём не дольше drain_s, останавливаем группу и берём то, что прочитано."""
    env = dict(os.environ, BB_NO_PAUSE='1')
    p = subprocess.Popen(['/bin/zsh', path], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                         cwd=os.path.dirname(path), start_new_session=True, bufsize=0)
    RUNNING[0] = p
    fd = p.stdout.fileno()
    buf, state = [], {'eof': False}

    def pump(wait_s):
        if state['eof']:
            time.sleep(wait_s)
            return
        r, _, _ = select.select([fd], [], [], wait_s)
        if r:
            chunk = os.read(fd, 65536)
            if chunk:
                buf.append(chunk)
            else:
                state['eof'] = True

    rc, hung, held = None, False, False
    t0 = time.monotonic()
    t_exit = t_term = None
    try:
        while True:
            now = time.monotonic()
            if PARENT[0] is not None and os.getppid() != PARENT[0]:
                _stop_running()
                raise ParentGone()
            if rc is None:
                rc = p.poll()
                if rc is not None:
                    t_exit = now
            if rc is not None and state['eof']:
                break
            if rc is not None and now - t_exit >= drain_s:
                held = True
                break
            if rc is None and not hung and now - t0 >= timeout_s:
                hung, t_term = True, now
                _killpg(p.pid, signal.SIGTERM)
            if rc is None and hung and t_term is not None and now - t_term >= KILL_WAIT_S:
                t_term = None
                _killpg(p.pid, signal.SIGKILL)
            if rc is None and hung and now - t0 >= timeout_s + KILL_WAIT_S + 15:
                break                                   # не умерло и после SIGKILL: больше не ждём
            pump(0.05)
        if held or hung:                                # остатки группы окна - остановить, прочитанное сохранить
            _killpg(p.pid, signal.SIGTERM)
            t = time.monotonic()
            while not state['eof'] and time.monotonic() - t < 1.0:
                pump(0.05)
            _killpg(p.pid, signal.SIGKILL)
            t = time.monotonic()
            while not state['eof'] and time.monotonic() - t < 0.5:
                pump(0.05)
    finally:
        RUNNING[0] = None
        try:
            p.stdout.close()
        except OSError:
            pass
    text = b''.join(buf).decode('utf-8', 'replace')
    bb.write_new(out_file, text)
    return (None if hung else rc), text, held


def bad_of(rc):
    if rc is None:
        return 'НЕ ОТВЕТИЛ'
    if rc == 5:
        return 'НЕ ТАК'
    if rc == 4:
        return 'ОТКАЗ, не прочитано'
    return 'ОШИБКА, код ' + str(rc)


def guard_table():
    """Ожидаемое для 91f - из pg1f_drone/run_pg1f.py. Таблица не той формы - ValueError (оценивать нечем)."""
    hx = re.compile(r'[0-9a-f]{64}')
    try:
        t = {'pg1e': pf.SHA['drone_old'], 'pg1f': pf.SHA['drone_new'], 'pg1g': pgg.SHA['drone_new'], 'pg1g_old': pgg.SHA['drone_old'],
             'pg1h': pgh.SHA['drone_new'], 'pg1h_old': pgh.SHA['drone_old'], 'pg1i': pgi.SHA['drone_new'], 'pg1i_old': pgi.SHA['drone_old'], 'dr_rel': pf.ROWS[0][1], 'dr_key': pf.ROWS[0][0],
             'ctx': [(c[0], c[1], c[2]) for c in pf.CTX], 'prefix': pf.PKGPREFIX}
    except (AttributeError, KeyError, IndexError, TypeError) as e:
        raise ValueError('в pg1f_drone/run_pg1f.py нет таблицы сумм (' + type(e).__name__ + ')')
    ok = (isinstance(t['pg1e'], str) and isinstance(t['pg1f'], str) and hx.fullmatch(t['pg1e']) and hx.fullmatch(t['pg1f']) and t['pg1e'] != t['pg1f']
          and isinstance(t['pg1g'], str) and hx.fullmatch(t['pg1g']) and t['pg1g'] not in (t['pg1e'], t['pg1f']) and t['pg1g_old'] == t['pg1f']
          and isinstance(t['pg1h'], str) and hx.fullmatch(t['pg1h']) and t['pg1h'] not in (t['pg1e'], t['pg1f'], t['pg1g']) and t['pg1h_old'] == t['pg1g']
          and isinstance(t['pg1i'], str) and hx.fullmatch(t['pg1i']) and t['pg1i'] not in (t['pg1e'], t['pg1f'], t['pg1g'], t['pg1h']) and t['pg1i_old'] == t['pg1g']
          and t['dr_key'] == 'dr' and [c[0] for c in t['ctx']] == CTX_KEYS and all(isinstance(c[2], str) and hx.fullmatch(c[2]) for c in t['ctx'])
          and isinstance(t['prefix'], str) and t['prefix'].startswith('/'))
    if not ok:
        raise ValueError('таблица сумм в pg1f_drone/run_pg1f.py не той формы (ждали pg1e, pg1f, pg1g после pg1f, pg1h и pg1i после pg1g и 7 мест ' + ' '.join(CTX_KEYS) + ')')
    return t


def judge_guard(text):
    """91f. Ответ (в норме?, какой сторож: 'pg1e' | 'pg1f' | 'pg1g' | 'pg1h' | 'pg1i' | None, причины «не так»). Сторож называется только по дочитанной сверке."""
    try:
        t = guard_table()
    except ValueError as e:
        return False, None, [str(e)]
    if not re.search(r'(?m)^BB_PG1_CHECK_DONE\s*$', text):
        return False, None, ['сверка не дошла до конца (нет строки BB_PG1_CHECK_DONE)']
    files = {}
    for m in re.finditer(r'(?m)^PF_FILE (\S+) (\S+) (\S+)', text):
        files.setdefault(m.group(1), []).append((m.group(2), m.group(3)))
    why = []

    def one(key, rel):
        got = files.get(key, [])
        if len(got) != 1:
            why.append('строка PF_FILE ' + key + ' (' + rel + ') встречается ' + str(len(got)) + ' раз, ждали 1')
            return None
        if got[0][0] != rel:
            why.append('строка PF_FILE ' + key + ' про другой файл: ' + got[0][0] + ', ждали ' + rel)
            return None
        return got[0][1]

    guard = None
    dr = one(t['dr_key'], t['dr_rel'])
    if dr is not None:
        guard = 'pg1e' if dr == t['pg1e'] else 'pg1f' if dr == t['pg1f'] else 'pg1g' if dr == t['pg1g'] else 'pg1h' if dr == t['pg1h'] else 'pg1i' if dr == t['pg1i'] else None
        if guard is None:
            why.append('drone.py не pg1e, не pg1f, не pg1g, не pg1h и не pg1i: на дроне ' + dr)
    for key, rel, want in t['ctx']:
        got = one(key, rel)
        ok_alt = (key == 'nm' and rel == pled.ROWS[0][1] and got == pled.SHA['nm_new'] and want == pled.SHA['nm_old'])      # 05.12: led_idle
        if got is not None and got != want and not ok_alt:
            why.append('файл ' + rel + ': на дроне ' + got + ', ждали ' + want)
    pp = re.findall(r'(?m)^PF_PKGPREFIX (.*)$', text)
    if len(pp) != 1 or pp[0].strip() != t['prefix']:
        why.append('пакет bumblebee не из оверлея r2j: ' + (pp[0].strip() if len(pp) == 1 else 'строк PF_PKGPREFIX ' + str(len(pp))))
    sv = re.findall(r'(?m)^PF_SVC bumblebee(?: (.*))?$', text)
    if len(sv) != 1 or sv[0].strip() != 'active':
        why.append('служба bumblebee не active: ' + ((sv[0].strip() or 'нет ответа') if len(sv) == 1 else 'строк PF_SVC bumblebee ' + str(len(sv))))
    return (not why and guard is not None), guard, why


BBM_GOOD_UNITS = 'active=active enabled=enabled | дверь песочницы: active=active enabled=enabled'


def judge_bbm(text):
    """60. Три строки окна (run_bb_mission.py, режим check), каждая ровно один раз. Ответ (в норме?, причины «не так»)."""
    why = []

    def one(what, rx):
        got = re.findall(rx, text)
        if len(got) != 1:
            why.append('строка «' + what + '» встречается ' + str(len(got)) + ' раз, ждали 1')
            return None
        return got[0].strip()

    srv = one('Сервер заданий на дроне', r'(?m)^\s*Сервер заданий на дроне: (.*)$')
    if srv is not None:
        m = re.match(r'СТОИТ, все файлы равны пакету\.\s+Файлы: same=(\d+) have=(\d+) total=(\d+)(?: |$)', srv)
        if not m or not (int(m.group(1)) == int(m.group(2)) == int(m.group(3)) > 0):
            why.append('сервер заданий: ' + srv)
    un = one('Службы', r'(?m)^\s*Службы: (.*)$')
    if un is not None and un != BBM_GOOD_UNITS:
        why.append('службы не обе active и enabled: ' + un)
    ar = one('Дрон: взведён=', r'(?m)^\s*Дрон: взведён=([^;\n]*);')
    if ar is not None and ar != 'false':
        why.append('взведён=' + (ar or 'пусто') + ' (ждали false)')
    return not why, why


def judge(kind, rc, text):
    """Ответ (state, вердикт, свои строки, сторож). «в норме» - только там, где есть оценка."""
    if rc != 0:
        return 'bad', bad_of(rc), [], None
    if kind == 'code':
        return 'norm', 'в норме', [], None
    if kind == 'read':
        return 'read', 'прочитано (без оценки)', [], None
    if kind == 'guard':
        ok, guard, why = judge_guard(text)
        name = 'сторож ' + guard if guard else 'сторож не опознан'
        return ('norm' if ok else 'bad'), ('в норме' if ok else 'НЕ ТАК') + ' (' + name + ')', ['НЕ ТАК: ' + w for w in why], guard
    if kind == 'bbm':
        ok, why = judge_bbm(text)
        return ('norm' if ok else 'bad'), ('в норме' if ok else 'НЕ ТАК'), ['НЕ ТАК: ' + w for w in why], None
    return 'bad', 'ОШИБКА: неизвестный вид шага «' + str(kind) + '»', [], None


def pick_lines(text, file_name):
    """Б-М2: строки окна для итога - сначала «НЕ ТАК», «СТОП», «ВНИМАНИЕ», потом остальные; если не все - сказано, сколько ещё."""
    keep = list(dict.fromkeys(l.strip() for l in text.split('\n') if KEEP.match(l)))
    keep = [l for l in keep if FIRST.match(l)] + [l for l in keep if not FIRST.match(l)]
    out = keep[:MAX_LINES]
    if len(keep) > len(out):
        out.append('… и ещё ' + str(len(keep) - len(out)) + ' строк (см. файл ' + file_name + ')')
    return out


def _num(m):
    return m.group(1).replace('.', ',') if m else 'нет данных'


def notes(num, text):
    """Короткие сведения из вывода (итог не меняют, порогов нет)."""
    out = []
    if num == '90':
        m = re.search(r'(?m)^RC_LAST chancount=\d+ rssi=\d+ ch1-8=([0-9,]+)\s*$', text)
        if m:
            ch = [int(x) for x in m.group(1).split(',') if x]
            out.append('пульт: ' + ('выключен или не привязан (каналы 0)' if ch and max(ch) == 0 else 'на связи (каналы ' + m.group(1) + ')'))
        elif re.search(r'(?m)^RC_LAST none', text):
            out.append('пульт: сообщений нет')
    if num == '95':
        sq = re.search(r'(?m)^SEQ_SYS1_COMP1 got=(\d+) lost=(\d+)', text)
        out.append('дальномер на входе Pi ' + _num(re.search(r'(?m)^RATE DISTANCE_SENSOR\(132\)down \S+ ([0-9.]+) ', text)) + ' Гц; floor_frame считает '
                   + _num(re.search(r'(?m)^FF_RATE_HZ n=\d+ min=\S+ max=\S+ last=([0-9.]+)', text)) + ' Гц (статус '
                   + _num(re.search(r'(?m)^RATE /floor_frame/status ([0-9.]+) ', text)) + ' Гц); пакетов автопилота: '
                   + ('получено ' + sq.group(1) + ', пропущено ' + sq.group(2) if sq else 'нет данных'))
        m = re.search(r'(?m)^FR_TOPB\| %Cpu\(s\):.*?([0-9.]+) id', text)
        if m:
            out.append('процессор Pi свободен на ' + m.group(1).replace('.', ',') + ' %')
    return out


def _stop_running(grace_s=3.0):
    """Остановить окно, которое работает сейчас: SIGTERM всей его группе, через grace_s - SIGKILL."""
    p = RUNNING[0]
    if p is None:
        return False
    _killpg(p.pid, signal.SIGTERM)
    t = time.monotonic()
    while time.monotonic() - t < grace_s:
        try:
            if os.waitpid(p.pid, os.WNOHANG)[0] != 0:
                break
        except OSError:
            break
        time.sleep(0.05)
    _killpg(p.pid, signal.SIGKILL)
    return True


def _handlers(say):
    """Б-М4б: если кнопку прерывают (SIGTERM, SIGHUP, SIGINT), окно шага не остаётся работать в фоне."""
    def on_signal(signum, frame):
        stopped = _stop_running()                       # сначала остановить окно шага, потом слова (окна Терминала может уже не быть)
        try:
            say('ПРОВЕРКА ПРЕРВАНА (сигнал ' + str(signum) + ')' + (': окно текущего шага остановлено' if stopped else '') + '. Итога нет. На дроне ничего не менялось.')
        except OSError:
            pass
        raise SystemExit(128 + signum)
    old = {}
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        try:
            old[s] = signal.signal(s, on_signal)
        except ValueError:      # не главный поток: обработчики не ставятся
            pass
    return old


def bbm_other(rc, text):
    """15.12: окно 60 дочитало сверку (код 0) и ровно одна строка «Сервер заданий на дроне: СТОИТ ДРУГОЕ или не всё» - можно сверить со следующим пакетом."""
    got = re.findall(r'(?m)^\s*Сервер заданий на дроне: (.*)$', text)
    return rc == 0 and len(got) == 1 and got[0].strip().startswith(BBM_OTHER + ' ')


def run_items(kit_root, items, out_dir, say, timeout_s=TIMEOUT_S, node=None, drain_s=DRAIN_S, bbm=None):
    """Запускает окна по списку. Ответ - список Row."""
    node = NODE if node is None else node
    bbm = BBM if bbm is None else bbm
    rows, guard, guard_seen = [], None, False
    old = _handlers(say)
    PARENT[0] = os.getppid()

    def step(num, what, rel, kind):
        """Одно окно. Ответ (Row, запущено ли, код, текст, сторож)."""
        path = os.path.join(kit_root, rel)
        if not os.path.isfile(path):
            say(num + ' ' + what + ': нет файла ' + rel + ' - не запускаю.')
            return Row(num, what, 'bad', 'НЕТ ФАЙЛА ' + rel, []), False, None, '', None
        if not is_read_only(path):
            say(num + ' ' + what + ': окно ' + rel + ' не проходит правило «ТОЛЬКО ЧТЕНИЕ» - не запускаю.')
            return Row(num, what, 'bad', 'НЕ ЗАПУЩЕН: окно не проходит правило «ТОЛЬКО ЧТЕНИЕ»', []), False, None, '', None
        say(num + ' ' + what + ' ... (до минуты)')
        file_name = num + '_' + os.path.basename(rel) + '.txt'
        rc, text, held = run_one(path, bb.new_out_file(out_dir, file_name), timeout_s, drain_s)
        state, verdict, own, g = judge('code' if kind == 'node' else kind, rc, text)      # окно узла (94, 94f) судит себя кодом
        lines = own + pick_lines(text, file_name) + notes(num, text)
        if held:
            lines.append('К СВЕДЕНИЮ: окно вышло, но его вывод кто-то держал дольше ' + str(drain_s) + ' с - ждать не стал, прочитанное сохранено')
        return Row(num, what, state, verdict, [clean(l) for l in lines]), True, rc, text, g

    try:
        for num, what, rel, kind in items:
            if kind == 'node':
                if guard not in node:
                    why = 'неизвестно, какой сторож стоит' if guard is None else 'для сторожа ' + guard + ' нет окна узла'
                    rows.append(Row(num, what, 'bad', 'НЕ ЗАПУЩЕН: ' + why, [] if guard_seen else ['шаг сверки сторожа перед этим шагом не выполнялся']))
                    say(num + ' ' + what + ': ' + why + ' - не запускаю.')
                    continue
                num, rel = node[guard]
            if kind == 'bbm' and not rel:                   # 15.12: пакеты bb_mission по порядку
                if not bbm:
                    rows.append(Row(num, what, 'bad', 'НЕ ЗАПУЩЕН: нет списка окон 60', []))
                    continue
                before = []
                for i, (ver, r) in enumerate(bbm):
                    row, ran, rc, text, _ = step(num, what, r, kind)
                    if ran and i + 1 < len(bbm) and bbm_other(rc, text):
                        before.append('К СВЕДЕНИЮ: с пакетом bb_mission ' + ver + ' не совпало (на дроне СТОИТ ДРУГОЕ или не всё) - сверяю со следующим')
                        say('   ' + num + ': с пакетом ' + ver + ' не совпало (СТОИТ ДРУГОЕ или не всё), сверяю со следующим')
                        continue
                    verdict = row.verdict + (' (стоит bb_mission ' + ver + ')' if row.state == 'norm' else ' (сверка с bb_mission ' + ver + ')')
                    rows.append(row._replace(verdict=verdict, lines=before + row.lines))
                    if ran:
                        say('   ' + num + ': ' + verdict)
                    break
                continue
            row, ran, rc, text, g = step(num, what, rel, kind)
            if kind == 'guard' and ran:
                guard, guard_seen = g, True
            rows.append(row)
            if ran:
                say('   ' + num + ': ' + row.verdict)
    except ParentGone:
        try:
            say('ПРОВЕРКА ПРЕРВАНА: окна, из которого её запустили, больше нет; окно текущего шага остановлено. Итога нет. На дроне ничего не менялось.')
        except OSError:
            pass
        raise SystemExit(129)
    finally:
        PARENT[0] = None
        for s, h in old.items():
            signal.signal(s, signal.SIG_DFL if h is None else h)
    return rows


def report(rows, say):
    """Итог. Код 0 - только если все оценённые шаги «в норме», все остальные прочитаны и оценённых хотя бы один."""
    mark = {'norm': '  ✓ ', 'read': '  • ', 'bad': '  ✗ '}
    say('')
    say('ПРОВЕРКА ДРОНА - по шагам (✓ оценено, в норме; • прочитано, без оценки; ✗ не так или не прочитано):')
    for r in rows:
        say(mark.get(r.state, '  ✗ ') + r.num + ' ' + r.what + ': ' + r.verdict)
        for l in r.lines:
            say('        ' + l)
    norm = [r.num for r in rows if r.state == 'norm']
    read = [r.num for r in rows if r.state == 'read']
    bad = [r.num for r in rows if r.state not in ('norm', 'read')]
    names = lambda x: (', '.join(x) + ' (' + str(len(x)) + ')') if x else 'нет'
    say('')
    if bad or not norm:
        say('ИТОГ ПРОВЕРКИ ДРОНА: НЕ ВСЁ В НОРМЕ - ' + (names(bad) if bad else 'нет ни одного оценённого шага') + '. Оценено и в норме: ' + names(norm)
            + '. Только прочитано, без оценки: ' + names(read) + '. На дроне ничего не менялось. Скажите Claude.')
        return 5
    say('ИТОГ ПРОВЕРКИ ДРОНА: ВСЁ В НОРМЕ. Оценено и в норме: ' + names(norm) + '. Только прочитано, без оценки: ' + names(read)
        + '. На дроне ничего не менялось.')
    return 0


def main(argv, kit_root=None, items=None, node=None, timeout_s=TIMEOUT_S, bbm=None):
    ctx = bb.Ctx()
    ctx.assert_all()
    try:
        guard_table()
    except ValueError as e:
        bb.stop(str(e) + ': сторож оценить нечем. Ничего не запущено.', 4)
    items = ITEMS if items is None else items
    out = os.path.join(bb.out_dir(HERE), 'proverka_' + bb.stamp_now())
    if os.path.lexists(out):
        bb.stop('папка уже есть, не перезаписываю: ' + out, 4)
    os.makedirs(out)
    log = bb.Log(bb.new_out_file(out, 'ИТОГ.log'))
    log.say(bb.iso() + ' ПРОВЕРКА ДРОНА, ТОЛЬКО ЧТЕНИЕ, ' + ctx.name + ' ' + ctx.host + '; Мак ' + bb.mac_name() + '; выводы окон: ' + out)
    log.say('Запускаю подряд ' + str(len(items)) + ' проверок (около 5 минут). Окно не закрывать.')
    rows = run_items(kit_root or KIT, items, out, log.say, timeout_s, node, bbm=bbm)
    code = report(rows, log.say)
    log.add('# VERDICT ' + ('ALL_OK' if code == 0 else 'NOT_OK ' + ','.join(r.num for r in rows if r.state not in ('norm', 'read')))
            + ' judged_ok=' + ','.join(r.num for r in rows if r.state == 'norm') + ' read_only=' + ','.join(r.num for r in rows if r.state == 'read'))
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
