#include <Sparki.h>
#include <stdlib.h>
#include <string.h>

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
char befehlPuffer[40];
byte befehlLaenge = 0;

int begrenzen(int wert, int minimum, int maximum) {
  if (wert < minimum) return minimum;
  if (wert > maximum) return maximum;
  return wert;
}

void setup() {
  Serial.begin(9600);
}

void starteOderStoppe(char befehl) {
    if (befehl == 'S' || befehl == 's') {
      programmLaeuft = false;
      sparki.moveStop();
      Serial.println(F("STATUS:GESTOPPT"));
    } else if (befehl == 'G' || befehl == 'g') {
      programmLaeuft = true;
      linieVerlorenSeit = 0;
      Serial.println(F("STATUS:LAEUFT"));
    }
}

void verarbeiteZeile() {
  befehlPuffer[befehlLaenge] = '\0';
  if (befehlLaenge == 0) return;
  if (befehlLaenge == 1 && (befehlPuffer[0] == 'S' || befehlPuffer[0] == 's' || befehlPuffer[0] == 'G' || befehlPuffer[0] == 'g')) {
    starteOderStoppe(befehlPuffer[0]);
    return;
  }

  char *arg = befehlPuffer;
  while (*arg == ' ' || *arg == '\t') arg++;
  char *fin = arg;
  while (*fin && *fin != ' ' && *fin != '\t') fin++;
  char trenner = *fin;
  *fin = '\0';
  char *werte = trenner ? fin + 1 : fin;
  while (*werte == ' ' || *werte == '\t') werte++;

  if (!strcmp(arg, "PING")) {
    Serial.print(F("OK PING ")); Serial.println(sparki.ping());
  } else if (!strcmp(arg, "LIGHT")) {
    Serial.print(F("OK LIGHT ")); Serial.print(sparki.lightLeft()); Serial.print(' ');
    Serial.print(sparki.lightCenter()); Serial.print(' '); Serial.println(sparki.lightRight());
  } else if (!strcmp(arg, "EDGE")) {
    Serial.print(F("OK EDGE ")); Serial.print(sparki.edgeLeft()); Serial.print(' ');
    Serial.print(sparki.lineLeft()); Serial.print(' '); Serial.print(sparki.lineCenter()); Serial.print(' ');
    Serial.print(sparki.lineRight()); Serial.print(' '); Serial.println(sparki.edgeRight());
  } else if (!strcmp(arg, "SCAN")) {
    char *p = werte; char *ende;
    long von = strtol(p, &ende, 10); p = ende;
    long bis = strtol(p, &ende, 10); p = ende;
    long schritt = strtol(p, &ende, 10);
    if (von < -80 || von > 80 || bis < -80 || bis > 80 || schritt < 5 || schritt > 40 || von > bis || *p == '\0') {
      Serial.println(F("ERR RANGE"));
    } else {
      Serial.print(F("OK SCAN"));
      for (long winkel = von; winkel <= bis; winkel += schritt) {
        sparki.servo((int)winkel); delay(150);
        Serial.print(' '); Serial.print(winkel); Serial.print(':'); Serial.print(sparki.ping());
      }
      sparki.servo(0); Serial.println();
    }
  } else if (!strcmp(arg, "STATUS")) {
    Serial.print(F("OK STATUS mode="));
    Serial.print(programmLaeuft ? F("LINE") : F("IDLE"));
    Serial.print(F(" dist=")); Serial.println(sparki.ping());
  } else {
    Serial.println(F("ERR UNKNOWN"));
  }
}

void leseBefehle() {
  while (Serial.available() > 0) {
    char zeichen = Serial.read();
    if (zeichen == '\r' || zeichen == '\n') {
      if (befehlLaenge > 0) { verarbeiteZeile(); befehlLaenge = 0; }
    } else if (befehlLaenge == 0 && (zeichen == 'S' || zeichen == 's' || zeichen == 'G' || zeichen == 'g')) {
      starteOderStoppe(zeichen);
    } else if (befehlLaenge < sizeof(befehlPuffer) - 1) {
      befehlPuffer[befehlLaenge++] = zeichen;
    } else {
      befehlLaenge = 0;
      while (Serial.available() > 0) { char rest = Serial.read(); if (rest == '\n') break; }
      Serial.println(F("ERR RANGE"));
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
    Serial.print(F("L:")); Serial.print(links);
    Serial.print(F(" M:")); Serial.print(mitte);
    Serial.print(F(" R:")); Serial.print(rechts);
    Serial.print(F(" Fehler:")); Serial.print(abweichung);
    Serial.print(F(" Motor:")); Serial.print(linksTempo);
    Serial.print('/'); Serial.print(rechtsTempo);
    Serial.print(F(" Status:")); Serial.println(programmLaeuft ? F("LAEUFT") : F("GESTOPPT"));
  }
}



