#!/bin/bash
# READ ONLY. Package bb_mission 0.3.0 (23.11.2026), drone bumblebee-e6b1 only.
# Run by 60_sverka_bb_mission.cmd (and by 61/62 after their work) through "ssh ... bash -s".
# Shows: the drone and its system, the flight stack, whether the mission server is installed
# and equal to the package (sha256 of every file), its units, port 8766, its last journal
# lines, the student sandbox line, what the detector and drone.py are. Changes nothing of the
# drone's software: no sudo, no service touched, one GET to the server's own status (one line in
# the service journal). What it leaves: reading "armed" uses `ros2 topic echo`, which starts
# the ros2 helper process (daemon) if none runs and writes a log file under ~/.ros/log -- the
# same as the other READ ONLY launchers of this project.
#@@WANT@@
R="${BBM_TEST_ROOT:-}"                 # PC tests only: a folder that plays "/"
case "$(hostname)" in bumblebee-*) [ -z "$R" ] || { echo "BBM_STOP test_hook_on_a_drone"; exit 4; } ;; esac
if [ -n "$R" ]; then
    PATH="$R/bin:$PATH"
    HN=$(cat "$R/hostname" 2>/dev/null)
    MC=$(cat "$R/mac" 2>/dev/null)
else
    HN=$(hostname)
    MC=$(cat /sys/class/net/wlan0/address 2>/dev/null)
fi
[ "$HN" = bumblebee-e6b1 ] && [ "$MC" = 2c:cf:67:d7:e6:b1 ] || { echo "BBM_STOP wrong_host name=$HN"; exit 4; }
echo "BBM_HOST $HN $MC $(date '+%F %T')"
echo "BBM_SYS os=$(. /etc/os-release 2> /dev/null; echo "${VERSION_ID:-?}") kernel=$(uname -r) arch=$(uname -m) systemd=$(systemctl --version 2> /dev/null | head -1 | cut -d' ' -f2) $(python3 -V 2>&1)"
echo "BBM_DISK $(df -h / 2> /dev/null | tail -1 | tr -s ' ')"
# what the student sandbox relies on (review 23.11, M2 and m9)
echo "BBM_CGROUP controllers=$(tr '\n' ' ' < /sys/fs/cgroup/cgroup.controllers 2> /dev/null)"
echo "BBM_SHM entries=$(find /dev/shm -mindepth 1 -maxdepth 1 2> /dev/null | wc -l) $(find /dev/shm -mindepth 1 -maxdepth 1 2> /dev/null | head -5 | tr '\n' ' ')"
echo "BBM_UNIX_SOCKETS $(find /run -maxdepth 3 -type s -perm -o+w 2> /dev/null | head -12 | tr '\n' ' ')"

# --- the flight stack (what the server will work with) ---
for u in bumblebee wifi-manager notify-manager; do
    echo "BBM_STACK_UNIT $u active=$(systemctl is-active "$u.service" 2> /dev/null) enabled=$(systemctl is-enabled "$u.service" 2> /dev/null)"
done
grep -E '^source ' "$R/home/lb/start_bumblebee.sh" 2> /dev/null | sed 's/^/BBM_STACK_SOURCE /'
echo "BBM_ROS_ENV $(tr '\n' ' ' < "$R/etc/bumblebee/ros.env" 2> /dev/null) stack_domain=$(cut -d' ' -f1 "$R/run/bumblebee-stack/domain" 2> /dev/null)"
sha() { if [ -r "$1" ]; then sha256sum < "$1" | cut -d' ' -f1; else echo absent; fi; }
echo "BBM_DRONE_PY $(sha "$R/home/lb/ros2_ws/src/bumblebee/examples/drone.py") (r2j is fa6abf8b545b356e...)"
for d in "$R/home/lb/bench_ws/r2j/install/bumblebee/lib/bumblebee" "$R/home/lb/ros2_ws/src/bumblebee/src/python"; do
    f="$d/aruco_detect.py"
    echo "BBM_DETECTOR $(sha "$f") map_status_lines=$(grep -c 'map_status' "$f" 2> /dev/null) $f"
done
if [ -n "$R" ]; then
    a=$(cat "$R/armed" 2>/dev/null || echo unknown)
else
    # BBM_ARMED_READ (Mac, 04.12.2026): ros2 topic echo may print 3 lines "A message was lost!!!" BEFORE the value (61 and 62 refused
    # on e6b1 04.12 with armed=amessagewaslost!!!). The FIRST line that is exactly true or false counts; anything else = unknown = refused.
    ra=$( (. /etc/profile.d/bumblebee-ros.sh; . /opt/ros/jazzy/setup.bash; timeout 10 ros2 topic echo --once --field armed /mavros/state) < /dev/null 2> /dev/null | tr -d ' \r' | tr 'A-Z' 'a-z')
    a=$(printf '%s\n' "$ra" | grep -m1 -xE 'true|false')
    [ -n "$a" ] || a=unknown
    [ "$a" = false ] || echo "BBM_ARMED_RAW [$(printf '%s' "$ra" | head -c 120 | LC_ALL=C tr -c '[:print:]\n' '?' | tr '\n' '|')]"
fi
case "$a" in false | true) ;; *) a=unknown ;; esac
echo "BBM_ARMED $a"

# --- the package on the drone ---
SYS="$R/etc/systemd/system"
D="$R/var/lib/bb_mission"
srvlog() {                              # the server's own log since its last start (lb can read it)
    files=$(ls "$1"/journal/server_*.log 2> /dev/null | sort)
    [ -n "$files" ] || return 0
    # shellcheck disable=SC2086
    cat $files | awk '/ mission server /{buf=""} {buf=buf "\n" $0} END{print buf}'
}
total=0
total_opt=0
same=0
have=0
while read -r want rel; do
    case "$rel" in
        opt/bb_mission/*)
            t="$R/$rel"
            total_opt=$((total_opt + 1)) ;;
        systemd/*) t="$SYS/${rel#systemd/}" ;;
        *) continue ;;
    esac
    total=$((total + 1))
    got=$(sha "$t")
    if [ "$got" = "$want" ]; then
        same=$((same + 1))
        have=$((have + 1))
    elif [ "$got" = absent ]; then
        echo "BBM_FILE absent $t"
    else
        have=$((have + 1))
        echo "BBM_FILE DIFF $t got=$got want=$want"
    fi
done << 'BBM_TABLE'
#@@TABLE@@
BBM_TABLE
extra=$(find "$R/opt/bb_mission" -type f 2> /dev/null | grep -vcE '/INSTALLED\.txt$')
echo "BBM_FILES same=$same have=$have total=$total files_in_opt=$extra"
if [ -r "$R/opt/bb_mission/INSTALLED.txt" ]; then
    echo "BBM_INSTALLED $(tr '\n' ';' < "$R/opt/bb_mission/INSTALLED.txt")"
fi
# the newest by its stamp (…_YYYYMMDD_HHMMSS), whatever the kind (install / rollback)
last=$(find "$R/var/backups" -maxdepth 1 -type d -name 'bb_mission_*' 2> /dev/null | sed -E 's/^(.*_([0-9]{8}_[0-9]{6}))$/\2 \1/' | sort | tail -1 | cut -d' ' -f2-)
if [ -n "$last" ] && [ -r "$last/log.txt" ]; then
    tail -12 "$last/log.txt" | cut -c1-300 | sed "s|^|BBM_LASTLOG $(basename "$last"): |"
fi
for u in bb-mission.service bb-mission-student.socket; do
    echo "BBM_UNIT $u active=$(systemctl is-active "$u" 2> /dev/null) enabled=$(systemctl is-enabled "$u" 2> /dev/null)"
done
echo "BBM_PORT_8766 listeners=$(ss -ltn 2> /dev/null | grep -c ':8766 ')"
st=$(python3 -B -c 'import urllib.request
try:
    print(urllib.request.urlopen("http://127.0.0.1:8766/api/map/status", timeout=3).read().decode("utf-8", "replace")[:600])
except Exception as e:
    print("no answer: %s" % type(e).__name__)' 2>&1 | head -1)
echo "BBM_HTTP_MAP_STATUS $st"
pid=$(systemctl show -p MainPID --value bb-mission.service 2> /dev/null)
if [ -n "$pid" ] && [ "$pid" != 0 ] && [ -r "/proc/$pid/environ" ]; then
    echo "BBM_SERVER_ENV pid=$pid $(tr '\0' '\n' < "/proc/$pid/environ" | grep -E '^(ROS_DOMAIN_ID|RMW_IMPLEMENTATION|FASTDDS_BUILTIN_TRANSPORTS)=' | tr '\n' ' ')"
fi
journalctl -u bb-mission.service -n 25 --no-pager -o short 2>&1 | cut -c1-300 | sed 's/^/BBM_JOURNAL /'
echo "BBM_SERVER_START $(srvlog "$D" | grep ' mission server ' | tail -1 | cut -c1-220)"
echo "BBM_SANDBOX $(srvlog "$D" | grep 'student sandbox:' | tail -1 | cut -c1-400)"
echo "BBM_DATA runs=$(find "$D/runs" -mindepth 1 -maxdepth 1 -type d 2> /dev/null | wc -l) maps=$(find "$D/maps" -name '*.json' 2> /dev/null | wc -l) journal_files=$(find "$D/journal" -type f 2> /dev/null | wc -l) size=$(du -sh "$D" 2> /dev/null | cut -f1) active=$(tr -d '\n' < "$D/active.json" 2> /dev/null | cut -c1-200)"
echo "BBM_STAGES $(find "$R/home/lb/bb_stage" -maxdepth 1 -type d -name 'bb_mission_*' 2> /dev/null | wc -l) BACKUPS $(find "$R/var/backups" -maxdepth 1 -type d -name 'bb_mission_*' 2> /dev/null | tr '\n' ' ')"

units_there=0
for u in bb-mission.service bb-mission-student.socket bb-mission-student@.service; do
    [ -e "$SYS/$u" ] && units_there=$((units_there + 1))
done
if [ "$have" = 0 ] && [ "$extra" = 0 ] && [ "$units_there" = 0 ] && [ ! -e "$R/opt/bb_mission" ]; then
    state=not_installed
elif [ "$same" = "$total" ] && [ "$extra" = "$total_opt" ]; then
    state=installed_same
else
    state=installed_other_or_partial
fi
echo "BBM_STATE $state manifest=$WANT"
echo "BBM_CHECK_DONE"
