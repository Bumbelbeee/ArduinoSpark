#include <Sparki.h>

const int SCHWELLE = 730;
const int GRUNDTEMPO = 100;
const int LENKSTAERKE = 55;
const int MIN_TEMPO = 30;
const int MAX_TEMPO = 100;
const int MIN_SIGNAL = 10;
const unsigned long SUCHZEIT_MS = 500;

const float STOP_ABSTAND_CM = 6;
const uint8_t NOETIGE_TREFFER = 2;
const unsigned long PING_INTERVALL_MS = 100;

int letzteAbweichung = 0;
unsigned long linieVerlorenSeit = 0;
unsigned long letzteAusgabe = 0;
unsigned long letzterPingZeit = 0;
unsigned long letzteFehlerBlink = 0;

bool programmLaeuft = true;
bool linieFehlerAktiv = false;
bool fehlerLedAn = false;

int letzterAbstand = -1;
uint8_t objektTreffer = 0;

int begrenzen(int wert, int minimum, int maximum) {
  if (wert < minimum) return minimum;
  if (wert > maximum) return maximum;
  return wert;
}

void setup() {
  Serial.begin(9600);
  Serial1.begin(9600);

  sparki.servo(SERVO_CENTER);
  delay(500);

  sparki.gripperOpen(7.0);
  while (sparki.areMotorsRunning()) {
    delay(1);
  }
}

void befehlVerarbeiten(char befehl) {
  if (befehl == 'S' || befehl == 's') {
    programmLaeuft = false;
    sparki.moveStop();
    Serial.println(F("STATUS:GESTOPPT"));

  } else if (befehl == 'G' || befehl == 'g') {
    sparki.gripperOpen(1.0);
    while (sparki.areMotorsRunning()) {
      delay(1);
    }

    programmLaeuft = true;
    objektTreffer = 0;
    letzterPingZeit = millis() - PING_INTERVALL_MS;
    linieVerlorenSeit = 0;
    linieFehlerAktiv = false;
    fehlerLedAn = false;
    sparki.RGB(0, 0, 0);
    Serial.println(F("STATUS:LAEUFT"));
  }
}

void leseBefehle() {
  while (Serial.available() > 0) {
    befehlVerarbeiten((char)Serial.read());
  }

  while (Serial1.available() > 0) {
    befehlVerarbeiten((char)Serial1.read());
  }
}

void objektAbstandPruefen() {
  unsigned long jetzt = millis();

  if (jetzt - letzterPingZeit < PING_INTERVALL_MS) return;
  letzterPingZeit = jetzt;

  letzterAbstand = sparki.ping_single();

  if (letzterAbstand >= 0) {
    if (letzterAbstand <= STOP_ABSTAND_CM) {
      if (objektTreffer < 255) objektTreffer++;
    } else {
      objektTreffer = 0;
    }
  }

  if (objektTreffer >= NOETIGE_TREFFER) {
    programmLaeuft = false;

    sparki.moveStop();
    delay(200);

    sparki.moveForward(5.5);
    sparki.moveStop();

    sparki.gripperClose(2.0);
    while (sparki.areMotorsRunning()) {
      delay(1);
    }

    sparki.moveLeft(90.0);

    sparki.moveForward();
    delay(1000);
    sparki.moveStop();

    sparki.gripperOpen(2.0);
    while (sparki.areMotorsRunning()) {
      delay(1);
    }

    sparki.moveBackward();
    delay(1000);
    sparki.moveStop();

    sparki.RGB(0, 100, 0);
    sparki.beep(880, 200);
    delay(250);
    sparki.beep(1100, 300);

    sparki.moveRight(90.0);

    programmLaeuft = true;
    objektTreffer = 0;
    letzteAbweichung = 0;
    linieVerlorenSeit = 0;
    letzterPingZeit = millis();
    Serial.println(F("STATUS:LAEUFT"));
  }
}

void loop() {
  leseBefehle();

  if (programmLaeuft) {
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

    if (linieErkannt) {
      if (linieFehlerAktiv) {
        linieFehlerAktiv = false;
        fehlerLedAn = false;
        sparki.RGB(0, 0, 0);
      }

      abweichung = ((signalRechts - signalLinks) * 100) / summe;
      letzteAbweichung = abweichung;
      linieVerlorenSeit = 0;

      int korrektur = (abweichung * LENKSTAERKE) / 100;
      linksTempo = begrenzen(GRUNDTEMPO + korrektur, MIN_TEMPO, MAX_TEMPO);
      rechtsTempo = begrenzen(GRUNDTEMPO - korrektur, MIN_TEMPO, MAX_TEMPO);

      sparki.motorRotate(MOTOR_LEFT, DIR_CCW, linksTempo);
      sparki.motorRotate(MOTOR_RIGHT, DIR_CW, rechtsTempo);

    } else {
      if (linieVerlorenSeit == 0) {
        linieVerlorenSeit = millis();
      }

      if (millis() - linieVerlorenSeit <= SUCHZEIT_MS) {
        if (letzteAbweichung < 0) {
          linksTempo = 30;
          rechtsTempo = 70;
          sparki.motorRotate(MOTOR_LEFT, DIR_CW, linksTempo);
          sparki.motorRotate(MOTOR_RIGHT, DIR_CW, rechtsTempo);

        } else if (letzteAbweichung > 0) {
          linksTempo = 70;
          rechtsTempo = 30;
          sparki.motorRotate(MOTOR_LEFT, DIR_CCW, linksTempo);
          sparki.motorRotate(MOTOR_RIGHT, DIR_CCW, rechtsTempo);

        } else {
          sparki.moveStop();
        }

      } else {
        if (!linieFehlerAktiv) {
          linieFehlerAktiv = true;
          letzteFehlerBlink = millis();

          sparki.beep(880, 200);
          Serial.println(F("FEHLER:LINIE_VERLOREN"));
        }

        // Auf der Stelle in 3-Grad-Schritten drehen und dabei weiter nach der Linie suchen.
        sparki.moveLeft(3.0);

        if (millis() - letzteFehlerBlink >= 250) {
          letzteFehlerBlink = millis();
          fehlerLedAn = !fehlerLedAn;

          if (fehlerLedAn) {
            sparki.RGB(100, 0, 0);
          } else {
            sparki.RGB(0, 0, 0);
          }
        }
      }
    }

    objektAbstandPruefen();

    if (millis() - letzteAusgabe >= 1000) {
      letzteAusgabe = millis();

      Serial.print(F("L:"));
      Serial.print(links);
      Serial.print(F(" M:"));
      Serial.print(mitte);
      Serial.print(F(" R:"));
      Serial.print(rechts);
      Serial.print(F(" Fehler:"));
      Serial.print(abweichung);
      Serial.print(F(" Motor:"));
      Serial.print(linksTempo);
      Serial.print(F("/"));
      Serial.print(rechtsTempo);
      Serial.print(F(" Abstand:"));
      Serial.print(letzterAbstand);
      Serial.print(F(" Treffer:"));
      Serial.println(objektTreffer);
    }

  } else {
    sparki.moveStop();
  }
}
