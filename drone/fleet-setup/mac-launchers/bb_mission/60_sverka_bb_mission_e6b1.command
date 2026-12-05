#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): стоит ли на дроне сервер заданий bb_mission 0.3.0 (приложение GCS, раздел Flight, порт 8766) и равен ли он пакету drone_pkg_bb_mission_030_e6b1_mac_20261204 по sha256 каждого файла; его службы, порт, последние строки журнала, проверка песочницы; что за детектор и drone.py стоят. Файлы и службы дрона не меняет: без sudo, один запрос состояния к самому серверу. Что остаётся на дроне: чтение «взведён» идёт командой ros2 topic echo - она запускает вспомогательный процесс ros2 (daemon), если его нет, и пишет файл журнала в ~/.ros/log. Моторы не нужны."
# 60_sverka_bb_mission_e6b1.command (Claude, чат GCS на Маке, 01.12.2026; = 60_sverka_bb_mission.cmd пакета bb_mission 0.3.0). Нужно закрепление gates/BB_MISSION_PACKAGE.txt (пишет чат 1). Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 60_sverka_bb_mission_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_bb_mission.py SHA256SUMS_ПУСКАЧИ.txt ../lib/bb_mac.py ../lib/check_target.py ../target.conf ../../drone_pkg_bb_mission_030_e6b1_mac_20261204/SHA256SUMS.txt ../../drone_pkg_bb_mission_030_e6b1_mac_20261204/payload/MANIFEST ../../drone_pkg_bb_mission_030_e6b1_mac_20261204/pi/bbm_check.sh; do [[ -f $f ]] || die "нет файла $f рядом."; done
[[ -f gates/BB_MISSION_PACKAGE.txt ]] || die "нет gates/BB_MISSION_PACKAGE.txt: пакет и пускач не закреплены чатом 1 после проверки. Ничего не сделано."
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_bb_mission.py check
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: прочитано, итог выше. Файлы и службы дрона не менялись. Скажите Claude."
else print -r -- "Не получилось, ничего не менялось - строки выше. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
