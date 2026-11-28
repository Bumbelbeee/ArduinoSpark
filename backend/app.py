from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path
from datetime import datetime
from queue import Queue, Empty
import argparse, json, subprocess, threading, time, re
import os, socket, sys
try:
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None
    list_ports = None
from fake_sparki import FakeSparki

ROOT = Path(__file__).resolve().parent.parent
SPARKI = Path(r"C:\Program Files (x86)\SparkiDuino")
AVR = SPARKI / "hardware" / "tools" / "avr"
HEX = ROOT / "build" / "Sparki_Linienfolger.ino.hex"
LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "latest.log"
BAUD = 9600
lock = threading.RLock()
log_file_lock = threading.Lock()
lines, seq, running = [], 0, False
fake_mode = False
version = "unbekannt"
port_obj = None
commands = Queue()
urgent = Queue()

def write_log(kind, text):
    line_text = str(text).replace("\r", " ").replace("\n", " ").replace("\0", " ").strip()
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
    with lock:
        seq += 1; lines.append({"id": seq, "text": text}); del lines[:-500]
    write_log(kind, text)

class SerialWorker:
    def __init__(self):
        self.thread = threading.Thread(target=self.run, daemon=True); self.thread.start()
    def run(self):
        global port_obj
        while True:
            try: item = urgent.get_nowait()
            except Empty:
                try: item = commands.get(timeout=.1)
                except Empty: continue
            command, event, result = item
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
                            stop_command, stop_event, stop_result = stop_item
                            write_log("TX", stop_command)
                            p.write(b"S\n")
                            stop_result.append("STATUS:GESTOPPT"); stop_event.set()
                    raw = p.readline()
                    if not raw: continue
                    raw_text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    write_log("RX", raw_text)
                    text = raw_text.strip()
                    if text.startswith("STATUS:") or text.startswith("L:"):
                        if command in ("G", "S") and text.startswith("STATUS:"):
                            answer = text; break
                        add_log(text); continue
                    if text.startswith("OK ") or text.startswith("ERR "):
                        answer = text; break
                    add_log(text)
                if answer is None: raise TimeoutError("Timeout bei " + command)
                result.append(answer)
            except Exception as exc: result.append(exc)
            event.set()
    def send(self, command, stop=False):
        event, result = threading.Event(), []
        (urgent if stop else commands).put((command, event, result))
        if not event.wait(20): raise TimeoutError("Timeout bei " + command)
        if result and isinstance(result[0], Exception): raise result[0]
        answer = result[0] if result else ""
        if answer.startswith("ERR "): raise RobotError(answer[4:])
        return answer

class RobotError(Exception): pass
worker = SerialWorker()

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
    global port_obj, fake_mode
    with lock:
        if port_obj and getattr(port_obj, "is_open", False): port_obj.close()
        if fake_mode:
            port_obj = FakeSparki(); label = "Fake-Sparki"
        else:
            if serial is None: raise RuntimeError("PySerial fehlt. Bitte backend/requirements.txt installieren.")
            port_obj = serial.Serial(name or "COM7", BAUD, timeout=.2, write_timeout=1); label = name or "COM7"
    add_log("Verbunden mit " + label)

def upload():
    global port_obj
    if port_obj and getattr(port_obj, "is_open", False): port_obj.close(); port_obj = None
    result = subprocess.run(["cmd.exe", "/c", str(ROOT / "kompilieren.cmd")], cwd=ROOT, text=True, capture_output=True, timeout=120)
    if result.returncode: raise RuntimeError("Kompilierung fehlgeschlagen:\n" + (result.stdout + result.stderr)[-3500:])
    if not HEX.exists(): raise RuntimeError("Kompilierung lieferte keine HEX-Datei.")
    touch = serial.Serial("COM7", 1200, timeout=.1); touch.dtr = True; time.sleep(.1); touch.dtr = False; touch.close()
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
    while time.time() < deadline and not any(p.device == "COM7" for p in list_ports.comports()): time.sleep(.2)
    time.sleep(1.5)

def parse_scan(answer):
    pairs = re.findall(r"(-?\d+):(-?\d+)", answer)
    readings = [{"angle": int(a), "cm": int(d)} for a,d in pairs]
    visible = [r for r in readings if r["cm"] >= 0]
    closest = min(visible, key=lambda r:r["cm"]) if visible else None
    return {"readings": readings, "closest": closest}

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def respond(self, data, status=200, content_type="application/json; charset=utf-8"):
        request_body = getattr(self, "request_body", "-") or "-"
        write_log("HTTP", f"{self.command} {self.path} body={request_body} status={status}")
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type", content_type); self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def fail(self, exc):
        write_log("ERR", f"{self.command} {self.path}: {exc}")
        if isinstance(exc, RobotError): self.respond({"error": str(exc)}, 409)
        elif isinstance(exc, ValueError): self.respond({"error": str(exc)}, 400)
        elif isinstance(exc, RuntimeError) and "zuerst" in str(exc): self.respond({"error": str(exc)}, 503)
        else: self.respond({"error": str(exc)}, 500)
    def do_GET(self):
        global running
        path = urlparse(self.path)
        try:
            if path.path == "/": self.respond((ROOT / "web" / "index.html").read_bytes(), content_type="text/html; charset=utf-8")
            elif path.path == "/api/status":
                with lock: connected = bool(port_obj and getattr(port_obj, "is_open", True))
                self.respond({"connected": connected, "running": running, "fake": fake_mode, "version": version})
            elif path.path == "/api/logs":
                after = int(parse_qs(path.query).get("after", ["0"])[0])
                with lock: found = [x for x in lines if x["id"] > after]
                self.respond({"lines": found})
            elif path.path == "/api/distance": self.respond({"cm": int(worker.send("PING").split()[-1])})
            elif path.path == "/api/light":
                v = list(map(int, worker.send("LIGHT").split()[2:])); self.respond(dict(zip(("left","center","right"), v)))
            elif path.path == "/api/edges":
                v = list(map(int, worker.send("EDGE").split()[2:])); self.respond(dict(zip(("edge_left","line_left","line_center","line_right","edge_right"), v)))
            else: self.respond({"error":"Nicht gefunden"}, 404)
        except Exception as exc: self.fail(exc)
    def do_POST(self):
        global running
        try:
            n = int(self.headers.get("Content-Length", "0")); raw_body = self.rfile.read(n)
            self.request_body = raw_body.decode("utf-8", errors="replace") if raw_body else "-"
            payload = json.loads(raw_body or b"{}")
            path = urlparse(self.path).path
            if path == "/api/connect": connect_port(payload.get("port", "COM7")); data = {"ok":True}
            elif path == "/api/start": worker.send("G"); running = True; data = {"ok":True}
            elif path == "/api/stop": worker.send("S", stop=True); running = False; data = {"ok":True}
            elif path == "/api/upload": upload(); running = False; data = {"ok":True}
            elif path == "/api/client-log":
                if not isinstance(payload, dict): raise ValueError("JSON-Objekt erwartet.")
                source, text = payload.get("source"), payload.get("text")
                if not isinstance(source, str) or not source.strip(): raise ValueError("source muss ein nicht leerer Text sein.")
                if not isinstance(text, str) or not text.strip(): raise ValueError("text muss ein nicht leerer Text sein.")
                add_log(source.strip() + ": " + text.strip(), "CLIENT"); data = {"ok":True}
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
    parser = argparse.ArgumentParser(); parser.add_argument("--fake", action="store_true"); parser.add_argument("--host", default="127.0.0.1"); args = parser.parse_args()
    fake_mode = args.fake
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=3)
        version = commit.stdout.strip() if commit.returncode == 0 else "unbekannt"
    except Exception:
        version = "unbekannt"
    try:
        stop_old_instances(8765)
        start_log_session()
        write_log("INFO", f"Start Modus={'Fake' if fake_mode else 'echt'} Version={version} Port={args.host}:8765")
        server = SparkiHTTPServer((args.host, 8765), Handler)
        print(f"Sparki-Steuerung: http://{args.host}:8765 | Modus: {'Fake' if fake_mode else 'echt'} | Version: {version}", flush=True)
        server.serve_forever()
    except (OSError, RuntimeError) as exc:
        write_log("ERR", f"Start fehlgeschlagen: {exc}")
        print(f"Start fehlgeschlagen: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)
