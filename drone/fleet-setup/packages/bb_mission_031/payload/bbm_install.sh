#!/bin/bash
# CHANGES DRONE (through sudo). Package bb_mission 0.3.0 (23.11.2026), drone bumblebee-e6b1 only.
# Phase 2 of 61_ustanovka_bb_mission.cmd, run as lb from the stage folder the first phase made:
#   bash ~/bb_stage/bb_mission_<stamp>/bbm_install.sh <stamp> <sha256 of MANIFEST>
# Checks (nothing changed yet): this is the third drone (bumblebee-e6b1); the staged files are the approved
# ones; the drone is NOT armed. Then asks for the sudo password (the owner types it) and runs
# bbm_root_install.sh; the armed state is read again after the password.
# Exit codes: those of bbm_root_install.sh (0, 3, 4, 5, 6, 7), and 13 not disarmed, 17 no sudo.
STAMP="$1"
WANT="$2"
R="${BBM_TEST_ROOT:-}"                 # PC tests only
case "$(hostname)" in bumblebee-*) [ -z "$R" ] || { echo "BBM_STOP test_hook_on_a_drone"; exit 4; } ;; esac
S="$(cd "$(dirname "$0")" && pwd)"
if [ -n "$R" ]; then
    PATH="$R/bin:$PATH"
    HN=$(cat "$R/hostname" 2>/dev/null)
    MC=$(cat "$R/mac" 2>/dev/null)
else
    HN=$(hostname)
    MC=$(cat /sys/class/net/wlan0/address 2>/dev/null)
fi
[ "$HN" = bumblebee-e6b1 ] && [ "$MC" = 02:00:00:00:e6:b1 ] || { echo "BBM_STOP wrong_host name=$HN"; exit 4; }
cd "$S" || { echo "BBM_STOP no_stage_folder"; exit 4; }
[ "$(sha256sum < MANIFEST | cut -d' ' -f1)" = "$WANT" ] || { echo "BBM_STOP manifest_is_not_the_approved_one"; exit 4; }
sha256sum -c --quiet MANIFEST > /dev/null 2>&1 || { echo "BBM_STOP stage_files_damaged"; exit 4; }

armed_state() {                         # false | true | unknown (read only)
    if [ -n "$R" ]; then
        cat "$R/armed" 2>/dev/null || echo unknown
        return
    fi
    # BBM_ARMED_READ (Mac, 04.12.2026): ros2 topic echo may print 3 lines "A message was lost!!!" BEFORE the value (61 and 62 refused
    # on e6b1 04.12 with armed=amessagewaslost!!!). The FIRST line that is exactly true or false counts; anything else = unknown = refused.
    ra=$( (. /etc/profile.d/bumblebee-ros.sh; . /opt/ros/jazzy/setup.bash; timeout 10 ros2 topic echo --once --field armed /mavros/state) < /dev/null 2> /dev/null | tr -d ' \r' | tr 'A-Z' 'a-z')
    a=$(printf '%s\n' "$ra" | grep -m1 -xE 'true|false')
    case "$a" in false | true) echo "$a" ;; *) echo unknown ;; esac
}
a=$(armed_state)
[ "$a" = false ] || { echo "BBM_STOP not_disarmed armed=$a -- could not make sure the drone is NOT armed, nothing changed"; exit 13; }
echo "BBM_ARMED false"

if [ -n "$R" ]; then
    [ ! -e "$R/armed_after_password" ] || cp "$R/armed_after_password" "$R/armed"      # tests: the state changed meanwhile
    a=$(armed_state)
    [ "$a" = false ] || { echo "BBM_STOP not_disarmed armed=$a (read again after the password) -- nothing changed"; exit 13; }
    BBM_TEST_ROOT="$R" bash "$S/bbm_root_install.sh" "$STAMP" "$WANT"
    exit $?
fi
echo "The drone now asks for the sudo password: type it here (nothing is shown while you type)."
sudo -v || { echo "BBM_STOP sudo_password_not_accepted -- nothing changed"; exit 17; }
a=$(armed_state)                        # again: typing the password may have taken any time
[ "$a" = false ] || { echo "BBM_STOP not_disarmed armed=$a (read again after the password) -- nothing changed"; exit 13; }
sudo bash "$S/bbm_root_install.sh" "$STAMP" "$WANT"
exit $?
