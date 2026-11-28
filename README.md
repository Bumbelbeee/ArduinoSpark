# Sparki Agent

ArcBotics Sparki, der einer Linie folgt und über eine lokale Weboberfläche gesteuert wird –
Ziel: ein KI-Agent (Codex/OpenAI), der den Roboter über Sensoren und Befehle selbst steuert.

## Aufbau

```
firmware/Sparki_Linienfolger/   Arduino-Sketch (Linienfolgen, serielle Befehle, Telemetrie)
backend/                        app.py: lokaler HTTP-Server, Serial-Verbindung, Kompilieren & Upload
web/                            index.html: Steuerseite mit Start/Stopp, Live-Logs, Upload
docs/protocol.md                serielles Protokoll – Vertrag zwischen Firmware und Backend
kompilieren.cmd                 kompiliert den Sketch für ArcBotics Sparki nach build/
starten.cmd                     startet die Weboberfläche unter http://127.0.0.1:8765
```

## Loslegen (Windows)

1. SparkiDuino (Standardpfad `C:\Program Files (x86)\SparkiDuino`) und Python 3 samt `py`-Launcher installieren.
2. Das [englische Vosk-Modell vosk-model-en-us-0.22-lgraph (ZIP, 128 MB)](https://alphacephei.com/vosk/models/vosk-model-en-us-0.22-lgraph.zip) herunterladen. Im Repo den Ordner `models` anlegen und das ZIP so entpacken, dass `models/vosk-model-en-us-0.22-lgraph/am`, `conf` und `graph` enthält. Das Modell ist größer als die bisherige kleine Variante, unterstützt aber weiterhin die zur Befehlssteuerung benötigte Laufzeit-Grammatik.
3. Sparki per USB anschließen und einschalten.
4. `starten.cmd` doppelklicken – legt beim ersten Mal eine `.venv` an und installiert die Python-Abhängigkeiten.
5. Port wählen (Standard `COM8`), **Verbinden**, dann **Start** / **Stopp**.
6. **Sprachsteuerung starten** anklicken und auf Englisch „Stop“, „Continue“, „Turn“, „Hello“, „Slower“ oder „Faster“ sagen. Alternativen: „Resume“, „Rotate“, „Spin“, „Slow down“ und „Speed up“. „Turn“ löst während des Fahrens eine 360°-Drehung aus; danach folgt Sparki weiter der Linie. „Hello“ hält den Roboter zwei Sekunden an, schwenkt den Sensorkopf zweimal von 30° links auf 30° rechts, zentriert ihn wieder und setzt den vorherigen Fahrzustand fort. „Slower“ setzt das Grundtempo auf 30 %, „Faster“ auf 100 %. Befehle werden nach abgeschlossener Erkennung der Äußerung ausgeführt. Vosk läuft lokal auf dem Laptop.
7. **Sketch kompilieren & hochladen** kompiliert `firmware/` und flasht den Sparki. Nach dem Upload bleibt er zunächst gestoppt.

`build/` ist nicht im Repo; `kompilieren.cmd` erzeugt die HEX-Datei neu.

> **Hinweis:** `kompilieren.cmd` verwendet die AVR-Toolchain der Standardinstallation von SparkiDuino.
> Der Upload nutzt für den Bootloader-Reset den ausgewählten Port (`backend/app.py`, Funktion `upload`).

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
- [x] Offline-Sprachsteuerung über Laptop-Mikrofon (English: “Stop” / “Continue” / “Turn” / “Slower” / “Faster”)
- [ ] Sensor-Befehle (`PING`, `SCAN`, `LIGHT`, `EDGE`, `GRIP`)
- [ ] Agent mit Tools (Codex/OpenAI) und Missions-Eingabe
- [ ] Sicherheit: Kanten-Stopp in der Firmware, Limits im Backend
