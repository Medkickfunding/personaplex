# AI phone bot in the owner's voice

Answers a small business's calls in the owner's own cloned voice: hours, "are you open now", services, location and
custom questions. It sends the caller to the owner when they ask for a person or the bot misses twice, and takes a
message when the owner doesn't pick up or the shop is closed.

This is separate from the PersonaPlex model code in the rest of this fork.

## How it works

1. **Record.** The owner reads a short script, including a sentence agreeing to the voice copy (20 to 60 seconds).
2. **Check.** Clips that are too short, too quiet or distorted are refused. If `faster-whisper` is installed, the consent
   sentence must be heard in the recording.
3. **Clone.** ElevenLabs or Chatterbox makes the voice.
4. **Render.** Every sentence the bot can say is spoken once and saved as phone audio. Calls play these files, so there is
   no wait and no voice cost per call, and the bot can't state anything that isn't in the business profile. With
   `faster-whisper` installed, each line is transcribed and redone if a number, day or time came out wrong. Lines that
   still can't be confirmed are listed for you to listen to.
5. **Answer.** Twilio turns the caller's speech into text, `brain.py` picks the lines, and Twilio plays them.

Changing the hours or an answer means running setup again.

## Run it

Needs Python 3.11 and `ffmpeg`.

```bash
cd phone-bot
pip install -r requirements.txt
export PHONEBOT_ADMIN_TOKEN=...        # password for the setup page
export TWILIO_AUTH_TOKEN=...           # Twilio console; used to reject fake calls
export PUBLIC_BASE_URL=https://...     # the public address of this server
export ELEVENLABS_API_KEY=...          # leave out to use Chatterbox on this machine
uvicorn --factory phonebot.app:create_app --port 8000
```

To host it on Railway with ElevenLabs, follow [RAILWAY.md](RAILWAY.md). The `Dockerfile` there leaves out PyTorch and Chatterbox.

Open the address, record, and create the voice. Then paste the webhook it shows into the Twilio number's
"A call comes in" setting (POST).

| Setting | Meaning |
|---|---|
| `PHONEBOT_ENGINE` | `elevenlabs` or `chatterbox`. Default: ElevenLabs when its key is set. |
| `PHONEBOT_DATA` | Where voices, audio and messages are kept. Use a persistent disk. Default `data`. |
| `PHONEBOT_LISTENER` | Folder or name of the `faster-whisper` model. Default `base.en`. The Docker image has it built in. |
| `ELEVENLABS_MODEL` | Default `eleven_flash_v2_5`. |

`setuptools<81` in the requirements is needed: Chatterbox's watermark library fails to load without it.

## From Site Pitch Studio

A client saved with a voice has a `voice` field: `{assetId, seconds, agreedBy, agreedAt}`. The asset is a JSON file holding
the WAV recording.

1. Save the asset outside any git repo, for example `/tmp/voice.json`.
2. Write a business file like `examples/harbor-street-bakery.json` from the client's Google listing. Write the address
   and services the way they should be spoken. Leave out anything the listing doesn't say.
3. Run:

```bash
PHONEBOT_DATA=/path/to/data python -m phonebot.enroll business.json /tmp/voice.json --agreed-by "Owner Name"
```

4. Delete the saved recording. Never commit it.

## Which cloning engine

| | ElevenLabs | Chatterbox Turbo | PersonaPlex |
|---|---|---|---|
| What it is | Hosted service | Open source, MIT code | Open weights, full conversation model |
| Needs | API key on a plan with instant cloning | Any computer; no GPU required for this design | An NVIDIA GPU server |
| Cost | Credits, spent once per setup | None beyond the machine | GPU running whenever calls may arrive |
| Sticks to the business facts | Yes, fixed lines | Yes, fixed lines | Not guaranteed; it improvises |
| Status here | Written, not yet run against the live service | Run end to end | Not run |

**PersonaPlex** listens and talks at the same time, so it could make calls feel more natural later. It takes a voice sample
and a text role, which suits this job. It is not the engine today because it needs a GPU, its weights sit behind a license
you must accept on Hugging Face, and it can say things that aren't true about a business.

## Consent and safety

- Only clone the voice of the person who recorded it, with their agreement. The name, time and whether the sentence was
  heard are stored in `bot.json`.
- The greeting tells callers they are talking to an A.I. assistant. Keep that line.
- `DELETE /api/bots/{slug}` (with the setup password) removes the voice and everything made with it.
- This answers calls only. AI voices on outgoing calls fall under US robocall consent rules; don't add outbound calling
  without legal advice.

## Tests

```bash
python -m pytest
```
