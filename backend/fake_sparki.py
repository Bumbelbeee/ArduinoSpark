"""Protocol-compatible, small table-top Sparki simulator."""
import math
import threading
import time


class FakeSparki:
    def __init__(self):
        self.x, self.y, self.heading = 50.0, 30.0, 0.0
        self.cup = (75.0, 30.0, 4.0)
        self.obstacle = None  # optional (x, y, radius)
        self.line = False
        self.grip_open = True
        self.head_angle = 0
        self.speed = 100
        self.autoclear = False
        self._incoming = bytearray()
        self._incoming_condition = threading.Condition()
        self._lock = threading.RLock()
        self._stop = threading.Event()
        threading.Thread(target=self._telemetry_loop, daemon=True).start()

    def write(self, data):
        command = data.decode("ascii", "replace").strip() if isinstance(data, bytes) else str(data).strip()
        threading.Thread(target=self._execute, args=(command,), daemon=True).start()

    def readline(self):
        deadline = time.monotonic() + .25
        with self._incoming_condition:
            while True:
                end = self._incoming.find(b"\n")
                if end >= 0:
                    raw = bytes(self._incoming[:end + 1])
                    del self._incoming[:end + 1]
                    return raw
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raw = bytes(self._incoming)
                    self._incoming.clear()
                    return raw
                self._incoming_condition.wait(remaining)

    @property
    def in_waiting(self):
        with self._incoming_condition:
            return len(self._incoming)

    def read(self, size=1):
        with self._incoming_condition:
            size = max(0, int(size))
            raw = bytes(self._incoming[:size])
            del self._incoming[:size]
            return raw

    def close(self):
        self._stop.set()

    def _emit(self, line):
        with self._incoming_condition:
            self._incoming.extend((line + "\n").encode("utf-8"))
            self._incoming_condition.notify_all()

    def _telemetry_loop(self):
        while not self._stop.wait(1):
            with self._lock:
                self._emit("L:800 M:300 R:800 Fehler:0 Motor:0/0 Status:" + ("LAEUFT" if self.line else "GESTOPPT"))

    def _distance(self, angle=0):
        a = math.radians(self.heading + angle)
        dx, dy = math.cos(a), math.sin(a)
        candidates = []
        for ox, oy, radius in [self.cup] + ([self.obstacle] if self.obstacle else []):
            vx, vy = ox - self.x, oy - self.y
            along = vx * dx + vy * dy
            perp = abs(vx * dy - vy * dx)
            if along >= 0 and perp <= radius + along * math.tan(math.radians(10)):
                hit = along - math.sqrt(max(0, radius * radius - min(perp, radius) ** 2))
                if 0 <= hit <= 100:
                    candidates.append(hit)
        return round(min(candidates)) if candidates else -1

    def _execute(self, command):
        with self._lock:
            bits = command.split()
            if not bits:
                self._emit("ERR UNKNOWN"); return
            op = bits[0].upper()
            try:
                if op == "G":
                    self.line = True; self._emit("STATUS:LAEUFT")
                elif op == "S":
                    self.line = False; self._emit("STATUS:GESTOPPT")
                elif op == "PING": self._emit(f"OK PING {self._distance()}")
                elif op == "SCAN" and len(bits) == 4:
                    start, end, step = map(int, bits[1:]);
                    if not (-80 <= start <= 80 and -80 <= end <= 80 and 5 <= step <= 40 and step > 0): self._emit("ERR RANGE"); return
                    angles = list(range(start, end + (1 if end >= start else -1), step if end >= start else -step))
                    if not angles or angles[-1] != end: angles.append(end)
                    vals = [(a, self._distance(a)) for a in angles]
                    self._emit("OK SCAN " + " ".join(f"{a}:{d}" for a,d in vals))
                elif op == "LIGHT": self._emit("OK LIGHT 512 780 430")
                elif op == "EDGE": self._emit("OK EDGE 900 850 300 870 910")
                elif op == "HEAD" and len(bits) == 2:
                    angle = int(bits[1])
                    if not -80 <= angle <= 80: self._emit("ERR RANGE"); return
                    self.head_angle = angle; self._emit(f"OK HEAD {angle}")
                elif op == "SPEED" and len(bits) == 2:
                    percent = int(bits[1])
                    if not 30 <= percent <= 100: self._emit("ERR RANGE"); return
                    self.speed = percent; self._emit(f"OK SPEED {percent}")
                elif op == "AUTOCLEAR" and len(bits) == 2 and bits[1].upper() in ("ON", "OFF"):
                    self.autoclear = bits[1].upper() == "ON"
                    self._emit("OK AUTOCLEAR " + bits[1].upper())
                elif op == "BEEP":
                    if len(bits) != 3: self._emit("ERR RANGE"); return
                    hz, ms = map(int, bits[1:])
                    if not (100 <= hz <= 5000 and 10 <= ms <= 2000): self._emit("ERR RANGE"); return
                    self._emit(f"OK BEEP {hz} {ms}")
                elif op == "LCD":
                    if command.startswith("LCD TEXT "):
                        text = command[len("LCD TEXT "):]
                        if not 1 <= len(text) <= 30 or any(not 32 <= ord(char) <= 126 for char in text):
                            self._emit("ERR RANGE"); return
                        self._emit("OK LCD TEXT")
                    elif len(bits) == 2 and bits[1].upper() == "CLEAR":
                        self._emit("OK LCD CLEAR")
                    elif len(bits) == 3 and bits[1].upper() == "FACE":
                        face = bits[2].upper()
                        if face not in ("HAPPY", "SAD", "SURPRISED", "NEUTRAL", "THINKING"):
                            self._emit("ERR UNKNOWN"); return
                        self._emit("OK LCD FACE " + face)
                    else: self._emit("ERR UNKNOWN")
                elif op in ("MOVE", "TURN"):
                    if len(bits) != 2: self._emit("ERR RANGE"); return
                    v = float(bits[1]); limit = 30 if op == "MOVE" else 180
                    if abs(v) > limit: self._emit("ERR RANGE"); return
                    if self.line: self._emit("ERR BUSY"); return
                    if op == "TURN": self.heading = (self.heading + v) % 360; self._emit(f"OK TURN {int(v) if v.is_integer() else v}"); return
                    angle = math.radians(self.heading); nx = self.x + v * math.cos(angle); ny = self.y + v * math.sin(angle)
                    if v > 0 and self._distance() >= 0 and self._distance() < 4: self._emit(f"ERR OBSTACLE {self._distance()}"); return
                    if not (0 <= nx <= 100 and 0 <= ny <= 60): self._emit("ERR EDGE"); return
                    self.x, self.y = nx, ny; self._emit(f"OK MOVE {int(v) if v.is_integer() else v}")
                elif op == "GRIP" and len(bits) == 2 and bits[1].upper() in ("OPEN", "CLOSE"):
                    if self.line: self._emit("ERR BUSY"); return
                    self.grip_open = bits[1].upper() == "OPEN"; self._emit("OK GRIP " + bits[1].upper())
                elif op == "STATUS": self._emit(f"OK STATUS mode={'LINE' if self.line else 'IDLE'} dist={self._distance()}")
                else: self._emit("ERR UNKNOWN")
            except (ValueError, OverflowError): self._emit("ERR RANGE")
