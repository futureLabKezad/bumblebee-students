#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): откат pg1i (если с pg1i что-то не так) - возвращает drone.py pg1g 6972e3c1 из резерва ~/bb_backup/pg1i_guard_метка, drone.py pg1i копирует в ~/bb_backup/pg1i_guard_rollback_метка (ничего не удаляет). Сторож «пилот» и floor_hold остаются. Вернуть pg1i снова: 92i. После отката нужна ПОЛНАЯ ПЕРЕЗАГРУЗКА дрона. Дрон на земле, не взведён, винты СНЯТЫ."
# 93i_otkat_pg1i_e6b1.command (Claude, 17.12.2026 по шагу pg1h от 15.12, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1i_drone; собран из шага pg1h_drone (а тот из pg1g_drone, pg1f_drone и pg1_drone/93) сборщиком make_pg1i_step.py). Разрешение не нужно (откат). Службу bumblebee останавливает владелец (пускач 01). Claude сам не запускает.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_pg1i.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/pg1i_check.sh pi/pg1i_install.sh pi/pg1i_rollback.sh pi/pg1i_node.sh files/drone.py SHA256SUMS.txt; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
print -r -- "Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Дрон на земле и не взведён, моторы в этом шаге не нужны, винты должны быть сняты."
print -r -- "ПЕРЕД ЗАПУСКОМ посмотрите в QGC или в GCS: дрон показан DISARMED (не взведён). Только смотреть, ничего не нажимать. Если не DISARMED - закройте это окно и ничего не нажимайте."
A1=""
read -r "A1?1 из 2. Службу bumblebee на третьем дроне вы остановили сами (пускач 01 в корне папки, пароль sudo вводите вы). Наберите SERVICE и Enter: "
[[ "${A1:u}" == "SERVICE" ]] || die "остановлено, ничего не сделано."
A2=""
read -r "A2?2 из 2. Откатить pg1i (вернуть drone.py pg1g) на третьем дроне (около 20 секунд). Наберите OTKAT и Enter: "
[[ "${A2:u}" == "OTKAT" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I run_pg1i.py rollback --safety SERVICE-OTKAT
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: drone.py pg1g возвращён. ВАЖНО: откат заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона (службы держат прежний drone.py в памяти). Перезагрузите дрон целиком, потом 91i. Скажите Claude."
elif [[ $RC == 3 ]]; then print -r -- "Ничего не сделано: drone.py уже pg1g 6972e3c1. Скажите Claude."
elif [[ $RC == 4 ]]; then print -r -- "Отказ до изменений, файлы на дроне не менялись. Скажите Claude."
else print -r -- "СТОП: возврат начат и не закончен или итог неизвестен. Службу не запускать. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
