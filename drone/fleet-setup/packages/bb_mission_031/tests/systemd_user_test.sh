#!/bin/bash
# PC only (WSL with systemd): the sandbox pieces under a REAL systemd, as transient units of the
# user manager (nothing is installed, no settings change; the units are gone when this ends).
# What it can show: PrivateNetwork / RestrictAddressFamilies / NoNewPrivileges are seen by
# student_host.py exactly as the verdict expects, and a socket-activated host carries a program.
# What it cannot show on a PC without root: DynamicUser (another user) -- so the real verdict
# must still say "same user" here, and only that.
cd "$(dirname "$0")" || exit 1
export PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8
TESTS="$(pwd)"
PKG="$(cd .. && pwd)/payload/opt/bb_mission"
HOST="$PKG/bb_mission/student_host.py"
fail=0
say() { echo "$*"; }
check() { if [ "$1" = 0 ]; then say "PASS  $2"; else say "FAIL  $2"; fail=1; fi; }

# a port that listens on 127.0.0.1 (the control)
python3 -B "$TESTS/systemd_helpers.py" listen > "/tmp/bbm_port_$$" &
LPID=$!
sleep 0.7
PORT=$(cat "/tmp/bbm_port_$$")
U="bbm-test-$$"
SOCK="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/$U.sock"
UDIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/systemd/user"      # runtime units: gone at logout, nothing persistent
cleanup() {
    systemctl --user stop "$U.socket" 2>/dev/null
    rm -f "$UDIR/$U.socket" "$UDIR/$U@.service"
    systemctl --user daemon-reload 2>/dev/null
    kill "$LPID" 2>/dev/null
    rm -f "/tmp/bbm_port_$$"
}
trap cleanup EXIT

say "== 1. control, outside any sandbox"
out=$(python3 -I -B "$HOST" --selftest "$PORT"); say "$out"
echo "$out" | python3 -B "$TESTS/systemd_helpers.py" expect outside
check $? "outside: the port answers and there are network interfaces"

say "== 2. inside PrivateNetwork (systemd-run --user)"
out=$(systemd-run --user --pipe --wait --collect --quiet -p PrivateNetwork=yes -p NoNewPrivileges=yes python3 -I -B "$HOST" --selftest "$PORT" 2>&1); say "$out"
echo "$out" | tail -1 | python3 -B "$TESTS/systemd_helpers.py" expect private_network
check $? "PrivateNetwork: only lo, the connect fails, NoNewPrivs 1"

say "== 3. the same plus other restrictions of the unit file (no socket() at all is tested in 4, from the unit file itself)"
out=$(systemd-run --user --pipe --wait --collect --quiet -p PrivateNetwork=yes -p NoNewPrivileges=yes -p SystemCallArchitectures=native -p LockPersonality=yes -p RestrictRealtime=yes -p RestrictSUIDSGID=yes -p ProtectSystem=strict -p ProtectHome=read-only -p PrivateTmp=yes -p UMask=0077 python3 -I -B "$HOST" --selftest "$PORT" 2>&1); say "$out"
echo "$out" | tail -1 | python3 -B "$TESTS/systemd_helpers.py" expect restricted
check $? "with the restrictions Python still starts and sees no network"

say "== 4. socket activation (Accept=yes), the real verdict and a program through the door"
# The package's own two unit files, changed only where a user manager cannot follow: the socket
# path, the path of student_host.py, no SocketUser/SocketGroup, and the settings in $DROP
# (they need root: DynamicUser and the cgroup / device ones). Everything else is exercised.
DROP='DynamicUser|IPAddressDeny|PrivateDevices|MemoryMax|TasksMax|CPUWeight|ProtectKernelLogs|ProtectClock|ProtectKernelModules|ProtectKernelTunables|ProtectControlGroups|ProtectHostname|ProtectProc'
mkdir -p "$UDIR"
sed -e "s|^ListenStream=.*|ListenStream=$SOCK|" -e '/^SocketUser=/d' -e '/^SocketGroup=/d' ../payload/systemd/bb-mission-student.socket > "$UDIR/$U.socket"
sed -E -e "s|^ExecStart=.*|ExecStart=/usr/bin/python3 -I -B \"$HOST\"|" -e "/^($DROP)=/d" '../payload/systemd/bb-mission-student@.service' > "$UDIR/$U@.service"
say "   settings of the unit file exercised here: $(grep -cE '^[A-Z][A-Za-z]+=' "$UDIR/$U@.service") of $(grep -cE '^[A-Z][A-Za-z]+=' '../payload/systemd/bb-mission-student@.service'); left out (need root): $DROP"
systemctl --user daemon-reload && systemctl --user start "$U.socket"
check $? "the package's socket unit started (user manager, runtime copy)"
sleep 0.5
python3 -B "$TESTS/systemd_helpers.py" probe "$PKG" "$SOCK" "$PORT"
check $? "real systemd host: the only complaint left on a PC is 'same user' (DynamicUser needs root)"
python3 -B "$TESTS/systemd_helpers.py" fly "$PKG" "$SOCK" "$PORT"
check $? "through systemd: the strict proxy flies nothing; the relay carries a whole flight"
sleep 1
n=$(systemctl --user list-units --no-legend "$U@*.service" 2>/dev/null | grep -c ' running ')
check "$n" "no sandbox instance left running ($n)"
journalctl --user --no-pager --since "-2min" 2>/dev/null | grep "$U" | grep -iE 'fail|error|invalid|unknown|ignor' | cut -c1-220 | sed 's/^/   journal: /'

say "== 5. unit files: systemd-analyze verify"
T=$(mktemp -d); cp ../payload/systemd/* "$T"/; cp "$T/bb-mission-student@.service" "$T/bb-mission-student@x.service"
systemd-analyze verify --man=no "$T/bb-mission.service" "$T/bb-mission-student.socket" "$T/bb-mission-student@x.service" > "$T/verify.txt" 2>&1
sed 's/^/   /' "$T/verify.txt"
grep -iE 'unknown (key|lvalue|section)|failed to parse|invalid|ignoring' "$T/verify.txt" > "$T/bad.txt"
[ ! -s "$T/bad.txt" ]; check $? "no unknown or invalid setting in the unit files"
rm -rf "$T"
say "$(systemctl --version | head -1)"
if [ $fail = 0 ]; then say "ALL PASS"; else say "SOME FAILED"; fi
exit $fail
