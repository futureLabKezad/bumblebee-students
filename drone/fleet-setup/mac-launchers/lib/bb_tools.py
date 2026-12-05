# -*- coding: utf-8 -*-
# bb_tools.py (Claude, 30.11.2026) - служебные шаги пускачей Мака для bumblebee-e6b1. Запускаются только из .command (двойной щелчок владельца):
#  mackey      (00, МЕНЯЕТ ДРОН): ключ Мака ~/.ssh/bumblebee_ed25519.pub -> строка в ~/.ssh/authorized_keys пользователя lb на e6b1 (если её нет).
#              Резерв файла до: ~/.ssh/authorized_keys.bak_mac_<метка>. Пароль lb вводит только владелец (в окне ssh). Вернуть - 00b.
#  mackey_undo (00b, МЕНЯЕТ ДРОН): убирает ровно эту строку; резерв ~/.ssh/authorized_keys.bak_mac_undo_<метка>. После этого Мак ходит на дрон только по паролю.
#  service stop|start (01/02, МЕНЯЕТ ДРОН): sudo systemctl stop|start bumblebee; пароль sudo вводит только владелец.
# Перед любой связью: имя Мака, target.conf = e6b1, ключ дрона сверен с отпечатком 24.11 (bb_mac.ensure_known_host). Журналы - out/ этой папки, без перезаписи.
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bb_mac as bb  # noqa: E402

OUT = os.path.join(bb.ROOT, 'out')


def mac_pub():
    p = bb.MAC_KEY + '.pub'
    if not os.path.isfile(p):
        bb.stop('нет открытого ключа Мака ' + p + '. Ничего не сделано.', 4)
    k = bb.read_text(p).strip()
    if not re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/=]{60,80}( [A-Za-z0-9@._-]{1,60})?', k):
        bb.stop('открытый ключ Мака ' + p + ' не одна строка ssh-ed25519. Ничего не сделано.', 4)
    return k


def key_test(ctx, log, name):
    """Пускает ли дрон Мак по ключу (BatchMode, без пароля) и это ли e6b1. Ничего не меняет. Ответ (да/нет, stderr ssh)."""
    ho = bb.new_out_file(OUT, name + '.keytest.txt')
    he = bb.new_out_file(OUT, name + '.keytest.err.txt')
    rc = bb.run_ssh(['-n'] + bb.ssh_opts() + [ctx.host, 'test $(hostname) = ' + ctx.name + ' && echo HOST_OK'], ho, he, 30)
    return rc == 0 and 'HOST_OK' in bb.read_text(ho), (bb.read_text(he).strip() if os.path.exists(he) else '')


def key_works(ctx, log, name):
    return key_test(ctx, log, name)[0]


def remote_add(k, stamp):
    return '\n'.join([
        'set -u',
        '[ "$(hostname)" = "' + bb.E6B1_NAME + '" ] || { echo "MACKEY_STOP hostname $(hostname), нужен ' + bb.E6B1_NAME + '"; exit 1; }',
        "K='" + k + "'",
        'umask 077',
        '[ -d "$HOME/.ssh" ] || mkdir -m 700 "$HOME/.ssh" || { echo "MACKEY_STOP no ~/.ssh"; exit 1; }',
        'F="$HOME/.ssh/authorized_keys"',
        'if [ -e "$F" ] && grep -qxF "$K" "$F"; then echo "MACKEY_ALREADY"; exit 0; fi',
        'B="$F.bak_mac_' + stamp + '"',
        '[ -e "$B" ] && { echo "MACKEY_STOP backup $B exists"; exit 1; }',
        'if [ -e "$F" ]; then cp -p "$F" "$B" || { echo "MACKEY_STOP no backup"; exit 1; }; echo "MACKEY_BACKUP $B"; else echo "MACKEY_BACKUP none (file was absent)"; fi',
        'if [ -s "$F" ] && [ -n "$(tail -c1 "$F")" ]; then printf \'\\n\' >> "$F"; fi',
        'printf \'%s\\n\' "$K" >> "$F"',
        'if grep -qxF "$K" "$F"; then echo "MACKEY_ADDED"; else echo "MACKEY_FAILED"; fi',
        ''])


def remote_undo(k, stamp):
    return '\n'.join([
        'set -u',
        '[ "$(hostname)" = "' + bb.E6B1_NAME + '" ] || { echo "MACKEY_STOP hostname $(hostname), нужен ' + bb.E6B1_NAME + '"; exit 1; }',
        "K='" + k + "'",
        'umask 077',
        'F="$HOME/.ssh/authorized_keys"',
        'if [ ! -e "$F" ] || ! grep -qxF "$K" "$F"; then echo "MACKEY_ABSENT"; exit 0; fi',
        'B="$F.bak_mac_undo_' + stamp + '"',
        '[ -e "$B" ] && { echo "MACKEY_STOP backup $B exists"; exit 1; }',
        '[ -e "$F.mac_new" ] && { echo "MACKEY_STOP $F.mac_new exists"; exit 1; }',
        'cp -p "$F" "$B" || { echo "MACKEY_STOP no backup"; exit 1; }',
        'echo "MACKEY_BACKUP $B"',
        'grep -vxF "$K" "$B" > "$F.mac_new"; r=$?',
        '[ "$r" -le 1 ] || { echo "MACKEY_STOP grep failed ($r), authorized_keys not changed"; exit 1; }',
        'n_old=$(grep -c "" "$B"); n_key=$(grep -cxF "$K" "$B"); n_new=$(grep -c "" "$F.mac_new")',
        '[ "$n_new" -eq $((n_old - n_key)) ] || { echo "MACKEY_STOP line count $n_old-$n_key != $n_new, authorized_keys not changed"; exit 1; }',
        'chmod 600 "$F.mac_new" && mv "$F.mac_new" "$F" || { echo "MACKEY_FAILED replace"; exit 1; }',
        'if grep -qxF "$K" "$F"; then echo "MACKEY_FAILED still there"; else echo "MACKEY_REMOVED"; fi',
        ''])


def mackey(undo):
    ctx = bb.Ctx()
    ctx.assert_all()
    os.makedirs(OUT, exist_ok=True)
    t = bb.now()
    stamp = bb.stamp_now(t)
    name = ('mackey_undo_' if undo else 'mackey_') + stamp
    log = bb.Log(bb.new_out_file(OUT, name + '.log'))
    bb.require_terminal(log)
    log.say(bb.iso(t) + ' ' + name + ' (' + ('00b: убрать' if undo else '00: прописать') + ' ключ Мака на ' + ctx.name + ' ' + ctx.host + '), Мак ' + bb.mac_name())
    k = mac_pub()
    log.say('Ключ Мака: ' + k[:40] + '… (' + os.path.basename(bb.MAC_KEY) + '.pub)')
    bb.ssh_ready(ctx, log)
    works, why = key_test(ctx, log, name + '_before')
    # пароль спрашивать, только если дрон ответил и отказал по ключу (30.11 19:50 дрон был не в сети, а 00 всё равно спросил пароль)
    if not undo and not works and 'Permission denied' not in why:
        log.add('# VERDICT REFUSED')
        log.fail('дрон не ответил (' + (why.splitlines()[-1] if why else 'нет ответа') + '): он выключен или не в сети. Пароль не спрашиваю, ничего не сделано.', 4)
    if not undo and works:
        log.add('# VERDICT ALREADY')
        log.say('ИТОГ: дрон уже пускает Мак по ключу - ничего не делал.')
        return 3
    if undo and not works:
        log.add('# VERDICT REFUSED')
        log.fail('Мак и так не входит на дрон по ключу (или дрон не отвечает) - убирать нечего или нельзя проверить. Ничего не сделано.', 4)
    script = bb.new_out_file(OUT, name + '.generated.sh')
    bb.write_new(script, remote_undo(k, stamp) if undo else remote_add(k, stamp))
    raw = bb.new_out_file(OUT, name + '.txt')
    err = bb.new_out_file(OUT, name + '.err.txt')
    if undo:
        args = bb.ssh_opts() + [ctx.host, 'bash -s']
    else:
        # пароль: без BatchMode, только пароль/keyboard-interactive; ssh спрашивает его в этом окне, вводит владелец
        opts = [o for o in bb.ssh_opts()]
        i = opts.index('BatchMode=yes')
        opts[i] = 'BatchMode=no'
        args = opts + ['-o', 'PubkeyAuthentication=no', '-o', 'PreferredAuthentications=keyboard-interactive,password', '-o', 'NumberOfPasswordPrompts=3', ctx.host, 'bash -s']
        log.say('Сейчас дрон спросит пароль пользователя lb - введите его (только владелец). Символы при вводе не видны.')
    with open(script, 'rb') as fi, open(raw, 'wb') as fo:
        p = subprocess.Popen([bb.SSH] + args, stdin=fi, stdout=fo)
        try:
            rc = p.wait(timeout=600)      # вместе с набором пароля (М5)
        except subprocess.TimeoutExpired:
            p.terminate()                 # мягко: ssh вернёт эхо Терминала
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            subprocess.run(['/bin/stty', 'sane'])
            rc = -999
    out = bb.read_text(raw)
    for l in out.splitlines():
        if l.startswith('MACKEY_'):
            log.say(l)
    log.say('Код ssh: ' + str(rc) + '. Вывод дрона: ' + raw)
    works_after = key_works(ctx, log, name + '_after')
    if not undo:
        if re.search(r'(?m)^MACKEY_(ADDED|ALREADY)', out) and works_after:
            log.add('# VERDICT DONE')
            bb.banner('Готово: дрон пускает Мак по ключу (проверено). Резерв файла ключей - строка MACKEY_BACKUP выше. Вернуть - 00b.')
            return 0
        if re.search(r'(?m)^MACKEY_STOP', out) and not re.search(r'(?m)^MACKEY_BACKUP', out):
            log.add('# VERDICT REFUSED')
            log.fail('дрон отказался (строка MACKEY_STOP выше). Файлы на дроне не менялись.', 4)
        if rc == 255 and not out.strip():
            log.add('# VERDICT REFUSED')
            log.fail('не вошёл на дрон по паролю (код 255). Файлы на дроне не менялись.', 4)
        log.add('# VERDICT PARTIAL_OR_UNKNOWN')
        log.fail('итог неизвестен: ключ записан не так или проверка по ключу не прошла. Ничего не трогайте, скажите Claude.', 6)
    if re.search(r'(?m)^MACKEY_(REMOVED|ABSENT)', out) and not works_after:
        log.add('# VERDICT DONE')
        bb.banner('Готово: строки ключа Мака на дроне больше нет (проверено: по ключу не входит). Резерв - строка MACKEY_BACKUP выше.')
        return 0
    if re.search(r'(?m)^MACKEY_STOP', out) and not re.search(r'(?m)^MACKEY_BACKUP', out):
        log.add('# VERDICT REFUSED')
        log.fail('дрон отказался (строка MACKEY_STOP выше). Файлы на дроне не менялись.', 4)
    log.add('# VERDICT PARTIAL_OR_UNKNOWN')
    log.fail('итог неизвестен. Ничего не трогайте, скажите Claude.', 6)


def service(action):
    if action not in ('stop', 'start'):
        bb.stop('действие не stop/start. Ничего не сделано.', 4)
    ctx = bb.Ctx()
    ctx.assert_all()
    os.makedirs(OUT, exist_ok=True)
    t = bb.now()
    name = 'service_' + action + '_' + bb.stamp_now(t)
    log = bb.Log(bb.new_out_file(OUT, name + '.log'))
    bb.require_terminal(log)
    log.say(bb.iso(t) + ' ' + name + ' (служба bumblebee на ' + ctx.name + ' ' + ctx.host + '), Мак ' + bb.mac_name())
    bb.ssh_ready(ctx, log)
    bb.test_drone(ctx, log, bb.new_out_file(OUT, name + '.host.txt'), bb.new_out_file(OUT, name + '.err.txt'))
    cmd = ('sudo systemctl stop bumblebee; echo; echo -n "служба bumblebee: "; systemctl is-active bumblebee' if action == 'stop'
           else 'sudo systemctl start bumblebee; sleep 5; echo; echo -n "служба bumblebee: "; systemctl is-active bumblebee')
    opts = [o for o in bb.ssh_opts() if o != '-T']
    log.say('Сейчас дрон спросит пароль sudo - введите его (только владелец). Символы при вводе не видны.')
    rc = subprocess.run([bb.SSH, '-t'] + opts + [ctx.host, cmd]).returncode
    log.say('Код ssh: ' + str(rc) + '.')
    # итог - отдельным чтением (только чтение, без sudo)
    so = bb.new_out_file(OUT, name + '.state.txt')
    bb.run_ssh(['-n'] + bb.ssh_opts() + [ctx.host, 'systemctl is-active bumblebee'], so, bb.new_out_file(OUT, name + '.state.err.txt'), 30)
    st = bb.read_text(so).strip()
    log.say('Служба bumblebee сейчас: ' + (st or 'не прочитано'))
    want = ('inactive', 'failed') if action == 'stop' else ('active',)     # М5: после stop бывает failed - служба тоже не работает
    log.add('# VERDICT ' + ('DONE' if st in want else 'NOT_DONE'))
    if st in want:
        bb.banner('Готово: служба bumblebee ' + ('остановлена' if action == 'stop' else 'работает') + '.')
        return 0
    bb.banner('Служба bumblebee не ' + '/'.join(want) + ' (сейчас: ' + (st or 'не прочитано') + '). Скажите Claude.', ok=False)
    return 5


if __name__ == '__main__':
    a = sys.argv[1:]
    if a[:1] == ['mackey']:
        sys.exit(mackey(False))
    if a[:1] == ['mackey_undo']:
        sys.exit(mackey(True))
    if a[:1] == ['service'] and len(a) == 2:
        sys.exit(service(a[1]))
    bb.stop('неизвестная команда: ' + ' '.join(a), 4)
