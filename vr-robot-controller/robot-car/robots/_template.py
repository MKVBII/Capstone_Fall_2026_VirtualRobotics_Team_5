"""
robots/_template.py - copy this to add a robot. Full walk-through: ADD_A_ROBOT.md.

    cp robots/_template.py robots/my_robot.py
    python3 robot_check.py my_robot              checks every step, prints PASS / FAIL
    python3 robot_server.py --robot my_robot --dry-run
    python3 robot_server.py --robot my_robot     the real thing (wheels off the ground first!)

Files whose names start with _ are skipped, so this one never shows up as a
robot. Everything marked TODO is yours to fill in; everything else can stay.
The example below is a two-wheeled robot like the car, so it runs as-is in
--dry-run and robot_check.py passes on it straight away.
"""

from robots.base import Robot, clamp


# =============================================================================
# SETTINGS - TODO: your pins, speeds, and anything else you'll want to tune.
# =============================================================================
MAX_SPEED = 1.0      # 0..1: a cap on full stick. Start low (0.5) on a new robot.


class MyRobot(Robot):                                   # TODO: rename the class
    NAME = "My robot"                                   # TODO: shown on every page

    CONTROLS = [                                        # TODO: what each input does
        {"input": "left_stick", "label": "Forward / back"},
        {"input": "right_stick", "label": "Turn"},
        # {"input": "a", "label": "Horn"},              # a button the robot uses itself
    ]
    SHORTCUTS = {"x": "headlook", "a": "dashboard"}     # free buttons -> headset actions
    # ^ Remove a button here if CONTROLS uses it. Actions: headlook, dashboard,
    #   recenter, help, settings.
    FLAGS = {}                                          # e.g. {"--slow": "half speed"}
    LOG_FIELDS = ["left_pct", "right_pct"]              # your columns in the session log

    def start(self):
        """Set up the hardware. With self.dry_run, use nothing real."""
        if self.dry_run:
            self.hw = None
        else:
            self.hw = None
            # TODO: open your motor driver / SDK here, e.g.
            #   from gpiozero import Motor
            #   self.left = Motor(forward=23, backward=24)
            #   self.right = Motor(forward=27, backward=22)
        self.outputs = {"left_pct": 0, "right_pct": 0}
        return [f"{self.NAME} ready" + (" (dry run)" if self.dry_run else "")]

    def sensors(self):
        """TODO: one entry per sensor (or [] for none). Example distance sensor:
            {"id": "front", "name": "Front", "kind": "distance", "position": "front",
             "slow_cm": 40, "stop_cm": 15, "fix": "Check the front sensor's wiring"}
        """
        return []

    def drive(self, sticks, buttons):
        """~25x a second. sticks: lx, ly, rx, ry (-1..1, forward = NEGATIVE ly)."""
        throttle = clamp(-sticks["ly"])                 # flip: forward is negative
        turn = clamp(sticks["rx"])
        left, right = clamp(throttle + turn), clamp(throttle - turn)
        left, right = left * MAX_SPEED, right * MAX_SPEED
        # TODO: send left / right (-1..1) to your motors, e.g.
        #   self.left.value = left; self.right.value = right
        if self.dry_run and (left or right):
            print(f"left {left:+.2f}  right {right:+.2f}")
        # if self.just_pressed(buttons, "a") and not self.held: ...  a button press
        self.outputs = {"left_pct": round(left * 100), "right_pct": round(right * 100)}
        return self.outputs

    def stop(self):
        """Stop all motion NOW. (Flying robot: hover.)"""
        # TODO: e.g. self.left.stop(); self.right.stop()
        self.outputs = {"left_pct": 0, "right_pct": 0}

    def readings(self):
        """10x a second. One entry in "sensors" per sensors() id."""
        return {"sensors": {}}
        # Example with the front sensor above:
        #   cm = self.front.distance * 100
        #   state = "stop" if cm < 15 else "slow" if cm < 40 else "clear"
        #   return {"sensors": {"front": {"cm": round(cm, 1), "state": state}},
        #           "limits": {"front": 0.0 if state == "stop" else 1.0}}

    def status(self):
        """Once a second, optional: speed_mps, altitude_m, heading_deg, battery_v, battery_pct."""
        return {}

    def close(self):
        """The program is exiting: stop and release the hardware."""
        self.stop()
        # TODO: e.g. self.left.close(); self.right.close()
