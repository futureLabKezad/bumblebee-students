#!/bin/bash
# PC only (WSL Ubuntu 24.04, Python 3.12 as on the drone): the Python tests of the mission server.
# Touches nothing outside its own temp folders; no ROS, no Gazebo, no drone.
#   bash run_tests.sh [unittest args]
cd "$(dirname "$0")" || exit 1
export PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8
exec python3 -B -m unittest discover -s . -p 'test_*.py' "$@"
