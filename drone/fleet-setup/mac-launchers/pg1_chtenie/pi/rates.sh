#!/bin/bash
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) echo "STOP: hostname is $(hostname), this is not the third drone" >&2; exit 1;; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || { echo "STOP: hostname is $(hostname), expected __BB_TARGET_HOST__" >&2; exit 1; }
# rates.sh (Claude, 30.11.2026, пакет drone_pkg_pilot_guard_e6b1_20261130) - ТОЛЬКО ЧТЕНИЕ. Частоты на Pi третьего дрона за 12 с: /mavros/state,
# /mavros/rc/in (если есть), RC_CHANNELS (65) и HEARTBEAT (0) автопилота в /uas1/mavlink_source; список топиков rc. Для сторожа «пилот» pg1.
# Ничего не публикует, служб не вызывает, параметров не пишет, файлов на Pi не создаёт (исключение, как у других «только чтение»: ros2 может
# запустить свой daemon и писать журнал в ~/.ros/log). Код подсчёта (#@@PY@@ = pi\rates_probe.py) ПК вставляет сюда. Служба bumblebee должна работать.
set -u
echo "RT_HOST $(hostname)"
echo "RT_SVC bumblebee $(systemctl is-active bumblebee 2>/dev/null)"
set +u   # setup.bash ROS не терпит set -u
. /etc/profile.d/bumblebee-ros.sh < /dev/null 2>/dev/null
. /opt/ros/jazzy/setup.bash < /dev/null 2>/dev/null
while IFS= read -r line; do . "${line#source }" < /dev/null 2>/dev/null; done < <(grep -E '^source /home/lb/[A-Za-z0-9_./-]+/(local_)?setup\.bash$' "$HOME/start_bumblebee.sh" 2>/dev/null)
set -u
echo "RT_TOPICS $(timeout 20 ros2 topic list < /dev/null 2>/dev/null | grep -E '^/mavros/rc/|^/uas1/mavlink_source$|^/mavros/state$' | tr '\n' ' ')"
python3 -B - 25 <<'RTPY'
#@@PY@@
RTPY
echo "RT_EXIT $?"
