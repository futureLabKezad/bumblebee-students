# CHANGES DRONE (through sudo). Package bb_mission 0.3.0 (23.11.2026), drone bumblebee-e6b1 only.
# Rollback of 61: run by 62_otkat_bb_mission.cmd as  bash -c "<this file>" _ <stamp>.
# Stops and disables bb-mission.service and bb-mission-student.socket and MOVES (never deletes)
# /opt/bb_mission and the three unit files to /var/backups/bb_mission_rollback_<stamp>.
# The data (maps, runs, journal) stays in /var/lib/bb_mission. Works on a half-done install too.
# Refuses unless the drone is READ as not armed (armed or unknown = no), before and after the
# password. Stopping the server under a flying program lands it (see bb-mission.service).
# Exit: 0 done; 13 not disarmed; 4 wrong drone / refused; 6 something left; 17 no sudo; 11 nothing to roll back.
STAMP="$1"
R="${BBM_TEST_ROOT:-}"                 # PC tests only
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
case "$STAMP" in
    [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]_[0-9][0-9][0-9][0-9][0-9][0-9]) ;;
    *) echo "BBM_STOP bad_stamp"; exit 4 ;;
esac
OPT="$R/opt/bb_mission"
SYS="$R/etc/systemd/system"
B="$R/var/backups/bb_mission_rollback_$STAMP"
UNITS="bb-mission.service bb-mission-student.socket bb-mission-student@.service"
n=0
[ -e "$OPT" ] && n=$((n + 1))
for u in $UNITS; do [ -e "$SYS/$u" ] && n=$((n + 1)); done
[ "$n" -gt 0 ] || { echo "BBM_STOP nothing_to_roll_back -- the package is not on the drone"; exit 11; }
[ ! -e "$B" ] || { echo "BBM_STOP backup_folder_exists $B"; exit 4; }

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
stack=$(systemctl is-active bumblebee.service 2> /dev/null)
if [ "$a" != false ]; then
    echo "BBM_STOP not_disarmed armed=$a stack=$stack -- could not make sure the drone is NOT armed (the flight stack must run for that), nothing changed"
    exit 13
fi
echo "BBM_ARMED $a stack=$stack"

INNER='
trap "" HUP INT TERM
mkdir -p "$B/systemd" || { echo "BBM_STOP cannot_make $B"; exit 4; }
log() { echo "$(date "+%F %T") $*" >> "$B/log.txt"; echo "$*"; }
log "BBM_BEGIN_CHANGES rollback"
systemctl disable --now bb-mission.service bb-mission-student.socket > /dev/null 2>&1
systemctl stop "bb-mission-student@*.service" > /dev/null 2>&1
[ -e "$OPT" ] && mv "$OPT" "$B/opt_bb_mission"
for u in $UNITS; do [ -e "$SYS/$u" ] && mv "$SYS/$u" "$B/systemd/"; done
for w in bumblebee.service.wants multi-user.target.wants sockets.target.wants; do
    for u in bb-mission.service bb-mission-student.socket; do
        [ -L "$SYS/$w/$u" ] && mv "$SYS/$w/$u" "$B/systemd/link_${w}_$u"
    done
done
systemctl daemon-reload
systemctl reset-failed bb-mission.service > /dev/null 2>&1
left=0
[ -e "$OPT" ] && left=1
for u in $UNITS; do [ -e "$SYS/$u" ] && left=1; done
if [ "$left" != 0 ]; then log "BBM_STOP something_left"; exit 6; fi
log "BBM_ROLLBACK_DONE moved_to=$B data_kept=/var/lib/bb_mission"
'
if [ -n "$R" ]; then
    [ ! -e "$R/armed_after_password" ] || cp "$R/armed_after_password" "$R/armed"      # tests: the state changed meanwhile
    a=$(armed_state)
    [ "$a" = false ] || { echo "BBM_STOP not_disarmed armed=$a (read again after the password) -- nothing changed"; exit 13; }
    env B="$B" OPT="$OPT" SYS="$SYS" UNITS="$UNITS" sh -c "$INNER"
    exit $?
fi
echo "The drone now asks for the sudo password: type it here (nothing is shown while you type)."
sudo -v || { echo "BBM_STOP sudo_password_not_accepted -- nothing changed"; exit 17; }
a=$(armed_state)                        # again: typing the password may have taken any time
[ "$a" = false ] || { echo "BBM_STOP not_disarmed armed=$a (read again after the password) -- nothing changed"; exit 13; }
sudo env B="$B" OPT="$OPT" SYS="$SYS" UNITS="$UNITS" sh -c "$INNER"
exit $?
