"""Vosk short commands and wake-word recording for Sparki."""
import array
import io
import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from collections import deque
from pathlib import Path
from queue import Empty, Full, Queue


VOICE_GRAMMAR = [
    "stop", "halt", "continue", "resume", "go", "start", "turn", "rotate",
    "spin", "hello", "slower", "slow down", "faster", "speed up", "hey",
    "sparky", "hey sparky", "[unk]",
]

COMMAND_WORDS = {
    "stop": {"stop", "halt"},
    "continue": {"continue", "resume", "go", "start"},
    "spin": {"turn", "rotate", "spin"},
    "hello": {"hello"},
    "slower": {"slower", "slow", "down"},
    "faster": {"faster", "fast", "speed", "up"},
}

TRANSCRIPTION_URL = "https://api.openai.com/v1/audio/transcriptions"
TRANSCRIPTION_SAMPLE_RATE = 16000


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


def is_wake_word(text):
    words = re.findall(r"[a-z]+", str(text).lower())
    return bool(words and words[0] in ("hey", "sparky") and "sparky" in words)


def remove_wake_word(text):
    return re.sub(r"^\s*(?:hey\s+)?sparky\b[\s,:;.!?-]*", "", str(text), count=1,
                  flags=re.IGNORECASE).strip()


def _little_endian_pcm16(pcm):
    pcm = bytes(pcm[:len(pcm) - (len(pcm) % 2)])
    if sys.byteorder == "little":
        return pcm
    samples = array.array("h")
    samples.frombytes(pcm)
    samples.byteswap()
    return samples.tobytes()


def _resample_pcm16(pcm, source_rate, target_rate=TRANSCRIPTION_SAMPLE_RATE):
    pcm = _little_endian_pcm16(pcm)
    if source_rate <= 0:
        raise ValueError("Ungültige Mikrofon-Samplerate.")
    if source_rate == target_rate or not pcm:
        return pcm

    source = array.array("h")
    source.frombytes(pcm)
    if sys.byteorder != "little":
        source.byteswap()
    output_count = max(1, round(len(source) * target_rate / source_rate))
    output = array.array("h")
    for index in range(output_count):
        position = index * source_rate / target_rate
        left = min(int(position), len(source) - 1)
        right = min(left + 1, len(source) - 1)
        fraction = position - left
        sample = round(source[left] * (1.0 - fraction) + source[right] * fraction)
        output.append(max(-32768, min(32767, sample)))
    if sys.byteorder != "little":
        output.byteswap()
    return output.tobytes()


def make_wav(pcm, source_rate):
    """Return mono, 16-bit PCM WAV bytes at 16 kHz."""
    samples = _resample_pcm16(pcm, source_rate)
    target = io.BytesIO()
    with wave.open(target, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(TRANSCRIPTION_SAMPLE_RATE)
        wav_file.writeframes(samples)
    return target.getvalue()


def transcribe_wav(wav_data, api_key=None, model=None):
    """Send a WAV file to OpenAI audio transcription and return its text."""
    api_key = (os.environ.get("OPENAI_API_KEY", "") if api_key is None else api_key).strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY fehlt; freie Sprachaufnahme kann nicht transkribiert werden.")
    model = (os.environ.get("OPENAI_TRANSCRIBE_MODEL", "whisper-1") if model is None else model).strip()
    model = model or "whisper-1"

    boundary = "----SparkiVoice" + uuid.uuid4().hex
    marker = boundary.encode("ascii")
    body = b"".join((
        b"--" + marker + b"\r\n",
        b'Content-Disposition: form-data; name="model"\r\n\r\n',
        model.encode("utf-8") + b"\r\n",
        b"--" + marker + b"\r\n",
        b'Content-Disposition: form-data; name="file"; filename="speech.wav"\r\n',
        b"Content-Type: audio/wav\r\n\r\n",
        bytes(wav_data) + b"\r\n",
        b"--" + marker + b"--\r\n",
    ))
    request = urllib.request.Request(
        TRANSCRIPTION_URL,
        data=body,
        headers={
            "Authorization": "Bearer " + api_key,
            "Content-Type": "multipart/form-data; boundary=" + boundary,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"OpenAI-Transkription fehlgeschlagen (HTTP {exc.code}).") from None
    except urllib.error.URLError:
        raise RuntimeError("OpenAI-Transkription ist nicht erreichbar.") from None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError("OpenAI-Transkription lieferte keine gültige JSON-Antwort.") from None
    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise RuntimeError("OpenAI-Transkription lieferte keinen Text.")
    return result["text"].strip()


def _audio_level(pcm):
    samples = array.array("h")
    samples.frombytes(_little_endian_pcm16(pcm))
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return 0.0
    return math.sqrt(sum(sample * sample for sample in samples) / len(samples))


class VoiceListener:
    def __init__(self, model_path, on_command, on_error, on_state, on_recognized,
                 on_info=None, on_heard=None, on_transcription_error=None, on_wake=None):
        self.model_path = Path(model_path)
        self.on_command = on_command
        self.on_error = on_error
        self.on_state = on_state
        self.on_recognized = on_recognized
        self.on_info = on_info or (lambda text: None)
        self.on_heard = on_heard or (lambda text: None)
        self.on_transcription_error = on_transcription_error or self.on_info
        self.on_wake = on_wake or (lambda: None)
        self._lock = threading.RLock()
        self._stop_event = None
        self._thread = None
        self._paused = False
        self._transcription_generation = 0
        self._transcription_cancel_events = set()
        self._transcribing = False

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

    def _cancel_transcriptions_locked(self):
        self._transcription_generation += 1
        for cancel_event in tuple(self._transcription_cancel_events):
            cancel_event.set()
        self._transcribing = False

    def cancel_transcription(self):
        with self._lock:
            self._cancel_transcriptions_locked()

    def set_paused(self, paused):
        with self._lock:
            self._paused = bool(paused)
            if self._paused:
                self._cancel_transcriptions_locked()

    def is_paused(self):
        with self._lock:
            return self._paused

    def stop(self):
        with self._lock:
            if self._stop_event:
                self._stop_event.set()
            self._cancel_transcriptions_locked()

    def _dispatch_stop(self, text):
        self.on_recognized(text)
        self.cancel_transcription()
        self.on_command("stop", text)

    def _transcribe_in_background(self, wav_data, stop_event):
        with self._lock:
            if self._paused or stop_event.is_set() or self._transcribing:
                return
            self._transcribing = True
            generation = self._transcription_generation
            cancel_event = threading.Event()
            self._transcription_cancel_events.add(cancel_event)

        def work():
            try:
                text = transcribe_wav(wav_data)
                if cancel_event.is_set():
                    return
                self.on_heard(text, cancel_event)
            except Exception as exc:
                if not cancel_event.is_set():
                    self.on_transcription_error(str(exc))
            finally:
                with self._lock:
                    self._transcription_cancel_events.discard(cancel_event)
                    if generation == self._transcription_generation:
                        self._transcribing = False

        threading.Thread(target=work, daemon=True).start()

    def _capture_utterance(self, audio_queue, initial_audio, level_history,
                           sample_rate, model, stop_event):
        pcm = bytearray(b"".join(initial_audio))
        levels = sorted(level_history)
        baseline = levels[int((len(levels) - 1) * 0.2)] if levels else 100.0
        threshold = max(250.0, baseline * 2.0)
        quiet_seconds = 0.0
        for audio in reversed(initial_audio):
            if _audio_level(audio) > threshold:
                break
            quiet_seconds += len(audio) / (2.0 * sample_rate)
        pre_roll_seconds = len(pcm) / (2.0 * sample_rate)
        deadline = time.monotonic() + max(0.0, 8.0 - pre_roll_seconds)
        from vosk import KaldiRecognizer
        stop_recognizer = KaldiRecognizer(
            model, sample_rate, json.dumps(VOICE_GRAMMAR, ensure_ascii=False)
        )
        stop_latched = False
        speech_seen = any(_audio_level(audio) > threshold for audio in initial_audio)

        while time.monotonic() < deadline:
            if stop_event.is_set() or self.is_paused():
                return None
            try:
                audio, status_text = audio_queue.get(timeout=0.1)
            except Empty:
                continue
            pcm.extend(audio)
            is_final = stop_recognizer.AcceptWaveform(audio)
            result_text = (json.loads(stop_recognizer.Result()).get("text", "") if is_final
                           else json.loads(stop_recognizer.PartialResult()).get("partial", ""))
            result_text = clean_recognized_text(result_text)
            if command_for_text(result_text) == "stop":
                if not stop_latched:
                    self._dispatch_stop(result_text)
                    stop_latched = True
                return None
            if is_final:
                stop_recognizer.Reset()
                stop_latched = False

            level = _audio_level(audio)
            if level > threshold:
                speech_seen = True
                quiet_seconds = 0.0
            elif speech_seen:
                quiet_seconds += len(audio) / (2.0 * sample_rate)
                if quiet_seconds >= 1.2:
                    break

        if stop_event.is_set() or self.is_paused() or not pcm:
            return None
        return make_wav(pcm, sample_rate)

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
            audio_queue = Queue(maxsize=80)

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
                level_history = deque(maxlen=40)
                audio_history = deque(maxlen=4)
                stop_latched = False

                while not stop_event.is_set():
                    try:
                        audio, status_text = audio_queue.get(timeout=0.2)
                    except Empty:
                        continue
                    if status_text and time.monotonic() - last_status_log >= 5.0:
                        self.on_info(f"Mikrofonstatus: {status_text}")
                        last_status_log = time.monotonic()
                    level_history.append(_audio_level(audio))
                    audio_history.append(audio)

                    is_final = recognizer.AcceptWaveform(audio)
                    result_text = (json.loads(recognizer.Result()).get("text", "") if is_final
                                   else json.loads(recognizer.PartialResult()).get("partial", ""))
                    text = clean_recognized_text(result_text)

                    # stop/halt is accepted from partial results so it remains responsive
                    # while the listener is recording or an OpenAI request is in flight.
                    if text and command_for_text(text) == "stop":
                        if not stop_latched:
                            self._dispatch_stop(text)
                            stop_latched = True
                        if is_final:
                            recognizer.Reset()
                            stop_latched = False
                        continue

                    if self.is_paused():
                        audio_history.clear()
                        if is_final:
                            recognizer.Reset()
                            stop_latched = False
                        continue

                    if text and is_wake_word(text) and not self._transcribing:
                        self.on_wake()
                        self.on_info("Weckwort erkannt; nehme Sprache auf.")
                        wav_data = self._capture_utterance(
                            audio_queue, list(audio_history), list(level_history),
                            sample_rate, model, stop_event,
                        )
                        recognizer = KaldiRecognizer(
                            model, sample_rate, json.dumps(VOICE_GRAMMAR, ensure_ascii=False)
                        )
                        audio_history.clear()
                        stop_latched = False
                        if wav_data and not stop_event.is_set() and not self.is_paused():
                            self._transcribe_in_background(wav_data, stop_event)
                        continue

                    if is_final:
                        if text:
                            self.on_recognized(text)
                            command = command_for_text(text)
                            if command == "ambiguous":
                                self.on_info("VOICE mehrdeutig: " + text)
                            elif command:
                                self.on_command(command, text)
                        recognizer.Reset()
                        stop_latched = False
        except Exception as exc:
            self.on_error(f"Sprachsteuerung konnte nicht gestartet werden: {exc}")
        finally:
            self.on_state(False)
