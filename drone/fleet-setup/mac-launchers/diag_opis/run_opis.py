# -*- coding: utf-8 -*-
# run_opis.py (Claude, 04.12.2026, пускачи Мака, шаг diag_opis; по образцу diag_floor/run_floor_rate.py; правка по независимой проверке
# review_pg1f_step_20261204, часть C). ТОЛЬКО ЧТЕНИЕ: опись карты Pi bumblebee-e6b1 для «золотого» образа.
# Скрипт pi/opis.sh уходит по ssh в «bash -s»; на Pi файлов не создаёт. Он печатает имена файлов и папок, имена профилей сети Wi-Fi, размеры,
# число строк, версию и hostname; содержимое файлов не печатает. В ОКНО идут только числа и самые большие папки; все имена - только в файл
# описи и в журнал (их считать личными, наружу не отдавать).
# «Нет», «не прочитано» и «обрезано» различаются: у каждого раздела свои строки OP_STATUS и OP_COUNT, итог пишет словами, а не нулём.
# Запуск - 96_opis_karty_e6b1.command (главный чат может сам). Коды: 0 прочитано (пробелы названы в итоге); 4 отказ или не прочитано.
# --generate-only / --from-raw ФАЙЛ - только для тестов на Маке (к дрону не подключаются).
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'lib'))
import bb_mac as bb  # noqa: E402

SUMS = 'SHA256SUMS.txt'
# в окно и в журнал не пускаем: управляющие знаки (и табуляцию), C1, знаки разворота текста и разделители строк Юникода (как в run_proverka.py)
CTRL = re.compile('[' + ''.join(chr(a) + '-' + chr(b) for a, b in ((0x00, 0x1f), (0x7f, 0x9f), (0x200e, 0x200f), (0x2028, 0x202e), (0x2066, 0x2069))) + ']')
MAX_LEN = 300
NAME_LEN = 60
SSH_TIMEOUT_S = 420      # на Pi общий предел 240 с + последняя тяжёлая команда не дольше 120 с
WHY = {'no_access': 'нет доступа без sudo', 'no_answer': 'команда не ответила', 'timeout': 'команда не уложилась во время',
       'skipped': 'пропущено: кончилось время', 'not_dir': 'это не папка'}
# (раздел, метка строк данных или None)
SECTIONS = [('home', 'OP_HOME'), ('ssh', 'OP_SSH'), ('secretfiles', 'OP_SECRETFILE'), ('bb_backup', 'OP_BACKUP'), ('opt', 'OP_OPT'),
            ('var_backups', 'OP_VARBACKUP'), ('units', 'OP_UNIT'), ('users', 'OP_USER'), ('sudoers_d', 'OP_SUDOERS'), ('polkit', 'OP_POLKIT'),
            ('netplan', 'OP_NETPLAN'), ('nm_connections', 'OP_NMFILE'), ('wifi_profiles', 'OP_NM'), ('cron', 'OP_CRON'), ('boot_firmware', 'OP_BOOT'),
            ('cloud', 'OP_CLOUD'), ('etc_bumblebee', 'OP_ETCBB'), ('ssh_hostkeys', 'OP_HOSTKEY'), ('bb_mission', 'OP_BBM'),
            ('home_sizes', 'OP_HOMESIZE'), ('bench_ws', 'OP_WS'), ('sizes', 'OP_SIZE'), ('big', 'OP_BIG')]


def clean(s, n=MAX_LEN):
    s = CTRL.sub('?', s)
    return s if len(s) <= n else s[:n - 1] + '…'


def build(ctx):
    ok, g = bb.sums_ok(HERE, 'pi/opis.sh', SUMS)
    if not ok:
        bb.stop('файл pi/opis.sh не совпал с ' + SUMS + ' (sha256 ' + g + '). Ничего не сделано.', 4)
    text = bb.crlf_to_lf(bb.read_text(os.path.join(HERE, 'pi', 'opis.sh')))
    return bb.put_target_host(text, 'pi/opis.sh', ctx.name)


def lines_of(raw):
    return [l[:-1] if l.endswith('\r') else l for l in raw.split('\n')]


def why_not_read(raw, rc, test_ok):
    """Пустая строка, если опись дочитана; иначе - почему нет. OP_DONE должна быть ровно одна и последней строкой вывода."""
    ls = [l for l in lines_of(raw) if l.strip() != '']
    if rc == -999:
        return 'не уложилась в ' + str(SSH_TIMEOUT_S) + ' с, остановлена'
    if rc != 0:
        return 'код ssh ' + str(rc)
    if not ls or ls[-1] != 'OP_DONE' or ls.count('OP_DONE') != 1:
        return 'нет строки OP_DONE в конце вывода'
    if 'OP_FORMAT 2' not in ls:
        return 'вывод не того вида (нет строки OP_FORMAT 2)'
    if not test_ok and any(l.startswith('OP_TEST_ROOT') for l in ls):
        return 'на Pi задан BB_TEST_ROOT: это опись подставного корня, а не карты'
    return ''


def parse(raw):
    ls = lines_of(raw)
    p = {'lines': ls, 'status': {}, 'count': {}, 'tag': {}}
    for l in ls:
        m = re.fullmatch(r'OP_STATUS (\S+) (\S+)', l)
        if m:
            p['status'].setdefault(m.group(1), []).append(m.group(2))
        m = re.fullmatch(r'OP_COUNT (\S+) total=(\d+|\?) shown=(\d+)', l)
        if m:
            p['count'].setdefault(m.group(1), []).append((m.group(2), int(m.group(3))))
        m = re.match(r'(OP_[A-Z_]+)\| ', l)
        if m:
            p['tag'][m.group(1)] = p['tag'].get(m.group(1), 0) + 1
    return p


def sect(p, sec, tag):
    """Счёт раздела словами: число | «нет» | «не прочитано (почему)»; обрезанный список назван обрезанным. Ответ (текст, прочитано ли)."""
    st, cn = p['status'].get(sec, []), p['count'].get(sec, [])
    if not st and not cn:
        return 'не прочитано (нет строк раздела)', False
    if len(st) != 1 or len(cn) > 1:
        return 'не прочитано (строки раздела повторяются)', False
    st = st[0]
    if st == 'absent':
        return 'нет', True
    if st not in ('ok', 'partial'):
        return 'не прочитано (' + WHY.get(st, clean(st, 40)) + ')', False
    if not cn or cn[0][0] == '?':
        return 'не прочитано (нет строки счёта)', False
    total, shown = int(cn[0][0]), cn[0][1]
    t = str(total)
    if shown < total:
        t += ' (обрезано: показано ' + str(shown) + ' из ' + str(total) + ')'
    if st == 'partial':
        t += ' (часть не прочитана)'
    if tag and p['tag'].get(tag, 0) != shown:
        return t + ' (НЕ СХОДИТСЯ: строк в выводе ' + str(p['tag'].get(tag, 0)) + ')', False
    return t, st == 'ok'


def mb(size, state):
    if state == 'absent':
        return 'нет'
    if size.isdigit():
        return size + ' МБ' + (' или больше (часть не прочитана)' if state == 'partial' else '')
    return 'не прочитано (' + WHY.get(state, clean(state, 40)) + ')'


def summary(raw, test_root=False):
    """Строки для окна: только числа и самые большие папки домашней папки. Ответ (строки, разделы с пробелами)."""
    p = parse(raw)
    ls = p['lines']
    gaps = []

    def s(sec):
        tag = dict(SECTIONS).get(sec)
        t, ok = sect(p, sec, tag)
        if not ok:
            gaps.append(sec)
        return t

    out = ['ИТОГ ОПИСИ (только числа и самые большие папки; все имена - в файле описи):']
    if test_root:
        out.append('  ТЕСТ: это опись подставного корня (BB_TEST_ROOT), а не карты дрона.')
    df = [re.fullmatch(r'OP_DF\s+(\d+)M\s+(\d+)M\s+(\d+)M\s*', l) for l in ls if l.startswith('OP_DF')]
    dfs = p['status'].get('df', [])
    if len(df) == 1 and df[0] and dfs == ['ok']:
        out.append('  карта: всего ' + df[0].group(1) + ' МБ, занято ' + df[0].group(2) + ' МБ, свободно ' + df[0].group(3) + ' МБ')
    else:
        gaps.append('df')
        out.append('  карта: не прочитано (' + (WHY.get(dfs[0], clean(dfs[0], 40)) if len(dfs) == 1 and dfs[0] != 'ok' else 'нет строки OP_DF или её состояния') + ')')
    # домашняя папка: типы из OP_HOME, размеры из OP_HOMESIZE; в окно - только папки
    types = {}
    for l in ls:
        m = re.fullmatch(r'OP_HOME\| (\w) (.*)', l)
        if m:
            types[m.group(2)] = m.group(1)
    known, unknown, unknown_other, skipped = [], [], 0, 0
    for l in ls:
        m = re.fullmatch(r'OP_HOMESIZE\| (\d+|\?|-) (\w+) (.*)', l)
        if not m:
            continue
        size, state, name = m.groups()
        if state == 'skipped':
            skipped += 1
        elif not size.isdigit():
            if types.get(name) == 'd':
                unknown.append(name)
            else:
                unknown_other += 1
        elif types.get(name) == 'd':
            known.append((int(size), name, state))
    known.sort(key=lambda x: (-x[0], x[1]))
    top = ', '.join(clean(n, NAME_LEN) + ' ' + str(z) + ' МБ' + (' или больше' if st == 'partial' else '') for z, n, st in known[:6])
    out.append('  домашняя папка: записей ' + s('home') + '; размеры сняты у ' + s('home_sizes') + '; самые большие папки: ' + (top or 'нет данных'))
    if unknown or unknown_other:
        out.append('  ВНИМАНИЕ: размер НЕ ПРОЧИТАН (du не уложился или не ответил) - эти папки могут быть самыми большими: '
                   + (', '.join(clean(n, NAME_LEN) for n in unknown[:8]) or 'нет') + (' и ещё папок: ' + str(len(unknown) - 8) if len(unknown) > 8 else '')
                   + ('; других записей (не папок): ' + str(unknown_other) if unknown_other else ''))
    if skipped:
        out.append('  ВНИМАНИЕ: размер ПРОПУЩЕН (кончился общий предел времени на Pi) у записей домашней папки: ' + str(skipped))
    out.append('  ~/.ssh: записей ' + s('ssh') + '; файлов с возможными секретами (по списку имён): ' + s('secretfiles') + '; резервов ~/bb_backup: ' + s('bb_backup'))
    out.append('  /var/lib/bb_mission: записей ' + s('bb_mission') + '; /var/backups: ' + s('var_backups') + '; /opt: ' + s('opt') + '; /etc/bumblebee: ' + s('etc_bumblebee'))
    ct = [re.fullmatch(r'OP_CRONTAB_LINES (\d+|\?)', l) for l in ls if l.startswith('OP_CRONTAB_LINES')]
    cs = p['status'].get('crontab', [])
    if len(ct) == 1 and ct[0] and ct[0].group(1) != '?' and len(cs) == 1 and cs[0] in ('ok', 'absent'):
        cron = ct[0].group(1) if cs[0] == 'ok' else 'нет'
    else:
        gaps.append('crontab')
        cron = 'не прочитано (' + (WHY.get(cs[0], clean(cs[0], 40)) if len(cs) == 1 else 'нет строк раздела') + ')'
    out.append('  своих служб и таймеров: ' + s('units') + '; пользователей: ' + s('users') + '; /etc/sudoers.d: ' + s('sudoers_d') + '; правил polkit: ' + s('polkit')
               + '; /etc/cron.d: ' + s('cron') + '; строк crontab: ' + cron)
    out.append('  сеть: профилей (nmcli): ' + s('wifi_profiles') + '; файлов в /etc/NetworkManager/system-connections: ' + s('nm_connections') + '; /etc/netplan: ' + s('netplan'))
    fl = [re.fullmatch(r'OP_BOOT_FLAGS((?: (?:network-config|user-data|meta-data))+| none)', l) for l in ls if l.startswith('OP_BOOT_FLAGS')]
    flags = ('нет' if fl[0].group(1) == ' none' else 'ЕСТЬ:' + fl[0].group(1)) if len(fl) == 1 and fl[0] else 'не прочитано'
    mi = [re.fullmatch(r'OP_MACHINE_ID present=(yes|no) type=(\S) bytes=(\d+|\?|-)', l) for l in ls if l.startswith('OP_MACHINE_ID')]
    mid = ('не прочитано' if len(mi) != 1 or not mi[0] else 'нет' if mi[0].group(1) == 'no' else 'есть, байт: ' + mi[0].group(3))
    if mid == 'не прочитано':
        gaps.append('machine_id')
    out.append('  образ: /boot/firmware: записей ' + s('boot_firmware') + ', файлы cloud-init (network-config, user-data, meta-data): ' + flags
               + '; /var/lib/cloud: ' + s('cloud') + '; /etc/machine-id: ' + mid + '; ключей узла /etc/ssh/ssh_host_*: ' + s('ssh_hostkeys'))
    sizes = []
    for l in ls:
        m = re.fullmatch(r'OP_SIZE\| (\d+|\?|-) (\w+) (/[a-z_/]+)', l)
        if m:
            sizes.append(m.group(3) + ' ' + mb(m.group(1), m.group(2)))
    zs = s('sizes')
    out.append('  размеры: ' + ('; '.join(sizes) if sizes else 'нет данных') + ('' if zs.isdigit() else ' [' + zs + ']')
               + '; папок рабочих областей (bench_ws, ros2_ws) с размером: ' + s('bench_ws'))
    out.append('  самые большие папки (du, 3 уровня; список - в файле): ' + s('big'))
    ns = [l for l in ls if l.startswith('OP_NEEDSUDO| ')]
    out.append('  /root и /etc/shadow: нужен sudo, не читал' if len(ns) == 2 else '  /root и /etc/shadow: не читал (строк OP_NEEDSUDO ' + str(len(ns)) + ')')
    dl = [re.fullmatch(r'OP_DEADLINE limit=(\d+) elapsed=(\d+) skipped=(\d+)', l) for l in ls if l.startswith('OP_DEADLINE')]
    if len(dl) == 1 and dl[0]:
        if int(dl[0].group(3)) > 0:
            out.append('  ВНИМАНИЕ: общий предел времени на Pi (' + dl[0].group(1) + ' с) кончился: пропущено тяжёлых команд - ' + dl[0].group(3)
                       + ' (заняло ' + dl[0].group(2) + ' с)')
    else:
        gaps.append('deadline')
    na = sum(1 for l in ls if l.startswith('OP_NOACCESS| '))
    if na:
        out.append('  К СВЕДЕНИЮ: вложенных папок без доступа: ' + str(na) + ' (строки OP_NOACCESS в файле)')
    gaps = list(dict.fromkeys(gaps))
    if gaps:
        out.append('  ВНИМАНИЕ: НЕ ПРОЧИТАНО или прочитано не всё: ' + ', '.join(gaps) + '. По такой описи нельзя решать «этого на карте нет».')
    return [clean(l) for l in out], gaps


def main(argv):
    gen_only = '--generate-only' in argv
    from_raw = argv[argv.index('--from-raw') + 1] if '--from-raw' in argv else ''
    ctx = bb.Ctx()
    ctx.assert_all()
    out = bb.out_dir(HERE)
    name = 'opis_' + bb.stamp_now()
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
    run_err = bb.new_out_file(out, name + '.run.err.txt')
    err = ''
    if from_raw:
        log.say('ТЕСТ НА МАКЕ: вывод Pi читается из файла ' + from_raw + ', к дрону не подключаюсь.')
        raw, rc, raw_file = bb.read_text(from_raw), 0, from_raw
    else:
        bb.ssh_ready(ctx, log)
        bb.test_drone(ctx, log, bb.new_out_file(out, name + '.host.txt'), err_file)
        log.say('Читаю опись карты (имена и размеры, до 7 минут). Дрон на столе, не взведён, не в полёте. Окно не закрывать.')
        rc = bb.run_pi_script(ctx, gen, raw_file, run_err, SSH_TIMEOUT_S)
        raw = bb.read_text(raw_file) if os.path.exists(raw_file) else ''
        err = bb.read_text(run_err) if os.path.exists(run_err) else ''
    keep = [clean(l, 2000) for l in lines_of(raw) if l.startswith('OP_')]
    if keep:
        log.add('\n'.join(keep))                     # всё - в журнал (без управляющих знаков, одной записью); в окно - только итог
    why = why_not_read(raw, rc, bool(from_raw))
    if why:
        log.add('# VERDICT NOT_READ')
        log.say('Код ssh: ' + ('нет (остановлена по времени)' if rc == -999 else str(rc)) + '. Вывод Pi: ' + raw_file)
        tail = [l for l in lines_of(err) if l.strip() != ''][-5:]
        for l in tail:
            log.say('  stderr: ' + clean(l))
        if not tail:
            log.say('  stderr: пусто')
        log.fail('опись не прочитана (' + why + '). Ничего не менялось.', 4)
    rows, gaps = summary(raw, any(l.startswith('OP_TEST_ROOT') for l in lines_of(raw)))
    for l in rows:
        log.say(l)
    log.add('# VERDICT READ' + (' GAPS ' + ','.join(gaps) if gaps else ''))
    log.say('Готово: опись прочитана' + (' (пробелы названы выше)' if gaps else '') + '. Вся опись - в файле ' + raw_file
            + ' (в нём имена файлов и сетей Wi-Fi: считать личным, наружу не отдавать). Ничего не менялось.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
