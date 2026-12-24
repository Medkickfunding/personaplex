"""Owner recording -> checked sample -> cloned voice -> phone-ready audio files."""
from __future__ import annotations

import contextlib
import ctypes
import gc
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Protocol

MIN_SECONDS, MAX_SECONDS = 20, 120
CONSENT_LINE = "I agree that my voice can be copied for my shop's phone assistant."


class VoiceError(ValueError):
    """A problem the person recording can fix. The message is shown to them."""


class EngineError(RuntimeError):
    """The cloning service refused or could not be reached. The message is shown on the setup page."""


def _ffmpeg(*args: str) -> str:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", *args], capture_output=True, text=True, timeout=120)
    if p.returncode:
        raise VoiceError("That file could not be read as audio. Try an MP3, M4A or WAV recording.")
    return p.stderr


def prepare_sample(raw: Path, out: Path) -> float:
    """Convert any upload to clean 24 kHz mono WAV and refuse recordings too poor to clone. Returns seconds."""
    # Force local files only, so a crafted playlist upload cannot make ffmpeg fetch other files or URLs.
    _ffmpeg("-protocol_whitelist", "file", "-i", str(raw), "-vn", "-t", str(MAX_SECONDS), "-ac", "1", "-ar", "24000",
            "-af", "highpass=f=70,silenceremove=start_periods=1:start_threshold=-45dB", "-c:a", "pcm_s16le", str(out))
    seconds = max(0, out.stat().st_size - 44) / 48000
    if seconds < MIN_SECONDS:
        raise VoiceError(f"That recording has {seconds:.0f} seconds of audio. Please record at least {MIN_SECONDS}, ideally 30 to 60.")
    stats = _ffmpeg("-i", str(out), "-af", "volumedetect", "-f", "null", "-")
    mean = float(re.search(r"mean_volume: (-?[\d.]+|-inf)", stats).group(1))
    peak = float(re.search(r"max_volume: (-?[\d.]+|-inf)", stats).group(1))
    if mean < -42:
        raise VoiceError("That recording is very quiet. Move closer to the microphone and try again.")
    if peak >= 0 and mean > -9:
        raise VoiceError("That recording is distorted. Move back from the microphone a little and try again.")
    return seconds


@lru_cache(maxsize=1)
def _listener():
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    return WhisperModel(os.getenv("PHONEBOT_LISTENER", "base.en"), device="cpu", compute_type="int8")


def rest() -> None:
    """Free the listener's memory. It is only needed during setup, and hosts bill for memory by the minute."""
    _listener.cache_clear()
    gc.collect()
    if sys.platform == "linux":
        with contextlib.suppress(AttributeError, OSError):  # musl has no malloc_trim
            ctypes.CDLL(None).malloc_trim(0)


def hear(audio: Path) -> str | None:
    """What a listener would hear, or None when speech recognition is not installed."""
    model = _listener()
    return None if model is None else " ".join(s.text for s in model.transcribe(str(audio))[0])


def consent_heard(sample: Path) -> bool | None:
    text = hear(sample)
    return None if text is None else is_consent(text)


def is_consent(text: str) -> bool:
    t = re.sub(r"[^a-z ]", "", text.lower())
    return bool(re.search(r"\bi agree\b.{0,30}\bvoice\b.{0,30}\b(copied|cloned|copy|clone)\b", t))


_ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
         "seventeen eighteen nineteen").split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _facts(text: str) -> tuple[str, list[str], list[str]]:
    """Split a sentence into its digits, its time and day words, and its other words, however numbers were written."""
    words, tens = [], False
    for w in re.findall(r"[a-z]+|\d+", text.lower().replace("'", "")):
        if w in _TENS:
            words.append(str(_TENS.index(w) * 10)); tens = True
            continue
        if w in _ONES:
            n = _ONES.index(w)
            if tens and 0 < n < 10:
                words[-1] = str(int(words[-1]) + n)
            else:
                words.append(str(n))
        elif w != "oh":
            words.append(str(int(w)) if w.isdigit() else w)
        tens = False
    times = ("noon", "midnight", "morning", "afternoon", "evening", "open", "closed", "not", "no", "yes")
    key = [w.rstrip("s") for w in words if w in times or w.rstrip("s").endswith("day")]
    return "".join(w for w in words if w.isdigit()), key, [w for w in words if not w.isdigit()]


def said_right(wanted: str, heard: str) -> bool:
    """Numbers, days and times must match exactly; other words may differ a little (names are often misheard)."""
    (d1, k1, w1), (d2, k2, w2) = _facts(wanted), _facts(heard)
    return d1 == d2 and k1 == k2 and SequenceMatcher(None, w1, w2).ratio() >= 0.75


class Engine(Protocol):
    name: str

    def enroll(self, sample: Path, label: str) -> str: ...
    def speak(self, voice_id: str, text: str, out: Path) -> None: ...
    def delete(self, voice_id: str) -> None: ...


class ElevenLabs:
    """Hosted cloning. Needs ELEVENLABS_API_KEY on a plan that includes instant voice cloning."""

    name = "elevenlabs"
    base = "https://api.elevenlabs.io/v1"

    def __init__(self, key: str | None = None, model: str | None = None):
        self.key = key or os.getenv("ELEVENLABS_API_KEY", "").strip()
        if not self.key:
            raise RuntimeError("Missing settings: ELEVENLABS_API_KEY")
        self.model = model or os.getenv("ELEVENLABS_MODEL", "eleven_flash_v2_5")

    def _call(self, method: str, path: str, body: bytes | None = None, ctype: str = "application/json") -> bytes:
        req = urllib.request.Request(self.base + path, body, {"xi-api-key": self.key, "Content-Type": ctype}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise EngineError(f"ElevenLabs returned {e.code}: {e.read(400).decode(errors='replace')}") from e
        except OSError as e:
            raise EngineError(f"Could not reach ElevenLabs: {e}") from e

    def enroll(self, sample: Path, label: str) -> str:
        edge = uuid.uuid4().hex
        body = (f'--{edge}\r\nContent-Disposition: form-data; name="name"\r\n\r\n{label}\r\n'
                f'--{edge}\r\nContent-Disposition: form-data; name="files"; filename="sample.wav"\r\n'
                "Content-Type: audio/wav\r\n\r\n").encode() + sample.read_bytes() + f"\r\n--{edge}--\r\n".encode()
        made = json.loads(self._call("POST", "/voices/add", body, f"multipart/form-data; boundary={edge}"))
        if made.get("requires_verification"):
            self.delete(made["voice_id"])
            raise EngineError("ElevenLabs wants this voice verified first, because it matches a protected voice in its library.")
        return made["voice_id"]

    def speak(self, voice_id: str, text: str, out: Path) -> None:
        body = json.dumps({"text": text, "model_id": self.model}).encode()
        out.write_bytes(self._call("POST", f"/text-to-speech/{voice_id}?output_format=mp3_44100_128", body))

    def delete(self, voice_id: str) -> None:
        self._call("DELETE", f"/voices/{voice_id}")


class Chatterbox:
    """Open source (MIT) cloning on your own machine. No per-minute fee; output carries an inaudible watermark."""

    name = "chatterbox"

    def __init__(self, voices: Path):
        self.voices, self._model, self._ready = voices, None, None
        voices.mkdir(parents=True, exist_ok=True)

    def enroll(self, sample: Path, label: str) -> str:
        voice_id = uuid.uuid4().hex
        shutil.copy(sample, self.voices / f"{voice_id}.wav")
        return voice_id

    def speak(self, voice_id: str, text: str, out: Path) -> None:
        import soundfile as sf

        if self._model is None:
            import torch
            from chatterbox.tts_turbo import ChatterboxTurboTTS

            self._model = ChatterboxTurboTTS.from_pretrained("cuda" if torch.cuda.is_available() else "cpu")
        if self._ready != voice_id:
            self._model.prepare_conditionals(str(self.voices / f"{voice_id}.wav"))
            self._ready = voice_id
        sf.write(out, self._model.generate(text).squeeze().numpy(), self._model.sr, format="WAV")

    def delete(self, voice_id: str) -> None:
        (self.voices / f"{voice_id}.wav").unlink(missing_ok=True)
        self._ready = None


def pick_engine(data: Path) -> Engine:
    choice = os.getenv("PHONEBOT_ENGINE") or ("elevenlabs" if os.getenv("ELEVENLABS_API_KEY") else "chatterbox")
    if choice == "elevenlabs":
        return ElevenLabs()
    if choice == "chatterbox":
        return Chatterbox(data / "voices")
    raise RuntimeError(f"Unknown PHONEBOT_ENGINE {choice!r}")


def render_pack(engine: Engine, voice_id: str, lines: dict[str, str], outdir: Path, tries: int = 4) -> tuple[dict, list]:
    """Render each line as 8 kHz mu-law WAV (what the phone network carries).

    Cloned speech sometimes garbles a word, so each line is transcribed and redone if it came out wrong.
    Returns the file for each line, and the lines that still need a person to listen to them.
    """
    outdir.mkdir(parents=True, exist_ok=True)
    pack, review, done = {}, [], {}
    for key, text in lines.items():
        name = hashlib.sha256(f"{engine.name}|{voice_id}|{text}".encode()).hexdigest()[:32] + ".wav"
        pack[key] = name
        if name not in done:
            with tempfile.TemporaryDirectory() as tmp:
                raw, out = Path(tmp, "raw"), Path(tmp, "out.wav")
                for _ in range(tries):
                    engine.speak(voice_id, text, raw)
                    _ffmpeg("-i", str(raw), "-af", "loudnorm=I=-18:TP=-2", "-ac", "1", "-ar", "8000", "-c:a", "pcm_mulaw", str(out))
                    heard = hear(out)
                    done[name] = heard is not None and said_right(text, heard)
                    if done[name] or heard is None:
                        break
                shutil.move(out, outdir / name)
        if not done[name]:
            review.append(key)
    return pack, review
