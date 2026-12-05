#!/bin/bash
# PC only (WSL with ROS 2 Jazzy): the ROS side of the mission server with real ROS 2 messages,
# in a ROS domain of its own (97) and on localhost only. NOT a simulator job: no Gazebo, no PX4;
# it sees and touches nothing of the Simulator's graph (other domain). About half a minute.
# The marker message type comes from /work/ws_sitl/install (read only).
cd "$(dirname "$0")" || exit 1
[ -r /opt/ros/jazzy/setup.bash ] || { echo "SKIP  no ROS 2 Jazzy in this WSL"; exit 2; }
[ -r /work/ws_sitl/install/local_setup.bash ] || { echo "SKIP  no /work/ws_sitl/install (aruco_pose messages)"; exit 2; }
# shellcheck disable=SC1091
source /opt/ros/jazzy/setup.bash
# shellcheck disable=SC1091
source /work/ws_sitl/install/local_setup.bash
export ROS_DOMAIN_ID=97 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8
exec python3 -B ros_isolated.py
