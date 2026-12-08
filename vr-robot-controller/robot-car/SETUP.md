# Robot Car Setup Guide (OSOYOO Pi Car, model 2020005500)

This guide takes a fresh Raspberry Pi to a car whose **wheels move** and whose
**camera shows live video in a laptop browser and in the Quest headset**
(Tests 1-3). Driving from the headset, the camera servo and the rear sensors
come after that; see "After Test 3" at the end.

**Rule for the whole project: test one layer at a time.** Each test below
adds exactly one new thing. If a test fails, the problem is in that one new
thing, not anywhere else.

---

## What's in this folder

```
robot-car/
├── SETUP.md              this guide
├── camera_server.py      camera + website (Tests 2-3); run on the Pi
├── drive_server.py       driving the car from the headset; run on the Pi
├── robot_server.py       NEW: the same for ANY robot (robots/); being tested
├── robot_check.py        checks a robot file step by step (PASS / FAIL)
├── ADD_A_ROBOT.md        how to add your own robot
├── robots/               one file per robot
│   ├── base.py           what every robot file must provide
│   ├── _template.py      copy this for a new robot
│   ├── osoyoo_car.py     the car (same code as drive_server.py)
│   └── sim_drone.py      a simulated drone, no hardware
├── autostart/
│   └── install.sh        start both programs on every boot (run once)
├── hardware/             the car's parts, one file each (each is also a test)
│   ├── camera_pan.py     front camera servo
│   ├── rear_sensor.py    the two rear ultrasonic sensors
│   └── pi_status.py      Pi temperature, load, Wi-Fi, power
├── tests/
│   ├── motor_test.py     Test 1: spins each wheel briefly
│   └── README.md         every test command in one table
└── web/                  the website, sent by camera_server.py
    ├── pages/            video.html (laptop), drive.html (headset), spectator.html (audience)
    ├── css/              how the pages look
    ├── js/               what the pages do (drive.js = the headset page)
    └── lib/three.module.min.js   3D library (Three.js, MIT licence), served
                                  by the Pi so the headset needs no internet
```

Run every command from `~/robot-car` on the Pi, e.g. `python3 tests/motor_test.py`.

## What you need

- OSOYOO Pi Car, fully assembled, with the PWM HAT seated on the Pi's 40 pins
  and the camera ribbon cable connected.
- Raspberry Pi 2, 3, 3A+ or 4. This kit doesn't support the Pi 5.
- A microSD card (16 GB or more) and a way to plug it into your laptop.
- Charged batteries for the car. **The motors run off the car's battery, not
  the Pi**, so the Pi can be on while the motors have no power.
- A laptop on the **same Wi-Fi network** the Pi will join.

---

## Step 1: Flash Raspberry Pi OS

1. Install **Raspberry Pi Imager** on your laptop (raspberrypi.com/software).
2. Choose your Pi model, then **Raspberry Pi OS (64-bit)** (Bookworm), then
   your SD card.
3. When it asks to apply OS customisation, choose **Edit Settings**:
   - **Hostname:** `picar`. This lets you use `picar.local` instead of
     looking up the IP address.
   - **Username and password:** pick them and write them down. Everyone on
     the team uses the same ones.
   - **Wireless LAN:** your Wi-Fi name and password. Set the country.
   - **Services tab:** turn on **Enable SSH**, using password authentication.
4. Write the card, put it in the Pi, turn the Pi on and wait about 2 minutes.

## Step 2: Log in from your laptop (SSH)

In PowerShell on your laptop:

```powershell
ssh USERNAME@picar.local
```

- The first time, type `yes` to trust the Pi, then enter the password.
- If `picar.local` isn't found, use the Pi's IP address instead, from your
  router's device list: `ssh USERNAME@192.168.x.x`.

Every command from here until Step 5 runs **on the Pi**, in this SSH window.

Once you're logged in, `hostname -I` prints the Pi's IP address. Write it
down; the camera test uses it.

## Step 3: Install the software

Run these lines one at a time. Each is explained below it.

```bash
sudo apt update && sudo apt upgrade -y
```
Downloads the latest list of software, then updates everything already
installed. This can take 10 or more minutes on a fresh install.

```bash
sudo apt install -y git python3-pip python3-venv i2c-tools
```
- `git`: for downloading code straight from GitHub (optional; see Step 5).
- `python3-pip`: installs Python libraries that aren't packaged by Raspberry Pi OS.
- `python3-venv`: not used by our code, but harmless to have.
- `i2c-tools`: provides `i2cdetect`, which checks the PWM HAT (Step 4).

```bash
sudo apt install -y python3-smbus
```
A low-level library for talking to I2C devices. Our code doesn't use it
directly, but some I2C tools and OSOYOO examples do.

```bash
pip3 install adafruit-circuitpython-pca9685 adafruit-blinka --break-system-packages
```
- `adafruit-circuitpython-pca9685`: the driver for the PCA9685 chip on the
  PWM HAT, which sets **motor speed**.
- `adafruit-blinka`: lets Adafruit's libraries run on a Raspberry Pi. It
  provides the `board` and `busio` modules that open the I2C bus.
- `--break-system-packages`: Raspberry Pi OS normally blocks `pip` from
  installing into the system's Python, to protect it. This flag overrides
  that. It's acceptable here because this Pi's only job is running the car.

```bash
sudo apt install -y python3-gpiozero python3-lgpio
```
- `gpiozero`: switches the Pi's GPIO pins on and off, which sets **motor
  direction**. This is the GPIO library the Raspberry Pi Foundation recommends.
- `lgpio`: the low-level library gpiozero uses underneath on this OS version.

```bash
sudo apt install -y python3-picamera2 rpicam-apps
```
- `picamera2`: the Python camera library that `camera_server.py` uses.
- `rpicam-apps`: command-line camera tools, such as `rpicam-hello` (Step 4).

```bash
pip3 install flask websockets --break-system-packages
```
- `flask`: a small web server. `camera_server.py` uses it to send video to
  your browser.
- `websockets`: a live two-way connection. It isn't used yet; the joystick
  driving step will use it.

```bash
sudo apt install -y iperf3 htop
```
Troubleshooting tools:
- `htop`: a live view of CPU and memory. Press `q` to quit. Useful to check
  whether the Pi is overloaded while streaming video.
- `iperf3`: measures Wi-Fi speed between the Pi and a laptop, if video is choppy.

```bash
sudo apt install -y vim tmux
```
- `vim`: a text editor, for quick edits on the Pi. `nano` is also built in
  and is easier for beginners.
- `tmux`: keeps programs running if your SSH connection drops (see Tips).

## Step 4: Turn on I2C and check the hardware

**Turn on I2C**, which the PWM HAT needs:

```bash
sudo raspi-config
```
Use the arrow keys: **Interface Options → I2C → Yes → OK → Finish**. Then reboot:

```bash
sudo reboot
```
Wait about 30 seconds, then log back in (Step 2).

The camera does **not** need turning on in raspi-config: this OS version
detects it automatically. There is no "Legacy Camera" option to enable.

**Check that the Pi can see the PWM HAT:**

```bash
i2cdetect -y 1
```
You should see **40** somewhere in the grid. That's the PCA9685 chip's address.
- All dashes: the HAT isn't seated properly, or I2C isn't on. Re-seat the
  HAT with the power off, and recheck raspi-config.

**Check that the Pi can see the camera:**

```bash
rpicam-hello --list-cameras
```
You should see one camera listed, with a model name and resolutions.
- "No cameras available": with the Pi **powered off**, check the ribbon
  cable at both ends. The silver contacts must face the right way: on a
  Pi 4, toward the HDMI ports, with the blue strip facing the USB ports.
  Both latches must be pushed fully closed. Then power on and try again.

## Step 5: Copy the code to the Pi

In **PowerShell on your laptop** (not the SSH window), go to the folder
that contains `robot-car`, then copy it:

```powershell
cd "$HOME\Documents\School Projects\Capstone\Capstone_Fall_2026_VirtualRobotics_Team_5\vr-robot-controller"
scp -r robot-car USERNAME@picar.local:~/
```

This puts the folder at `~/robot-car` on the Pi. Whenever you change a file
on your laptop, run the same `scp` command again to update the Pi.

**Pi set up before November 2026?** The files were reorganised into
`hardware/`, `tests/` and `web/`. `scp` adds the new folders but leaves the
old copies behind, so remove them once on the Pi (this keeps `cert.pem` and
`key.pem`, so the headset doesn't need to accept a new certificate):
```bash
cd ~/robot-car && rm -f camera_pan.py rear_sensor.py pi_status.py motor_test.py && rm -rf static __pycache__
```

*(Alternative, once this folder is pushed to GitHub: on the Pi, run
`git clone https://github.com/MKVBII/Capstone_Fall_2026_VirtualRobotics_Team_5.git`,
then `git pull` to get updates.)*

---

## Test 1: Motors (wheels move)

1. **Turn on the car's battery switch.**
2. **Put the car on a block** so the wheels spin in the air.
3. On the Pi:
   ```bash
   cd ~/robot-car
   python3 tests/motor_test.py
   ```
4. It prints `forward`, `backward`, `left`, `right`, `done`, with a short spin
   for each. **Ctrl+C** stops it at any time.

**Write down what happened on "forward":**
- [ ] The wheels really went forward.
- [ ] The wheels went backward.

On our car they went backward, so `LEFT_REVERSED` and `RIGHT_REVERSED` are
`True` in both `tests/motor_test.py` and `drive_server.py`. A different car
may need them `False`; keep the two files matching.

| What you see | What it means |
|---|---|
| Prints, but nothing moves | The battery is off or flat. The Pi is fine. |
| Only one wheel moves | That motor's wires going into the driver board. |
| "left" spins the wrong wheel | Left and right are swapped. See the comment in `tests/motor_test.py` under "ASSUMPTION WORTH CHECKING". |
| Error mentioning I2C or `busio` | Re-run `i2cdetect -y 1` (Step 4). |
| `No module named ...` | Re-run the install line from Step 3 that mentions that name. |

## Test 2: Camera in a laptop browser

1. On the Pi:
   ```bash
   cd ~/robot-car
   python3 camera_server.py
   ```
   It prints `Sensor mode: ... full view` (the camera is using its whole
   view, not a zoomed-in crop), `Camera on: 1024x768 at 45 fps`, and the two
   addresses it serves:
   ```
   Laptop:  http://<this Pi's IP>:8000
   Headset: https://<this Pi's IP>:8443/begin   (mixed reality)
   ```
   Then, every 5 seconds, it prints `camera running: 15.0 frames/s, NN KB per
   frame` (the number depends on the camera and settings). That line means the camera is working, even before you open a browser.
   The very first run also prints `Creating a self-signed https certificate`
   and makes `cert.pem` and `key.pem` in the same folder. They're reused
   after that, and `.gitignore` keeps them off GitHub.
2. On your laptop, open a browser and go to:
   ```
   http://picar.local:8000
   ```
   or `http://PI_IP:8000` using the IP from Step 2. (Plain http, no warning.)
3. You should see live video filling the window. Wave a hand in front of
   the camera to judge the delay.
4. **Tap or click the video** for full screen (hides the address bar). Tap
   again, or press Esc, to leave full screen.
5. **Ctrl+C** in the SSH window stops it and releases the camera.

| What you see | What it means |
|---|---|
| Browser can't connect | Check that the laptop is on the same Wi-Fi, try the IP instead of `picar.local`, and check that `camera_server.py` is still running. |
| `Address already in use` when starting | Another copy of `camera_server.py` (maybe an older one) is still running. Stop it with `pkill -f camera_server`, then start again. |
| Page loads but the picture is blank | Look at the SSH window. If there are no "camera running" lines, the camera isn't delivering frames; re-check Step 4. |
| Picture is upside down | In `camera_server.py`, set `ROTATE_180 = True`, copy it over again (Step 5), and restart. |
| Picture looks zoomed in | Keep `WIDTH, HEIGHT` a 4:3 size (640x480, 1024x768, 1280x960). Widescreen sizes such as 1280x720 make the camera crop to the middle of its sensor. Check that the start-up output says `Sensor mode: ... full view`. |
| "Camera in use" / "Device busy" error | Another program has the camera. Stop it, or reboot. |
| Video is choppy or delayed | Check the Pi's CPU with `htop`, or move closer to the Wi-Fi router. Lowering `FRAMES_PER_SECOND` or `WIDTH, HEIGHT` in `camera_server.py` also helps. |

## Test 3: Camera in the headset (mixed reality)

Same program as Test 2; nothing new to install. The `/begin` page (also
reachable as `/drive` and `/xr`) shows the
camera as a floating screen in your real room: the Quest's passthrough
shows your surroundings, and the screen stays where it was put, so you can
look around and look back at it. No browser window, no address bar.

**One-time Quest setting.** Browsers only allow mixed reality on "secure"
pages, and plain `http://` to the Pi doesn't count unless you tell the Quest
browser to trust it. Do this once per headset (and again if the Pi's IP
address changes):

1. In the Quest **Browser**, go to `chrome://flags`.
2. Search **insecure**. Find **Insecure origins treated as secure** and set
   it to **Enabled**.
3. In the text box under it, type the Pi's address with `http://` and port
   8000, for example `http://192.168.1.50:8000`.
4. Tap outside the box, then tap **Relaunch** at the bottom.
5. Go back to `chrome://flags` and check the setting and address were saved.

**Then, each time:**

1. Start `camera_server.py` on the Pi, exactly as in Test 2.
2. In the Quest Browser, go to:
   ```
   http://PI_IP:8000/begin
   ```
   (Typing the IP is more reliable than `picar.local` on the Quest. The link
   at the bottom of the laptop page also leads here.)
   *Backup if the setting above won't work:* `https://PI_IP:8443/begin`. The
   first time, it warns that the connection isn't private; tap **Advanced**,
   then **Proceed to … (unsafe)**.
3. You'll see a preview of the video and a blue **Enter mixed reality**
   button. Tap it. If the Quest asks for permission to use your space, allow it.
4. The browser disappears and the video floats about 1.8 m in front of you.
   A green **LIVE** tag sits under it; it turns red **NO VIDEO** if pictures
   stop arriving for 1 second.
5. **Squeeze either grip button** to bring the screen back in front of
   wherever you're facing.
6. To leave, press the **Meta button** on the right controller.

The page's 3D library comes from the Pi (`web/lib/three.module.min.js`), so
the headset doesn't need internet access. Copy the whole `robot-car`
folder, including `web/`, to the Pi.

**Latency, sharpness and motion blur** are set near the top of
`camera_server.py`:

| Setting | Default | Effect |
|---|---|---|
| `FRAMES_PER_SECOND` | 45 | Smoother, fresher pictures. The camera uses as many as it can in full view (the start-up log says how many). Set 30 if the video stutters. |
| `QUALITY` | `"HIGH"` | Detail per picture. `"VERY_HIGH"` is sharper; `"MEDIUM"` if video stutters on your Wi-Fi. |
| `SHORT_EXPOSURE` | `True` | Less motion blur; can look grainier in dim rooms. |
| `SHUTTER_US` | `2000` | Strongest motion-blur fix: a fixed shutter time (2000 = 1/500 s). `8000` (1/125 s) is brighter; `None` turns it off. Short times need a well-lit room, or the picture gets grainy. |
| `WIDTH, HEIGHT` | 1024, 768 | 1280, 960 is sharper but needs more Wi-Fi; 640, 480 allows the highest frame rate. Keep it 4:3. |

More light is the single biggest help for motion blur: in a bright room the
camera can use a short shutter without the picture getting grainy.

The Wi-Fi matters as much as the settings: put the Pi and Quest on the
**5 GHz** network, close to the router (the Pi 3B and older only do 2.4 GHz).

| What you see | What it means |
|---|---|
| Button says "Mixed reality blocked on http://" | The one-time Quest setting isn't on, or the address in its box doesn't exactly match (check `http://`, the IP and `:8000`, with nothing after the port). The page shows the exact address to type. |
| "This site can't provide a secure connection" | You typed `https://` with port 8000. Use `http://` with 8000, or `https://` with **8443**. |
| Page never finishes loading | Make sure the Pi has the latest `camera_server.py` (Step 5) and restart it. Older versions could freeze over https. |
| Button says "Mixed reality not available here" | You're not in the Quest browser, or it's out of date. Update the headset's software. |
| Button says "Problem - see below" | The text under it says what failed. Usually the `web` folder is missing on the Pi: copy the whole `robot-car` folder again (Step 5). |
| Preview shows video, but the screen in the headset is black | Leave mixed reality and look at the preview. If that's frozen too, it's the stream (see Test 2). |
| Tag says **NO VIDEO** | The Pi stopped sending pictures, or the Wi-Fi dropped. The page reconnects by itself every second. |
| Screen is too big, small, close or far | Change **Video screen size**, **Screen distance** or **Screen below eye level** in Settings (the gear under the video, or `/settings` on a laptop). |

---

## Tips

- **Find the Pi's IP:** `hostname -I` on the Pi.
- **Shut down safely before switching the power off:** `sudo shutdown now`.
  Pulling the power while the Pi is running can corrupt the SD card.
- **Keep a program running even if SSH drops:** run `tmux` first, then
  start the program inside it. If you get disconnected, log back in and run
  `tmux attach` to get back to it.
- **See which Python libraries are installed:** `pip3 list`.

## After Test 3

These are built and each has its own test. Full step-by-step instructions are
in the team's test plans; every command is also listed in `tests/README.md`.

| Step | Command (from `~/robot-car`) | What it adds |
|---|---|---|
| Pi health | `python3 hardware/pi_status.py` | Temperature, load, Wi-Fi, power readings |
| Camera servo | `python3 hardware/camera_pan.py --center`, then `python3 hardware/camera_pan.py` | Head-look camera (PWM HAT channel 15) |
| Rear sensors | `python3 hardware/rear_sensor.py --selftest`, then `python3 hardware/rear_sensor.py` | Obstacles behind (pins 38/40) and edges (pins 29/31) |
| Driving, no motors | `python3 drive_server.py --dry-run` + the headset page | Sticks reach the Pi; prints wheel values |
| Driving on a block | `python3 drive_server.py --no-floor` | Real motors, wheels in the air |
| Driving on the floor | `python3 drive_server.py` (car on the floor at start-up) | Everything together |

Run `camera_server.py` in one SSH window (or tmux pane) and `drive_server.py`
in another, both from `~/robot-car`. Once everything works, set them to start
on boot (next section) so there's nothing to run at a demo.

## Switching between drive_server.py and robot_server.py

`robot_server.py` is the general version of `drive_server.py`: the server part
is shared, and each robot is one file in `robots/` (see `ADD_A_ROBOT.md`). The
car's code in `robots/osoyoo_car.py` is the same as in `drive_server.py`, and
the pages work with either. **`drive_server.py` is kept unchanged as the
fallback** until `robot_server.py` has passed every test on the car.

Run one or the other, never both (they use the same ports):

| | Old (fallback) | New |
|---|---|---|
| No motors | `python3 drive_server.py --dry-run` | `python3 robot_server.py --robot osoyoo_car --dry-run` |
| On a block | `python3 drive_server.py --no-floor` | `python3 robot_server.py --robot osoyoo_car --no-floor` |
| On the floor | `python3 drive_server.py` | `python3 robot_server.py --robot osoyoo_car` |
| On boot | `bash autostart/install.sh` | `bash autostart/install.sh --robot osoyoo_car` |

**To try the new one:** `python3 robot_check.py osoyoo_car` (all PASS), then
repeat the driving tests above with the right-hand column. Check that:

- driving and reverse limiting feel the same;
- the rear-sensor alerts and beeps appear as before;
- the watchdog stops the car when you take the headset off;
- the spectator page's Stop button holds it;
- the session log has the same columns.

**To go back:** stop `robot_server.py` (Ctrl+C) and run `drive_server.py` as
before. If it's on boot, run `bash autostart/install.sh` (without `--robot`).
Nothing else needs undoing: the new files sit next to the old ones.

**Once it passes everything,** delete `drive_server.py` and use `--robot` everywhere.

Also try `python3 robot_server.py --robot sim_drone`. It's a simulated drone
(no hardware): A = take off, B = land. The headset, dashboard and spectator
page adapt to it with no code changes.

## Start everything when the Pi boots

Run this once on the Pi:

```bash
bash ~/robot-car/autostart/install.sh
```

From then on, `camera_server.py` and `drive_server.py` start by themselves
every time the Pi powers on, and restart if they crash. Switch on the Pi, wait
about 30 seconds, and open the pages. The script prints the exact addresses.

- **Put the car on the floor before switching on.** `drive_server.py`
  measures the floor when it starts. If you move the car afterwards, re-measure
  with `sudo systemctl restart robot-drive`. To boot with the car on a block,
  install with `bash ~/robot-car/autostart/install.sh --drive-flags "--no-floor"`.
- **The motors are live from boot.** They still only move when someone drives
  from the headset.
- **To run a program by hand** (for a test above), stop the boot copies first,
  because only one program can use the camera:
  `sudo systemctl stop robot-camera robot-drive`. They come back at the next boot.

| To... | Command |
|---|---|
| Check they're running | `systemctl status robot-camera robot-drive` |
| Watch a program's output live | `journalctl -u robot-drive -f` (or `robot-camera`), Ctrl+C to leave |
| Restart one (e.g. after copying new code) | `sudo systemctl restart robot-drive` |
| Stop both until the next boot | `sudo systemctl stop robot-camera robot-drive` |
| Change drive_server.py's flags | run `install.sh` again with `--drive-flags "..."` |
| Boot into robot_server.py instead | `bash ~/robot-car/autostart/install.sh --robot osoyoo_car` (checks the robot file first) |
| Back to drive_server.py | `bash ~/robot-car/autostart/install.sh` (no `--robot`) |
| Stop starting them on boot | `bash ~/robot-car/autostart/install.sh --remove` |

Stopping `robot-drive` stops the motors first, the same as Ctrl+C.

## The website

With both programs running, open `http://PI_IP:8000/` (laptop) or
`https://PI_IP:8443/` (Quest):

| Page | What it's for |
|---|---|
| `/` Start | Robot status, links to everything, session log (record / download CSV) |
| `/begin` Drive | Live checks, the controls, speed (**Slow 40% / Demo 60% / Full 100%**), how to stop, **Enter mixed reality** |
| `/settings` | Every setting; saved on the Pi (`settings.json`), shared with the headset |
| `/spectator` | A mirror of the driver's headset (video, alerts, dashboard, help card, settings), scaled to fit the window, for an audience (view-only). Open it as `http://PI_IP:8000/spectator` on a laptop: no certificate warning, readings come from drive_server.py's view-only port 8766. The **Robot / Both / Headset** switch at the top adds what the driver actually sees, room included (see below) |
| `/about` | What the project does, how it works, screenshots |
| `/video` | Just the video, full window |

### Showing the headset view at a demo

The switch at the top of the spectator page picks what's on screen:

- **Robot:** the car's camera and readings (the original view).
- **Headset:** exactly what the driver sees, the room through passthrough
  plus the robot's screen and panels.
- **Both:** side by side. Drag the bar between them to resize. Double-click
  it to make them equal.

Keys **1 / 2 / 3** do the same. The Quest browser never gives web pages the
passthrough picture, so the headset view comes from the Quest's own cast.
Once connected, the cast keeps running while you're on Robot, so switching
back is instant.

1. Open the spectator page as **`https://PI_IP:8443/spectator`** on the
   laptop. Browsers only allow screen sharing and capture cards on https
   pages. Accept the certificate warning once. If the readings don't connect,
   the page explains how to accept the readings certificate too.
   (Plain `http://PI_IP:8000/spectator` also works if you open
   `chrome://flags/#unsafely-treat-insecure-origin-as-secure`, add
   `http://PI_IP:8000`, enable it and relaunch Chrome.)
2. Bring the cast in, one of two ways:
   - **Wi-Fi cast:** in another tab, open `https://www.oculus.com/casting`
     (Chrome or Edge) and log in with the headset's Meta account. In the
     headset: Meta button → Quick Controls → Cast → Computer → Next, then
     allow it in that tab. Back on the spectator page, press **Choose the
     casting tab**, open the Chrome Tab list and pick it. Leave that tab
     open. The laptop needs internet for the Meta login, and the cast uses
     Wi-Fi bandwidth, so check that the car's video still runs smoothly.
   - **Capture card (wired, no Wi-Fi):** Quest USB-C → DisplayPort →
     *active* DisplayPort-to-HDMI adapter → USB HDMI capture card → laptop.
     Press **Use a capture card**. It reconnects by itself when the page
     reloads. The wired output is the left eye only, at 1080p60, with no sound.
3. Press **Crop** and drag over the headset picture to trim the casting
   page's header and buttons. It's remembered in this browser.
4. Press **Full screen** for the projector. The Robot / Both / Headset
   switch then floats at the top of the screen whenever the mouse moves,
   and hides itself after a few seconds.

**The bar along the bottom** of the spectator page is for the audience and
the spotter. It's there in every view:

- **The driver's controllers, live:** where each thumbstick is and which
  buttons are held, with what a button just did ("X: Head-look on/off").
- **What the car is doing, in words:** for example "Reversing and turning
  left", with chips for power, speed limit, camera angle and any alert.
- **Stop car** (or the **space bar**): the spotter's emergency stop. The car
  stops at once and stays stopped, whatever the sticks say. The driver hears
  two falling tones, feels a long buzz, and sees "Stopped by the spotter".
  **Release stop** lets them drive again, but only after they let go of both
  sticks, so the car can't lurch off. The space bar only ever stops.
  Anyone on the same Wi-Fi with the spectator page open can press it; that's
  fine, since stopping is the safe direction.

Test the full set-up at the venue before the demo.

In the headset, the buttons under the video are head-look, dashboard,
re-centre, help and settings: point a controller at one and pull the
trigger. On the car, X also toggles head-look and A cycles the dashboard
(change or remove these under Settings → Controls). The robot stops while
the settings panel is open. When you enter mixed reality, the controls card
opens by itself and closes once you start driving (turn this off under
Settings → Controls → Show controls on entering).
