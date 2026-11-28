"""Offline Vosk speech recognition for the Sparki voice commands."""
import json
import re
import threading
from pathlib import Path
from queue import Empty, Full, Queue


VOICE_GRAMMAR = [
    "stop", "halt", "continue", "resume", "go", "start", "turn", "rotate",
    "spin", "hello", "slower", "slow down", "faster", "speed up", "[unk]",
]


def command_for_text(text):
    words = set(re.findall(r"[a-z]+", text.lower()))
    if words.intersection({"stop", "halt"}):
        return "stop"
    if words.intersection({"continue", "resume", "go", "start"}):
        return "continue"
    if words.intersection({"turn", "rotate", "spin"}):
        return "spin"
    if "hello" in words:
        return "hello"
    if "slower" in words or {"slow", "down"}.issubset(words):
        return "slower"
    if "faster" in words or {"speed", "up"}.issubset(words):
        return "faster"
    return None


class VoiceListener:
    def __init__(self, model_path, on_command, on_error, on_state, on_recognized):
        self.model_path = Path(model_path)
        self.on_command = on_command
        self.on_error = on_error
        self.on_state = on_state
        self.on_recognized = on_recognized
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

            try:
                device = sd.query_devices(kind="input")
                sample_rate = int(device["default_samplerate"])
            except Exception as exc:
                raise RuntimeError(f"Kein Mikrofoneingang verfügbar: {exc}") from exc

            try:
                model = Model(str(self.model_path))
            except Exception as exc:
                raise RuntimeError(f"Vosk-Modell konnte nicht geladen werden: {exc}") from exc

            recognizer = KaldiRecognizer(
                model, sample_rate, json.dumps(VOICE_GRAMMAR, ensure_ascii=False)
            )
            audio_queue = Queue(maxsize=20)

            def audio_callback(indata, frames, timing, status):
                if status:
                    # Audio callback errors are surfaced by sounddevice; do not
                    # block the real-time callback while the recognizer catches up.
                    return
                try:
                    audio_queue.put_nowait(bytes(indata))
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
                while not stop_event.is_set():
                    try:
                        audio = audio_queue.get(timeout=0.2)
                    except Empty:
                        continue
                    if not recognizer.AcceptWaveform(audio):
                        continue
                    text = json.loads(recognizer.Result()).get("text", "").strip().lower()
                    if not text:
                        continue
                    self.on_recognized(text)
                    command = command_for_text(text)
                    if command:
                        self.on_command(command, text)
        except Exception as exc:
            self.on_error(f"Sprachsteuerung konnte nicht gestartet werden: {exc}")
        finally:
            self.on_state(False)
