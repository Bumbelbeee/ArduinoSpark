"""Offline Vosk speech recognition for the Sparki voice commands."""
import json
import re
import threading
import time
from pathlib import Path
from queue import Empty, Full, Queue


VOICE_GRAMMAR = [
    "stop", "halt", "continue", "resume", "go", "start", "turn", "rotate",
    "spin", "hello", "slower", "slow down", "faster", "speed up", "[unk]",
]

COMMAND_WORDS = {
    "stop": {"stop", "halt"},
    "continue": {"continue", "resume", "go", "start"},
    "spin": {"turn", "rotate", "spin"},
    "hello": {"hello"},
    "slower": {"slower", "slow", "down"},
    "faster": {"faster", "fast", "speed", "up"},
}


def clean_recognized_text(text):
    text = re.sub(r"\[unk\]", " ", str(text), flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip(" \t\r\n.,!?;:").lower()


def command_for_text(text):
    words = set(re.findall(r"[a-z]+", text.lower()))
    if words.intersection(COMMAND_WORDS["stop"]):
        return "stop"
    matches = [name for name, command_words in COMMAND_WORDS.items()
               if name != "stop" and words.intersection(command_words)]
    if len(matches) > 1:
        return "ambiguous"
    if not matches:
        return None
    command = matches[0]
    if command == "slower" and ("slower" in words or {"slow", "down"}.issubset(words)):
        return "slower"
    if command == "faster" and ("faster" in words or {"speed", "up"}.issubset(words)):
        return "faster"
    return command if command in ("continue", "spin", "hello") else None


class VoiceListener:
    def __init__(self, model_path, on_command, on_error, on_state, on_recognized, on_info=None):
        self.model_path = Path(model_path)
        self.on_command = on_command
        self.on_error = on_error
        self.on_state = on_state
        self.on_recognized = on_recognized
        self.on_info = on_info or (lambda text: None)
        self._lock = threading.RLock()
        self._stop_event = None
        self._thread = None

    def start(self):
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            if not self.model_path.is_dir():
                self.on_error(
                    "Vosk-Modell fehlt. Entpacke vosk-model-en-us-0.22-lgraph "
                    "nach models/vosk-model-en-us-0.22-lgraph; siehe README.md."
                )
                return
            try:
                import sounddevice  # noqa: F401
            except Exception as exc:
                self.on_error(f"Bibliothek sounddevice fehlt oder kann nicht geladen werden: {exc}")
                return
            try:
                import vosk  # noqa: F401
            except Exception as exc:
                self.on_error(f"Bibliothek vosk fehlt oder kann nicht geladen werden: {exc}")
                return
            self._stop_event = threading.Event()
            self._thread = threading.Thread(
                target=self._run, args=(self._stop_event,), daemon=True
            )
            self._thread.start()

    def stop(self):
        with self._lock:
            if self._stop_event:
                self._stop_event.set()

    def _run(self, stop_event):
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model

            self.on_info("Lade Vosk-Modell...")
            try:
                model = Model(str(self.model_path))
            except Exception as exc:
                raise RuntimeError(f"Vosk-Modell konnte nicht geladen werden: {exc}") from exc

            try:
                device = sd.query_devices(kind="input")
                sample_rate = int(device["default_samplerate"])
            except Exception as exc:
                raise RuntimeError(f"Kein Mikrofoneingang verfügbar: {exc}") from exc
            self.on_info(f"Eingabegerät: {device.get('name', 'unbekannt')} | Samplerate: {sample_rate} Hz")

            recognizer = KaldiRecognizer(
                model, sample_rate, json.dumps(VOICE_GRAMMAR, ensure_ascii=False)
            )
            audio_queue = Queue(maxsize=20)

            def audio_callback(indata, frames, timing, status):
                try:
                    audio_queue.put_nowait((bytes(indata), str(status) if status else ""))
                except Full:
                    pass

            with sd.RawInputStream(
                samplerate=sample_rate,
                blocksize=4000,
                dtype="int16",
                channels=1,
                callback=audio_callback,
            ):
                if stop_event.is_set():
                    return
                self.on_state(True)
                self.on_info("Sprachsteuerung hört zu")
                last_status_log = 0.0
                while not stop_event.is_set():
                    try:
                        audio, status_text = audio_queue.get(timeout=0.2)
                    except Empty:
                        continue
                    if status_text and time.monotonic() - last_status_log >= 5.0:
                        self.on_info(f"Mikrofonstatus: {status_text}")
                        last_status_log = time.monotonic()
                    if not recognizer.AcceptWaveform(audio):
                        continue
                    text = clean_recognized_text(json.loads(recognizer.Result()).get("text", ""))
                    if not text:
                        continue
                    self.on_recognized(text)
                    command = command_for_text(text)
                    if command == "ambiguous":
                        self.on_info("VOICE mehrdeutig: " + text)
                        continue
                    if command:
                        self.on_command(command, text)
        except Exception as exc:
            self.on_error(f"Sprachsteuerung konnte nicht gestartet werden: {exc}")
        finally:
            self.on_state(False)
