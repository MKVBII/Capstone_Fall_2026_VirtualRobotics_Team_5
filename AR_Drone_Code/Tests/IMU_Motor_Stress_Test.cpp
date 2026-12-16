#include <Wire.h>
#include <ESP32Servo.h>

const int PINS[4] = {4, 18, 19, 23};
const int NEUTRAL = 1500;
const int MPU     = 0x68;

Servo esc[4];
int   throttle = NEUTRAL;
long  faults   = 0;

int16_t readWord() {
  uint8_t hi = Wire.read();
  uint8_t lo = Wire.read();
  return (int16_t)((hi << 8) | lo);
}

bool wakeSensor() {
  Wire.beginTransmission(MPU);
  Wire.write(0x6B);
  Wire.write(0x00);
  return Wire.endTransmission(true) == 0;
}

void setAll(int v) {
  for (int i = 0; i < 4; i++) esc[i].writeMicroseconds(v);
}

void setup() {
  Serial.begin(9600);
  Wire.begin(21, 22);

  for (int i = 0; i < 4; i++) ESP32PWM::allocateTimer(i);
  for (int i = 0; i < 4; i++) {
    esc[i].setPeriodHertz(50);
    esc[i].attach(PINS[i], 1000, 2000);
  }
  setAll(NEUTRAL);

  delay(500);
  Serial.println(wakeSensor() ? "IMU awake." : "FAULT: IMU no response.");
  Serial.println("Type 1540-2000 for throttle, s to stop.");
}

void loop() {
  if (Serial.available()) {                      // throttle commands
    String line = Serial.readStringUntil('\n');
    line.trim();
    Serial.println("GOT: "); Serial.print(line);

    if (line == "s" || line == "S") {
      throttle = NEUTRAL; setAll(throttle); Serial.println("STOPPED");
    } else {
      int v = line.toInt();
      if (v >= NEUTRAL && v <= 2000) {
        throttle = v; setAll(throttle);
        Serial.println("ALL: ");
        Serial.print(v);
      } else {
        Serial.println("BAD INPUT");
      }
    }
  }

  Wire.beginTransmission(MPU);                   // IMU read, health-checked
  Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0) {
    faults++; Serial.print("FAULT: no response, total="); Serial.println(faults);
    delay(200); return;
  }
  if (Wire.requestFrom(MPU, 14, true) != 14) {
    faults++; Serial.print("FAULT: short read, total="); Serial.println(faults);
    delay(200); return;
  }

  int16_t ax = readWord(), ay = readWord(), az = readWord();
  readWord();                                    // temperature, skipped
  int16_t gx = readWord(), gy = readWord(), gz = readWord();

  Serial.print("thr="); Serial.print(throttle);
  Serial.print("  accel "); Serial.print(ax / 16384.0, 2);
  Serial.print(" "); Serial.print(ay / 16384.0, 2);
  Serial.print(" "); Serial.print(az / 16384.0, 2);
  Serial.print("  gyro "); Serial.print(gx / 131.0, 1);
  Serial.print(" "); Serial.print(gy / 131.0, 1);
  Serial.print(" "); Serial.print(gz / 131.0, 1);
  Serial.print("  faults="); Serial.println(faults);

  delay(200);
}