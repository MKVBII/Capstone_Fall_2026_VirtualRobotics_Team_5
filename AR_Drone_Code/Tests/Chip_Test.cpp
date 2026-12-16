// RZ7886 bench test — one chip, one motor, no prop.
// Type 0-255 in the serial monitor and hit Enter. "s" stops.

const int FWD_PIN  = 27;      // ESP32 GPIO wired to the chip's pin 1 (forward input)
const int PWM_HZ   = 10000;   // 10 kHz — safely inside any brushed driver's range
const int PWM_BITS = 8;       // 8-bit resolution, so duty runs 0..255

int duty = 0;                 // current throttle. 0 means off.

void setup() {
  Serial.begin(9600);                       // same baud as your other sketches
  ledcAttach(FWD_PIN, PWM_HZ, PWM_BITS);    // set up hardware PWM on that pin
  ledcWrite(FWD_PIN, 0);                    // motor OFF before anything else happens
  Serial.println("RZ7886 bench. Type 0-255, or s to stop.");
}

void loop() {
  Serial.println("Start Check");
  if (!Serial.available()) return;          // nothing typed yet, nothing to do
  String line = Serial.readStringUntil('\n');
  line.trim();                              // strip the newline and any stray spaces

  if (line == "s" || line == "S") {         // emergency stop
    duty = 0;
    ledcWrite(FWD_PIN, duty);
    Serial.println("STOPPED");
    return;
  }

  int v = line.toInt();                     // returns 0 if the text isn't a number
  if (v < 0 || v > 255) {                   // reject anything outside the duty range
    Serial.print("out of range: ");
    Serial.println(v);
    return;
  }

  duty = v;                                 // accept it
  ledcWrite(FWD_PIN, duty);                 // apply immediately
  Serial.print("duty -> ");
  Serial.print(duty);
  Serial.print(" (");
  Serial.print(duty * 100 / 255);           // integer percent, just for readability
  Serial.println("%)");
}