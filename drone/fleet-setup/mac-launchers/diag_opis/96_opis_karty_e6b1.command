#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): опись карты Pi для золотого образа - что лежит в домашней папке, какие службы, резервы и профили сети есть, сколько места занято. Дрон на столе, не взведён, не в полёте (опись нагружает карту). Скрипт печатает ИМЕНА файлов и папок, имена сетей Wi-Fi, размеры, число строк, версию и hostname; содержимое файлов (ключи, пароли) не печатает. В окне - только числа и самые большие папки; все имена - в файле описи (он личный, наружу не отдавать). Без sudo: куда нет доступа, там сказано не прочитано. Ничего не меняет, пароль не нужен. До 7 минут."
# 96_opis_karty_e6b1.command (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг diag_opis; по образцу 95; правка по проверке review_pg1f_step_20261204). Только на Маке. Разрешение не нужно. Главный чат может запускать сам (только чтение), с пределом времени не меньше 8 минут: BB_NO_PAUSE=1 /bin/zsh 96_opis_karty_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_opis.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf SHA256SUMS.txt pi/opis.sh; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_opis.py
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: опись прочитана, итог выше (что не прочитано - там названо). Скажите Claude."
else print -r -- "Не получилось, ничего не менялось. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
