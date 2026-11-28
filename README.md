# Sparki Agent

ArcBotics Sparki, der einer Linie folgt und über eine lokale Weboberfläche gesteuert wird –
Ziel: ein KI-Agent (Codex/OpenAI), der den Roboter über Sensoren und Befehle selbst steuert.

## Aufbau

```
firmware/Sparki_Linienfolger/   Arduino-Sketch (Linienfolgen, serielle Befehle, Telemetrie)
backend/                        app.py: lokaler HTTP-Server, Serial-Verbindung, Kompilieren & Upload
web/                            index.html: Steuerseite mit Start/Stopp, Live-Logs, Upload
docs/protocol.md                serielles Protokoll – Vertrag zwischen Firmware und Backend
docs/api.md                     HTTP-API – Vertrag zwischen Backend und Website
docs/codex-plan.md              Plan und Prompts für drei parallele Codex-Agenten
AGENTS.md                       Regeln für Codex (Rollen, RAM-Grenzen, Verträge)
kompilieren.cmd                 kompiliert den Sketch für ArcBotics Sparki nach build/
starten.cmd                     startet die Weboberfläche unter http://127.0.0.1:8765
```

## Loslegen (Windows)

1. SparkiDuino installieren (Standardpfad `C:\Program Files (x86)\SparkiDuino`) und Python 3.
2. Sparki per USB anschließen und einschalten.
3. `starten.cmd` doppelklicken – legt beim ersten Mal eine `.venv` an, installiert die
   Python-Abhängigkeiten und öffnet die Steuerseite.
4. Port wählen (Standard `COM7`), **Verbinden**, dann **Start** / **Stopp**.
5. **Sketch kompilieren & hochladen** kompiliert `firmware/` und flasht den Sparki.

`build/` ist nicht im Repo; `kompilieren.cmd` erzeugt die HEX-Datei neu.

> **Hinweis:** `kompilieren.cmd` verwendet die AVR-Toolchain aus der SparkiDuino-Standardinstallation.
> Der Upload nutzt für den Bootloader-Reset den ausgewählten, verbundenen Port
> (`backend/app.py`, Funktion `upload`).

## Sprachsteuerung

Die Sprachsteuerung läuft offline mit Vosk und dem Mikrofon des Laptops. Lade das
[englische Vosk-Modell vosk-model-en-us-0.22-lgraph (ZIP, 128 MB)](https://alphacephei.com/vosk/models/vosk-model-en-us-0.22-lgraph.zip)
herunter und entpacke es so, dass diese Ordner vorhanden sind:

```
models/vosk-model-en-us-0.22-lgraph/am
models/vosk-model-en-us-0.22-lgraph/conf
models/vosk-model-en-us-0.22-lgraph/graph
```

`starten.cmd` installiert `vosk` und `sounddevice` automatisch. Verbinde den Sparki und
starte die Sprachsteuerung mit `POST /api/voice/start`; mit `POST /api/voice/stop` beendest
du sie. Bei fehlender Bibliothek oder fehlendem Modell steht die Ursache in `voiceError`
unter `/api/status`.

Erkannte englische Befehle:

- **Stop** / **Halt**: stoppt den Sparki und eine laufende Mission.
- **Continue** / **Resume** / **Go** / **Start**: startet das Linienfolgen.
- **Turn** / **Rotate** / **Spin**: dreht 360°; vorheriges Linienfolgen wird fortgesetzt.
- **Hello**: hält 2 Sekunden an, schwenkt den Sensorkopf zweimal von −30° auf +30°,
  zentriert ihn und setzt den vorherigen Fahrzustand fort.
- **Slower** / **Slow down**: setzt das Tempo auf 30 %.
- **Faster** / **Speed up**: setzt das Tempo auf 100 %.

Die Befehle werden erst nach abgeschlossener Erkennung ausgeführt. Außerhalb einer Mission
bestätigt Sparki die Erkennung mit einem kurzen Ton und Text auf dem Display.

## Arbeiten im Team

- `main` läuft immer und ist demo-fähig. Gemergt wird nur, was auf dem echten Sparki getestet ist.
- Pro Funktion ein kurzer Branch, z. B. `feature/sensor-commands`, `feature/agent-loop`,
  `feature/web-live-log`; nach ein bis zwei Stunden zurück nach `main`.
- Jeder vorzeigbare Stand bekommt einen Tag (`demo-1-line-follow`, `demo-2-…`).
  Notfall: `git checkout <tag>`.
- Neue serielle Befehle zuerst in `docs/protocol.md` eintragen.
- Vor dem Hochladen Serial Monitor und Weboberfläche trennen – der Port kann nur von einem
  Programm gleichzeitig benutzt werden.

## Stand

- [x] Linienfolgen mit Lenkregelung und Liniensuche bei Verlust
- [x] Start/Stopp per Serial und Weboberfläche, Live-Telemetrie, Upload aus dem Browser
- [x] Offline-Sprachsteuerung mit Vosk (Englisch)
- [ ] Sensor-Befehle (`PING`, `SCAN`, `LIGHT`, `EDGE`, `GRIP`)
- [ ] Agent mit Tools (Codex/OpenAI) und Missions-Eingabe
- [ ] Sicherheit: Kanten-Stopp in der Firmware, Limits im Backend
