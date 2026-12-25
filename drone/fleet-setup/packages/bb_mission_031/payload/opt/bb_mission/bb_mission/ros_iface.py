"""The ROS side of the mission server (17.11.2026).

FakeRos  -- PC tests and the local demo: an FCU state you set, a "detector" that
            answers like the patched aruco_detect (detector_reload.decide).
RealRos  -- on the drone: publishes the active map on /aruco_map/map
            (aruco_pose/MarkerArray, RELIABLE + TRANSIENT_LOCAL depth 1 = latched,
            so a respawned detector gets it again), reads /mavros/state and
            /aruco_detect/map_status. NOT run on the PC: in WSL it would share the
            ROS graph with the Simulator's Gazebo runs.
"""
import json
import math
import threading
import time

from . import detector_reload


def rows_of(mp):
    return [(m['id'], float(m['length']), float(m['x']), float(m['y']), float(m['rot_z'])) for m in mp['markers']]


class FakeRos:
    """stale=True imitates /mavros/state that stopped arriving."""

    def __init__(self, armed=False, connected=True, detector_answers=True, stale=False, ready=True):
        self.fcu = {'connected': connected, 'armed': armed, 'mode': 'STABILIZED'}
        self.ready = ready                # False = a detector WITHOUT the «map on the fly» patch
        self.stale = stale
        self.detector_answers = detector_answers
        self.status = None
        self.published = []
        # 0.3.0, the flight controller's card as MAVROS shows it (tests): None = MAVROS has no file service;
        # else {directory: [(name, is_dir, size)], file path: bytes}
        self.ftp_fs = None
        self.ftp_calls = []
        self.ftp_read_hook = None         # tests: called before every read (may change the vehicle, may raise)

    def fcu_state(self):
        st = dict(self.fcu)
        st['age'] = 99.0 if self.stale else 0.0
        return st

    def set_fcu(self, **kw):
        self.fcu.update(kw)

    def publish_map(self, mp):
        self.published.append(mp)
        if self.detector_answers:
            _, self.status = detector_reload.decide(rows_of(mp), mp.get('z', -0.32), self.fcu['armed'])
            self.status['stamp'] = time.time()

    def detector_ready(self):
        return self.ready

    def ftp_available(self):
        return self.ftp_fs is not None

    def ftp_list(self, path):
        self.ftp_calls.append(('list', path))
        got = (self.ftp_fs or {}).get(path)
        return list(got) if isinstance(got, list) else None

    def ftp_open(self, path):
        self.ftp_calls.append(('open', path))
        return isinstance((self.ftp_fs or {}).get(path), (bytes, bytearray))

    def ftp_read(self, path, offset, size):
        self.ftp_calls.append(('read', path, offset, size))
        if self.ftp_read_hook:
            self.ftp_read_hook(path, offset, size)
        data = (self.ftp_fs or {}).get(path)
        return bytes(data[offset:offset + size]) if isinstance(data, (bytes, bytearray)) else None

    def ftp_close(self, path):
        self.ftp_calls.append(('close', path))
        return True

    def detector_status(self):
        return self.status if self.ready else None


class RealRos:          # pragma: no cover -- runs only on the drone
    def __init__(self):
        import rclpy
        from rclpy.node import Node
        from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
        from mavros_msgs.msg import State
        from std_msgs.msg import String
        from aruco_pose.msg import MarkerArray
        self._MarkerArray = MarkerArray
        if not rclpy.ok():
            rclpy.init()
        self.node = Node('bb_mission_server')
        latched = QoSProfile(reliability=QoSReliabilityPolicy.RELIABLE, history=QoSHistoryPolicy.KEEP_LAST,
                             depth=1, durability=QoSDurabilityPolicy.TRANSIENT_LOCAL)
        self.pub = self.node.create_publisher(MarkerArray, '/aruco_map/map', latched)
        self._fcu = None
        self._status = None
        self.node.create_subscription(State, '/mavros/state', self._on_state, latched)
        self.node.create_subscription(String, '/aruco_detect/map_status', self._on_status, latched)
        self._spin = threading.Thread(target=rclpy.spin, args=(self.node,), daemon=True)
        self._spin.start()

    def close(self):
        """0.3.1 (audit 15.12, B-12): every stop of the service ended in 'terminate called without an active
        exception' (core-dump): the process left with rclpy still spinning in a daemon thread. Never raises."""
        # the order of drone.py _shutdown (Round-2 lesson): stop the executor first, join the spin thread, then
        # rclpy.shutdown, the node last -- destroy_node under a running spin raced the executor
        try:
            import rclpy
        except BaseException:
            return
        for step in (lambda: rclpy.get_global_executor().shutdown(timeout_sec=2.0),
                     lambda: self._spin.join(2.0),
                     lambda: rclpy.shutdown() if rclpy.ok() else None,
                     lambda: self.node.destroy_node()):
            try:
                step()
            except BaseException:
                pass

    def _on_state(self, msg):
        self._fcu = {'connected': bool(msg.connected), 'armed': bool(msg.armed), 'mode': str(msg.mode), 'stamp': time.monotonic()}

    def _on_status(self, msg):
        try:
            self._status = json.loads(msg.data)
        except ValueError:
            self._status = {'accepted': False, 'reason': 'unreadable detector answer'}

    def fcu_state(self):
        if self._fcu is None:
            return {'connected': False, 'armed': None, 'mode': '', 'age': float('inf')}
        st = dict(self._fcu)
        st['age'] = time.monotonic() - st.pop('stamp')
        return st

    def publish_map(self, mp):
        from aruco_pose.msg import Marker
        msg = self._MarkerArray()
        msg.header.frame_id = 'aruco_map'
        z = float(mp.get('z', -0.32))
        for i, length, x, y, rz in rows_of(mp):
            m = Marker()
            m.id = int(i)
            m.length = float(length)
            m.pose.position.x, m.pose.position.y, m.pose.position.z = x, y, z
            m.pose.orientation.z = math.sin(rz / 2.0)
            m.pose.orientation.w = math.cos(rz / 2.0)
            msg.markers.append(m)
        self.pub.publish(msg)

    def detector_ready(self):
        """True if a detector that can ANSWER is running: somebody publishes /aruco_detect/map_status.
        The stock detector (r2j, V1.1) does not, but it would silently take any map from
        /aruco_map/map, also in flight -- so nothing is published while this is False."""
        return self.node.count_publishers('/aruco_detect/map_status') > 0

    def detector_status(self):
        if not self.detector_ready():       # the detector is gone: its last answer says nothing about now
            self._status = None
        return self._status

    # --- 0.3.0: the PX4 log through MAVROS' file services (MAVLink FTP). READ ONLY: list, open for reading,
    # read, close -- the write / remove / mkdir / truncate services of MAVROS are never called.
    FTP = '/mavros/ftp/'

    def _ftp_clients(self):
        if getattr(self, '_ftp', None) is None:
            from mavros_msgs.srv import FileClose, FileList, FileOpen, FileRead
            self._ftp_types = {'list': FileList, 'open': FileOpen, 'read': FileRead, 'close': FileClose}
            self._ftp = {k: self.node.create_client(t, self.FTP + k) for k, t in self._ftp_types.items()}
        return self._ftp

    def _ftp_call(self, what, timeout, **fields):
        cli = self._ftp_clients()[what]
        if not cli.service_is_ready():
            return None
        done = threading.Event()
        fut = cli.call_async(self._ftp_types[what].Request(**fields))
        fut.add_done_callback(lambda _f: done.set())
        if not done.wait(timeout):               # the spin thread of this node completes the future
            fut.cancel()
            return None
        try:
            res = fut.result()
        except Exception:
            return None
        return res if res is not None and res.success else None

    def ftp_available(self):
        try:
            return all(c.service_is_ready() for c in self._ftp_clients().values())
        except Exception:
            return False

    def ftp_list(self, path):
        res = self._ftp_call('list', 15.0, dir_path=path)
        return None if res is None else [(str(e.name), int(e.type) == 1, int(e.size)) for e in res.list]

    def ftp_open(self, path):
        return self._ftp_call('open', 8.0, file_path=path, mode=0) is not None       # mode 0 = read

    def ftp_read(self, path, offset, size):
        res = self._ftp_call('read', 60.0, file_path=path, offset=int(offset), size=int(size))
        return None if res is None else bytes(res.data)

    def ftp_close(self, path):
        return self._ftp_call('close', 8.0, file_path=path) is not None
