#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): откат сторожа - возвращает drone.py floor_hold 61e9bd87 из резерва ~/bb_backup/pg1_guard_метка, drone.py сторожа копирует в ~/bb_backup/pg1_guard_rollback_метка (ничего не удаляет). floor_hold остаётся. Дрон на земле, не взведён, винты СНЯТЫ."
# 93_otkat_pg1_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 93_otkat_pg1_e6b1.cmd). Разрешение не нужно (откат). Службу bumblebee останавливает владелец (пускач 01). Claude сам не запускает.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_pg1.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/pg1_check.sh pi/pg1_install.sh pi/pg1_rollback.sh pi/pg1_node.sh files/drone.py; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
print -r -- "Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Дрон на земле и не взведён, моторы в этом шаге не нужны, винты должны быть сняты."
print -r -- "ПЕРЕД ЗАПУСКОМ посмотрите в QGC или в GCS: дрон показан DISARMED (не взведён). Только смотреть, ничего не нажимать. Если не DISARMED - закройте это окно и ничего не нажимайте."
A1=""
read -r "A1?1 из 2. Службу bumblebee на третьем дроне вы остановили сами (пускач 01 в корне папки, пароль sudo вводите вы). Наберите SERVICE и Enter: "
[[ "${A1:u}" == "SERVICE" ]] || die "остановлено, ничего не сделано."
A2=""
read -r "A2?2 из 2. Откатить сторож (вернуть drone.py floor_hold) на третьем дроне (около 20 секунд). Наберите OTKAT и Enter: "
[[ "${A2:u}" == "OTKAT" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I run_pg1.py rollback --safety SERVICE-OTKAT
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: drone.py floor_hold возвращён. Дальше: запустить службу (02) или перезагрузить дрон, потом 91. Скажите Claude."
elif [[ $RC == 3 ]]; then print -r -- "Ничего не сделано: drone.py уже floor_hold 61e9bd87. Скажите Claude."
elif [[ $RC == 4 ]]; then print -r -- "Отказ до изменений, файлы на дроне не менялись. Скажите Claude."
else print -r -- "СТОП: возврат начат и не закончен или итог неизвестен. Службу не запускать. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
