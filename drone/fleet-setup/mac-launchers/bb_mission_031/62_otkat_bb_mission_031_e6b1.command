#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1. ЧТО: откат установки 61 - останавливает и выключает службы bb-mission.service и bb-mission-student.socket, ПЕРЕНОСИТ (не удаляет) /opt/bb_mission и три файла служб в /var/backups/bb_mission_rollback_<метка> на дроне. Данные (карты, журналы заданий, записи полётов) остаются в /var/lib/bb_mission. Работает и после установки, оборванной на середине. ЗАЧЕМ: вернуть дрон в состояние до установки сервера заданий (или перед установкой другой версии). Файлы стека, PX4, Wi-Fi не трогает. КАК ВЕРНУТЬ СЕРВЕР: снова 61 этой папки (0.3.1) или старый 61 папки bb_mission (0.3.0; ему нужно новое разрешение чата 1). Если нельзя прочитать, что дрон НЕ взведён (для этого должен работать стек), - откажет. Нужен пароль sudo - вводите только вы."
# 62_otkat_bb_mission_031_e6b1.command (Claude, чат GCS на Маке, 01.12.2026; = 62_otkat_bb_mission.cmd). Нужно закрепление gates/BB_MISSION_PACKAGE.txt (пишет чат 1); разрешение на установку не нужно. Запускает ТОЛЬКО владелец двойным щелчком.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
for f in run_bb_mission.py SHA256SUMS_ПУСКАЧИ.txt ../lib/bb_mac.py ../lib/check_target.py ../target.conf ../../drone_pkg_bb_mission_031_e6b1_20261215/SHA256SUMS.txt ../../drone_pkg_bb_mission_031_e6b1_20261215/payload/MANIFEST ../../drone_pkg_bb_mission_031_e6b1_20261215/pi/bbm_check.sh ../../drone_pkg_bb_mission_031_e6b1_20261215/pi/bbm_rollback.sh; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -f gates/BB_MISSION_PACKAGE.txt ]] || die "нет gates/BB_MISSION_PACKAGE.txt: пакет и пускач не закреплены чатом 1 после проверки. Ничего не сделано."
print -r -- "Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Моторы в этом шаге не нужны."
A1=""
read -r "A1?1 из 2. Третий дрон стоит на столе или на полу, НЕ взведён, винты СНЯТЫ, программа из приложения не запущена. Наберите STOIT и Enter: "
[[ "${A1:u}" == "STOIT" ]] || die "остановлено, ничего не сделано."
A2=""
read -r "A2?2 из 2. Снять сервер заданий с bumblebee-e6b1 (до двух минут, спросит пароль sudo). Наберите OTKAT и Enter: "
[[ "${A2:u}" == "OTKAT" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I run_bb_mission.py rollback --safety STOIT-OTKAT
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: сервер заданий снят. Скажите Claude."
elif [[ $RC == 3 ]]; then print -r -- "Ничего не сделано: сервера заданий на дроне нет. Скажите Claude."
elif [[ $RC == 4 ]]; then print -r -- "Отказ до изменений - строки выше. Скажите Claude."
else print -r -- "СТОП: код $RC, итог неизвестен - строки выше. Скажите Claude."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
