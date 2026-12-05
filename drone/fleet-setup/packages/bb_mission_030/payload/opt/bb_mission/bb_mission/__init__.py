"""bb_mission -- drone-side part of the GCS Flight section (plan steps 6 and 9).

0.1.0 (17.11.2026) step 6, PC only.  0.2.0 (23.11.2026) the package for drone bumblebee-2503:
English messages, the student sandbox (sandbox.py), journals for the analysis after a flight.
Tested on the PC only, against a fake drone. Installing it on a drone is a separate «да» of
the owner (CLAUDE.md rules 2, 5, 12).

    bbmap, codecheck   exact copies of flight_module/bbflight (tests check the bytes)
    guards             layer 3: limits checked on every command (field, height, speed, time, vision)
    student_drone      the `drone` module a student program gets: only STUDENT_API names
    backends           RealBackend (over r2j drone.py) and FakeBackend (PC demo/tests)
    broker             the trusted process of ONE run: drone.py + guards; prints JSON lines
    student_stub       the student program's process (only JSON requests leave it)
    sandbox, student_host, student_proxy   the same process behind a systemd sandbox (the drone)
    mission_runner     starts/stops that process with CPU and wall-time limits
    map_store          keeps maps on disk by sha, the active map, never deletes
    ros_iface          FakeRos (PC) and RealRos (rclpy: /aruco_map/map, /mavros/state)
    detector_reload    the logic the detector needs for a map change on the fly
    mission_server     HTTP API: /api/map, /api/map/status, /api/mission/check|start|stop|status,
                       /api/flights, /api/flights/manifest|file|received (0.3.0)
    flights            0.3.0: flight records -- one folder per flight, manifest with sha256, the GCS pulls them
"""
__version__ = '0.3.0'
