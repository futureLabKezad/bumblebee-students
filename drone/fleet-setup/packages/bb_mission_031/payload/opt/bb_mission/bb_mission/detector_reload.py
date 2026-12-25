"""What aruco_detect.py needs for a map change on the fly (plan step 6), 17.11.2026.

The r2j detector already replaces its map when a MarkerArray arrives on
/aruco_map/map (_map_cb, TRANSIENT_LOCAL). Missing, per the plan:
  (a) a reply "map <sha>, N markers, accepted" -> /aruco_detect/map_status (std_msgs/String, JSON, latched);
  (b) a reset of the pose state after the change (yaw lock, single-marker streak,
      last tvecs, smoothing, velocity gate), so nothing from the old map leaks in;
  (c) no change while the drone is armed;
  (d) a check of the content (ids unique, numbers finite, sides in range).
This module is that logic WITHOUT ROS, so it is tested on the PC. The patch
for the detector (patches/aruco_detect_map_reload_r2j.diff) calls it. The patch is
made against r2j; it must be moved onto the detector version Simulator accepts
after c6_fix before it goes anywhere.

sha: the same canonical text as bbmap.map_sha, so the GCS compares one number.
"""
import hashlib
import math

# detector state attributes reset on a map change (r2j aruco_detect.py __init__)
RESET_ATTRS = {
    '_yaw_world': None, '_yaw_world_locked': False, '_yaw_world_lock_start': None,
    '_yaw_lock_via_single': False, '_last_pub_pos': None, '_last_pub_t': None,
    '_outlier_count': 0, '_pause_until': 0.0, '_pose_smooth_pos': None, '_pose_smooth_q': None,
}
RESET_CLEAR = ('_yaw_single_samples', '_single_streak_pos', '_single_streak_t', '_last_marker_tvec')


def _f(v, d):
    s = '%.*f' % (d, v)
    return s[1:] if s.startswith('-') and float(s) == 0.0 else s


def yaw_of(qx, qy, qz, qw):
    return math.atan2(2.0 * (qw * qz + qx * qy), 1.0 - 2.0 * (qy * qy + qz * qz))


def canonical_sha(rows, z):
    """rows: [(id, length, x, y, rot_z)] in message order; same text as bbmap.canonical_lines."""
    lines = []
    for i, length, x, y, rz in rows:
        rz = math.atan2(math.sin(rz), math.cos(rz))
        if rz <= -math.pi:
            rz = math.pi
        lines.append('%d\t%s\t%s\t%s\t%s\t%s\t0.000\t0.000' % (i, _f(length, 3), _f(x, 3), _f(y, 3), _f(z, 3), _f(rz, 4)))
    return hashlib.sha256(('\n'.join(lines) + '\n').encode('ascii')).hexdigest()


def check_rows(rows):
    """Problems of a received map (list of str); empty = fine."""
    errs = []
    if not rows:
        errs.append('empty map')
    if len(rows) > 100:
        errs.append('more than 100 markers')
    seen = set()
    for i, length, x, y, rz in rows:
        if i in seen:
            errs.append('marker %d twice' % i)
        seen.add(i)
        if not all(math.isfinite(v) for v in (length, x, y, rz)):
            errs.append('marker %d: not a number' % i)
        elif not 0.03 <= length <= 1.0:
            errs.append('marker %d: side %.3f' % (i, length))
    return errs


def decide(rows, z, armed):
    """-> (accept, status dict for /aruco_detect/map_status)."""
    if armed:
        return False, {'accepted': False, 'reason': 'the drone is armed: the map is not changed in flight'}
    errs = check_rows(rows)
    if errs:
        return False, {'accepted': False, 'reason': '; '.join(errs[:5])}
    return True, {'accepted': True, 'sha': canonical_sha(rows, z), 'n': len(rows), 'ids': sorted(r[0] for r in rows)}


def reset_state(node):
    """Forget everything learnt from the old map (call after the map is replaced)."""
    for k, v in RESET_ATTRS.items():
        if hasattr(node, k):
            setattr(node, k, v)
    for k in RESET_CLEAR:
        obj = getattr(node, k, None)
        if obj is not None and hasattr(obj, 'clear'):
            obj.clear()
