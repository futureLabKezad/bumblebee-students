# -*- coding: utf-8 -*-
# run_pg1i.py (Claude, 17.12.2026 по шагу pg1h от 15.12) - шаг pg1i_drone пускачей Мака: drone.py pg1g -> pg1i (pg1h + A-02: спуск больше 0,6 м одной командой
# не сажает; правки pg1h по аудиту 12-15.12: посадка по потере пола до подтверждения, стоп-тумблер CH8 -> /release, своя посадка, monotonic, взлёт только при слушателе аренды). СОБРАН из pg1h_drone/run_pg1h.py (а тот из pg1g_drone/run_pg1g.py, pg1f_drone/run_pg1f.py и pg1_drone/run_pg1.py) сборщиком make_pg1i_step.py (все отличия - список замен в нём): руками не править.
# Те же сборка скрипта Pi, разрешение и вердикты. Только третий дрон bumblebee-e6b1. Claude сам запускает только 91i и 94i (ТОЛЬКО ЧТЕНИЕ).
# check   (91i): что стоит сейчас - drone.py (6972e3c1 pg1g / edc2c854 pg1i), 5 мест floor_hold, 2 файла служб (notify_manager.py, wifi_manager.py - С1), оверлей, службы, стек, резервы. Ничего не меняет.
# install (92i): ОДНА замена drone.py 6972e3c1 (pg1g) -> edc2c854 (pg1i). Нужен gates/PG1I_E6B1_APPROVED.txt (пишет чат 1) и журнал 81 HB4 в ../hb4/out. После - ПЕРЕЗАГРУЗКА дрона (С2).
# rollback(93i): drone.py -> 6972e3c1 (pg1g) из резерва pg1i_guard_<метка>; текущий - в ~/bb_backup/pg1i_guard_rollback_<метка>. Ничего не удаляет. После - ПЕРЕЗАГРУЗКА дрона.
# node    (94i): ТОЛЬКО ЧТЕНИЕ после установки и перезагрузки: узел floor_frame, статус, TF, камера, sha файлов (drone.py = pg1i); к сведению - кто слушает /uas1/mavlink_source.
# Коды: 0 сделано и сверено (check: прочитано); 3 уже стоит; 4 отказ до изменений; 5 (node) условия не выполнены; 6 изменения начаты/итог неизвестен (СТОП).
# --generate-only / --from-raw ФАЙЛ - только для тестов на Маке.
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'lib'))
import bb_mac as bb  # noqa: E402

# ---- таблица (суммы - только здесь; копия для людей - gates/README.md) ----
SHA = {
    'drone_old': '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11', 'drone_new': 'edc2c854693e397ced47e8a09f73d1269c0a883e3abe45a831a4da7692c8a88f',      # pg1g -> pg1i
    'drone_fh': '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738',      # только подпись: drone.py floor_hold без сторожа (стоял до 04.12)
    'drone_r2j': 'fa6abf8b545b356ecdd5291417625ee77b58ef862fe7f3b00486dc8ef72d0c9c',
    'launch_fh': '4f2d1008e349eb648ca826998963178a1df05a8ac00a8ac51e57c490a2f48f36', 'lsrc_fh': '9e7c84cc8bbfb7c3bdeb4fc4539d00cd423cbeacb75861382c713407c496ef06',
    'floor_fh': '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959', 'cmake_fh': 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554',
    # С1 (проверка pg1g 04.12): файлы двух служб, которые правило pg1f называет по полному пути; на дроне должны быть ровно эти
    'notify_mgr': 'fcdbff2e0ae04796cbc0592a6e85ed068c1ae07ba3a9111bb3b9196c6777d5a3', 'wifi_mgr': 'eecf9ad43839745b7aa411057b11f799522dcff24b819a89c6516deb34af330a',
}
ROWS = [['dr', 'ros2_ws/src/bumblebee/examples/drone.py', SHA['drone_old'], SHA['drone_new'], 'drone', '-']]
CTX = [['ls', 'ros2_ws/src/bumblebee/launch/bumblebee.launch.py', SHA['lsrc_fh']],
       ['li', 'bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py', SHA['launch_fh']],
       ['fs', 'ros2_ws/src/bumblebee/src/python/floor_frame.py', SHA['floor_fh']],
       ['fi', 'bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py', SHA['floor_fh']],
       ['cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', SHA['cmake_fh']]]
CTX_FH = list(CTX)      # 5 мест floor_hold - как в pg1_drone
CTX_SVC = [['nm', 'ros2_ws/src/bumblebee/scripts/notify_manager.py', SHA['notify_mgr']],      # С1: 2 файла служб
           ['wm', 'ros2_ws/src/bumblebee/scripts/wifi_manager.py', SHA['wifi_mgr']]]
CTX = CTX_FH + CTX_SVC      # 7 мест: все должны быть ровно такими ДО установки
PKG_FILES = [('drone', 'files/drone.py', SHA['drone_new'])]     # порядок как [ordered] в run_pg1.ps1
TEMPLATES = {'check': 'pi/pg1i_check.sh', 'install': 'pi/pg1i_install.sh', 'rollback': 'pi/pg1i_rollback.sh', 'node': 'pi/pg1i_node.sh'}
NAMES = {SHA['drone_old']: 'drone.py pg1g (6972e3c1)', SHA['drone_new']: 'drone.py pg1i (edc2c854)', SHA['drone_fh']: 'drone.py floor_hold, без сторожа (61e9bd87)',
         SHA['drone_r2j']: 'drone.py r2j, floor_hold нет',
         SHA['launch_fh']: 'после floor_hold (launch)', SHA['lsrc_fh']: 'после floor_hold (launch src)', SHA['floor_fh']: 'после floor_hold (floor_frame)',
         SHA['cmake_fh']: 'после floor_hold (CMakeLists)', SHA['notify_mgr']: 'notify_manager.py как в проекте', SHA['wifi_mgr']: 'wifi_manager.py как в проекте'}
HOST_RE = (r'(?m)^case "\$\(hostname\)" in bumblebee-20ec\|bumblebee-2503\) stop "hostname \$\(hostname\) - это не третий дрон\. Ничего не (сделано|прочитано)\.";; esac; '
           r'\[ "\$\(hostname\)" = "__BB_TARGET_HOST__" \] \|\| stop "hostname \$\(hostname\), нужен __BB_TARGET_HOST__\. Ничего не (сделано|прочитано)\."$')
PKGPREFIX = '/home/lb/bench_ws/r2j/install/bumblebee'
CAMERA_FIX = 'e133481dd3c46bb49691bd40716a08b3e2418e3ab80acc7118569c7a8d74d7e1'


def name_of(sha):
    return NAMES.get(sha, 'чужое')


def assemble(text, tpl_name, mode, host_name, stamp, rows, ctx_rows, files, files_root, with_ctx, fail):
    """Сборка скрипта Pi - как блок «скрипт для Pi» run_pg1.ps1 (и run_floor.ps1, если with_ctx=False). files - [(ключ, путь от files_root, sha)]."""
    text = bb.crlf_to_lf(text)
    hl = re.findall(HOST_RE, text)
    if len(hl) != 1 or len(re.findall('__BB_TARGET_HOST__', text)) != 2:
        fail('в ' + tpl_name + ' нет ровно одной строки проверки имени с меткой __BB_TARGET_HOST__: такой скрипт на Pi не отправляю. Ничего не сделано.', 4)
    text = text.replace('__BB_TARGET_HOST__', host_name)
    if mode in ('install', 'rollback'):
        table = [' '.join(r) for r in rows]
        files_text = '\n'
        if mode == 'install':
            files_text = ''
            for key, rel, _ in files:
                files_text += 'F_' + key + "='" + bb.b64_file(os.path.join(files_root, rel)) + "'\n"
        marks = ['#@@STAMP@@', '#@@TABLE@@', '#@@FILES@@'] + (['#@@CTX@@'] if (with_ctx and mode == 'install') else [])
        for mk in marks:
            if len(re.findall(r'(?m)^' + re.escape(mk) + r'\n', text)) != 1:
                fail('в ' + tpl_name + ' нет ровно одной строки ' + mk, 4)
        text = text.replace('#@@STAMP@@\n', 'STAMP=' + stamp + '\n').replace('#@@TABLE@@\n', '\n'.join(table) + '\n').replace('#@@FILES@@\n', files_text)
        if with_ctx and mode == 'install':
            text = text.replace('#@@CTX@@\n', '\n'.join(' '.join(c) for c in ctx_rows) + '\n')
    return text


def check_gate(ctx, log):
    gate = os.path.join(HERE, 'gates', 'PG1I_E6B1_APPROVED.txt')
    if not os.path.isfile(gate):
        log.fail('нет разрешения gates/PG1I_E6B1_APPROVED.txt. Его пишет чат 1 только после «да» владельца на установку pg1i на ' + ctx.name + '. Ничего не сделано.', 4)
    g, dup = bb.parse_gate(gate)
    why = []
    if dup:
        why.append('ключи повторяются: ' + ', '.join(dup))
    if g.get('ШАГ') != '92i':
        why.append('ШАГ не 92i')
    if g.get('HOST') != ctx.name:
        why.append('HOST не ' + ctx.name)
    if g.get('IP') != ctx.target['ip']:
        why.append('IP не ' + ctx.target['ip'] + ' (адрес из target.conf)')
    if g.get('DRONE_PY_OLD_SHA256') != SHA['drone_old']:
        why.append('DRONE_PY_OLD_SHA256 не ' + SHA['drone_old'])
    if g.get('DRONE_PY_SHA256') != SHA['drone_new']:
        why.append('DRONE_PY_SHA256 не ' + SHA['drone_new'])
    # сторож не ставится без HEARTBEAT 4 Гц: HB4_81 = имя журнала 81 в ../hb4/out с итогом installed или already
    hb = g.get('HB4_81', '')
    if not re.fullmatch(r'hb4_install_[0-9]{8}_[0-9]{6}[.]log', hb):
        why.append('HB4_81 не имя журнала 81 (hb4_install_<дата>_<время>.log)')
    else:
        hbp = os.path.join(os.path.dirname(HERE), 'hb4', 'out', hb)
        if not os.path.isfile(hbp):
            why.append('нет журнала 81 ' + hbp + ' (сначала 81 HEARTBEAT 4 Гц)')
        elif not re.search(r'(?m)^# RESULT (installed: extras[.]txt written|already: extras[.]txt is exactly the line)', bb.read_text(hbp)):
            why.append('в журнале 81 ' + hb + ' нет итога «# RESULT installed» или «# RESULT already»')
    if not g.get('ИТОГ_GAZEBO'):
        why.append('пустой ИТОГ_GAZEBO')
    if not g.get('НЕЗАВИСИМАЯ_ПРОВЕРКА'):
        why.append('пустая НЕЗАВИСИМАЯ_ПРОВЕРКА')
    if not g.get('СЛОВА_ВЛАДЕЛЬЦА'):
        why.append('пустые СЛОВА_ВЛАДЕЛЬЦА')
    if g.get('СОЗДАЛ') != 'чат 1':
        why.append('СОЗДАЛ не «чат 1»')
    if why:
        log.fail('разрешение gates/PG1I_E6B1_APPROVED.txt не годится: ' + '; '.join(why) + '. Ничего не сделано.', 4)
    log.say('Разрешение: ' + g.get('ДАТА', '') + '; дрон ' + g['HOST'] + '; HB4: ' + g['HB4_81'] + '; итог Gazebo: ' + g['ИТОГ_GAZEBO'] + '; проверка: '
            + g['НЕЗАВИСИМАЯ_ПРОВЕРКА'] + '; слова владельца: ' + g['СЛОВА_ВЛАДЕЛЬЦА'])


def pf_sha_map(raw):
    return {m.group(1).lower(): m.group(2) for m in re.finditer(r'(?m)^PF_FILE (\S+) \S+ ([0-9a-f]{64}|MISSING|SYMLINK)', raw)}     # ключи без учёта регистра, как на ПК


def ctx_ok(m, rows):
    return all(m.get(c[0]) == c[2] for c in rows)


def first(rx, raw):
    m = re.search(rx, raw)
    return m.group(1).strip() if m else ''


def verdict_check(raw, rc, log):
    if rc != 0 or not re.search(r'(?m)^BB_PG1_CHECK_DONE', raw, re.I):
        log.add('# VERDICT REFUSED')
        log.fail('сверка не прочитана (нет BB_PG1_CHECK_DONE). На дроне ничего не менялось. Скажите Claude.', 4)
    fsha = pf_sha_map(raw)
    fh = ctx_ok(fsha, CTX_FH)
    files_svc = ctx_ok(fsha, CTX_SVC)      # С1: файлы двух служб на дроне - как в проекте (имя svc ниже занято состоянием службы)
    det = name_of(fsha.get('dr', ''))
    svc, stk, pp = first(r'(?m)^PF_SVC bumblebee (.*)$', raw), first(r'(?m)^PF_STACK (.*)$', raw), first(r'(?m)^PF_PKGPREFIX (.*)$', raw)
    pp_ok = (pp == PKGPREFIX)
    s = ('ИТОГ СВЕРКИ: ' + det + '; floor_hold (5 мест) ' + ('стоит целиком' if fh else 'НЕ целиком') + ', файлы служб notify_manager.py и wifi_manager.py '
         + ('как в проекте' if files_svc else 'НЕ как в проекте') + ', пакет bumblebee '
         + ('из оверлея r2j (так и надо)' if pp_ok else 'НЕ из оверлея r2j: ' + pp) + ', служба bumblebee ' + (svc if svc else 'нет ответа') + ', процессы стека: ' + stk)
    log.add('# VERDICT READ')
    bb.banner(s)
    log.say(s)
    if not files_svc:
        for c in CTX_SVC:
            if fsha.get(c[0]) != c[2]:
                log.say('  НЕ ТАК: файл службы ' + c[1] + ' на дроне: ' + fsha.get(c[0], 'не прочитан') + ', в проекте ' + c[2])
        log.say('Файл службы на дроне другой, чем в проекте: ставить нельзя, разбор у Claude. Скажите Claude.')
    elif fh and pp_ok and fsha.get('dr') == SHA['drone_old']:
        log.say('Можно ставить pg1i (92i) - после «да» владельца и разрешения чата 1; службу перед этим останавливает владелец. После установки - перезагрузка дрона.')
    elif fh and fsha.get('dr') == SHA['drone_new']:
        log.say('pg1i уже стоит. Вернуть drone.py pg1g - 93i.')
    else:
        log.say('Состояние не то (drone.py не pg1g/pg1i, floor_hold не целиком или оверлей не тот): ставить нельзя. Скажите Claude.')
    log.say('Журнал: ' + log.path)
    return 0


def mavsub_note(raw, log):
    """К СВЕДЕНИЮ (С2 проверки pg1f 04.12): кто слушает поток полётника /uas1/mavlink_source - строка PF_MAVSUB скрипта Pi.
    Только печатает: в список «не так» и в код итога НЕ входит. Ответ True, если среди подписчиков есть узел flight."""
    m = re.search(r'(?m)^PF_MAVSUB (.*)$', raw)
    body = re.sub(r'[^\x20-\x7e]', '?', m.group(1).strip()) if m else ''
    mm = re.fullmatch(r'count=([0-9]{1,6}) nodes=([A-Za-z0-9_./,?-]{0,300})', body) if m else None
    if not mm:
        why = ('нет строки PF_MAVSUB' if not m else 'ros2 topic info ничего не ответил' if body == 'none'
               else 'ответ ros2 topic info не разобран' if body == 'unparsed' else body[:80])
        log.say('  К СВЕДЕНИЮ (не отказ): подписчики /uas1/mavlink_source не прочитаны (' + why + ')')
        return False
    names = [n for n in mm.group(2).split(',') if n]
    log.say('  К СВЕДЕНИЮ: поток полётника /uas1/mavlink_source слушают ' + mm.group(1) + ': ' + (', '.join(names) if names else 'имён нет')
            + ('' if int(mm.group(1)) == len(names) else ' (имён прочитано ' + str(len(names)) + ' - смотреть вывод Pi)'))
    if 'flight' in names:
        log.say('  К СВЕДЕНИЮ (важно): узел flight слушает поток полётника — если программа полёта сейчас не запущена, службы работают на старом drone.py: была ли перезагрузка?')
        return True
    return False


def verdict_node(raw, rc, log):
    if rc != 0 or not re.search(r'(?m)^BB_PG1_NODE_DONE', raw, re.I):
        log.add('# VERDICT REFUSED')
        log.fail('состояние узла не прочитано (нет BB_PG1_NODE_DONE: дрон мог оказаться взведённым, это не тот дрон или служба не запущена). На дроне ничего не менялось. Скажите Claude.', 4)
    bad = []
    ff = {}
    for m in re.finditer(r'(?m)^FF_STATUS (\w+)=(.*)$', raw):
        ff[m.group(1).lower()] = m.group(2).strip()      # ключи без учёта регистра, как хеш-таблица PowerShell
    if ff.get('version') != '"r2jv11m3fl3f"':
        bad.append('version ' + ff.get('version', '') + ', ждали "r2jv11m3fl3f"')
    if ff.get('valid') != 'true':
        bad.append('valid ' + ff.get('valid', '') + ' (reason ' + ff.get('reason', '') + ')')
    if ff.get('ground') != 'true':
        bad.append('ground ' + ff.get('ground', '') + ' (на земле, не взведён - должно быть true)')
    if ff.get('land_now') != 'false':
        bad.append('land_now ' + ff.get('land_now', ''))
    fl = bb.parse_double(ff.get('floor'))
    if fl is None or fl != fl or fl in (float('inf'), float('-inf')):
        bad.append('floor не число: ' + ff.get('floor', ''))
    hz = bb.parse_double(ff.get('rate_hz'))
    if hz is None or not (8.0 <= hz <= 12.0):
        bad.append('rate_hz ' + ff.get('rate_hz', '') + ' (ждали 8-12)')
    sh = pf_sha_map(raw)
    if sh.get('dr') != SHA['drone_new']:
        bad.append('drone.py не pg1i (на дроне: ' + name_of(sh.get('dr', '')) + ')')
    if sh.get('li') != SHA['launch_fh']:
        bad.append('launch в оверлее не «после»')
    if sh.get('fi') != SHA['floor_fh']:
        bad.append('floor_frame.py в оверлее не «после»')
    if first(r'(?m)^PF_PKGPREFIX (.*)$', raw) != PKGPREFIX:
        bad.append('пакет bumblebee не из оверлея r2j')
    if not re.search(r'(?m)^PF_NODE (.* )?/floor_frame( |$)', raw, re.I):
        bad.append('нет узла /floor_frame')
    if not re.search(r'(?m)^FF_TF ', raw, re.I):
        bad.append('нет TF map -> floor')
    if sh.get('cf') != CAMERA_FIX:
        bad.append('camera_fix.py оверлея не r2m_cam (e133481d): камеру кто-то менял')
    if not re.search(r'(?m)^FF_PARAM /second_camera/second_camera_fix max_rate_hz=.*5', raw, re.I):
        log.say('  К СВЕДЕНИЮ (не отказ): max_rate_hz второй камеры не прочитан или не 5.0 (r2m_cam); сумма camera_fix.py проверена отдельно')
    if not re.search(r'(?m)^PF_SVC bumblebee active\s*$', raw, re.I):
        bad.append('служба bumblebee не active')
    for s in ('wifi-manager', 'notify-manager', 'led-default'):
        if not re.search(r'(?m)^PF_SVC ' + re.escape(s) + r' active\s*$', raw, re.I):
            log.say('  К СВЕДЕНИЮ (не отказ): служба ' + s + ' не active; для e6b1 «должна быть active» не доказано (на 20EC led-default не включён)')
    tb = re.search(r'traceback_lines=([0-9]+)', raw)
    if tb and int(tb.group(1)) > 0:
        log.say('  К СВЕДЕНИЮ (не отказ): в /tmp/bumblebee.log строк Traceback: ' + tb.group(1) + ' - смотрит Claude по выводу Pi')
    mavsub_note(raw, log)      # К СВЕДЕНИЮ: в список bad и в код итога не входит
    if not bad:
        log.add('# VERDICT READ OK')
        bb.banner('Узел floor_frame в порядке: все условия выполнены (версия, valid, ground, land_now=false, floor, rate_hz 8-12, drone.py pg1i, файлы «после», пакет из оверлея, узел, TF, camera_fix r2m_cam, служба bumblebee).')
        log.say('Журнал: ' + log.path)
        return 0
    log.add('# VERDICT READ CONDITIONS_NOT_MET')
    bb.banner('Прочитано, но не все условия выполнены (список ниже). Если установка свежая - откат 93i, решает чат 1.', ok=False)
    for b in bad:
        log.say('  НЕ ТАК: ' + b)
    log.say('Журнал: ' + log.path)
    return 5


def verdict_change(mode, raw, rc, log, host_name):
    done = 'BB_PG1_INSTALL_DONE' if mode == 'install' else 'BB_PG1_ROLLBACK_DONE'
    already = 'BB_PG1_ALREADY ' if mode == 'install' else 'BB_PG1_ALREADY_OLD'
    state = re.search(r'(?m)^PF_STATE files=([0-9]+) ', raw)
    ctx_n = len(re.findall(r'(?m)^PF_CTX \w+ \S+ OK\s*$', raw))
    if (rc == 0 and re.search(r'(?m)^' + done + ' ', raw, re.I) and state and state.group(1) == str(len(ROWS))
            and len(re.findall(r'(?m)^PF_CHECK .* OK\s*$', raw)) == len(ROWS) and (mode != 'install' or ctx_n == len(CTX))):
        log.add('# VERDICT DONE')
        if mode == 'install':
            bb.banner('Готово: pg1i стоит на ' + host_name + ': drone.py 6972e3c1 (pg1g) -> edc2c854 (pg1i), sha256 сверен; 5 мест floor_hold и 2 файла служб не тронуты и сверены.')
            log.say('ВАЖНО: исправление заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона - работающие службы держат в памяти прежний drone.py. Без перезагрузки замер покажет «ничего не изменилось».')
            log.say('Дальше (владелец): перезагрузить дрон целиком (не взведён, винты сняты). Потом главный чат сам: 99 «ПРОВЕРКА ДРОНА», 95 и 94i. Скажите Claude.')
        else:
            bb.banner('Готово: drone.py pg1g (6972e3c1) возвращён на ' + host_name + ', sha256 сверен; drone.py pg1i сохранён в резерве отката.')
            log.say('ВАЖНО: откат заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона - работающие службы держат в памяти прежний drone.py.')
            log.say('Дальше (владелец): перезагрузить дрон целиком (не взведён, винты сняты). Потом 91i (только чтение): ожидается drone.py pg1g 6972e3c1. Скажите Claude.')
        log.say('Журнал: ' + log.path)
        return 0
    if rc == 0 and re.search(r'(?m)^' + already, raw, re.I):
        log.add('# VERDICT ALREADY')
        log.say('Ничего не сделано: на дроне уже ' + ('drone.py pg1i' if mode == 'install' else 'drone.py pg1g 6972e3c1') + '. Журнал: ' + log.path)
        return 3
    if re.search(r'(?m)^BB_PG1_STOP', raw, re.I) and not re.search(r'(?m)^PF_BEGIN_REPLACE', raw, re.I):
        log.add('# VERDICT REFUSED')
        bb.banner('СТОП: Pi отказался (строка BB_PG1_STOP выше). Файлы на дроне не менялись. Скажите Claude.', ok=False)
        log.say('Журнал: ' + log.path)
        return 4
    log.add('# VERDICT PARTIAL_OR_UNKNOWN')
    bb.banner('СТОП: изменения начаты и не закончены, или итог неизвестен (нет итоговой строки). Службу не запускать, дрон не включать в полёт. Скажите Claude.', ok=False)
    log.say('Вернуть drone.py pg1g можно 93i_otkat_pg1i_e6b1.command (он сам сверяет файл). Журнал: ' + log.path)
    return 6


def main(argv, t=None):
    mode = argv[0] if argv else ''
    if mode not in TEMPLATES:
        bb.stop('режим не check/install/rollback/node: «' + mode + '». Ничего не сделано.', 4)
    safety = argv[argv.index('--safety') + 1] if '--safety' in argv else ''
    gen_only = '--generate-only' in argv
    from_raw = argv[argv.index('--from-raw') + 1] if '--from-raw' in argv else ''
    ctx = bb.Ctx()
    ctx.assert_all()
    out = bb.out_dir(HERE)
    if mode == 'install' and safety.upper() != 'SERVICE-PG1I':
        bb.stop('нет подтверждений (служба остановлена, ставить pg1i). Запускайте только через 92i_ustanovka_pg1i_e6b1.command.', 4)
    if mode == 'rollback' and safety.upper() != 'SERVICE-OTKAT':
        bb.stop('нет подтверждений (служба остановлена, откат). Запускайте только через 93i_otkat_pg1i_e6b1.command.', 4)
    t = t or bb.now()
    stamp = bb.stamp_now(t)
    name = 'pg1i_' + mode + '_' + stamp
    log = bb.Log(bb.new_out_file(out, name + '.log'))
    log.say(bb.iso(t) + ' ' + name + ' (пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1i_drone: drone.py pg1g -> pg1i, третий дрон '
            + ctx.name + ' ' + ctx.host + ' из target.conf), Мак ' + bb.mac_name())
    if mode in ('install', 'rollback'):
        for key, rel, want in PKG_FILES:
            pf = os.path.join(HERE, rel)
            if not os.path.isfile(pf):
                log.fail('нет файла пакета ' + pf, 4)
            g = bb.sha256_file(pf)
            if g != want:
                log.fail('файл пакета ' + rel + ' изменён: sha256 ' + g + ', ждали ' + want + '. Ничего не сделано.', 4)
        log.say('Файл пакета drone.py (pg1i) совпал по sha256.')
    if mode == 'install':
        check_gate(ctx, log)
    tpl = os.path.join(HERE, TEMPLATES[mode])
    if not os.path.isfile(tpl):
        log.fail('нет файла ' + tpl, 4)
    # С1 (проверка 30.11): скрипты Pi шага - по списку сумм шага SHA256SUMS.txt (пути с ./, как в SHA256SUMS_ПК.txt шага pg1_drone)
    for rel in sorted(TEMPLATES.values()):
        ok, g = bb.sums_ok(HERE, './' + rel, 'SHA256SUMS.txt')
        if not ok:
            log.fail('файл пакета ' + rel + ' не совпал с SHA256SUMS.txt (sha256 ' + g + '). Ничего не сделано.', 4)
    log.say('Скрипты Pi шага (pi/pg1i_*.sh) совпали с SHA256SUMS.txt.')
    text = assemble(bb.read_text(tpl), TEMPLATES[mode], mode, ctx.name, stamp, ROWS, CTX, PKG_FILES, HERE, True, log.fail)
    gen = bb.new_out_file(out, name + '.generated.sh')
    bb.write_new(gen, text)
    log.say('Скрипт для Pi: ' + gen + ' (sha256 ' + bb.sha256_file(gen)[:16] + '…)')
    if gen_only:
        log.say('GenerateOnly: к дрону не подключаюсь (только тесты на Маке).')
        return 0
    raw_file = bb.new_out_file(out, name + '.txt')
    err_file = bb.new_out_file(out, name + '.err.txt')
    err = ''
    if from_raw:
        if not os.path.isfile(from_raw):
            log.fail('нет файла --from-raw ' + from_raw, 4)
        log.say('ТЕСТ НА МАКЕ: вывод Pi читается из файла ' + from_raw + ', к дрону не подключаюсь.')
        raw, rc, raw_file = bb.read_text(from_raw), 0, from_raw
    else:
        if mode in ('install', 'rollback'):
            bb.require_terminal(log)
        bb.ssh_ready(ctx, log)
        bb.test_drone(ctx, log, bb.new_out_file(out, name + '.host.txt'), err_file)
        what = {'check': 'Читаю, что стоит на дроне (только чтение)', 'install': 'Ставлю drone.py pg1i',
                'rollback': 'Возвращаю drone.py pg1g (6972e3c1)', 'node': 'Читаю состояние узла floor_frame и файлов (только чтение)'}[mode]
        log.say(what + ' (около 10-60 секунд, не больше 3 минут). Окно не закрывать.')
        run_err = bb.new_out_file(out, name + '.run.err.txt')
        rc = bb.run_pi_script(ctx, gen, raw_file, run_err, 180)
        raw = bb.read_text(raw_file) if os.path.exists(raw_file) else ''
        err = bb.read_text(run_err) if os.path.exists(run_err) else ''
    for l in re.split(r'\r?\n', raw):
        if re.match(r'^(PF_|FF_|BB_PG1)', l, re.I):
            m = re.search(r'(?:got=|^PF_FILE \S+ \S+ )([0-9a-f]{64})(?: |$)', l)
            if m:
                l = l + '  (это ' + name_of(m.group(1)) + ')'
            log.say(l)
    if err.strip() != '':
        log.say('stderr: ' + err.strip())
    log.say('Код ssh: ' + str(rc) + '. Вывод Pi: ' + raw_file)
    print('')
    if mode == 'check':
        return verdict_check(raw, rc, log)
    if mode == 'node':
        return verdict_node(raw, rc, log)
    return verdict_change(mode, raw, rc, log, ctx.name)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
