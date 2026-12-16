//  Quest-controlled mini drone - stabilized firmware
//  AP "drone-test" / "dronetest", page at http://192.168.4.1
//  Library needed: "WebSockets" by Markus Sattler
//
//  TWO MODES:
//    manual  - the old bench harness, drive each motor directly
//    stab    - throttle + PD attitude hold
#include <WiFi.h>
#include <WebServer.h>
#include <WebSocketsServer.h>
#include <Wire.h>
#include <esp_system.h>
#include <math.h>

// ---------------------------------------------------------------- pins
// Physical position -> index into PINS[] and duty[].
// The web page still labels these M1..M4 in PINS[] order.
const int PINS[4] = {25, 32, 19, 18};   // M1=25  M2=32  M3=19  M4=18
const int FR = 0;    // front right, pin 25
const int RR = 1;    // rear  right, pin 32
const int RL = 2;    // rear  left,  pin 19
const int FL = 3;    // front left,  pin 18

const int SDA_PIN = 13;
const int SCL_PIN = 14;

// ------------------------------------------------------------ hardware
const char* AP_SSID = "drone-test";
const char* AP_PASS = "dronetest";
const int   PWM_HZ   = 25000;
const int   PWM_BITS = 8;
const int   MPU      = 0x68;

// ------------------------------------------------------------- control
const unsigned long STEP_US   = 4000;   // 250 Hz control loop
const float  ALPHA            = 0.98;   // complementary filter weight
const float  MAX_TILT_DEG     = 60.0;   // past this, cut the throttle
const int    MAX_THROTTLE     = 220;    // headroom for corrections
const unsigned long FAILSAFE_MS = 1000;

// Tunable live from the web page. Start low and work up.
float KP      = 1.0;    // output counts per degree of tilt
float KD      = 0.15;   // output counts per deg/s of rotation
float KYAW    = 0.5;    // output counts per deg/s of yaw rate error

// --- SIGNS -----------------------------------------------------------
// Every one of these is "+1 until the tilt test says otherwise".
// Flip a sign, re-upload, re-test. Do not guess your way past this.
const float ROLL_SIGN  = +1.0;   // + when the drone is rolled RIGHT
const float PITCH_SIGN = +1.0;   // + when the drone is NOSE DOWN
const float GR_SIGN    = +1.0;   // gyro, + when rolling right
const float GP_SIGN    = +1.0;   // gyro, + when pitching nose down
const float GY_SIGN    = +1.0;   // gyro, + when yawing right
const int   YAW_MIX    = +1;     // +1 if FL and RR spin clockwise

// ---------------------------------------------------------------- state
WebServer        http(80);
WebSocketsServer ws(81);

int   duty[4]   = {0, 0, 0, 0};
bool  stabMode  = false;
int   throttle  = 0;
float yawCmd    = 0.0;          // deg/s the pilot is asking for

float roll = 0, pitch = 0;      // degrees, fused, absolute
float rollTrim = 0, pitchTrim = 0;   // what the frame calls level
float gr = 0, gp = 0, gy = 0;   // deg/s, bias-corrected
float grBias = 0, gpBias = 0, gyBias = 0;

String IMUBootStatus = "";
String lastEvent     = "";
unsigned long lastMsg  = 0;
unsigned long lastStep = 0;
unsigned long lastTel  = 0;

// =====================================================================
//  page
// =====================================================================
const char PAGE[] PROGMEM = R"HTML(
<!DOCTYPE html><html><head>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Drone</title>
<style>
body{font-family:system-ui;margin:14px;background:#111;color:#eee}
.row{margin:14px 0}
input[type=range]{width:100%}
input[type=range]:disabled{opacity:.3}
input[type=number]{width:70px;font-size:16px;padding:4px;background:#222;color:#eee;border:1px solid #555;border-radius:4px}
button{font-size:17px;padding:9px 16px;margin-right:8px;border-radius:6px;border:2px solid #555;background:#333;color:#ccc}
button.on{background:#1d7a4f;color:#fff;border-color:#2fd188}
#stop{background:#c00;color:#fff;font-size:22px;padding:14px 28px;border-color:#f66}
#cal{font-size:17px}
#att{font-family:monospace;font-size:19px;margin:12px 0;line-height:1.5}
#duty{font-family:monospace;font-size:15px;margin:8px 0}
#log{white-space:pre-wrap;font-family:monospace;font-size:12px;background:#000;padding:8px;height:130px;overflow:auto}
</style></head><body>
<h2>Drone</h2>
<button id="stop">STOP</button>
<button id="cal">zero gyro</button>
<button id="lvl">set level</button>
<button id="imu">IMU</button>

<div class="row">
<button class="on" id="mman">manual</button>
<button id="mstab">stabilized</button>
</div>

<div id="att">roll&nbsp;&nbsp;--<br>pitch&nbsp;--</div>

<div class="row" id="selrow">Send to:
<button class="sel" id="b0">M1</button>
<button class="sel" id="b1">M2</button>
<button class="sel" id="b2">M3</button>
<button class="sel" id="b3">M4</button>
</div>

<div class="row">Throttle <span id="val">0</span>
<input type="range" id="slider" min="0" max="255" value="0" disabled></div>

<div class="row">
Kp <input type="number" id="kp" step="0.1" value="1.0">
Kd <input type="number" id="kd" step="0.01" value="0.15">
Ky <input type="number" id="ky" step="0.1" value="0.5">
<button id="send">set gains</button>
</div>

<div id="duty">duty  --</div>
<div id="log"></div>

<script>
var ws = new WebSocket('ws://' + location.hostname + ':81/');
var sel = [false,false,false,false];
var stab = false;
function log(t){var l=document.getElementById('log');l.textContent += t + '\n';l.scrollTop=l.scrollHeight;}
function id(x){return document.getElementById(x);}
function refresh(){
  var any = stab || sel[0] || sel[1] || sel[2] || sel[3];
  id('slider').disabled = !any;
  id('selrow').style.opacity = stab ? 0.3 : 1;
}
ws.onopen  = function(){ log('connected'); };
ws.onclose = function(){ log('DISCONNECTED'); };
ws.onmessage = function(e){
  var d = e.data;
  if (d.indexOf('att ') === 0) {
    var p = d.split(' ');
    id('att').innerHTML = 'roll&nbsp;&nbsp;' + p[1] + '<br>pitch&nbsp;' + p[2];
    return;
  }
  if (d.indexOf('duty') === 0) { id('duty').textContent = d; return; }
  if (d.indexOf('CUTOUT') === 0) { id('slider').value = 0; id('val').textContent = 0; }
  log(d);
};
for (var i=0;i<4;i++){
  (function(n){
    id('b'+n).onclick = function(){
      sel[n] = !sel[n];
      this.className = sel[n] ? 'on' : '';
      refresh();
    };
  })(i);
}
id('slider').oninput = function(){
  var v = this.value;
  id('val').textContent = v;
  if (stab) { ws.send('t:' + v); return; }
  var mask = 0;
  for (var i=0;i<4;i++) if (sel[i]) mask |= (1<<i);
  if (mask === 0) return;
  ws.send('g:' + mask + ':' + v);
};
id('stop').onclick = function(){
  ws.send('s');
  id('slider').value = 0; id('val').textContent = 0;
};
id('cal').onclick  = function(){ ws.send('cal'); };
id('lvl').onclick  = function(){ ws.send('lvl'); };
id('imu').onclick  = function(){ ws.send('i'); };
id('mman').onclick = function(){ stab=false; this.className='on'; id('mstab').className=''; ws.send('mode:man'); refresh(); };
id('mstab').onclick= function(){ stab=true;  this.className='on'; id('mman').className='';  ws.send('mode:stab'); refresh(); };
id('send').onclick = function(){
  ws.send('k:' + id('kp').value + ':' + id('kd').value + ':' + id('ky').value);
};
setInterval(function(){ if (ws.readyState === 1) ws.send('h'); }, 200);
</script></body></html>
)HTML";

//  helpers
void broadcast(String s) { ws.broadcastTXT(s); }
void sendTo(uint8_t num, String s) { ws.sendTXT(num, s); }

String resetReason() {
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON:  return "power-on";
    case ESP_RST_BROWNOUT: return "BROWNOUT";
    case ESP_RST_PANIC:    return "crash";
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT:      return "watchdog";
    case ESP_RST_EXT:      return "external reset";
    default:               return "unknown";
  }
}

void applyAll() { for (int i = 0; i < 4; i++) ledcWrite(PINS[i], duty[i]); }

void stopAll() {
  for (int i = 0; i < 4; i++) duty[i] = 0;
  applyAll();
}

String dutyLine() {
  String s = "duty";
  for (int i = 0; i < 4; i++) { s += "  "; s += (i + 1); s += "="; s += duty[i]; }
  return s;
}

void cutout(String why) {                           // throttle to zero, motors off
  throttle = 0;
  stopAll();
  broadcast("CUTOUT (" + why + ")");
}

// ------------------------------------------------------------- the IMU
int16_t readWord() {
  uint8_t hi = Wire.read();
  uint8_t lo = Wire.read();
  return (int16_t)((hi << 8) | lo);
}

// Fills ax..gz in g and deg/s. Returns false if the IMU didn't answer.
bool readIMU(float &ax, float &ay, float &az, float &rx, float &ry, float &rz) {
  Wire.beginTransmission(MPU);
  Wire.write(0x3B);
  Wire.endTransmission(false);
  if (Wire.requestFrom(MPU, 14, true) != 14) return false;
  int16_t rax = readWord(), ray = readWord(), raz = readWord();
  readWord();                                   // temperature, skipped
  int16_t rgx = readWord(), rgy = readWord(), rgz = readWord();
  ax = rax / 16384.0;  ay = ray / 16384.0;  az = raz / 16384.0;
  rx = rgx / 131.0;    ry = rgy / 131.0;    rz = rgz / 131.0;
  return true;
}

String imuLine() {
  float ax, ay, az, rx, ry, rz;
  if (!readIMU(ax, ay, az, rx, ry, rz)) return "IMU: no response";
  String s = "accel ";
  s += String(ax, 2) + " " + String(ay, 2) + " " + String(az, 2);
  s += "   gyro ";
  s += String(rx, 1) + " " + String(ry, 1) + " " + String(rz, 1);
  return s;
}

// Average a few hundred samples sitting still, so the gyro reads zero at rest.
void calibrateGyro() {
  const int N = 400;
  double sx = 0, sy = 0, sz = 0;
  int got = 0;
  for (int i = 0; i < N; i++) {
    float ax, ay, az, rx, ry, rz;
    if (readIMU(ax, ay, az, rx, ry, rz)) { sx += rx; sy += ry; sz += rz; got++; }
    delay(3);
  }
  if (got > 50) { grBias = sx / got; gpBias = sy / got; gyBias = sz / got; }
}

// Seed the filter from gravity so it doesn't start 90 degrees out.
void seedAngles() {
  float ax, ay, az, rx, ry, rz;
  if (!readIMU(ax, ay, az, rx, ry, rz)) return;
  roll  = ROLL_SIGN  * atan2(ay, az) * 57.29578;
  pitch = PITCH_SIGN * atan2(-ax, sqrt(ay * ay + az * az)) * 57.29578;
}

// =====================================================================
//  the control step - runs every 4 ms
// =====================================================================
void controlStep() {
  float ax, ay, az, rx, ry, rz;
  if (!readIMU(ax, ay, az, rx, ry, rz)) {
    if (throttle > 0) cutout("IMU lost");
    return;
  }

  const float dt = STEP_US / 1000000.0;

  gr = GR_SIGN * (rx - grBias);                 // deg/s, + rolling right
  gp = GP_SIGN * (ry - gpBias);                 // deg/s, + nose dropping
  gy = GY_SIGN * (rz - gyBias);                 // deg/s, + yawing right

  float accRoll  = ROLL_SIGN  * atan2(ay, az) * 57.29578;
  float accPitch = PITCH_SIGN * atan2(-ax, sqrt(ay * ay + az * az)) * 57.29578;

  // gyro for the short term, accelerometer slowly pulling it back to truth
  roll  = ALPHA * (roll  + gr * dt) + (1 - ALPHA) * accRoll;
  pitch = ALPHA * (pitch + gp * dt) + (1 - ALPHA) * accPitch;

  if (throttle <= 0) { stopAll(); return; }         // throttle at zero = motors off

  if (fabs(roll) > MAX_TILT_DEG || fabs(pitch) > MAX_TILT_DEG) {
    cutout("tilt > " + String((int)MAX_TILT_DEG) + " deg");
    return;
  }

  // r positive -> boost the RIGHT pair.  p positive -> boost the FRONT pair.
  // trim removes any IMU mounting error - the cutoff above stays on the real angle
  float r = KP * (roll  - rollTrim)  + KD * gr;
  float p = KP * (pitch - pitchTrim) + KD * gp;
  float y = KYAW * (yawCmd - gy);

  int base = throttle;

  float m[4];
  m[FL] = base - r + p - YAW_MIX * y;
  m[FR] = base + r + p + YAW_MIX * y;
  m[RR] = base + r - p - YAW_MIX * y;
  m[RL] = base - r - p + YAW_MIX * y;

  for (int i = 0; i < 4; i++) {
    int v = (int)lround(m[i]);
    if (v < 0)   v = 0;
    if (v > 255) v = 255;
    duty[i] = v;
  }
  applyAll();
}

// =====================================================================
//  websocket
// =====================================================================
void onWs(uint8_t num, WStype_t type, uint8_t* payload, size_t len) {
  if (type == WStype_DISCONNECTED) { cutout("link closed"); return; }
  if (type == WStype_CONNECTED) {
    lastMsg = millis();
    sendTo(num, "hello - " + IMUBootStatus + "  reset: " + resetReason());
    return;
  }
  if (type != WStype_TEXT) return;

  lastMsg = millis();
  String msg = "";
  for (size_t i = 0; i < len; i++) msg += (char)payload[i];

  if (msg == "h") return;

  if (msg == "s")   { cutout("stop button"); return; }
  if (msg == "i")   { sendTo(num, imuLine()); return; }
  if (msg == "lvl") {                               // call the current attitude level
    if (fabs(roll) > 20.0 || fabs(pitch) > 20.0) {
      broadcast("refused: more than 20 deg off level, put it down flat first");
      return;
    }
    rollTrim  = roll;
    pitchTrim = pitch;
    broadcast("level set: roll " + String(rollTrim, 1) + "  pitch " + String(pitchTrim, 1));
    return;
  }
  if (msg == "cal") {                               // keep it still while this runs
    cutout("calibrating");
    calibrateGyro();
    seedAngles();
    broadcast("gyro zeroed, angles seeded");
    return;
  }

  if (msg == "mode:man")  { cutout("mode change"); stabMode = false; broadcast("mode: manual"); return; }
  if (msg == "mode:stab") { cutout("mode change"); stabMode = true;  broadcast("mode: stabilized"); return; }

  if (msg.startsWith("t:")) {                       // stabilized throttle
    int v = msg.substring(2).toInt();
    if (v < 0) v = 0;
    if (v > MAX_THROTTLE) v = MAX_THROTTLE;         // leave room for corrections
    throttle = v;
    return;
  }

  if (msg.startsWith("k:")) {                       // k:<kp>:<kd>:<kyaw>
    int a = msg.indexOf(':', 2);
    int b = msg.indexOf(':', a + 1);
    if (a < 0 || b < 0) return;
    KP   = msg.substring(2, a).toFloat();
    KD   = msg.substring(a + 1, b).toFloat();
    KYAW = msg.substring(b + 1).toFloat();
    broadcast("gains Kp=" + String(KP, 2) + " Kd=" + String(KD, 3) + " Ky=" + String(KYAW, 2));
    return;
  }

  // ---- manual-mode bench commands, unchanged ----
  if (stabMode) return;                             // ignore raw motor writes when stabilizing

  if (msg.startsWith("g:")) {                       // g:<mask>:<duty>
    int c = msg.indexOf(':', 2);
    if (c < 0) return;
    int mask = msg.substring(2, c).toInt();
    int v    = msg.substring(c + 1).toInt();
    if (mask < 1 || mask > 15 || v < 0 || v > 255) return;
    for (int i = 0; i < 4; i++) if (mask & (1 << i)) duty[i] = v;
    applyAll();
    broadcast(dutyLine());
    return;
  }

  if (msg.startsWith("m:")) {                       // m:<n>:<duty>
    int c = msg.indexOf(':', 2);
    if (c < 0) return;
    int n = msg.substring(2, c).toInt();
    int v = msg.substring(c + 1).toInt();
    if (n < 1 || n > 4 || v < 0 || v > 255) return;
    duty[n - 1] = v;
    applyAll();
    broadcast(dutyLine());
  }
}

// =====================================================================
void setup() {
  Serial.begin(9600);
  Wire.begin(SDA_PIN, SCL_PIN);
  Wire.setClock(400000);                            // 250 Hz loop needs fast I2C

  for (int i = 0; i < 4; i++) {
    ledcAttach(PINS[i], PWM_HZ, PWM_BITS);
    ledcWrite(PINS[i], 0);                          // off before anything else
  }

  Wire.beginTransmission(MPU);                      // wake the IMU
  Wire.write(0x6B);
  Wire.write(0x00);
  IMUBootStatus = (Wire.endTransmission(true) == 0) ? "IMU awake." : "IMU NOT RESPONDING.";
  Serial.println(IMUBootStatus);

  calibrateGyro();
  seedAngles();

  WiFi.softAP(AP_SSID, AP_PASS);
  Serial.print("AP up at ");
  Serial.println(WiFi.softAPIP());

  http.on("/", [](){ http.send_P(200, "text/html", PAGE); });
  http.begin();
  ws.begin();
  ws.onEvent(onWs);

  lastMsg  = millis();
  lastStep = micros();
}

void loop() {
  http.handleClient();
  ws.loop();

  unsigned long now = micros();
  if (now - lastStep >= STEP_US) {
    lastStep += STEP_US;
    if (now - lastStep > 4 * STEP_US) lastStep = now;   // fell behind, don't spiral
    if (stabMode) controlStep();
  }

  bool running = (throttle > 0);                    // failsafe covers both modes
  for (int i = 0; i < 4; i++) if (duty[i]) running = true;
  if (running && millis() - lastMsg > FAILSAFE_MS) cutout("link lost");

  if (millis() - lastTel > 100) {                   // 10 Hz telemetry
    lastTel = millis();
    if (stabMode) {
      broadcast("att " + String(roll - rollTrim, 1) + " " + String(pitch - pitchTrim, 1));
      broadcast(dutyLine());
    }
  }
}