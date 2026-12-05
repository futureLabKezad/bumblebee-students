# -*- coding: utf-8 -*-
# run_after_flight.py (Claude, 30.11.2026) - перенос drone3_after_flight_e6b1_20261124/run_after_flight_e6b1.ps1 (v2, независимая проверка 24.11) на Мак.
# ТОЛЬКО ЧТЕНИЕ: после полёта забирает журналы третьего дрона bumblebee-e6b1 в новую папку flight_<время> рядом. На дроне ничего не меняет
# (скрипт дрона создаёт и сам убирает только свою временную папку mktemp - как на ПК).
# Скрипт дрона берётся БАЙТ В БАЙТ из копии ПК run_after_flight_e6b1_ПК.ps1.txt (здесь-строка $remote = @'…'@); копия сверяется с SHA256SUMS_ПК.txt.
# Отличия от ПК: адрес - из target.conf (на ПК - перебор сети по MAC; на дроне MAC wlan0 по-прежнему сверяет сам скрипт), ключ дрона сверяется
# с отпечатком e6b1 24.11, ключ Мака, имя/UUID Мака. Коды: 0 собрано; 1 сбор не удался; 4 отказ до связи.
import os
import re
import subprocess
import sys
import base64

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'lib'))
import bb_mac as bb  # noqa: E402

PC_COPY = 'run_after_flight_e6b1_ПК.ps1.txt'
PC_NAME = 'run_after_flight_e6b1.ps1'
PC_SHA = '8991c543b33c14e940f254608eb3367883d660a960b0051e6a1cfe4dd3a6cecc'     # = drone3_after_flight_e6b1_20261124/SHA256SUMS.txt (М12: и в коде, и в списке)
PARTS = [('состояние дрона', r'sostoyanie\.txt$'), ('журнал служб (эта загрузка)', r'journal_tek_zagruzka\.txt$'), ('bumblebee.log', r'tmp/bumblebee\.log$'),
         ('журналы ROS', r'\.ros/log/'), ('сервер заданий', r'var/lib/bb_mission'), ('записи ROS (bags)', r'bag|rosbag|flight_records')]


def remote_script():
    """Скрипт дрона из копии ПК: проверка суммы копии, затем текст здесь-строки, как его отправлял ПК (CRLF -> LF, без последнего перевода строки)."""
    p = os.path.join(HERE, PC_COPY)
    sl = bb.read_text(os.path.join(HERE, 'SHA256SUMS_ПК.txt'))
    m = re.search(r'(?m)^([0-9a-f]{64}) [ *]?' + re.escape(PC_NAME) + r'\s*$', sl)
    if not m or m.group(1) != PC_SHA or bb.sha256_file(p) != PC_SHA:
        bb.stop('копия скрипта ПК ' + PC_COPY + ' не совпала с SHA256SUMS_ПК.txt. Ничего не сделано.', 4)
    t = bb.crlf_to_lf(bb.read_text(p))
    r = re.findall(r"(?ms)^\$remote = @'\n(.*?)\n'@$", t)
    if len(r) != 1:
        bb.stop('в копии скрипта ПК нет ровно одной здесь-строки $remote. Ничего не сделано.', 4)
    return r[0]


def main(argv, t=None):
    ctx = bb.Ctx()
    ctx.assert_all()
    t = t or bb.now()
    out = os.path.join(HERE, 'flight_' + bb.stamp_now(t))
    if os.path.lexists(out):
        bb.stop('папка ' + out + ' уже есть. Ничего не сделано.', 4)
    remote = remote_script()
    os.makedirs(out)
    log = bb.Log(os.path.join(out, 'сбор.log'))

    def L(msg):
        log.say(bb.now().strftime('%Y-%m-%d %H:%M:%S') + ' ' + msg)
    L('ТОЛЬКО ЧТЕНИЕ: журналы ' + ctx.name + ' ' + ctx.host + ' после полёта (Мак ' + bb.mac_name() + ')')
    bb.ssh_ready(ctx, log)
    bb.test_drone(ctx, log, os.path.join(out, 'host.txt'), os.path.join(out, 'host.err.txt'))
    b64 = base64.b64encode(remote.encode('utf-8')).decode('ascii')
    tgz = os.path.join(out, 'drone_e6b1_logs.tgz')
    err = os.path.join(out, 'ssh.err.txt')
    L('Забираю журналы (только чтение, до 10 минут). Окно не закрывать.')
    rc = bb.run_ssh(['-n'] + bb.ssh_opts() + [ctx.host, 'bash -c "$(echo ' + b64 + ' | base64 -d)"'], tgz, err, 600)
    if rc == -999:
        L('ssh не уложился в 600 с и оборван (Мак сам прервал связь; на дроне скрипт мог оставить свою папку в /tmp) - архив может быть неполным.')
    L('ssh код ' + str(rc) + ', архив ' + str(os.path.getsize(tgz) if os.path.exists(tgz) else 0) + ' байт')
    try:
        names = subprocess.run(['/usr/bin/tar', '-tzf', tgz], capture_output=True, text=True, timeout=120).stdout.splitlines()
    except Exception:
        names = []
    bb.write_new(os.path.join(out, 'состав_архива.txt'), ''.join(n + '\n' for n in names))
    have = {}
    for k, rx in PARTS:
        have[k] = sum(1 for n in names if re.search(rx, n, re.I))
        L('  %s: %s' % (k, 'есть' if have[k] > 0 else 'НЕТ'))
    ok = have['состояние дрона'] > 0 and have['журнал служб (эта загрузка)'] > 0
    if ok:
        log.add('# VERDICT COLLECTED')
        L('ИТОГ: журналы собраны в ' + out + ' (что есть и чего нет - строки выше). PX4 ULog - отдельно (на ПК было через QGC Log Download; на Маке QGC нет - см. README).')
    else:
        log.add('# VERDICT NOT_COLLECTED')
        L('ИТОГ: СБОР НЕ УДАЛСЯ (ssh код ' + str(rc) + '; в архиве нет состояния дрона) - скажите Claude.')
    # суммы - последними, после итога (на ПК сумма сбор.log считалась до строки ИТОГ и потом не сходилась)
    rows = []
    for n in sorted(os.listdir(out)):
        p = os.path.join(out, n)
        if n != 'SHA256SUMS.txt' and os.path.isfile(p):
            rows.append('%s  %s' % (bb.sha256_file(p), n))
    bb.write_new(os.path.join(out, 'SHA256SUMS.txt'), ''.join(r + '\n' for r in rows))
    print('Суммы файлов: ' + os.path.join(out, 'SHA256SUMS.txt'))
    return 0 if ok else 1

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
