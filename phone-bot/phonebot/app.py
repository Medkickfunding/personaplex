"""Web app: voice setup page, and the webhooks Twilio calls when someone phones the business."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import tempfile
import threading
from pathlib import Path
from urllib.parse import parse_qsl
from xml.sax.saxutils import escape

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

from .brain import reply
from .store import Store
from .voice import Engine, EngineError, VoiceError, pick_engine, rest

MAX_UPLOAD = 25 * 1024 * 1024
WEB = Path(__file__).parent.parent / "web"


def twilio_signature(token: str, url: str, params: dict[str, str]) -> str:
    msg = url + "".join(k + params[k] for k in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), msg.encode(), hashlib.sha1).digest()).decode()


def settings() -> tuple[Path, str, str, str]:
    """Read the environment, and refuse to start with a message that says what to fix."""
    env = {k: os.getenv(k, "").strip() for k in ("PHONEBOT_ADMIN_TOKEN", "TWILIO_AUTH_TOKEN", "PUBLIC_BASE_URL")}
    if not env["PUBLIC_BASE_URL"] and os.getenv("RAILWAY_PUBLIC_DOMAIN"):
        env["PUBLIC_BASE_URL"] = "https://" + os.environ["RAILWAY_PUBLIC_DOMAIN"]
    missing = [k for k, v in env.items() if not v]
    if missing:
        raise RuntimeError("Missing settings: " + ", ".join(missing))
    disk = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
    data = Path(os.getenv("PHONEBOT_DATA") or disk or "data")
    if os.getenv("RAILWAY_ENVIRONMENT_ID") and not (disk and data.resolve().is_relative_to(disk)):
        raise RuntimeError(f"Attach a Railway volume mounted at {data}, or voices and messages are lost on every deploy.")
    return data, env["PHONEBOT_ADMIN_TOKEN"], env["TWILIO_AUTH_TOKEN"], env["PUBLIC_BASE_URL"].rstrip("/")


def create_app(store: Store | None = None, engine: Engine | None = None) -> FastAPI:
    data, admin, twilio, base = settings()
    store = store or Store(data)
    engine = engine or pick_engine(data)
    cloning = threading.Lock()  # the local model handles one voice at a time
    app = FastAPI(title="Phone bot")

    def staff(authorization: str = Header("")):
        if not hmac.compare_digest(authorization.encode(), f"Bearer {admin}".encode()):
            raise HTTPException(401, "Wrong or missing setup password.")

    async def caller(request: Request) -> dict[str, str]:
        """Accept only requests Twilio signed for this exact URL."""
        params = dict(parse_qsl((await request.body()).decode(), keep_blank_values=True))
        url = base + request.url.path + (f"?{request.url.query}" if request.url.query else "")
        if not hmac.compare_digest(twilio_signature(twilio, url, params).encode(),
                                   request.headers.get("x-twilio-signature", "").encode()):
            raise HTTPException(403, "Bad signature")
        return params

    def bot(slug: str):
        try:
            return store.load(slug)
        except KeyError:
            raise HTTPException(404, "No phone bot with that name.") from None

    @app.get("/health")
    def health():
        return {"ok": True}

    # ---- setup ----
    @app.get("/")
    def home():
        return FileResponse(WEB / "index.html")

    @app.get("/recorder.js")
    def recorder():
        return FileResponse(WEB / "recorder.js", media_type="text/javascript")

    @app.get("/example.json")
    def example():
        return FileResponse(WEB.parent / "examples" / "harbor-street-bakery.json")

    @app.post("/api/bots", dependencies=[Depends(staff)])
    def setup(business: str = Form(), agreed_by: str = Form(), recording: UploadFile = File()):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp, "upload")
            blob = recording.file.read(MAX_UPLOAD + 1)
            if len(blob) > MAX_UPLOAD:
                raise HTTPException(413, "That file is over 25 MB. A 60 second recording is plenty.")
            raw.write_bytes(blob)
            try:
                with cloning:
                    made = store.setup(engine, json.loads(business), raw, agreed_by)
            except (VoiceError, ValueError, TypeError, AttributeError) as e:
                raise HTTPException(422, str(e)) from e
            except EngineError as e:
                raise HTTPException(502, str(e)) from e
            finally:
                rest()
        slug = made["business"]["slug"]
        return {"slug": slug, "voice": made["voice"], "review": made["review"], "webhook": f"{base}/voice/{slug}/incoming",
                "greeting": f"/audio/{slug}/{made['pack']['greeting']}"}

    @app.post("/api/bots/{slug}/try", dependencies=[Depends(staff)])
    def try_it(slug: str, said: str = Form(), misses: int = Form(0)):
        """Type a caller's question and hear the answer, without a phone call."""
        b, d = bot(slug)
        r = reply(b, said, misses)
        keys = r.lines or ["transfer"]
        return {"action": r.action, "lines": keys, "audio": [f"/audio/{slug}/{d['pack'][k]}" for k in keys]}

    @app.delete("/api/bots/{slug}", dependencies=[Depends(staff)])
    def remove(slug: str):
        bot(slug)
        store.delete(engine, slug)
        return {"deleted": slug}

    # ---- calls ----
    @app.get("/audio/{slug}/{name}")
    def audio(slug: str, name: str):
        _, d = bot(slug)
        if name not in d["pack"].values():
            raise HTTPException(404)
        return FileResponse(store.dir(slug) / "audio" / name, media_type="audio/wav",
                            headers={"Cache-Control": "public, max-age=31536000, immutable"})

    def twiml(*parts: str) -> Response:
        return Response('<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(parts) + "</Response>",
                        media_type="application/xml")

    def play(slug, d, *keys):
        return "".join(f"<Play>{base}/audio/{slug}/{d['pack'][k]}</Play>" for k in keys)

    def listen(slug, d, keys, misses=0):
        url = escape(f"{base}/voice/{slug}/heard?misses={misses}")
        return (f'<Gather input="speech" action="{url}" method="POST" speechTimeout="auto" actionOnEmptyResult="true">'
                + play(slug, d, *keys) + "</Gather>")

    def take_message(slug, d):
        return (play(slug, d, "message")
                + f'<Record action="{base}/voice/{slug}/message" method="POST" maxLength="120" playBeep="true"/>')

    @app.post("/voice/{slug}/incoming")
    def incoming(slug: str, _: dict = Depends(caller)):
        _, d = bot(slug)
        return twiml(listen(slug, d, ["greeting"]))

    @app.post("/voice/{slug}/heard")
    def heard(slug: str, misses: int = 0, p: dict = Depends(caller)):
        b, d = bot(slug)
        r = reply(b, p.get("SpeechResult", ""), misses)
        if r.action == "hangup":
            return twiml(play(slug, d, *r.lines), "<Hangup/>")
        if r.action == "transfer":
            if not b.is_open():
                return twiml(take_message(slug, d))
            return twiml(play(slug, d, "transfer"),
                         f'<Dial timeout="20" action="{base}/voice/{slug}/after-dial" method="POST">'
                         f"<Number>{escape(b.owner_phone)}</Number></Dial>")
        return twiml(listen(slug, d, r.lines, misses + 1 if r.lines == ["reprompt"] else 0))

    @app.post("/voice/{slug}/after-dial")
    def after_dial(slug: str, p: dict = Depends(caller)):
        _, d = bot(slug)
        if p.get("DialCallStatus") == "completed":
            return twiml("<Hangup/>")
        return twiml(take_message(slug, d))

    @app.post("/voice/{slug}/message")
    def message(slug: str, p: dict = Depends(caller)):
        _, d = bot(slug)
        store.add_message(slug, {k: p.get(k, "") for k in ("CallSid", "From", "RecordingUrl", "RecordingDuration")})
        return twiml(play(slug, d, "message_saved"), "<Hangup/>")

    return app
