#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): сверка шага «светодиоды led_idle»: notify_manager.py (38f2799d как в проекте или fcdbff2e led_idle), drone.py (должен быть pg1g), 5 мест floor_hold, wifi_manager.py, оверлей, пакет bumblebee, службы, стек, резервы. На дроне ничего не меняет, файлов на нём не создаёт, пароль не нужен."
# 91l_sverka_led_e6b1.command (Claude, 05.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг led_drone; собран из окна сверки шага pg1g сборщиком make_led_step.py). Только на Маке. Разрешение не нужно. Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 91l_sverka_led_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_led.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/led_check.sh pi/led_install.sh pi/led_rollback.sh files/notify_manager.py SHA256SUMS.txt; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_led.py check
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: сверка прочитана, итог выше. Скажите Claude."
else print -r -- "Не получилось, на дроне ничего не менялось. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
