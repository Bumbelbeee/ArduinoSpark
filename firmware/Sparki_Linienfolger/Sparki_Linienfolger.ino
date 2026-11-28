#include <Sparki.h>
#include <avr/pgmspace.h>
#include <stdlib.h>
#include <string.h>

const int SCHWELLE = 700;
const int KANTEN_SCHWELLE = 100;
int GRUNDTEMPO = 100;
const int LENKSTAERKE = 55;
const int MIN_TEMPO = 30;
const int MAX_TEMPO = 100;
const int MIN_SIGNAL = 10;
const unsigned long SUCHZEIT_MS = 500;
const long BEWEGUNGSABSCHNITT_SCHRITTE = 130;
const unsigned long SENSORPRUEFUNG_MS = 20;
const unsigned long HINDERNISPRUEFUNG_MS = 100;
const unsigned long GREIFERFAHRT_MS = 1000;
const int AUTOCLEAR_ABSTAND_CM = 6;
const byte AUTOCLEAR_NOETIGE_TREFFER = 2;
const unsigned long LED_BLINK_MS = 250;

int letzteAbweichung = 0;
unsigned long linieVerlorenSeit = 0;
unsigned long letzteAusgabe = 0;
bool programmLaeuft = false;
bool bewegungLaeuft = false;
bool bewegungAbgebrochen = false;
bool bewegungFaehrt = false;
bool greiferOffen = false;
bool autoclearEin = false;
bool autoclearLaeuft = false;
bool linieFehlerAktiv = false;
bool fehlerLedAn = false;
byte bewegungsFehler = 0;
int hindernisAbstand = -1;
unsigned long letzteHindernispruefung = 0;
unsigned long letzteAutoclearPruefung = 0;
unsigned long letzteFehlerBlink = 0;
byte objektTreffer = 0;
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
      linieFehlerAktiv = false;
      fehlerLedAn = false;
      autoclearLaeuft = false;
      sparki.RGB(0, 0, 0);
      objektTreffer = 0;
      if (bewegungLaeuft) {
        bewegungAbgebrochen = true;
        sparki.gripperStop();
      }
      Serial.println(F("STATUS:GESTOPPT"));
    } else if (befehl == 'G' || befehl == 'g') {
      programmLaeuft = true;
      linieVerlorenSeit = 0;
      linieFehlerAktiv = false;
      fehlerLedAn = false;
      sparki.RGB(0, 0, 0);
      objektTreffer = 0;
      letzteAutoclearPruefung = millis() - HINDERNISPRUEFUNG_MS;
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

bool leseZweiGanzzahlen(char *text, long *erste, long *zweite) {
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
  return *text == '\0';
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
  if (sparki.edgeLeft() < KANTEN_SCHWELLE || sparki.edgeRight() < KANTEN_SCHWELLE) {
    sparki.moveStop();
    return 1;
  }

  if (vorwaerts && !greiferOffen && !autoclearLaeuft && millis() - letzteHindernispruefung >= HINDERNISPRUEFUNG_MS) {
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

bool greiferFahren(bool oeffnen, bool antwortSenden) {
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
    if (antwortSenden) Serial.println(F("ERR STOPPED"));
    return false;
  } else {
    greiferOffen = oeffnen;
    if (antwortSenden) {
      Serial.print(F("OK GRIP ")); Serial.println(oeffnen ? F("OPEN") : F("CLOSE"));
    }
    return true;
  }
}

bool greiferFahrenMitAbbruch(bool oeffnen, float wegCm) {
  bewegungLaeuft = true;
  bewegungFaehrt = false;
  bewegungAbgebrochen = false;
  if (oeffnen) sparki.gripperOpen(wegCm);
  else sparki.gripperClose(wegCm);

  while (sparki.areMotorsRunning()) {
    leseBefehle();
    if (bewegungAbgebrochen) break;
    if (millis() - letzteAusgabe >= 1000) sendeBewegungsTelemetrie();
    delay(1);
  }

  if (bewegungAbgebrochen) sparki.gripperStop();
  bewegungLaeuft = false;
  if (!bewegungAbgebrochen) greiferOffen = oeffnen;
  return !bewegungAbgebrochen;
}

bool fahreZeitSchrittweise(int linksRichtung, int rechtsRichtung, unsigned long dauer) {
  bewegungsFehler = 0;
  bewegungAbgebrochen = false;
  bewegungLaeuft = true;
  bewegungFaehrt = true;
  sparki.motorRotate(MOTOR_LEFT, linksRichtung, MAX_TEMPO);
  sparki.motorRotate(MOTOR_RIGHT, rechtsRichtung, MAX_TEMPO);

  unsigned long start = millis();
  unsigned long letzteSensorpruefung = start;
  while (!bewegungAbgebrochen && bewegungsFehler == 0 && millis() - start < dauer) {
    leseBefehle();
    if (bewegungAbgebrochen) break;

    if (millis() - letzteSensorpruefung >= SENSORPRUEFUNG_MS) {
      letzteSensorpruefung = millis();
      byte sicherheitsFehler = pruefeBewegungssicherheit(linksRichtung == DIR_CCW && rechtsRichtung == DIR_CW);
      if (sicherheitsFehler != 0) bewegungsFehler = sicherheitsFehler;
      if (millis() - letzteAusgabe >= 1000) sendeBewegungsTelemetrie();
    }
    delay(1);
  }

  sparki.moveStop();
  bewegungFaehrt = false;
  bewegungLaeuft = false;
  return !bewegungAbgebrochen && bewegungsFehler == 0;
}

bool autoclearKannWeiter() {
  leseBefehle();
  return programmLaeuft;
}

void raeumeHindernis() {
  autoclearLaeuft = true;
  objektTreffer = 0;
  sparki.moveStop();
  Serial.println(F("STATUS:HINDERNIS"));

  bewegungsFehler = 0;
  bool erfolgreich = autoclearKannWeiter();
  int abstand = erfolgreich ? sparki.ping() : -1;
  float vorfahrtCm = abstand < 0 ? 5.5 : abstand + 1;
  if (vorfahrtCm > 8.0) vorfahrtCm = 8.0;
  if (erfolgreich) erfolgreich = greiferFahrenMitAbbruch(true, 7.0);
  if (erfolgreich && autoclearKannWeiter()) {
    long schritte = (long)(STEPS_PER_CM * vorfahrtCm);
    erfolgreich = bewegeSchrittweise(schritte, DIR_CCW, DIR_CW, true);
  }
  if (erfolgreich && autoclearKannWeiter()) erfolgreich = greiferFahrenMitAbbruch(false, 2.0);
  if (erfolgreich && autoclearKannWeiter()) {
    long schritte = (long)(STEPS_PER_DEGREE * 90);
    erfolgreich = bewegeSchrittweise(schritte, DIR_CW, DIR_CW, false);
  }
  if (erfolgreich && autoclearKannWeiter()) {
    erfolgreich = fahreZeitSchrittweise(DIR_CCW, DIR_CW, 1000);
  }
  if (erfolgreich && autoclearKannWeiter()) erfolgreich = greiferFahrenMitAbbruch(true, 2.0);
  if (erfolgreich && autoclearKannWeiter()) {
    erfolgreich = fahreZeitSchrittweise(DIR_CW, DIR_CCW, 1000);
  }
  if (erfolgreich && autoclearKannWeiter()) {
    long schritte = (long)(STEPS_PER_DEGREE * 90);
    erfolgreich = bewegeSchrittweise(schritte, DIR_CCW, DIR_CCW, false);
  }

  if (autoclearKannWeiter() && bewegungsFehler == 0 && erfolgreich) {
    Serial.println(F("STATUS:HINDERNIS_FERTIG"));
  } else {
    Serial.println(F("STATUS:HINDERNIS_ABGEBROCHEN"));
    if (bewegungsFehler == 1) {
      programmLaeuft = false;
      sparki.moveStop();
    }
  }
  autoclearLaeuft = false;
  objektTreffer = 0;
}

void pruefeAutoclearHindernis() {
  if (!programmLaeuft || !autoclearEin || autoclearLaeuft || bewegungLaeuft) return;
  if (millis() - letzteAutoclearPruefung < HINDERNISPRUEFUNG_MS) return;
  letzteAutoclearPruefung = millis();

  int abstand = sparki.ping_single();
  if (abstand >= 0 && abstand <= AUTOCLEAR_ABSTAND_CM) {
    if (objektTreffer < 255) objektTreffer++;
  } else {
    objektTreffer = 0;
  }

  if (objektTreffer >= AUTOCLEAR_NOETIGE_TREFFER) raeumeHindernis();
}

bool sucheLinieSchrittweise() {
  long schritte = (long)(STEPS_PER_DEGREE * 3);
  bool erfolgreich = bewegeSchrittweise(schritte, DIR_CW, DIR_CW, false);
  if (!erfolgreich && bewegungsFehler == 1) {
    programmLaeuft = false;
    sparki.moveStop();
  }
  return erfolgreich;
}

void zeichneGesichtHappy() {
  sparki.drawCircle(64, 32, 28);
  sparki.drawCircleFilled(53, 23, 2);
  sparki.drawCircleFilled(75, 23, 2);
  sparki.drawLine(50, 39, 55, 44);
  sparki.drawLine(55, 44, 64, 48);
  sparki.drawLine(64, 48, 73, 44);
  sparki.drawLine(73, 44, 78, 39);
}

void zeichneGesichtSad() {
  sparki.drawCircle(64, 32, 28);
  sparki.drawCircleFilled(53, 23, 2);
  sparki.drawCircleFilled(75, 23, 2);
  sparki.drawLine(50, 46, 55, 41);
  sparki.drawLine(55, 41, 64, 38);
  sparki.drawLine(64, 38, 73, 41);
  sparki.drawLine(73, 41, 78, 46);
}

void zeichneGesichtSurprised() {
  sparki.drawCircle(64, 32, 28);
  sparki.drawCircle(53, 23, 5);
  sparki.drawCircle(75, 23, 5);
  sparki.drawCircle(64, 43, 6);
}

void zeichneGesichtNeutral() {
  sparki.drawCircle(64, 32, 28);
  sparki.drawCircleFilled(53, 23, 2);
  sparki.drawCircleFilled(75, 23, 2);
  sparki.drawLine(53, 43, 75, 43);
}

void zeichneGesichtThinking() {
  sparki.drawCircle(64, 32, 28);
  sparki.drawCircleFilled(53, 23, 2);
  sparki.drawCircleFilled(75, 23, 2);
  sparki.drawLine(70, 17, 79, 14);
  sparki.drawLine(59, 44, 69, 41);
  sparki.drawCircle(86, 12, 3);
  sparki.drawCircle(92, 7, 2);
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

  if (bewegungLaeuft && strcmp(arg, "STATUS") && strcmp(arg, "PING") && strcmp(arg, "LIGHT") && strcmp(arg, "EDGE") &&
      strcmp_P(arg, PSTR("BEEP")) && strcmp_P(arg, PSTR("LCD")) && strcmp_P(arg, PSTR("HEAD")) &&
      strcmp_P(arg, PSTR("SPEED")) && strcmp_P(arg, PSTR("AUTOCLEAR"))) {
    Serial.println(F("ERR BUSY"));
    return;
  }

  if (!strcmp_P(arg, PSTR("HEAD"))) {
    long grad;
    if (!leseGanzzahl(werte, &grad) || grad < -80 || grad > 80) {
      Serial.println(F("ERR RANGE"));
    } else {
      sparki.servo((int)grad);
      Serial.print(F("OK HEAD ")); Serial.println(grad);
    }
  } else if (!strcmp_P(arg, PSTR("SPEED"))) {
    long tempo;
    if (!leseGanzzahl(werte, &tempo) || tempo < MIN_TEMPO || tempo > MAX_TEMPO) {
      Serial.println(F("ERR RANGE"));
    } else {
      GRUNDTEMPO = (int)tempo;
      Serial.print(F("OK SPEED ")); Serial.println(tempo);
    }
  } else if (!strcmp_P(arg, PSTR("AUTOCLEAR"))) {
    if (!strcmp_P(werte, PSTR("ON"))) {
      autoclearEin = true;
      objektTreffer = 0;
      letzteAutoclearPruefung = millis() - HINDERNISPRUEFUNG_MS;
      Serial.println(F("OK AUTOCLEAR ON"));
    } else if (!strcmp_P(werte, PSTR("OFF"))) {
      autoclearEin = false;
      objektTreffer = 0;
      Serial.println(F("OK AUTOCLEAR OFF"));
    } else {
      Serial.println(F("ERR RANGE"));
    }
  } else if (!strcmp(arg, "PING")) {
    Serial.print(F("OK PING ")); Serial.println(bewegungLaeuft ? sparki.ping_single() : sparki.ping());
  } else if (!strcmp(arg, "LIGHT")) {
    Serial.print(F("OK LIGHT ")); Serial.print(sparki.lightLeft()); Serial.print(' ');
    Serial.print(sparki.lightCenter()); Serial.print(' '); Serial.println(sparki.lightRight());
  } else if (!strcmp(arg, "EDGE")) {
    Serial.print(F("OK EDGE ")); Serial.print(sparki.edgeLeft()); Serial.print(' ');
    Serial.print(sparki.lineLeft()); Serial.print(' '); Serial.print(sparki.lineCenter()); Serial.print(' ');
    Serial.print(sparki.lineRight()); Serial.print(' '); Serial.println(sparki.edgeRight());
  } else if (!strcmp_P(arg, PSTR("BEEP"))) {
    long hz, ms;
    if (!leseZweiGanzzahlen(werte, &hz, &ms) || hz < 100 || hz > 5000 || ms < 10 || ms > 2000) {
      Serial.println(F("ERR RANGE"));
    } else {
      sparki.beep((int)hz, (int)ms);
      Serial.print(F("OK BEEP ")); Serial.print(hz); Serial.print(' '); Serial.println(ms);
    }
  } else if (!strcmp_P(arg, PSTR("LCD"))) {
    char *unterbefehl = werte;
    char *endeUnterbefehl = unterbefehl;
    while (*endeUnterbefehl && *endeUnterbefehl != ' ' && *endeUnterbefehl != '\t') endeUnterbefehl++;
    char trennerUnterbefehl = *endeUnterbefehl;
    *endeUnterbefehl = '\0';
    char *lcdWerte = trennerUnterbefehl ? endeUnterbefehl + 1 : endeUnterbefehl;
    while (*lcdWerte == ' ' || *lcdWerte == '\t') lcdWerte++;

    if (!strcmp_P(unterbefehl, PSTR("TEXT"))) {
      byte textLaenge = 0;
      while (lcdWerte[textLaenge] != '\0' && textLaenge <= 30) textLaenge++;
      bool textGueltig = textLaenge >= 1 && textLaenge <= 30;
      for (byte i = 0; i < textLaenge && textGueltig; i++) {
        unsigned char zeichen = (unsigned char)lcdWerte[i];
        if (zeichen < 32 || zeichen > 126) textGueltig = false;
      }
      if (!textGueltig) {
        Serial.println(F("ERR RANGE"));
      } else {
        sparki.clearLCD();
        sparki.print(lcdWerte);
        sparki.updateLCD();
        Serial.println(F("OK LCD TEXT"));
      }
    } else if (!strcmp_P(unterbefehl, PSTR("CLEAR"))) {
      if (*lcdWerte != '\0') {
        Serial.println(F("ERR RANGE"));
      } else {
        sparki.clearLCD();
        sparki.updateLCD();
        Serial.println(F("OK LCD CLEAR"));
      }
    } else if (!strcmp_P(unterbefehl, PSTR("FACE"))) {
      if (!strcmp_P(lcdWerte, PSTR("HAPPY"))) {
        sparki.clearLCD();
        zeichneGesichtHappy();
      } else if (!strcmp_P(lcdWerte, PSTR("SAD"))) {
        sparki.clearLCD();
        zeichneGesichtSad();
      } else if (!strcmp_P(lcdWerte, PSTR("SURPRISED"))) {
        sparki.clearLCD();
        zeichneGesichtSurprised();
      } else if (!strcmp_P(lcdWerte, PSTR("NEUTRAL"))) {
        sparki.clearLCD();
        zeichneGesichtNeutral();
      } else if (!strcmp_P(lcdWerte, PSTR("THINKING"))) {
        sparki.clearLCD();
        zeichneGesichtThinking();
      } else {
        Serial.println(F("ERR UNKNOWN"));
        return;
      }
      sparki.updateLCD();
      Serial.print(F("OK LCD FACE ")); Serial.println(lcdWerte);
    } else {
      Serial.println(F("ERR UNKNOWN"));
    }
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
      greiferFahren(oeffnen, true);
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
      if (linieFehlerAktiv) {
        linieFehlerAktiv = false;
        fehlerLedAn = false;
        sparki.RGB(0, 0, 0);
        Serial.println(F("STATUS:LINIE_GEFUNDEN"));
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
        if (!linieFehlerAktiv) {
          linieFehlerAktiv = true;
          fehlerLedAn = true;
          letzteFehlerBlink = millis();
          sparki.RGB(100, 0, 0);
          Serial.println(F("STATUS:LINIE_VERLOREN"));
        } else if (millis() - letzteFehlerBlink >= LED_BLINK_MS) {
          letzteFehlerBlink = millis();
          fehlerLedAn = !fehlerLedAn;
          if (fehlerLedAn) sparki.RGB(100, 0, 0);
          else sparki.RGB(0, 0, 0);
        }
        sucheLinieSchrittweise();
      }
    }
  } else {
    sparki.moveStop();
  }

  pruefeAutoclearHindernis();

  if (millis() - letzteAusgabe >= 1000) {
    sendeTelemetrie(links, mitte, rechts, abweichung, linksTempo, rechtsTempo);
  }
}



