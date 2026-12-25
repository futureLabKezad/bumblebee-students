// ---------- real ArUco markers (11.12.2026): DICT_4X4_100, the dictionary of the drone's detector
// (drone/ros2_ws/src/bumblebee/launch/aruco.launch.py: 'dictionary': 1). Bits from OpenCV 4.10 generateImageMarker
// (gcs_sim_shmel_20261211/model/aruco_4x4_100.json): bit r*4+c = 1 -> white cell at row r, column c of the 4x4 inside.
// The marker frame is OpenCV's: image right = local +x (the map rot_z direction), image up = local +y.
const ARUCO_4X4_100 = [19629, 23024, 46284, 25241, 31018, 45982, 29817, 20259, 23423, 27379, 35231, 58760, 60784, 61524, 36132, 31844, 42594, 102, 31286, 62830, 53601, 54285, 43827, 16827, 57983, 36393, 10037, 10917, 50308, 63020, 43042, 19946, 62329, 54031, 29968, 38032, 44568, 65312, 28592, 23096, 6376, 5204, 12620, 19740, 5924, 55156, 64692, 9938, 29706, 51210, 10634, 5802, 33466, 59898, 32790, 58902, 9350, 38790, 18646, 42998, 64486, 55422, 1281, 8897, 17873, 24265, 13857, 21665, 14753, 37177, 34297, 16093, 8253, 55917, 5117, 54765, 63571, 18067, 6811, 43979, 6451, 1507, 60579, 47767, 42143, 56799, 21623, 45807, 44716, 46417, 59502, 62288, 53856, 33716, 7058, 12226, 27890, 52210, 10134, 58126];
// white cells of marker m as quads [[x, y] x4] on the floor; null if the ID is not in the dictionary
function arucoCells(m) {
  const id = m.id; if (!Number.isInteger(id) || id < 0 || id >= ARUCO_4X4_100.length) return null;
  const bits = ARUCO_4X4_100[id], L = m.length, k = L / 6, c = Math.cos(m.rot_z), s = Math.sin(m.rot_z), out = [];
  const W = (lx, ly) => [m.x + c * lx - s * ly, m.y + s * lx + c * ly];
  for (let r = 0; r < 4; r++) for (let q = 0; q < 4; q++) {
    if (!(bits >> (r * 4 + q) & 1)) continue;
    const x0 = -L / 2 + (q + 1) * k, y0 = L / 2 - (r + 1) * k;            // top-left of the cell (row r down from the top)
    out.push([W(x0, y0), W(x0 + k, y0), W(x0 + k, y0 - k), W(x0, y0 - k)]);
  }
  return out;
}
