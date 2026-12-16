#include <Wire.h>

void setup() {
  Serial.begin(9600);
  delay(1000);              // give the monitor time to attach
  Wire.begin(21, 22);
  Serial.println("Scanner starting...");
}

void loop() {
  Serial.println("Scanning I2C...");
  int found = 0;
  for (byte addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      Serial.print("Found device at 0x");
      Serial.println(addr, HEX);
      found++;
    }
  }
  if (found == 0) Serial.println("Nothing found.");
  delay(2000);              // scan again in two seconds
}