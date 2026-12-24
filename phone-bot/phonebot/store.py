"""One folder per business under the data directory: profile, consent record, voice, audio."""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

from .business import SLUG, Business, lines
from .voice import CONSENT_LINE, Engine, VoiceError, consent_heard, prepare_sample, render_pack


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def dir(self, slug: str) -> Path:
        if not SLUG.fullmatch(slug):
            raise KeyError(slug)
        return self.root / "businesses" / slug

    def _write(self, path: Path, value) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, indent=2))
        os.replace(tmp, path)

    def load(self, slug: str) -> tuple[Business, dict]:
        try:
            d = json.loads((self.dir(slug) / "bot.json").read_text())
        except FileNotFoundError:
            raise KeyError(slug) from None
        return Business.from_dict(d["business"]), d

    def setup(self, engine: Engine, business: dict, recording: Path, agreed_by: str) -> dict:
        """The whole pipeline: check the recording and consent, clone, render, then go live."""
        b = Business.from_dict(business)
        if not agreed_by.strip():
            raise VoiceError("The owner must agree to having their voice copied, and give their name.")
        home = self.dir(b.slug)
        home.mkdir(parents=True, exist_ok=True)
        sample = home / "sample.new.wav"
        try:
            seconds = prepare_sample(recording, sample)
            heard = consent_heard(sample)
            if heard is False:
                raise VoiceError(f'We could not hear the consent sentence. Please read it aloud: "{CONSENT_LINE}"')
            old = self.load(b.slug)[1]["voice"] if (home / "bot.json").exists() else None
            voice_id = engine.enroll(sample, f"{b.name} ({b.slug})")
            try:
                pack, review = render_pack(engine, voice_id, lines(b), home / "audio")
            except Exception:
                engine.delete(voice_id)
                raise
        finally:
            sample.unlink(missing_ok=True)
        bot = {
            "business": business,
            "voice": {"engine": engine.name, "id": voice_id, "seconds": round(seconds, 1)},
            "consent": {"agreed_by": agreed_by.strip(), "sentence_heard": heard,
                        "at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
            "pack": pack,
            "review": review,
        }
        self._write(home / "bot.json", bot)
        for f in (home / "audio").iterdir():
            if f.name not in pack.values():
                f.unlink()
        if old and old["engine"] == engine.name:
            engine.delete(old["id"])
        return bot

    def add_message(self, slug: str, message: dict) -> None:
        with (self.dir(slug) / "messages.jsonl").open("a") as f:
            f.write(json.dumps(message) + "\n")

    def delete(self, engine: Engine, slug: str) -> None:
        """Owner withdraws consent: remove the cloned voice and everything made with it."""
        _, bot = self.load(slug)
        if bot["voice"]["engine"] != engine.name:
            raise RuntimeError(f"This voice was made with {bot['voice']['engine']}; set PHONEBOT_ENGINE to that first.")
        engine.delete(bot["voice"]["id"])
        shutil.rmtree(self.dir(slug))
