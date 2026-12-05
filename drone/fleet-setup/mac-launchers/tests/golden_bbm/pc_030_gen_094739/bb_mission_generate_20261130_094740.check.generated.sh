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
WANT=eec03a798f118fdbe896cd640879bcce3d5f8fdd4ed60d22bd4bb4452aa43487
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
    a=$( (. /etc/profile.d/bumblebee-ros.sh; . /opt/ros/jazzy/setup.bash; timeout 10 ros2 topic echo --once --field armed /mavros/state) < /dev/null 2> /dev/null | head -1 | tr -d ' \r' | tr 'A-Z' 'a-z')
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
fdd68ec6fc0bea07607570347f00cb88011f9fa55ba7dfe90534155da28134f0  bbm_install.sh
1d4115e2e47ff19c3d31370b792b0a49de4c1d1f6985dedeafa60bfc2655661e  bbm_root_install.sh
427d339c54e2b228c35fb02a307e371024883cbf5cfcf732e91486af91aaa379  opt/bb_mission/bb_mission/__init__.py
850b55aadc6f28d027f12bd0cd83fa161205d498d76a26044e2ebb4fa40ad21c  opt/bb_mission/bb_mission/backends.py
0d503806ae4a5aca9c11fe6b870bb108f3adf8c95b85088317d6051e885978bf  opt/bb_mission/bb_mission/bbmap.py
1c2447a1374f7995ff051c36baf60c880c66447678409207eca4516f128362df  opt/bb_mission/bb_mission/broker.py
88a64688c3b2365c2553eaee45033c4964c36e33b4b7c5a070d2d17d99ddce35  opt/bb_mission/bb_mission/codecheck.py
511e3830a819cfb1d69eb25c49d1900bde71c0eebc440ebfbf5470a349563fb4  opt/bb_mission/bb_mission/detector_reload.py
4f69f0109995f76606a8801bdf3f161dc8c1fa398bf2d35ab8faf7fb7c63e6cc  opt/bb_mission/bb_mission/flights.py
97407d3cc74686dd9c31000f0597ba50c07306b622f97290386548f3afdf77fc  opt/bb_mission/bb_mission/guards.py
b2406bf3a728d47b579c87a36bf8c679805e51b335ddc043a1c6fc993c17127e  opt/bb_mission/bb_mission/map_store.py
50b30ac3d032c0087b8522b465b7f7e03f50338fe8a5c638e69594fed63f3e08  opt/bb_mission/bb_mission/mission_runner.py
35983d9a2e553ba7ac842cf48bdba06a63b911aceceffc124251cd3f4420112b  opt/bb_mission/bb_mission/mission_server.py
7ef2f9d9777ef699ae102aa5a6bccf2487d9b503f871c838156b104da957c60b  opt/bb_mission/bb_mission/ros_iface.py
7228fc0f390c9e093ec502a9fc99d7814fc89c5c250b8a3de70e4ea77ed48a75  opt/bb_mission/bb_mission/sandbox.py
45b01eecf8de09127f5151489da6941d4aa7e43c2c145b7d1276243763b5640c  opt/bb_mission/bb_mission/student_drone.py
bad36f88185ad2cceb54f8d6a96349ec57f98690a043c4ac7ef95480f3075b93  opt/bb_mission/bb_mission/student_host.py
c736afe0fc3460454a7e9412ba3218782bcef136a9b2bc3009cff37b63922fb0  opt/bb_mission/bb_mission/student_proxy.py
c7b4ff01585e2244e03b03eb8d4e0499f0bc611750205fe0fad5ce3e78ae5641  opt/bb_mission/bb_mission/student_stub.py
b4751d3f09610cccd50fd7fd6b72f203b68484d02bbe5b38106a8e47318213fd  opt/bb_mission/start_bb_mission.sh
22e1661193c6479e175a503b81877f86710143969b5a0859af7cc96b0d3a48f1  systemd/bb-mission-student.socket
122a29b8db82bcb4143eaca323d1a04bef00edd76df56584cf38c36cfcbe294d  systemd/bb-mission-student@.service
60a87feae4846f6056bfa4fbcfd0102c021dd3ab76f00d1cd45e54ba3542634d  systemd/bb-mission.service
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
