#!/bin/bash
# ТОЛЬКО ЧТЕНИЕ (Claude, 17.12.2026 по шагу pg1h от 15.12, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1i_drone; собран из шага pg1h_drone (а тот из pg1g_drone, pg1f_drone и pg1_drone/pi/pg1_check.sh) сборщиком make_pg1i_step.py: + 2 файла служб, + резервы pg1i_guard_*).
# Сверка третьего дрона bumblebee-e6b1 перед pg1i: drone.py (pg1g или pg1i), 5 мест floor_hold, файлы служб notify_manager.py и wifi_manager.py (С1 проверки pg1i), детектор и камера (для справки), службы, стек, оверлей, пакет bumblebee, резервы floor_hold_*, pg1_guard_* и pg1i_guard_*, bb_mission.
# На Pi ничего не пишет: hostname, sha256sum, stat, systemctl is-active, чтение /proc, ls, grep. Исключение, как у других пускачей «только чтение»: `ros2 pkg prefix` может
# запустить вспомогательный процесс ros2 (daemon) и записать журнал в ~/.ros/log.
# stdout: PF_HOST, PF_FILE, PF_SVC, PF_STACK, PF_OVERLAY, PF_PKGPREFIX, PF_BBM, PF_BACKUP, последняя: BB_PG1_CHECK_DONE | BB_PG1_STOP <почему>.
# BB_PG1_CHECK_MARK
main() {
set -u
exec < /dev/null
stop() { echo "BB_PG1_STOP $*"; exit 1; }
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) stop "hostname $(hostname) - это не третий дрон. Ничего не прочитано.";; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || stop "hostname $(hostname), нужен __BB_TARGET_HOST__. Ничего не прочитано."
echo "PF_HOST $(hostname)"
H="$HOME"
PROC="${BB_TEST_PROC:-/proc}"   # BB_TEST_PROC и BB_TEST_ROS_SETUP - только для тестов в WSL; по ssh не задаются
while read -r key rel; do
  [ -n "$key" ] || continue
  f="$H/$rel"
  if [ -L "$f" ]; then echo "PF_FILE $key $rel SYMLINK"
  elif [ -f "$f" ]; then echo "PF_FILE $key $rel $(sha256sum "$f" | cut -c1-64) $(stat -c %a "$f")"
  else echo "PF_FILE $key $rel MISSING"; fi
done <<'EOF'
dr ros2_ws/src/bumblebee/examples/drone.py
ls ros2_ws/src/bumblebee/launch/bumblebee.launch.py
li bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py
fs ros2_ws/src/bumblebee/src/python/floor_frame.py
fi bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py
cm ros2_ws/src/bumblebee/CMakeLists.txt
nm ros2_ws/src/bumblebee/scripts/notify_manager.py
wm ros2_ws/src/bumblebee/scripts/wifi_manager.py
ad bench_ws/r2j/install/bumblebee/lib/bumblebee/aruco_detect.py
cf bench_ws/r2j/install/bumblebee/lib/bumblebee/camera_fix.py
EOF
for s in bumblebee wifi-manager notify-manager led-default; do echo "PF_SVC $s $(systemctl is-active "$s" 2>/dev/null || true)"; done
run=""; for c in "$PROC"/[0-9]*/cmdline; do [ -r "$c" ] || continue; l=$(tr '\0' ' ' < "$c" 2>/dev/null); case "$l" in *mavros_node*|*aruco_detect*|*vpe_fix*|*floor_frame*) run="$run $(basename "$(dirname "$c")")";; esac; done
echo "PF_STACK ${run:- none}"
if [ -f "$H/start_bumblebee.sh" ]; then
  grep -nE '^source ' "$H/start_bumblebee.sh" 2>/dev/null | sed 's/^/PF_OVERLAY /'
else echo "PF_OVERLAY нет ~/start_bumblebee.sh"; fi
if { [ -z "${BB_TEST_PROC:-}" ] || [ -n "${BB_TEST_ROS_SETUP:-}" ]; } && [ -f "$H/start_bumblebee.sh" ]; then
  pp=$( (
    set +u   # setup.bash ROS не терпит set -u
    . "${BB_TEST_ROS_SETUP:-/opt/ros/jazzy/setup.bash}"
    while IFS= read -r line; do . "${line#source }"; done < <(grep -E '^source /home/lb/[A-Za-z0-9_./-]+/(local_)?setup\.bash$' "$H/start_bumblebee.sh" 2>/dev/null)
    timeout 25 ros2 pkg prefix bumblebee
  ) < /dev/null 2>/dev/null | tail -1)
  echo "PF_PKGPREFIX ${pp:-нет ответа}"
else echo "PF_PKGPREFIX не читался (тест на ПК)"; fi
echo "PF_BBM opt=$([ -e /opt/bb_mission ] && echo yes || echo no) service=$(systemctl is-active bb-mission 2>/dev/null || true)"
for d in "$H"/bb_backup/floor_hold_* "$H"/bb_backup/pg1_guard_* "$H"/bb_backup/pg1i_guard_*; do [ -e "$d" ] && echo "PF_BACKUP $(basename "$d")"; done
echo "BB_PG1_CHECK_DONE"
}
main "$@"
