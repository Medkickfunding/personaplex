"""Build a test 'caller' WAV from a script, so PersonaPlex has someone to answer.

Script format, one line each:
    SAY: Hi, are you open on Sunday?
    WAIT: 6        (seconds of silence for PersonaPlex to answer)

Usage:
    python make_caller_audio.py script.txt out.wav --piper-model en_US-ryan-medium.onnx

Uses Piper, a free open-source text-to-speech that runs on the machine.
"""
import argparse
import subprocess
import sys
import tempfile
import wave

import numpy as np

SR = 24000


def piper_say(text, model):
    with tempfile.NamedTemporaryFile(suffix=".wav") as raw:
        subprocess.run([sys.executable, "-m", "piper", "-m", model, "-f", raw.name],
                       input=text.encode(), check=True, capture_output=True)
        res = raw.name + ".24k.wav"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", raw.name,
                        "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", res], check=True)
    with wave.open(res) as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("script")
    p.add_argument("out")
    p.add_argument("--piper-model", required=True)
    a = p.parse_args()
    parts = []
    for line in open(a.script, encoding="utf-8"):
        line = line.strip()
        if line.upper().startswith("SAY:"):
            parts.append(piper_say(line[4:].strip(), a.piper_model))
        elif line.upper().startswith("WAIT:"):
            parts.append(np.zeros(int(float(line[5:]) * SR), dtype=np.int16))
    audio = np.concatenate(parts)
    with wave.open(a.out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(audio.tobytes())
    print(f"Saved {a.out}: {len(audio) / SR:.1f} s")


if __name__ == "__main__":
    main()
