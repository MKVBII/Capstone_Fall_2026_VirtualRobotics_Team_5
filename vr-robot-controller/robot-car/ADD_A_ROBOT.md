# Adding your own robot

This system drives **any** robot from the Quest, not just the car. Everything
the headset, website, safety stop, session log and spectator view need comes
from **one file per robot** in `robots/`. You don't edit `robot_server.py`, the
web pages, or anything else.

```
Quest headset ──sticks + buttons──▶ robot_server.py ──▶ robots/your_robot.py ──▶ your hardware
   website   ◀──readings, status──        (never changes)        (the only file you write)
```

What you get for free, once the file is written:

- The **Begin screen**, **help card** and **spectator view** show your controls.
- **Dashboard cards, alerts and checklist rows** appear for each of your sensors.
- **Safety:** a watchdog stops the robot 0.3 s after the link drops, plus the spotter Stop button and every setting (speed limit, dead zone, invert...).
- **Session log, start on boot,** and the **headset view** on the spectator page.

Working examples: `robots/osoyoo_car.py` (two motors + rear sensors + camera
servo) and `robots/sim_drone.py` (a simulated drone: four axes, take-off /
land buttons, altitude, battery). The rules every robot follows are at the
top of `robots/base.py`.

---

## Step 0: Set up the Pi and your hardware

Follow `SETUP.md` up to Test 2 (Pi OS, SSH, the libraries, I2C, camera). Then
test your hardware **on its own**, with the maker's example code, before
touching this project. If the maker's code can't make a wheel turn, nothing
here will either.

**Test:** the maker's example drives your robot.

## Step 1: Copy the template

```bash
cd ~/robot-car
cp robots/_template.py robots/my_robot.py
python3 robot_check.py my_robot
```

Rename the class (`class MyRobot(Robot)` → e.g. `class TankBot(Robot)`).
The template is already a working two-wheeled robot in dry run, so the check
passes straight away. From here on, run the check after every step.

**Test:** `robot_check.py` says *Step 1 PASS: found class ...*

## Step 2: Name and controls

Set `NAME`, then list what each input does in `CONTROLS`. Inputs:
`left_stick`, `right_stick`, `a`, `b`, `x`, `y`. Grip, trigger and the Meta
button belong to the headset (re-centre, pointer, leave).

```python
CONTROLS = [
    {"input": "left_stick",  "label": "Forward / back"},
    {"input": "right_stick", "label": "Turn"},
    {"input": "a",           "label": "Horn"},        # a button your robot uses
]
SHORTCUTS = {"x": "headlook", "y": "dashboard"}       # buttons left over -> headset actions
```

A button in `CONTROLS` must not also be in `SHORTCUTS`. The checker tells you
if it is.

**Test:** the checker prints your controls. On the Begin screen
(`/begin`), the controller drawing shows them.

## Step 3: Stop

Write `stop()` first, before anything that moves. It must stop **all**
motion at once. For a flying robot, "stop" means **hover**, not motors off.
`robot_server.py` calls it for the watchdog, the spotter Stop button, and
anything going wrong inside your file.

**Test:** the checker's *Step 4 stop* passes. With `--live`, nothing moves.

## Step 4: Drive

`drive(sticks, buttons)` is called about 25 times a second:

- `sticks["lx"]`, `["ly"]`, `["rx"]`, `["ry"]` are **-1.0 to 1.0**, with the
  dead zone, curve, speed limit and invert settings already applied.
- **Pushing a stick forward gives a NEGATIVE `ly` / `ry`.** That's the Quest's
  convention. Flip it: `throttle = -sticks["ly"]`.
- `sticks["pan"]` is the head-look camera angle in degrees, if the headset
  sent one.
- `buttons` holds only the buttons in your `CONTROLS`, `True` while held. Use
  `self.just_pressed(buttons, "a")` to act once per press.
- Return what the robot is doing as a small dict, e.g. `{"left_pct": 40,
  "right_pct": 40}`, and keep it in `self.outputs`. A non-car robot can
  describe itself instead: `{"doing": "Climbing and turning left"}` is shown on
  the spectator page.

Start with `MAX_SPEED` low (0.5).

**Test:** with the robot **on a block / props off**:
`python3 robot_check.py my_robot --live`. It tries each input for 1 second and
asks whether the robot did the right thing. A wrong direction usually means a
swapped pin or a reversed flag.

## Step 5: Sensors and readings (optional)

Describe each sensor in `sensors()`, and return its latest value from
`readings()` (called 10 times a second, so keep it fast):

```python
def sensors(self):
    return [{"id": "front", "name": "Front", "kind": "distance", "position": "front",
             "slow_cm": 40, "stop_cm": 15, "fix": "Check the front sensor: TRIG 23, ECHO 24"}]

def readings(self):
    cm = self.front.distance * 100
    state = "stop" if cm < 15 else "slow" if cm < 40 else "clear"
    return {"sensors": {"front": {"cm": round(cm, 1), "state": state}},
            "limits": {"front": 0.0 if state == "stop" else 1.0}}
```

- **kind:** `distance` (draws arcs; needs `slow_cm` and `stop_cm`), `edge`,
  `number` (a card; optional `"units"`), or `onoff`.
- **state:** `clear`, `slow`, `stop`, `edge` or `fault`. Use `fault` when the
  sensor stops answering, and treat it as blocked.
- **limits** (optional): how much motion each way is allowed, 0..1. The
  dashboard shows it as a gauge ("Forward allowed").

`status()` (once a second) can add info-panel cards: `speed_mps`,
`altitude_m`, `heading_deg`, `battery_v` or `battery_pct`.

**Important:** the readings are only for display. Limiting motion is up to
`drive()`. Look at how the car calls `limit_reverse()`.

**Test:** the checker's *Step 6* passes. In dry run, the dashboard shows your
cards and the Begin screen's checklist shows one row per sensor.

## Step 6: Losing the connection, spotter stop

`driver_left()` is called when the headset disconnects. The default is
`stop()`; the car also re-centres its camera. While `self.held` is `True`
(spotter stop), `drive()` gets all-zero sticks. **Don't start anything new
then** (e.g. ignore "take off"). Safety actions like "land" are fine.

**Test:** the checker's *Step 7* passes. Live: drive slowly, press **Stop
car** on the spectator page. The robot stops and stays stopped while you push
the sticks.

## Step 7: Headset dry run

```bash
python3 robot_server.py --robot my_robot --dry-run
```

Open `https://PI_IP:8443/begin` on the Quest and drive. Nothing real moves;
the terminal prints what would happen.

## Step 8: Live

On a block first, then on the floor:

```bash
python3 robot_server.py --robot my_robot
```

To start it on every boot: `bash autostart/install.sh --robot my_robot`.

---

## Command-line flags

Give your robot its own flags with `FLAGS = {"--slow": "half speed"}`. They
arrive in `self.flags` (e.g. `if "--slow" in self.flags:`). `robot_server.py`
refuses flags the robot doesn't list, so a typo can't silently do nothing.

## Robots with their own camera (e.g. a drone)

`camera_server.py` shows the **Pi's** camera. A robot that streams its own
video (a Tello sends H.264 over Wi-Fi) needs a small bridge that decodes its
frames and serves them at `/stream`. **That bridge isn't built yet.** Until it
is, such a robot can be driven with the Pi camera's view (fine for a
simulation, not for flying out of sight). Expect a Pi 4 to manage 720p; a Pi 3
will struggle.

## A real drone (DJI Tello EDU), in outline

Start from `robots/sim_drone.py`: it already has the right controls, the
hover-on-stop behaviour and the readings. Then:

- `pip3 install djitellopy --break-system-packages`. The **EDU** can join your
  existing Wi-Fi (its `ap` command), so the Pi stays on the same network as
  the headset. The non-EDU Tello can't.
- `start()`: `Tello().connect()`. `drive()`: `send_rc_control(lr, fb, ud, yaw)`
  with values -100..100. A → `takeoff()`, B → `land()`.
- `stop()`: `send_rc_control(0, 0, 0, 0)` (hover). `driver_left()`: hover,
  then `land()` if the headset doesn't come back within a few seconds.
- `status()`: `get_height()`, `get_battery()`, `get_yaw()`.
- **Safety:** prop guards, a clear area away from people, and land at low
  battery.

## If something goes wrong

| What you see | Why |
|---|---|
| `Can't load robots/my_robot.py: ... (my_robot.py line 42)` | A Python error on that line. `robot_check.py my_robot` shows the same. |
| `must define exactly one class based on Robot` | Rename the class, but keep `(Robot)` after it. Only one per file. |
| `Unknown flag(s)` | Add the flag to `FLAGS` in your file. |
| `robot error in drive: ...` while driving | Your `drive()` raised an error. The server stopped the robot and kept running. The message gives the line. |
| Forward goes backward | Use `-sticks["ly"]`, or swap that motor's direction pins. |
| The robot doesn't show in `--list` | The file name starts with `_`, or it isn't in `robots/`. |
| Your file breaks while other robots keep working | That's by design: a broken robot file is reported and skipped. |
