#!/bin/bash
# CHANGES DRONE: only ONE NEW folder in lb's home. Package bb_mission 0.3.0 (23.11.2026), bumblebee-e6b1 only.
# Phase 1 of 61_ustanovka_bb_mission.cmd; comes through "ssh ... bash -s" (no sudo, no password).
# What: checks first (third drone, NOT armed, nothing of the package installed, the flight
# stack's Python modules import, port 8766 free), then writes the package files into
#   ~/bb_stage/bb_mission_<stamp>/      (refuses if that folder exists)
# and compares every file with its sha256. Nothing outside that folder is touched.
# Undo: none needed (the folder is inert); 62 does not remove it, it may stay.
#@@STAMP@@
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
S="$R/home/lb/bb_stage/bb_mission_$STAMP"
[ ! -e "$S" ] || { echo "BBM_STOP stage_folder_exists $S"; exit 4; }
n=0
[ -e "$R/opt/bb_mission" ] && n=$((n + 1))
for u in bb-mission.service bb-mission-student.socket bb-mission-student@.service; do
    [ -e "$R/etc/systemd/system/$u" ] && n=$((n + 1))
done
[ "$n" = 0 ] || { echo "BBM_STOP already_there parts=$n -- roll back first (62), nothing changed"; exit 4; }

if [ -n "$R" ]; then
    a=$(cat "$R/armed" 2>/dev/null || echo unknown)
    imp=$(cat "$R/imports" 2>/dev/null || echo ok)
    busy=0
else
    # BBM_ARMED_READ (Mac, 04.12.2026): ros2 topic echo may print 3 lines "A message was lost!!!" BEFORE the value (61 and 62 refused
    # on e6b1 04.12 with armed=amessagewaslost!!!). The FIRST line that is exactly true or false counts; anything else = unknown = refused.
    ra=$( (. /etc/profile.d/bumblebee-ros.sh; . /opt/ros/jazzy/setup.bash; timeout 10 ros2 topic echo --once --field armed /mavros/state) < /dev/null 2> /dev/null | tr -d ' \r' | tr 'A-Z' 'a-z')
    a=$(printf '%s\n' "$ra" | grep -m1 -xE 'true|false')
    [ -n "$a" ] || a=unknown
    [ "$a" = false ] || echo "BBM_ARMED_RAW [$(printf '%s' "$ra" | head -c 120 | LC_ALL=C tr -c '[:print:]\n' '?' | tr '\n' '|')]"
    imp=$( (
        . /opt/ros/jazzy/setup.bash
        while IFS= read -r line; do . "${line#source }"; done < <(grep -E '^source /home/lb/[A-Za-z0-9_./-]+/(local_)?setup\.bash$' /home/lb/start_bumblebee.sh 2> /dev/null)
        python3 -B -c 'import rclpy, std_msgs.msg, mavros_msgs.msg, aruco_pose.msg; print("ok")'
    ) < /dev/null 2>&1 | tail -1)
    busy=$(ss -ltn 2> /dev/null | grep -c ':8766 ')
fi
[ "$a" = false ] || { echo "BBM_STOP not_disarmed armed=$a -- could not make sure the drone is NOT armed, nothing changed"; exit 13; }
[ "$imp" = ok ] || { echo "BBM_STOP stack_modules_do_not_import ($imp) -- nothing changed"; exit 4; }
[ "$busy" = 0 ] || { echo "BBM_STOP port_8766_is_taken -- nothing changed"; exit 4; }
echo "BBM_PRECHECK_OK armed=false imports=ok port_8766=free systemd=$(systemctl --version 2> /dev/null | head -1 | cut -d' ' -f2)"

mkdir -p "$S" || { echo "BBM_STOP cannot_make $S"; exit 4; }
echo "BBM_BEGIN_CHANGES stage=$S"
N=0
put() {                                 # put <name in the stage> <sha256>; the file comes on stdin as base64
    mkdir -p "$S/$(dirname "$1")" && base64 -d > "$S/$1" || { echo "BBM_STOP cannot_write $1"; exit 6; }
    [ "$(sha256sum < "$S/$1" | cut -d' ' -f1)" = "$2" ] || { echo "BBM_STOP bad_copy $1"; exit 6; }
    N=$((N + 1))
}
#@@FILES@@
[ "$(sha256sum < "$S/MANIFEST" | cut -d' ' -f1)" = "$WANT" ] || { echo "BBM_STOP manifest_differs"; exit 6; }
(cd "$S" && sha256sum -c --quiet MANIFEST > /dev/null 2>&1) || { echo "BBM_STOP staged_files_differ_from_manifest"; exit 6; }
[ "$(grep -c . "$S/MANIFEST")" = "$((N - 1))" ] || { echo "BBM_STOP file_count_differs"; exit 6; }
python3 -B -c 'import ast, sys
for f in sys.argv[1:]:
    ast.parse(open(f, encoding="utf-8").read(), f)' "$S"/opt/bb_mission/bb_mission/*.py || { echo "BBM_STOP python_syntax"; exit 6; }
for f in "$S"/*.sh "$S"/opt/bb_mission/*.sh; do
    bash -n "$f" || { echo "BBM_STOP shell_syntax $f"; exit 6; }
done
echo "BBM_STAGE_OK $STAMP $WANT files=$N"
