#!/usr/bin/env bash
# =============================================================================
# autostart/install.sh - start the robot's two programs every time the Pi boots.
#
# Run ONCE on the Pi (from any folder):
#     bash ~/robot-car/autostart/install.sh
# Options:
#     --robot osoyoo_car           run the NEW robot_server.py with robots/osoyoo_car.py
#                                  instead of drive_server.py (any robot file works,
#                                  e.g. --robot sim_drone). Leave it out = drive_server.py.
#     --drive-flags "--no-floor"   extra flags for the drive program, e.g.
#                                  "--no-floor", "--dry-run", "--fake-sensor"
#                                  (run the script again to change them)
#     --remove                     stop starting them on boot, and stop them now
#
# Switching back from robot_server.py to drive_server.py: run this script
# again WITHOUT --robot. Nothing else changes.
#
# What it sets up (two systemd services, the Pi's standard way to run
# programs in the background):
#     robot-camera   camera_server.py   video + the website (ports 8000 / 8443)
#     robot-drive    drive_server.py    controls + sensors  (ports 8765 / 8766)
#                    (or robot_server.py --robot NAME, with --robot)
# Each one restarts by itself if it crashes. Their printed output goes to the
# system log: see "Useful commands" at the end, or SETUP.md.
#
# IMPORTANT: drive_server.py measures the floor when it starts, so at boot the
# car must be ON THE FLOOR with nothing behind it (or install with
# --drive-flags "--no-floor"). After moving it, re-measure with:
#     sudo systemctl restart robot-drive
# =============================================================================
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # the robot-car folder
RUN_AS="$(id -un)"                                       # the user running this script
DRIVE_FLAGS=""
ROBOT=""
REMOVE=0

while [ $# -gt 0 ]; do
  case "$1" in
    --drive-flags) DRIVE_FLAGS="${2:-}"; shift 2 ;;
    --robot) ROBOT="${2:-}"; shift 2 ;;
    --remove) REMOVE=1; shift ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (try --help)"; exit 1 ;;
  esac
done

if [ "$REMOVE" = 1 ]; then
  sudo systemctl disable --now robot-drive robot-camera 2>/dev/null || true
  sudo rm -f /etc/systemd/system/robot-camera.service /etc/systemd/system/robot-drive.service
  sudo systemctl daemon-reload
  echo "Removed. The programs no longer start on boot; run them by hand as before."
  exit 0
fi

if [ "$RUN_AS" = "root" ]; then
  echo "Run this as your normal user (without sudo); it asks for sudo itself."; exit 1
fi
for f in camera_server.py drive_server.py; do
  [ -f "$DIR/$f" ] || { echo "Can't find $DIR/$f - is this script inside the robot-car folder?"; exit 1; }
done

# Which drive program: the original drive_server.py, or robot_server.py + a robot file.
if [ -n "$ROBOT" ]; then
  [ -f "$DIR/robots/$ROBOT.py" ] || { echo "No robots/$ROBOT.py. Robot files: $(cd "$DIR/robots" && ls [!_]*.py 2>/dev/null | grep -v base.py | sed 's/\.py//' | tr '\n' ' ')"; exit 1; }
  echo "Checking robots/$ROBOT.py first (dry run)..."
  if ! (cd "$DIR" && python3 robot_check.py "$ROBOT" $( [ "$ROBOT" = osoyoo_car ] && echo --fake-sensor ) >/tmp/robot_check.txt 2>&1); then
    cat /tmp/robot_check.txt; echo; echo "robot_check.py failed: not installing. Fix the FAILs above first."; exit 1
  fi
  DRIVE_CMD="$DIR/robot_server.py --robot $ROBOT"
  DRIVE_NAME="robot_server.py --robot $ROBOT"
else
  DRIVE_CMD="$DIR/drive_server.py"
  DRIVE_NAME="drive_server.py"
fi

# Stop any copies started by hand: only one program can use the camera.
pkill -f "$DIR/camera_server.py" 2>/dev/null || true
pkill -f "python3 camera_server.py" 2>/dev/null || true
pkill -INT -f "python3 drive_server.py" 2>/dev/null || true
pkill -INT -f "python3 robot_server.py" 2>/dev/null || true

echo "Installing services for $DIR (as user $RUN_AS)..."

sudo tee /etc/systemd/system/robot-camera.service >/dev/null <<EOF
# Made by robot-car/autostart/install.sh - run it again to change this.
[Unit]
Description=VR Robot Controller: camera + website (camera_server.py)
Wants=network-online.target
After=network-online.target

[Service]
User=$RUN_AS
WorkingDirectory=$DIR
ExecStart=/usr/bin/python3 $DIR/camera_server.py
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo tee /etc/systemd/system/robot-drive.service >/dev/null <<EOF
# Made by robot-car/autostart/install.sh - run it again to change this.
[Unit]
Description=VR Robot Controller: controls + sensors ($DRIVE_NAME)
Wants=network-online.target robot-camera.service
After=network-online.target robot-camera.service
StartLimitIntervalSec=0

[Service]
User=$RUN_AS
WorkingDirectory=$DIR
# The https certificate is made by camera_server.py on its very first run:
# wait up to 30 s for it.
# (No \$ signs in here: systemd would treat them as its own variables.)
ExecStartPre=/usr/bin/timeout 30 /bin/sh -c 'until [ -f cert.pem ] && [ -f key.pem ]; do sleep 1; done'
ExecStart=/usr/bin/python3 $DRIVE_CMD $DRIVE_FLAGS
# Ctrl+C-style stop, so the motors are switched off on the way out.
KillSignal=SIGINT
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable robot-camera robot-drive >/dev/null
sudo systemctl restart robot-camera
sudo systemctl restart robot-drive

sleep 4
IP="$(hostname -I | awk '{print $1}')"
echo
for s in robot-camera robot-drive; do
  printf "  %-13s %s\n" "$s" "$(systemctl is-active $s)"
done
cat <<EOF

Done: both programs now start whenever the Pi boots.
  Drive program: $DRIVE_NAME $DRIVE_FLAGS
  Headset:      https://$IP:8443/begin
  Spectator:    https://$IP:8443/spectator   (laptop)
  Start screen: http://$IP:8000/

Useful commands:
  systemctl status robot-camera robot-drive    are they running?
  journalctl -u robot-drive -f                 watch drive_server.py's output (Ctrl+C to leave)
  sudo systemctl restart robot-drive           re-measure the floor after moving the car
  sudo systemctl stop robot-camera robot-drive stop both until the next boot (to run them by hand)
  bash $DIR/autostart/install.sh               switch back to drive_server.py (if you used --robot)
  bash $DIR/autostart/install.sh --remove      stop starting them on boot
EOF
