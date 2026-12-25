#!/usr/bin/env python3
"""PC only: the ROS side of the mission server (ros_iface.RealRos + Mission) with REAL ROS 2 nodes
and messages. Run by ros_isolated_test.sh in a ROS domain of its own (97, localhost only): no
Gazebo, no PX4, no simulator, nothing of the Simulator's graph is seen or touched.

Stand-ins, each its own process:
    fcu               publishes /mavros/state like MAVROS (RELIABLE + TRANSIENT_LOCAL); armed from a file
    stock_detector    subscribes /aruco_map/map exactly like the V1.1 detector (aruco_detect.py 512-520)
                      and, like it, takes whatever comes and answers nothing; counts the messages
    patched_detector  the same plus the answer on /aruco_detect/map_status (detector_reload.decide)

What it proves on a PC: QoS of all three topics match; the map's sha survives the real message
(float32, quaternion); the server gives NO map to a detector that cannot answer, none while
armed, and gives the active map after its own restart only when both are fine.
"""
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'payload', 'opt', 'bb_mission'))


def latched():
    from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
    return QoSProfile(reliability=QoSReliabilityPolicy.RELIABLE, history=QoSHistoryPolicy.KEEP_LAST, depth=1,
                      durability=QoSDurabilityPolicy.TRANSIENT_LOCAL)


def role_fcu(flag):
    import rclpy
    from mavros_msgs.msg import State
    rclpy.init()
    node = rclpy.create_node('fake_mavros')
    pub = node.create_publisher(State, '/mavros/state', latched())

    def tick():
        msg = State()
        msg.connected = True
        with open(flag) as f:
            msg.armed = f.read().strip() == 'true'
        msg.mode = 'STABILIZED'
        pub.publish(msg)
    node.create_timer(0.5, tick)
    rclpy.spin(node)


def role_detector(count_file, patched):
    import rclpy
    from aruco_pose.msg import MarkerArray
    from mavros_msgs.msg import State
    from std_msgs.msg import String
    from bb_mission import detector_reload
    rclpy.init()
    node = rclpy.create_node('aruco_detect')
    state = {'armed': None, 'n': 0}
    known = count_file + '.state'
    pub = node.create_publisher(String, '/aruco_detect/map_status', latched()) if patched else None
    def on_state(m):
        state['armed'] = bool(m.armed)
        if not os.path.exists(known):
            with open(known, 'w') as f:
                f.write('1')
    node.create_subscription(State, '/mavros/state', on_state, latched())

    def put_count():
        with open(count_file + '.tmp', 'w') as f:
            f.write(str(state['n']))
        os.replace(count_file + '.tmp', count_file)       # never a half-written number for the reader

    def on_map(msg):
        state['n'] += 1
        put_count()
        if pub is None:
            return                                   # the stock detector: takes it, says nothing
        rows = [(m.id, float(m.length), m.pose.position.x, m.pose.position.y,
                 detector_reload.yaw_of(m.pose.orientation.x, m.pose.orientation.y, m.pose.orientation.z, m.pose.orientation.w))
                for m in msg.markers]
        z = msg.markers[0].pose.position.z if msg.markers else 0.0
        _ok, status = detector_reload.decide(rows, z, state['armed'] is not False)
        out = String()
        out.data = json.dumps(status)
        pub.publish(out)
    put_count()
    node.create_subscription(MarkerArray, '/aruco_map/map', on_map, latched())
    rclpy.spin(node)


class Runner:
    def running(self):
        return False


def main():
    from common import MAP_JSON
    from bb_mission.map_store import MapStore
    from bb_mission.mission_server import Mission
    from bb_mission.ros_iface import RealRos
    tmp = tempfile.mkdtemp(prefix='bbros_')
    flag = os.path.join(tmp, 'armed')
    procs, fail = [], [0]

    def check(ok, text):
        print(('PASS  ' if ok else 'FAIL  ') + text, flush=True)
        if not ok:
            fail[0] = 1

    def spawn(role, *args):
        p = subprocess.Popen([sys.executable, '-B', os.path.abspath(__file__), role] + list(args), stderr=subprocess.DEVNULL)
        procs.append(p)
        return p

    def stop(p):
        p.terminate()
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()

    def wait(cond, seconds=12.0):
        t0 = time.monotonic()
        while time.monotonic() - t0 < seconds:
            if cond():
                return True
            time.sleep(0.1)
        return False

    def arm(value):
        with open(flag, 'w') as f:
            f.write('true' if value else 'false')

    def count(path):
        try:
            with open(path) as f:
                return int(f.read() or 0)
        except (OSError, ValueError):
            return -1

    arm(False)
    try:
        ros = RealRos()
        others = [n for n in ros.node.get_node_names() if n != 'bb_mission_server']
        time.sleep(2.0)
        others = [n for n in ros.node.get_node_names() if n != 'bb_mission_server']
        if others:
            print('SKIP  ROS domain %s is not empty (%s): not touching it' % (os.environ.get('ROS_DOMAIN_ID'), others))
            return 2
        store = MapStore(os.path.join(tmp, 'data'))
        mission = Mission(store, ros, Runner(), detector_wait_s=5.0)
        mp = json.loads(MAP_JSON)

        spawn('fcu', flag)
        check(wait(lambda: ros.fcu_state().get('connected') and ros.fcu_state()['age'] < 3.0 and ros.fcu_state()['armed'] is False),
              '/mavros/state arrives (QoS like MAVROS and drone.py r2j): connected, not armed, fresh')

        print('== a STOCK detector (no «map on the fly» patch): it would take any map and answer nothing')
        stock_n = os.path.join(tmp, 'stock.count')
        stock = spawn('stock_detector', stock_n)
        check(wait(lambda: count(stock_n) == 0), 'stock detector is up and listens on /aruco_map/map')
        time.sleep(1.0)
        check(ros.detector_ready() is False, 'the server sees that this detector cannot answer')
        code, reply = mission.put_map({'map': mp})
        check((code, reply.get('code')) == (503, 'no_detector'), 'map from the app: refused (%s %s)' % (code, reply.get('code')))
        check(store.active_record() is None, 'nothing was stored as the active map')
        store.put(__import__('bb_mission.bbmap', fromlist=['x']).from_json(MAP_JSON))     # as if a map was active before a restart
        mission.map_pending = True
        did = [mission.keep_map() for _ in range(3)]
        check(did == ['no_detector'] * 3, 'after a server restart the active map is NOT given to it (%s)' % did[0])
        time.sleep(1.5)
        check(count(stock_n) == 0, 'the stock detector received 0 map messages')
        stop(stock)
        procs.remove(stock)

        print('== a PATCHED detector (answers on /aruco_detect/map_status)')
        det_n = os.path.join(tmp, 'det.count')
        det = spawn('patched_detector', det_n)
        check(wait(lambda: ros.detector_ready()), 'the server sees a detector that can answer')
        wait(lambda: os.path.exists(det_n + '.state'))        # the stand-in refuses a map until it has heard /mavros/state
        check(mission.map_status()['confirmed'] is False, 'no answer yet: the active map is not confirmed')
        check(mission.keep_map() == 'published', 'the pending active map is given now (disarmed, detector can answer)')
        check(wait(lambda: mission.map_status()['confirmed']), 'the detector confirms the SAME sha, counted from the real message (float32, quaternion)')
        code, reply = mission.put_map({'map': mp})
        check(code == 200 and reply.get('accepted') is True and reply['sha'] == store.active_record()['sha'],
              'map from the app: accepted, sha %s' % str(reply.get('sha'))[:12])
        wait(lambda: count(det_n) >= 2)               # both maps (the kept one, the one from the app) have reached it
        n_before = count(det_n)

        print('== armed')
        arm(True)
        check(wait(lambda: ros.fcu_state()['armed'] is True), 'the server sees the drone armed')
        code, reply = mission.put_map({'map': mp})
        check((code, reply.get('code')) == (409, 'armed'), 'map from the app while armed: refused')
        mission.map_pending = True
        check(mission.keep_map() == 'wait', 'a restarted server does not give the map while armed')
        time.sleep(1.0)
        check(count(det_n) == n_before and n_before >= 2, 'the detector received no map message while armed (%d before, %d after)' % (n_before, count(det_n)))

        print('== the detector dies and comes back')
        stop(det)
        procs.remove(det)
        check(wait(lambda: not ros.detector_ready()), 'the server sees that the detector is gone')
        check(mission.map_status()['confirmed'] is False, 'its old answer no longer counts: not confirmed')
        arm(False)
        check(wait(lambda: ros.fcu_state()['armed'] is False), 'disarmed again')
        det_n2 = os.path.join(tmp, 'det2.count')
        spawn('patched_detector', det_n2)
        check(wait(lambda: ros.detector_ready()), 'a new detector is up')
        check(wait(lambda: count(det_n2) >= 1), 'a restarted detector receives the kept (latched) map by itself -- the step 6 design')
        wait(lambda: os.path.exists(det_n2 + '.state'))
        check(mission.keep_map() == 'published', 'the pending map is given (disarmed, detector can answer)')
        check(wait(lambda: mission.map_status()['confirmed']), 'and confirmed with the same sha')
        check(mission.keep_map() == 'idle', 'then nothing more is published')
    finally:
        for p in procs:
            stop(p)
    print('ALL PASS' if not fail[0] else 'SOME FAILED')
    return fail[0]


if __name__ == '__main__':
    if sys.argv[1:2] == ['fcu']:
        role_fcu(sys.argv[2])
    elif sys.argv[1:2] == ['stock_detector']:
        role_detector(sys.argv[2], False)
    elif sys.argv[1:2] == ['patched_detector']:
        role_detector(sys.argv[2], True)
    else:
        sys.path.insert(0, HERE)
        code = main()
        sys.stdout.flush()
        os._exit(code)                      # the spin thread of RealRos is a daemon; do not wait for it
