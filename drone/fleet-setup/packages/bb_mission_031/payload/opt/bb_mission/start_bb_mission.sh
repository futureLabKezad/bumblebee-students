#!/bin/bash
# Starts the mission server (package bb_mission 0.3.0, 23.11.2026). Run by bb-mission.service as lb.
# READS ~/start_bumblebee.sh to use exactly the ROS workspaces the flight stack uses (the stock
# ros2_ws plus the overlays connected there), so the server sees the same messages and drone.py.
# Changes nothing outside /var/lib/bb_mission (maps, runs, journal).
STACK=/home/lb/start_bumblebee.sh
source /opt/ros/jazzy/setup.bash
n=0
while IFS= read -r line; do
    f="${line#source }"
    if [ -r "$f" ]; then
        # shellcheck disable=SC1090
        source "$f"
        n=$((n + 1))
        echo "bb-mission: sourced $f"
    else
        echo "bb-mission: cannot read $f (named in $STACK)"
    fi
done < <(grep -E '^source /home/lb/[A-Za-z0-9_./-]+/(local_)?setup\.bash$' "$STACK" 2>/dev/null)
if [ "$n" -eq 0 ]; then
    echo "bb-mission: no workspace line found in $STACK - the server cannot see the drone's messages. Not started."
    exit 3
fi
# Like the flight stack: the Pi has no clock battery and steps its clock at the first NTP sync;
# ROS 2 nodes that run across such a step stop hearing each other. Wait for it, 20 s at most.
for _ in $(seq 1 20); do
    [ -e /run/systemd/timesync/synchronized ] && break
    sleep 1
done
echo "bb-mission: ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-0}"
exec /usr/bin/python3 -B /opt/bb_mission/bb_mission/mission_server.py \
    --bind 0.0.0.0 --port 8766 --data /var/lib/bb_mission --student-socket /run/bb-mission/student.sock
