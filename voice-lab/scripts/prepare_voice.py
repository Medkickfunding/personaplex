"""Turn any voice recording (MP3, M4A, WAV, ...) into a PersonaPlex voice prompt.

Makes a 24 kHz mono WAV of about 10 seconds of clean, continuous speech,
cut at natural pauses, with loudness evened out.

Usage:
    python prepare_voice.py my_recording.m4a my_voice.wav [--seconds 10]

Needs ffmpeg (already on Kaggle and Colab).
"""
import argparse
import re
import subprocess


def speech_spans(path, noise_db=-35, min_pause=0.4):
    """Return (start, end) spans of speech between pauses, in seconds."""
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", path, "-af",
         f"silencedetect=noise={noise_db}dB:d={min_pause}", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    dur = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out)
    total = int(dur.group(1)) * 3600 + int(dur.group(2)) * 60 + float(dur.group(3))
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", out)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", out)]
    edges = [0.0]
    for s, e in zip(starts, ends + [total]):
        edges += [s, e]
    edges.append(total)
    spans = [(edges[i], edges[i + 1]) for i in range(0, len(edges) - 1, 2)]
    return [(a, b) for a, b in spans if b - a > 0.3], total


def best_window(spans, target):
    """Pick the run of back-to-back speech spans closest to `target` seconds
    with the least pause time inside it."""
    best = None
    for i in range(len(spans)):
        for j in range(i, len(spans)):
            start, end = spans[i][0], spans[j][1]
            length = end - start
            if length > target * 1.4:
                break
            speech = sum(b - a for a, b in spans[i:j + 1])
            score = abs(length - target) + 2 * (length - speech)
            if best is None or score < best[0]:
                best = (score, start, end)
    return best[1], best[2]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--seconds", type=float, default=10.0)
    a = p.parse_args()
    spans, total = speech_spans(a.src)
    start, end = best_window(spans, a.seconds) if spans else (0.0, min(total, a.seconds))
    start, end = max(0.0, start - 0.15), min(total, end + 0.15)
    length = end - start
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-ss", f"{start:.2f}", "-to", f"{end:.2f}", "-i", a.src, "-af",
         f"highpass=f=70,afade=t=in:d=0.05,afade=t=out:st={length - 0.1:.2f}:d=0.1,"
         "loudnorm=I=-24:TP=-2:LRA=11",
         "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", a.dst], check=True)
    print(f"Saved {a.dst}: {length:.1f} s taken from {start:.1f}s to {end:.1f}s of {total:.1f}s")


if __name__ == "__main__":
    main()
