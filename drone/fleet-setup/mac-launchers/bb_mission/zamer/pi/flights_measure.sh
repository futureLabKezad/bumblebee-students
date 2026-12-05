#!/bin/bash
# READ ONLY. Measurement for the "flight records" work (bb_mission 0.3.0), drone bumblebee-e6b1 only. 30.11.2026.
# Run by 80_zamer_poletov.cmd through "ssh ... bash -s". No sudo, no service touched, no file of the drone changed,
# no PX4 parameter written, nothing armed, no mode set.
# Shows: free space, the size of the mission runs on the Pi, what MAVROS offers for reading PX4 log files, and --
# ONLY when the vehicle is known to be DISARMED -- the list of PX4 log files on the flight controller's card
# (MAVLink FTP "list") and how fast one OLD log file can be read (at most 256 KB are read, nothing is written).
# What it leaves on the drone: the ROS log file of its own short-lived node under ~/.ros/log (as the other
# READ ONLY launchers of this project).
echo "FM_HOST $(hostname) $(date -Is) uptime_s=$(cut -d' ' -f1 /proc/uptime)"
echo "FM_LOAD $(cat /proc/loadavg)"
free -m | awk 'NR==2{print "FM_MEM total_mb=" $2 " available_mb=" $7}'
df -B1 --output=source,size,used,avail,target / /var/lib/bb_mission 2> /dev/null | sed 's/^/FM_DF /'
R=/var/lib/bb_mission/runs
if [ -d "$R" ]; then
    echo "FM_RUNS count=$(ls -1 "$R" | wc -l) total_bytes=$(du -sb "$R" 2> /dev/null | cut -f1)"
    for d in $(ls -1t "$R" | head -20); do
        echo "FM_RUN $d bytes=$(du -sb "$R/$d" 2> /dev/null | cut -f1) events_bytes=$(stat -c %s "$R/$d/events.jsonl" 2> /dev/null) stderr_bytes=$(stat -c %s "$R/$d/stderr.txt" 2> /dev/null) files=$(ls -1 "$R/$d" | tr '\n' ',')"
    done
else
    echo "FM_RUNS none ($R is not there)"
fi
du -sb /var/lib/bb_mission/* 2> /dev/null | sed 's/^/FM_DU /'
echo "FM_SERVER $(grep -h '__version__' /opt/bb_mission/bb_mission/__init__.py 2> /dev/null | head -1)"
echo "FM_ROS_ENV $(tr '\n' ' ' < /etc/bumblebee/ros.env 2> /dev/null) stack_domain=$(cut -d' ' -f1 /run/bumblebee-stack/domain 2> /dev/null)"
(
[ -f /etc/profile.d/bumblebee-ros.sh ] && . /etc/profile.d/bumblebee-ros.sh
. /opt/ros/jazzy/setup.bash
timeout 150 python3 - << 'PY'
import sys
import time

MAX_READ = 256 * 1024
CHUNK = 32 * 1024


def out(s):
    print(s, flush=True)


try:
    import rclpy
    from rclpy.qos import QoSProfile, QoSReliabilityPolicy, QoSHistoryPolicy
    from mavros_msgs.msg import State
    from mavros_msgs.srv import FileClose, FileList, FileOpen, FileRead
    from rcl_interfaces.srv import GetParameters
except Exception as e:
    out('FM_ROS import failed: %r' % (e,))
    sys.exit(0)

rclpy.init()
node = rclpy.create_node('flights_measure')
state = {}


def on_state(m):
    state['armed'], state['connected'], state['mode'] = bool(m.armed), bool(m.connected), str(m.mode)


for rel in (QoSReliabilityPolicy.BEST_EFFORT, QoSReliabilityPolicy.RELIABLE):
    node.create_subscription(State, '/mavros/state', on_state,
                             QoSProfile(reliability=rel, history=QoSHistoryPolicy.KEEP_LAST, depth=1))
t0 = time.monotonic()
while 'armed' not in state and time.monotonic() - t0 < 8.0:
    rclpy.spin_once(node, timeout_sec=0.2)
out('FM_STATE %s' % (state or 'no /mavros/state message in 8 s'))

names = sorted(n for n, _t in node.get_service_names_and_types())
out('FM_NODES %s' % ' '.join(sorted('%s%s' % (ns.rstrip('/') + '/', n) for n, ns in node.get_node_names_and_namespaces())))
out('FM_FTP_SERVICES %s' % (' '.join(n for n in names if '/ftp/' in n) or 'none'))
out('FM_LOG_SERVICES %s' % (' '.join(n for n in names if 'log' in n.lower() and '/ftp/' not in n) or 'none'))
out('FM_LOG_TOPICS %s' % (' '.join(n for n, _t in node.get_topic_names_and_types() if 'log' in n.lower()) or 'none'))


def call(cli_type, name, req, timeout):
    cli = node.create_client(cli_type, name)
    if not cli.wait_for_service(timeout_sec=3.0):
        return None, 'no service %s' % name
    fut = cli.call_async(req)
    rclpy.spin_until_future_complete(node, fut, timeout_sec=timeout)
    if not fut.done():
        return None, 'no answer from %s in %.0f s' % (name, timeout)
    return fut.result(), None


# PX4 logging parameters: a READ of three values (rcl_interfaces GetParameters), nothing is set
for pnode in ('/mavros/param',):
    res, err = call(GetParameters, pnode + '/get_parameters', GetParameters.Request(names=['SDLOG_MODE', 'SDLOG_PROFILE', 'SDLOG_DIRS_MAX']), 8.0)
    if err:
        out('FM_PX4_PARAMS %s' % err)
    else:
        vals = [(v.integer_value if v.type == 2 else v.double_value if v.type == 3 else 'type%d' % v.type) for v in res.values]
        out('FM_PX4_PARAMS SDLOG_MODE=%s SDLOG_PROFILE=%s SDLOG_DIRS_MAX=%s' % tuple(vals + ['?'] * (3 - len(vals))))

have_ftp = all(('/mavros/ftp/' + s) in names for s in ('list', 'open', 'read', 'close'))
if not have_ftp:
    out('FM_FTP skipped: MAVROS has no ftp services here')
elif state.get('armed') is not False:
    out('FM_FTP skipped: the vehicle is not known to be disarmed (armed=%r)' % (state.get('armed'),))
else:
    def ls(path):
        res, err = call(FileList, '/mavros/ftp/list', FileList.Request(dir_path=path), 15.0)
        if err or not res.success:
            out('FM_FTP_LIST %s failed: %s' % (path, err or 'errno %d' % res.r_errno))
            return []
        return [(e.name, int(e.type), int(e.size)) for e in res.list]

    files = []
    top = ls('/fs/microsd/log')
    dirs = sorted(n for n, t, _s in top if t == 1 and n not in ('.', '..'))
    out('FM_FTP_LOG_DIRS count=%d last=%s' % (len(dirs), ' '.join(dirs[-6:])))
    for d in dirs[-3:]:
        for n, t, s in sorted(ls('/fs/microsd/log/' + d)):
            if t == 0:
                files.append(('/fs/microsd/log/%s/%s' % (d, n), s))
                out('FM_FTP_FILE /fs/microsd/log/%s/%s bytes=%d' % (d, n, s))
    out('FM_FTP_FILES_IN_LAST_3_DIRS count=%d bytes=%d' % (len(files), sum(s for _p, s in files)))
    # speed: an OLD file only (never the newest: the logger may still be writing it)
    old = [f for f in files[:-1] if f[0].endswith('.ulg') and f[1] > 0]
    if not old:
        out('FM_FTP_SPEED skipped: no older .ulg file to read')
    else:
        path, size = old[-1]
        res, err = call(FileOpen, '/mavros/ftp/open', FileOpen.Request(file_path=path, mode=0), 8.0)
        if err or not res.success:
            out('FM_FTP_SPEED open %s failed: %s' % (path, err or 'errno %d' % res.r_errno))
        else:
            got, t1, why = 0, time.monotonic(), 'ok'
            try:
                while got < min(MAX_READ, size):
                    n = min(CHUNK, size - got, MAX_READ - got)
                    res, err = call(FileRead, '/mavros/ftp/read', FileRead.Request(file_path=path, offset=got, size=n), 60.0)
                    if err or not res.success:
                        why = err or 'errno %d' % res.r_errno
                        break
                    if not len(res.data):
                        why = 'empty answer'
                        break
                    got += len(res.data)
            finally:
                dt = time.monotonic() - t1
                cres, cerr = call(FileClose, '/mavros/ftp/close', FileClose.Request(file_path=path), 8.0)
                out('FM_FTP_SPEED file=%s size=%d read_bytes=%d seconds=%.2f bytes_per_s=%.0f result=%s close=%s'
                    % (path, size, got, dt, got / dt if dt > 0 else 0, why, cerr or ('ok' if cres.success else 'errno %d' % cres.r_errno)))
node.destroy_node()
rclpy.shutdown()
PY
echo "FM_PY_EXIT $?"
) < /dev/null 2>&1 | grep -a -E '^FM_|Traceback|Error' | cut -c1-600
echo "FM_DONE"
