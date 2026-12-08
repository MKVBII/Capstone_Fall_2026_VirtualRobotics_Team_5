"""
robots/osoyoo_car.py - the OSOYOO Pi Car (model 2020005500).

Run:    python3 robot_server.py --robot osoyoo_car             real motors
        python3 robot_server.py --robot osoyoo_car --dry-run   no motors: prints wheel values
Flags:  --no-floor     no DOWN sensor: no edge detection (car on a block)
        --no-back      no BACK sensor: no obstacle detection
        --fake-sensor  made-up rear readings (testing without the sensors)

The same code as drive_server.py (moved here unchanged), behind the Robot
interface in robots/base.py:
    left stick forward/back -> throttle, right stick left/right -> turn,
    mixed into left/right wheel power ("arcade drive"), reverse limited by
    the rear sensors, head-look camera on the servo.
Hardware: L298N-style driver (direction pins IN1-IN4 via gpiozero) + the
PCA9685 PWM HAT (speed on ENA/ENB, camera servo), two HC-SR04 rear sensors
(hardware/rear_sensor.py).
"""

from hardware.camera_pan import CameraPan
from hardware.rear_sensor import RearSensor, limit_reverse, describe_calibration
from robots.base import Robot, clamp

# =============================================================================
# SETTINGS - everything you'd tune lives here (same values as drive_server.py)
# =============================================================================

# --- Pins: copied exactly from tests/motor_test.py (Test 1 passed with these) -
IN1_PIN = 23   # left motor, direction A
IN2_PIN = 24   # left motor, direction B
IN3_PIN = 27   # right motor, direction A
IN4_PIN = 22   # right motor, direction B
ENA_CHANNEL = 0   # left motor speed  (PCA9685 channel)
ENB_CHANNEL = 1   # right motor speed (PCA9685 channel)
PWM_FREQUENCY = 60
# ^ The camera servo shares the PWM HAT, and the HAT has ONE frequency for
#   all channels; servos need 50-60 Hz. 60 Hz is what OSOYOO's own code uses.

# --- Direction fixes ---------------------------------------------------------
# If pushing the stick forward makes a wheel spin BACKWARD, flip its flag.
LEFT_REVERSED = True
RIGHT_REVERSED = True

# --- Speed shaping -----------------------------------------------------------
MIN_SPEED = 0.25   # smallest duty cycle that turns the wheels (they hum below ~0.25)
MAX_SPEED = 1.00   # cap on full stick
TURN_GAIN = 1.0    # how strongly the right stick steers (lower = gentler)


# =============================================================================
# THE MATH - pure functions, no hardware, so they can be tested anywhere.
# =============================================================================

def mix(throttle, turn):
    """Arcade-drive mixing: one throttle + one turn value -> left/right wheels.

      stick forward, no turn   ->  left =  1, right =  1   (straight)
      no throttle, turn right  ->  left =  1, right = -1   (spin right)
      forward + a bit right    ->  left > right            (curve right)

    If either wheel would go past 1.0, both are scaled down together so the
    ratio between them (which decides the curve) is kept.
    """
    left = throttle + turn
    right = throttle - turn
    biggest = max(abs(left), abs(right))
    if biggest > 1.0:
        left /= biggest
        right /= biggest
    return left, right


def to_duty(wheel):
    """Wheel value (-1..1) -> (forward?, duty cycle 0..1). 0 stays 0;
    anything else is stretched into MIN_SPEED..MAX_SPEED."""
    magnitude = abs(wheel)
    if magnitude == 0:
        return True, 0.0
    duty = MIN_SPEED + (MAX_SPEED - MIN_SPEED) * magnitude
    return wheel > 0, duty


def sticks_to_wheels(sticks):
    """The sticks -> (left, right) wheel values, -1..1."""
    throttle = clamp(-sticks.get("ly", 0))        # flip: Quest reports forward as negative
    turn = clamp(sticks.get("rx", 0)) * TURN_GAIN
    return mix(throttle, turn)


# =============================================================================
# HARDWARE - the same calls tests/motor_test.py makes.
# =============================================================================

class Motors:
    """The two drive motors (and the camera servo, which shares the PWM HAT)."""

    def __init__(self):
        from gpiozero import OutputDevice
        import board
        import busio
        from adafruit_pca9685 import PCA9685
        # ^ Imported here, not at the top, so --dry-run works on a laptop.
        self.in1 = OutputDevice(IN1_PIN)
        self.in2 = OutputDevice(IN2_PIN)
        self.in3 = OutputDevice(IN3_PIN)
        self.in4 = OutputDevice(IN4_PIN)
        self.pca = PCA9685(busio.I2C(board.SCL, board.SDA))
        self.pca.frequency = PWM_FREQUENCY
        self.camera = CameraPan(self.pca)   # after the frequency is set
        self.state = {"left": None, "right": None}   # None (stopped) or (forward, duty)

    def _set_speed(self, channel, fraction):
        fraction = clamp(fraction, 0.0, 1.0)
        self.pca.channels[channel].duty_cycle = int(fraction * 65535)

    def _set_side(self, side, wheel):
        forward, duty = to_duty(wheel)
        if side == "left":
            pin_a, pin_b, channel, reversed_ = self.in1, self.in2, ENA_CHANNEL, LEFT_REVERSED
        else:
            pin_a, pin_b, channel, reversed_ = self.in3, self.in4, ENB_CHANNEL, RIGHT_REVERSED
        if reversed_:
            forward = not forward
        new_state = (forward, round(duty, 3)) if duty > 0 else None
        old_state = self.state[side]
        if new_state == old_state:
            return                                  # nothing changed, skip the I2C write
        if new_state is None:
            self._set_speed(channel, 0)
            pin_a.off()
            pin_b.off()
        else:
            if old_state is None or old_state[0] != forward:
                # direction changing: cut power BEFORE flipping pins
                self._set_speed(channel, 0)
                if forward:
                    pin_a.on()
                    pin_b.off()
                else:
                    pin_a.off()
                    pin_b.on()
            self._set_speed(channel, duty)
        self.state[side] = new_state

    def drive(self, left, right):
        self._set_side("left", left)
        self._set_side("right", right)

    def stop(self):
        self.drive(0.0, 0.0)

    def close(self):
        self.stop()
        self.camera.release()
        self.pca.deinit()


class FakeMotors:
    """--dry-run: prints what the motors WOULD do, only when it changes."""

    def __init__(self):
        self.last = None
        self.camera = CameraPan(None)       # prints the pan angle instead

    def drive(self, left, right):
        now = (round(left, 2), round(right, 2))
        if now != self.last:
            lf, ld = to_duty(left)
            rf, rd = to_duty(right)
            print(f"left {left:+.2f} -> {'fwd' if lf else 'rev'} {ld:.2f}   "
                  f"right {right:+.2f} -> {'fwd' if rf else 'rev'} {rd:.2f}")
            self.last = now

    def stop(self):
        self.drive(0.0, 0.0)

    def close(self):
        self.stop()


# =============================================================================
# THE ROBOT
# =============================================================================

class OsoyooCar(Robot):
    NAME = "OSOYOO Pi Car"
    CONTROLS = [
        {"input": "left_stick", "label": "Forward / back"},
        {"input": "right_stick", "label": "Turn"},
    ]
    SHORTCUTS = {"x": "headlook", "a": "dashboard"}
    # ^ Team decision 2026-11-04: X = head-look, A = dashboard, for the car.
    FLAGS = {"--no-floor": "no DOWN sensor: no edge detection (car on a block)",
             "--no-back": "no BACK sensor: no obstacle detection",
             "--fake-sensor": "made-up rear readings (testing without the sensors)"}
    LOG_FIELDS = ["left_pct", "right_pct", "state", "reverse_limit", "source",
                  "rear_cm", "rear_state", "floor_reading_cm", "floor_baseline_cm", "floor_state"]
    # ^ The same columns drive_server.py's session log had.

    def start(self):
        self.motors = FakeMotors() if self.dry_run else Motors()
        # The car must be ON THE FLOOR with nothing behind it: the DOWN
        # sensor measures the floor now (unless --no-floor).
        self.rear = RearSensor(use_floor="--no-floor" not in self.flags,
                               use_back="--no-back" not in self.flags,
                               fake="--fake-sensor" in self.flags)
        try:
            lines = ["rear: " + line for line in describe_calibration(self.rear.calibrate())]
        except RuntimeError:
            self.motors.close()        # release the motor pins before giving up
            self.rear.close()
            raise
        self.wheels = (0.0, 0.0)
        self.outputs = {"left_pct": 0, "right_pct": 0}
        return lines

    def sensors(self):
        return self.rear.describe()

    def _set_wheels(self, left, right):
        self.wheels = (left, right)
        self.motors.drive(left, right)
        self.outputs = {"left_pct": round(left * 100), "right_pct": round(right * 100)}
        return self.outputs

    def drive(self, sticks, buttons):
        left, right = sticks_to_wheels(sticks)
        limit = self.rear.read()["reverse_limit"]
        out = self._set_wheels(*limit_reverse(left, right, limit))
        if "pan" in sticks:
            self.motors.camera.set(sticks["pan"])      # the camera may look around even when held
        return out

    def stop(self):
        self._set_wheels(0.0, 0.0)

    def driver_left(self):
        self.stop()
        self.motors.camera.set(0)                      # camera back to centre

    def readings(self):
        r = self.rear.read()
        # "limits" is the general form the website reads; the car's own keys
        # (state, reverse_limit...) stay too, for the old pages and the log.
        return {**r, "limits": {"back": r["reverse_limit"]}}

    def status(self):
        return {"pan_deg": self.motors.camera.angle}

    def log_values(self, readings):
        r = readings
        return [self.outputs.get("left_pct"), self.outputs.get("right_pct"),
                r["state"], r["reverse_limit"], r["source"],
                r["cm"], r["back_state"], r["down_cm"], r["floor_cm"], r["down_state"]]

    def close(self):
        self.motors.close()
        self.rear.close()
