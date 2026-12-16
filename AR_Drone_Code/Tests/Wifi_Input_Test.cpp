#include <WiFi.h>
#include <WebServer.h>
#include <WebSocketsServer.h>
#include <ESP32Servo.h>

const char* AP_SSID = "drone-test";
const char* AP_PASS = "dronetest";

const int PINS[4] = {4, 18, 19, 23};
const int NEUTRAL = 1500;
const unsigned long FAILSAFE_MS = 1000;

Servo esc[4];
WebServer http(80);
WebSocketsServer ws(81);

int throttle = NEUTRAL;
unsigned long lastCommand = 0;

const char PAGE[] PROGMEM = R"rawliteral(
  <!DOCTYPE html><html><head>
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Drone test</title>
  <style>body{font-family:system-ui;padding:24px}input{width:100%}
  button{padding:16px 32px;font-size:18px;margin-top:16px}</style>
  </head><body>
  <h2>Throttle: <span id="v">1500</span></h2>
  <input id="t" type="range" min="1500" max="2000" value="1500">
  <button onclick="stop()">STOP</button>
  <script>
  const ws = new WebSocket('ws://' + location.hostname + ':81/');
  const t = document.getElementById('t'), v = document.getElementById('v');
  t.oninput = () => {v.textContent = t.value; send(t.value); };
  function send(x){ if (ws.readyState === 1) ws.send(x); }
  function stop(){ t.value = 1500; v.textContent = 1500; send(1500); }
  setInterval(() => send(t.value), 100); // keeps the failsafe fed
  </script></body></html>
)rawliteral";

void setAll(int v) {
  for (int i = 0; i < 4; i++) {
    esc[i].writeMicroseconds(v);
  }
}

void onWsEvent(uint8_t num, WStype_t type, uint8_t* payload, size_t len) {
  if (type == WStype_TEXT) {
    int v = atoi((char*)payload);  
    if (v >= NEUTRAL && v <= 2000) {
      if (v != throttle) {
        Serial.println("WS -> ");
        Serial.println(v);
      }
      throttle = v;
      lastCommand = millis();
    }
  }
}

void setup() {
  Serial.begin(9600);

  for (int i = 0; i < 4; i++) {
    ESP32PWM::allocateTimer(i);
  }

  for (int i = 0; i < 4; i++) {
    esc[i].setPeriodHertz(50);
    esc[i].attach(PINS[i], 1000, 2000);
  }
  setAll(NEUTRAL);
  delay(3000);

  WiFi.softAP(AP_SSID, AP_PASS);
  Serial.print("AP UP, JOIN '"); Serial.print(AP_SSID);
  Serial.print("' then open http://"); Serial.println(WiFi.softAPIP());

  http.on("/", [](){ http.send_P(200, "text/html", PAGE); });
  http.begin();
  ws.begin();
  ws.onEvent(onWsEvent);
  lastCommand = millis();
}

void loop() {
  http.handleClient();
  ws.loop();

  if (millis() - lastCommand > FAILSAFE_MS) {
    throttle = NEUTRAL;
  }
  setAll(throttle);
}