"""Decide what to say. Plain keyword rules: predictable, free, and they cannot make things up."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from .business import DAYS, Business


@dataclass
class Reply:
    lines: list[str]  # keys from business.lines()
    action: str = "listen"  # listen | transfer | hangup


def _has(text: str, *phrases: str) -> bool:
    return any(re.search(rf"\b{re.escape(p.lower())}\b", text) for p in phrases)


def reply(b: Business, said: str, misses: int = 0, at: datetime | None = None) -> Reply:
    """`misses` counts turns in a row the bot did not understand; the second one goes to a person."""
    t = re.sub(r"[^\w\s']", " ", said.lower().replace("’", "'"))
    t = re.sub(r"\s+", " ", t).strip()
    at = at or b.now()

    if _has(t, "emergency", "911", "ambulance", "heart attack", "can't breathe", "on fire"):
        return Reply(["emergency"], "hangup")
    if _has(t, "talk to", "speak to", "speak with", "talk with", "real person", "human", "someone", "somebody",
            "manager", "owner", "representative", "operator", "complaint", "refund", b.owner):
        return Reply([], "transfer")

    # The business's own answers beat the general ones. Longest keyword match wins.
    hits = [(len(k), i) for i, f in enumerate(b.faqs) for k in f["keywords"] if _has(t, k)]
    if hits:
        return Reply([f"faq_{max(hits)[1]}", "more"])

    found = []
    day = DAYS[at.weekday()]
    asks_now = _has(t, "open now", "open right now", "open today", "still open", "closed now", "closed today", "are you open")
    names_other_day = _has(t, "tomorrow", "weekend", "weekends", *DAYS, *(d + "s" for d in DAYS))
    if asks_now and not names_other_day:
        found.append(f"open_{day}" if b.is_open(at) else f"later_{day}")
    elif names_other_day and _has(t, "open", "close", "closed") or _has(
            t, "hours", "what time", "open", "close", "closing", "opening", "how late", "how early"):
        found.append("hours")
    if _has(t, "where", "address", "location", "located", "directions", "find you", "parking"):
        found.append("location")
    if _has(t, "services", "service", "offer", "sell", "do you do", "do you have", "menu", "what do you"):
        found.append("services")
    if found:
        return Reply([*found, "more"])

    if _has(t, "bye", "goodbye", "that's all", "that's it", "no thanks", "no thank you", "nothing else", "i'm good") or t in {
            "no", "nope", "thanks", "thank you", "no that's it"}:
        return Reply(["goodbye"], "hangup")
    return Reply([], "transfer") if misses >= 1 else Reply(["reprompt"])
