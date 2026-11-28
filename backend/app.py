from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path
from datetime import datetime
from collections import deque
from queue import Queue, Empty
import argparse, json, subprocess, threading, time, re
import os, socket, sys, urllib.error, urllib.request
try:
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None
    list_ports = None
from fake_sparki import FakeSparki
from voice import VoiceListener, remove_wake_word

ROOT = Path(__file__).resolve().parent.parent
SPARKI = Path(r"C:\Program Files (x86)\SparkiDuino")
AVR = SPARKI / "hardware" / "tools" / "avr"
HEX = ROOT / "build" / "Sparki_Linienfolger.ino.hex"
VOICE_MODEL = ROOT / "models" / "vosk-model-en-us-0.22-lgraph"
LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "latest.log"
BAUD = 9600
DEFAULT_PORT = "COM7"
lock = threading.RLock()
log_file_lock = threading.Lock()
lines, seq, running = [], 0, False
active_port = DEFAULT_PORT
speed = 100
autoclear = False
voice_active = False
voice_error = ""
voice_listener = None
voice_paused = False
voice_last_heard = ""
fake_mode = False
version = "unbekannt"
port_obj = None
commands = Queue()
urgent = Queue()
agent_lock = threading.RLock()
agent_entries, agent_seq = [], 0
mission_id_seq = 0
mission_state = {"mission_id": None, "state": "idle", "summary": "", "tool_calls": 0}
mission_stop_event = None
melody_lock = threading.RLock()
melody_stop_events = set()
melody_stop_in_progress = 0
gesture_lock = threading.RLock()
gesture_busy = False
gesture_stop_event = None
gesture_thread = None
MAX_MISSION_TOOL_CALLS = 30
OPENAI_API_URL = "https://api.openai.com/v1/responses"
def lade_env_datei():
    # .env im Repo-Root einlesen (KEY=WERT, Anfuehrungszeichen optional); gesetzte Umgebungsvariablen haben Vorrang.
    pfad = Path(__file__).resolve().parent.parent / ".env"
    if not pfad.exists(): return
    for zeile in pfad.read_text(encoding="utf-8-sig").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile: continue
        name, wert = zeile.split("=", 1)
        name, wert = name.strip(), wert.strip()
        if name.lower().startswith("export "): name = name[7:].strip()
        if len(wert) >= 2 and wert[0] == wert[-1] and wert[0] in "\"'": wert = wert[1:-1]
        if name and not os.environ.get(name): os.environ[name] = wert

lade_env_datei()

OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.6-terra").strip() or "gpt-5.6-terra"

class MissionStopped(Exception): pass

def redact_secrets(text):
    text = str(text)
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if api_key:
        text = text.replace(api_key, "[REDACTED]")
    return re.sub(r"\bsk-[A-Za-z0-9_-]{20,}\b", "[REDACTED]", text)

def redact_value(value):
    if isinstance(value, str): return redact_secrets(value)
    if isinstance(value, list): return [redact_value(item) for item in value]
    if isinstance(value, dict): return {redact_secrets(key): redact_value(item) for key, item in value.items()}
    return value

def write_log(kind, text):
    line_text = redact_secrets(text).replace("\r", " ").replace("\n", " ").replace("\0", " ").strip()
    timestamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    with log_file_lock:
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            with LOG_FILE.open("a", encoding="utf-8", newline="\n") as log_file:
                log_file.write(f"{timestamp} {kind} {line_text}\n")
        except OSError as exc:
            print(f"{timestamp} ERR Logdatei konnte nicht geschrieben werden: {exc}", file=sys.stderr, flush=True)

def start_log_session():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with log_file_lock:
        if LOG_FILE.exists():
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            rotated = LOG_DIR / f"session-{stamp}.log"
            suffix = 1
            while rotated.exists():
                rotated = LOG_DIR / f"session-{stamp}-{suffix:02}.log"
                suffix += 1
            LOG_FILE.replace(rotated)

def add_log(text, kind="INFO"):
    global seq
    text = redact_secrets(text)
    with lock:
        seq += 1; lines.append({"id": seq, "text": text}); del lines[:-500]
    write_log(kind, text)

def add_agent_log(mission_id, entry_type, text, data=None):
    global agent_seq
    safe_text = redact_secrets(text)
    safe_data = redact_value(data if data is not None else {})
    with agent_lock:
        agent_seq += 1
        entry = {"id": agent_seq, "mission_id": mission_id, "type": entry_type, "text": safe_text, "data": safe_data}
        agent_entries.append(entry)
    write_log("INFO", f"AGENT mission_id={mission_id} type={entry_type} text={safe_text}")
    return entry

def update_mission(mission_id, **changes):
    with agent_lock:
        if mission_state["mission_id"] != mission_id: return False
        mission_state.update(changes)
        return True

class SerialWorker:
    def __init__(self):
        self.rx_buffer = bytearray()
        self.rx_lines = deque()
        self.rx_port = None
        self.thread = threading.Thread(target=self.run, daemon=True); self.thread.start()

    def _next_line(self, p):
        if p is not self.rx_port:
            self.rx_buffer.clear()
            self.rx_lines.clear()
            self.rx_port = p
        if not self.rx_lines:
            if hasattr(p, "in_waiting") and hasattr(p, "read"):
                waiting = p.in_waiting
                raw = p.read(waiting) if waiting else b""
            else:
                raw = p.readline()
            if raw:
                self.rx_buffer.extend(raw)
            while b"\n" in self.rx_buffer:
                raw_line, _, rest = self.rx_buffer.partition(b"\n")
                self.rx_buffer = bytearray(rest)
                self.rx_lines.append(raw_line.decode("utf-8", errors="replace").rstrip("\r"))
        return self.rx_lines.popleft() if self.rx_lines else None

    def _handle_line(self, raw_text, command=None):
        write_log("RX", raw_text)
        text = raw_text.strip()
        if text.startswith("STATUS:") or text.startswith("L:"):
            if command in ("G", "S") and text.startswith("STATUS:"):
                return text
            add_log(text)
            return None
        if command and text.startswith("ERR "):
            return text
        if command and text.startswith("OK "):
            expected = command.split(maxsplit=1)[0]
            received = text[3:].split(maxsplit=1)[0]
            if received == expected:
                return text
        if text:
            add_log(text)
        return None

    def run(self):
        global port_obj
        while True:
            try: item = urgent.get_nowait()
            except Empty:
                with lock: p = port_obj
                if p and getattr(p, "is_open", True):
                    try:
                        raw_text = self._next_line(p)
                    except Exception as exc:
                        write_log("ERR", f"Serial Lesen: {exc}")
                        raw_text = None
                    if raw_text is not None:
                        self._handle_line(raw_text)
                        continue
                try: item = commands.get(timeout=.01)
                except Empty: continue
            command, event, result, cancel_event = item
            if command != "S" and cancel_event and cancel_event.is_set():
                result.append(MissionStopped("Mission gestoppt.")); event.set(); continue
            with lock: p = port_obj
            if not p or not getattr(p, "is_open", True):
                result.append(RuntimeError("Bitte zuerst mit dem Sparki verbinden.")); event.set(); continue
            try:
                write_log("TX", command)
                p.write((command + "\n").encode("ascii"))
                deadline = time.monotonic() + (15 if command.startswith("SCAN ") else 5)
                answer = None
                while time.monotonic() < deadline:
                    if command != "S":
                        try: stop_item = urgent.get_nowait()
                        except Empty: stop_item = None
                        if stop_item:
                            stop_command, stop_event, stop_result, _ = stop_item
                            write_log("TX", stop_command)
                            p.write((stop_command + "\n").encode("ascii"))
                            stop_result.append("STATUS:GESTOPPT"); stop_event.set()
                    raw_text = self._next_line(p)
                    if raw_text is None:
                        time.sleep(.01)
                        continue
                    answer = self._handle_line(raw_text, command)
                    if answer is not None: break
                if answer is None: raise TimeoutError("Timeout bei " + command)
                result.append(answer)
            except Exception as exc:
                write_log("ERR", f"Serial {command}: {exc}")
                result.append(exc)
            event.set()
    def send(self, command, stop=False, cancel_event=None):
        if command != "S" and cancel_event and cancel_event.is_set():
            raise MissionStopped("Mission gestoppt.")
        event, result = threading.Event(), []
        (urgent if stop else commands).put((command, event, result, cancel_event))
        if not event.wait(20): raise TimeoutError("Timeout bei " + command)
        if result and isinstance(result[0], Exception): raise result[0]
        answer = result[0] if result else ""
        if answer.startswith("ERR "): raise RobotError(answer[4:])
        return answer

class RobotError(Exception): pass
class MissionConflict(Exception): pass
worker = SerialWorker()

def set_running(value):
    global running
    with lock:
        running = bool(value)

def set_line_following(on, cancel_event=None):
    if type(on) is not bool: raise ValueError("on muss true oder false sein.")
    if on:
        worker.send("G", cancel_event=cancel_event)
        set_running(True)
    else:
        worker.send("S", stop=True)
        set_running(False)

def set_robot_speed(percent, cancel_event=None):
    global speed
    if type(percent) is not int or not 30 <= percent <= 100:
        raise ValueError("percent muss eine ganze Zahl zwischen 30 und 100 sein.")
    worker.send(f"SPEED {percent}", cancel_event=cancel_event)
    with lock:
        speed = percent

def set_head_angle(deg, cancel_event=None):
    if type(deg) is not int or not -80 <= deg <= 80:
        raise ValueError("deg muss eine ganze Zahl zwischen -80 und 80 sein.")
    worker.send(f"HEAD {deg}", cancel_event=cancel_event)

def set_autoclear(on, cancel_event=None):
    global autoclear
    if type(on) is not bool: raise ValueError("on muss true oder false sein.")
    worker.send("AUTOCLEAR " + ("ON" if on else "OFF"), cancel_event=cancel_event)
    with lock:
        autoclear = on

def _wait_for_gesture(cancel_event, seconds):
    if cancel_event.wait(seconds):
        raise MissionStopped("Geste durch Stopp abgebrochen.")

def _perform_gesture(kind, cancel_event):
    with lock:
        resume_line_following = running
    if cancel_event.is_set(): raise MissionStopped("Geste durch Stopp abgebrochen.")
    worker.send("S", stop=True)
    set_running(False)
    if kind == "spin":
        worker.send("TURN 180", cancel_event=cancel_event)
        worker.send("TURN 180", cancel_event=cancel_event)
    elif kind == "hello":
        _wait_for_gesture(cancel_event, 2.0)
        for deg in (-30, 30, -30, 30):
            worker.send(f"HEAD {deg}", cancel_event=cancel_event)
            _wait_for_gesture(cancel_event, 0.35)
        worker.send("HEAD 0", cancel_event=cancel_event)
    else:
        raise ValueError("Unbekannte Geste.")
    if resume_line_following and not cancel_event.is_set():
        worker.send("G", cancel_event=cancel_event)
        set_running(True)

def _release_gesture(cancel_event):
    global gesture_busy, gesture_stop_event, gesture_thread
    with gesture_lock:
        if gesture_stop_event is cancel_event:
            gesture_busy = False
            gesture_stop_event = None
            gesture_thread = None

def _gesture_worker(kind, cancel_event):
    try:
        _perform_gesture(kind, cancel_event)
    except MissionStopped:
        pass
    except Exception as exc:
        add_log(f"Geste {kind} fehlgeschlagen: {exc}", "ERR")
    finally:
        _release_gesture(cancel_event)

def start_gesture(kind):
    global gesture_busy, gesture_stop_event, gesture_thread
    with lock:
        connected = bool(port_obj and getattr(port_obj, "is_open", True))
    if not connected: raise RuntimeError("Bitte zuerst mit dem Sparki verbinden.")
    with gesture_lock:
        if gesture_busy: raise MissionConflict("Eine Geste läuft bereits.")
        cancel_event = threading.Event()
        gesture_busy = True
        gesture_stop_event = cancel_event
        gesture_thread = threading.Thread(
            target=_gesture_worker, args=(kind, cancel_event), daemon=True
        )
        gesture_thread.start()

def run_agent_gesture(kind, mission_cancel_event):
    global gesture_busy, gesture_stop_event
    with gesture_lock:
        if gesture_busy: raise MissionConflict("Eine Geste läuft bereits.")
        gesture_busy = True
        gesture_stop_event = mission_cancel_event
    try:
        _perform_gesture(kind, mission_cancel_event)
    finally:
        _release_gesture(mission_cancel_event)

def run_http_gesture(kind):
    global gesture_busy, gesture_stop_event
    with lock:
        connected = bool(port_obj and getattr(port_obj, "is_open", True))
    if not connected: raise RuntimeError("Bitte zuerst mit dem Sparki verbinden.")
    with gesture_lock:
        if gesture_busy: raise MissionConflict("Eine Geste läuft bereits.")
        cancel_event = threading.Event()
        gesture_busy = True
        gesture_stop_event = cancel_event
    try:
        _perform_gesture(kind, cancel_event)
    except RobotError as exc:
        reason = str(exc)
        add_log(f"Geste {kind} fehlgeschlagen: {reason}", "ERR")
        if not cancel_event.is_set():
            try:
                worker.send("BEEP 300 300")
                printable_reason = "".join(char for char in reason if 32 <= ord(char) <= 126)
                worker.send("LCD TEXT " + ("Abgebrochen: " + (printable_reason or "ROBOT")[:17]))
            except Exception as feedback_error:
                add_log(f"Gesten-Fehlerrückmeldung fehlgeschlagen: {feedback_error}", "ERR")
        raise
    except MissionStopped as exc:
        raise RobotError("STOPPED") from exc
    finally:
        _release_gesture(cancel_event)

def cancel_gesture():
    with gesture_lock:
        if gesture_stop_event:
            gesture_stop_event.set()

def _voice_state_changed(active):
    global voice_active
    with lock:
        voice_active = bool(active)

def _voice_failed(message):
    global voice_active, voice_error
    with lock:
        voice_active = False
        voice_error = str(message)
    add_log(voice_error, "ERR")

def _voice_recognized(text):
    add_log("VOICE " + text, "INFO")

def _voice_info(text):
    add_log(text, "INFO")

def _voice_wake():
    def feedback():
        try:
            worker.send("BEEP 880 120")
            worker.send("LCD FACE SURPRISED")
        except Exception as exc:
            add_log(f"Weckwort-Rückmeldung fehlgeschlagen: {exc}", "ERR")
    threading.Thread(target=feedback, daemon=True).start()

def _voice_transcription_failed(message):
    global voice_error
    with lock:
        voice_error = str(message)
    add_log("Transkription fehlgeschlagen: " + str(message), "ERR")

def _voice_heard(text, cancel_event=None):
    global voice_last_heard, voice_error
    if cancel_event and cancel_event.is_set():
        return
    text = remove_wake_word(text).strip()
    with lock:
        voice_last_heard = text
        paused = voice_paused
        if not paused:
            voice_error = ""
    add_log("HEARD" + (" " + text if text else ""), "INFO")
    if paused or not text or (cancel_event and cancel_event.is_set()):
        return
    try:
        _start_voice_mission(text, cancel_event)
    except Exception as exc:
        add_log(f"Sprachmission konnte nicht gestartet werden: {exc}", "ERR")

def set_voice_paused(paused):
    global voice_paused
    with lock:
        voice_paused = paused
        listener = voice_listener
    if listener:
        listener.set_paused(paused)

def _handle_voice_command(command, text):
    with agent_lock:
        mission_was_running = mission_state["state"] == "running"
    feedback = {
        "stop": "STOP", "continue": "CONTINUE", "spin": "SPIN",
        "hello": "HELLO", "slower": "SLOWER", "faster": "FASTER",
    }.get(command, "")
    try:
        if command == "stop":
            stop_robot()
        elif command == "continue":
            set_line_following(True)
        elif command == "spin":
            start_gesture("spin")
        elif command == "hello":
            start_gesture("hello")
        elif command == "slower":
            set_robot_speed(30)
        elif command == "faster":
            set_robot_speed(100)
    except Exception as exc:
        add_log(f"Sprachbefehl {command} fehlgeschlagen: {exc}", "ERR")
    if feedback and not mission_was_running:
        try:
            worker.send("BEEP 1800 40")
            worker.send("LCD TEXT " + feedback)
        except Exception as exc:
            add_log(f"Sprachrückmeldung fehlgeschlagen: {exc}", "ERR")

def start_voice():
    global voice_listener, voice_error
    with lock:
        if not port_obj or not getattr(port_obj, "is_open", True):
            raise RuntimeError("Bitte zuerst mit dem Sparki verbinden.")
        voice_error = ""
        if voice_listener is None:
            voice_listener = VoiceListener(
                VOICE_MODEL, _handle_voice_command, _voice_failed,
                _voice_state_changed, _voice_recognized, _voice_info,
                _voice_heard, _voice_transcription_failed, _voice_wake,
            )
        listener = voice_listener
        paused = voice_paused
    listener.set_paused(paused)
    listener.start()

def stop_voice():
    global voice_active, voice_paused
    with lock:
        listener = voice_listener
        voice_active = False
        voice_paused = False
    if listener:
        listener.set_paused(False)
        listener.stop()

def stop_robot():
    global running, mission_stop_event
    with lock:
        listener = voice_listener
    if listener:
        listener.cancel_transcription()
    cancel_gesture()
    begin_melody_stop()
    try:
        stopped_mission = None
        with agent_lock:
            if mission_state["state"] == "running" and mission_stop_event:
                mission_stop_event.set()
                stopped_mission = mission_state["mission_id"]
                mission_state.update(state="stopped", summary="Mission gestoppt.")
        if stopped_mission is not None:
            add_agent_log(stopped_mission, "thought", "Mission über /api/stop gestoppt.")
        worker.send("S", stop=True)
        set_running(False)
    finally:
        end_melody_stop()

class SparkiHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False
    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

def port_owners(port):
    if os.name != "nt":
        return []
    result = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=5)
    pids = set()
    for row in result.stdout.splitlines():
        columns = row.split()
        if len(columns) >= 5 and columns[0].upper() == "TCP" and columns[1].rsplit(":", 1)[-1] == str(port) and columns[2].endswith(":0"):
            if columns[4].isdigit(): pids.add(int(columns[4]))
    owners = []
    for pid in pids:
        script = f"$p=Get-CimInstance Win32_Process -Filter 'ProcessId={pid}' -ErrorAction SilentlyContinue; if($p){{[PSCustomObject]@{{Pid=$p.ProcessId;Name=$p.Name;CommandLine=$p.CommandLine}}|ConvertTo-Json -Compress}}"
        try:
            info = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=5)
            data = json.loads(info.stdout) if info.stdout.strip() else {"Pid": pid, "Name": "unbekannt", "CommandLine": ""}
            owners.append(data)
        except Exception:
            owners.append({"Pid": pid, "Name": "unbekannt", "CommandLine": ""})
    return owners

def stop_old_instances(port):
    # Windows permits reuse in ways that can route traffic to a stale server.
    if os.name == "nt":
        owners = port_owners(port)
        for owner in owners:
            name = str(owner.get("Name", ""))
            command = str(owner.get("CommandLine", ""))
            pid = int(owner.get("Pid", 0))
            if name.lower() in ("python.exe", "pythonw.exe") and "app.py" in command.lower():
                print(f"Alte Sparki-Steuerung (PID {pid}) wird beendet", flush=True)
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=5)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    if not port_owners(port):
                        return
                    time.sleep(.2)
                raise RuntimeError("Alte Sparki-Steuerung beendet, Port oder COM-Port ist nach 5 s noch belegt.")
            raise RuntimeError(f"Port {port} ist durch {name or 'unbekanntes Programm'} (PID {pid}) belegt.")
    else:
        with socket.socket() as probe:
            try: probe.bind(("127.0.0.1", port))
            except OSError: raise RuntimeError(f"Port {port} ist bereits belegt.")

def connect_port(name=None):
    global port_obj, fake_mode, active_port, running, speed, autoclear
    stop_voice()
    cancel_gesture()
    selected_port = name or DEFAULT_PORT
    with lock:
        if port_obj and getattr(port_obj, "is_open", False): port_obj.close()
        if fake_mode:
            port_obj = FakeSparki(); label = "Fake-Sparki"
        else:
            if serial is None: raise RuntimeError("PySerial fehlt. Bitte backend/requirements.txt installieren.")
            port_obj = serial.Serial(selected_port, BAUD, timeout=.2, write_timeout=1); label = selected_port
        active_port = selected_port
        running = False
        speed = 100
        autoclear = False
    add_log("Verbunden mit " + label)

def upload():
    global port_obj
    if fake_mode: raise ValueError("Upload ist im Fake-Modus nicht verfügbar.")
    with lock:
        if not port_obj or not getattr(port_obj, "is_open", False):
            raise RuntimeError("Bitte zuerst mit dem Sparki verbinden.")
        upload_port = active_port
        port_obj.close()
        port_obj = None
    if serial is None or list_ports is None:
        raise RuntimeError("PySerial fehlt. Bitte backend/requirements.txt installieren.")
    result = subprocess.run(["cmd.exe", "/c", str(ROOT / "kompilieren.cmd")], cwd=ROOT, text=True, capture_output=True, timeout=120)
    if result.returncode: raise RuntimeError("Kompilierung fehlgeschlagen:\n" + (result.stdout + result.stderr)[-3500:])
    if not HEX.exists(): raise RuntimeError("Kompilierung lieferte keine HEX-Datei.")
    touch = serial.Serial(upload_port, 1200, timeout=.1); touch.dtr = True; time.sleep(.1); touch.dtr = False; touch.close()
    deadline, boot_port = time.time() + 7, None
    while time.time() < deadline:
        boot_port = next((p.device for p in list_ports.comports() if p.vid == 0x27C2 and p.pid == 0x0003), None)
        if boot_port: break
        time.sleep(.15)
    if not boot_port: raise RuntimeError("Sparki-Bootloader-Port nicht gefunden.")
    result = subprocess.run([str(AVR / "bin" / "avrdude.exe"), f"-C{AVR / 'etc' / 'avrdude.conf'}", "-q", "-q", "-patmega32u4", "-cavr109", f"-P{boot_port}", "-b57600", "-D", f"-Uflash:w:{HEX}:i"], cwd=ROOT, text=True, capture_output=True, timeout=45)
    if result.returncode: raise RuntimeError("Upload fehlgeschlagen:\n" + (result.stdout + result.stderr)[-2500:])
    add_log("Upload erfolgreich auf " + boot_port)
    deadline = time.time() + 10
    while time.time() < deadline and not any(p.device == upload_port for p in list_ports.comports()): time.sleep(.2)
    time.sleep(1.5)

def parse_scan(answer):
    pairs = re.findall(r"(-?\d+):(-?\d+)", answer)
    readings = [{"angle": int(a), "cm": int(d)} for a,d in pairs]
    visible = [r for r in readings if r["cm"] >= 0]
    closest = min(visible, key=lambda r:r["cm"]) if visible else None
    return {"readings": readings, "closest": closest}

LCD_FACES = ("happy", "sad", "surprised", "neutral", "thinking")
LCD_TRANSLATION = str.maketrans({
    "ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss",
})

def validate_beep(hz, ms):
    if type(hz) is not int or not 100 <= hz <= 5000:
        raise ValueError("hz muss eine ganze Zahl zwischen 100 und 5000 sein.")
    if type(ms) is not int or not 10 <= ms <= 2000:
        raise ValueError("ms muss eine ganze Zahl zwischen 10 und 2000 sein.")

def validate_melody(payload):
    if not isinstance(payload, dict):
        raise ValueError("JSON-Objekt erwartet.")
    notes = payload.get("notes")
    if not isinstance(notes, list) or not 1 <= len(notes) <= 120:
        raise ValueError("notes muss eine Liste mit 1 bis 120 Noten sein.")
    gap_ms = payload.get("gap_ms", 40)
    if type(gap_ms) is not int or not 0 <= gap_ms <= 500:
        raise ValueError("gap_ms muss eine ganze Zahl zwischen 0 und 500 sein.")
    duration_ms = 0
    for index, note in enumerate(notes, 1):
        if not isinstance(note, dict):
            raise ValueError(f"Note {index} muss ein JSON-Objekt sein.")
        hz, ms = note.get("hz"), note.get("ms")
        if type(hz) is not int or not (hz == 0 or 100 <= hz <= 5000):
            raise ValueError(f"hz der Note {index} muss 0 oder zwischen 100 und 5000 sein.")
        if type(ms) is not int or not 10 <= ms <= 2000:
            raise ValueError(f"ms der Note {index} muss zwischen 10 und 2000 sein.")
        duration_ms += ms + gap_ms
        if duration_ms > 60000:
            raise ValueError("Die Gesamtdauer der Melodie darf 60000 ms nicht überschreiten.")
    return notes, gap_ms, duration_ms

def begin_melody_stop():
    global melody_stop_in_progress
    with melody_lock:
        melody_stop_in_progress += 1
        for cancel_event in tuple(melody_stop_events):
            cancel_event.set()

def end_melody_stop():
    global melody_stop_in_progress
    with melody_lock:
        melody_stop_in_progress = max(0, melody_stop_in_progress - 1)

def play_melody(notes, gap_ms, cancel_event):
    for note in notes:
        if cancel_event.is_set():
            raise MissionStopped("Mission gestoppt.")
        hz, ms = note["hz"], note["ms"]
        if hz:
            worker.send(f"BEEP {hz} {ms}", cancel_event=cancel_event)
        deadline = time.monotonic() + (ms + gap_ms) / 1000
        while True:
            if cancel_event.is_set():
                raise MissionStopped("Mission gestoppt.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            cancel_event.wait(min(0.05, remaining))

def prepare_lcd_text(text):
    if not isinstance(text, str):
        raise ValueError("text muss eine Zeichenkette sein.")
    text = text.translate(LCD_TRANSLATION)
    if not 1 <= len(text) <= 30:
        raise ValueError("text muss nach Umlautersetzung 1 bis 30 Zeichen enthalten.")
    if any(not 32 <= ord(char) <= 126 for char in text):
        raise ValueError("text darf nach Umlautersetzung nur druckbares ASCII enthalten.")
    return text

def prepare_say_text(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("say text muss eine nicht leere Zeichenkette sein.")
    text = text.translate(LCD_TRANSLATION)
    text = "".join(char if 32 <= ord(char) <= 126 else " " for char in text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:30] or "..."

def _agent_tool(name, description, properties=None, required=None):
    return {"type": "function", "name": name, "description": description,
            "parameters": {"type": "object", "properties": properties or {},
                           "required": required or [], "additionalProperties": False}, "strict": True}

AGENT_TOOLS = [
    _agent_tool("get_distance", "Measure the distance straight ahead in centimeters."),
    _agent_tool("scan", "Sweep the ultrasonic sensor across angles from -80 to 80 degrees.", {
        "from": {"type": "integer", "minimum": -80, "maximum": 80},
        "to": {"type": "integer", "minimum": -80, "maximum": 80},
        "step": {"type": "integer", "minimum": 5, "maximum": 40}}, ["from", "to", "step"]),
    _agent_tool("get_light", "Read the three light sensors."),
    _agent_tool("get_edges", "Read the five floor sensors from left to right."),
    _agent_tool("move", "Move straight by centimeters. The allowed range is -30 to 30.", {
        "cm": {"type": "number", "minimum": -30, "maximum": 30}}, ["cm"]),
    _agent_tool("turn", "Turn in place by degrees. Positive is right, negative is left; range -180 to 180.", {
        "deg": {"type": "number", "minimum": -180, "maximum": 180}}, ["deg"]),
    _agent_tool("gripper", "Open or close the gripper.", {
        "action": {"type": "string", "enum": ["open", "close"]}}, ["action"]),
    _agent_tool("follow_line", "Start or stop line following.", {
        "on": {"type": "boolean"}}, ["on"]),
    _agent_tool("set_speed", "Set line-following speed as a percentage from 30 to 100.", {
        "percent": {"type": "integer", "minimum": 30, "maximum": 100}}, ["percent"]),
    _agent_tool("head", "Aim the sensor head from -80 to 80 degrees; positive is right.", {
        "deg": {"type": "integer", "minimum": -80, "maximum": 80}}, ["deg"]),
    _agent_tool("autoclear", "Enable or disable automatic obstacle clearing while line following.", {
        "on": {"type": "boolean"}}, ["on"]),
    _agent_tool("spin", "Perform a full 360-degree spin, then resume line following if it was active."),
    _agent_tool("hello", "Pause and wave the sensor head, then resume line following if it was active."),
    _agent_tool("say", "Say a short, unformatted message to the user in the user's language.", {
        "text": {"type": "string", "minLength": 1, "maxLength": 2000}}, ["text"]),
    _agent_tool("beep", "Play a tone: hz is frequency in hertz (100 to 5000); ms is duration in milliseconds (10 to 2000).", {
        "hz": {"type": "integer", "minimum": 100, "maximum": 5000},
        "ms": {"type": "integer", "minimum": 10, "maximum": 2000}}, ["hz", "ms"]),
    _agent_tool("play_melody", "Play a complete list of notes in sequence; each note has hz and ms, use hz 0 for a pause. Use this for every sequence with more than two notes.", {
        "notes": {"type": "array", "minItems": 1, "maxItems": 120, "items": {
            "type": "object", "properties": {
                "hz": {"anyOf": [
                    {"type": "integer", "const": 0},
                    {"type": "integer", "minimum": 100, "maximum": 5000}]},
                "ms": {"type": "integer", "minimum": 10, "maximum": 2000}},
            "required": ["hz", "ms"], "additionalProperties": False}},
        "gap_ms": {"type": "integer", "minimum": 0, "maximum": 500}}, ["notes", "gap_ms"]),
    _agent_tool("show_text", "Show 1 to 30 printable ASCII characters on the LCD after German umlauts are transliterated.", {
        "text": {"type": "string", "minLength": 1, "maxLength": 30}}, ["text"]),
    _agent_tool("show_face", "Show a face on the LCD.", {
        "face": {"type": "string", "enum": list(LCD_FACES)}}, ["face"]),
    _agent_tool("clear_display", "Clear the LCD display."),
]

AGENT_INSTRUCTIONS = (
    "You control an ArcBotics Sparki using only its sensors and the listed tools; it has no camera. "
    "Inspect sensors before moving, use small cautious movements, and stop if readings are unclear. "
    "Before using move or turn, disable line following with follow_line(on=false); re-enable it with follow_line(on=true) when appropriate. "
    "MOVE is limited to 30 cm per call and TURN to 180 degrees. Explain useful progress briefly, "
    "and update the LCD as your activity changes. While searching or scanning, call show_text('Suche...') "
    "or show_face('thinking'). When the goal is confirmed, call show_face('happy') and beep(880, 200) briefly; "
    "if the mission fails, call show_face('sad'). "
    "Plane Melodien vollständig im Voraus und spiele sie mit einem einzigen play_melody-Aufruf. "
    "Benutze beep nur für einzelne Signaltöne. Notentabelle (Hz): C4=262, D4=294, E4=330, F4=349, "
    "G4=392, A4=440, H4=494, C5=523. Viertel ≈ 350 ms, Halbe ≈ 700 ms. "
    "Du sprichst mit Menschen. Bestätige Aufgaben kurz mit say, sag bei wichtigen Schritten kurz, "
    "was du tust, und gib am Ende das Ergebnis mit say in 1-2 Sätzen in der Sprache des Nutzers bekannt. "
    "Keine Markdown-Formatierung in say."
)

def request_agent(input_value, previous_response_id=None):
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key: raise RuntimeError("OPENAI_API_KEY fehlt.")
    model = os.environ.get("OPENAI_MODEL", OPENAI_MODEL).strip() or OPENAI_MODEL
    payload = {"model": model, "instructions": AGENT_INSTRUCTIONS,
               "tools": AGENT_TOOLS, "parallel_tool_calls": False, "max_output_tokens": 800}
    if previous_response_id:
        payload["previous_response_id"] = previous_response_id
        payload["input"] = input_value
    else:
        payload["input"] = input_value
    request = urllib.request.Request(OPENAI_API_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"OpenAI API Fehler (HTTP {exc.code}).") from None
    except urllib.error.URLError:
        raise RuntimeError("OpenAI API ist nicht erreichbar.") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("OpenAI API lieferte keine gültige JSON-Antwort.") from None
    if not isinstance(result, dict): raise RuntimeError("OpenAI API lieferte eine ungültige Antwort.")
    if result.get("status") in ("failed", "incomplete"):
        raise RuntimeError("OpenAI API konnte die Mission nicht vollständig beantworten.")
    return result

def execute_agent_tool(name, arguments, cancel_event, mission_id=None):
    if cancel_event.is_set(): raise MissionStopped("Mission gestoppt.")
    if not isinstance(arguments, dict): raise ValueError("Tool-Argumente müssen ein JSON-Objekt sein.")
    if name == "get_distance": return {"cm": int(worker.send("PING", cancel_event=cancel_event).split()[-1])}
    if name == "scan":
        a, b, step = arguments.get("from"), arguments.get("to"), arguments.get("step")
        if any(type(value) is not int for value in (a, b, step)) or not (-80 <= a <= 80 and -80 <= b <= 80 and 5 <= step <= 40):
            raise ValueError("Ungültiger Scan-Bereich oder Schritt.")
        return parse_scan(worker.send(f"SCAN {a} {b} {step}", cancel_event=cancel_event))
    if name == "get_light":
        values = list(map(int, worker.send("LIGHT", cancel_event=cancel_event).split()[2:]))
        return dict(zip(("left", "center", "right"), values))
    if name == "get_edges":
        values = list(map(int, worker.send("EDGE", cancel_event=cancel_event).split()[2:]))
        return dict(zip(("edge_left", "line_left", "line_center", "line_right", "edge_right"), values))
    if name in ("move", "turn"):
        key, limit, command = ("cm", 30, "MOVE") if name == "move" else ("deg", 180, "TURN")
        value = arguments.get(key)
        if type(value) not in (int, float) or not -limit <= value <= limit:
            raise ValueError(f"{key} außerhalb des Limits.")
        worker.send(f"{command} {value}", cancel_event=cancel_event)
        return {"ok": True, key: value}
    if name == "gripper":
        action = arguments.get("action")
        if action not in ("open", "close"): raise ValueError("action muss open oder close sein.")
        worker.send("GRIP " + action.upper(), cancel_event=cancel_event)
        return {"ok": True, "action": action}
    if name == "follow_line":
        on = arguments.get("on")
        set_line_following(on, cancel_event=cancel_event)
        return {"ok": True, "on": on}
    if name == "set_speed":
        percent = arguments.get("percent")
        set_robot_speed(percent, cancel_event=cancel_event)
        return {"ok": True, "percent": percent}
    if name == "head":
        deg = arguments.get("deg")
        set_head_angle(deg, cancel_event=cancel_event)
        return {"ok": True, "deg": deg}
    if name == "autoclear":
        on = arguments.get("on")
        set_autoclear(on, cancel_event=cancel_event)
        return {"ok": True, "on": on}
    if name in ("spin", "hello"):
        run_agent_gesture(name, cancel_event)
        return {"ok": True}
    if name == "say":
        text = arguments.get("text")
        display_text = prepare_say_text(text)
        add_agent_log(mission_id, "say", text)
        worker.send("LCD TEXT " + display_text, cancel_event=cancel_event)
        worker.send("LCD FACE HAPPY", cancel_event=cancel_event)
        return {"ok": True, "displayed": display_text}
    if name == "beep":
        hz, ms = arguments.get("hz"), arguments.get("ms")
        validate_beep(hz, ms)
        worker.send(f"BEEP {hz} {ms}", cancel_event=cancel_event)
        return {"ok": True, "hz": hz, "ms": ms}
    if name == "play_melody":
        notes, gap_ms, duration_ms = validate_melody({
            "notes": arguments.get("notes"), "gap_ms": arguments.get("gap_ms", 40)})
        play_melody(notes, gap_ms, cancel_event)
        return {"ok": True, "played": len(notes), "duration_ms": duration_ms}
    if name == "show_text":
        text = prepare_lcd_text(arguments.get("text"))
        worker.send("LCD TEXT " + text, cancel_event=cancel_event)
        return {"ok": True}
    if name == "show_face":
        face = arguments.get("face")
        if not isinstance(face, str) or face not in LCD_FACES:
            raise ValueError("face muss happy, sad, surprised, neutral oder thinking sein.")
        worker.send("LCD FACE " + face.upper(), cancel_event=cancel_event)
        return {"ok": True}
    if name == "clear_display":
        worker.send("LCD CLEAR", cancel_event=cancel_event)
        return {"ok": True}
    raise ValueError("Unbekanntes Agent-Tool.")

def stop_mission_robot():
    try:
        worker.send("S", stop=True)
        return None
    except Exception as exc:
        write_log("ERR", f"Mission-Stopp fehlgeschlagen: {exc}")
        return exc

def run_mission(mission_id, text, cancel_event):
    try:
        add_agent_log(mission_id, "thought", "Mission gestartet.", {"text": text})
        next_input, previous_response_id = text, None
        for _ in range(64):
            if cancel_event.is_set(): return
            response = request_agent(next_input, previous_response_id)
            if cancel_event.is_set(): return
            response_id = response.get("id")
            output = response.get("output", [])
            messages, calls = [], []
            if not isinstance(output, list): raise RuntimeError("OpenAI API lieferte ungültige Ausgabedaten.")
            for item in output:
                if not isinstance(item, dict): continue
                if item.get("type") == "function_call": calls.append(item)
                elif item.get("type") == "message":
                    for content in item.get("content", []):
                        if isinstance(content, dict) and content.get("type") == "output_text" and content.get("text"):
                            messages.append(content["text"])
            for message in messages:
                add_agent_log(mission_id, "thought", message)
            if not calls:
                summary = "\n".join(messages).strip() or "Mission abgeschlossen."
                if cancel_event.is_set(): return
                update_mission(mission_id, state="done", summary=redact_secrets(summary))
                add_agent_log(mission_id, "done", summary)
                return
            if not isinstance(response_id, str) or not response_id:
                raise RuntimeError("OpenAI API-Antwort hat keine Response-ID für Tool-Ergebnisse.")
            tool_outputs = []
            for call in calls:
                if cancel_event.is_set(): return
                name = call.get("name", "")
                call_id = call.get("call_id", "")
                raw_arguments = call.get("arguments", "{}")
                try:
                    arguments = json.loads(raw_arguments) if isinstance(raw_arguments, str) else raw_arguments
                except (ValueError, TypeError):
                    arguments = None
                with agent_lock:
                    if mission_state["mission_id"] != mission_id: return
                    mission_state["tool_calls"] += 1
                    tool_count = mission_state["tool_calls"]
                add_agent_log(mission_id, "tool_call", name, {"arguments": arguments if arguments is not None else raw_arguments})
                try:
                    result = execute_agent_tool(name, arguments, cancel_event, mission_id)
                except MissionStopped:
                    return
                except Exception as exc:
                    result = {"error": redact_secrets(exc)}
                result = redact_value(result)
                add_agent_log(mission_id, "tool_result", json.dumps(result, ensure_ascii=False), result)
                if cancel_event.is_set(): return
                if tool_count >= MAX_MISSION_TOOL_CALLS:
                    cancel_event.set()
                    stop_mission_robot()
                    summary = f"Maximal {MAX_MISSION_TOOL_CALLS} Tool-Calls erreicht; Roboter gestoppt."
                    update_mission(mission_id, state="failed", summary=summary)
                    add_agent_log(mission_id, "error", summary)
                    return
                if cancel_event.is_set(): return
                tool_outputs.append({"type": "function_call_output", "call_id": call_id,
                                     "output": json.dumps(result, ensure_ascii=False)})
            previous_response_id, next_input = response_id, tool_outputs
        raise RuntimeError("Agent überschritt die maximale Zahl von Antwortschritten.")
    except Exception as exc:
        if cancel_event.is_set(): return
        summary = redact_secrets(str(exc))
        cancel_event.set()
        stop_mission_robot()
        update_mission(mission_id, state="failed", summary=summary)
        add_agent_log(mission_id, "error", summary)

def _start_voice_mission(text, cancel_event=None):
    global mission_id_seq, mission_stop_event, running
    if not isinstance(text, str) or not text.strip() or (cancel_event and cancel_event.is_set()):
        return
    with agent_lock:
        if cancel_event and cancel_event.is_set():
            return
        if mission_state["state"] == "running":
            stop_robot()
        else:
            worker.send("S", stop=True)
            set_running(False)
        mission_id_seq += 1
        mission_id = mission_id_seq
        mission_stop_event = threading.Event()
        cancel_event = mission_stop_event
        mission_state.update(mission_id=mission_id, state="running", summary="", tool_calls=0)
    thread = threading.Thread(
        target=run_mission, args=(mission_id, text.strip(), cancel_event), daemon=True
    )
    thread.start()

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def respond(self, data, status=200, content_type="application/json; charset=utf-8"):
        request_body = getattr(self, "request_body", "-") or "-"
        write_log("HTTP", f"{self.command} {self.path} body={request_body} status={status}")
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type", content_type); self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def fail(self, exc):
        write_log("ERR", f"{self.command} {self.path}: {exc}")
        if isinstance(exc, (RobotError, MissionConflict)): self.respond({"error": str(exc)}, 409)
        elif isinstance(exc, ValueError): self.respond({"error": str(exc)}, 400)
        elif isinstance(exc, RuntimeError) and "zuerst" in str(exc): self.respond({"error": str(exc)}, 503)
        else: self.respond({"error": str(exc)}, 500)
    def do_GET(self):
        global running
        path = urlparse(self.path)
        try:
            if path.path == "/": self.respond((ROOT / "web" / "index.html").read_bytes(), content_type="text/html; charset=utf-8")
            elif path.path == "/api/status":
                with lock:
                    connected = bool(port_obj and getattr(port_obj, "is_open", True))
                    state = {"connected": connected, "running": running, "fake": fake_mode,
                             "version": version, "speed": speed, "autoclear": autoclear,
                             "voiceActive": voice_active, "voiceError": voice_error,
                             "listening": voice_active and not voice_paused,
                             "lastHeard": voice_last_heard,
                             "port": active_port}
                self.respond(state)
            elif path.path == "/api/ports":
                ports = []
                if list_ports is not None:
                    ports = [{"device": port.device, "description": port.description}
                             for port in list_ports.comports()]
                self.respond({"ports": ports})
            elif path.path == "/api/logs":
                after = int(parse_qs(path.query).get("after", ["0"])[0])
                with lock: found = [x for x in lines if x["id"] > after]
                self.respond({"lines": found})
            elif path.path == "/api/mission":
                with agent_lock: current = dict(mission_state)
                self.respond(current)
            elif path.path == "/api/agent-log":
                after = int(parse_qs(path.query).get("after", ["0"])[0])
                with agent_lock: found = [entry.copy() for entry in agent_entries if entry["id"] > after]
                self.respond({"entries": found})
            elif path.path == "/api/distance": self.respond({"cm": int(worker.send("PING").split()[-1])})
            elif path.path == "/api/light":
                v = list(map(int, worker.send("LIGHT").split()[2:])); self.respond(dict(zip(("left","center","right"), v)))
            elif path.path == "/api/edges":
                v = list(map(int, worker.send("EDGE").split()[2:])); self.respond(dict(zip(("edge_left","line_left","line_center","line_right","edge_right"), v)))
            else: self.respond({"error":"Nicht gefunden"}, 404)
        except Exception as exc: self.fail(exc)
    def do_POST(self):
        global running, mission_id_seq, mission_stop_event
        try:
            n = int(self.headers.get("Content-Length", "0")); raw_body = self.rfile.read(n)
            self.request_body = raw_body.decode("utf-8", errors="replace") if raw_body else "-"
            payload = json.loads(raw_body or b"{}")
            if not isinstance(payload, dict): raise ValueError("JSON-Objekt erwartet.")
            path = urlparse(self.path).path
            if path == "/api/connect":
                port = payload.get("port", DEFAULT_PORT)
                if not isinstance(port, str) or not port.strip(): raise ValueError("port muss ein nicht leerer Text sein.")
                connect_port(port.strip()); data = {"ok":True}
            elif path == "/api/start": set_line_following(True); data = {"ok":True}
            elif path == "/api/stop":
                stop_robot(); data = {"ok":True}
            elif path == "/api/upload": upload(); running = False; data = {"ok":True}
            elif path == "/api/voice/start": start_voice(); data = {"ok":True}
            elif path == "/api/voice/stop": stop_voice(); data = {"ok":True}
            elif path == "/api/voice/pause":
                paused = payload.get("paused")
                if type(paused) is not bool: raise ValueError("paused muss true oder false sein.")
                set_voice_paused(paused)
                data = {"ok":True,"paused":paused}
            elif path == "/api/head":
                deg = payload.get("deg")
                set_head_angle(deg)
                data = {"ok":True,"deg":deg}
            elif path == "/api/speed":
                percent = payload.get("percent")
                set_robot_speed(percent)
                data = {"ok":True,"percent":percent}
            elif path == "/api/autoclear":
                on = payload.get("on")
                set_autoclear(on)
                data = {"ok":True,"on":on}
            elif path == "/api/spin":
                run_http_gesture("spin"); data = {"ok":True}
            elif path == "/api/hello":
                run_http_gesture("hello"); data = {"ok":True}
            elif path == "/api/mission":
                if not isinstance(payload, dict): raise ValueError("JSON-Objekt erwartet.")
                text = payload.get("text")
                if not isinstance(text, str) or not text.strip(): raise ValueError("text muss ein nicht leerer Text sein.")
                with agent_lock: mission_busy = mission_state["state"] == "running"
                if mission_busy: raise MissionConflict("Eine Mission läuft bereits.")
                worker.send("S", stop=True); running = False  # Linienfolgen beenden, sonst lehnt Sparki MOVE/TURN mit BUSY ab
                with agent_lock:
                    if mission_state["state"] == "running": raise MissionConflict("Eine Mission läuft bereits.")
                    mission_id_seq += 1
                    mission_id = mission_id_seq
                    mission_stop_event = threading.Event()
                    cancel_event = mission_stop_event
                    mission_state.update(mission_id=mission_id, state="running", summary="", tool_calls=0)
                thread = threading.Thread(target=run_mission, args=(mission_id, text.strip(), cancel_event), daemon=True)
                thread.start()
                data = {"ok":True,"mission_id":mission_id}
            elif path == "/api/client-log":
                if not isinstance(payload, dict): raise ValueError("JSON-Objekt erwartet.")
                source, text = payload.get("source"), payload.get("text")
                if not isinstance(source, str) or not source.strip(): raise ValueError("source muss ein nicht leerer Text sein.")
                if not isinstance(text, str) or not text.strip(): raise ValueError("text muss ein nicht leerer Text sein.")
                add_log(source.strip() + ": " + text.strip(), "CLIENT"); data = {"ok":True}
            elif path == "/api/beep":
                if not isinstance(payload, dict): raise ValueError("JSON-Objekt erwartet.")
                hz, ms = payload.get("hz"), payload.get("ms")
                validate_beep(hz, ms)
                worker.send(f"BEEP {hz} {ms}")
                data = {"ok":True,"hz":hz,"ms":ms}
            elif path == "/api/melody":
                notes, gap_ms, duration_ms = validate_melody(payload)
                with melody_lock:
                    if melody_stop_in_progress:
                        self.respond({"error": "STOPPED"}, 409); return
                    cancel_event = threading.Event()
                    melody_stop_events.add(cancel_event)
                try:
                    play_melody(notes, gap_ms, cancel_event)
                except MissionStopped:
                    self.respond({"error": "STOPPED"}, 409); return
                finally:
                    with melody_lock:
                        melody_stop_events.discard(cancel_event)
                data = {"ok":True,"played":len(notes),"duration_ms":duration_ms}
            elif path == "/api/lcd":
                if not isinstance(payload, dict): raise ValueError("JSON-Objekt erwartet.")
                actions = [key for key in ("text", "face", "clear") if key in payload]
                if len(actions) != 1: raise ValueError("Genau eins von text, face oder clear angeben.")
                action = actions[0]
                if action == "text":
                    text = prepare_lcd_text(payload["text"])
                    worker.send("LCD TEXT " + text)
                elif action == "face":
                    face = payload["face"]
                    if not isinstance(face, str) or face not in LCD_FACES:
                        raise ValueError("face muss happy, sad, surprised, neutral oder thinking sein.")
                    worker.send("LCD FACE " + face.upper())
                else:
                    if payload["clear"] is not True: raise ValueError("clear muss true sein.")
                    worker.send("LCD CLEAR")
                data = {"ok":True}
            elif path == "/api/scan":
                a,b,s = payload.get("from"),payload.get("to"),payload.get("step")
                if any(type(v) is not int for v in (a,b,s)) or not (-80<=a<=80 and -80<=b<=80 and 5<=s<=40): raise ValueError("Ungültiger Scan-Bereich oder Schritt.")
                data = parse_scan(worker.send(f"SCAN {a} {b} {s}"))
            elif path in ("/api/move", "/api/turn"):
                key,limit,verb = ("cm",30,"MOVE") if path.endswith("move") else ("deg",180,"TURN")
                v = payload.get(key)
                if type(v) not in (int,float) or not -limit<=v<=limit: raise ValueError(f"{key} außerhalb des Limits.")
                worker.send(f"{verb} {v}"); data = {"ok":True, key:v}
            elif path == "/api/gripper":
                action = payload.get("action")
                if action not in ("open","close"): raise ValueError("action muss open oder close sein.")
                worker.send("GRIP " + action.upper()); data = {"ok":True,"action":action}
            else: self.respond({"error":"Nicht gefunden"},404); return
            self.respond(data)
        except Exception as exc: self.fail(exc)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(); parser.add_argument("--fake", action="store_true"); parser.add_argument("--host", default="127.0.0.1"); parser.add_argument("--port", type=int, default=8765); args = parser.parse_args()
    fake_mode = args.fake
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=3)
        version = commit.stdout.strip() if commit.returncode == 0 else "unbekannt"
    except Exception:
        version = "unbekannt"
    try:
        stop_old_instances(args.port)
        start_log_session()
        server = SparkiHTTPServer((args.host, args.port), Handler)
        server_port = server.server_address[1]
        write_log("INFO", f"Start Modus={'Fake' if fake_mode else 'echt'} Version={version} Port={args.host}:{server_port}")
        print(f"Sparki-Steuerung: http://{args.host}:{server_port} | Modus: {'Fake' if fake_mode else 'echt'} | Version: {version}", flush=True)
        server.serve_forever()
    except (OSError, RuntimeError) as exc:
        write_log("ERR", f"Start fehlgeschlagen: {exc}")
        print(f"Start fehlgeschlagen: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)
