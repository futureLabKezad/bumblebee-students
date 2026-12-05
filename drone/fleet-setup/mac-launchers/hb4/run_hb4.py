# -*- coding: utf-8 -*-
# run_hb4.py (Claude, 30.11.2026) - перенос run_hb4.ps1 (drone_pkg_e6b1_vse_20261130\hb4 = drone_pkg_hb4_e6b1_20261130 v2) на Мак. Те же проверки, таблица и вердикты.
# Только третий дрон bumblebee-e6b1 (192.0.2.21). Claude сам запускает только 80 и 83 (ТОЛЬКО ЧТЕНИЕ, через главный чат).
#  check    (80) ТОЛЬКО ЧТЕНИЕ: частота HEARTBEAT, плата, порт канала Pi, есть ли /fs/microsd/etc/extras.txt и что в нём.
#  install  (81) МЕНЯЕТ ПОЛЁТНИК: extras.txt = «mavlink stream -d /dev/ttyS5 -s HEARTBEAT -r 4» и сразу 4 Гц. Нужен gates/HB4_E6B1_APPROVED.txt. Откат - 82.
#  rollback (82) МЕНЯЕТ ПОЛЁТНИК: extras.txt (только ровно эта строка) переносится в /fs/microsd/etc/x<ДДЧЧММ>.hb4, сразу 1 Гц.
#  after    (83) ТОЛЬКО ЧТЕНИЕ: после 81 и перезагрузки полётника - строка на месте и HEARTBEAT ≈4 Гц.
# Связь: ssh на Pi, pi/hb4.sh (с pi/hb_shell.py внутри) через stdin «bash -s»; на Pi - к полётнику через мост MAVROS tcp 127.0.0.1:5760 (служба bumblebee работает).
# Коды: 0 сделано/прочитано; 3 уже так; 4 отказ до изменений; 5 (after) условия не выполнены; 6 изменение начато, итог не тот (СТОП, сказать Claude).
# --generate-only / --from-raw ФАЙЛ - только для тестов на Маке.
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'lib'))
import bb_mac as bb  # noqa: E402

# ---- таблица пакета (как в run_hb4.ps1; копия для людей - gates/README.md) ----
BOARD = 'PX4_FMU_V6C'
DEV = '/dev/ttyS5'
RATE = '4'
LINE = 'mavlink stream -d ' + DEV + ' -s HEARTBEAT -r ' + RATE
PM = {'check': 'read', 'install': 'install', 'rollback': 'rollback', 'after': 'after'}


def check_gate(ctx, log, out):
    gate = os.path.join(HERE, 'gates', 'HB4_E6B1_APPROVED.txt')
    if not os.path.isfile(gate):
        log.fail('нет разрешения gates/HB4_E6B1_APPROVED.txt. Его пишет чат 1 только после «да» владельца на установку. Ничего не сделано.', 4)
    g, dup = bb.parse_gate(gate)
    why = []
    if dup:
        why.append('ключи повторяются: ' + ', '.join(dup))
    if g.get('ШАГ') != '81':
        why.append('ШАГ не 81')
    if g.get('HOST') != ctx.name:
        why.append('HOST не ' + ctx.name)
    if g.get('IP') != ctx.target['ip']:
        why.append('IP не ' + ctx.target['ip'])
    if g.get('СТРОКА') != LINE:
        why.append('СТРОКА не ровно «' + LINE + '»')
    if g.get('ПЛАТА') != BOARD:
        why.append('ПЛАТА не ' + BOARD)
    if g.get('ПОРТ') != DEV:
        why.append('ПОРТ не ' + DEV)
    r80 = g.get('ЧТЕНИЕ_80')
    if not r80 or not re.fullmatch(r'hb4_check_[0-9]{8}_[0-9]{6}\.log', r80) or not os.path.isfile(os.path.join(out, r80)):
        why.append('ЧТЕНИЕ_80 - не имя журнала 80 из out/ (hb4_check_<дата>_<время>.log)')
    elif not re.search(r'(?m)^# VERDICT OK_FOR_INSTALL\s*$', bb.read_text(os.path.join(out, r80)), re.I):
        why.append('в журнале 80 ' + r80 + ' нет «# VERDICT OK_FOR_INSTALL»')
    for k in ('ИТОГ_GAZEBO', 'НЕЗАВИСИМАЯ_ПРОВЕРКА', 'СЛОВА_ВЛАДЕЛЬЦА'):
        if not g.get(k):
            why.append('пустое ' + k)
    if g.get('СОЗДАЛ') != 'чат 1':
        why.append('СОЗДАЛ не «чат 1»')
    if why:
        log.fail('разрешение gates/HB4_E6B1_APPROVED.txt не годится: ' + '; '.join(why) + '. Ничего не сделано.', 4)
    log.say('Разрешение: ' + g.get('ДАТА', '') + '; дрон ' + g['HOST'] + '; чтение 80: ' + r80 + '; Gazebo: ' + g['ИТОГ_GAZEBO'] + '; проверка: '
            + g['НЕЗАВИСИМАЯ_ПРОВЕРКА'] + '; слова владельца: ' + g['СЛОВА_ВЛАДЕЛЬЦА'])


def build(ctx, log, mode, px_stamp):
    """Скрипт для Pi - как в run_hb4.ps1: имя, затем MODE/ARGS вместо #@@ARGS@@ и код консоли вместо #@@PY@@."""
    text = bb.crlf_to_lf(bb.read_text(os.path.join(HERE, 'pi', 'hb4.sh')))
    py = bb.crlf_to_lf(bb.read_text(os.path.join(HERE, 'pi', 'hb_shell.py')))
    if re.search(r'(?m)^HB4PY\s*$', py, re.I):
        log.fail('в hb_shell.py есть строка HB4PY (конец вставки). Ничего не сделано.', 4)
    text = bb.put_target_host(text, 'pi/hb4.sh', ctx.name)
    pm = PM[mode]
    args2 = '--link tcp:127.0.0.1:5760 --board ' + BOARD + ' --dev ' + DEV + ' --rate ' + RATE + ' --stamp ' + px_stamp
    for mk in ('#@@ARGS@@', '#@@PY@@'):
        if len(re.findall(r'(?m)^' + re.escape(mk) + r'\n', text)) != 1:
            log.fail('в pi/hb4.sh нет ровно одной строки ' + mk, 4)
    text = text.replace('#@@ARGS@@\n', 'MODE=' + pm + '\nARGS=(' + args2 + ')\n').replace('#@@PY@@\n', py.rstrip('\n') + '\n')
    return text, pm, args2


def val(raw, k):
    m = re.search(r'(?m)^' + k + r' (.*)$', raw)
    return m.group(1).strip() if m else ''


def main(argv, t=None):
    mode = argv[0] if argv else ''
    if mode not in PM:
        bb.stop('режим не check/install/rollback/after: «' + mode + '». Ничего не сделано.', 4)
    safety = argv[argv.index('--safety') + 1] if '--safety' in argv else ''
    gen_only = '--generate-only' in argv
    from_raw = argv[argv.index('--from-raw') + 1] if '--from-raw' in argv else ''
    ctx = bb.Ctx()
    ctx.assert_all()
    out = bb.out_dir(HERE)
    if mode == 'install' and safety.upper() != 'DISARMED-HB4':
        bb.stop('нет подтверждений (дрон не взведён, ставить HEARTBEAT 4 Гц). Запускайте только через 81_ustanovka_hb4_e6b1.command. Ничего не сделано.', 4)
    if mode == 'rollback' and safety.upper() != 'DISARMED-OTKAT':
        bb.stop('нет подтверждений (дрон не взведён, откат). Запускайте только через 82_otkat_hb4_e6b1.command. Ничего не сделано.', 4)
    t = t or bb.now()
    stamp, px_stamp = bb.stamp_now(t), t.strftime('%d%H%M')
    name = 'hb4_' + mode + '_' + stamp
    log = bb.Log(bb.new_out_file(out, name + '.log'))
    log.say(bb.iso(t) + ' ' + name + ' (пускачи Мака mac_puskachi_e6b1_20261130 = пакет drone_pkg_hb4_e6b1_20261130 v2, третий дрон ' + ctx.name + ' '
            + ctx.host + ' из target.conf), Мак ' + bb.mac_name())
    for rel in ('pi/hb_shell.py', 'pi/hb4.sh'):
        ok, g = bb.sums_ok(HERE, rel)
        if not ok:
            log.fail('файл пакета ' + rel + ' не совпал с SHA256SUMS_ПК.txt (sha256 ' + g + '). Ничего не сделано.', 4)
    log.say('Файлы пакета pi/hb_shell.py и pi/hb4.sh совпали с SHA256SUMS_ПК.txt.')
    if mode == 'install':
        check_gate(ctx, log, out)
    text, pm, args2 = build(ctx, log, mode, px_stamp)
    gen = bb.new_out_file(out, name + '.generated.sh')
    bb.write_new(gen, text)
    log.say('Скрипт для Pi: ' + gen + ' (режим ' + pm + ', ' + args2 + ')')
    if gen_only:
        log.say('GenerateOnly: к дрону не подключаюсь (только тесты на Маке).')
        return 0
    raw_file = bb.new_out_file(out, name + '.txt')
    err_file = bb.new_out_file(out, name + '.err.txt')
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
        log.say(('Читаю полётник через Pi (только чтение, около 30 секунд)' if mode in ('check', 'after') else 'Меняю полётник через Pi (около 40 секунд)')
                + '. Окно не закрывать.')
        run_err = bb.new_out_file(out, name + '.run.err.txt')
        rc = bb.run_pi_script(ctx, gen, raw_file, run_err, 180)
        raw = bb.read_text(raw_file) if os.path.exists(raw_file) else ''
        err = bb.read_text(run_err) if os.path.exists(run_err) else ''
        if err.strip() != '':
            log.say('stderr: ' + err.strip())
    for l in re.split(r'\r?\n', raw):
        if re.match(r'^(HB4_HOST|HB4_SVC|HB_RATE|HB_ARMED|HB_MODE|BOARD|PI_LINK_DEV|EXTRAS|STEP|RESULT|HB4_DONE)', l, re.I):
            log.say(l)
    log.say('Код ssh: ' + str(rc) + '. Вывод Pi: ' + raw_file)
    dm = re.findall(r'(?m)^HB4_DONE (\S+) ([0-9]+)\s*$', raw)     # только латинские цифры (М2)
    if len(dm) != 1 or dm[0][0] != pm:
        log.add('# VERDICT UNKNOWN')
        changing = mode in ('install', 'rollback')
        log.fail('нет ровно одной итоговой строки HB4_DONE ' + pm + ' (код ssh ' + str(rc) + ').'
                 + (' Итог изменения НЕИЗВЕСТЕН: ничего не трогайте, скажите Claude.' if changing else ' Ничего не менялось.'), 6 if changing else 4)
    code = int(dm[0][1])
    if mode in ('install', 'rollback') and code not in (0, 3, 4, 6):
        code = 6        # код вне 0/3/4/6 (и > 255, который ОС обрезала бы до 0) - итог неизвестен (М2)
    b, d, x, hb, arm = val(raw, 'BOARD'), val(raw, 'PI_LINK_DEV'), val(raw, 'EXTRAS'), val(raw, 'HB_RATE'), val(raw, 'HB_ARMED')
    print('')
    if mode == 'check':
        if code != 0:
            log.add('# VERDICT REFUSED')
            log.fail('полётник не прочитан: ' + val(raw, 'RESULT') + '. Ничего не менялось.', 4)
        match = (b == BOARD and d == DEV)
        log.say('Плата: ' + b + ' (в пакете ' + BOARD + '); порт канала Pi: ' + d + ' (в пакете ' + DEV + '); HEARTBEAT: ' + hb + '; взведён: ' + arm + '; extras.txt: ' + x)
        v = 'NOT_FOR_INSTALL'
        if match and re.match(r'^ours ', x, re.I):
            v = 'ALREADY'
        elif match and (x == 'absent' or x == 'noetc'):
            v = 'OK_FOR_INSTALL'
        if not match:
            log.say('ИТОГ: плата или порт НЕ как в пакете - 81 откажет; пакет надо переделать. Скажите Claude.')
        elif v == 'OK_FOR_INSTALL' and x == 'noetc':
            log.say('ИТОГ: плата и порт как в пакете; папки /fs/microsd/etc на SD нет - 81 создаст её и запишет extras.txt. Ставить можно после «да» владельца (81).')
        elif v == 'OK_FOR_INSTALL':
            log.say('ИТОГ: плата и порт как в пакете, extras.txt нет - ставить можно после «да» владельца (81).')
        elif re.match(r'^unclear', x, re.I):
            log.say('ИТОГ: ls и cat по-разному говорят про extras.txt - 81 откажет. Скажите Claude.')
        elif v == 'ALREADY':
            log.say('ИТОГ: строка HEARTBEAT 4 Гц уже стоит.')
        else:
            log.say('ИТОГ: extras.txt уже есть с другим содержимым - 81 его не тронет, решает владелец. Скажите Claude.')
        log.add('# VERDICT ' + v)
        return 0
    if mode == 'after':
        if code != 0:
            log.add('# VERDICT REFUSED')
            log.fail('полётник не прочитан: ' + val(raw, 'RESULT') + '. Ничего не менялось.', 4)
        r = bb.parse_double(hb.split(' ')[0])
        r = 0.0 if r is None else r
        ok = bool(re.match(r'^ours ', x, re.I)) and d == DEV and 3.5 <= r <= 4.5
        log.say('extras.txt: ' + x + '; порт: ' + d + '; HEARTBEAT ' + fmt_num(r) + ' Гц (нужно 3,5-4,5).')
        log.add('# VERDICT ' + ('OK' if ok else 'NOT_OK'))
        if ok:
            log.say('ИТОГ: строка на месте, полётник сообщает режим ≈4 раза в секунду.')
            return 0
        log.say('ИТОГ: условия не выполнены (строки выше). Скажите Claude.')
        return 5
    # install / rollback
    log.add('# RESULT ' + val(raw, 'RESULT'))
    if code == 0:
        log.say('ИТОГ: строка записана в extras.txt, HEARTBEAT уже 4 Гц. Дальше: перезагрузить полётник (питание, дрон не взведён, винты сняты), потом 83.' if mode == 'install'
                else 'ИТОГ: extras.txt перенесён (не удалён), HEARTBEAT 1 Гц. После перезагрузки полётника будет как до пакета; проверка - 80.')
    elif code == 3:
        log.say('ИТОГ: строка уже стоит, ничего не делал.' if mode == 'install' else 'ИТОГ: extras.txt нет, откатывать нечего.')
    elif code == 4:
        log.say('ИТОГ: отказ, ничего не менялось: ' + val(raw, 'RESULT'))
    else:
        log.say('СТОП: изменение начато, итог не тот: ' + val(raw, 'RESULT') + '. Ничего не трогайте, скажите Claude.')
    return code


def fmt_num(r):
    """Число, как его печатает Windows PowerShell (15 значащих цифр: 4 -> 4, 3.98 -> 3.98; NaN, бесконечность - словом)."""
    if r != r:
        return 'NaN'
    if r in (float('inf'), float('-inf')):
        return ('-' if r < 0 else '') + 'Infinity'
    return '%.15g' % r


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
