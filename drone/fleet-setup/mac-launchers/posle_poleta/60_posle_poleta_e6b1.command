#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (адрес из target.conf): после полёта забирает с дрона журналы для разбора (состояние, журналы служб этой и прошлой загрузки, bumblebee.log, журналы ROS, записи ROS и журналы сервера заданий /var/lib/bb_mission, если есть) в новую папку flight_ДАТА_ВРЕМЯ рядом с этим файлом и считает SHA256. На дроне ничего не меняет и не удаляет. Пароль не нужен."
# 60_posle_poleta_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 60_posle_poleta_e6b1.cmd drone3_after_flight_e6b1_20261124 v2). Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 60_posle_poleta_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_after_flight.py run_after_flight_e6b1_ПК.ps1.txt SHA256SUMS_ПК.txt ../lib/bb_mac.py ../lib/check_target.py ../target.conf; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_after_flight.py
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: журналы собраны, итог выше. Скажите Claude."
else print -r -- "Не получилось, на дроне ничего не менялось. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
