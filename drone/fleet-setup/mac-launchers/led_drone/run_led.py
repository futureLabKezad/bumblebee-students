# -*- coding: utf-8 -*-
# run_led.py (Claude, 05.12.2026) - шаг led_drone пускачей Мака: служба светодиодов notify_manager.py 38f2799d (как в проекте) -> fcdbff2e (led_idle:
# в покое 4 постоянные ленты пишутся раз в 5 с, а не 20 раз в секунду). СОБРАН из run-файла шага pg1g сборщиком make_led_step.py (все отличия - список
# правок led_specific.py.txt): руками не править. Те же сборка скрипта Pi, проверка имени дрона, резерв, замена и вердикты. Только третий дрон bumblebee-e6b1.
# Claude сам запускает только 91l (ТОЛЬКО ЧТЕНИЕ).
# check   (91l): что стоит сейчас - notify_manager.py (38f2799d / fcdbff2e), drone.py (должен быть pg1g), 5 мест floor_hold, wifi_manager.py, оверлей, службы, стек, резервы.
# install (92l): ОДНА замена notify_manager.py 38f2799d -> fcdbff2e. Нужен gates/LED_E6B1_APPROVED.txt (пишет чат 1). После - ПЕРЕЗАГРУЗКА дрона.
# rollback(93l): notify_manager.py -> 38f2799d из резерва led_guard_<метка>; текущий - в ~/bb_backup/led_guard_rollback_<метка>. Ничего не удаляет. После - ПЕРЕЗАГРУЗКА.
# Коды: 0 сделано и сверено (check: прочитано); 3 уже стоит; 4 отказ до изменений; 6 изменения начаты/итог неизвестен (СТОП).
# --generate-only / --from-raw ФАЙЛ - только для тестов на Маке.
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'lib'))
import bb_mac as bb  # noqa: E402

# ---- таблица (суммы - только здесь; копия для людей - gates/README.md) ----
SHA = {
    'nm_old': '38f2799d90a3bdbd56733854cedbf76bb7871b7ad76c766775ca63d5fbf0b2bb', 'nm_new': 'fcdbff2e0ae04796cbc0592a6e85ed068c1ae07ba3a9111bb3b9196c6777d5a3',      # notify_manager.py: как в проекте -> led_idle
    'drone_pg1g': '6972e3c110fd3c82a2fe943f1c5cc3ff737f31e7ef15268305932e829463ea11', 'drone_pg1f': 'cead4e98c9dd2b8d92a58a23a71c90a64f819d201e62951e0289a8d4d871ddcd',      # drone.py: на дроне должен стоять pg1g
    'drone_fh': '61e9bd87ac45859f9997067218f4797907774b20685901e78d916e5a9e490738',      # только подпись: drone.py floor_hold без сторожа (стоял до 04.12)
    'drone_r2j': 'fa6abf8b545b356ecdd5291417625ee77b58ef862fe7f3b00486dc8ef72d0c9c',
    'launch_fh': '4f2d1008e349eb648ca826998963178a1df05a8ac00a8ac51e57c490a2f48f36', 'lsrc_fh': '9e7c84cc8bbfb7c3bdeb4fc4539d00cd423cbeacb75861382c713407c496ef06',
    'floor_fh': '445c06a86751ae2f32682f826b8e1000cccd66676106d43788d90a378978e959', 'cmake_fh': 'b363cdd049a621cba18c6d8d6177eaafb69f96bd6debd96bd02051028f395554',
    # файлы служб проекта (notify_manager.py до замены, wifi_manager.py - не меняется)
    'notify_mgr': '38f2799d90a3bdbd56733854cedbf76bb7871b7ad76c766775ca63d5fbf0b2bb', 'wifi_mgr': 'eecf9ad43839745b7aa411057b11f799522dcff24b819a89c6516deb34af330a',
}
ROWS = [['nm', 'ros2_ws/src/bumblebee/scripts/notify_manager.py', SHA['nm_old'], SHA['nm_new'], 'nm', '-']]
CTX = [['ls', 'ros2_ws/src/bumblebee/launch/bumblebee.launch.py', SHA['lsrc_fh']],
       ['li', 'bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py', SHA['launch_fh']],
       ['fs', 'ros2_ws/src/bumblebee/src/python/floor_frame.py', SHA['floor_fh']],
       ['fi', 'bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py', SHA['floor_fh']],
       ['cm', 'ros2_ws/src/bumblebee/CMakeLists.txt', SHA['cmake_fh']]]
CTX_FH = list(CTX)      # 5 мест floor_hold - как в pg1_drone
CTX_SVC = [['dr', 'ros2_ws/src/bumblebee/examples/drone.py', SHA['drone_pg1g']],      # drone.py pg1g и wifi_manager.py - НЕ меняются, но должны быть ровно такими
           ['wm', 'ros2_ws/src/bumblebee/scripts/wifi_manager.py', SHA['wifi_mgr']]]
CTX = CTX_FH + CTX_SVC      # 7 мест: все должны быть ровно такими ДО установки
PKG_FILES = [('nm', 'files/notify_manager.py', SHA['nm_new'])]
TEMPLATES = {'check': 'pi/led_check.sh', 'install': 'pi/led_install.sh', 'rollback': 'pi/led_rollback.sh'}      # окна узла (94) у этого шага нет
NAMES = {SHA['nm_new']: 'notify_manager.py led_idle (fcdbff2e)', SHA['drone_pg1g']: 'drone.py pg1g (6972e3c1)', SHA['drone_pg1f']: 'drone.py pg1f (cead4e98)',
         SHA['drone_fh']: 'drone.py floor_hold, без сторожа (61e9bd87)',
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
    gate = os.path.join(HERE, 'gates', 'LED_E6B1_APPROVED.txt')
    if not os.path.isfile(gate):
        log.fail('нет разрешения gates/LED_E6B1_APPROVED.txt. Его пишет чат 1 только после «да» владельца на установку led_idle на ' + ctx.name + '. Ничего не сделано.', 4)
    g, dup = bb.parse_gate(gate)
    why = []
    if dup:
        why.append('ключи повторяются: ' + ', '.join(dup))
    if g.get('ШАГ') != '92l':
        why.append('ШАГ не 92l')
    if g.get('HOST') != ctx.name:
        why.append('HOST не ' + ctx.name)
    if g.get('IP') != ctx.target['ip']:
        why.append('IP не ' + ctx.target['ip'] + ' (адрес из target.conf)')
    if g.get('NM_OLD_SHA256') != SHA['nm_old']:
        why.append('NM_OLD_SHA256 не ' + SHA['nm_old'])
    if g.get('NM_SHA256') != SHA['nm_new']:
        why.append('NM_SHA256 не ' + SHA['nm_new'])
    if g.get('DRONE_PY_SHA256') != SHA['drone_pg1g']:
        why.append('DRONE_PY_SHA256 не ' + SHA['drone_pg1g'] + ' (led_idle ставится при drone.py pg1g)')
    if not g.get('НЕЗАВИСИМАЯ_ПРОВЕРКА'):
        why.append('пустая НЕЗАВИСИМАЯ_ПРОВЕРКА')
    if not g.get('СЛОВА_ВЛАДЕЛЬЦА'):
        why.append('пустые СЛОВА_ВЛАДЕЛЬЦА')
    if g.get('СОЗДАЛ') != 'чат 1':
        why.append('СОЗДАЛ не «чат 1»')
    if why:
        log.fail('разрешение gates/LED_E6B1_APPROVED.txt не годится: ' + '; '.join(why) + '. Ничего не сделано.', 4)
    log.say('Разрешение: ' + g.get('ДАТА', '') + '; дрон ' + g['HOST'] + '; проверка: ' + g['НЕЗАВИСИМАЯ_ПРОВЕРКА'] + '; слова владельца: ' + g['СЛОВА_ВЛАДЕЛЬЦА'])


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
    rest = ctx_ok(fsha, CTX_SVC)      # drone.py pg1g и wifi_manager.py как в проекте
    det = name_of(fsha.get('nm', ''))
    svc, stk, pp = first(r'(?m)^PF_SVC bumblebee (.*)$', raw), first(r'(?m)^PF_STACK (.*)$', raw), first(r'(?m)^PF_PKGPREFIX (.*)$', raw)
    pp_ok = (pp == PKGPREFIX)
    s = ('ИТОГ СВЕРКИ: ' + ('notify_manager.py как в проекте (38f2799d)' if fsha.get('nm') == SHA['nm_old'] else det) + '; drone.py ' + name_of(fsha.get('dr', ''))
         + '; floor_hold (5 мест) ' + ('стоит целиком' if fh else 'НЕ целиком') + ', wifi_manager.py '
         + ('как в проекте' if fsha.get('wm') == SHA['wifi_mgr'] else 'НЕ как в проекте') + ', пакет bumblebee '
         + ('из оверлея r2j (так и надо)' if pp_ok else 'НЕ из оверлея r2j: ' + pp) + ', служба bumblebee ' + (svc if svc else 'нет ответа') + ', процессы стека: ' + stk)
    log.add('# VERDICT READ')
    bb.banner(s)
    log.say(s)
    if not rest:
        for c in CTX_SVC:
            if fsha.get(c[0]) != c[2]:
                log.say('  НЕ ТАК: ' + c[1] + ' на дроне: ' + fsha.get(c[0], 'не прочитан') + ', ждали ' + c[2] + ' (' + name_of(c[2]) + ')')
        log.say('drone.py не pg1g или wifi_manager.py не как в проекте: ставить нельзя (led_idle ставится при drone.py pg1g). Скажите Claude.')
    elif fh and pp_ok and fsha.get('nm') == SHA['nm_old']:
        log.say('Можно ставить led_idle (92l) - после «да» владельца и разрешения чата 1; службу перед этим останавливает владелец. После установки - перезагрузка дрона.')
    elif fh and fsha.get('nm') == SHA['nm_new']:
        log.say('led_idle уже стоит. Вернуть notify_manager.py проекта - 93l.')
    else:
        log.say('Состояние не то (notify_manager.py ни проекта, ни led_idle, floor_hold не целиком или оверлей не тот): ставить нельзя. Скажите Claude.')
    log.say('Журнал: ' + log.path)
    return 0


def verdict_change(mode, raw, rc, log, host_name):
    done = 'BB_PG1_INSTALL_DONE' if mode == 'install' else 'BB_PG1_ROLLBACK_DONE'
    already = 'BB_PG1_ALREADY ' if mode == 'install' else 'BB_PG1_ALREADY_OLD'
    state = re.search(r'(?m)^PF_STATE files=([0-9]+) ', raw)
    ctx_n = len(re.findall(r'(?m)^PF_CTX \w+ \S+ OK\s*$', raw))
    if (rc == 0 and re.search(r'(?m)^' + done + ' ', raw, re.I) and state and state.group(1) == str(len(ROWS))
            and len(re.findall(r'(?m)^PF_CHECK .* OK\s*$', raw)) == len(ROWS) and (mode != 'install' or ctx_n == len(CTX))):
        log.add('# VERDICT DONE')
        if mode == 'install':
            bb.banner('Готово: led_idle стоит на ' + host_name + ': notify_manager.py 38f2799d -> fcdbff2e, sha256 сверен; 5 мест floor_hold, drone.py pg1g и wifi_manager.py не тронуты и сверены.')
            log.say('ВАЖНО: исправление заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона - работающая служба светодиодов держит прежний файл в памяти.')
            log.say('Дальше (владелец): перезагрузить дрон целиком (не взведён, винты сняты). Потом главный чат сам: 99 «ПРОВЕРКА ДРОНА» и 95. Скажите Claude.')
        else:
            bb.banner('Готово: notify_manager.py проекта (38f2799d) возвращён на ' + host_name + ', sha256 сверен; led_idle сохранён в резерве отката.')
            log.say('ВАЖНО: откат заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона - работающая служба держит прежний файл в памяти.')
            log.say('Дальше (владелец): перезагрузить дрон целиком (не взведён, винты сняты). Потом 91l (только чтение): ожидается notify_manager.py 38f2799d. Скажите Claude.')
        log.say('Журнал: ' + log.path)
        return 0
    if rc == 0 and re.search(r'(?m)^' + already, raw, re.I):
        log.add('# VERDICT ALREADY')
        log.say('Ничего не сделано: на дроне уже ' + ('notify_manager.py led_idle' if mode == 'install' else 'notify_manager.py проекта 38f2799d') + '. Журнал: ' + log.path)
        return 3
    if re.search(r'(?m)^BB_PG1_STOP', raw, re.I) and not re.search(r'(?m)^PF_BEGIN_REPLACE', raw, re.I):
        log.add('# VERDICT REFUSED')
        bb.banner('СТОП: Pi отказался (строка BB_PG1_STOP выше). Файлы на дроне не менялись. Скажите Claude.', ok=False)
        log.say('Журнал: ' + log.path)
        return 4
    log.add('# VERDICT PARTIAL_OR_UNKNOWN')
    bb.banner('СТОП: изменения начаты и не закончены, или итог неизвестен (нет итоговой строки). Службу не запускать, дрон не включать в полёт. Скажите Claude.', ok=False)
    log.say('Вернуть notify_manager.py проекта можно 93l_otkat_led_e6b1.command (он сам сверяет файл). Журнал: ' + log.path)
    return 6


def main(argv, t=None):
    mode = argv[0] if argv else ''
    if mode not in TEMPLATES:
        bb.stop('режим не check/install/rollback: «' + mode + '». Ничего не сделано.', 4)
    safety = argv[argv.index('--safety') + 1] if '--safety' in argv else ''
    gen_only = '--generate-only' in argv
    from_raw = argv[argv.index('--from-raw') + 1] if '--from-raw' in argv else ''
    ctx = bb.Ctx()
    ctx.assert_all()
    out = bb.out_dir(HERE)
    if mode == 'install' and safety.upper() != 'SERVICE-LED':
        bb.stop('нет подтверждений (служба остановлена, ставить led_idle). Запускайте только через 92l_ustanovka_led_e6b1.command.', 4)
    if mode == 'rollback' and safety.upper() != 'SERVICE-OTKAT':
        bb.stop('нет подтверждений (служба остановлена, откат). Запускайте только через 93l_otkat_led_e6b1.command.', 4)
    t = t or bb.now()
    stamp = bb.stamp_now(t)
    name = 'led_' + mode + '_' + stamp
    log = bb.Log(bb.new_out_file(out, name + '.log'))
    log.say(bb.iso(t) + ' ' + name + ' (пускачи Мака mac_puskachi_e6b1_20261130, шаг led_drone: notify_manager.py проекта -> led_idle, третий дрон '
            + ctx.name + ' ' + ctx.host + ' из target.conf), Мак ' + bb.mac_name())
    if mode in ('install', 'rollback'):
        for key, rel, want in PKG_FILES:
            pf = os.path.join(HERE, rel)
            if not os.path.isfile(pf):
                log.fail('нет файла пакета ' + pf, 4)
            g = bb.sha256_file(pf)
            if g != want:
                log.fail('файл пакета ' + rel + ' изменён: sha256 ' + g + ', ждали ' + want + '. Ничего не сделано.', 4)
        log.say('Файл пакета notify_manager.py (led_idle) совпал по sha256.')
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
    log.say('Скрипты Pi шага (pi/led_*.sh) совпали с SHA256SUMS.txt.')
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
        what = {'check': 'Читаю, что стоит на дроне (только чтение)', 'install': 'Ставлю notify_manager.py led_idle',
                'rollback': 'Возвращаю notify_manager.py проекта (38f2799d)'}[mode]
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
    return verdict_change(mode, raw, rc, log, ctx.name)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
