#include <Sparki.h>

const int SCHWELLE = 700;
const int GRUNDTEMPO = 100;
const int LENKSTAERKE = 55;
const int MIN_TEMPO = 30;
const int MAX_TEMPO = 100;
const int MIN_SIGNAL = 10;
const unsigned long SUCHZEIT_MS = 500;

int letzteAbweichung = 0;
unsigned long linieVerlorenSeit = 0;
unsigned long letzteAusgabe = 0;
bool programmLaeuft = true;

int begrenzen(int wert, int minimum, int maximum) {
  if (wert < minimum) return minimum;
  if (wert > maximum) return maximum;
  return wert;
}

void setup() {
  Serial.begin(9600);
}

void leseBefehle() {
  while (Serial.available() > 0) {
    char befehl = Serial.read();
    if (befehl == 'S' || befehl == 's') {
      programmLaeuft = false;
      sparki.moveStop();
      Serial.println("STATUS:GESTOPPT");
    } else if (befehl == 'G' || befehl == 'g') {
      programmLaeuft = true;
      linieVerlorenSeit = 0;
      Serial.println("STATUS:LAEUFT");
    }
  }
}

void loop() {
  leseBefehle();

  int links = sparki.lineLeft();
  int mitte = sparki.lineCenter();
  int rechts = sparki.lineRight();
  int signalLinks = (links < SCHWELLE) ? SCHWELLE - links : 0;
  int signalMitte = (mitte < SCHWELLE) ? SCHWELLE - mitte : 0;
  int signalRechts = (rechts < SCHWELLE) ? SCHWELLE - rechts : 0;
  int summe = signalLinks + signalMitte + signalRechts;
  int linksTempo = 0;
  int rechtsTempo = 0;
  int abweichung = letzteAbweichung;
  bool linieErkannt = summe >= MIN_SIGNAL;

  if (programmLaeuft) {
    if (linieErkannt) {
      abweichung = ((signalRechts - signalLinks) * 100) / summe;
      letzteAbweichung = abweichung;
      linieVerlorenSeit = 0;
      int korrektur = (abweichung * LENKSTAERKE) / 100;
      linksTempo = begrenzen(GRUNDTEMPO + korrektur, MIN_TEMPO, MAX_TEMPO);
      rechtsTempo = begrenzen(GRUNDTEMPO - korrektur, MIN_TEMPO, MAX_TEMPO);
      sparki.motorRotate(MOTOR_LEFT, DIR_CCW, linksTempo);
      sparki.motorRotate(MOTOR_RIGHT, DIR_CW, rechtsTempo);
    } else {
      if (linieVerlorenSeit == 0) linieVerlorenSeit = millis();
      if (millis() - linieVerlorenSeit <= SUCHZEIT_MS) {
        if (letzteAbweichung < 0) {
          linksTempo = 30; rechtsTempo = 70;
          sparki.motorRotate(MOTOR_LEFT, DIR_CW, linksTempo);
          sparki.motorRotate(MOTOR_RIGHT, DIR_CW, rechtsTempo);
        } else if (letzteAbweichung > 0) {
          linksTempo = 70; rechtsTempo = 30;
          sparki.motorRotate(MOTOR_LEFT, DIR_CCW, linksTempo);
          sparki.motorRotate(MOTOR_RIGHT, DIR_CCW, rechtsTempo);
        } else {
          sparki.moveStop();
        }
      } else {
        sparki.moveStop();
      }
    }
  } else {
    sparki.moveStop();
  }

  if (millis() - letzteAusgabe >= 1000) {
    letzteAusgabe = millis();
    Serial.print("L:"); Serial.print(links);
    Serial.print(" M:"); Serial.print(mitte);
    Serial.print(" R:"); Serial.print(rechts);
    Serial.print(" Fehler:"); Serial.print(abweichung);
    Serial.print(" Motor:"); Serial.print(linksTempo);
    Serial.print("/"); Serial.print(rechtsTempo);
    Serial.print(" Status:"); Serial.println(programmLaeuft ? "LAEUFT" : "GESTOPPT");
  }
}



