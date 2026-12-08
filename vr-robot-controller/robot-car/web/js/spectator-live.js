/*
  spectator-live.js - the bar along the bottom of the spectator page, so an
  audience can follow along without anyone narrating:

    - the driver's two controllers, live: where each thumbstick is, and
      which buttons are held (with what that button does);
    - one plain-English line saying what the car is doing ("Driving
      forward and turning left"), plus small chips (power, speed limit,
      camera angle) and any alert;
    - the spotter's Stop button (or the space bar): holds the car stopped
      until "Release stop" is pressed. drive_server.py enforces it, and the
      car only drives again once the driver has let go of both sticks.

  Data: the driver's "ui" message (sticks, pressed buttons, head-look...),
  passed on by drive_server.py, and the "readings" message (what the wheels
  are actually being told, the spotter-stop state). Used by spectator.js,
  which calls updateLive() 4 times a second.
*/

import { controlsFor } from "./controls.js";

const $ = (id) => document.getElementById(id);
const canvas = $("live-hands"), ctx = canvas.getContext("2d");
const stopBtn = $("stop-btn");
let link = null;
let stopSentAt = 0;                 // when Stop was pressed (for "Stopping..." until the Pi confirms)
const lastPress = { left: null, right: null };   // {text, at}: the last button pressed, shown briefly

/**
 * Hook up the Stop button and the space bar.
 * @param {DriveLink} theLink  the spectator page's connection to drive_server.py
 */
export function setupLive(theLink) {
  link = theLink;
  stopBtn.addEventListener("click", () => (hold() === "spotter" ? release() : stop()));
  document.addEventListener("keydown", (e) => {
    if (e.code !== "Space" || e.repeat || e.target.closest("input, select, textarea")) return;
    e.preventDefault();                       // don't also "click" whatever has focus
    stop();                                   // space only ever STOPS; releasing needs the button
  });
}

function stop() { link.send({ type: "stop" }); stopSentAt = performance.now(); updateStop(); }
function release() { link.send({ type: "resume" }); }
const hold = () => (link.readingsFresh && link.readings && link.readings.hold) || null;

// =============================================================================
// STOP BUTTON
// =============================================================================

function updateStop() {
  const h = hold(), waiting = !h && performance.now() - stopSentAt < 1500;
  stopBtn.disabled = !link.open;
  stopBtn.classList.toggle("held", h === "spotter");
  stopBtn.innerHTML = h === "spotter" ? "Release stop"
    : waiting ? "Stopping..."
    : `<span class="square" aria-hidden="true"></span>Stop ${link.robot && !/car/i.test(link.robot.name) ? "robot" : "car"} <kbd>Space</kbd>`;
  stopBtn.title = !link.open ? "Not connected to the robot"
    : h === "spotter" ? "The car is held stopped. Release it when it's safe; it drives again once the driver lets go of the sticks."
    : "Stop the car at once (space bar)";
}

// =============================================================================
// THE PLAIN-ENGLISH LINE
// =============================================================================

/**
 * What the car is doing, in words, plus chips and a level for the dot.
 * @returns {{text: string, level: string, chips: string[]}}
 */
function describe(ui, alert, settings) {
  const chips = [];
  if (!link.open) return { text: "Waiting for the robot...", level: "off", chips };
  const r = link.readingsFresh ? link.readings : null;
  if (r && r.hold === "spotter") return { text: "Stopped by the spotter", level: "danger", chips };
  const robotWord = link.robot && /car/i.test(link.robot.name) ? "car" : "robot";
  if (!ui.driver) return { text: "No one is driving", level: "off", chips };
  if (!ui.in_mr) return { text: "The driver is on the begin screen, getting ready", level: "off", chips };
  if (r && r.hold === "center")
    return { text: "Stop released: waiting for the driver to let go of the sticks", level: "warn", chips };
  if (ui.settings_open) return { text: `The driver has the settings open, so the ${robotWord} is paused`, level: "off", chips };

  const limit = ui.speed_limit ?? settings.speed_limit;
  if (limit < 100) chips.push(`Speed limit ${limit}%`);
  if (ui.head_look) {
    const pan = Math.round(ui.pan || 0);
    chips.push(Math.abs(pan) < 5 ? "Camera follows head: ahead" : `Camera follows head: ${Math.abs(pan)}° ${pan > 0 ? "right" : "left"}`);
  }
  if (ui.help_open) chips.push("Controls card open");

  if (!r) return { text: "Waiting for readings...", level: "off", chips };
  const level = alert.level === "danger" || alert.level === "warn" ? alert.level : "ok";
  if (r.doing) return { text: r.doing, level, chips };          // the robot describes itself (e.g. a drone)
  if (r.left_pct == null) return { text: "Ready", level, chips };
  const L = r.left_pct || 0, R = r.right_pct || 0;
  const fwd = (L + R) / 2, turn = (L - R) / 2;          // turn > 0: the car swings right
  if (Math.max(Math.abs(L), Math.abs(R)) < 3) return { text: robotWord === "car" ? "Car stopped" : "Stopped", level: "ok", chips };
  chips.unshift(`Power ${Math.round(Math.max(Math.abs(L), Math.abs(R)))}%`);
  const side = turn > 0 ? "right" : "left";
  let text;
  if (Math.abs(fwd) < 8) text = `Spinning on the spot to the ${side}`;
  else {
    text = fwd > 0 ? "Driving forward" : "Reversing";
    if (Math.abs(turn) > 8) text += ` and turning ${side}`;
  }
  return { text, level, chips };
}

// =============================================================================
// THE CONTROLLERS
// =============================================================================

/** CSS colour tokens, so the drawing follows light / dark mode. */
function colours() {
  const cs = getComputedStyle(document.documentElement), v = (n) => cs.getPropertyValue(n).trim();
  return { text: v("--text"), muted: v("--muted"), accent: v("--accent"), accentText: v("--accent-text"),
           surface: v("--surface-2"), border: v("--border") };
}

/** One controller: stick (with a dot where it is), two face buttons, grip and trigger. */
function drawHand(x0, hand, live, labels, c) {
  const pressed = live.pressed, stick = live.sticks[hand] || [0, 0];
  const on = (k) => pressed.has(`${hand}:${k}`);
  const W = 300, H = 200;
  ctx.save(); ctx.translate(x0, 0);

  // Name + what the stick does.
  const name = hand === "left" ? "Left" : "Right";
  ctx.fillStyle = c.text; ctx.font = "700 24px system-ui, sans-serif"; ctx.textAlign = "left";
  ctx.fillText(name, 12, 30);
  const nameW = ctx.measureText(name).width;
  // What the stick does, shrunk (then shortened) to fit this controller's width.
  let text = labels.stick ? "stick: " + labels.stick : "", size = 20;
  const room = W - 34 - nameW;
  ctx.font = `${size}px system-ui, sans-serif`;
  while (size > 14 && ctx.measureText(text).width > room) ctx.font = `${--size}px system-ui, sans-serif`;
  while (text.length > 4 && ctx.measureText(text).width > room) text = text.slice(0, -2) + "…";
  ctx.fillStyle = c.muted;
  ctx.fillText(text, 22 + nameW, 30);

  // Thumbstick: ring + dot.
  const cx = 70, cy = 115, rr = 50;
  ctx.lineWidth = 3; ctx.strokeStyle = on("stick") ? c.accent : c.border;
  ctx.fillStyle = c.surface;
  ctx.beginPath(); ctx.arc(cx, cy, rr, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
  ctx.strokeStyle = c.border; ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(cx - rr, cy); ctx.lineTo(cx + rr, cy); ctx.moveTo(cx, cy - rr); ctx.lineTo(cx, cy + rr); ctx.stroke();
  ctx.fillStyle = on("stick") ? c.accent : c.muted;
  ctx.beginPath(); ctx.arc(cx + stick[0] * (rr - 16), cy + stick[1] * (rr - 16), 16, 0, Math.PI * 2); ctx.fill();

  // Face buttons (X/Y or A/B).
  const [b1, b2] = hand === "left" ? ["x", "y"] : ["a", "b"];
  const button = (k, bx, by) => {
    ctx.fillStyle = on(k) ? c.accent : c.surface; ctx.strokeStyle = on(k) ? c.accent : c.border; ctx.lineWidth = 3;
    ctx.beginPath(); ctx.arc(bx, by, 22, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.fillStyle = on(k) ? c.accentText : c.text; ctx.font = "700 22px system-ui, sans-serif"; ctx.textAlign = "center";
    ctx.fillText(k.toUpperCase(), bx, by + 8);
  };
  button(b1, 165, 135); button(b2, 165, 82);

  // Grip and trigger pills.
  const pill = (k, name, py) => {
    ctx.fillStyle = on(k) ? c.accent : c.surface; ctx.strokeStyle = on(k) ? c.accent : c.border; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.roundRect(210, py - 19, 84, 38, 19); ctx.fill(); ctx.stroke();
    ctx.fillStyle = on(k) ? c.accentText : c.muted; ctx.font = "600 18px system-ui, sans-serif"; ctx.textAlign = "center";
    ctx.fillText(name, 252, py + 6);
  };
  pill("trigger", "Trigger", 82); pill("grip", "Grip", 135);

  // What the last button pressed does, for a moment.
  const lp = lastPress[hand];
  if (lp && performance.now() - lp.at < 2500) {
    ctx.fillStyle = c.accent; ctx.font = "600 19px system-ui, sans-serif"; ctx.textAlign = "left";
    ctx.fillText(lp.text, 12, H - 8);
  }
  ctx.restore();
  return W;
}

let prevPressed = new Set();
/** Remember what a newly pressed button does, to show under that controller. */
function notePresses(pressed, robot, settings) {
  const c = controlsFor(robot, settings.shortcuts);
  const label = (hand, key) => {
    const item = c[hand].find(i => i.key === key);
    return item && item.label !== "Not used" ? item.label : null;
  };
  for (const p of pressed) {
    if (prevPressed.has(p)) continue;
    const [hand, key] = p.split(":");
    if (key === "stick" || (hand !== "left" && hand !== "right")) continue;
    const what = label(hand, key);
    if (what) lastPress[hand] = { text: `${key.length === 1 ? key.toUpperCase() : key[0].toUpperCase() + key.slice(1)}: ${what}`, at: performance.now() };
  }
  prevPressed = new Set(pressed);
}

// =============================================================================
// EVERY UPDATE
// =============================================================================

/**
 * Redraw the bar (spectator.js calls this 4 times a second).
 * @param {object} ui        what the headset is showing (link.ui or the defaults)
 * @param {object} alert     from readings.js alertFor()
 * @param {object} settings  the saved settings
 */
export function updateLive(ui, alert, settings) {
  updateStop();
  const d = describe(ui, alert, settings);
  $("live-line").textContent = d.text;
  $("live-dot").className = "dot " + d.level;
  const alertText = alert.level === "warn" || alert.level === "danger" || alert.level === "off" ? alert.text : "";
  const showAlert = alertText && alertText !== d.text && !/spotter|Let go of both/.test(alertText);
  $("live-chips").innerHTML = (showAlert ? `<span class="chip ${alert.level}">${alertText}</span>` : "") +
    d.chips.map(t => `<span class="chip">${t}</span>`).join("");

  drawHands(ui, settings);
}

/**
 * Just the controllers. spectator.js also calls this on every "ui" message
 * (up to 10 a second), so the sticks move smoothly. Greyed out while no
 * one is driving in mixed reality.
 */
export function drawHands(ui, settings) {
  if (!link) return;
  const driving = link.open && ui.driver && ui.in_mr;
  canvas.classList.toggle("idle", !driving);
  const live = { pressed: new Set(driving ? ui.pressed || [] : []), sticks: driving ? ui.sticks || {} : {} };
  notePresses(live.pressed, link.robot, settings);
  const c = controlsFor(link.robot, settings.shortcuts);
  const stickLabel = (hand) => (c[hand].find(i => i.key === "stick") || {}).label || "";
  const col = colours();
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  drawHand(0, "left", live, { stick: stickLabel("left") }, col);
  drawHand(330, "right", live, { stick: stickLabel("right") }, col);
}
