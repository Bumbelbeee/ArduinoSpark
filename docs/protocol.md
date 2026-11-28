# Serielles Protokoll Sparki ↔ Laptop

Verbindung: USB-Seriell, **9600 Baud**, Standardport `COM7`. Jede Zeile endet mit `\n`.
Dieses Dokument ist der **Vertrag** zwischen Firmware (`firmware/`) und Backend (`backend/`).
Nur Menschen ändern diese Datei. Braucht ein Agent eine Änderung, schlägt er sie vor und
baut sie nicht eigenmächtig ein.

## Richtungen und Einheiten (gelten überall)

- Strecken in **cm**, Winkel in **Grad**.
- `MOVE`: positiv = vorwärts, negativ = rückwärts.
- `TURN`: **positiv = nach rechts** (im Uhrzeigersinn, von oben gesehen), negativ = nach links.
- `SCAN`-Winkel: 0 = geradeaus, **positiv = rechts**, negativ = links, Bereich −80 … 80.
  Die Firmware rechnet intern so um, dass das stimmt – egal wie Sparkis Servo selbst zählt.
- Abstand `-1` = nichts im Messbereich.

## Bestehende Befehle (nicht verändern)

| Befehl | Wirkung | Antwort |
| --- | --- | --- |
| `G` | Linienfolgen starten | `STATUS:LAEUFT` |
| `S` | Alles stoppen: Linienfolgen **und** laufende `MOVE`/`TURN` | `STATUS:GESTOPPT` |

## Telemetrie (bestehend, nicht verändern)

Einmal pro Sekunde, ungefragt:

```
L:<links> M:<mitte> R:<rechts> Fehler:<abweichung> Motor:<links>/<rechts> Status:<LAEUFT|GESTOPPT>
```

Das Backend muss Telemetrie- und `STATUS:`-Zeilen von Befehlsantworten unterscheiden:
**Antworten auf neue Befehle beginnen immer mit `OK ` oder `ERR `.**

## Neue Befehle

Ein Befehl pro Zeile. Auf jeden neuen Befehl kommt **genau eine** Antwortzeile `OK …` oder
`ERR <GRUND> …`. `MOVE`, `TURN` und `GRIP` antworten erst, wenn die Bewegung fertig ist.
Läuft gerade das Linienfolgen (`G`), werden `MOVE`, `TURN` und `GRIP` mit `ERR BUSY` abgelehnt.

| Befehl | Wirkung | Antwort bei Erfolg |
| --- | --- | --- |
| `PING` | Ultraschall-Abstand messen (Kopf bleibt, wo er ist) | `OK PING 23` |
| `SCAN <von> <bis> <schritt>` | Kopf von `<von>` bis `<bis>` drehen, bei jedem Schritt messen (ca. 150 ms Pause), danach Kopf auf 0 | `OK SCAN -60:45 -40:38 -20:22 0:21 20:-1 40:80 60:-1` |
| `LIGHT` | 3 Lichtsensoren lesen | `OK LIGHT <links> <mitte> <rechts>` |
| `EDGE` | 5 Boden-Sensoren lesen, von links nach rechts | `OK EDGE <kanteL> <linieL> <linieM> <linieR> <kanteR>` |
| `MOVE <cm>` | geradeaus fahren, −30 … 30 | `OK MOVE 10` |
| `TURN <grad>` | auf der Stelle drehen, −180 … 180 | `OK TURN 90` |
| `GRIP OPEN` / `GRIP CLOSE` | Greifer öffnen/schließen, danach Motor aus | `OK GRIP OPEN` |
| `STATUS` | Kurzzustand | `OK STATUS mode=<IDLE\|LINE\|MOVE> dist=<cm>` |

## Anzeige und Ton

Gleiches Prinzip wie oben: ein Befehl pro Zeile, genau eine Antwortzeile `OK …` / `ERR …`.
Erlaubt auch während des Linienfolgens (kein `ERR BUSY`), weil keine Motoren bewegt werden.

| Befehl | Wirkung | Antwort bei Erfolg |
| --- | --- | --- |
| `BEEP <hz> <ms>` | Ton mit Frequenz 100 … 5000 Hz für 10 … 2000 ms; antwortet sofort, der Ton läuft weiter | `OK BEEP 880 200` |
| `LCD TEXT <text>` | Display löschen, Text oben links anzeigen, automatisch umbrechen. Max. 30 Zeichen, nur ASCII (Umlaute ersetzt das Backend: ä→ae, ö→oe, ü→ue, ß→ss) | `OK LCD TEXT` |
| `LCD CLEAR` | Display löschen | `OK LCD CLEAR` |
| `LCD FACE <name>` | Gesicht zeichnen, `<name>` ∈ `HAPPY`, `SAD`, `SURPRISED`, `NEUTRAL`, `THINKING` | `OK LCD FACE HAPPY` |

Fehler: Werte außerhalb der Grenzen → `ERR RANGE`; unbekanntes Gesicht oder Unterbefehl → `ERR UNKNOWN`.

## Kopf, Tempo, Hindernis räumen (aus den Branches `ben` und `talha`)

Gleiches Prinzip: eine Zeile pro Befehl, genau eine Antwortzeile `OK …` / `ERR …`.
**Keine Einzelbuchstaben-Befehle außer `G` und `S`** – sie zerstören längere Befehle (`LIGHT` → `L`).

| Befehl | Wirkung | Antwort bei Erfolg |
| --- | --- | --- |
| `HEAD <grad>` | Sensorkopf auf Winkel stellen, −80 … 80, positiv = rechts. Bleibt dort (SCAN stellt danach wie bisher auf 0) | `OK HEAD 30` |
| `SPEED <prozent>` | Grundtempo des Linienfolgens, 30 … 100 (nach dem Start 100). Wirkt sofort, auch während des Linienfolgens | `OK SPEED 30` |
| `AUTOCLEAR ON` / `AUTOCLEAR OFF` | Hindernis räumen während des Linienfolgens ein/aus (nach dem Start AUS) | `OK AUTOCLEAR ON` |

`HEAD`, `SPEED` und `AUTOCLEAR` sind auch während des Linienfolgens erlaubt (kein `ERR BUSY`).

**Hindernis räumen** (nur bei `AUTOCLEAR ON` und laufendem Linienfolgen): Ultraschall regelmäßig
messen; ist ein Objekt mehrmals hintereinander ≤ 6 cm entfernt → anhalten, Abstand erneut messen,
Greifer öffnen, um (gemessener Abstand + 1 cm) vorfahren (höchstens 8 cm), greifen, 90° links drehen, ca. 1 s vorschieben, loslassen, ca. 1 s zurück, 90° rechts
drehen, Linienfolgen fortsetzen. Kanten-Stopp gilt auch hier. Meldungen (ungefragt, wie `STATUS:LAEUFT`):
`STATUS:HINDERNIS` beim Beginn, `STATUS:HINDERNIS_FERTIG` danach, `STATUS:HINDERNIS_ABGEBROCHEN`
wenn ein Schritt abbricht (z. B. Tischkante oder `S`).

**Linie verloren** (während des Linienfolgens): nach der bisherigen kurzen Suche einmal
`STATUS:LINIE_VERLOREN` senden, RGB-LED rot blinken lassen, auf der Stelle in kleinen Schritten
weitersuchen; Linie wiedergefunden → LED aus, `STATUS:LINIE_GEFUNDEN`.

Telemetrie-Format bleibt unverändert.

## Fehlerantworten

| Antwort | Bedeutung |
| --- | --- |
| `ERR EDGE` | Tischkante erkannt, Bewegung sofort gestoppt |
| `ERR OBSTACLE <cm>` | Hindernis näher als 4 cm bei Vorwärtsfahrt, gestoppt (nicht bei offenem Greifer) |
| `ERR STOPPED` | Bewegung durch `S` abgebrochen |
| `ERR BUSY` | Linienfolgen läuft, erst `S` senden |
| `ERR RANGE` | Wert außerhalb des erlaubten Bereichs |
| `ERR UNKNOWN` | Befehl nicht erkannt |

## Am echten Sparki geprüft

Hier eintragen, was am Roboter getestet wurde (Datum, Befehl, Ergebnis):

- [ ] `TURN 90` dreht nach rechts
- [ ] `SCAN`: Objekt rechts liefert positiven Winkel
- [ ] `MOVE 10` fährt ca. 10 cm
- [ ] `ERR EDGE` an der Tischkante
