#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): замер для «записей полётов». Смотрит: свободное место на карте Pi, размер папок заданий сервера, что MAVROS умеет для чтения журналов PX4, три значения настроек записи журнала PX4 (читает, не пишет). Если дрон НЕ взведён: список журналов на карте полётника и скорость чтения одного СТАРОГО журнала (читает не больше 256 КБ). Файлы и службы дрона не меняет: без sudo, параметры PX4 не пишет, моторы не трогает. Что остаётся на дроне: файл журнала ROS короткого узла замера в ~/.ros/log. Дрон стоит, НЕ взведён."
# 80_zamer_poletov_e6b1.command (Claude, чат GCS на Маке, 01.12.2026; = 80_zamer_poletov.cmd набора flights_measure_e6b1_20261130). Разрешение не нужно. Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 80_zamer_poletov_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_flights_measure.py zamer/pi/flights_measure.sh zamer/SHA256SUMS_ПК.txt ../lib/bb_mac.py ../lib/check_target.py ../target.conf; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_flights_measure.py
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово. Скажите Claude - он прочитает журнал сам."
else print -r -- "СТОП: код $RC - строки выше. На дроне ничего не менялось. Скажите Claude."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
