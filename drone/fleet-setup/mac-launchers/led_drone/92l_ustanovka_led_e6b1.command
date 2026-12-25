#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): ставит службу светодиодов led_idle - ОДНА замена ~/ros2_ws/src/bumblebee/scripts/notify_manager.py 38f2799d (как в проекте) на fcdbff2e, чтобы в покое служба не переписывала 20 раз в секунду 4 ленты, которые не меняются (меньше нагрузка на Pi). drone.py, floor_hold и wifi_manager.py не трогает. Резерв на дроне: ~/bb_backup/led_guard_метка. Откат: 93l. После установки нужна ПОЛНАЯ ПЕРЕЗАГРУЗКА дрона. Дрон на земле, не взведён, винты СНЯТЫ, моторы не нужны."
# 92l_ustanovka_led_e6b1.command (Claude, 05.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг led_drone; собран из окна установки шага pg1g сборщиком make_led_step.py). Нужен gates/LED_E6B1_APPROVED.txt (пишет чат 1 после «да» владельца). Claude сам не запускает.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_led.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/led_check.sh pi/led_install.sh pi/led_rollback.sh files/notify_manager.py SHA256SUMS.txt; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
[[ -f gates/LED_E6B1_APPROVED.txt ]] || die "нет разрешения gates/LED_E6B1_APPROVED.txt: нет «да» владельца на установку led_idle на третий дрон. Ничего не сделано."
print -r -- "Правила: Claude к дрону не подключается, пароль и sudo вводите только вы. Дрон на земле и не взведён, моторы в этом шаге не нужны, винты должны быть сняты."
print -r -- "ПЕРЕД ЗАПУСКОМ посмотрите в QGC или в GCS: дрон показан DISARMED (не взведён). Только смотреть, ничего не нажимать. Если не DISARMED - закройте это окно и ничего не нажимайте."
A1=""
read -r "A1?1 из 2. Службу bumblebee на третьем дроне вы остановили сами (пускач 01 в корне папки, пароль sudo вводите вы). Наберите SERVICE и Enter: "
[[ "${A1:u}" == "SERVICE" ]] || die "остановлено, ничего не сделано."
A2=""
read -r "A2?2 из 2. Ставить службу светодиодов led_idle на третий дрон (около 20 секунд). Наберите LED и Enter: "
[[ "${A2:u}" == "LED" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I run_led.py install --safety SERVICE-LED
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: led_idle стоит. ВАЖНО: исправление заработает только после ПОЛНОЙ ПЕРЕЗАГРУЗКИ дрона (служба держит прежний файл в памяти). Перезагрузите дрон целиком, он не взведён и винты сняты; потом проверки главного чата (99, 95). Скажите Claude."
elif [[ $RC == 3 ]]; then print -r -- "Ничего не сделано: led_idle уже стоит. Скажите Claude."
elif [[ $RC == 4 ]]; then print -r -- "Отказ до изменений, файлы на дроне не менялись. Скажите Claude."
else print -r -- "СТОП: изменения начаты и не закончены или итог неизвестен. Службу не запускать. Откат: 93l. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
