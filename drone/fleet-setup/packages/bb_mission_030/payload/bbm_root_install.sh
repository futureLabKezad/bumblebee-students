#!/bin/bash
# CHANGES DRONE, as root. Package bb_mission 0.3.0 (23.11.2026), drone bumblebee-e6b1 only.
# Started by bbm_install.sh through sudo (the owner types the password); Claude never runs it.
#   bash bbm_root_install.sh <stamp> <sha256 of MANIFEST>
# What: copies the mission server to /opt/bb_mission and three unit files to /etc/systemd/system,
#       enables and starts bb-mission-student.socket and bb-mission.service (port 8766).
# Never overwrites: if anything of the package is already there it stops (roll back first).
# If a step fails after the first change, everything it placed is moved to
#   /var/backups/bb_mission_install_<stamp>/undone  and the units are disabled (exit 5).
# Does not touch the flight stack's files, PX4, motors, Wi-Fi. Undo: 62_otkat_bb_mission.cmd.
# Exit: 0 done; 3 the same version is already installed; 4 refused before any change;
#       5 failed and undone; 7 installed, but the student sandbox did not pass its check.
STAMP="$1"
WANT="$2"
R="${BBM_TEST_ROOT:-}"                 # PC tests only: a folder that plays "/"; refused for a root run
S="$(cd "$(dirname "$0")" && pwd)"
LOGF=""
say() { echo "$*"; if [ -n "$LOGF" ]; then echo "$(date '+%F %T') $*" >> "$LOGF"; fi; }
stop() { say "BBM_STOP $*"; exit 4; }

if [ -n "$R" ]; then
    [ "$(id -u)" != 0 ] || { echo "BBM_STOP test_root_given_to_a_root_run"; exit 4; }
    PATH="$R/bin:$PATH"
    OWN=""
    HN=$(cat "$R/hostname" 2>/dev/null)
    MC=$(cat "$R/mac" 2>/dev/null)
else
    [ "$(id -u)" = 0 ] || { echo "BBM_STOP need_root"; exit 4; }
    OWN="-o root -g root"
    HN=$(hostname)
    MC=$(cat /sys/class/net/wlan0/address 2>/dev/null)
fi
[ "$HN" = bumblebee-e6b1 ] && [ "$MC" = 2c:cf:67:d7:e6:b1 ] || stop "wrong_host name=$HN"
case "$STAMP" in
    [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]_[0-9][0-9][0-9][0-9][0-9][0-9]) ;;
    *) stop "bad_stamp" ;;
esac
cd "$S" || stop "no_stage_folder"
[ "$(sha256sum < MANIFEST | cut -d' ' -f1)" = "$WANT" ] || stop "manifest_is_not_the_approved_one"
sha256sum -c --quiet MANIFEST > /dev/null 2>&1 || stop "stage_files_damaged"

OPT="$R/opt/bb_mission"
SYS="$R/etc/systemd/system"
LOGD="$R/var/backups/bb_mission_install_$STAMP"
UNITS="bb-mission.service bb-mission-student.socket bb-mission-student@.service"
target() {                              # stage name -> where it goes ("" = stays in the stage)
    case "$1" in
        opt/bb_mission/*) echo "$R/$1" ;;
        systemd/*) echo "$SYS/${1#systemd/}" ;;
        *) echo "" ;;
    esac
}

have=0
same=0
total=0
while read -r sha rel; do
    t=$(target "$rel")
    [ -n "$t" ] || continue
    total=$((total + 1))
    if [ -e "$t" ]; then
        have=$((have + 1))
        [ "$(sha256sum < "$t" | cut -d' ' -f1)" = "$sha" ] && same=$((same + 1))
    fi
done < MANIFEST
[ "$total" -gt 0 ] || stop "empty_manifest"
if [ "$have" = "$total" ] && [ "$same" = "$total" ]; then
    say "BBM_ALREADY files=$same/$total"
    exit 3
fi
if [ "$have" != 0 ] || [ -e "$OPT" ]; then
    stop "already_there files=$have/$total same=$same -- roll back first (62), nothing changed"
fi
[ ! -e "$LOGD" ] || stop "log_folder_exists $LOGD"
mkdir -p "$LOGD" || stop "cannot_make $LOGD"
LOGF="$LOGD/log.txt"

trap '' HUP INT TERM                    # a dropped ssh link must not stop this half-way
say "BBM_BEGIN_CHANGES stamp=$STAMP manifest=$WANT"

undo() {
    say "BBM_UNDO $*"
    systemctl disable --now bb-mission.service bb-mission-student.socket > /dev/null 2>&1
    mkdir -p "$LOGD/undone/systemd"
    [ -e "$OPT" ] && mv "$OPT" "$LOGD/undone/opt_bb_mission"
    for u in $UNITS; do
        [ -e "$SYS/$u" ] && mv "$SYS/$u" "$LOGD/undone/systemd/"
    done
    systemctl daemon-reload > /dev/null 2>&1
    left=0
    [ -e "$OPT" ] && left=1
    for u in $UNITS; do [ -e "$SYS/$u" ] && left=1; done
    if [ "$left" = 0 ]; then
        say "BBM_STOP undone: nothing of the package is left in place (moved to $LOGD/undone). Reason: $*"
        exit 5
    fi
    say "BBM_STOP undo_incomplete: something of the package is still in place. Reason: $*"
    exit 6
}

# shellcheck disable=SC2086
install -d -m 755 $OWN "$OPT" "$OPT/bb_mission" || undo "cannot make $OPT"
mkdir -p "$SYS" || undo "cannot make $SYS"
while read -r sha rel; do
    t=$(target "$rel")
    [ -n "$t" ] || continue
    mode=644
    [ "$rel" = opt/bb_mission/start_bb_mission.sh ] && mode=755
    # shellcheck disable=SC2086
    install -m "$mode" $OWN "$S/$rel" "$t" || undo "cannot copy $rel"
    [ "$(sha256sum < "$t" | cut -d' ' -f1)" = "$sha" ] || undo "the copy of $rel differs"
done < MANIFEST
printf 'package bb_mission 0.3.0\nstamp %s\nmanifest %s\ninstalled %s\n' "$STAMP" "$WANT" "$(date '+%F %T')" > "$OPT/INSTALLED.txt"
say "BBM_FILES_OK $total"

systemctl daemon-reload || undo "systemctl daemon-reload failed"
systemctl enable bb-mission-student.socket bb-mission.service > /dev/null 2>&1 || undo "systemctl enable failed"
systemctl start bb-mission-student.socket || undo "the sandbox door (bb-mission-student.socket) did not start"
systemctl start bb-mission.service || undo "the mission server (bb-mission.service) did not start"

# the server first waits for the clock sync (20 s at most), then opens port 8766
ok=0
for _ in $(seq 1 60); do
    if python3 -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8766/api/map/status", timeout=2).read()' 2> /dev/null; then
        ok=1
        break
    fi
    sleep 1
done
if [ "$ok" != 1 ]; then
    journalctl -u bb-mission.service -n 40 --no-pager >> "$LOGF" 2>&1
    undo "the mission server does not answer on port 8766 (its last lines are in $LOGF)"
fi
srvlog() {                              # the server's own log since its last start (lb can read it)
    files=$(ls "$1"/journal/server_*.log 2> /dev/null | sort)
    [ -n "$files" ] || return 0
    # shellcheck disable=SC2086
    cat $files | awk '/ mission server /{buf=""} {buf=buf "\n" $0} END{print buf}'
}
sb=""
for _ in $(seq 1 30); do
    sb=$(srvlog "$R/var/lib/bb_mission" | grep 'student sandbox:' | tail -1)
    [ -n "$sb" ] && break
    sleep 1
done
say "BBM_SANDBOX ${sb:-no line in the server log yet}"
say "BBM_UNITS server=$(systemctl is-active bb-mission.service) door=$(systemctl is-active bb-mission-student.socket) enabled=$(systemctl is-enabled bb-mission.service 2> /dev/null)"
case "$sb" in
    *"student sandbox: OK"*)
        say "BBM_INSTALL_DONE $STAMP"
        exit 0 ;;
esac
say "BBM_INSTALL_DONE_SANDBOX_NOT_OK $STAMP"
exit 7
