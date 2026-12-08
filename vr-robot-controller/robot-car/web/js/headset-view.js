/*
  headset-view.js - the "Headset view" pane on the spectator page: exactly
  what the driver sees in the Quest (the room through passthrough, plus the
  video screen and panels floating in it), shown next to the robot mirror.

  Why the picture comes from outside this website: the Quest browser never
  gives a web page the passthrough camera picture, so drive.js can't send
  it. The Quest itself can, by casting. This pane shows that cast, from:
    - a browser tab (Meta's casting page, oculus.com/casting, open in
      another tab on this laptop), using the browser's screen sharing, or
    - a USB HDMI capture card fed by the Quest's USB-C video output, which
      the browser sees as a webcam (no Wi-Fi used).
  Browsers allow both only on secure pages, so open this page as
  https://PI_IP:8443/spectator (SETUP.md also has a Chrome-flag way).

  The Robot | Both | Headset switch picks what's on screen (keys 1 / 2 / 3).
  In "Both", drag the bar between the views to resize them (double-click:
  equal). In full screen the switch floats at the bottom and appears when
  the mouse moves. "Crop" trims the casting page's own header and buttons
  off the picture. Choices are remembered in this browser (localStorage).
  A shared tab keeps running while "Robot" is showing, so switching back
  is instant.
*/

import { loadConfig } from "./link.js";

const CONFIG = await loadConfig();
const $ = (id) => document.getElementById(id);
const views = $("views"), sw = $("view-switch"), splitter = $("splitter"), box = $("hs-box"), canvas = $("hs-canvas"), ctx = canvas.getContext("2d");
const video = document.createElement("video");
video.muted = true; video.playsInline = true;

const VIEWS = ["robot", "both", "headset"];
const STALE_MS = 3000;          // no new picture for this long = amber dot
const FULL = { x: 0, y: 0, w: 1, h: 1 };

// ---- Remembered choices (this browser only) ---------------------------------
const KEY = "spectator.headsetView";
let saved = { view: "robot", share: 0.58, kind: null, deviceId: null, crop: null };
try {
  const stored = JSON.parse(localStorage.getItem(KEY) || "{}");
  if ("on" in stored && !("view" in stored)) stored.view = stored.on ? "both" : "robot";   // older version
  delete stored.on; delete stored.layout;
  Object.assign(saved, stored);
} catch { /* storage off */ }
if (!VIEWS.includes(saved.view)) saved.view = "robot";
if (!(saved.share >= 0.2 && saved.share <= 0.8)) saved.share = 0.58;
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* storage off */ } };

let stream = null, kind = null, lastFrame = 0;
let cropping = false, draft = null, dragFrom = null;

// =============================================================================
// ON / OFF AND LAYOUT
// =============================================================================

/** Tell spectator.js the robot area changed size, so it re-fits the mirror. */
const relayout = () => requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));

/** Robot only, both, or headset only. The cast keeps running in all three. */
function setView(v) {
  if (!VIEWS.includes(v) || v === saved.view) return;
  if (v === "robot") stopCrop(false);
  saved.view = v; save();
  update(); relayout();
  if (cropping) showDraft();
}

/** How much of the width (or height, on a tall screen) the headset view gets. */
function applyShare() {
  const both = saved.view === "both";      // alone, a view always fills the screen
  $("hs-pane").style.flexGrow = both ? saved.share : "";
  $("robot-pane").style.flexGrow = both ? 1 - saved.share : "";
}

// ---- The bar between the two views ------------------------------------------
splitter.addEventListener("pointerdown", (e) => {
  splitter.setPointerCapture(e.pointerId);
  splitter.classList.add("dragging"); views.classList.add("resizing");
  e.preventDefault();
});
splitter.addEventListener("pointermove", (e) => {
  if (!splitter.hasPointerCapture(e.pointerId)) return;
  const r = views.getBoundingClientRect();
  const across = getComputedStyle(views).flexDirection === "row";
  const f = across ? (e.clientX - r.left) / r.width : (e.clientY - r.top) / r.height;
  saved.share = Math.min(0.8, Math.max(0.2, f));
  applyShare(); relayout();
  if (cropping) showDraft();
});
const endDrag = () => { splitter.classList.remove("dragging"); views.classList.remove("resizing"); save(); };
splitter.addEventListener("pointerup", endDrag);
splitter.addEventListener("lostpointercapture", endDrag);
splitter.addEventListener("dblclick", () => { saved.share = 0.5; save(); applyShare(); relayout(); });

// ---- Full screen: the switch floats at the bottom, shown when the mouse moves
let idleTimer = 0;
function wake() {
  if (!sw.classList.contains("floating")) return;
  sw.classList.remove("idle");
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => { if (!sw.matches(":hover")) sw.classList.add("idle"); }, 2500);
}
document.addEventListener("fullscreenchange", () => {
  const full = !!document.fullscreenElement;
  if (full) { document.body.appendChild(sw); sw.classList.add("floating"); wake(); }
  else { $("full").before(sw); sw.classList.remove("floating", "idle"); }
});
document.addEventListener("pointermove", wake);
sw.addEventListener("pointerleave", wake);

// =============================================================================
// SOURCES
// =============================================================================

const canCapture = () => window.isSecureContext && !!navigator.mediaDevices;

/** Ask the browser to share a tab or window (the casting page). */
async function pickTab() {
  if (!canCapture() || !navigator.mediaDevices.getDisplayMedia) return message(insecureText());
  const opts = { video: { frameRate: { ideal: 30 } }, audio: false,
                 selfBrowserSurface: "exclude", surfaceSwitching: "include", preferCurrentTab: false };
  // Chrome normally jumps to the shared tab; this keeps the spectator page in front.
  const controller = "CaptureController" in window ? new CaptureController() : null;
  if (controller) opts.controller = controller;
  try {
    const s = await navigator.mediaDevices.getDisplayMedia(opts);
    try { controller && controller.setFocusBehavior("no-focus-change"); } catch { /* window/screen: n/a */ }
    use(s, "tab");
  } catch (e) {
    if (e.name !== "NotAllowedError") message(`Couldn't share that: ${e.message}`);
  }
}

/** Use a capture card (any camera the browser can see). */
async function pickCamera(deviceId = saved.deviceId) {
  if (!canCapture()) return message(insecureText());
  const v = { width: { ideal: 1920 }, height: { ideal: 1080 }, frameRate: { ideal: 60 } };
  try {
    let s;
    try {
      s = await navigator.mediaDevices.getUserMedia({ video: deviceId ? { ...v, deviceId: { exact: deviceId } } : v });
    } catch (e) {
      if (!deviceId || e.name !== "OverconstrainedError" && e.name !== "NotFoundError") throw e;
      s = await navigator.mediaDevices.getUserMedia({ video: v });   // remembered card unplugged: take any
    }
    saved.deviceId = s.getVideoTracks()[0].getSettings().deviceId || null; save();
    use(s, "camera");
    listCameras();
  } catch (e) {
    message(e.name === "NotAllowedError" ? "The browser was told not to use cameras on this page. Allow it from the camera icon in the address bar, then try again."
          : e.name === "NotFoundError" ? "No capture card or camera found. Check the card is plugged into this laptop."
          : e.name === "NotReadableError" ? "The capture card is busy: close OBS, Camera or any other program using it, then try again."
          : `Couldn't open the capture card: ${e.message}`);
  }
}

/** Fill the camera chooser (names only appear once a camera has been allowed). */
async function listCameras() {
  const sel = $("hs-cam");
  const cams = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "videoinput");
  sel.replaceChildren(...cams.map((d, i) => new Option(d.label || `Camera ${i + 1}`, d.deviceId, false, d.deviceId === saved.deviceId)));
  sel.hidden = !(kind === "camera" && cams.length > 1);
}

function use(s, k) {
  stopStream();
  stream = s; kind = k; saved.kind = k; save();
  lastFrame = 0;
  message("");
  video.srcObject = s;
  video.play().catch(() => {});
  const track = s.getVideoTracks()[0];
  track.addEventListener("ended", () => {           // "Stop sharing", tab closed, card unplugged
    if (stream !== s) return;
    stopStream(); update();
    message(k === "tab" ? "Sharing stopped. Choose the casting tab again to bring the headset view back." : "The capture card disconnected.");
  });
  update();
  watchFrames();
}

function stopStream() {
  if (stream) stream.getTracks().forEach(t => t.stop());
  stream = null; kind = null;
  video.srcObject = null;
}

// =============================================================================
// DRAWING - every new frame from the cast, cropped, onto the canvas
// =============================================================================

function watchFrames() {
  const s = stream;
  if ("requestVideoFrameCallback" in video) {
    const onFrame = () => { if (stream !== s) return; lastFrame = performance.now(); paint(); video.requestVideoFrameCallback(onFrame); };
    video.requestVideoFrameCallback(onFrame);
  } else {
    let t = -1;
    const loop = () => {
      if (stream !== s) return;
      if (video.currentTime !== t) { t = video.currentTime; lastFrame = performance.now(); paint(); }
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
  }
}

function paint() {
  const vw = video.videoWidth, vh = video.videoHeight;
  if (!stream || !vw) return;
  const c = cropping ? FULL : saved.crop || FULL;
  const sx = c.x * vw, sy = c.y * vh, sw = Math.max(1, c.w * vw), sh = Math.max(1, c.h * vh);
  const w = Math.round(sw), h = Math.round(sh);
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  ctx.drawImage(video, sx, sy, sw, sh, 0, 0, w, h);
  if (cropping) showDraft();
}

// =============================================================================
// CROP - drag a box over the part of the casting page that is the headset
// =============================================================================

/** Where the picture actually sits inside the canvas element (it's letterboxed). */
function pictureRect() {
  const r = canvas.getBoundingClientRect();
  const k = Math.min(r.width / canvas.width, r.height / canvas.height);
  const w = canvas.width * k, h = canvas.height * k;
  return { left: r.left + (r.width - w) / 2, top: r.top + (r.height - h) / 2, width: w, height: h };
}

/** A pointer position as a fraction (0..1) of the full picture. */
function toFrac(e) {
  const p = pictureRect();
  const clamp = (v) => Math.min(1, Math.max(0, v));
  return { x: clamp((e.clientX - p.left) / p.width), y: clamp((e.clientY - p.top) / p.height) };
}

function showDraft() {
  const p = pictureRect(), b = box.getBoundingClientRect(), d = draft || FULL;
  Object.assign($("hs-crop-rect").style, {
    left: p.left - b.left + d.x * p.width + "px", top: p.top - b.top + d.y * p.height + "px",
    width: d.w * p.width + "px", height: d.h * p.height + "px" });
}

function startCrop() {
  if (!stream) return;
  cropping = true; draft = { ...(saved.crop || FULL) };
  update(); paint();
}

function stopCrop(keep) {
  if (!cropping) return;
  cropping = false;
  if (keep) { saved.crop = draft && (draft.w < 0.999 || draft.h < 0.999) ? draft : null; save(); }
  draft = null; dragFrom = null;
  update(); paint();
}

box.addEventListener("pointerdown", (e) => {
  if (!cropping || e.target.closest("button")) return;
  dragFrom = toFrac(e); box.setPointerCapture(e.pointerId); e.preventDefault();
});
box.addEventListener("pointermove", (e) => {
  if (!cropping || !dragFrom) return;
  const p = toFrac(e);
  draft = { x: Math.min(p.x, dragFrom.x), y: Math.min(p.y, dragFrom.y),
            w: Math.abs(p.x - dragFrom.x), h: Math.abs(p.y - dragFrom.y) };
  showDraft();
});
box.addEventListener("pointerup", () => {
  if (!dragFrom) return;
  dragFrom = null;
  if (draft.w < 0.05 || draft.h < 0.05) draft = { ...FULL };       // a click, not a drag
  showDraft();
});

// =============================================================================
// WHAT'S ON SCREEN
// =============================================================================

function insecureText() {
  const host = location.hostname;
  return `Browsers only let a page show another tab or a capture card when the page is secure (https).
    Open <a href="https://${host}:${CONFIG.https_port}/spectator">https://${host}:${CONFIG.https_port}/spectator</a>
    instead and accept the certificate warning once.`;
}

function message(html) {
  const el = $("hs-msg");
  el.innerHTML = html;
  el.hidden = !html;
}

function update() {
  views.dataset.view = saved.view;
  applyShare();
  for (const b of sw.querySelectorAll("button")) b.setAttribute("aria-checked", String(b.dataset.view === saved.view));
  $("hs-setup").hidden = !!stream;
  canvas.hidden = !stream;
  $("hs-insecure").hidden = canCapture();
  $("hs-sources").hidden = !canCapture();
  $("hs-tools").hidden = !stream || cropping;
  $("hs-cam").hidden = kind !== "camera" || $("hs-cam").options.length < 2;
  $("hs-cropbar").hidden = !cropping;
  $("hs-crop-rect").hidden = !cropping;
  box.classList.toggle("cropping", cropping);
  status();
}

/** The dot + word in the pane's title: LIVE / no new picture / not connected. */
function status() {
  const dot = $("hs-dot"), word = $("hs-state");
  if (!stream) { dot.className = "dot off"; word.textContent = "not connected"; return; }
  const fresh = performance.now() - lastFrame < STALE_MS;
  dot.className = "dot " + (fresh ? "ok" : "warn");
  word.textContent = fresh ? "LIVE" : "no new picture";
}

// =============================================================================
// BUTTONS, KEYS, START-UP
// =============================================================================

$("hs-insecure").innerHTML = insecureText() + `<br><span class="muted">Or, in Chrome on this laptop: open
  <code>chrome://flags/#unsafely-treat-insecure-origin-as-secure</code>, add <code>${location.origin}</code>,
  turn it on and relaunch.</span>`;

sw.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setView(b.dataset.view); });
$("hs-pick-tab").addEventListener("click", pickTab);
$("hs-pick-cam").addEventListener("click", () => pickCamera());
$("hs-cam").addEventListener("change", (e) => pickCamera(e.target.value));
$("hs-crop").addEventListener("click", startCrop);
$("hs-change").addEventListener("click", () => { stopStream(); update(); });
$("hs-crop-ok").addEventListener("click", () => stopCrop(true));
$("hs-crop-full").addEventListener("click", () => { draft = { ...FULL }; stopCrop(true); });
$("hs-crop-cancel").addEventListener("click", () => stopCrop(false));

document.addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, select, textarea")) return;
  const k = e.key.toLowerCase();
  if (k === "1" || k === "2" || k === "3") setView(VIEWS[+k - 1]);
  else if (k === "escape" && cropping) stopCrop(false);
});

window.addEventListener("resize", () => { if (cropping) showDraft(); });
setInterval(status, 500);
update();

// A capture card that was in use last time comes back by itself (if the
// browser still has permission). A shared tab always needs a click: browsers
// never let a page start screen sharing on its own.
if (saved.view !== "robot" && saved.kind === "camera" && canCapture()) {
  try {
    const p = await navigator.permissions.query({ name: "camera" });
    if (p.state === "granted") pickCamera();
  } catch { /* permissions API missing: wait for a click */ }
}
