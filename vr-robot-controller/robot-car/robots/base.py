"""
robots/base.py - what every robot file must provide.

robot_server.py (the WebSocket server, watchdog, spotter stop, session log,
Pi health...) never changes when a robot is added. It only talks to the
robot through the methods below. To add a robot: copy robots/_template.py,
fill it in, and check it with `python3 robot_check.py my_robot`. The full
walk-through is ADD_A_ROBOT.md.

THE SHAPE OF A ROBOT FILE
    class MyRobot(Robot):
        NAME = "My robot"            shown on every page
        CONTROLS = [...]             what each Quest input does (see below)
        SHORTCUTS = {...}            Quest buttons given to headset actions
        FLAGS = {...}                extra command-line flags it understands
        LOG_FIELDS = [...]           its columns in the session log CSV

        start()      set up hardware; return lines to print
        sensors()    the sensor list the website draws from
        drive(...)   ~25x a second: act on the sticks
        stop()       stop moving NOW (also: spotter stop, link lost)
        driver_left()  the headset disconnected
        readings()   10x a second: sensor readings for the website
        status()     once a second: extra info-panel readings
        log_values() its columns for one session-log row
        close()      release the hardware on exit

THE STICKS (what drive() gets)
    sticks = {"lx": .., "ly": .., "rx": .., "ry": .., "pan": ..}
    Each stick axis is -1.0 .. 1.0, with the dead zone, response curve,
    speed limit and invert settings already applied by the headset.
    Quest convention: pushing a stick FORWARD gives a NEGATIVE y value
    (ly < 0), pushing RIGHT gives a positive x. "pan" is the head-look
    camera angle in degrees (+ = right), only if the headset sent it.

    buttons = {"a": True, ...}   only the Quest buttons this robot lists in
    CONTROLS, True while held. Use self.just_pressed(buttons, "a") to act
    once per press.

SAFETY RULES robot_server.py relies on
    - stop() must stop all motion at once. For a flying robot, "stop"
      means hover in place, not motors off.
    - While self.held is True (spotter stop, or waiting for the driver to
      let go of the sticks), robot_server.py sends all-zero sticks. Don't
      start anything new then (e.g. ignore "take off"), but safety
      actions such as "land" are fine.
    - drive() is called ~25x a second. If calls stop for 0.3 s,
      robot_server.py calls stop() by itself (the watchdog).
"""

INPUTS = {"left_stick", "right_stick", "a", "b", "x", "y"}
# ^ What CONTROLS may name. (Grip, trigger and the Meta button belong to the
#   headset itself: re-centre, pointer clicks, leaving mixed reality.)
HEADSET_ACTIONS = {"headlook", "dashboard", "recenter", "help", "settings"}
SENSOR_KINDS = {"distance", "edge", "number", "onoff"}
POSITIONS = {"front", "rear", "left", "right", "front_left", "front_right", "rear_left", "rear_right"}


class Robot:
    """The base class. Every robot file defines one subclass of it."""

    # --- Fill these in --------------------------------------------------------
    NAME = "Unnamed robot"
    CONTROLS = []
    # ^ [{"input": "left_stick", "label": "Forward / back"}, ...]. Shown on
    #   the Begin screen, the help card and the spectator view. Inputs:
    #   left_stick, right_stick, a, b, x, y. A button listed here is sent to
    #   drive() and is no longer offered as a headset shortcut.
    SHORTCUTS = {}
    # ^ Quest buttons this robot leaves free, given to headset actions by
    #   default, e.g. {"x": "headlook", "a": "dashboard"}. Actions:
    #   headlook, dashboard, recenter, help, settings.
    FLAGS = {}
    # ^ Extra command-line flags, e.g. {"--no-floor": "no floor sensor"}.
    #   robot_server.py passes the ones it's given to __init__ as `flags`.
    LOG_FIELDS = []
    # ^ This robot's columns in the session log, e.g. ["left_pct", "right_pct"].
    SIMULATED = False
    # ^ True for a robot with no real hardware at all (robots/sim_drone.py).

    def __init__(self, dry_run=False, flags=()):
        """Don't touch hardware here: start() does that.

        Args:
            dry_run: True = no real hardware; print what would happen.
            flags: the extra command-line flags given (a set of strings).
        """
        self.dry_run = dry_run
        self.flags = set(flags)
        self.held = False         # set by robot_server.py: spotter stop / waiting for sticks
        self.outputs = {}         # what the robot is doing now, e.g. {"left_pct": 0, "right_pct": 0}
        self._was_down = {}

    # --- Override these -------------------------------------------------------
    def start(self):
        """Set up the hardware (or the fake version when dry_run).
        Returns:
            list of str: lines robot_server.py prints (calibration results...).
        Raise RuntimeError with a clear message if the robot can't start.
        """
        return []

    def sensors(self):
        """The sensor list the website draws its dashboard, alerts and
        checklist from: [{"id", "name", "kind", "position", ...}].
        kind: "distance" (needs slow_cm, stop_cm), "edge", "number"
        (optional "units"), "onoff". Optional "fix": what to check if it stops
        answering. [] = no sensors."""
        return []

    def drive(self, sticks, buttons):
        """Act on the sticks. Called ~25 times a second.
        Returns:
            dict: what it's doing now, merged into the readings message and
            the info panel, e.g. {"left_pct": 40, "right_pct": 40}. Also
            keep it in self.outputs.
        """
        return {}

    def stop(self):
        """Stop all motion now (hover, for a flying robot)."""
        self.outputs = {k: 0 for k in self.outputs}

    def driver_left(self):
        """The headset disconnected. Default: stop()."""
        self.stop()

    def readings(self):
        """Called 10 times a second. Returns a dict sent to every page:
            "sensors": {sensor id: {"cm", "state", "value"...}}   (one per
                       entry of sensors(); state: clear / slow / stop /
                       edge / fault)
            "limits":  {"back": 0..1, "front": 0..1, ...}   optional: how
                       much motion each way is allowed (shown as a bar,
                       e.g. "Reverse allowed")
            "doing":   optional short text for the spectator view, e.g.
                       "Climbing and turning left" (otherwise it's worked
                       out from left_pct / right_pct)
        Anything else is passed through as-is.
        """
        return {"sensors": {}}

    def status(self):
        """Called once a second. Extra info-panel readings, any of:
        speed_mps, altitude_m, heading_deg, battery_v, battery_pct, pan_deg."""
        return {}

    def log_values(self, readings):
        """This robot's values for one session-log row, in LOG_FIELDS order."""
        flat = {**self.outputs, **readings}
        return [flat.get(f) for f in self.LOG_FIELDS]

    def close(self):
        """Stop and release the hardware (the program is exiting)."""
        self.stop()

    # --- Helpers --------------------------------------------------------------
    def just_pressed(self, buttons, name):
        """True once when a button goes from up to down (not every frame it's held)."""
        down = bool(buttons.get(name))
        fresh = down and not self._was_down.get(name, False)
        self._was_down[name] = down
        return fresh


def clamp(value, low=-1.0, high=1.0):
    """Keep a number inside [low, high]. Never trust numbers off the network."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 0.0
    if value != value:          # NaN
        return 0.0
    return max(low, min(high, value))
