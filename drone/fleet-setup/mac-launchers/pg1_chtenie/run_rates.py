# -*- coding: utf-8 -*-
# run_rates.py (Claude, 30.11.2026) - перенос run_rates.ps1 (drone_pkg_e6b1_vse_20261130\pg1_chtenie) на Мак. ТОЛЬКО ЧТЕНИЕ: частоты /mavros/state и
# RC_CHANNELS на Pi bumblebee-e6b1. Скрипт pi/rates.sh (с pi/rates_probe.py внутри) уходит по ssh в «bash -s»; на Pi файлов не создаёт.
# Запуск - 90_chastoty_e6b1.command (главный чат может сам: только чтение). Коды: 0 прочитано; 4 отказ или не прочитано.
# --generate-only / --from-raw ФАЙЛ - только для тестов на Маке (к дрону не подключаются).
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'lib'))
import bb_mac as bb  # noqa: E402


def build(ctx):
    """Скрипт для Pi - как в run_rates.ps1 (подстановка имени, затем код Python вместо строки #@@PY@@)."""
    for rel in ('pi/rates.sh', 'pi/rates_probe.py'):
        ok, g = bb.sums_ok(HERE, rel)
        if not ok:
            bb.stop('файл ' + rel + ' не совпал с SHA256SUMS_ПК.txt. Ничего не сделано.', 4)
    text = bb.crlf_to_lf(bb.read_text(os.path.join(HERE, 'pi', 'rates.sh')))
    py = bb.crlf_to_lf(bb.read_text(os.path.join(HERE, 'pi', 'rates_probe.py')))
    if re.search(r'(?m)^RTPY\s*$', py, re.I):
        bb.stop('в rates_probe.py есть строка RTPY', 4)
    text = bb.put_target_host(text, 'pi/rates.sh', ctx.name)
    if len(re.findall(r'(?m)^#@@PY@@\n', text)) != 1:
        bb.stop('в pi/rates.sh нет ровно одной строки #@@PY@@', 4)
    return text.replace('#@@PY@@\n', py.rstrip('\n') + '\n')


def main(argv):
    gen_only = '--generate-only' in argv
    from_raw = argv[argv.index('--from-raw') + 1] if '--from-raw' in argv else ''
    ctx = bb.Ctx()
    ctx.assert_all()
    out = bb.out_dir(HERE)
    name = 'rates_' + bb.stamp_now()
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
        log.say('Считаю частоты на Pi (только чтение, около 40 секунд). Окно не закрывать.')
        bb.run_pi_script(ctx, gen, raw_file, err_file, 120)
        raw = bb.read_text(raw_file) if os.path.exists(raw_file) else ''
    for l in re.split(r'\r?\n', raw):
        if re.match(r'^(RT_|RATE |RC_LAST|RATES_DONE)', l, re.I):
            log.say(l)
    if not re.search(r'(?m)^RATES_DONE', raw, re.I):
        log.add('# VERDICT NOT_READ')
        bb.stop('частоты не прочитаны (нет RATES_DONE). Ничего не менялось.', 4)
    log.add('# VERDICT READ')
    log.say('Готово: частоты прочитаны (строки RATE выше). Ничего не менялось.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
