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
3. `starten.cmd` doppelklicken – legt beim ersten Mal eine `.venv` an, installiert PySerial
   und öffnet die Steuerseite.
4. Port wählen (Standard `COM7`), **Verbinden**, dann **Start** / **Stopp**.
5. **Sketch kompilieren & hochladen** kompiliert `firmware/` und flasht den Sparki.

`build/` ist nicht im Repo; `kompilieren.cmd` erzeugt die HEX-Datei neu.

> **Hinweis:** In `kompilieren.cmd` ist der Pfad zur AVR-Toolchain (`TOOLCHAIN`) noch
> rechnerspezifisch. Auf einem anderen Rechner diesen Pfad anpassen.
> Der Upload nutzt für den Bootloader-Reset fest `COM7` (`backend/app.py`, Funktion `upload`).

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
- [ ] Sensor-Befehle (`PING`, `SCAN`, `LIGHT`, `EDGE`, `GRIP`)
- [ ] Agent mit Tools (Codex/OpenAI) und Missions-Eingabe
- [ ] Sicherheit: Kanten-Stopp in der Firmware, Limits im Backend
