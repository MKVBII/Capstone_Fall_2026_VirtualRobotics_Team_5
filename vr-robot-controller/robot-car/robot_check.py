#!/usr/bin/env python3
"""
robot_check.py - check a robot file step by step, before driving it.

Run (from ~/robot-car):
    python3 robot_check.py my_robot          dry run: no hardware moves (do this first)
    python3 robot_check.py my_robot --live   real hardware: each input is tried for
                                             1 second and you say whether it was right
                                             (wheels OFF THE GROUND / props off!)
    python3 robot_check.py my_robot --live --no-floor    + the robot's own flags

Every step prints PASS, WARN or FAIL with what to fix. The steps follow
ADD_A_ROBOT.md, so a FAIL tells you which section to re-read.
"""

import json
import sys
import time

import robots
from robots.base import Robot, INPUTS, HEADSET_ACTIONS, SENSOR_KINDS, POSITIONS

results = []


def report(step, ok, msg, warn=False):
    tag = "PASS" if ok else ("WARN" if warn else "FAIL")
    results.append(tag)
    print(f"  [{tag}] {step}: {msg}")
    return ok


def jsonable(x):
    try:
        json.dumps(x)
        return True
    except (TypeError, ValueError):
        return False


def main():
    args = sys.argv[1:]
    if not args or args[0].startswith("-"):
        print(__doc__)
        print("Robot files found:", ", ".join(robots.available()) or "none")
        return 2
    name, live = args[0], "--live" in args
    flags = {a for a in args[1:] if a != "--live"}
    print(f"Checking robots/{name}.py ({'LIVE hardware' if live else 'dry run, no hardware'})\n")

    # --- Step 1: the file loads -------------------------------------------------
    print("Step 1  The file")
    try:
        cls = robots.load(name)
    except Exception as e:
        report("load", False, robots.error_text(e))
        return 1
    report("load", True, f"found class {cls.__name__} ({cls.NAME!r})")
    unknown = flags - set(cls.FLAGS)
    if unknown:
        report("flags", False, f"{' '.join(sorted(unknown))} not in FLAGS ({' '.join(cls.FLAGS) or 'none'})")
        return 1

    # --- Step 2: name, controls, shortcuts --------------------------------------
    print("\nStep 2  Name and controls")
    report("NAME", isinstance(cls.NAME, str) and cls.NAME and cls.NAME != Robot.NAME,
           repr(cls.NAME) if cls.NAME != Robot.NAME else "still the default: set NAME")
    bad = [c for c in cls.CONTROLS if not isinstance(c, dict) or c.get("input") not in INPUTS or not c.get("label")]
    report("CONTROLS", bool(cls.CONTROLS) and not bad,
           "; ".join(f"{c['input']} = {c['label']}" for c in cls.CONTROLS if c not in bad) if not bad and cls.CONTROLS
           else f"each entry needs an input ({', '.join(sorted(INPUTS))}) and a label; bad: {bad or 'list is empty'}")
    used = {c.get("input") for c in cls.CONTROLS if isinstance(c, dict)}
    clash = [b for b in cls.SHORTCUTS if b in used]
    badact = [a for a in cls.SHORTCUTS.values() if a not in HEADSET_ACTIONS]
    report("SHORTCUTS", not clash and not badact,
           str(cls.SHORTCUTS or "none") if not clash and not badact else
           (f"{clash} also used in CONTROLS: remove them from SHORTCUTS" if clash else
            f"unknown actions {badact} (use {', '.join(sorted(HEADSET_ACTIONS))})"))

    # --- Step 3: start + sensor list --------------------------------------------
    print("\nStep 3  Start-up and sensors")
    robot = cls(dry_run=not live, flags=flags)
    try:
        for line in robot.start() or []:
            print("        " + line)
        report("start", True, "started")
    except Exception as e:
        report("start", False, robots.error_text(e))
        return 1
    try:
        sensors = robot.sensors()
        problems = []
        for s in sensors:
            if not s.get("id") or not s.get("name"): problems.append(f"{s}: needs id and name")
            elif s.get("kind") not in SENSOR_KINDS: problems.append(f"{s['id']}: kind must be one of {sorted(SENSOR_KINDS)}")
            elif s.get("position") and s["position"] not in POSITIONS: problems.append(f"{s['id']}: position must be one of {sorted(POSITIONS)}")
            elif s["kind"] == "distance" and not ("slow_cm" in s and "stop_cm" in s): problems.append(f"{s['id']}: distance sensors need slow_cm and stop_cm")
        report("sensors", not problems and jsonable(sensors),
               ", ".join(f"{s['name']} ({s['kind']})" for s in sensors) or "none (fine if the robot has none)"
               if not problems else "; ".join(problems))
    except Exception as e:
        report("sensors", False, robots.error_text(e))
        sensors = []

    # --- Step 4: stop ------------------------------------------------------------
    print("\nStep 4  Stop")
    try:
        robot.stop()
        moving = {k: v for k, v in robot.outputs.items() if isinstance(v, (int, float)) and v}
        report("stop", not moving, "outputs all zero after stop()" if not moving else f"still non-zero after stop(): {moving}")
    except Exception as e:
        report("stop", False, robots.error_text(e))

    # --- Step 5: each input -------------------------------------------------------
    print("\nStep 5  Each input" + (" (watch the robot)" if live else ""))
    zero = {"lx": 0.0, "ly": 0.0, "rx": 0.0, "ry": 0.0}
    claimed = sorted(used & {"a", "b", "x", "y"})
    tests = []
    for c in cls.CONTROLS:
        if c.get("input") == "left_stick":
            tests += [("left stick forward", {"ly": -0.5}, {}, c["label"]), ("left stick right", {"lx": 0.5}, {}, c["label"])]
        if c.get("input") == "right_stick":
            tests += [("right stick forward", {"ry": -0.5}, {}, c["label"]), ("right stick right", {"rx": 0.5}, {}, c["label"])]
    for b in claimed:
        tests.append((f"button {b.upper()}", {}, {b: True}, next(c["label"] for c in cls.CONTROLS if c.get("input") == b)))
    for label, axes, buttons, meaning in tests:
        try:
            end = time.monotonic() + (1.0 if live else 0.1)
            out = None
            while time.monotonic() < end:
                out = robot.drive({**zero, **axes}, {b: buttons.get(b, False) for b in claimed})
                time.sleep(0.04)
            robot.drive(dict(zero), {b: False for b in claimed})
            robot.stop()
            if not isinstance(out, dict) or not jsonable(out):
                report(label, False, "drive() must return a dict (e.g. {'left_pct': 40}) that can be sent as JSON")
            elif live:
                ans = input(f"        {label}: expected '{meaning}'. Did it do that? [y/n] ").strip().lower()
                report(label, ans.startswith("y"), "confirmed" if ans.startswith("y") else
                       "wrong: check the direction flags / pins for this input")
            else:
                report(label, True, f"-> {out}")
        except Exception as e:
            report(label, False, robots.error_text(e))

    # --- Step 6: readings and status ---------------------------------------------
    print("\nStep 6  Readings")
    try:
        t0 = time.monotonic()
        r = robot.readings()
        ms = (time.monotonic() - t0) * 1000
        ok = isinstance(r, dict) and jsonable(r)
        missing = [s["id"] for s in sensors if s["id"] not in (r.get("sensors") or {})] if ok else []
        lim = r.get("limits", {}) if ok else {}
        badlim = [k for k, v in lim.items() if not isinstance(v, (int, float)) or not 0 <= v <= 1]
        report("readings", ok and not missing and not badlim,
               f"{json.dumps(r)[:120]}" if ok and not missing and not badlim else
               "must return a JSON-able dict" if not ok else
               f"no reading for sensor(s) {missing}" if missing else f"limits must be 0..1: {badlim}")
        report("readings speed", ms < 30, f"{ms:.1f} ms" + ("" if ms < 30 else ": it's called 10x a second, keep it under 30 ms (read sensors in a thread)"),
               warn=True)
    except Exception as e:
        report("readings", False, robots.error_text(e))
    try:
        s = robot.status()
        report("status", isinstance(s, dict) and jsonable(s), json.dumps(s) if s else "none (optional)")
    except Exception as e:
        report("status", False, robots.error_text(e))

    # --- Step 7: connection loss + held -------------------------------------------
    print("\nStep 7  Losing the connection, spotter stop")
    try:
        robot.drive({**zero, "ly": -0.6, "ry": -0.6}, {})
        robot.driver_left()
        moving = {k: v for k, v in robot.outputs.items() if isinstance(v, (int, float)) and v}
        report("driver_left", not moving, "stopped" if not moving else f"still moving: {moving}")
        robot.held = True
        robot.drive(dict(zero), {b: True for b in claimed})       # held: buttons pressed, sticks zero
        moving = {k: v for k, v in robot.outputs.items() if isinstance(v, (int, float)) and v}
        report("held", not moving, "nothing moves while held" if not moving else f"moved while held: {moving}")
        robot.held = False
    except Exception as e:
        report("link loss", False, robots.error_text(e))

    # --- Done ----------------------------------------------------------------------
    try:
        robot.close()
    except Exception as e:
        report("close", False, robots.error_text(e))
    fails, warns = results.count("FAIL"), results.count("WARN")
    print(f"\n{results.count('PASS')} passed, {warns} warnings, {fails} failed.")
    if not fails:
        print(f"Next: python3 robot_server.py --robot {name}{' --dry-run' if not live else ''}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
