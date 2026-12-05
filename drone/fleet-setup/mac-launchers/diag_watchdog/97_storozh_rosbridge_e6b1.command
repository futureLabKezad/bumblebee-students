#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): сторож rosbridge - тот ли файл ros_watchdog.py и его служба стоят на дроне, что в репозитории проекта, работает ли служба и сколько подключений видно в журнале rosbridge. Несколько секунд. Ничего не меняет ни на Pi, ни на полётнике, пароль не нужен."
# 97_storozh_rosbridge_e6b1.command (Claude, 05.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг diag_watchdog; по образцу 95). Только на Маке, на ПК такого нет. Разрешение не нужно. Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 97_storozh_rosbridge_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_wd_read.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf SHA256SUMS.txt pi/wd_read.sh; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_wd_read.py
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: прочитано, итог выше. Скажите Claude."
else print -r -- "Не получилось, ничего не менялось. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
