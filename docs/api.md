# HTTP-API des Backends

Vertrag zwischen Backend (`backend/`) und Website (`web/`). Nur Menschen ändern diese Datei.
Server: `http://127.0.0.1:8765` (mit `--host 0.0.0.0` im WLAN erreichbar).
Alle Antworten JSON. Fehler: `{"error": "<text>"}` mit Status
`400` (ungültige Eingabe/Limit), `409` (Roboter meldet `ERR …`, z. B. `"EDGE"`),
`503` (nicht verbunden).

## Bestehend (nicht verändern)

| Methode | Pfad | Body | Antwort |
| --- | --- | --- | --- |
| GET | `/` | – | Website |
| GET | `/api/status` | – | `{"connected": true, "running": false, "fake": false}` (`fake` neu) |
| GET | `/api/logs?after=<id>` | – | `{"lines": [{"id": 1, "text": "..."}]}` |
| POST | `/api/connect` | `{"port": "COM7"}` | `{"ok": true}` |
| POST | `/api/start` | – | `{"ok": true}` |
| POST | `/api/stop` | – | `{"ok": true}` – stoppt Roboter **und** laufende Mission, umgeht jede Warteschlange |
| POST | `/api/upload` | – | `{"ok": true}` |

## Roboter-Tools (neu)

| Methode | Pfad | Body | Antwort |
| --- | --- | --- | --- |
| GET | `/api/distance` | – | `{"cm": 23}` |
| POST | `/api/scan` | `{"from": -60, "to": 60, "step": 20}` | `{"readings": [{"angle": -60, "cm": 45}, ...], "closest": {"angle": 0, "cm": 21}}` |
| GET | `/api/light` | – | `{"left": 512, "center": 780, "right": 430}` |
| GET | `/api/edges` | – | `{"edge_left": 900, "line_left": 850, "line_center": 300, "line_right": 870, "edge_right": 910}` |
| POST | `/api/move` | `{"cm": 10}` | `{"ok": true, "cm": 10}` |
| POST | `/api/turn` | `{"deg": 90}` | `{"ok": true, "deg": 90}` |
| POST | `/api/gripper` | `{"action": "open"}` | `{"ok": true, "action": "open"}` |

Limits (im Backend erzwingen, Antwort `400`): `cm` −30 … 30, `deg` −180 … 180,
Scan-Winkel −80 … 80, `step` 5 … 40.

## Anzeige und Ton (neu)

| Methode | Pfad | Body | Antwort |
| --- | --- | --- | --- |
| POST | `/api/beep` | `{"hz": 880, "ms": 200}` | `{"ok": true, "hz": 880, "ms": 200}` |
| POST | `/api/lcd` | `{"text": "Hallo!"}` oder `{"face": "happy"}` oder `{"clear": true}` – genau eins davon | `{"ok": true}` |

Limits (Antwort `400`): `hz` 100 … 5000, `ms` 10 … 2000, `text` 1 … 30 Zeichen nach dem
Ersetzen der Umlaute, nur druckbares ASCII; `face` ∈ `happy`, `sad`, `surprised`, `neutral`, `thinking`.
Agent-Tools dazu: `beep(hz, ms)`, `show_text(text)`, `show_face(face)`, `clear_display()`.

### Melodie (ein Aufruf statt vieler)

| Methode | Pfad | Body | Antwort |
| --- | --- | --- | --- |
| POST | `/api/melody` | `{"notes": [{"hz": 262, "ms": 350}, {"hz": 0, "ms": 150}, ...], "gap_ms": 40}` | `{"ok": true, "played": 27, "duration_ms": 9800}` |

- Das Backend spielt die Noten selbst nacheinander ab: pro Note `BEEP <hz> <ms>` senden, dann
  `ms + gap_ms` warten (Takt kommt vom Laptop, nicht vom Modell). `hz: 0` = Pause (nichts senden, nur warten).
- Limits (Antwort `400`): 1 … 120 Noten, `hz` 0 oder 100 … 5000, `ms` 10 … 2000, `gap_ms` 0 … 500
  (Standard 40), Gesamtdauer max. 60 s.
- Antwortet erst, wenn die Melodie fertig ist. `/api/stop` bricht sie sofort ab
  (Antwort dann `409` mit `"STOPPED"`).
- Agent-Tool: `play_melody(notes, gap_ms)` – für jede Tonfolge mit mehr als zwei Tönen statt
  vieler einzelner `beep`-Aufrufe.

## Kopf, Tempo, Gesten, Sprache (aus den Branches `ben` und `talha`)

| Methode | Pfad | Body | Antwort |
| --- | --- | --- | --- |
| GET | `/api/ports` | – | `{"ports": [{"device": "COM7", "description": "…"}]}` |
| POST | `/api/head` | `{"deg": 30}` | `{"ok": true, "deg": 30}` |
| POST | `/api/speed` | `{"percent": 30}` | `{"ok": true, "percent": 30}` |
| POST | `/api/autoclear` | `{"on": true}` | `{"ok": true, "on": true}` |
| POST | `/api/spin` | – | `{"ok": true}` – 360°-Drehung; lief das Linienfolgen, wird es danach fortgesetzt |
| POST | `/api/hello` | – | `{"ok": true}` – Geste: anhalten, 2 s warten, Kopf 2× −30°/+30°, Kopf 0°, vorherigen Zustand fortsetzen |
| POST | `/api/voice/start` | – | `{"ok": true}` |
| POST | `/api/voice/stop` | – | `{"ok": true}` |

Limits (`400`): `deg` −80 … 80, `percent` 30 … 100.
`/api/spin` und `/api/hello` setzt das Backend aus bestehenden Befehlen zusammen (`S`, `TURN`, `HEAD`, `G`),
die Firmware braucht dafür nichts Neues. `/api/stop` bricht beide ab.

`/api/status` bekommt zusätzlich: `"speed": 100`, `"autoclear": false`, `"voiceActive": false`,
`"voiceError": ""`, `"port": "COM7"`.

**Sprachsteuerung** (offline mit Vosk, Englisch, Modell unter `models/`, nicht im Repo):
`stop`/`halt` → wie `/api/stop` (stoppt auch eine Mission) · `continue`/`resume`/`go`/`start` → `G` ·
`turn`/`rotate`/`spin` → `/api/spin` · `hello` → `/api/hello` · `slower`/`slow down` → `SPEED 30` ·
`faster`/`speed up` → `SPEED 100`. Nur fertig erkannte Äußerungen auslösen. Jede Erkennung als
`INFO VOICE <text>` loggen; Rückmeldung am Sparki: `BEEP 1800 40` und `LCD TEXT <Befehl>`
(nicht während einer laufenden Mission, dann gehört das Display dem Agenten).

Agent-Tools dazu: `follow_line(on)`, `set_speed(percent)`, `head(deg)`, `autoclear(on)`, `spin()`, `hello()`.

## Freies Zuhören und Sprechen

**Ablauf:** Die Sprachsteuerung (Vosk, offline) hört dauerhaft auf
1. die kurzen Befehle aus dem Abschnitt oben (stop, continue, turn, hello, slower, faster) und
2. das **Weckwort** „hey sparky“ (auch nur „sparky“).

Nach dem Weckwort: `BEEP 1200 80`, `LCD FACE SURPRISED`, Status `listening: "recording"`. Das Backend
nimmt auf, bis 1,2 s Stille oder max. 8 s, und schickt die Aufnahme (WAV, 16 kHz mono) an die OpenAI-
Transkription (Modell aus `OPENAI_TRANSCRIBE_MODEL`, Standard `whisper-1`; Sprache automatisch, Deutsch
und Englisch). Folgt das Weckwort direkt im selben Satz („hey sparky find the cup“), wird der Rest
dieses Satzes zusätzlich als Fallback genommen, falls die Transkription fehlschlägt.
Der erkannte Text startet eine **Mission** wie `POST /api/mission` (läuft schon eine: erst stoppen).
Leerer Text → `LCD TEXT ?` und zurück zu `listening: "wake"`.
`stop`/`halt` wirkt immer sofort, auch während Aufnahme oder Mission.

| Methode | Pfad | Body | Antwort |
| --- | --- | --- | --- |
| POST | `/api/voice/pause` | `{"paused": true}` | `{"ok": true}` – Website meldet, dass sie gerade spricht; solange keine Erkennung (gegen Selbst-Hören) |

`/api/status` zusätzlich: `"listening": "off" | "wake" | "recording" | "transcribing" | "paused"`,
`"lastHeard": "<zuletzt transkribierter Text>"`.

**Sprechen:** Agent-Tool `say(text)` – kurzer Satz (max. 200 Zeichen) an den Nutzer, in der Sprache
der Mission. Erscheint im Agent-Log mit `type: "say"`; die Website liest jeden `say`-Eintrag und die
`done`-Zusammenfassung mit der Sprachausgabe des Browsers vor. Das Backend schreibt dazu `LCD TEXT`
(gekürzt) und ein passendes Gesicht.

## Diagnose (neu)

| Methode | Pfad | Body | Antwort |
| --- | --- | --- | --- |
| POST | `/api/client-log` | `{"source": "hwtest", "text": "4. Scan-Richtung: FEHLER – closest.angle=-40"}` | `{"ok": true}` |

Das Backend schreibt alles, was zur Fehlersuche nötig ist, nach `logs/latest.log`
(beim Start wird die vorige Datei zu `logs/session-<datum>-<zeit>.log` umbenannt).
Eine Zeile pro Ereignis: `HH:MM:SS.mmm <ART> <text>` mit `ART` aus
`TX` (an Sparki gesendet), `RX` (von Sparki empfangen, vollständige Zeile),
`HTTP` (Methode, Pfad, Body, Statuscode), `ERR` (Ausnahmen, Timeouts),
`CLIENT` (von der Website über `/api/client-log`), `INFO` (Start, Modus, Version, Port).
`logs/` ist nicht im Repo.

## Mission / Agent (neu)

| Methode | Pfad | Body | Antwort |
| --- | --- | --- | --- |
| POST | `/api/mission` | `{"text": "Finde den Becher"}` | `{"ok": true, "mission_id": 3}` – `409`, wenn schon eine läuft |
| GET | `/api/mission` | – | `{"mission_id": 3, "state": "idle\|running\|done\|failed\|stopped", "summary": "...", "tool_calls": 7}` |
| GET | `/api/agent-log?after=<id>` | – | `{"entries": [{"id": 12, "mission_id": 3, "type": "thought\|tool_call\|tool_result\|done\|error", "text": "...", "data": {}}]}` |

Max. 30 Tool-Calls pro Mission, danach `failed` und automatisch Stopp.

## Vision (später)

| Methode | Pfad | Body | Antwort |
| --- | --- | --- | --- |
| GET | `/api/look` | – | `{"description": "...", "image": "data:image/jpeg;base64,..."}` |
