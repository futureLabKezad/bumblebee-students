# -*- coding: utf-8 -*-
# run_pg1.py (Claude, 30.11.2026) - перенос run_pg1.ps1 (drone_pkg_e6b1_vse_20261130\pg1_drone, сторож «пилот» pg1e) на Мак. Те же таблица, разрешение,
# сборка скрипта Pi и вердикты. Только третий дрон bumblebee-e6b1. Claude сам запускает только 91 и 94 (ТОЛЬКО ЧТЕНИЕ).
# check   (91): что стоит сейчас - drone.py (61e9bd87 floor_hold / dab1b608 сторож), 5 мест floor_hold, оверлей, службы, стек, резервы. Ничего не меняет.
# install (92): ОДНА замена drone.py 61e9bd87 -> dab1b608 (pg1e). Нужен gates/PG1_E6B1_APPROVED.txt (пишет чат 1) и журнал 81 HB4 в ../hb4/out.
# rollback(93): drone.py -> 61e9bd87 из резерва pg1_guard_<метка>; текущий - в ~/bb_backup/pg1_guard_rollback_<метка>. Ничего не удаляет.
# node    (94): ТОЛЬКО ЧТЕНИЕ после установки и запуска службы: узел floor_frame, статус, TF, камера, sha файлов (drone.py = pg1e).
# Коды: 0 сделано и сверено (check: прочитано); 3 уже стоит; 4 отказ до изменений; 5 (node) условия не выполнены; 6 изменения начаты/итог неизвестен (СТОП).
# --generate-only / --from-raw ФАЙЛ - только для тестов на Маке.
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'lib'))
import bb_mac as bb  # noqa: E402

# ---- таблица (как в run_pg1.ps1; копия для людей - gates/README.md) ----
SHA = {
    'drone_old': '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738', 'drone_new': 'dab1b608c81607f295b8363cb85b35b80e13aa1251bfe55bec2d00fd85a445b9',
    'drone_r2j': 'fa6abf8b545b356ecdd5291417625ee77b58ef862fe7f3b00486dc8ef72d0c9c',
    'launch_fh': '4f2d1008e349eb648ca826998963178a1df05a8ac00a8ac51e57c490a2f48f36', 'lsrc_fh': '9e7c84cc8bbfb7c3bdeb4fc4539d00cd423cbeacb75861382c713407c496ef06',
    'floor_fh': '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959', 'cmake_fh': 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554',
}
ROWS = [['dr', 'ros2_ws/src/bumblebee/examples/drone.py', SHA['drone_old'], SHA['drone_new'], 'drone', '-']]
CTX = [['ls', 'ros2_ws/src/bumblebee/launch/bumblebee.launch.py', SHA['lsrc_fh']],
       ['li', 'bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py', SHA['launch_fh']],
       ['fs', 'ros2_ws/src/bumblebee/src/python/floor_frame.py', SHA['floor_fh']],
       ['fi', 'bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py', SHA['floor_fh']],
       ['cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', SHA['cmake_fh']]]
PKG_FILES = [('drone', 'files/drone.py', SHA['drone_new'])]     # порядок как [ordered] в run_pg1.ps1
TEMPLATES = {'check': 'pi/pg1_check.sh', 'install': 'pi/pg1_install.sh', 'rollback': 'pi/pg1_rollback.sh', 'node': 'pi/pg1_node.sh'}
NAMES = {SHA['drone_old']: 'drone.py floor_hold, без сторожа (61e9bd87)', SHA['drone_new']: 'drone.py со сторожем pg1e', SHA['drone_r2j']: 'drone.py r2j, floor_hold нет',
         SHA['launch_fh']: 'после floor_hold (launch)', SHA['lsrc_fh']: 'после floor_hold (launch src)', SHA['floor_fh']: 'после floor_hold (floor_frame)',
         SHA['cmake_fh']: 'после floor_hold (CMakeLists)'}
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
    gate = os.path.join(HERE, 'gates', 'PG1_E6B1_APPROVED.txt')
    if not os.path.isfile(gate):
        log.fail('нет разрешения gates/PG1_E6B1_APPROVED.txt. Его пишет чат 1 только после «да» владельца на общую установку на ' + ctx.name + '. Ничего не сделано.', 4)
    g, dup = bb.parse_gate(gate)
    why = []
    if dup:
        why.append('ключи повторяются: ' + ', '.join(dup))
    if g.get('ШАГ') != '92':
        why.append('ШАГ не 92')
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
        log.fail('разрешение gates/PG1_E6B1_APPROVED.txt не годится: ' + '; '.join(why) + '. Ничего не сделано.', 4)
    log.say('Разрешение: ' + g.get('ДАТА', '') + '; дрон ' + g['HOST'] + '; HB4: ' + g['HB4_81'] + '; итог Gazebo: ' + g['ИТОГ_GAZEBO'] + '; проверка: '
            + g['НЕЗАВИСИМАЯ_ПРОВЕРКА'] + '; слова владельца: ' + g['СЛОВА_ВЛАДЕЛЬЦА'])


def pf_sha_map(raw):
    return {m.group(1).lower(): m.group(2) for m in re.finditer(r'(?m)^PF_FILE (\S+) \S+ ([0-9a-f]{64}|MISSING|SYMLINK)', raw)}     # ключи без учёта регистра, как на ПК


def ctx_ok(m):
    return all(m.get(c[0]) == c[2] for c in CTX)


def first(rx, raw):
    m = re.search(rx, raw)
    return m.group(1).strip() if m else ''


def verdict_check(raw, rc, log):
    if rc != 0 or not re.search(r'(?m)^BB_PG1_CHECK_DONE', raw, re.I):
        log.add('# VERDICT REFUSED')
        log.fail('сверка не прочитана (нет BB_PG1_CHECK_DONE). На дроне ничего не менялось. Скажите Claude.', 4)
    fsha = pf_sha_map(raw)
    fh = ctx_ok(fsha)
    det = name_of(fsha.get('dr', ''))
    svc, stk, pp = first(r'(?m)^PF_SVC bumblebee (.*)$', raw), first(r'(?m)^PF_STACK (.*)$', raw), first(r'(?m)^PF_PKGPREFIX (.*)$', raw)
    pp_ok = (pp == PKGPREFIX)
    s = ('ИТОГ СВЕРКИ: ' + det + '; floor_hold (5 мест) ' + ('стоит целиком' if fh else 'НЕ целиком') + ', пакет bumblebee '
         + ('из оверлея r2j (так и надо)' if pp_ok else 'НЕ из оверлея r2j: ' + pp) + ', служба bumblebee ' + (svc if svc else 'нет ответа') + ', процессы стека: ' + stk)
    log.add('# VERDICT READ')
    bb.banner(s)
    log.say(s)
    if fh and pp_ok and fsha.get('dr') == SHA['drone_old']:
        log.say('Можно ставить сторож (92) - после «да» владельца, 81 HB4 и разрешения чата 1; службу перед этим останавливает владелец.')
    elif fh and fsha.get('dr') == SHA['drone_new']:
        log.say('Сторож уже стоит. Вернуть drone.py floor_hold - 93.')
    else:
        log.say('Состояние не то (drone.py не 61e9bd87/pg1e, floor_hold не целиком или оверлей не тот): ставить нельзя. Скажите Claude.')
    log.say('Журнал: ' + log.path)
    return 0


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
        bad.append('drone.py не pg1e (сторож)')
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
    if not bad:
        log.add('# VERDICT READ OK')
        bb.banner('Узел floor_frame в порядке: все условия выполнены (версия, valid, ground, land_now=false, floor, rate_hz 8-12, файлы «после», пакет из оверлея, узел, TF, camera_fix r2m_cam, служба bumblebee).')
        log.say('Журнал: ' + log.path)
        return 0
    log.add('# VERDICT READ CONDITIONS_NOT_MET')
    bb.banner('Прочитано, но не все условия выполнены (список ниже). Если установка свежая - откат 93, решает чат 1.', ok=False)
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
            bb.banner('Готово: сторож стоит на ' + host_name + ': drone.py 61e9bd87 -> dab1b608 (pg1e), sha256 сверен; 5 мест floor_hold не тронуты и сверены.')
            log.say('Дальше (владелец, по ПОРЯДОК_ВСЁ): перезагрузить дрон целиком (не взведён, винты сняты). Потом главный чат: 91, 94, 83, 90 (старые 73 и 09 r17f сторожа не знают). Скажите Claude.')
        else:
            bb.banner('Готово: drone.py floor_hold (61e9bd87) возвращён на ' + host_name + ', sha256 сверен; drone.py сторожа сохранён в резерве отката.')
            log.say('Дальше (владелец): запустить службу или перезагрузить дрон. Потом 91 (только чтение): ожидается drone.py floor_hold 61e9bd87. Скажите Claude.')
        log.say('Журнал: ' + log.path)
        return 0
    if rc == 0 and re.search(r'(?m)^' + already, raw, re.I):
        log.add('# VERDICT ALREADY')
        log.say('Ничего не сделано: на дроне уже ' + ('сторож (pg1e)' if mode == 'install' else 'drone.py floor_hold 61e9bd87') + '. Журнал: ' + log.path)
        return 3
    if re.search(r'(?m)^BB_PG1_STOP', raw, re.I) and not re.search(r'(?m)^PF_BEGIN_REPLACE', raw, re.I):
        log.add('# VERDICT REFUSED')
        bb.banner('СТОП: Pi отказался (строка BB_PG1_STOP выше). Файлы на дроне не менялись. Скажите Claude.', ok=False)
        log.say('Журнал: ' + log.path)
        return 4
    log.add('# VERDICT PARTIAL_OR_UNKNOWN')
    bb.banner('СТОП: изменения начаты и не закончены, или итог неизвестен (нет итоговой строки). Службу не запускать, дрон не включать в полёт. Скажите Claude.', ok=False)
    log.say('Вернуть drone.py floor_hold можно 93_otkat_pg1_e6b1.command (он сам сверяет файл). Журнал: ' + log.path)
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
    if mode == 'install' and safety.upper() != 'SERVICE-PG1':
        bb.stop('нет подтверждений (служба остановлена, ставить сторож). Запускайте только через 92_ustanovka_pg1_e6b1.command.', 4)
    if mode == 'rollback' and safety.upper() != 'SERVICE-OTKAT':
        bb.stop('нет подтверждений (служба остановлена, откат). Запускайте только через 93_otkat_pg1_e6b1.command.', 4)
    t = t or bb.now()
    stamp = bb.stamp_now(t)
    name = 'pg1_' + mode + '_' + stamp
    log = bb.Log(bb.new_out_file(out, name + '.log'))
    log.say(bb.iso(t) + ' ' + name + ' (пускачи Мака mac_puskachi_e6b1_20261130 = шаг pg1_drone общего пакета drone_pkg_e6b1_vse_20261130, третий дрон '
            + ctx.name + ' ' + ctx.host + ' из target.conf), Мак ' + bb.mac_name())
    if mode in ('install', 'rollback'):
        for key, rel, want in PKG_FILES:
            pf = os.path.join(HERE, rel)
            if not os.path.isfile(pf):
                log.fail('нет файла пакета ' + pf, 4)
            g = bb.sha256_file(pf)
            if g != want:
                log.fail('файл пакета ' + rel + ' изменён: sha256 ' + g + ', ждали ' + want + '. Ничего не сделано.', 4)
        log.say('Файл пакета drone.py (pg1e) совпал по sha256.')
    if mode == 'install':
        check_gate(ctx, log)
    tpl = os.path.join(HERE, TEMPLATES[mode])
    if not os.path.isfile(tpl):
        log.fail('нет файла ' + tpl, 4)
    # С1 (проверка 30.11): скрипты Pi шага - по списку сумм ПК (там пути с ./); на ПК этой сверки не было, на Маке она строже
    for rel in sorted(TEMPLATES.values()):
        ok, g = bb.sums_ok(HERE, './' + rel)
        if not ok:
            log.fail('файл пакета ' + rel + ' не совпал с SHA256SUMS_ПК.txt (sha256 ' + g + '). Ничего не сделано.', 4)
    log.say('Скрипты Pi шага (pi/pg1_*.sh) совпали с SHA256SUMS_ПК.txt.')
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
        what = {'check': 'Читаю, что стоит на дроне (только чтение)', 'install': 'Ставлю сторож (drone.py pg1e)',
                'rollback': 'Возвращаю drone.py floor_hold (61e9bd87)', 'node': 'Читаю состояние узла floor_frame и файлов (только чтение)'}[mode]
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
