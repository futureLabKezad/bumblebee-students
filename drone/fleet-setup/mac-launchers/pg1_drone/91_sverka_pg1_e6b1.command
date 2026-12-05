#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): сверка шага «сторож»: drone.py (61e9bd87 floor_hold или dab1b608 сторож pg1e), 5 мест floor_hold, оверлей, пакет bumblebee, службы, стек, резервы. На дроне ничего не меняет, файлов на нём не создаёт, пароль не нужен."
# 91_sverka_pg1_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 91_sverka_pg1_e6b1.cmd общего пакета drone_pkg_e6b1_vse_20261130). Разрешение не нужно. Главный чат может запускать сам (только чтение): BB_NO_PAUSE=1 /bin/zsh 91_sverka_pg1_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_pg1.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/pg1_check.sh pi/pg1_install.sh pi/pg1_rollback.sh pi/pg1_node.sh files/drone.py; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_pg1.py check
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: сверка прочитана, итог выше. Скажите Claude."
else print -r -- "Не получилось, на дроне ничего не менялось. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
