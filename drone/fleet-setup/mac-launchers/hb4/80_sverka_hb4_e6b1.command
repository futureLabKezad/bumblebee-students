#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): через Pi и консоль PX4 читает плату полётника, порт канала Pi, частоту HEARTBEAT и есть ли файл запуска extras.txt на SD полётника. Ничего не меняет ни на Pi, ни на полётнике, пароль не нужен. Служба bumblebee должна работать."
# 80_sverka_hb4_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 80_sverka_hb4_e6b1.cmd пакета drone_pkg_hb4_e6b1_20261130). Разрешение не нужно. Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 80_sverka_hb4_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_hb4.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf SHA256SUMS_ПК.txt pi/hb4.sh pi/hb_shell.py; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_hb4.py check
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: прочитано, итог выше. Скажите Claude."
else print -r -- "Не получилось, ничего не менялось. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
