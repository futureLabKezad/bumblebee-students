#!/bin/bash
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) echo "STOP: hostname is $(hostname), this is not the third drone" >&2; exit 1;; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || { echo "STOP: hostname is $(hostname), expected __BB_TARGET_HOST__" >&2; exit 1; }
# wd_read.sh (Claude, 05.12.2026, пускачи Мака, шаг diag_watchdog) - ТОЛЬКО ЧТЕНИЕ. Зачем: чат GCS доказал по журналу и коду репозитория, что
# подключения к rosbridge раз в 10 с делает служба дрона bumblebee-ros-watchdog (ros_watchdog.py), но не сверил, ТОТ ЛИ файл стоит на e6b1.
# Читает: состояние службы, суммы файла службы и ros_watchdog.py, строки настроек CHECK_S/FAIL_S, переменные BB_WD_* в службе, счёт строк
# rosbridge в /tmp/bumblebee.log за последние 3000 строк. Ничего не пишет, служб не трогает, sudo не нужен.
set -u
# stdin не закрываем целиком: скрипт приходит через stdin (bash -s) и обрезался бы; stdin закрыт у каждой команды отдельно
U=/etc/systemd/system/bumblebee-ros-watchdog.service
F=/home/lb/ros2_ws/src/bumblebee/scripts/ros_watchdog.py
echo "WD_HOST $(hostname)"
echo "WD_UPTIME_S $(cut -d' ' -f1 /proc/uptime)"
echo "WD_SVC active=$(systemctl is-active bumblebee-ros-watchdog < /dev/null 2>/dev/null) enabled=$(systemctl is-enabled bumblebee-ros-watchdog < /dev/null 2>/dev/null)"
for p in "$U" "$F"; do
  if [ -L "$p" ]; then echo "WD_FILE $p SYMLINK"
  elif [ -f "$p" ]; then echo "WD_FILE $p $(sha256sum "$p" | cut -c1-64) $(stat -c '%a %U:%G' "$p")"
  else echo "WD_FILE $p MISSING"; fi
done
echo "WD_EXEC $(systemctl show -p ExecStart --value bumblebee-ros-watchdog < /dev/null 2>/dev/null | head -c 300 | tr '\n' ' ')"
echo "WD_ENV $(systemctl show -p Environment --value bumblebee-ros-watchdog < /dev/null 2>/dev/null | head -c 300 | tr '\n' ' ')"
echo "WD_DROPIN $(systemctl show -p DropInPaths --value bumblebee-ros-watchdog < /dev/null 2>/dev/null | head -c 300)"
grep -n -E '^(CHECK_S|FAIL_S|BACKOFF_S) *=' "$F" 2>/dev/null | head -5 | cut -c1-160 | sed 's/^/WD_CONST /'
L=/tmp/bumblebee.log
if [ -r "$L" ]; then
  T=$(tail -n 3000 "$L" 2>/dev/null)
  echo "WD_LOG lines=$(printf '%s\n' "$T" | wc -l) connected=$(printf '%s\n' "$T" | grep -a -c 'Client connected') one_client=$(printf '%s\n' "$T" | grep -a -c '1 clients total') two_clients=$(printf '%s\n' "$T" | grep -a -c '2 clients total') disconnected=$(printf '%s\n' "$T" | grep -a -c 'Client disconnected') traceback=$(printf '%s\n' "$T" | grep -a -c 'Traceback')"
  printf '%s\n' "$T" | grep -a -E 'Client (connected|disconnected)' | tail -n 6 | cut -c1-200 | LC_ALL=C tr -c '[:print:]\n' '?' | sed 's/^/WD_LOG_LINE /'
else echo "WD_LOG none"; fi
echo "WD_END"
