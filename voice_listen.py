"""Ears and mouth of the voice assistant: microphone, speech recognition, replies.

Speech is transcribed on this PC while it is being spoken, so the text is ready
almost as soon as the user stops. Nothing is uploaded.
"""
import queue
import threading
import time

import numpy as np

RATE = 16_000
BLOCK = 512          # 32 ms
FLUSH_AFTER = .13    # pause before the recogniser is pushed to emit its last word
ECHO = .35           # keep ignoring the microphone this long after a reply


class Recogniser:
    """Streaming sherpa-onnx model running on the CPU."""

    def __init__(self, folder):
        import sherpa_onnx

        files = {name: folder / file for name, file in (
            ("tokens", "tokens.txt"), ("encoder", "encoder.onnx"),
            ("decoder", "decoder.onnx"), ("joiner", "joiner.onnx"))}
        for file in files.values():
            if not file.exists():
                raise FileNotFoundError(file)
        self._model = sherpa_onnx.OnlineRecognizer.from_transducer(
            num_threads=2, **{name: str(file) for name, file in files.items()})
        self.reset()

    def reset(self):
        self._stream = self._model.create_stream()

    def feed(self, samples):
        self._stream.accept_waveform(RATE, samples)
        while self._model.is_ready(self._stream):
            self._model.decode_stream(self._stream)
        return self._model.get_result(self._stream).strip()

    def flush(self):
        """The model needs future audio before it emits the last word. Give it
        silence now instead of waiting for real silence to arrive."""
        return self.feed(np.zeros(int(RATE * 1.2), np.float32))


class VoiceActivity:
    """Loudness gate that adapts to background noise. Used only for timing."""

    def __init__(self):
        self.floor = .002

    def __call__(self, block):
        loudness = float(np.sqrt(np.mean(block * block)))
        voiced = loudness > max(.003, self.floor * 3.5)
        rate = .2 if loudness < self.floor else .002
        self.floor += (min(loudness, .03) - self.floor) * rate
        return voiced


class Listener:
    """Splits an endless stream of audio blocks into phrases."""

    def __init__(self, recogniser, silence_needed, muted=lambda: False, on_partial=lambda text: None):
        self.recogniser = recogniser
        self.silence_needed = silence_needed
        self.muted = muted
        self.on_partial = on_partial

    def phrases(self, blocks):
        """Yield (text, time the user stopped speaking) for every phrase."""
        voiced = VoiceActivity()
        text, speech_end, changed, flushed, dirty = "", 0., 0., True, False
        for t, samples in blocks:
            if self.muted():     # do not listen to our own reply
                if dirty:
                    self.recogniser.reset()
                    text, flushed, dirty = "", True, False
                continue
            dirty = True
            if voiced(samples):
                speech_end, flushed = t, False
            latest = self.recogniser.feed(samples)
            quiet = t - speech_end
            if not flushed and quiet >= FLUSH_AFTER:
                latest, flushed = self.recogniser.flush(), True
            if latest != text:
                text, changed = latest, t
                self.on_partial(text)
            # Steady noise can look like speech for ever; no new words also ends a phrase.
            if text and max(quiet, t - changed - 1) >= self.silence_needed(text):
                phrase, text, flushed, dirty = text, "", True, False
                self.recogniser.reset()
                yield phrase, speech_end or t


class Microphone:
    """Keeps one input stream open, and reopens it if the device disappears."""

    def __init__(self, on_lost=lambda: None):
        self._queue = queue.Queue()
        self._stream = None
        self._on_lost = on_lost

    def _open(self):
        import sounddevice

        def callback(data, frames, when, status):
            self._queue.put((time.monotonic(), data[:, 0].copy()))

        try:
            self._stream = sounddevice.InputStream(
                samplerate=RATE, blocksize=BLOCK, channels=1, dtype="float32", callback=callback)
            self._stream.start()
        except (sounddevice.PortAudioError, ValueError) as error:
            raise OSError(f"Microphone unavailable: {error}") from error

    def _close(self):
        stream, self._stream = self._stream, None
        if stream:
            try:
                stream.close()
            except Exception:
                pass    # the device is already gone

    def __enter__(self):
        self._open()
        return self

    def __exit__(self, *_):
        self._close()

    def blocks(self, stopping):
        while not stopping.is_set():
            try:
                yield self._queue.get(timeout=3)
            except queue.Empty:
                self._on_lost()
                self._reopen()

    def _reopen(self):
        import sounddevice
        self._close()
        try:
            # PortAudio only notices new devices when it restarts.
            sounddevice._terminate()
            sounddevice._initialize()
            self._open()
        except Exception:
            pass    # blocks() times out again and retries


class Speaker:
    """Speaks with the built-in Windows voice on its own thread."""

    def __init__(self, on_done=lambda: None):
        self._texts = queue.Queue()
        self._pending = 0
        self._ended = float("-inf")
        self._lock = threading.Lock()
        self._on_done = on_done
        self._cancelled = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    @property
    def busy(self):
        return self._pending > 0 or time.monotonic() - self._ended < ECHO

    def say(self, text):
        with self._lock:
            self._pending += 1     # before returning, so there is no gap to overhear
        self._cancelled.clear()
        self._texts.put(text)

    def cancel(self):
        """Cut the current reply short."""
        self._cancelled.set()

    def wait(self, timeout=10):
        end = time.monotonic() + timeout
        while self._pending and time.monotonic() < end:
            time.sleep(.02)

    def _run(self):
        voice = None
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            voice = win32com.client.Dispatch("SAPI.SpVoice")
            voice.Rate = 3    # short replies: the microphone is ignored meanwhile
            for option in voice.GetVoices():
                if "david" in option.GetDescription().lower():
                    voice.Voice = option
                    break
        except Exception as error:   # no speakers: stay silent, keep working
            print(f"[WARNING] Spoken replies unavailable: {error}", flush=True)
        while True:
            text = self._texts.get()
            try:
                if voice:
                    voice.Speak(text, 17)    # 17 = in the background, as plain text (not XML)
                    while not voice.WaitUntilDone(50):
                        if self._cancelled.is_set():
                            voice.Speak("", 3)    # 3 = drop everything queued
                            break
            except Exception as error:
                print(f"[ERROR] Could not speak: {error}", flush=True)
            self._ended = time.monotonic()
            with self._lock:
                self._pending -= 1
            if not self._pending:
                self._on_done()
