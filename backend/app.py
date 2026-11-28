from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path
import json, re, socket, subprocess, threading, time
import serial
from serial.tools import list_ports
from queue import Empty, Queue

ROOT = Path(__file__).resolve().parent.parent
SPARKI = Path(r"C:\Program Files (x86)\SparkiDuino")
AVR = SPARKI / "hardware" / "tools" / "avr"
HEX = ROOT / "build" / "Sparki_Linienfolger.ino.hex"
VOICE_MODEL = ROOT / "models" / "vosk-model-en-us-0.22-lgraph"
BAUD = 9600
DEFAULT_PORT = "COM8"
lock = threading.RLock()
port_obj = None
active_port = DEFAULT_PORT
reader = None
running = False
turning = False
greeting = False
voice_active = False
voice_error = ""
voice_thread = None
voice_stop_event = None
lines = []
seq = 0


def add_log(text):
    global seq
    with lock:
        seq += 1
        lines.append({"id": seq, "text": text})
        del lines[:-500]


def read_serial():
    global port_obj, running, turning, greeting
    while True:
        with lock:
            p = port_obj
        if p is None or not p.is_open:
            time.sleep(0.1)
            continue
        try:
            raw = p.readline()
            if raw:
                text = raw.decode("utf-8", errors="replace").strip()
                upper = text.upper()
                if "STATUS:HELLO_FERTIG_GESTOPPT" in upper:
                    greeting = False
                    running = False
                elif "STATUS:HELLO_FERTIG" in upper:
                    greeting = False
                    running = True
                elif "STATUS:HELLO_START" in upper or "STATUS:HELLO" in upper:
                    greeting = True
                    running = True
                elif "STATUS:DREHT" in upper:
                    turning = True
                    running = True
                elif "STATUS:DREHUNG_FERTIG_GESTOPPT" in upper:
                    turning = False
                    running = False
                elif "STATUS:DREHEN_ABGELEHNT_GESTOPPT" in upper:
                    turning = False
                    running = False
                elif "STATUS:DREHUNG_FERTIG" in upper:
                    turning = False
                    running = True
                elif "STATUS:GESTOPPT" in upper:
                    turning = False
                    greeting = False
                    running = False
                elif "STATUS:LAEUFT" in upper or "STATUS:LAUFT" in upper:
                    turning = False
                    running = True
                add_log(text)
        except Exception as exc:
            # A reconnect closes the old handle. Keep the one reader thread and
            # let it pick up the replacement handle instead of starting readers
            # that can split the same serial stream between themselves.
            with lock:
                if p is not port_obj:
                    continue
            add_log("Seriellesehler: " + str(exc))
            return


def connect_port(name):
    global port_obj, active_port, reader, running, turning, greeting
    stop_voice()
    with lock:
        if port_obj and port_obj.is_open:
            port_obj.close()
        port_obj = serial.Serial(name, BAUD, timeout=0.25, write_timeout=1)
        active_port = name
        running = False
        turning = False
        greeting = False
        if reader is None or not reader.is_alive():
            reader = threading.Thread(target=read_serial, daemon=True)
            reader.start()
    add_log("Verbunden mit " + name)


def send_command(char):
    global running, turning, greeting
    with lock:
        if not port_obj or not port_obj.is_open:
            raise RuntimeError("Bitte zuerst mit dem Sparki verbinden.")
        port_obj.write((char + "\n").encode("ascii"))
        if char.upper() == "G":
            running = True
        elif char.upper() == "S":
            running = False
            turning = False
            greeting = False
        elif char.upper() == "D":
            turning = True
            running = True
        elif char.upper() == "H":
            greeting = True
            running = True


def voice_worker(stop_event):
    global voice_active, voice_error
    try:
        import sounddevice as sd
        from vosk import KaldiRecognizer, Model

        audio_queue = Queue()
        device = sd.query_devices(kind="input")
        sample_rate = int(device["default_samplerate"])
        model = Model(str(VOICE_MODEL))
        grammar = json.dumps(
            ["stop", "halt", "continue", "resume", "go", "start", "hello",
             "turn", "rotate", "spin", "slower", "slow", "slow down",
             "faster", "fast", "speed up", "[unk]"],
            ensure_ascii=False,
        )
        recognizer = KaldiRecognizer(model, sample_rate, grammar)

        def audio_callback(indata, frames, timing, status):
            if status:
                add_log("Mikrofon: " + str(status))
            audio_queue.put(bytes(indata))

        with sd.RawInputStream(
            samplerate=sample_rate,
            blocksize=4000,
            dtype="int16",
            channels=1,
            callback=audio_callback,
        ):
            add_log("Voice control active (offline): say Stop, Continue, Turn, Hello, Slower or Faster.")
            while not stop_event.is_set():
                try:
                    audio = audio_queue.get(timeout=0.2)
                except Empty:
                    continue

                # Act only on finalized utterances. Partial hypotheses change while
                # the user is still speaking and can briefly resemble another command
                # (for example "weiter" being misread as "drehen").
                if not recognizer.AcceptWaveform(audio):
                    continue
                text = json.loads(recognizer.Result()).get("text", "").lower()
                woerter = set(re.findall(r"[a-zäöüß]+", text))
                if not woerter:
                    continue
                add_log("Speech recognized: " + text)

                # Match finalized English utterances and common wording variants.
                if woerter.intersection({"stop", "halt"}) and running:
                    send_command("S")
                    add_log("Voice command recognized: Stop")
                elif "hello" in woerter:
                    if greeting:
                        add_log("Hello recognized, but the head gesture is already running.")
                    else:
                        send_command("H")
                        add_log("Voice command recognized: Hello (pause and head gesture)")
                elif woerter.intersection({"turn", "rotate", "spin"}):
                    if turning:
                        add_log("Turn recognized, but a turn is already in progress.")
                    else:
                        send_command("D")
                        add_log("Voice command recognized: 360-degree turn")
                elif (any(w.startswith("slow") for w in woerter)
                      or {"slow", "down"}.issubset(woerter)):
                    send_command("L")
                    add_log("Voice command recognized: Slower")
                elif (any(w.startswith("fast") for w in woerter)
                      or {"speed", "up"}.issubset(woerter)):
                    send_command("F")
                    add_log("Voice command recognized: Faster")
                elif woerter.intersection({"continue", "resume", "go", "start"}) and not running:
                    send_command("G")
                    add_log("Voice command recognized: Continue")
    except Exception as exc:
        voice_error = str(exc)
        add_log("Sprachsteuerung: " + voice_error)
    finally:
        voice_active = False


def start_voice():
    global voice_active, voice_error, voice_thread, voice_stop_event
    with lock:
        if not port_obj or not port_obj.is_open:
            raise RuntimeError("Bitte zuerst mit dem Sparki verbinden.")
        if not VOICE_MODEL.is_dir():
            raise RuntimeError(
                "English Vosk model missing. Extract vosk-model-en-us-0.22-lgraph "
                "into the repository's models folder; see README.md."
            )
        if voice_active:
            return
        voice_error = ""
        voice_stop_event = threading.Event()
        voice_active = True
        voice_thread = threading.Thread(
            target=voice_worker, args=(voice_stop_event,), daemon=True
        )
        voice_thread.start()


def stop_voice():
    global voice_active
    with lock:
        if voice_stop_event:
            voice_stop_event.set()
        voice_active = False


def upload():
    global port_obj
    stop_voice()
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
    touch = serial.Serial(active_port, 1200, timeout=0.1)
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
                state = {"connected": connected, "running": running, "turning": turning,
                         "greeting": greeting, "voiceActive": voice_active,
                         "voiceError": voice_error}
            self.respond(state)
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
                connect_port(payload.get("port", DEFAULT_PORT))
            elif path == "/api/start":
                send_command("G")
                running = True
            elif path == "/api/stop":
                send_command("S")
            elif path == "/api/voice/start":
                start_voice()
            elif path == "/api/voice/stop":
                stop_voice()
            elif path == "/api/upload":
                upload()
                running = False
            else:
                self.respond({"error": "Nicht gefunden"}, 404)
                return
            self.respond({"ok": True})
        except Exception as exc:
            self.respond({"error": str(exc)}, 500)


class SingleInstanceHTTPServer(ThreadingHTTPServer):
    # On Windows, SO_REUSEADDR permits several local Python servers to bind the
    # same port. That made browser requests land on stale backends/models.
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


if __name__ == "__main__":
    print("Sparki-Steuerung: http://127.0.0.1:8765")
    try:
        SingleInstanceHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
    except OSError as exc:
        print("Port 8765 wird bereits verwendet. Bitte das alte starten.cmd-Fenster schließen.")
        print(exc)
