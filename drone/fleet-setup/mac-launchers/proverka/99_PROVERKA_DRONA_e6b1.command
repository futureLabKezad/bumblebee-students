#!/bin/zsh
echo "ТОЛЬКО ЧТЕНИЕ, третий дрон bumblebee-e6b1 (имя и адрес из строки TARGET в target.conf): ПРОВЕРКА ДРОНА одной кнопкой - подряд запускает проверки 83, 91f, 94, 94f, 94g, 94h или 94i (по тому, какой сторож стоит: pg1e, pg1f, pg1g, pg1h или pg1i), 90, 95, 60 (сервер заданий: сначала сверка с пакетом 0.3.0, если на дроне стоит другое - с 0.3.1; все только чтение) и пишет один итог. В итоге три вида ответа: «в норме» (шаг оценён), «прочитано» (цифры без оценки) и «не так». Около 5 минут. Ничего не меняет ни на Pi, ни на полётнике, пароль не нужен. Служба bumblebee должна работать."
# 99_PROVERKA_DRONA_e6b1.command (Claude, 04.12.2026, пускачи Мака mac_puskachi_e6b1_20261130, шаг proverka; правка по проверке review_pg1f_step_20261204). Только на Маке. Разрешение не нужно. Главный чат может запускать сам (только чтение), с пределом времени не меньше 10 минут: BB_NO_PAUSE=1 /bin/zsh 99_PROVERKA_DRONA_e6b1.command < /dev/null
cd "${0:A:h}" || exit 4
export LC_ALL=en_US.UTF-8
die() { print; print -r -- "СТОП: $1"; [[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "; exit 4 }
[[ "$(/usr/sbin/scutil --get LocalHostName 2>/dev/null)" == "MacBook-Air" ]] || die "это не тот компьютер, нужен Мак MacBook-Air. Ничего не сделано."
[[ "$(/usr/sbin/ioreg -rd1 -c IOPlatformExpertDevice 2>/dev/null | /usr/bin/sed -nE 's/.*"IOPlatformUUID" = "([0-9A-F-]{36})".*/\1/p')" == "00000000-0000-0000-0000-000000000000" ]] || die "это не тот Мак (UUID не тот). Ничего не сделано."
for f in run_proverka.py ../lib/bb_mac.py ../lib/check_target.py ../target.conf ../pg1f_drone/run_pg1f.py ../pg1g_drone/run_pg1g.py ../pg1h_drone/run_pg1h.py ../pg1i_drone/run_pg1i.py ../led_drone/run_led.py; do [[ -f $f ]] || die "нет файла $f рядом."; done
/usr/bin/python3 -I ../lib/check_target.py || die "цель в target.conf не задана или не годится, причина выше. Ничего не сделано."
/usr/bin/python3 -I run_proverka.py
RC=$?
print
if [[ $RC == 0 ]]; then print -r -- "Готово: всё в норме (какие шаги оценены, а какие только прочитаны - в строке ИТОГ выше)."
else print -r -- "Не всё в норме (или не прочитано), итог выше. На дроне ничего не менялось. Скажите Claude. Код $RC."
fi
[[ -n $BB_NO_PAUSE ]] || read -r "?Нажмите Enter, чтобы закрыть окно. "
exit $RC
