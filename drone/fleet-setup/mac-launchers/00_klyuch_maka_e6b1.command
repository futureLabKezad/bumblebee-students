#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (192.0.2.21): добавляет открытый ключ этого Мака (~/.ssh/bumblebee_ed25519.pub) одной строкой в ~/.ssh/authorized_keys пользователя lb, если его там нет. Зачем: пускачи Мака ходят на дрон по ключу, без пароля. Резерв файла до: ~/.ssh/authorized_keys.bak_mac_метка. Вернуть: 00b. Пароль lb вводите только вы. Моторы и полётник не трогает."
# 00_klyuch_maka_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; на ПК такого шага не было: там ключ ПК). Запускает ТОЛЬКО владелец двойным щелчком.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in lib/bb_mac.py lib/bb_tools.py lib/check_target.py target.conf; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
print -r -- "Перед связью ключ дрона сверяется с отпечатком, записанным при смене ключей e6b1 24.11: пароль уйдёт только настоящему e6b1."
A1=""
read -r "A1?1 из 1. Прописать ключ Мака на третий дрон (пароль lb попросит дрон). Наберите KEY и Enter: "
[[ "${A1:u}" == "KEY" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I lib/bb_tools.py mackey
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: дрон пускает Мак по ключу. Скажите Claude."
elif [[ $RC == 3 ]]; then print -r -- "Ничего не сделано: ключ уже прописан. Скажите Claude."
elif [[ $RC == 4 ]]; then print -r -- "Ничего не сделано, причина выше. Скажите Claude."
else print -r -- "СТОП: итог неизвестен, ничего не трогайте, скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
