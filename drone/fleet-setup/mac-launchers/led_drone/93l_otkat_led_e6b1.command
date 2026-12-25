#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): откат светодиодов led_idle (если с ними что-то не так) - возвращает notify_manager.py проекта 38f2799d из резерва ~/bb_backup/led_guard_метка, led_idle копирует в ~/bb_backup/led_guard_rollback_метка (ничего не удаляет). drone.py и floor_hold не трогает. Вернуть led_idle снова: 92l. После отката нужна ПОЛНАЯ ПЕРЕЗАГРУЗКА дрона. Дрон на земле, не взведён, винты СНЯТЫ."
# 93l_otkat_led_e6b1.command (Claude, 05.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг led_drone; собран из окна отката шага pg1g сборщиком make_led_step.py). Разрешение не нужно (откат). Службу bumblebee останавливает владелец (пускач 01). Claude сам не запускает.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_led.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/led_check.sh pi/led_install.sh pi/led_rollback.sh files/notify_manager.py SHA256SUMS.txt; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
print -r -- "Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Дрон на земле и не взведён, моторы в этом шаге не нужны, винты должны быть сняты."
print -r -- "ПЕРЕД ЗАПУСКОМ посмотрите в QGC или в GCS: дрон показан DISARMED (не взведён). Только смотреть, ничего не нажимать. Если не DISARMED - закройте это окно и ничего не нажимайте."
A1=""
read -r "A1?1 из 2. Службу bumblebee на третьем дроне вы остановили сами (пускач 01 в корне папки, пароль sudo вводите вы). Наберите SERVICE и Enter: "
[[ "${A1:u}" == "SERVICE" ]] || die "остановлено, ничего не сделано."
A2=""
read -r "A2?2 из 2. Откатить светодиоды (вернуть notify_manager.py проекта) на третьем дроне (около 20 секунд). Наберите OTKAT и Enter: "
[[ "${A2:u}" == "OTKAT" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I run_led.py rollback --safety SERVICE-OTKAT
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: notify_manager.py проекта возвращён. ВАЖНО: откат заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона (служба держит прежний файл в памяти). Перезагрузите дрон целиком, потом 91l. Скажите Claude."
elif [[ $RC == 3 ]]; then print -r -- "Ничего не сделано: notify_manager.py уже как в проекте (38f2799d). Скажите Claude."
elif [[ $RC == 4 ]]; then print -r -- "Отказ до изменений, файлы на дроне не менялись. Скажите Claude."
else print -r -- "СТОП: возврат начат и не закончен или итог неизвестен. Службу не запускать. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
