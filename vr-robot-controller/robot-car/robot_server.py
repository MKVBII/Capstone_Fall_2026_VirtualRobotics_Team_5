#!/usr/bin/env python3
"""
robot_server.py - drive ANY robot from the Quest. The robot itself lives in
robots/<name>.py; this file never changes when a robot is added.

Runs on:   the Raspberry Pi, from ~/robot-car (the folder with cert.pem and
           key.pem, which camera_server.py creates on its first run)
Run:       python3 robot_server.py --robot osoyoo_car             the car, real motors
           python3 robot_server.py --robot osoyoo_car --dry-run   no motors: prints instead
           python3 robot_server.py --robot sim_drone              simulated drone, no hardware
           python3 robot_server.py --list                         every robot file found
Flags:     --robot NAME   which robots/NAME.py to run (default: osoyoo_car)
           --dry-run      no real hardware
           plus the robot's own flags (the car: --no-floor, --no-back,
           --fake-sensor; see FLAGS in its file, or run with --help)
Listens:   wss://PI_IP:8765 (headset) and ws://PI_IP:8766 (view-only), the
           same ports and messages as drive_server.py, so every page works
           with either.

drive_server.py is the older, car-only version of this file. It's kept,
unchanged, as a fallback until this one has passed every test on the car.
Switching back = run drive_server.py instead (SETUP.md, "Switching between
drive_server.py and robot_server.py").

PANIC: Ctrl+C (the robot stops on the way out), take the headset off, or
       the spectator page's Stop button.

=============================================================================
WHAT IT DOES (the robot-independent part)
=============================================================================
- Pages connect over a WebSocket and say hello as a "driver" (the headset)
  or a "viewer" (start screen, spectator view).
- The driver sends the sticks 25x a second: {"lx", "ly", "rx", "ry", "pan",
  "buttons"}. They go to robot.drive().
- WATCHDOG: no stick message for 0.3 s -> robot.stop(). The driver leaving
  -> robot.driver_left().
- SPOTTER STOP: any page may send {"type": "stop"}: robot.stop() at once,
  and the sticks are treated as zero until {"type": "resume"} AND the
  driver has let go of every stick.
- Readings (10x a second) and status (once a second) go to every page; the
  driver's "ui" messages are passed on to the spectator view.
- SESSION LOG: {"type": "log", "on": true/false} records a CSV in logs/.

MESSAGES FROM THE PAGES
    {"type": "hello", "role": "driver" | "viewer"}
    {"lx", "ly", "rx", "ry", "pan", "buttons"}    the sticks (drivers only)
    {"type": "ui", ...}         what the headset shows (drivers only)
    {"type": "ping", "t"}       answered with {"type": "pong", "t"}
    {"type": "log", "on"}       start / stop the session log
    {"type": "stop"} / {"type": "resume"}   spotter stop (any page)

MESSAGES BACK
    {"type": "robot", name, controls, shortcuts, sensors}   on connecting
    {"type": "readings", sensors, limits, ...robot outputs, hold}   10x a second
    {"type": "status", cpu_temp_c, wifi_dbm, power_ok, ...robot status, logging}
    {"type": "ui", ...}         the driver's ui message, passed on
    {"type": "pong", "t"}
"""

import asyncio
import csv
import json
import os
import signal
import ssl
import sys
import time

import websockets

import robots
from hardware import pi_status
from robots.base import clamp

# =============================================================================
# SETTINGS
# =============================================================================
PORT = 8765               # wss:// for the headset (must match camera_server.py DRIVE_PORT)
VIEWER_PORT = 8766        # ws:// view-only, for http pages (must match VIEWER_PORT there)
CERT_FILE = "cert.pem"
KEY_FILE = "key.pem"
WATCHDOG_TIMEOUT = 0.3    # seconds without a stick message before the robot stops
CENTRED = 0.15            # every stick closer to the middle than this = "let go"
DEFAULT_ROBOT = "osoyoo_car"
LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")

STICKS = ("lx", "ly", "rx", "ry")
ZERO_STICKS = {k: 0.0 for k in STICKS}

# The "ui" keys the headset may send, and the type each must be (anything
# else is dropped, so a page can't stuff other data into the relay).
UI_KEYS = {"in_mr": bool, "head_look": bool, "info_mode": int, "settings_open": bool,
           "help_open": bool, "settings_tab": str, "settings_page": int, "card_page": int,
           "video_fps": (int, float), "video_live": bool, "link_ms": (int, float, type(None)),
           "pan": (int, float), "pressed": list, "sticks": dict, "speed_limit": (int, float)}


# =============================================================================
# STATE
# =============================================================================
robot = None              # the running robot (a robots.base.Robot)
clients = set()           # open page connections (drivers and viewers)
last_sticks = {}          # the last stick message from a driver, for the log
last_status = {}          # the last status message, for the log
last_message_time = 0.0   # when the last stick message arrived (time.monotonic)
hold = None               # None, "spotter" (held stopped) or "center" (waiting for sticks)
NO_DRIVER_UI = {"type": "ui", "driver": False}
last_ui = NO_DRIVER_UI


def clean_ui(data):
    """Keep only the known "ui" keys, with the right types (see UI_KEYS)."""
    out = {"type": "ui", "driver": True}
    for key, kind in UI_KEYS.items():
        value = data.get(key)
        if isinstance(value, kind) and not (kind is int and isinstance(value, bool)):
            out[key] = value
    out["pressed"] = [p for p in out.get("pressed", []) if isinstance(p, str)][:16]
    if len(json.dumps(out)) > 2000:
        return {"type": "ui", "driver": True}
    return out


def parse_sticks(data):
    """A stick message -> {"lx", "ly", "rx", "ry"[, "pan"]} (each clamped), or
    None if it isn't one."""
    if not any(k in data for k in STICKS):
        return None
    sticks = {k: clamp(data.get(k, 0)) for k in STICKS}
    if "pan" in data:
        sticks["pan"] = clamp(data["pan"], -180, 180)
    return sticks


def parse_buttons(data):
    """Only the Quest buttons this robot claims in CONTROLS, as True/False."""
    claimed = {c["input"] for c in robot.CONTROLS} & {"a", "b", "x", "y"}
    b = data.get("buttons")
    return {k: bool(b.get(k)) for k in claimed} if isinstance(b, dict) else {k: False for k in claimed}


def safe(what, fn, *args):
    """Call a robot method; if it raises, print why and stop the robot.
    (A bug in a robot file must never leave it moving.)"""
    try:
        return fn(*args)
    except Exception as e:
        print(f"robot error in {what}: {robots.error_text(e)}")
        if fn is not robot.stop:
            try:
                robot.stop()
            except Exception as e2:
                print(f"robot error in stop: {robots.error_text(e2)}")
        return None


# =============================================================================
# SESSION LOG
# =============================================================================
class SessionLog:
    """Records the drive to a CSV while it's on: one row per readings message.
    Columns: time and sticks, then the robot's LOG_FIELDS, then Pi health."""

    def __init__(self):
        self.file = self.writer = self.name = None
        self.started = 0.0

    def fields(self):
        return (["time_s", "lx", "ly", "rx", "ry", "pan"] + list(robot.LOG_FIELDS)
                + ["cpu_temp_c", "cpu_load_pct", "wifi_dbm", "power_ok", "hold"])

    def start(self):
        if self.file:
            return
        os.makedirs(LOG_DIR, exist_ok=True)
        self.name = time.strftime("session-%Y%m%d-%H%M%S.csv")
        self.file = open(os.path.join(LOG_DIR, self.name), "w", newline="")
        self.writer = csv.writer(self.file)
        self.writer.writerow(self.fields())
        self.started = time.monotonic()
        print(f"session log on: logs/{self.name}")

    def stop(self):
        if not self.file:
            return
        self.file.close()
        print(f"session log off: logs/{self.name}")
        self.file = self.writer = self.name = None

    def write(self, readings):
        if not self.writer:
            return
        robot_values = safe("log_values", robot.log_values, readings) or [None] * len(robot.LOG_FIELDS)
        s = last_sticks
        self.writer.writerow([round(time.monotonic() - self.started, 2),
                              s.get("lx"), s.get("ly"), s.get("rx"), s.get("ry"), s.get("pan")]
                             + list(robot_values)
                             + [last_status.get("cpu_temp_c"), last_status.get("cpu_load_pct"),
                                last_status.get("wifi_dbm"), last_status.get("power_ok"), hold or ""])


session_log = SessionLog()


# =============================================================================
# MESSAGES
# =============================================================================
def robot_info():
    """The "robot" message: everything the website needs to draw this robot."""
    return {"type": "robot", "name": robot.NAME, "controls": robot.CONTROLS,
            "shortcuts": robot.SHORTCUTS, "sensors": safe("sensors", robot.sensors) or [],
            "server": "robot_server"}


def readings_message(readings=None):
    """The "readings" message: the robot's readings + what it's doing + hold."""
    if readings is None:
        readings = safe("readings", robot.readings) or {"sensors": {}}
    return {"type": "readings", **readings, **robot.outputs, "hold": hold}


def set_hold(new):
    """Change the spotter-stop state and tell every page at once."""
    global hold
    if new == hold:
        return
    hold = new
    robot.held = hold is not None
    if hold == "spotter":
        safe("stop", robot.stop)
    print({"spotter": "SPOTTER STOP: robot held stopped",
           "center": "spotter stop released: waiting for the sticks to be let go",
           None: "driving again"}[hold])
    websockets.broadcast(clients, json.dumps(readings_message()))


# =============================================================================
# THE SERVER
# =============================================================================
async def handler(ws, view_only=False):
    """Serve one page connection until it closes (see the top of this file)."""
    global last_message_time, last_sticks, last_ui
    role = "viewer" if view_only else "driver"
    clients.add(ws)
    print("page connected")
    try:
        await ws.send(json.dumps(robot_info()))
        await ws.send(json.dumps(last_ui))
        async for msg in ws:
            try:
                data = json.loads(msg)
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            kind = data.get("type")
            if kind == "hello":
                role = "viewer" if view_only or data.get("role") == "viewer" else "driver"
                print(f"  ...as a {role}")
                continue
            if kind == "ping":
                await ws.send(json.dumps({"type": "pong", "t": data.get("t")}))
                continue
            if kind == "log":
                session_log.start() if data.get("on") else session_log.stop()
                continue
            if kind == "stop":                               # spotter stop: any page
                set_hold("spotter")
                continue
            if kind == "resume":
                if hold == "spotter":
                    set_hold("center")
                continue
            if role != "driver":
                continue                                     # viewers can't drive
            if kind == "ui":
                last_ui = clean_ui(data)
                websockets.broadcast(clients, json.dumps(last_ui))
                continue

            sticks = parse_sticks(data)
            if sticks is None:
                continue
            last_message_time = time.monotonic()
            last_sticks = sticks
            if hold == "center" and max(abs(sticks[k]) for k in STICKS) < CENTRED:
                set_hold(None)                               # sticks let go: drive again
            if hold:
                sticks = {**ZERO_STICKS, **({"pan": sticks["pan"]} if "pan" in sticks else {})}
            safe("drive", robot.drive, sticks, parse_buttons(data))
    finally:
        clients.discard(ws)
        if role == "driver":
            safe("driver_left", robot.driver_left)
            last_ui = NO_DRIVER_UI
            websockets.broadcast(clients, json.dumps(last_ui))
            print("driver disconnected, robot stopped")
        else:
            print("viewer disconnected")


async def watchdog():
    """Stop the robot if no stick message arrives for WATCHDOG_TIMEOUT seconds.
    Runs on its own, so a stuck or dropped connection can't keep it moving."""
    stopped = True
    while True:
        await asyncio.sleep(0.05)
        silent = time.monotonic() - last_message_time > WATCHDOG_TIMEOUT
        if silent and not stopped:
            safe("stop", robot.stop)
            print(f"watchdog: no input for {WATCHDOG_TIMEOUT} s, robot stopped")
            stopped = True
        elif not silent:
            stopped = False


async def readings_push():
    """10x a second: readings to every page, and a session-log row."""
    while True:
        await asyncio.sleep(0.1)
        readings = safe("readings", robot.readings) or {"sensors": {}}
        session_log.write(readings)
        websockets.broadcast(clients, json.dumps(readings_message(readings)))


async def status_push():
    """Once a second: Pi health + the robot's own status to every page."""
    global last_status
    while True:
        await asyncio.sleep(1.0)
        if not clients and not session_log.file:
            continue
        status = await asyncio.to_thread(pi_status.read_status)
        status.update(safe("status", robot.status) or {})
        status.update({"type": "status", "logging": session_log.name})
        last_status = status
        websockets.broadcast(clients, json.dumps(status))


async def main():
    """Start the background tasks and both WebSocket servers, then run forever."""
    ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_context.load_cert_chain(CERT_FILE, KEY_FILE)
    asyncio.create_task(watchdog())
    asyncio.create_task(readings_push())
    asyncio.create_task(status_push())

    async def view_only_handler(ws):
        await handler(ws, view_only=True)

    async with websockets.serve(handler, "0.0.0.0", PORT, ssl=ssl_context), \
               websockets.serve(view_only_handler, "0.0.0.0", VIEWER_PORT):
        print(f"robot server ({robot.NAME}) listening on wss://0.0.0.0:{PORT}")
        print(f"view-only readings for http pages on ws://0.0.0.0:{VIEWER_PORT}")
        await asyncio.Future()


def stop_on_terminate(signum, frame):
    """`systemctl stop` sends SIGTERM: treat it like Ctrl+C so the robot stops."""
    raise KeyboardInterrupt


def parse_args(argv):
    """-> (robot name, dry_run, robot flags). Exits for --list / --help."""
    args = list(argv)
    if "--list" in args:
        for name, desc in robots.describe_all():
            print(f"  {name:16} {desc}")
        sys.exit(0)
    name = DEFAULT_ROBOT
    if "--robot" in args:
        i = args.index("--robot")
        if i + 1 >= len(args):
            sys.exit("--robot needs a name, e.g. --robot osoyoo_car (see --list)")
        name = args[i + 1]
        del args[i:i + 2]
    dry_run = "--dry-run" in args
    flags = {a for a in args if a not in ("--dry-run", "--help", "-h")}
    if "--help" in args or "-h" in args:
        print(__doc__.split("=====")[0])
        try:
            for f, h in robots.load(name).FLAGS.items():
                print(f"  {f:16} ({name}) {h}")
        except Exception as e:
            print(f"  (couldn't load {name}: {e})")
        sys.exit(0)
    return name, dry_run, flags


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop_on_terminate)
    name, dry_run, flags = parse_args(sys.argv[1:])
    try:
        RobotClass = robots.load(name)
    except Exception as e:
        sys.exit(f"Can't load robots/{name}.py: {robots.error_text(e)}\n"
                 f"Check it with: python3 robot_check.py {name}")
    unknown = flags - set(RobotClass.FLAGS)
    if unknown:
        sys.exit(f"Unknown flag(s) for {name}: {' '.join(sorted(unknown))}. "
                 f"It understands: {' '.join(RobotClass.FLAGS) or '(none)'} and --dry-run")
    robot = RobotClass(dry_run=dry_run, flags=flags)
    for line in robot.start():
        print(line)
    print(f"SIMULATION - {robot.NAME}: there is no real hardware" if robot.SIMULATED else
          f"DRY RUN - {robot.NAME}: no real hardware will move" if dry_run else
          f"LIVE - {robot.NAME}: armed. Wheels/props clear for the first run!")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    finally:
        try:
            robot.close()
        except Exception as e:
            print(f"robot error in close: {robots.error_text(e)}")
        session_log.stop()
        print("robot stopped, bye")
