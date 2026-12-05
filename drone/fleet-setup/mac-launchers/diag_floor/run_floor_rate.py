# -*- coding: utf-8 -*-
# run_floor_rate.py (Claude, 04.12.2026, пускачи Мака, шаг diag_floor; по образцу pg1_chtenie/run_rates.py). ТОЛЬКО ЧТЕНИЕ: почему floor_frame
# на bumblebee-e6b1 считает rate_hz 5,6-7,2 вместо 8-12. Скрипт pi/floor_rate.sh (с pi/floor_rate_probe.py внутри) уходит по ssh в «bash -s»;
# на Pi файлов не создаёт. Запуск - 95_chastota_floor_e6b1.command (главный чат может сам: только чтение). Коды: 0 прочитано; 4 отказ или не прочитано.
# --generate-only / --from-raw ФАЙЛ - только для тестов на Маке (к дрону не подключаются).
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'lib'))
import bb_mac as bb  # noqa: E402

SUMS = 'SHA256SUMS.txt'
SHOW = re.compile(r'^(FR_|RATE |DS_KEYS|DS_TBOOT|SEQ_SYS1_COMP1|STATE_ARMED_SEEN|FF_RATE_HZ|PROBE_MAX_LOOP_S|FLOOR_RATES_DONE)')
CTRL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')   # управляющие знаки с Pi в окно Терминала не пускаем


def build(ctx):
    """Скрипт для Pi: суммы обоих файлов = SHA256SUMS.txt, подстановка имени, затем код Python вместо строки #@@PY@@."""
    for rel in ('pi/floor_rate.sh', 'pi/floor_rate_probe.py'):
        ok, g = bb.sums_ok(HERE, rel, SUMS)
        if not ok:
            bb.stop('файл ' + rel + ' не совпал с ' + SUMS + ' (sha256 ' + g + '). Ничего не сделано.', 4)
    text = bb.crlf_to_lf(bb.read_text(os.path.join(HERE, 'pi', 'floor_rate.sh')))
    py = bb.crlf_to_lf(bb.read_text(os.path.join(HERE, 'pi', 'floor_rate_probe.py')))
    if re.search(r'(?m)^FRPY\s*$', py, re.I):
        bb.stop('в floor_rate_probe.py есть строка FRPY', 4)
    text = bb.put_target_host(text, 'pi/floor_rate.sh', ctx.name)
    if len(re.findall(r'(?m)^#@@PY@@\n', text)) != 1:
        bb.stop('в pi/floor_rate.sh нет ровно одной строки #@@PY@@', 4)
    return re.sub(r'(?m)^#@@PY@@\n', lambda m: py.rstrip('\n') + '\n', text, count=1)


def first_float(pattern, raw):
    m = re.search(pattern, raw, re.M)
    return bb.parse_double(m.group(1)) if m else None


def summary(raw):
    """Одна строка простыми словами - только цифры из вывода, без вывода о причине."""
    ds = first_float(r'^RATE DISTANCE_SENSOR\(132\)down \S+ ([0-9.]+) ', raw)
    fc = first_float(r'^DS_TBOOT n=\d+ .*fc_rate_hz=([0-9.]+)', raw)
    rc = first_float(r'^RATE RC_CHANNELS\(65\) \S+ ([0-9.]+) ', raw)
    al = first_float(r'^RATE ALL_SYS1 \S+ ([0-9.]+) ', raw)
    sq = re.search(r'^SEQ_SYS1_COMP1 got=(\d+) lost=(\d+)', raw, re.M)
    st = first_float(r'^RATE /floor_frame/status ([0-9.]+) ', raw)
    ff = first_float(r'^FF_RATE_HZ n=\d+ min=\S+ max=\S+ last=([0-9.]+)', raw)
    arm = re.search(r'^STATE_ARMED_SEEN (\w+)', raw, re.M)
    svc = re.search(r'^FR_SVC bumblebee (\S*)', raw, re.M)
    f = lambda v: 'нет' if v is None else ('%.1f' % v).replace('.', ',')

    def cpu(tag):
        m = re.search(r'^FR_TOP' + tag + r'\| %Cpu\(s\):(.*)$', raw, re.M)
        return m.group(1).strip() if m else 'нет'
    la = re.search(r'^FR_LOADB (\S+) (\S+) (\S+)', raw, re.M)
    lines = ['ИТОГ (только цифры, без вывода о причине):',
             '  дальномер: на входе Pi ' + f(ds) + ' Гц; полётник шлёт по своим меткам времени ' + f(fc) + ' Гц; floor_frame сам считает '
             + f(ff) + ' Гц (статус ' + f(st) + ' Гц)',
             '  контроль: RC_CHANNELS ' + f(rc) + ' Гц; все сообщения автопилота ' + f(al) + ' Гц; пакетов автопилота '
             + ('получено ' + sq.group(1) + ', пропущено ' + sq.group(2) if sq else 'нет данных'),
             '  загрузка Pi: CPU до замера: ' + cpu('A') + ' | после: ' + cpu('B') + '; load после ' + (' '.join(la.groups()) if la else 'нет'),
             '  взведён за время замера: ' + (arm.group(1) if arm else 'нет данных') + '; служба bumblebee: ' + (svc.group(1) if svc else 'нет данных')]
    if not ds or not (svc and svc.group(1) == 'active'):
        lines.append('  ВНИМАНИЕ: дальномера на входе нет или служба не active - цифры выше не годятся для разбора.')
    return '\n'.join(lines)


def main(argv):
    gen_only = '--generate-only' in argv
    from_raw = argv[argv.index('--from-raw') + 1] if '--from-raw' in argv else ''
    ctx = bb.Ctx()
    ctx.assert_all()
    out = bb.out_dir(HERE)
    name = 'floor_rate_' + bb.stamp_now()
    log = bb.Log(bb.new_out_file(out, name + '.log'))
    text = build(ctx)
    gen = bb.new_out_file(out, name + '.generated.sh')
    bb.write_new(gen, text)
    log.say(bb.iso() + ' ' + name + ' ТОЛЬКО ЧТЕНИЕ, ' + ctx.name + ' ' + ctx.host + '; скрипт ' + gen + '; Мак ' + bb.mac_name())
    if gen_only:
        log.say('GenerateOnly: к дрону не подключаюсь.')
        return 0
    raw_file = bb.new_out_file(out, name + '.txt')
    err_file = bb.new_out_file(out, name + '.err.txt')
    if from_raw:
        log.say('ТЕСТ НА МАКЕ: вывод Pi читается из файла ' + from_raw + ', к дрону не подключаюсь.')
        raw = bb.read_text(from_raw)
    else:
        bb.ssh_ready(ctx, log)
        bb.test_drone(ctx, log, bb.new_out_file(out, name + '.host.txt'), err_file)
        log.say('Меряю на Pi (только чтение, около 50 секунд). Окно не закрывать.')
        bb.run_pi_script(ctx, gen, raw_file, err_file, 150)
        raw = bb.read_text(raw_file) if os.path.exists(raw_file) else ''
    for l in re.split(r'\r?\n', raw):
        if SHOW.match(l):
            log.say(CTRL.sub('?', l))
    if not re.search(r'(?m)^FLOOR_RATES_DONE', raw):
        log.add('# VERDICT NOT_READ')
        bb.stop('замер не прочитан (нет FLOOR_RATES_DONE). Ничего не менялось.', 4)
    for l in summary(raw).split('\n'):
        log.say(l)
    log.add('# VERDICT READ')
    log.say('Готово: замер прочитан (строки выше). Ничего не менялось.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
