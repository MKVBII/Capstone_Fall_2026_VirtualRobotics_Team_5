#include <ESP32Servo.h>

const int PINS[4] = {4, 18, 19, 23};
Servo esc[4];
  
void setAll(int v) {
  for (int i = 0; i < 4; i++) {
    esc[i].writeMicroseconds(v);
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

  setAll(1500);
  Serial.println("READY");
  Serial.println("Type in values 1500 to 2000");
  Serial.println("Type <1 to 4> <1500 to 2000> for single motor control");
  Serial.println("Type s, S, or 1500 to stop all of them");
}

void loop() {
  if (!Serial.available()) {
    Serial.println("Serial unavailable");
    return;
  }
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.length() == 0) {
    return;
  }
  if (line == "s" || line == "S") {
    setAll(1500);
    Serial.println("STOPPED");
    return;
  }

  int sp = line.indexOf(' ');
  if (sp > 0) {
    int m = line.substring(0, sp).toInt();
    int v = line.substring(sp + 1).toInt();
    if (m >= 1 && m <= 4 && v >= 1500 && v <= 2000) {
      esc[m - 1].writeMicroseconds(v);
      Serial.print("SINGLE MOTOR");
      Serial.print(m);
      Serial.println(v);
    } else {
      Serial.println("BAD INPUT");
    }
  } else {
    int v = line.toInt();
    if (v >= 1500 && v <= 2000) {
      setAll(v);
      Serial.print("ALL");
      Serial.println(v);
    } else {
      Serial.println("BAD INPUT");
    }
  }
}
