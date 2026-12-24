"""Business profile and every sentence the bot can say.

All lines are fixed at setup, so they can be rendered once in the cloned voice and
played back instantly on a call. The bot never invents a fact: it only says what is here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
PHONE = re.compile(r"\+[1-9]\d{7,14}")
TIME = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


@dataclass
class Business:
    slug: str
    name: str
    owner: str
    owner_phone: str  # E.164, where calls are routed
    timezone: str
    address: str  # written the way it should be spoken
    services: str
    hours: dict[str, list[str] | None]  # {"monday": ["09:00", "17:00"], "sunday": None}
    faqs: list[dict] = field(default_factory=list)  # {"keywords": [...], "answer": "..."}

    @classmethod
    def from_dict(cls, d: dict) -> "Business":
        fields = cls.__dataclass_fields__
        missing = [k for k in fields if k != "faqs" and not d.get(k)]
        if missing:
            raise ValueError("Missing: " + ", ".join(missing))
        b = cls(**{k: d[k] for k in fields if k in d})
        if not SLUG.fullmatch(b.slug) or len(b.slug) > 60:
            raise ValueError("slug must be lowercase letters, digits and hyphens")
        if not PHONE.fullmatch(b.owner_phone):
            raise ValueError("owner_phone must look like +16175550123")
        try:
            ZoneInfo(b.timezone)
        except Exception as e:
            raise ValueError(f"Unknown timezone {b.timezone!r}") from e
        if set(b.hours) != set(DAYS):
            raise ValueError("hours needs all seven days (use null for closed)")
        for day, span in b.hours.items():
            if span is None:
                continue
            if len(span) != 2 or not all(TIME.fullmatch(t) for t in span) or span[0] >= span[1]:
                raise ValueError(f"hours for {day} must be [\"09:00\", \"17:00\"], opening before closing")
        for f in b.faqs:
            if not f.get("answer") or not f.get("keywords"):
                raise ValueError("each FAQ needs keywords and an answer")
        return b

    def now(self) -> datetime:
        return datetime.now(ZoneInfo(self.timezone))

    def is_open(self, at: datetime | None = None) -> bool:
        at = at or self.now()
        span = self.hours[DAYS[at.weekday()]]
        return bool(span) and span[0] <= at.strftime("%H:%M") < span[1]


_NUM = ("twelve one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
_TENS = {2: "twenty", 3: "thirty", 4: "forty", 5: "fifty"}


def spoken_time(t: str) -> str:
    h, m = map(int, t.split(":"))
    if (h, m) == (12, 0):
        return "noon"
    part = "in the morning" if h < 12 else "in the afternoon" if h < 17 else "in the evening"
    minutes = ("" if m == 0 else f" oh {_NUM[m]}" if m < 10 else f" {_NUM[m]}" if m < 20
               else f" {_TENS[m // 10]}" + (f" {_NUM[m % 10]}" if m % 10 else ""))
    return f"{_NUM[h % 12]}{minutes} {part}"


def spoken_hours(hours: dict) -> str:
    """Group consecutive days that share hours: 'Tuesday through Friday, from ...'."""
    groups: list[tuple[list[str], list[str] | None]] = []
    for d in DAYS:
        if groups and groups[-1][1] == hours[d]:
            groups[-1][0].append(d)
        else:
            groups.append(([d], hours[d]))

    def days(g):
        g = [x.capitalize() for x in g]
        return g[0] if len(g) == 1 else " and ".join(g) if len(g) == 2 else f"{g[0]} through {g[-1]}"

    opened = [f"{days(g)}, from {spoken_time(s[0])} until {spoken_time(s[1])}" for g, s in groups if s]
    closed = [days(g) for g, s in groups if not s]
    text = "We're open " + ". ".join(opened) + "." if opened else "We're closed at the moment."
    if opened and closed:
        text += " We're closed " + " and ".join(closed) + "."
    return text


def lines(b: Business) -> dict[str, str]:
    """Every line, keyed by name. This is what gets rendered in the owner's voice."""
    out = {
        "greeting": f"Thanks for calling {b.name}. This is an A.I. assistant, speaking in {b.owner}'s voice. How can I help?",
        "hours": spoken_hours(b.hours),
        "services": b.services,
        "location": f"You'll find us at {b.address}.",
        "more": "Is there anything else I can help with?",
        "reprompt": "Sorry, I didn't catch that. You can ask about our hours, our services, or where we are. Or say, talk to someone.",
        "transfer": f"Sure, let me get {b.owner} for you. One moment.",
        "message": f"{b.owner} can't come to the phone right now. Please leave your name, your number and a short message after the beep.",
        "message_saved": f"Got it. {b.owner} will get your message. Goodbye!",
        "emergency": "If this is an emergency, please hang up and dial nine one one.",
        "goodbye": "Thanks for calling. Have a great day!",
    }
    for d in DAYS:
        span, day = b.hours[d], d.capitalize()
        if span:
            out[f"open_{d}"] = f"Yes, we're open right now, until {spoken_time(span[1])}."
            out[f"later_{d}"] = f"Not right now. {day} hours are from {spoken_time(span[0])} until {spoken_time(span[1])}."
        else:
            out[f"later_{d}"] = f"No, we're closed on {day}s."
    for i, f in enumerate(b.faqs):
        out[f"faq_{i}"] = f["answer"]
    return out
