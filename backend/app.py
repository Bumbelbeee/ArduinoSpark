from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path
import json, subprocess, threading, time
import serial
from serial.tools import list_ports

ROOT = Path(__file__).resolve().parent.parent
SPARKI = Path(r"C:\Program Files (x86)\SparkiDuino")
AVR = SPARKI / "hardware" / "tools" / "avr"
HEX = ROOT / "build" / "Sparki_Linienfolger.ino.hex"
BAUD = 9600
lock = threading.RLock()
port_obj = None
reader = None
running = True
lines = []
seq = 0


def add_log(text):
    global seq
    with lock:
        seq += 1
        lines.append({"id": seq, "text": text})
        del lines[:-500]


def read_serial():
    global port_obj
    while True:
        with lock:
            p = port_obj
        if p is None or not p.is_open:
            return
        try:
            raw = p.readline()
            if raw:
                add_log(raw.decode("utf-8", errors="replace").strip())
        except Exception as exc:
            add_log("Seriellesehler: " + str(exc))
            return


def connect_port(name):
    global port_obj, reader
    with lock:
        if port_obj and port_obj.is_open:
            port_obj.close()
        port_obj = serial.Serial(name, BAUD, timeout=0.25, write_timeout=1)
        reader = threading.Thread(target=read_serial, daemon=True)
        reader.start()
    add_log("Verbunden mit " + name)


def send_command(char):
    with lock:
        if not port_obj or not port_obj.is_open:
            raise RuntimeError("Bitte zuerst mit dem Sparki verbinden.")
        port_obj.write((char + "\n").encode("ascii"))


def upload():
    global port_obj
    if port_obj and port_obj.is_open:
        port_obj.close()
        port_obj = None
    cmd = ["cmd.exe", "/c", str(ROOT / "kompilieren.cmd")]
    result = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=120)
    if result.returncode:
        raise RuntimeError("Kompilierung fehlgeschlagen:\n" + (result.stdout + result.stderr)[-3500:])
    if not HEX.exists():
        raise RuntimeError("Kompilierung lieferte keine HEX-Datei.")

    # Sparki/Leonardo-Bootloader durch 1200-baud-Touch starten.
    touch = serial.Serial("COM7", 1200, timeout=0.1)
    touch.dtr = True
    time.sleep(0.1)
    touch.dtr = False
    touch.close()
    deadline = time.time() + 7
    boot_port = None
    while time.time() < deadline:
        for p in list_ports.comports():
            if p.vid == 0x27C2 and p.pid == 0x0003:
                boot_port = p.device
                break
        if boot_port:
            break
        time.sleep(0.15)
    if not boot_port:
        raise RuntimeError("Sparki-Bootloader-Port nicht gefunden. Ist der Roboter per USB verbunden?")

    avrdude = AVR / "bin" / "avrdude.exe"
    conf = AVR / "etc" / "avrdude.conf"
    cmd = [str(avrdude), f"-C{conf}", "-q", "-q", "-patmega32u4", "-cavr109",
           f"-P{boot_port}", "-b57600", "-D", f"-Uflash:w:{HEX}:i"]
    result = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=45)
    if result.returncode:
        raise RuntimeError("Upload fehlgeschlagen:\n" + (result.stdout + result.stderr)[-2500:])
    add_log("Upload erfolgreich auf " + boot_port)
    time.sleep(1.5)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def respond(self, data, status=200, content_type="application/json; charset=utf-8"):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path)
        if path.path == "/":
            self.respond((ROOT / "web" / "index.html").read_bytes(), content_type="text/html; charset=utf-8")
        elif path.path == "/api/status":
            with lock:
                connected = bool(port_obj and port_obj.is_open)
            self.respond({"connected": connected, "running": running})
        elif path.path == "/api/logs":
            after = int(parse_qs(path.query).get("after", ["0"])[0])
            with lock:
                found = [x for x in lines if x["id"] > after]
            self.respond({"lines": found})
        else:
            self.respond({"error": "Nicht gefunden"}, 404)

    def do_POST(self):
        global running
        try:
            n = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(n) or b"{}")
            path = urlparse(self.path).path
            if path == "/api/connect":
                connect_port(payload.get("port", "COM7"))
            elif path == "/api/start":
                send_command("G")
                running = True
            elif path == "/api/stop":
                send_command("S")
                running = False
            elif path == "/api/upload":
                upload()
                running = True
            else:
                self.respond({"error": "Nicht gefunden"}, 404)
                return
            self.respond({"ok": True})
        except Exception as exc:
            self.respond({"error": str(exc)}, 500)


if __name__ == "__main__":
    print("Sparki-Steuerung: http://127.0.0.1:8765")
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
