#!/bin/bash
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) echo "STOP: hostname is $(hostname), this is not the third drone" >&2; exit 1;; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || { echo "STOP: hostname is $(hostname), expected __BB_TARGET_HOST__" >&2; exit 1; }
# floor_rate.sh (Claude, 04.12.2026, пускачи Мака, шаг diag_floor) - ТОЛЬКО ЧТЕНИЕ. Зачем: floor_frame на e6b1 04.12 пишет rate_hz 5,6-7,2
# вместо 8-12. Снимок загрузки Pi (loadavg, температура, частота процессора, top по CPU) до и после замера и замер частот за 20 с
# (#@@PY@@ = pi/floor_rate_probe.py): DISTANCE_SENSOR на входе Pi, /floor_frame/status, /mavros/state.
# Ничего не публикует, служб не вызывает, параметров не пишет, файлов на Pi не создаёт (исключение, как у других «только чтение»:
# ros2 может запустить свой daemon и писать журнал в ~/.ros/log). Служба bumblebee должна работать.
set -u
snap() {
  echo "FR_LOAD$1 $(cat /proc/loadavg 2>/dev/null)"
  echo "FR_TEMP$1 $(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null)"
  echo "FR_FREQ$1 $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq 2>/dev/null) gov=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null)"
  echo "FR_THROTTLED$1 $(vcgencmd get_throttled < /dev/null 2>/dev/null || echo n/a)"
  timeout 20 top -b -n 2 -d 3 -w 200 < /dev/null 2>/dev/null | awk '/^top -/{k++} k==2' | head -27 | cut -c1-200 | sed "s/^/FR_TOP$1| /"
  ps -eo pid,ppid,etimes,pcpu,args --sort=-pcpu < /dev/null 2>/dev/null | head -14 | cut -c1-220 | sed "s/^/FR_PS$1| /"
}
echo "FR_HOST $(hostname)"
echo "FR_SVC bumblebee $(systemctl is-active bumblebee < /dev/null 2>/dev/null)"
echo "FR_UPTIME_S $(cut -d' ' -f1 /proc/uptime < /dev/null)"
echo "FR_NPROC $(nproc < /dev/null)"
snap A
set +u   # setup.bash ROS не терпит set -u
. /etc/profile.d/bumblebee-ros.sh < /dev/null 2>/dev/null
. /opt/ros/jazzy/setup.bash < /dev/null 2>/dev/null
while IFS= read -r line; do . "${line#source }" < /dev/null 2>/dev/null; done < <(grep -E '^source /home/lb/[A-Za-z0-9_./-]+/(local_)?setup\.bash$' "$HOME/start_bumblebee.sh" 2>/dev/null)
set -u
timeout 60 python3 -B -P - 20 <<'FRPY'
#@@PY@@
FRPY
echo "FR_PROBE_EXIT $?"
snap B
echo "FR_END"
