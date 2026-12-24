import json, subprocess
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from phonebot import store as store_mod, voice
from phonebot.app import create_app, settings, twilio_signature
from phonebot.brain import reply
from phonebot.business import Business, lines, spoken_hours, spoken_time
from phonebot.store import Store

RAW = json.loads((Path(__file__).parent.parent / "examples/harbor-street-bakery.json").read_text())
B = Business.from_dict(RAW)
TUE_10 = datetime(2026, 12, 22, 10)
TUE_18 = datetime(2026, 12, 22, 18)
MON_10 = datetime(2026, 12, 21, 10)


def tone(path, seconds=25, volume=0.3):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=220:d={seconds}",
                    "-af", f"volume={volume}", str(path)], check=True)
    return path


class FakeEngine:
    name = "fake"
    def __init__(self): self.voices, self.spoken, self.fail = [], [], False
    def enroll(self, sample, label): self.voices.append(f"v{len(self.spoken)}"); return self.voices[-1]
    def speak(self, voice_id, text, out):
        if self.fail: raise RuntimeError("engine down")
        self.spoken.append(text); subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=300:d=0.3", "-f", "wav", str(out)], check=True)
    def delete(self, voice_id): self.voices.remove(voice_id)


@pytest.mark.parametrize("said,at,expect,action", [
    ("What are your hours?", TUE_10, ["hours", "more"], "listen"),
    ("Are you open right now?", TUE_10, ["open_tuesday", "more"], "listen"),
    ("are you still open", TUE_18, ["later_tuesday", "more"], "listen"),
    ("are you open today", MON_10, ["later_monday", "more"], "listen"),
    ("Are you open on Sunday?", TUE_10, ["hours", "more"], "listen"),
    ("Where are you located?", TUE_10, ["location", "more"], "listen"),
    ("what's your address and what time do you close", TUE_10, ["hours", "location", "more"], "listen"),
    ("What do you sell?", TUE_10, ["services", "more"], "listen"),
    ("I'd like to order a birthday cake", TUE_10, ["faq_0", "more"], "listen"),
    ("do you deliver", TUE_10, ["faq_1", "more"], "listen"),
    ("Can I talk to someone?", TUE_10, [], "transfer"),
    ("Is Marcus there", TUE_10, [], "transfer"),
    ("there's an emergency", TUE_10, ["emergency"], "hangup"),
    ("No, that's it, thank you", TUE_10, ["goodbye"], "hangup"),
    ("purple elephants", TUE_10, ["reprompt"], "listen"),
    ("", TUE_10, ["reprompt"], "listen"),
])
def test_understands(said, at, expect, action):
    r = reply(B, said, at=at)
    assert (r.lines, r.action) == (expect, action)
    assert set(r.lines) <= set(lines(B))


def test_second_miss_goes_to_a_person():
    assert reply(B, "purple elephants", misses=1, at=TUE_10).action == "transfer"


def test_spoken_words():
    assert [spoken_time(t) for t in ("07:00", "12:00", "15:30", "18:05", "00:00")] == [
        "seven in the morning", "noon", "three thirty in the afternoon", "six oh five in the evening", "twelve in the morning"]
    assert spoken_time("16:45") == "four forty five in the afternoon"
    assert spoken_hours(B.hours) == ("We're open Tuesday through Saturday, from seven in the morning until three in the afternoon. "
                                     "Sunday, from eight in the morning until noon. We're closed Monday.")
    assert "A.I. assistant" in lines(B)["greeting"]


@pytest.mark.parametrize("change", [{"slug": "../etc"}, {"owner_phone": "555"}, {"timezone": "Mars"}, {"name": ""},
                                    {"hours": {"monday": None}}, {"hours": {**RAW["hours"], "monday": ["17:00", "09:00"]}}])
def test_bad_business_is_refused(change):
    with pytest.raises(ValueError):
        Business.from_dict({**RAW, **change})


def test_recording_checks(tmp_path):
    out = tmp_path / "o.wav"
    assert 24 < voice.prepare_sample(tone(tmp_path / "ok.mp3"), out) < 26
    with pytest.raises(voice.VoiceError, match="at least 20"): voice.prepare_sample(tone(tmp_path / "s.wav", 5), out)
    with pytest.raises(voice.VoiceError, match="quiet"): voice.prepare_sample(tone(tmp_path / "q.wav", volume=0.08), out)
    (tmp_path / "x.mp3").write_text("not audio")
    with pytest.raises(voice.VoiceError, match="could not be read"): voice.prepare_sample(tmp_path / "x.mp3", out)


def test_consent_sentence():
    assert voice.is_consent("Hi, I'm Marcus. " + voice.CONSENT_LINE)
    assert not voice.is_consent("Hi, I'm Marcus and I like bread.")


@pytest.fixture
def site(tmp_path, monkeypatch):
    for k, v in {"PHONEBOT_ADMIN_TOKEN": "pw", "TWILIO_AUTH_TOKEN": "tok", "PUBLIC_BASE_URL": "https://bot.test"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(store_mod, "consent_heard", lambda s: True)
    monkeypatch.setattr(voice, "hear", lambda f: None)
    engine, st = FakeEngine(), Store(tmp_path / "data")
    c = TestClient(create_app(st, engine)); c.engine, c.store, c.tmp = engine, st, tmp_path
    return c


def enroll(c, seconds=25, pw="pw", agreed="Marcus Reed", biz=RAW):
    with tone(c.tmp / "rec.mp3", seconds).open("rb") as f:
        return c.post("/api/bots", headers={"Authorization": f"Bearer {pw}"}, files={"recording": f},
                      data={"business": json.dumps(biz), "agreed_by": agreed})


def ring(c, path, **params):
    sig = twilio_signature("tok", "https://bot.test" + path, params)
    return c.post(path, data=params, headers={"X-Twilio-Signature": sig})


def test_setup_then_call(site, monkeypatch):
    r = enroll(site); assert r.status_code == 200, r.text
    assert r.json()["webhook"] == "https://bot.test/voice/harbor-street-bakery/incoming"
    a = site.get(r.json()["greeting"]); assert a.content[:4] == b"RIFF"
    v = "/voice/harbor-street-bakery"
    x = ring(site, v + "/incoming", CallSid="CA1").text
    assert "<Gather" in x and "misses=0" in x and x.count("<Play>") == 1
    assert ring(site, v + "/heard?misses=0", SpeechResult="where are you").text.count("<Play>") == 2
    assert "misses=1" in ring(site, v + "/heard?misses=0", SpeechResult="blorp").text
    monkeypatch.setattr(Business, "is_open", lambda self, at=None: True)
    assert "<Number>+16175550123</Number>" in ring(site, v + "/heard?misses=1", SpeechResult="blorp").text
    assert "<Record" in ring(site, v + "/after-dial", DialCallStatus="no-answer").text
    assert "<Record" not in ring(site, v + "/after-dial", DialCallStatus="completed").text
    monkeypatch.setattr(Business, "is_open", lambda self, at=None: False)
    x = ring(site, v + "/heard?misses=0", SpeechResult="talk to someone").text
    assert "<Record" in x and "<Dial" not in x
    ring(site, v + "/message", CallSid="CA1", From="+1555", RecordingUrl="https://r", RecordingDuration="9")
    assert "https://r" in (site.store.dir("harbor-street-bakery") / "messages.jsonl").read_text()


def test_strangers_are_refused(site):
    assert enroll(site, pw="nope").status_code == 401
    enroll(site)
    p = "/voice/harbor-street-bakery/incoming"
    assert site.post(p, data={"CallSid": "x"}).status_code == 403
    assert site.post(p, data={"CallSid": "x"}, headers={"X-Twilio-Signature": "é".encode()}).status_code == 403
    assert site.delete("/api/bots/harbor-street-bakery").status_code == 401
    assert site.get("/audio/harbor-street-bakery/..%2Fbot.json").status_code == 404


def test_owner_must_agree(site, monkeypatch):
    assert enroll(site, agreed="  ").status_code == 422
    monkeypatch.setattr(store_mod, "consent_heard", lambda s: False)
    r = enroll(site); assert r.status_code == 422 and "consent sentence" in r.json()["detail"]
    assert site.engine.voices == []


def test_rerecord_replaces_and_failure_keeps_old(site):
    enroll(site); first = site.store.load("harbor-street-bakery")[1]["voice"]["id"]
    enroll(site); second = site.store.load("harbor-street-bakery")[1]["voice"]["id"]
    assert first != second and site.engine.voices == [second]
    site.engine.fail = True
    with pytest.raises(RuntimeError): enroll(site)
    assert site.engine.voices == [second] and site.store.load("harbor-street-bakery")[1]["voice"]["id"] == second


def test_delete_removes_voice(site):
    enroll(site)
    assert site.delete("/api/bots/harbor-street-bakery", headers={"Authorization": "Bearer pw"}).status_code == 200
    assert site.engine.voices == [] and not site.store.dir("harbor-street-bakery").exists()


def test_elevenlabs_requests(tmp_path, monkeypatch):
    calls = []
    e = voice.ElevenLabs("k")
    monkeypatch.setattr(e, "_call", lambda m, p, b=None, c="": calls.append((m, p, b, c)) or b'{"voice_id": "abc"}')
    (tmp_path / "s.wav").write_bytes(b"RIFFxx")
    assert e.enroll(tmp_path / "s.wav", "Bakery") == "abc"
    m, p, body, ctype = calls[0]
    assert (m, p) == ("POST", "/voices/add") and b'name="files"' in body and b"RIFFxx" in body and "boundary=" in ctype
    e.speak("abc", "Hi", tmp_path / "o"); assert calls[1][1].startswith("/text-to-speech/abc?")


def test_studio_recording_unpacks(tmp_path):
    from phonebot.enroll import unpack
    (tmp_path / "v.json").write_text('{"format":"wav","base64":"UklGRg=="}')
    assert unpack(tmp_path / "v.json", tmp_path / "o.wav").read_bytes() == b"RIFF"


@pytest.mark.parametrize("wanted,heard,ok", [
    ("Sunday, from eight in the morning until noon.", "Sunday, for made in the morning until noon.", False),
    ("Sunday, from eight in the morning until noon.", "Sunday from 8 in the morning until noon", True),
    ("until four forty five in the afternoon", "until 4:45 in the afternoon.", True),
    ("until six oh five in the evening", "Until 6.05 in the evening", True),
    ("until three in the afternoon", "until 4 in the afternoon", False),
    ("please hang up and dial nine one one.", "Please hang up and dial 911.", True),
    ("Yes, we're open right now, until noon.", "Yes, we're closed right now, until noon.", False),
    ("You'll find us at forty two Harbor Street.", "You'll find us at 42 Harbour Street.", True),
])
def test_said_right(wanted, heard, ok):
    assert voice.said_right(wanted, heard) is ok


def test_garbled_line_is_redone_then_flagged(tmp_path, monkeypatch):
    heard = iter(["open until 9", "open until 5", "junk", "junk"])
    monkeypatch.setattr(voice, "hear", lambda f: next(heard))
    e = FakeEngine()
    pack, review = voice.render_pack(e, "v", {"a": "open until five", "b": "open until six"}, tmp_path, tries=2)
    assert review == ["b"] and len(e.spoken) == 4 and all((tmp_path / f).exists() for f in pack.values())


def test_settings_say_what_is_missing(monkeypatch):
    for k in ("PHONEBOT_ADMIN_TOKEN", "TWILIO_AUTH_TOKEN", "PUBLIC_BASE_URL", "PHONEBOT_DATA"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "tok")
    with pytest.raises(RuntimeError, match="PHONEBOT_ADMIN_TOKEN, PUBLIC_BASE_URL"): settings()
    monkeypatch.setenv("PHONEBOT_ADMIN_TOKEN", "pw")
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "bot.up.railway.app")
    assert settings()[3] == "https://bot.up.railway.app"


def test_railway_needs_a_disk(monkeypatch):
    for k, v in {"PHONEBOT_ADMIN_TOKEN": "pw", "TWILIO_AUTH_TOKEN": "tok", "PUBLIC_BASE_URL": "https://b.test",
                 "RAILWAY_ENVIRONMENT_ID": "e", "PHONEBOT_DATA": "/data"}.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(RuntimeError, match="volume"): settings()
    monkeypatch.setenv("RAILWAY_VOLUME_MOUNT_PATH", "/other")
    with pytest.raises(RuntimeError, match="volume"): settings()
    monkeypatch.setenv("RAILWAY_VOLUME_MOUNT_PATH", "/data")
    assert settings()[0] == Path("/data")


def test_health_and_service_errors_reach_the_page(site, monkeypatch):
    assert site.get("/health").status_code == 200
    def refuse(*a): raise voice.EngineError("ElevenLabs returned 401: bad key")
    monkeypatch.setattr(site.engine, "enroll", refuse)
    r = enroll(site); assert r.status_code == 502 and "401" in r.json()["detail"]


def test_voice_needing_verification_is_removed(tmp_path, monkeypatch):
    calls, e = [], voice.ElevenLabs("k")
    monkeypatch.setattr(e, "_call", lambda m, p, *a: calls.append((m, p)) or b'{"voice_id": "abc", "requires_verification": true}')
    (tmp_path / "s.wav").write_bytes(b"RIFF")
    with pytest.raises(voice.EngineError, match="verified"): e.enroll(tmp_path / "s.wav", "x")
    assert calls[-1] == ("DELETE", "/voices/abc")
