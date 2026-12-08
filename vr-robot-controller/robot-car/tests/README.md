# tests/

Hardware and self-tests for the robot car. Run everything from `~/robot-car` on the Pi.

| Command | Checks | Needs |
|---|---|---|
| `python3 tests/motor_test.py` | Each wheel spins forward, backward, left, right | Car **on a block**, battery on |
| `python3 hardware/rear_sensor.py --selftest` | The rear-sensor rules (slow/stop/edge/fault) with made-up numbers | Nothing (runs on a laptop too) |
| `python3 hardware/rear_sensor.py --fake --log` | The live test loop with made-up readings | Nothing |
| `python3 hardware/rear_sensor.py` | Both rear sensors, live | Car on the floor |
| `python3 hardware/camera_pan.py` | Camera servo: centre, left, centre, right | Car battery on |
| `python3 hardware/pi_status.py` | Pi temperature, load, Wi-Fi, power once a second | Nothing |
| `python3 drive_server.py --dry-run --fake-sensor` | The control server with no motors and no sensors | `cert.pem`/`key.pem` (made by `camera_server.py`) |
| `python3 robot_check.py osoyoo_car --fake-sensor` | The car's robot file, step by step (PASS / FAIL) | Nothing (runs on a laptop too) |
| `python3 robot_check.py osoyoo_car --live --no-floor` | Each input for 1 s on the real car; you confirm each direction | Car **on a block** |
| `python3 robot_server.py --robot osoyoo_car --dry-run --fake-sensor` | The new general server, same as the drive_server.py row above | `cert.pem`/`key.pem` |
| `python3 robot_server.py --robot sim_drone` | A second, simulated robot: the pages adapt (A = take off, B = land, altitude / battery cards) | Nothing but the certs |
| Spectator page **Stop car** (or space) while driving `--dry-run` | Spotter stop: the terminal prints `SPOTTER STOP`, the wheels stay at 0 while the sticks are pushed, the headset shows "Stopped by the spotter"; **Release stop** prints `waiting for the sticks to be let go`, then `driving again` once both sticks are let go | Both programs + headset + a laptop |
| `bash autostart/install.sh`, then reboot | Both programs start on boot (`systemctl status robot-camera robot-drive` shows `active`) | Car on the floor |
| `sudo systemctl stop robot-drive` while driving `--dry-run` | Stopping the service stops the motors first (log ends with `motors stopped, bye`) | autostart installed |

Test one layer at a time: if a test fails, the problem is in the one new thing it adds. The full step-by-step order is in `../SETUP.md`.

## Website and headset

Run `camera_server.py` and `drive_server.py --dry-run --fake-sensor`, then open the pages in a browser:
`/` (start + session log), `/begin`, `/settings`, `/spectator`, `/about`. The headset page needs the
Quest (or Meta's Quest emulator in a desktop browser) to enter mixed reality.
