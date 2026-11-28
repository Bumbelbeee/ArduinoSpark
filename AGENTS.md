# AGENTS.md – Regeln für Codex und andere Agenten

Lies vor jeder Aufgabe `README.md`, `docs/protocol.md` und `docs/api.md`.

## Projekt

ArcBotics Sparki (Arduino Leonardo / ATmega32U4) folgt einer Linie und wird über eine lokale
Weboberfläche gesteuert. Ziel: Ein KI-Agent steuert Sparki über Sensoren und Befehle selbst
(Beobachten → Denken → Handeln), z. B. Mission „Finde den Becher“. Sparki hat keine Kamera;
der Agent kennt die Welt nur über Sensorwerte (später zusätzlich ein Foto von oben).

- `firmware/Sparki_Linienfolger/` – Arduino-Sketch, läuft auf Sparki
- `backend/` – lokaler HTTP-Server (`app.py`), Serial, Upload, Agent, Fake-Sparki
- `web/index.html` – Steuerseite (reines HTML/JS, kein Build-Schritt, keine Frameworks)
- `docs/protocol.md` – serielles Protokoll, Vertrag Firmware ↔ Backend
- `docs/api.md` – HTTP-API, Vertrag Backend ↔ Website

Entwicklung unter Windows. Kompilieren: `kompilieren.cmd`. Starten: `starten.cmd`
(http://127.0.0.1:8765). 9600 Baud, Standardport COM7.

## Parallelarbeit: mehrere Agenten gleichzeitig

Es arbeiten bis zu drei Agenten parallel, jeder in seinem eigenen Arbeitsordner
(Git-Worktree) und auf seinem eigenen Branch. Damit sie sich nicht in die Quere kommen:

| Rolle | darf ändern | Branch beginnt mit |
| --- | --- | --- |
| Firmware | `firmware/` | `feature/fw-` |
| Backend | `backend/` (inkl. Agent und Fake-Sparki) | `feature/be-` |
| Website | `web/` | `feature/web-` |
| Debugger | **nichts** – liest nur und schreibt Prompts für die anderen Rollen | – |

- **Ändere nur Dateien deiner Rolle.** Die Rolle steht im Prompt. Steht keine da, frag nach.
- `docs/protocol.md`, `docs/api.md`, `AGENTS.md` und `README.md` ändern nur Menschen.
  Brauchst du eine Änderung am Vertrag, schreib sie als Vorschlag in deine Abschlussmeldung
  und baue nichts, was davon abweicht.
- Halte dich exakt an die Formate in `docs/protocol.md` und `docs/api.md` – die anderen
  Agenten bauen gleichzeitig gegen genau diese Formate.
- Arbeite nie direkt auf `main`. Kein `git push --force`, kein Rebase fremder Branches.
- Committe in kleinen Schritten mit klarer Nachricht.

## Rolle Debugger

Bekommt Logs, Screenshots oder Test-Ergebnisse, findet die **Ursache** im Code und schreibt
daraus fertige Prompts für die Rollen Firmware, Backend und Website. **Ändert selbst keine
Datei, committet nichts, wechselt keinen Branch.** Arbeitet auf dem aktuellen `main`
(vorher `git pull`, nur lesend).

0. **Daten selbst holen**, bevor du fragst:
   - `logs/latest.log` lesen (vom Backend geschrieben: jeder gesendete Befehl `TX`, jede
     empfangene Zeile `RX`, HTTP-Aufrufe, Fehler, Testergebnisse der Website `CLIENT`).
     Ältere Sitzungen liegen daneben als `logs/session-*.log`.
   - Läuft der Server: `GET http://127.0.0.1:8765/api/status` und `/api/logs?after=0` abfragen.
   - Was der Mensch dir schickt (kopierter Seitentext, Screenshots, Beobachtungen am Roboter),
     ist Ergänzung – gleiche es mit dem Log ab.
   - Fehlt `logs/latest.log`, sag das und arbeite mit dem, was da ist.
1. Log Zeile für Zeile gegen `docs/protocol.md` und `docs/api.md` halten und den Weg eines
   Befehls verfolgen: Website → Backend (Serial-Worker) → Firmware → Antwort zurück.
2. Im Code nachweisen, nicht raten: zu jedem Fehler Symptom (welche Log-Zeile / welcher Test),
   Ursache (Datei + Zeile), Beleg (warum genau das die Ursache ist).
3. Dann pro betroffener Rolle **einen** Prompt im Format unten. Rollen ohne Fehler bekommen
   keinen Prompt („Website: nichts zu tun“). Jeder Prompt muss für sich allein verständlich sein –
   der empfangende Agent kennt weder das Log noch diese Analyse.
4. Fixes im Prompt so eng wie möglich beschreiben: welche Funktion, welches Verhalten, was
   unverändert bleiben muss. Keine Umbauten nebenbei.
5. Hängen zwei Rollen voneinander ab (z. B. Firmware ändert Antwortformat, Backend muss es
   lesen), die Reihenfolge angeben, in der gemergt werden muss.
6. Liegt der Fehler im Vertrag (`protocol.md`/`api.md`), einen Änderungsvorschlag für die
   Menschen formulieren statt eines Prompts.

Prompt-Format (als Codeblock, damit man ihn direkt kopieren kann):

```
Rolle: <Firmware|Backend|Website>. Du darfst nur <Ordner> ändern. Branch: fix/<kurzname>.
Lies AGENTS.md, docs/protocol.md und docs/api.md.

Fehler: <Symptom in einem Satz, mit der Log-Zeile oder dem Testnamen>
Ursache: <Datei, Funktion, Zeile – was genau falsch ist>
Aufgabe: <was zu ändern ist, so eng wie möglich>
Muss unverändert bleiben: <z. B. G/S-Verhalten, Telemetrie-Format, Endpunkte>
Testen: <Fake-Modus / Kompilieren / Handtest am Sparki mit erwartetem Ergebnis>
Committen auf fix/<kurzname>.
```

Am Ende: Merge-Reihenfolge und die Hardware-Tests, die danach erneut laufen müssen.

## Sparki und COM-Port: nur Menschen

- **Kein Agent flasht den Sparki und kein Agent öffnet den COM-Port.** Kein Upload (avrdude,
  arduino-builder mit Upload, `/api/upload`, Bootloader-Reset), kein Serial Monitor, kein
  `python backend/app.py` ohne `--fake`. Kompilieren (`kompilieren.cmd`) ist erlaubt.
- Grund: Der Port gehört dem laufenden Server der Menschen. Ein fremder Zugriff reißt dessen
  Verbindung ab, und ein Upload aus einem Feature-Branch ersetzt unbemerkt die getestete Firmware.
- Hardware-Tests beschreibst du in der Abschlussmeldung; ausführen tun sie die Menschen.

## Arbeitsweise

- Eine Aufgabe = kleine, in sich geschlossene Änderung. Keine Umbauten nebenbei.
- **Bestehende Funktionen, Variablen und Endpunkte nicht umbenennen** und keine Suffixe wie
  `_fixed` / `_new` anhängen. Erweitern statt neu schreiben.
- Bestehende Benennung beibehalten (Firmware: deutsche Namen wie `leseBefehle`, `programmLaeuft`).
- Neue Python-Abhängigkeiten nur wenn nötig, dann in `backend/requirements.txt` eintragen.
- Nichts aus `build/`, `.venv/` oder `.env` committen. API-Keys nur aus Umgebungsvariablen
  bzw. `.env` lesen (`OPENAI_API_KEY`, Modell aus `OPENAI_MODEL`), nie in den Code schreiben.

## Firmware – harte Grenzen (nur 2,5 KB RAM, 28 KB Flash)

- Keine `String`-Objekte. Eingehende Zeilen in einen festen `char`-Puffer (max. 40 Zeichen).
- Alle konstanten Texte mit `F("...")`.
- Lange Ausgaben stückweise mit `Serial.print`, nie komplett im RAM zusammenbauen.
- Befehle müssen jederzeit gelesen werden; `S` muss eine laufende Bewegung sofort unterbrechen.
  Bewegungen deshalb in kleinen Schritten ausführen und dazwischen Serial und Sensoren prüfen.
- Sicherheit gehört in die Firmware: Kanten- und Hindernis-Stopp hängen nicht vom Agenten ab.
- Bestehende Befehle `G`/`S` und das Telemetrie-Format nicht verändern.
- Nach Firmware-Änderungen kompilieren und die Speicherbelegung melden
  („Global variables use … bytes“). Ziel: unter 75 % des dynamischen Speichers.

## Backend

- Genau ein Thread besitzt den Serial-Port. Befehle nacheinander senden, auf die passende
  `OK`/`ERR`-Zeile warten (Timeout 5 s, `SCAN` 15 s). Telemetrie- und `STATUS:`-Zeilen weiter
  ins bestehende Log schreiben, nicht als Antwort werten.
- **Fake-Modus:** `python backend/app.py --fake` ersetzt den echten Sparki durch einen
  simulierten (`backend/fake_sparki.py`), der exakt dieselben Antworten wie in
  `docs/protocol.md` liefert. Alles außer Firmware muss im Fake-Modus testbar sein.
- `--host 0.0.0.0` macht den Server im WLAN erreichbar (Standard bleibt `127.0.0.1`).
- Limits laut `docs/api.md` erzwingen; `/api/stop` geht immer sofort durch.
- Jeden Agent-Schritt ins Agent-Log schreiben, damit die Website ihn live zeigen kann.

## Website

- Bestehende Funktionen der Seite (Verbinden, Start/Stopp, Upload, Live-Logs) erhalten.
- Nur Endpunkte aus `docs/api.md` benutzen. Fehler (`{"error": …}`) sichtbar anzeigen.
- Der STOP-Knopf ist immer sichtbar und groß.
- Dateien immer als UTF-8 lesen und schreiben (unter Windows/PowerShell ausdrücklich
  `-Encoding utf8` bzw. `encoding="utf-8"` angeben). Danach prüfen, dass Umlaute und Symbole
  nicht als `Ã¤`, `â–` o. ä. in der Datei stehen.

## Fertig melden

Du kannst den Roboter nicht sehen. Beende jede Aufgabe mit:
1. Was du geändert hast (Dateien, kurz) und auf welchem Branch.
2. Ob es kompiliert / startet (Firmware: Speicherbelegung; Backend/Website: im Fake-Modus getestet?).
3. **Was ein Mensch am echten Sparki testen muss**, als kurze Schritt-Liste mit erwartetem Ergebnis.
4. Vorschläge für Änderungen an `docs/protocol.md` oder `docs/api.md`, falls nötig.
