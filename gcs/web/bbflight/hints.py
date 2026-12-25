"""«How to fix» for every message of the code check and of the simulation (24.11.2026).

The messages themselves come from codecheck.py (the same file is on the drone) and from the
simulated drone; this module only adds advice, so the drone-side texts stay untouched.
Studio 1.5 (15.12.2026): advice for the differences from the drone found by the audit (D-xx).
fix_for(text) -> one or two plain sentences, '' when there is nothing useful to add.
"""
import difflib
import re

from .codecheck import STUDENT_API

# (pattern, advice). The first match wins; patterns are searched in the message text.
RULES = [
    # --- code check (layer 1) ---
    (r'syntax error', 'Look at this line and the one above it: a missing “:” after if/for/while/def/try, '
                      'a bracket or quote that is not closed, or a wrong indent (use 4 spaces).'),
    (r'^import .* is not allowed|^import from', 'Only four modules are available: import drone, time, math, random.'),
    (r'from \S+ import \*', 'Write “import drone” and then drone.takeoff(...), drone.fly_to(...).'),
    (r'is an internal function', 'Names that start with “_” are the insides of the module. Use the commands from the list.'),
    (r'drone\.\w+ is not allowed: (changes PX4|arms|changes the flight mode)',
     'The program never changes PX4 settings, arms or switches modes itself: use takeoff, fly_to, land; the guards do the rest.'),
    (r'drone\.\w+ is not allowed', 'This command is not for flight programs. Use fly_to / fly_to_marker / move instead.'),
    (r'cannot be changed or deleted|cannot be replaced', 'Do not assign to drone or its commands; just call them: drone.hover(2).'),
    (r'with an underscore', 'Rename it without the leading “_”: such names are blocked because they reach into Python’s insides.'),
    (r'drone can only be used as', 'Call commands directly, e.g. drone.takeoff(height=0.9); do not keep drone in a variable or pass it on.'),
    (r'"except BaseException"|bare "except:"', 'Write “except Exception:”. The guard’s landing must not be caught by the program.'),
    (r'is not allowed in a flight program', 'Files, eval, exec and similar do not exist on the drone. Use print(...) to show values.'),
    (r'a string with "__"', 'Remove “__” from the text, or write it another way.'),
    (r'match \.\.\. case Class', 'Use if / elif instead of “match … case Class(…)”.'),
    # 1.5, D-18(1): drone.should_land is always False (STOP ends the program by itself), so it is not advice any more
    (r'"while True" loop without break', 'Give the loop an end: for i in range(5): …, or a condition with break.'),
    (r'"while True" loop without time\.sleep', 'Put time.sleep(0.2) or a flight command inside the loop.'),
    (r'no "import drone"', 'Add “import drone” as the first line.'),
    (r'no landing', 'End with drone.land_on_marker(0) inside “finally:”, so it lands even after an error.'),
    (r'too complex to check', 'Split the long expression into several lines with variables.'),
    # --- 1.5: differences from the drone (audit 15.12, D-xx); before the general rules below ---
    (r'fractional colour number', 'Give whole numbers 0–255: drone.led_solid(r=int(v), g=0, b=0, duration=1).'),
    (r'colour numbers in a row', 'Write the colour with names: drone.led_solid(r=0, g=255, b=0, duration=1). '
                                 'With bb_mission 0.3.0 numbers in a row fail on the drone (0.3.1 fixed it).'),
    (r'led_solid without duration', 'Give a duration (0–5 s): drone.led_solid(r=0, g=255, b=0, duration=2), or use led_blink.'),
    (r'z is the height in the studio map', 'Leave z out: the drone keeps the takeoff height. To change the height use '
                                           'drone.move(z=0.3) or drone.move(z=-0.3).'),
    (r'goes down .* in one command', 'Go down in steps of at most 0.5 m: drone.move(z=-0.4), then drone.move(z=-0.4) '
                                     '(drone.py older than pg1i only).'),
    (r'only one takeoff per mission', 'One mission is one flight: take off once and land at the end. '
                                      'For a second flight start the program again.'),
    (r'has already landed — the mission is over', 'After the landing only print, beep and the lights work. '
                                                   'Put time.sleep, hover and flight commands before the landing.'),
    (r'landing after land\(\)|still landing after land\(\)', 'End the program with drone.land_on_marker(0) or drone.safe_land(): '
                                                         'they wait for the touchdown. After land() wait: time.sleep(8).'),
    (r'one camera frame without', 'Call drone.takeoff(...) once more: the next camera frame may show the marker. '
                                  'Check the result: “if not drone.takeoff(height=0.9): exit(1)”.'),
    (r'the drone is disarmed although this program did not land it',
     'Look at stderr.txt of the run on the drone first: drone.py may have refused or stopped the flight '
     '(takeoff refused / Altitude overshoot). If it says nothing, it was the pilot\'s kill switch or PX4 (audit D-17).'),
    (r'drone\.py waits at most .* for the takeoff', 'Leave the takeoff speed out (0.4 m/s) or give at least 0.1.'),
    (r'landing approach did not finish', 'Fly to the landing point first (fly_to / fly_to_marker), then land: '
                                         'drone.land_on_marker(0) right over the marker.'),
    (r'keeps flying to the point', 'Split the leg in shorter ones; the drone flies on to the point during the next commands.'),
    (r'NoneType', 'On the drone get_pos() and vision_pose_age() can give None for a moment: check “if x is None:” '
                  'and ask again after time.sleep(0.2).'),
    (r"module 'time' has no attribute|has no attribute 'strftime'|has no attribute 'localtime'|has no attribute 'gmtime'",
     'On the drone the time module has only sleep, time, monotonic and perf_counter. Print seconds: round(time.time() - t0).'),
    (r'at most 15 s|at most 30 s|from 1 to 10 times|duration from 0 to 5 s',
     'This number is over the limit of the drone: see the command in Commands (Ctrl+Space).'),
    (r'unknown profile', "Use drone.check_flight_profile('INDOOR_ARUCO_SLOW')."),
    (r'check_flight_profile: only before takeoff', 'Call check_flight_profile before drone.takeoff(...).'),
    (r'not a tune name', "Use a tune name, e.g. drone.play_sound('ok')."),
    (r'arrive together at the end', 'For a live value use drone.print_pos() or the lights; print is for the end.'),
    # --- guards in the simulation (layer 3, the same numbers as on the drone) ---
    (r'takeoff to .* outside the tested', 'Use drone.takeoff(height=0.9). Allowed: 0.5–1.3 m.'),
    (r'climb speed .* outside|takeoff speed', 'Leave the speed out (0.4 m/s) or give at most speed=0.4.'),
    # 1.5, D-07: the camera is 8 cm in front of the centre and sees only ~10 cm back from the floor
    (r'no marker in view on the ground', 'Stand the drone with its centre about 11 cm behind the centre of marker 0, nose along '
                                         'the arrow on the map (the camera is in front of the centre). After land_on_marker(0) '
                                         'move the drone back before the next start.'),
    (r'speed .* outside the tested', 'Use speed=0.10 or less: that is the speed tested in Gazebo.'),
    # review 24.11, M5: the simulation speaks in map z (0.30–1.20), the drone in height above the floor (0.41–1.31)
    (r'height z=.* outside the tested',
     'Give z from 0.30 to 1.20 (map z; the same as 0.41–1.31 m above the floor), or leave z out to keep the takeoff height.'),
    (r'height above the floor.* outside the tested',
     'Keep the height 0.41–1.31 m above the floor, or leave z out to keep the takeoff height.'),
    (r'outside the field|leaving the field',  # D-08: the drone checks the target only, not the position in flight
     'Pick a point inside the markers (the map + 0.30 m). Check the units: metres, not centimetres; check the sign of x and y.'),
    (r'not in the air; command refused', 'Take off first: “if not drone.takeoff(height=0.9): exit(1)”.'),
    (r'no marker in view for|did not become stable|vision unreliable|red zone',
     'Route the drone over the markers, add markers along the way (Map tab), or fly a little higher: '
     'the camera then sees more floor.'),
    (r'over the budget', 'Shorten the route or the hovers: the drone’s time guard lands it 300 s after takeoff.'),
    (r'ended with the drone in the air|ended in the air', 'Put the landing in “finally:” at the end of the program.'),
    (r'did not arrive within', 'Split the leg: at 0.10 m/s one command can cover about 5 m within its 60 s. '
                               'On the drone it keeps flying to the point after the False.'),
    (r'expects map', 'Send this map to the drone (Drone tab) or change the name in drone.require_map(...).'),
    (r'marker \S+ is not in the map', 'Add the marker in the Map tab, or use an ID that the map has.'),
    (r'markers were in view for', 'Fly where at least two markers are seen (green on the map), or give quorum=1.'),
    (r'at the start the camera does not see', 'Stand the drone with its centre about 11 cm behind the centre of marker 0, '
                                              'nose along the arrow on the map.'),
    (r'endless loop|computed too long', 'A loop does not end. Give it a counter (for i in range(...)) or a break.'),
    (r'exited with code', 'exit(...) was called: one of your own checks before takeoff failed.'),
    (r'NameError', 'A name is misspelled or used before it is given a value.'),
    (r'TypeError', 'A command got a wrong number or kind of values: see its line in Commands (Ctrl+Space).'),
    (r'ZeroDivisionError', 'A division by zero: check the value before dividing.'),
    (r'IndentationError|TabError', 'Indent with 4 spaces, the same in every line of a block.'),
    (r'error: \w+Error', 'A Python error in this line. The drone lands when the program fails.'),
]
_COMPILED = [(re.compile(p), fix) for p, fix in RULES]
_UNKNOWN_CMD = re.compile(r'drone\.(\w+) is not in the list of commands')


def fix_for(text):
    t = str(text)
    m = _UNKNOWN_CMD.search(t)
    if m:
        close = difflib.get_close_matches(m.group(1), sorted(STUDENT_API), n=1, cutoff=0.6)
        return ('Did you mean drone.%s? ' % close[0] if close else '') + \
            'Type “drone.” and press Ctrl+Space to see all commands.'
    for rx, fix in _COMPILED:
        if rx.search(t):
            return fix
    return ''
