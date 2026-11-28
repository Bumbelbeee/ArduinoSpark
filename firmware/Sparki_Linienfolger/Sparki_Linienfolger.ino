#include <Sparki.h>

const int SCHWELLE = 700;
const int LENKSTAERKE = 55;
const int MIN_TEMPO = 30;
const int MAX_TEMPO = 100;
const int MIN_SIGNAL = 10;
const int DREH_TEMPO = 45;
const unsigned long SUCHZEIT_MS = 500;

int letzteAbweichung = 0;
unsigned long linieVerlorenSeit = 0;
unsigned long letzteAusgabe = 0;
// Nach Reset/Upload sicher anhalten; Start erfolgt über den Befehl G.
bool programmLaeuft = false;
bool drehungAktiv = false;
bool nachDrehungWeiter = false;
bool begruessungAktiv = false;
bool nachBegruessungWeiter = false;
byte begruessungPhase = 0;
unsigned long begruessungPhasenZeit = 0;
bool rueckmeldungAktiv = false;
unsigned long rueckmeldungBis = 0;
// Behalte das zuvor bewährte Grundtempo bei; Tempo-Befehle ändern es danach.
int grundTempo = 100;

int begrenzen(int wert, int minimum, int maximum) {
  if (wert < minimum) return minimum;
  if (wert > maximum) return maximum;
  return wert;
}

void zeigeLCD(const char *zeile1, const char *zeile2) {
  sparki.clearLCD();
  sparki.drawString_P(0, 0, zeile1);
  sparki.drawString_P(0, 2, zeile2);
  sparki.updateLCD();
}

void zeigeBetriebsstatus() {
  if (begruessungAktiv) {
    zeigeLCD(PSTR("Hello..."), PSTR("Please wait"));
  } else if (drehungAktiv) {
    zeigeLCD(PSTR("Turning..."), PSTR("360 degrees"));
  } else if (programmLaeuft) {
    zeigeLCD(PSTR("Driving..."), PSTR("Line follower"));
  } else {
    zeigeLCD(PSTR("Stopped"), PSTR("Ready"));
  }
}

void zeigeBefehl(const char *meldung) {
  sparki.beep(1800, 40);
  zeigeLCD(meldung, PSTR(""));
  rueckmeldungAktiv = true;
  rueckmeldungBis = millis() + 1000;
}

void aktualisiereRueckmeldung() {
  if (rueckmeldungAktiv && (long)(millis() - rueckmeldungBis) >= 0) {
    rueckmeldungAktiv = false;
    zeigeBetriebsstatus();
  }
}

void starteDrehung() {
  if (drehungAktiv) return;

  sparki.moveStop();
  programmLaeuft = false;
  nachDrehungWeiter = true;
  letzteAbweichung = 0;
  linieVerlorenSeit = 0;

  long schritte = (long)(360.0 * STEPS_PER_DEGREE);
  sparki.motorRotate(MOTOR_LEFT, DIR_CCW, DREH_TEMPO, schritte);
  sparki.motorRotate(MOTOR_RIGHT, DIR_CCW, DREH_TEMPO, schritte);
  drehungAktiv = true;
  Serial.println("STATUS:DREHT");
  zeigeBefehl(PSTR("Turning..."));
}

void starteBegruessung() {
  if (begruessungAktiv || drehungAktiv) return;
  sparki.moveStop();
  sparki.servo(SERVO_CENTER);
  nachBegruessungWeiter = programmLaeuft;
  programmLaeuft = false;
  begruessungAktiv = true;
  begruessungPhase = 0;
  begruessungPhasenZeit = millis();
  Serial.println(F("STATUS:HELLO_START"));
  zeigeBefehl(PSTR("Hello..."));
}

void aktualisiereBegruessung() {
  unsigned long jetzt = millis();

  // Erst zwei Sekunden warten. Danach zweimal links 30 Grad, rechts 60 Grad.
  if (begruessungPhase == 0 && jetzt - begruessungPhasenZeit >= 2000) {
    sparki.servo(-30);
    begruessungPhase = 1;
    begruessungPhasenZeit = jetzt;
  } else if (begruessungPhase == 1 && jetzt - begruessungPhasenZeit >= 350) {
    sparki.servo(30);
    begruessungPhase = 2;
    begruessungPhasenZeit = jetzt;
  } else if (begruessungPhase == 2 && jetzt - begruessungPhasenZeit >= 350) {
    sparki.servo(-30);
    begruessungPhase = 3;
    begruessungPhasenZeit = jetzt;
  } else if (begruessungPhase == 3 && jetzt - begruessungPhasenZeit >= 350) {
    sparki.servo(30);
    begruessungPhase = 4;
    begruessungPhasenZeit = jetzt;
  } else if (begruessungPhase == 4 && jetzt - begruessungPhasenZeit >= 350) {
    sparki.servo(SERVO_CENTER);
    begruessungPhase = 5;
    begruessungPhasenZeit = jetzt;
  } else if (begruessungPhase == 5 && jetzt - begruessungPhasenZeit >= 350) {
    begruessungAktiv = false;
    programmLaeuft = nachBegruessungWeiter;
    nachBegruessungWeiter = false;
    letzteAbweichung = 0;
    linieVerlorenSeit = 0;
    if (programmLaeuft) Serial.println(F("STATUS:HELLO_FERTIG"));
    else Serial.println(F("STATUS:HELLO_FERTIG_GESTOPPT"));
    zeigeBetriebsstatus();
  }
}

void setup() {
  Serial.begin(9600);
  zeigeBetriebsstatus();
}

void leseBefehle() {
  while (Serial.available() > 0) {
    char befehl = Serial.read();
    if (befehl == 'S' || befehl == 's') {
      programmLaeuft = false;
      drehungAktiv = false;
      nachDrehungWeiter = false;
      begruessungAktiv = false;
      nachBegruessungWeiter = false;
      sparki.moveStop();
      sparki.servo(SERVO_CENTER);
      Serial.println("STATUS:GESTOPPT");
      zeigeBefehl(PSTR("Okay, Stop..."));
    } else if (befehl == 'G' || befehl == 'g') {
      programmLaeuft = true;
      linieVerlorenSeit = 0;
      Serial.println("STATUS:LAEUFT");
      zeigeBefehl(PSTR("Continue"));
    } else if (befehl == 'D' || befehl == 'd') {
      if (programmLaeuft) starteDrehung();
      else Serial.println(F("STATUS:DREHEN_ABGELEHNT_GESTOPPT"));
    } else if (befehl == 'H' || befehl == 'h') {
      starteBegruessung();
    } else if (befehl == 'L' || befehl == 'l') {
      grundTempo = MIN_TEMPO;
      Serial.print("STATUS:TEMPO:"); Serial.println(grundTempo);
      zeigeBefehl(PSTR("Slower (30%)"));
    } else if (befehl == 'F' || befehl == 'f') {
      grundTempo = MAX_TEMPO;
      Serial.print("STATUS:TEMPO:"); Serial.println(grundTempo);
      zeigeBefehl(PSTR("Faster (100%)"));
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

  if (begruessungAktiv) {
    aktualisiereBegruessung();
  } else if (drehungAktiv) {
    if (!sparki.areMotorsRunning()) {
      drehungAktiv = false;
      letzteAbweichung = 0;
      linieVerlorenSeit = 0;
      programmLaeuft = nachDrehungWeiter;
      nachDrehungWeiter = false;
      if (programmLaeuft) Serial.println(F("STATUS:DREHUNG_FERTIG"));
      else Serial.println(F("STATUS:DREHUNG_FERTIG_GESTOPPT"));
      zeigeBetriebsstatus();
    }
  } else if (programmLaeuft) {
    if (linieErkannt) {
      abweichung = ((signalRechts - signalLinks) * 100) / summe;
      letzteAbweichung = abweichung;
      linieVerlorenSeit = 0;
      int korrektur = (abweichung * LENKSTAERKE) / 100;
      linksTempo = begrenzen(grundTempo + korrektur, MIN_TEMPO, MAX_TEMPO);
      rechtsTempo = begrenzen(grundTempo - korrektur, MIN_TEMPO, MAX_TEMPO);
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
    Serial.print(" Tempo:"); Serial.print(grundTempo);
    Serial.print(" Status:");
    if (begruessungAktiv) Serial.println("HELLO");
    else if (drehungAktiv) Serial.println("DREHT");
    else Serial.println(programmLaeuft ? "LAEUFT" : "GESTOPPT");
  }

  aktualisiereRueckmeldung();
}



