"""
robots/sim_drone.py - a SIMULATED drone. No hardware at all: it pretends to
fly, so the whole system can be shown driving a second, very different kind
of robot (four axes, take-off / land buttons, altitude, battery, heading,
a front distance sensor) with zero changes to the server or the website.

Run:    python3 robot_server.py --robot sim_drone
        (camera_server.py still shows the Pi's camera: a real drone would
        need its own video bridge; see ADD_A_ROBOT.md, "Robots with their
        own camera")

Controls (the usual drone "Mode 2" layout):
    left stick   up / down (climb, descend) + turn left / right
    right stick  forward / back + slide left / right
    A            take off        B   land
Stop (spotter, watchdog, link lost) = hover in place, as a real drone would.

This is also a worked example of a robot that is NOT a two-wheeled car: use
it as a starting point for a real drone (e.g. a DJI Tello EDU via the
djitellopy library: send_rc_control(), takeoff(), land(), get_height()...).
"""

import math
import time

from robots.base import Robot, clamp

MAX_CLIMB_MPS = 1.0       # full stick up = 1 m/s
MAX_SPEED_MPS = 2.0       # full stick forward = 2 m/s
MAX_TURN_DPS = 90         # full stick sideways = 90 deg/s turn
TAKEOFF_HEIGHT_M = 1.0
CEILING_M = 3.0
WALL_CM = 400             # a pretend wall 4 m ahead at the start
FRONT_SLOW_CM, FRONT_STOP_CM = 120, 40
BATTERY_MINUTES = 12      # full to empty while flying


class SimDrone(Robot):
    NAME = "Simulated drone (no hardware)"
    CONTROLS = [
        {"input": "left_stick", "label": "Climb / descend + turn"},
        {"input": "right_stick", "label": "Forward / back + slide sideways"},
        {"input": "a", "label": "Take off"},
        {"input": "b", "label": "Land"},
    ]
    SHORTCUTS = {"x": "headlook", "y": "dashboard"}
    SIMULATED = True
    LOG_FIELDS = ["mode", "altitude_m", "heading_deg", "speed_mps", "battery_pct", "front_cm"]

    def start(self):
        self.mode = "landed"          # landed / taking_off / flying / landing
        self.alt = 0.0
        self.heading = 0.0
        self.dist_cm = WALL_CM        # distance to the pretend wall ahead
        self.speed = 0.0
        self.battery = 100.0
        self.cmd = {"climb": 0.0, "fwd": 0.0, "side": 0.0, "turn": 0.0}
        self.last_t = time.monotonic()
        self.outputs = {"doing": "Landed"}
        return ["simulated drone ready: A = take off, B = land (no hardware is used)"]

    # --- physics, run on every call ------------------------------------------
    def _step(self):
        now = time.monotonic()
        dt, self.last_t = min(now - self.last_t, 0.2), now
        c = self.cmd
        if self.mode == "taking_off":
            self.alt += 0.8 * dt
            if self.alt >= TAKEOFF_HEIGHT_M:
                self.alt, self.mode = TAKEOFF_HEIGHT_M, "flying"
        elif self.mode == "landing":
            self.alt -= 0.6 * dt
            if self.alt <= 0:
                self.alt, self.mode = 0.0, "landed"
        elif self.mode == "flying":
            self.alt = max(0.2, min(CEILING_M, self.alt + c["climb"] * MAX_CLIMB_MPS * dt))
            self.heading = (self.heading + c["turn"] * MAX_TURN_DPS * dt) % 360
            self.speed = math.hypot(c["fwd"], c["side"]) * MAX_SPEED_MPS
            # the pretend wall: only what's straight ahead counts
            facing = math.cos(math.radians(self.heading))
            self.dist_cm = max(5, min(WALL_CM, self.dist_cm - c["fwd"] * MAX_SPEED_MPS * 100 * dt * facing))
        if self.mode != "flying":
            self.speed = 0.0
        if self.mode != "landed":
            self.battery = max(0.0, self.battery - dt * 100 / (BATTERY_MINUTES * 60))

    def _front_limit(self):
        if self.dist_cm <= FRONT_STOP_CM:
            return 0.0
        if self.dist_cm < FRONT_SLOW_CM:
            return (self.dist_cm - FRONT_STOP_CM) / (FRONT_SLOW_CM - FRONT_STOP_CM)
        return 1.0

    def _doing(self):
        if self.mode != "flying":
            return {"landed": "Landed", "taking_off": "Taking off", "landing": "Landing"}[self.mode]
        c, parts = self.cmd, []
        if abs(c["fwd"]) > 0.08: parts.append("flying forward" if c["fwd"] > 0 else "flying backward")
        if abs(c["side"]) > 0.08: parts.append("sliding " + ("right" if c["side"] > 0 else "left"))
        if abs(c["climb"]) > 0.08: parts.append("climbing" if c["climb"] > 0 else "descending")
        if abs(c["turn"]) > 0.08: parts.append("turning " + ("right" if c["turn"] > 0 else "left"))
        text = ", ".join(parts) if parts else f"hovering at {self.alt:.1f} m"
        return text[0].upper() + text[1:]

    # --- the Robot interface ---------------------------------------------------
    def sensors(self):
        return [{"id": "front", "name": "Front", "kind": "distance", "position": "front",
                 "slow_cm": FRONT_SLOW_CM, "stop_cm": FRONT_STOP_CM,
                 "fix": "Simulated: restart robot_server.py"}]

    def drive(self, sticks, buttons):
        self._step()
        if self.just_pressed(buttons, "a") and self.mode == "landed" and not self.held and self.battery > 5:
            self.mode = "taking_off"
        if self.just_pressed(buttons, "b") and self.mode in ("flying", "taking_off"):
            self.mode = "landing"                       # landing is allowed even when held
        if self.mode == "flying":
            fwd = clamp(-sticks["ry"])                  # forward = negative y on the Quest
            if fwd > 0:
                fwd *= self._front_limit()              # don't fly into the wall
            self.cmd = {"climb": clamp(-sticks["ly"]), "turn": clamp(sticks["lx"]),
                        "fwd": fwd, "side": clamp(sticks["rx"])}
        else:
            self.cmd = {k: 0.0 for k in self.cmd}
        self.outputs = {"doing": self._doing()}
        return self.outputs

    def stop(self):
        """Hover: keep the height, stop moving."""
        self._step()
        self.cmd = {k: 0.0 for k in self.cmd}
        self.outputs = {"doing": self._doing()}

    def readings(self):
        self._step()
        lim = self._front_limit()
        state = "stop" if lim == 0 else "slow" if lim < 1 else "clear"
        self.outputs = {"doing": self._doing()}
        return {"sensors": {"front": {"cm": round(self.dist_cm, 1), "state": state}},
                "limits": {"front": round(lim, 2)}, "doing": self.outputs["doing"]}

    def status(self):
        return {"altitude_m": round(self.alt, 2), "heading_deg": round(self.heading),
                "speed_mps": round(self.speed, 2), "battery_pct": round(self.battery)}

    def log_values(self, readings):
        return [self.mode, round(self.alt, 2), round(self.heading), round(self.speed, 2),
                round(self.battery), round(self.dist_cm, 1)]
