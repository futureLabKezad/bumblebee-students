# -*- coding: utf-8 -*-
# run_wd_read.py (Claude, 05.12.2026, пускачи Мака, шаг diag_watchdog; по образцу diag_floor/run_floor_rate.py). ТОЛЬКО ЧТЕНИЕ: тот ли сторож
# rosbridge (bumblebee-ros-watchdog, ros_watchdog.py) стоит на bumblebee-e6b1, что в репозитории проекта, и что видно в журнале rosbridge.
# Скрипт pi/wd_read.sh уходит по ssh в «bash -s»; на Pi файлов не создаёт. Запуск - 97_storozh_rosbridge_e6b1.command (главный чат может сам).
# Коды: 0 прочитано; 4 отказ или не прочитано. --generate-only / --from-raw ФАЙЛ - только для тестов на Маке (к дрону не подключаются).
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'lib'))
import bb_mac as bb  # noqa: E402

SUMS = 'SHA256SUMS.txt'
SHOW = re.compile(r'^(WD_|STOP)')
CTRL = re.compile(r'[\x00-\x08\x0b-\x1f\x7f]')
# как в репозитории проекта (gcs_mac_20261130/repo/drone, MANIFEST строки 43-44); здесь только для сравнения в итоге
REPO = {'/etc/systemd/system/bumblebee-ros-watchdog.service': 'b1a8f0479750a92ccb9539a8ea9a3683ead3c5e271a17220f9e19ad93acee49b',
        '/home/lb/ros2_ws/src/bumblebee/scripts/ros_watchdog.py': 'aa203345da15f69070293386db07c348729dca49ac3bc556bd367c76839c59cc'}


def build(ctx):
    ok, g = bb.sums_ok(HERE, 'pi/wd_read.sh', SUMS)
    if not ok:
        bb.stop('файл pi/wd_read.sh не совпал с ' + SUMS + ' (sha256 ' + g + '). Ничего не сделано.', 4)
    text = bb.crlf_to_lf(bb.read_text(os.path.join(HERE, 'pi', 'wd_read.sh')))
    return bb.put_target_host(text, 'pi/wd_read.sh', ctx.name)


def summary(raw):
    """Строки простыми словами - только сравнение сумм и числа журнала, без вывода о причине."""
    out = ['ИТОГ (только чтение):']
    m = re.search(r'^WD_SVC active=(\S*) enabled=(\S*)', raw, re.M)
    out.append('  служба bumblebee-ros-watchdog: ' + ('работает=' + (m.group(1) or '?') + ', при старте=' + (m.group(2) or '?') if m else 'нет данных'))
    for path, want in REPO.items():
        f = re.search(r'^WD_FILE ' + re.escape(path) + r' (\S+)', raw, re.M)
        got = f.group(1) if f else 'нет строки'
        out.append('  ' + os.path.basename(path) + ': ' + ('как в репозитории проекта' if got == want else 'ОТЛИЧАЕТСЯ от репозитория (' + got[:16] + ', ждали ' + want[:8] + ')'))
    env = re.search(r'^WD_ENV (.*)$', raw, re.M)
    if env and 'BB_WD_' in env.group(1):
        out.append('  ВНИМАНИЕ: в службе заданы переменные BB_WD_* - настройки не по умолчанию: ' + env.group(1)[:120])
    lg = re.search(r'^WD_LOG lines=(\d+) connected=(\d+) one_client=(\d+) two_clients=(\d+) disconnected=(\d+) traceback=(\d+)', raw, re.M)
    if lg:
        out.append('  журнал rosbridge (последние %s строк): подключений %s, «1 clients total» %s, «2 clients total» %s, отключений %s, Traceback %s' % lg.groups())
    else:
        out.append('  журнал rosbridge: не прочитан')
    return '\n'.join(out)


def main(argv):
    gen_only = '--generate-only' in argv
    from_raw = argv[argv.index('--from-raw') + 1] if '--from-raw' in argv else ''
    ctx = bb.Ctx()
    ctx.assert_all()
    out = bb.out_dir(HERE)
    name = 'wd_read_' + bb.stamp_now()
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
        log.say('Читаю на Pi (только чтение, несколько секунд).')
        bb.run_pi_script(ctx, gen, raw_file, err_file, 60)
        raw = bb.read_text(raw_file) if os.path.exists(raw_file) else ''
    for l in re.split(r'\r?\n', raw):
        if SHOW.match(l):
            log.say(CTRL.sub('?', l))
    if not re.search(r'(?m)^WD_END', raw):
        log.add('# VERDICT NOT_READ')
        bb.stop('не прочитано (нет WD_END). Ничего не менялось.', 4)
    for l in summary(raw).split('\n'):
        log.say(l)
    log.add('# VERDICT READ')
    log.say('Готово: прочитано (строки выше). Ничего не менялось.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
