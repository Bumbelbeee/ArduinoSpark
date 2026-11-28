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
const long BEWEGUNGSABSCHNITT_SCHRITTE = 130;
const unsigned long SENSORPRUEFUNG_MS = 20;
const unsigned long HINDERNISPRUEFUNG_MS = 100;
const unsigned long GREIFERFAHRT_MS = 1000;

int letzteAbweichung = 0;
unsigned long linieVerlorenSeit = 0;
unsigned long letzteAusgabe = 0;
bool programmLaeuft = false;
bool bewegungLaeuft = false;
bool bewegungAbgebrochen = false;
bool bewegungFaehrt = false;
bool greiferOffen = false;
byte bewegungsFehler = 0;
int hindernisAbstand = -1;
unsigned long letzteHindernispruefung = 0;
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
      if (bewegungLaeuft) {
        bewegungAbgebrochen = true;
        sparki.gripperStop();
      }
      Serial.println(F("STATUS:GESTOPPT"));
    } else if (befehl == 'G' || befehl == 'g') {
      programmLaeuft = true;
      linieVerlorenSeit = 0;
      Serial.println(F("STATUS:LAEUFT"));
    }
}

bool leseGanzzahl(char *text, long *wert) {
  while (*text == ' ' || *text == '\t') text++;
  if (*text == '\0') return false;
  char *ende;
  long zahl = strtol(text, &ende, 10);
  if (ende == text) return false;
  while (*ende == ' ' || *ende == '\t') ende++;
  if (*ende != '\0') return false;
  *wert = zahl;
  return true;
}

bool leseDreiGanzzahlen(char *text, long *erste, long *zweite, long *dritte) {
  char *ende;
  while (*text == ' ' || *text == '\t') text++;
  if (*text == '\0') return false;
  *erste = strtol(text, &ende, 10);
  if (ende == text) return false;
  text = ende;
  while (*text == ' ' || *text == '\t') text++;
  if (*text == '\0') return false;
  *zweite = strtol(text, &ende, 10);
  if (ende == text) return false;
  text = ende;
  while (*text == ' ' || *text == '\t') text++;
  if (*text == '\0') return false;
  *dritte = strtol(text, &ende, 10);
  if (ende == text) return false;
  text = ende;
  while (*text == ' ' || *text == '\t') text++;
  return *text == '\0';
}

void sendeTelemetrie(int links, int mitte, int rechts, int abweichung, int linksTempo, int rechtsTempo) {
  letzteAusgabe = millis();
  Serial.print(F("L:")); Serial.print(links);
  Serial.print(F(" M:")); Serial.print(mitte);
  Serial.print(F(" R:")); Serial.print(rechts);
  Serial.print(F(" Fehler:")); Serial.print(abweichung);
  Serial.print(F(" Motor:")); Serial.print(linksTempo);
  Serial.print('/'); Serial.print(rechtsTempo);
  Serial.print(F(" Status:")); Serial.println(programmLaeuft ? F("LAEUFT") : F("GESTOPPT"));
}

void sendeBewegungsTelemetrie() {
  int links = sparki.lineLeft();
  int mitte = sparki.lineCenter();
  int rechts = sparki.lineRight();
  int tempo = bewegungFaehrt ? MAX_TEMPO : 0;
  sendeTelemetrie(links, mitte, rechts, letzteAbweichung, tempo, tempo);
}

byte pruefeBewegungssicherheit(bool vorwaerts) {
  if (sparki.edgeLeft() < SCHWELLE || sparki.edgeRight() < SCHWELLE) {
    sparki.moveStop();
    return 1;
  }

  if (vorwaerts && !greiferOffen && millis() - letzteHindernispruefung >= HINDERNISPRUEFUNG_MS) {
    letzteHindernispruefung = millis();
    int abstand = sparki.ping_single();
    if (abstand >= 0 && abstand < 4) {
      hindernisAbstand = abstand;
      sparki.moveStop();
      return 2;
    }
  }
  return 0;
}

bool bewegeSchrittweise(long schritte, int linksRichtung, int rechtsRichtung, bool vorwaerts) {
  bewegungsFehler = 0;
  hindernisAbstand = -1;
  letzteHindernispruefung = millis() - HINDERNISPRUEFUNG_MS;
  bewegungAbgebrochen = false;
  bewegungLaeuft = true;
  bewegungFaehrt = true;

  while (schritte > 0) {
    leseBefehle();
    if (bewegungAbgebrochen) break;

    byte sicherheitsFehler = pruefeBewegungssicherheit(vorwaerts);
    if (sicherheitsFehler != 0) {
      bewegungsFehler = sicherheitsFehler;
      break;
    }

    long abschnitt = schritte < BEWEGUNGSABSCHNITT_SCHRITTE ? schritte : BEWEGUNGSABSCHNITT_SCHRITTE;
    sparki.motorRotate(MOTOR_LEFT, linksRichtung, MAX_TEMPO, abschnitt);
    sparki.motorRotate(MOTOR_RIGHT, rechtsRichtung, MAX_TEMPO, abschnitt);

    unsigned long letzteSensorpruefung = millis();
    while (sparki.areMotorsRunning()) {
      leseBefehle();
      if (bewegungAbgebrochen) break;

      if (millis() - letzteSensorpruefung >= SENSORPRUEFUNG_MS) {
        letzteSensorpruefung = millis();
        sicherheitsFehler = pruefeBewegungssicherheit(vorwaerts);
        if (sicherheitsFehler != 0) {
          bewegungsFehler = sicherheitsFehler;
          break;
        }
        if (millis() - letzteAusgabe >= 1000) sendeBewegungsTelemetrie();
      }
      delay(1);
    }

    if (bewegungAbgebrochen || bewegungsFehler != 0) break;
    schritte -= abschnitt;
  }

  if (bewegungAbgebrochen || bewegungsFehler != 0) sparki.moveStop();
  bewegungFaehrt = false;
  bewegungLaeuft = false;
  return !bewegungAbgebrochen && bewegungsFehler == 0;
}

void beendeBewegungsBefehl(const char *befehl, long wert, bool erfolgreich) {
  if (erfolgreich) {
    Serial.print(F("OK ")); Serial.print(befehl); Serial.print(' '); Serial.println(wert);
  } else if (bewegungAbgebrochen) {
    Serial.println(F("ERR STOPPED"));
  } else if (bewegungsFehler == 1) {
    Serial.println(F("ERR EDGE"));
  } else if (bewegungsFehler == 2) {
    Serial.print(F("ERR OBSTACLE ")); Serial.println(hindernisAbstand);
  }
}

void bewege(long cm) {
  long distanz = cm < 0 ? -cm : cm;
  long schritte = (long)(STEPS_PER_CM * distanz);
  bool vorwaerts = cm > 0;
  int linksRichtung = vorwaerts ? DIR_CCW : DIR_CW;
  int rechtsRichtung = vorwaerts ? DIR_CW : DIR_CCW;
  bool erfolgreich = bewegeSchrittweise(schritte, linksRichtung, rechtsRichtung, vorwaerts);
  beendeBewegungsBefehl("MOVE", cm, erfolgreich);
}

void drehe(long grad) {
  long winkel = grad < 0 ? -grad : grad;
  long schritte = (long)(STEPS_PER_DEGREE * winkel);
  int richtung = grad >= 0 ? DIR_CCW : DIR_CW;
  bool erfolgreich = bewegeSchrittweise(schritte, richtung, richtung, false);
  beendeBewegungsBefehl("TURN", grad, erfolgreich);
}

void greiferFahren(bool oeffnen) {
  bewegungLaeuft = true;
  bewegungFaehrt = false;
  bewegungAbgebrochen = false;
  if (oeffnen) sparki.gripperOpen();
  else sparki.gripperClose();
  unsigned long start = millis();
  while (!bewegungAbgebrochen && millis() - start < GREIFERFAHRT_MS) {
    leseBefehle();
    if (millis() - letzteAusgabe >= 1000) sendeBewegungsTelemetrie();
    delay(1);
  }
  sparki.gripperStop();
  bewegungLaeuft = false;
  if (bewegungAbgebrochen) {
    Serial.println(F("ERR STOPPED"));
  } else {
    greiferOffen = oeffnen;
    Serial.print(F("OK GRIP ")); Serial.println(oeffnen ? F("OPEN") : F("CLOSE"));
  }
}

void verarbeiteZeile() {
  byte zeilenLaenge = befehlLaenge;
  befehlPuffer[befehlLaenge] = '\0';
  if (befehlLaenge == 0) return;
  befehlLaenge = 0;
  if (zeilenLaenge == 1 && (befehlPuffer[0] == 'S' || befehlPuffer[0] == 's' || befehlPuffer[0] == 'G' || befehlPuffer[0] == 'g')) {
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

  if (bewegungLaeuft && strcmp(arg, "STATUS") && strcmp(arg, "PING") && strcmp(arg, "LIGHT") && strcmp(arg, "EDGE")) {
    Serial.println(F("ERR BUSY"));
    return;
  }

  if (!strcmp(arg, "PING")) {
    Serial.print(F("OK PING ")); Serial.println(bewegungLaeuft ? sparki.ping_single() : sparki.ping());
  } else if (!strcmp(arg, "LIGHT")) {
    Serial.print(F("OK LIGHT ")); Serial.print(sparki.lightLeft()); Serial.print(' ');
    Serial.print(sparki.lightCenter()); Serial.print(' '); Serial.println(sparki.lightRight());
  } else if (!strcmp(arg, "EDGE")) {
    Serial.print(F("OK EDGE ")); Serial.print(sparki.edgeLeft()); Serial.print(' ');
    Serial.print(sparki.lineLeft()); Serial.print(' '); Serial.print(sparki.lineCenter()); Serial.print(' ');
    Serial.print(sparki.lineRight()); Serial.print(' '); Serial.println(sparki.edgeRight());
  } else if (!strcmp(arg, "SCAN")) {
    long von, bis, schritt;
    if (!leseDreiGanzzahlen(werte, &von, &bis, &schritt) ||
        von < -80 || von > 80 || bis < -80 || bis > 80 ||
        schritt < 5 || schritt > 40 || von > bis) {
      Serial.println(F("ERR RANGE"));
    } else {
      Serial.print(F("OK SCAN"));
      for (long winkel = von; winkel <= bis; winkel += schritt) {
        // Sparki-Servo: positiv = physisch rechts, negativ = physisch links.
        sparki.servo((int)winkel); delay(150);
        Serial.print(' '); Serial.print(winkel); Serial.print(':'); Serial.print(sparki.ping());
      }
      sparki.servo(0); Serial.println();
    }
  } else if (!strcmp(arg, "STATUS")) {
    Serial.print(F("OK STATUS mode="));
    if (bewegungLaeuft) Serial.print(F("MOVE"));
    else Serial.print(programmLaeuft ? F("LINE") : F("IDLE"));
    Serial.print(F(" dist=")); Serial.println(bewegungLaeuft ? sparki.ping_single() : sparki.ping());
  } else if (!strcmp(arg, "MOVE")) {
    long cm;
    if (programmLaeuft) {
      Serial.println(F("ERR BUSY"));
    } else if (!leseGanzzahl(werte, &cm) || cm < -30 || cm > 30) {
      Serial.println(F("ERR RANGE"));
    } else {
      bewege(cm);
    }
  } else if (!strcmp(arg, "TURN")) {
    long grad;
    if (programmLaeuft) {
      Serial.println(F("ERR BUSY"));
    } else if (!leseGanzzahl(werte, &grad) || grad < -180 || grad > 180) {
      Serial.println(F("ERR RANGE"));
    } else {
      drehe(grad);
    }
  } else if (!strcmp(arg, "GRIP")) {
    byte oeffnen = strcmp(werte, "OPEN") == 0;
    byte schliessen = strcmp(werte, "CLOSE") == 0;
    if (programmLaeuft) {
      Serial.println(F("ERR BUSY"));
    } else if (!oeffnen && !schliessen) {
      Serial.println(F("ERR RANGE"));
    } else {
      sparki.moveStop();
      greiferFahren(oeffnen);
    }
  } else {
    Serial.println(F("ERR UNKNOWN"));
  }
}

void leseBefehle() {
  while (Serial.available() > 0) {
    char zeichen = Serial.read();
    if (zeichen == '\r' || zeichen == '\n') {
      if (befehlLaenge > 0) verarbeiteZeile();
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
    sendeTelemetrie(links, mitte, rechts, abweichung, linksTempo, rechtsTempo);
  }
}



