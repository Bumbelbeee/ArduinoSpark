# Plan: drei Codex-Agenten parallel

Drei Agenten arbeiten gleichzeitig, jeder in seinem eigenen Ordner und Branch:
**Firmware**, **Backend**, **Website**. Die Regeln stehen in `AGENTS.md`, die Verträge in
`docs/protocol.md` (Serial) und `docs/api.md` (HTTP). Ihr seid die, die prüfen, mergen und am
echten Sparki testen.

---

## Phase 0 – Vorbereitung (du, 5 Minuten)

```
cd C:\Projekte\ArduinoSpark
git add .
git commit -m "Verträge (protocol.md, api.md), AGENTS.md für Parallelarbeit, Codex-Plan"
git push

git worktree add ..\Spark-fw  -b feature/fw-sensors
git worktree add ..\Spark-be  -b feature/be-tools
git worktree add ..\Spark-web -b feature/web-tools
```

Jetzt gibt es drei Ordner neben `ArduinoSpark`. In **jedem Ordner einen eigenen Codex** starten.
(Codex in der Cloud: keine Worktrees nötig, jede Aufgabe läuft separat und endet als Pull Request –
dann einfach den Branch-Namen aus dem Prompt verwenden.)

Für den Backend-Agenten eine `.env` im Ordner `Spark-be` anlegen (wird nicht committet):
```
OPENAI_API_KEY=...
OPENAI_MODEL=<Modell, das ihr auf dem Hackathon nutzt>
```

---

## Phase 1 – parallel starten

### Prompt Firmware (Ordner `Spark-fw`)

```
Rolle: Firmware. Du darfst nur Dateien in firmware/ ändern. Branch: feature/fw-sensors.
Lies AGENTS.md und docs/protocol.md.

Aufgabe: Erweitere den bestehenden Sketch firmware/Sparki_Linienfolger um die neuen
Befehle aus docs/protocol.md, Abschnitt "Neue Befehle": PING, SCAN, LIGHT, EDGE, STATUS.
- Ersetze das zeichenweise Lesen in leseBefehle() durch einen Zeilen-Parser mit festem
  char-Puffer (40 Zeichen). G und S müssen weiter genau wie bisher funktionieren,
  auch als einzelnes Zeichen mit oder ohne Zeilenende.
- Antworten exakt im Format aus protocol.md, Zahlen ohne Einheit.
- SCAN-Winkel: positiv = rechts. Falls Sparkis Servo andersherum zählt, intern umrechnen.
- Telemetrie und Linienfolgen bleiben unverändert.
- Halte die RAM-Regeln aus AGENTS.md ein (kein String, F(), stückweise ausgeben).
Kompiliere mit kompilieren.cmd und melde die Speicherbelegung.
Noch NICHT: MOVE, TURN, GRIP, Sicherheits-Stopps – das kommt als eigene Aufgabe.
```

**Prüfen (am echten Sparki, Serial Monitor 9600, Zeilenende "Neue Zeile"):**
`PING` → `OK PING <zahl>` · Hand rechts vom Kopf, `SCAN -60 60 20` → kleinster Wert bei positivem
Winkel · `G` / `S` fahren und stoppen wie vorher · Telemetrie kommt weiter jede Sekunde.
Dann: Pull Request bzw. Merge nach `main`, Tag `demo-2-sensors`.

### Prompt Backend (Ordner `Spark-be`)

```
Rolle: Backend. Du darfst nur Dateien in backend/ ändern. Branch: feature/be-tools.
Lies AGENTS.md, docs/protocol.md und docs/api.md.

Aufgabe:
1. backend/fake_sparki.py: simulierter Sparki mit Mini-Welt. Tisch 100 x 60 cm,
   Sparki-Position (x, y) und Blickrichtung, ein Becher (Durchmesser 8 cm) an fester
   Position, optional ein Hindernis. Beantwortet alle Befehle aus protocol.md
   (G, S, PING, SCAN, LIGHT, EDGE, MOVE, TURN, GRIP, STATUS) exakt im dortigen Format,
   inklusive ERR EDGE am Tischrand, ERR OBSTACLE, ERR BUSY, ERR RANGE. Ultraschall
   vereinfacht: Abstand zum nächsten Objekt im Kegel von ±10° um die Messrichtung,
   Reichweite 100 cm. Erzeugt auch die Telemetrie-Zeile jede Sekunde.
2. app.py: Startoptionen --fake und --host (Standard 127.0.0.1). Ein Serial-Worker mit
   Befehls-Warteschlange: Befehl senden, auf passende OK/ERR-Zeile warten (Timeout 5 s,
   SCAN 15 s), Telemetrie- und STATUS:-Zeilen weiter ins bestehende Log. Im Fake-Modus
   spricht derselbe Worker mit fake_sparki statt mit dem Port.
3. Die Endpunkte aus docs/api.md, Abschnitt "Roboter-Tools", inklusive Limits und
   Fehlercodes. /api/status bekommt das Feld "fake". /api/stop geht immer sofort durch.
Bestehende Endpunkte und Funktionen nicht umbenennen oder im Verhalten ändern.
Teste alles im Fake-Modus (z. B. mit curl) und schreib die Testbefehle in deine Abschlussmeldung.
Noch NICHT: Mission/Agent – das kommt als eigene Aufgabe.
```

**Prüfen:** `python backend\app.py --fake` starten, im Browser `http://127.0.0.1:8765/api/scan`
per POST testen (oder die curl-Befehle aus der Meldung) · `/api/move` mit `{"cm": 50}` → `400` ·
Fake-Sparki an den Rand fahren → `409` mit `"EDGE"`. Dann mergen.

### Prompt Website (Ordner `Spark-web`)

```
Rolle: Website. Du darfst nur web/index.html ändern. Branch: feature/web-tools.
Lies AGENTS.md und docs/api.md.

Aufgabe: Erweitere die bestehende Steuerseite, ohne Verbinden, Start/Stopp, Upload und
Live-Logs zu verändern:
1. Großer roter STOP-Knopf, immer sichtbar (fixiert oben), ruft POST /api/stop.
2. Bereich "Manuell": Buttons für Vorwärts/Rückwärts 10 cm, Drehen ±45°, Greifer auf/zu,
   Abstand messen, Scan (-60 bis 60, Schritt 20). Ergebnisse und Fehler sichtbar anzeigen.
3. Scan-Anzeige: Halbkreis-Radar als SVG (0° oben, positiv = rechts), ein Strahl pro
   Messwert, nächstes Objekt hervorgehoben.
4. Bereich "Mission": Textfeld + Start (POST /api/mission), Zustand aus GET /api/mission,
   darunter ein Agent-Log, das GET /api/agent-log?after=<id> alle 500 ms abfragt.
   Einträge nach type unterschiedlich darstellen: thought (Gedanke, kursiv),
   tool_call (z. B. "→ scan(-60, 60, 20)"), tool_result, done (grün), error (rot).
   Solange das Backend die Mission-Endpunkte noch nicht hat (404), einen Hinweis
   "Agent noch nicht verfügbar" zeigen statt Fehlern.
5. Anzeige "Fake-Modus", wenn /api/status fake=true meldet.
Weiter reines HTML/JS/CSS in einer Datei, keine Frameworks, kein Build-Schritt.
Stil der bestehenden Seite beibehalten.
```

**Prüfen:** sobald das Backend gemergt ist: Backend im Fake-Modus starten, Seite öffnen,
alle Buttons durchklicken, Radar zeigt den Becher · STOP funktioniert. Dann mergen.

### Reihenfolge beim Mergen
1. **Backend** zuerst (danach ist alles im Fake-Modus testbar).
2. **Website** – vorher `git merge main` im Website-Ordner, dann gegen das Fake-Backend testen.
3. **Firmware**, sobald am echten Sparki getestet. Danach Fake-Modus aus, echter Test:
   Website → Scan → Radar zeigt echte Werte. Tag `demo-2-sensors`.

Nach jedem Merge in den anderen Ordnern `git merge main` ausführen, damit alle auf dem neuen
Stand weiterarbeiten.

---

## Phase 2 – Bewegung, Sicherheit, Agent

Neue Branches in denselben Ordnern:
```
cd ..\Spark-fw  && git checkout main && git pull && git checkout -b feature/fw-move
cd ..\Spark-be  && git checkout main && git pull && git checkout -b feature/be-agent
```

### Prompt Firmware 2

```
Rolle: Firmware. Nur firmware/. Branch: feature/fw-move. Lies AGENTS.md und docs/protocol.md.

Aufgabe: MOVE, TURN und GRIP laut protocol.md, inklusive Sicherheit:
- Bewegungen in kleinen Schritten (z. B. 1 cm bzw. 5°) ausführen; zwischen den Schritten
  Serial lesen (S bricht ab → ERR STOPPED) und bei Vorwärtsfahrt Kanten- und
  Ultraschall prüfen (→ ERR EDGE bzw. ERR OBSTACLE <cm>, nicht bei offenem Greifer).
- OK erst senden, wenn die Bewegung fertig ist. Während Linienfolgen → ERR BUSY.
- TURN positiv = rechts. Werte außerhalb der Grenzen → ERR RANGE.
- Die Schwellwerte für Kanten als Konstanten oben im Sketch, damit wir sie anpassen können.
Kompilieren, Speicherbelegung melden.
```

**Prüfen:** `TURN 90` dreht rechts · `MOVE 10` ≈ 10 cm (nachmessen!) · `S` während `MOVE 30`
stoppt sofort · an der Tischkante → `ERR EDGE` (Hand drunter halten!). Ergebnisse in
`docs/protocol.md` unter „Am echten Sparki geprüft“ abhaken.

### Prompt Backend 2 (Agent)

```
Rolle: Backend. Nur backend/. Branch: feature/be-agent.
Lies AGENTS.md, docs/protocol.md und docs/api.md.

Aufgabe: Der KI-Agent.
1. backend/agent.py: Agent-Schleife mit der OpenAI-API und Function Calling.
   Tools: move(cm), turn(deg), stop(), get_distance(), scan(from_deg, to_deg, step_deg),
   get_light(), get_edges(), gripper(action). Jedes Tool ruft intern dieselbe Logik wie
   die Endpunkte aus api.md (keine HTTP-Aufrufe an sich selbst). Tool-Beschreibungen
   nennen Einheiten, Vorzeichen (positiv = rechts) und Grenzen.
   Ablauf: Missionstext → Modell → Tool-Calls → Ergebnisse (auch Fehler wie EDGE als
   Ergebnis zurückgeben, nicht abbrechen) → bis das Modell mit "DONE: ..." oder
   "FAILED: ..." antwortet oder 30 Tool-Calls erreicht sind (dann stop() und failed).
   API-Key aus OPENAI_API_KEY, Modell aus OPENAI_MODEL (.env, falls vorhanden).
2. backend/agent_prompt.txt mit dem System-Prompt (Text unten), wird beim Start gelesen.
3. Endpunkte aus api.md, Abschnitt "Mission / Agent". Mission läuft in einem
   Hintergrund-Thread; /api/stop bricht sie ab (state "stopped").
4. Agent-Log: jeder Gedanke (Text des Modells vor dem Tool-Call), jeder Tool-Call und
   jedes Ergebnis als Eintrag mit type laut api.md.
Teste im Fake-Modus mit den Missionen "Miss den Abstand nach vorne" und
"Fahr zum nächsten Objekt und bleib 5 cm davor stehen".

System-Prompt für agent_prompt.txt:
Du steuerst Sparki, einen kleinen Roboter auf einem Tisch. Du kannst nichts sehen; du
weißt nur, was deine Sensoren melden. Beobachte immer, bevor du handelst. Um ein Objekt
zu finden: scannen, zum nächsten Messwert drehen, in kleinen Schritten (höchstens 10 cm)
fahren, nach jedem Schritt neu messen und die Richtung korrigieren. Etwa 5 cm vor dem
Ziel anhalten. Zum Greifen: Greifer öffnen, 3 cm vorfahren, Greifer schließen. Steht
etwas Unerwartetes im Weg: zurücksetzen, etwa 90° drehen, vorbeifahren, neu scannen.
Meldet ein Tool EDGE, fahr nie weiter in diese Richtung. Schreib vor jeder Aktion einen
kurzen Satz auf Deutsch, warum du sie machst. Beende mit "DONE: <Zusammenfassung>" oder
"FAILED: <Grund>".
```

**Prüfen:** im Fake-Modus beide Missionen über die Website starten, Agent-Log lesen ·
STOP während der Mission bricht ab. Dann mergen, danach echter Test mit Becher auf dem Tisch.
Tag `demo-3-agent`.

---

## Phase 3 – Augen von oben (wenn Zeit ist)

### Prompt Backend 3 (Vision)

```
Rolle: Backend. Nur backend/. Branch: feature/be-vision.
Aufgabe: GET /api/look laut api.md. Ein Foto von einer Webcam (Index aus Umgebungsvariable
CAMERA_INDEX, Standard 0) oder einer Bild-URL (CAMERA_URL, z. B. Handy mit IP-Webcam-App)
aufnehmen, verkleinern (max. 1024 px), an das Modell aus OPENAI_MODEL mit Bildeingabe
schicken: "Beschreibe von oben gesehen, wo Sparki steht und wohin er schaut, wo der
Becher ist und welche Hindernisse es gibt, mit grober Richtung und Entfernung relativ
zu Sparki." Antwort + Bild als data-URL zurückgeben. Zusätzlich Tool look() im Agenten.
Im Fake-Modus ohne Kamera: Beschreibung aus der Fake-Welt erzeugen, image leer.
Neue Abhängigkeit (opencv-python) in requirements.txt.
```

Die Website zeigt das Bild dann im Agent-Log (kleiner Website-Auftrag, falls gewünscht).
Tag `demo-4-vision`.

---

## Regeln für euch während des Tages

- Jede Agent-Meldung lesen: Was soll ein Mensch testen? Erst testen, dann mergen.
- Ein Agent will den Vertrag ändern? Ihr entscheidet, passt `protocol.md`/`api.md` auf `main`
  an und sagt den anderen Agenten Bescheid („git merge main, Vertrag geändert: …“).
- Nur einer flasht den Sparki. Vor dem Flashen Website/Serial Monitor trennen.
- Eine Stunde vor der Präsentation: keine neuen Features. Letzten guten Tag flashen, proben.
