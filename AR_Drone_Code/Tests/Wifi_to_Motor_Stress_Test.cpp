// RZ7886 four-motor bench test over WiFi.
// Connect to AP "drone-test" (password "dronetest"), open http://192.168.4.1
// Needs library: "WebSockets" by Markus Sattler.  NO PROPS ON.

#include <WiFi.h>
#include <WebServer.h>
#include <WebSocketsServer.h>
#include <Wire.h>
#include <esp_system.h>

const char* AP_SSID = "drone-test";
const char* AP_PASS = "dronetest";

String IMUBootStatus = "";

const int PINS[4]  = {25, 32, 19, 18};   // forward input of each RZ7886 MOTOR PINS
const int PWM_HZ   = 25000;              // 10,000 before
const int PWM_BITS = 8;                  // duty 0..255
const int MPU      = 0x68;               // IMU address
const unsigned long FAILSAFE_MS = 1000;  // no traffic for this long -> stop

WebServer       http(80);
WebSocketsServer ws(81);

int duty[4] = {0, 0, 0, 0};
unsigned long lastMsg = 0;               // when we last heard from a browser

const char PAGE[] PROGMEM = R"HTML(
<!DOCTYPE html><html><head>
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Drone bench</title>
<style>
body{font-family:system-ui;margin:16px;background:#111;color:#eee}
.row{margin:16px 0}
input[type=range]{width:100%}
input[type=range]:disabled{opacity:.3}
button{font-size:18px;padding:10px 18px;margin-right:8px}
#stop{background:#c00;color:#fff;font-size:22px;padding:14px 28px}
.sel{background:#333;color:#999;border:2px solid #555;border-radius:6px}
.sel.on{background:#1d7a4f;color:#fff;border-color:#2fd188}
#duty{font-family:monospace;font-size:16px;margin:12px 0}
#log{white-space:pre-wrap;font-family:monospace;font-size:13px;background:#000;padding:8px;height:160px;overflow:auto}
</style></head><body>
<h2>Drone bench</h2>
<button id="stop">STOP</button>
<button id="imu">Read IMU</button>
<div class="row">Send to:
<button class="sel" id="b0">M1</button>
<button class="sel" id="b1">M2</button>
<button class="sel" id="b2">M3</button>
<button class="sel" id="b3">M4</button>
</div>
<div class="row">Throttle <span id="val">0</span>
<input type="range" id="slider" min="0" max="255" value="0" disabled></div>
<div id="duty">duty  1=0  2=0  3=0  4=0</div>
<div id="log"></div>
<script>
var ws = new WebSocket('ws://' + location.hostname + ':81/');
var sel = [false,false,false,false];
function log(t){var l=document.getElementById('log');l.textContent += t + '\n';l.scrollTop=l.scrollHeight;}
function refresh(){
  var any = sel[0] || sel[1] || sel[2] || sel[3];
  document.getElementById('slider').disabled = !any;
}
ws.onopen    = function(){ log('connected'); };
ws.onclose   = function(){ log('DISCONNECTED'); };
ws.onmessage = function(e){
  if (e.data.indexOf('duty') === 0) document.getElementById('duty').textContent = e.data;
  log(e.data);
};
for (var i=0;i<4;i++){
  (function(n){
    document.getElementById('b'+n).onclick = function(){
      sel[n] = !sel[n];
      this.className = sel[n] ? 'sel on' : 'sel';
      refresh();
    };
  })(i);
}
document.getElementById('slider').oninput = function(){
  var v = this.value;
  document.getElementById('val').textContent = v;
  var mask = 0;
  for (var i=0;i<4;i++) if (sel[i]) mask |= (1<<i);
  if (mask === 0) return;
  ws.send('g:' + mask + ':' + v);
};
document.getElementById('stop').onclick = function(){
  ws.send('s');
  document.getElementById('slider').value = 0;
  document.getElementById('val').textContent = 0;
};
document.getElementById('imu').onclick = function(){ ws.send('i'); };
setInterval(function(){ if (ws.readyState === 1) ws.send('h'); }, 200);
</script></body></html>
)HTML";

void applyAll() {                                   // push duty[] out to the pins
  for (int i = 0; i < 4; i++) ledcWrite(PINS[i], duty[i]);
}

void stopAll() {                                    // everything off, right now
  for (int i = 0; i < 4; i++) duty[i] = 0;
  applyAll();
}

void broadcast(String s) { ws.broadcastTXT(s); }          // library wants String&, not a temporary
void sendTo(uint8_t num, String s) { ws.sendTXT(num, s); }

String dutyLine() {                                 // what each motor is doing
  String s = "duty";
  for (int i = 0; i < 4; i++) { s += "  "; s += (i+1); s += "="; s += duty[i]; }
  return s;
}

int16_t readWord() {                                // two bytes -> signed 16-bit
  uint8_t hi = Wire.read();
  uint8_t lo = Wire.read();
  return (int16_t)((hi << 8) | lo);
}

String imuLine() {                                  // one accel + gyro sample
  Wire.beginTransmission(MPU);
  Wire.write(0x3B);                                 // first accelerometer register
  Wire.endTransmission(false);
  if (Wire.requestFrom(MPU, 14, true) != 14) return "IMU: no response";
  int16_t ax = readWord(), ay = readWord(), az = readWord();
  readWord();                                       // temperature, skipped
  int16_t gx = readWord(), gy = readWord(), gz = readWord();
  String s = "accel ";
  s += String(ax/16384.0, 2) + " " + String(ay/16384.0, 2) + " " + String(az/16384.0, 2);
  s += "   gyro ";
  s += String(gx/131.0, 1) + " " + String(gy/131.0, 1) + " " + String(gz/131.0, 1);
  return s;
}

void onWs(uint8_t num, WStype_t type, uint8_t* payload, size_t len) {
  if (type == WStype_DISCONNECTED) { stopAll(); return; }   // browser closed -> stop
  if (type == WStype_CONNECTED) { lastMsg = millis();
  sendTo(num, "hello — " + IMUBootStatus + "  reset: " + resetReason()); return; }
  if (type != WStype_TEXT) return;

  lastMsg = millis();                               // any traffic feeds the failsafe

  String msg = "";                                  // build from length, don't assume a terminator
  for (size_t i = 0; i < len; i++) msg += (char)payload[i];

  if (msg == "h") return;                           // heartbeat, nothing else to do
  if (msg == "s") { stopAll(); ws.broadcastTXT("STOPPED"); return; }
  if (msg == "i") { sendTo(num, imuLine()); return; }

  if (msg.startsWith("a:")) {                       // all four motors
    int v = msg.substring(2).toInt();
    if (v < 0 || v > 255) return;
    for (int i = 0; i < 4; i++) duty[i] = v;
    applyAll();
    broadcast(dutyLine());
    return;
  }

  if (msg.startsWith("g:")) {                       // group: g:<mask>:<duty>
    int c = msg.indexOf(':', 2);
    if (c < 0) return;
    int mask = msg.substring(2, c).toInt();         // bit 0 = M1 ... bit 3 = M4
    int v    = msg.substring(c + 1).toInt();
    if (mask < 1 || mask > 15 || v < 0 || v > 255) return;
    for (int i = 0; i < 4; i++) if (mask & (1 << i)) duty[i] = v;
    applyAll();
    broadcast(dutyLine());
    return;
  }

  if (msg.startsWith("m:")) {                       // one motor: m:<n>:<duty>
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

void setup() {
  Serial.begin(9600);
  Wire.begin(13, 14);                               // SDA, SCL — change if you moved them

  for (int i = 0; i < 4; i++) {
    ledcAttach(PINS[i], PWM_HZ, PWM_BITS);          // hardware PWM on each driver input
    ledcWrite(PINS[i], 0);                          // OFF before the radio even starts
  }

  Wire.beginTransmission(MPU);                      // wake the IMU out of sleep
  Wire.write(0x6B);
  Wire.write(0x00);
  IMUBootStatus = (Wire.endTransmission(true) == 0) ? "IMU awake." : "IMU NOT RESPONDING.";
  Serial.println(IMUBootStatus);
  
  WiFi.softAP(AP_SSID, AP_PASS);
  Serial.print("AP up at ");
  Serial.println(WiFi.softAPIP());                  // 192.168.4.1

  http.on("/", [](){ ht