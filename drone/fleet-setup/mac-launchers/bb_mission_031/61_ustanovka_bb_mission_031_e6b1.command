#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1. ЧТО: ставит сервер заданий bb_mission 0.3.1 (пакет drone_pkg_bb_mission_031_e6b1_20261215) - новая папка /opt/bb_mission, три новых файла служб в /etc/systemd/system (bb-mission.service, bb-mission-student.socket, bb-mission-student@.service), включает и запускает их; сервер слушает порт 8766 и хранит карты, журналы и записи полётов в /var/lib/bb_mission; перед этим кладёт файлы пакета в новую папку ~/bb_stage. ЗАЧЕМ: чтобы приложение GCS (раздел Flight) могло отправить на дрон карту меток и запустить программу полёта, а раздел Flights - забрать записи полётов; сам сервер моторы не взводит. Файлы стека, PX4, Wi-Fi не трогает; ничего не перезаписывает - если что-то из пакета уже стоит, откажет: на 15.12 на e6b1 стоит 0.3.0 - если так, сначала 62_otkat_bb_mission_031_e6b1.command (снимет 0.3.0, данные останутся), потом этот шаг. КАК ВЕРНУТЬ: 62_otkat_bb_mission_031_e6b1.command (службы выключит, файлы перенесёт в /var/backups на дроне); вернуть 0.3.0 - старым bb_mission/61_ustanovka_bb_mission_e6b1.command, но ему нужно НОВОЕ разрешение чата 1 после «да» владельца (разрешение 04.12 к нынешней папке bb_mission не подходит). Нужен пароль sudo - вводите только вы."
# 61_ustanovka_bb_mission_031_e6b1.command (Claude, чат GCS на Маке, 01.12.2026; = 61_ustanovka_bb_mission.cmd). Нужны gates/BB_MISSION_PACKAGE.txt и gates/BB_MISSION_APPROVED.txt (пишет чат 1 после «да» владельца). Запускает ТОЛЬКО владелец двойным щелчком.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
for f in run_bb_mission.py SHA256SUMS_ПУСКАЧИ.txt ../lib/bb_mac.py ../lib/check_target.py ../target.conf ../../drone_pkg_bb_mission_031_e6b1_20261215/SHA256SUMS.txt ../../drone_pkg_bb_mission_031_e6b1_20261215/payload/MANIFEST ../../drone_pkg_bb_mission_031_e6b1_20261215/pi/bbm_check.sh ../../drone_pkg_bb_mission_031_e6b1_20261215/pi/bbm_stage.sh ../../drone_pkg_bb_mission_031_e6b1_20261215/payload/bbm_install.sh ../../drone_pkg_bb_mission_031_e6b1_20261215/payload/bbm_root_install.sh; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -f gates/BB_MISSION_PACKAGE.txt ]] || die "нет gates/BB_MISSION_PACKAGE.txt: пакет и пускач не закреплены чатом 1 после проверки. Ничего не сделано."
[[ -f gates/BB_MISSION_APPROVED.txt ]] || die "нет разрешения gates/BB_MISSION_APPROVED.txt: нет «да» владельца на установку сервера заданий. Ничего не сделано."
print -r -- "Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Моторы в этом шаге не нужны."
A1=""
read -r "A1?1 из 2. Третий дрон стоит на столе или на полу, НЕ взведён, винты СНЯТЫ. Наберите STOIT и Enter: "
[[ "${A1:u}" == "STOIT" ]] || die "остановлено, ничего не сделано."
A2=""
read -r "A2?2 из 2. Ставить сервер заданий на bumblebee-e6b1 (около двух минут, спросит пароль sudo). Наберите MISSION и Enter: "
[[ "${A2:u}" == "MISSION" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I run_bb_mission.py install --safety STOIT-MISSION
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: сервер заданий стоит. Скажите Claude."
elif [[ $RC == 3 ]]; then print -r -- "Ничего не сделано: этот пакет уже стоит. Скажите Claude."
elif [[ $RC == 4 ]]; then print -r -- "Отказ до изменений: службы и /opt на дроне не менялись - строки выше. Скажите Claude."
elif [[ $RC == 5 ]]; then print -r -- "Установка не удалась и всё возвращено как было. Скажите Claude."
elif [[ $RC == 7 ]]; then print -r -- "Сервер стоит, но песочница не прошла проверку: взлёта из приложения не будет. Скажите Claude."
else print -r -- "СТОП: код $RC, итог неизвестен - строки выше. Ничего не запускать, скажите Claude. Вернуть всё: 62_otkat_bb_mission_031_e6b1.command."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
