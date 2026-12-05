#!/bin/zsh
echo "МЕНЯЕТ ДРОН: третий дрон bumblebee-e6b1 (192.0.2.21). ЧТО: останавливает службу bumblebee (стек дрона: MAVROS, камера, детектор). ЗАЧЕМ: перед установкой сторожа (92) или откатом (93). КАК ВЕРНУТЬ: 02. Моторы не трогает. Пароль sudo вводите только вы."
# 01_STOP_sluzhba_bumblebee_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = drone_service_e6b1_20261127/01_*.cmd). Запускает ТОЛЬКО владелец двойным щелчком.
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in lib/bb_mac.py lib/bb_tools.py lib/check_target.py target.conf; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
[[ -t 0 && -t 1 ]] || die "этот пускач МЕНЯЕТ ДРОН: только двойным щелчком владельца в окне Терминала. Ничего не сделано."
A1=""
read -r "A1?1 из 1. Остановить службу bumblebee на третьем дроне (пароль sudo попросит дрон). Наберите STOP и Enter: "
[[ "${A1:u}" == "STOP" ]] || die "остановлено, ничего не сделано."
/usr/bin/python3 -I lib/bb_tools.py service stop
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: служба bumblebee остановлена. Скажите Claude."
else print -r -- "Не получилось, причина выше. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
