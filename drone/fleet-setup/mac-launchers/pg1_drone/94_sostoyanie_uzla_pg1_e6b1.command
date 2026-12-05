#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): состояние ПОСЛЕ установки сторожа и запуска службы: узел floor_frame, его статус, TF, камера, sha файлов (drone.py должен быть pg1e dab1b608), пакет bumblebee. Дрон не взведён. На дроне ничего не меняет, пароль не нужен."
# 94_sostoyanie_uzla_pg1_e6b1.command (Claude, 30.11.2026, пускачи Мака mac_puskachi_e6b1_20261130; = 94_sostoyanie_uzla_pg1_e6b1.cmd). Разрешение не нужно. Главный чат может запускать сам: BB_NO_PAUSE=1 /bin/zsh 94_sostoyanie_uzla_pg1_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_pg1.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf pi/pg1_check.sh pi/pg1_install.sh pi/pg1_rollback.sh pi/pg1_node.sh files/drone.py; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_pg1.py node
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: узел floor_frame в порядке, все условия выполнены. Скажите Claude."
elif [[ $RC == 5 ]]; then print -r -- "Прочитано, но не все условия выполнены, список выше. Скажите Claude."
else print -r -- "Не прочитано, на дроне ничего не менялось. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
