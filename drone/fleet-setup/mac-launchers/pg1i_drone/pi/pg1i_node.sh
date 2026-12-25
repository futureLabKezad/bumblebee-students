#!/bin/bash
# ТОЛЬКО ЧТЕНИЕ (Claude, 17.12.2026 по шагу pg1h от 15.12, пускачи Мака mac_puskachi_e6b1_20261130, шаг pg1i_drone; собран из шага pg1h_drone (а тот из pg1g_drone, pg1f_drone и pg1_drone/pi/pg1_node.sh) сборщиком make_pg1i_step.py: + строка PF_MAVSUB).
# Состояние после установки и запуска службы: служба и узлы, /floor_frame/status, TF map -> floor, max_rate_hz второй камеры, sha файлов (drone.py должен быть pg1i), пакет bumblebee, подписчики /uas1/mavlink_source (к сведению).
# Ничего не публикует, служб не вызывает, параметров не пишет, файлов на Pi не создаёт; ros2 может запустить свой daemon и записать журнал в ~/.ros/log. Дрон НЕ взведён.
# stdout: PF_HOST, PF_ARMED, PF_SVC, PF_NODE, PF_MAVSUB, FF_STATUS, FF_TF, FF_PARAM, PF_FILE, PF_PKGPREFIX, PF_LOG, последняя: BB_PG1_NODE_DONE | BB_PG1_STOP <почему>.
# BB_PG1_NODE_MARK
main() {
set -u
exec < /dev/null
stop() { echo "BB_PG1_STOP $*"; exit 1; }
case "$(hostname)" in bumblebee-20ec|bumblebee-2503) stop "hostname $(hostname) - это не третий дрон. Ничего не прочитано.";; esac; [ "$(hostname)" = "__BB_TARGET_HOST__" ] || stop "hostname $(hostname), нужен __BB_TARGET_HOST__. Ничего не прочитано."
echo "PF_HOST $(hostname)"
H="$HOME"
set +u   # setup.bash ROS не терпит set -u
. "${BB_TEST_ROS_ENV:-/etc/profile.d/bumblebee-ros.sh}" < /dev/null 2>/dev/null   # BB_TEST_ROS_ENV и BB_TEST_ROS_SETUP - только для тестов в WSL; по ssh не задаются
. "${BB_TEST_ROS_SETUP:-/opt/ros/jazzy/setup.bash}" < /dev/null 2>/dev/null
while IFS= read -r line; do . "${line#source }" < /dev/null 2>/dev/null; done < <(grep -E '^source /home/lb/[A-Za-z0-9_./-]+/(local_)?setup\.bash$' "$H/start_bumblebee.sh" 2>/dev/null)
set -u
# 04.12 (Мак): ros2 topic echo бывает печатает ДО значения 3 строки «A message was lost!!!» (видели 25.11 и 04.12; при 4 Гц, скорее всего, чаще) - берём первую строку, равную ровно true|false.
ra=$(timeout 10 ros2 topic echo --once --field armed /mavros/state < /dev/null 2>/dev/null | tr -d ' \r' | tr 'A-Z' 'a-z')
a=$(printf '%s\n' "$ra" | grep -m1 -xE 'true|false')
[ -n "$a" ] || a=unknown
rr=$(timeout 10 ros2 topic echo --once --field connected /mavros/state < /dev/null 2>/dev/null | tr -d ' \r' | tr 'A-Z' 'a-z')
c=$(printf '%s\n' "$rr" | grep -m1 -xE 'true|false')
[ -n "$c" ] || c=unknown
echo "PF_ARMED $a connected=$c"
[ "$c" = true ] && [ "$a" = false ] || echo "PF_RAW armed=[$(printf '%s' "$ra" | head -c 120 | LC_ALL=C tr -c '[:print:]\n' '?' | tr '\n' '|')] connected=[$(printf '%s' "$rr" | head -c 120 | LC_ALL=C tr -c '[:print:]\n' '?' | tr '\n' '|')]"
[ "$c" = true ] && [ "$a" = false ] || stop "дрон не подтверждён как НЕ взведённый при живой связи с контроллером (armed=$a, connected=$c): ничего больше не читаю. Служба должна быть запущена, дрон не взведён."
for s in bumblebee wifi-manager notify-manager led-default; do echo "PF_SVC $s $(systemctl is-active "$s" 2>/dev/null || true)"; done
nodes=$(timeout 20 ros2 node list < /dev/null 2>/dev/null | sort | tr '\n' ' ')
echo "PF_NODE $nodes"
# pg1f (С2 проверки 04.12): кто слушает поток полётника /uas1/mavlink_source. Только чтение, к сведению, на итог не влияет. Вид ответа ros2 (Jazzy):
# строки «Subscription count: N», «Node name: <имя>», «Endpoint type: SUBSCRIPTION» (настоящий вид - s0b/step24_t0_2573213354.log проекта).
# count - число из строки «Subscription count» самого ros2, nodes - имена узлов-подписчиков. Ответа нет - none; ответ без этой строки - unparsed.
mi=$(timeout 20 ros2 topic info -v /uas1/mavlink_source < /dev/null 2>/dev/null | tr -d '\r')
mc=""; ms=""; nn=""
while IFS= read -r l; do
  case "$l" in
    "Subscription count: "*) mc="${l#Subscription count: }";;
    "Node name: "*) nn="${l#Node name: }";;
    "Endpoint type: SUBSCRIPTION"*) ms="$ms,$nn"; nn="";;
  esac
done <<< "$mi"
case "$mc" in ''|*[!0-9]*|???????*) mc="";; esac
if [ -z "$mi" ]; then echo "PF_MAVSUB none"
elif [ -z "$mc" ]; then echo "PF_MAVSUB unparsed"
else echo "PF_MAVSUB count=$mc nodes=$(printf '%s' "${ms#,}" | LC_ALL=C tr -c 'A-Za-z0-9_./,-' '?' | cut -c1-300)"; fi
timeout 25 ros2 topic echo --once --full-length --field data /floor_frame/status < /dev/null 2>/dev/null | python3 -I -B -c '
import sys, json
try:
    raw = sys.stdin.read()
    body = raw.split("\n---")[0].strip()      # ros2 topic echo --field data prints the raw string, then a line of ---
    try:
        d = json.loads(body)
    except ValueError:                        # or a YAML quoted scalar (older ros2 versions)
        import yaml
        s = yaml.safe_load(body)
        d = json.loads(s) if isinstance(s, str) else {}
    if not isinstance(d, dict):
        d = {}
except Exception as e:
    print("FF_STATUS error=%r" % (e,)); sys.exit(0)
for k in ("version", "valid", "reason", "ground", "land_now", "land_reason", "floor", "surface", "rule", "rate_hz", "armed", "gap_s", "msg_age_s", "r", "z", "tilt_deg", "clock", "stuck", "limit", "bottom_clearance"):
    if k in d: print("FF_STATUS %s=%s" % (k, json.dumps(d[k], ensure_ascii=False)))
snc = d.get("sensor") or {}
for k in ("id", "min", "max", "r_raw", "signal_quality"):
    if k in snc: print("FF_STATUS sensor_%s=%s" % (k, json.dumps(snc[k])))
print("FF_STATUS keys=%d" % len(d))
' 2>/dev/null
timeout 15 ros2 run tf2_ros tf2_echo map floor < /dev/null 2>/dev/null | grep -m3 -E 'Translation|At time|Rotation' | sed 's/^/FF_TF /'
for n in /second_camera/second_camera_fix; do echo "FF_PARAM $n max_rate_hz=$(timeout 10 ros2 param get $n max_rate_hz < /dev/null 2>/dev/null | head -1)"; done
while read -r key rel; do
  [ -n "$key" ] || continue
  f="$H/$rel"
  if [ -L "$f" ]; then echo "PF_FILE $key $rel SYMLINK"
  elif [ -f "$f" ]; then echo "PF_FILE $key $rel $(sha256sum "$f" | cut -c1-64) $(stat -c %a "$f")"
  else echo "PF_FILE $key $rel MISSING"; fi
done <<'EOF'
dr ros2_ws/src/bumblebee/examples/drone.py
li bench_ws/r2j/install/bumblebee/share/bumblebee/launch/bumblebee.launch.py
fi bench_ws/r2j/install/bumblebee/lib/bumblebee/floor_frame.py
cf bench_ws/r2j/install/bumblebee/lib/bumblebee/camera_fix.py
EOF
echo "PF_PKGPREFIX $(timeout 25 ros2 pkg prefix bumblebee < /dev/null 2>/dev/null | tail -1)"
if [ -r /tmp/bumblebee.log ]; then
  echo "PF_LOG floor_frame_lines=$(grep -a -c 'floor_frame' /tmp/bumblebee.log 2>/dev/null) traceback_lines=$(grep -a -c 'Traceback' /tmp/bumblebee.log 2>/dev/null)"
  grep -a -E 'floor_frame|downward rangefinder|EKF z jumped' /tmp/bumblebee.log 2>/dev/null | tail -n 6 | cut -c1-240 | sed 's/^/PF_LOG_LINE /'
else echo "PF_LOG нет /tmp/bumblebee.log"; fi
echo "BB_PG1_NODE_DONE"
}
main "$@"
