# First real call: checklist

The server runs on Railway, ElevenLabs copies the voice, and Twilio provides the phone number. Never put a key in this
repo, which is public. Keys go only in Railway's Variables tab.

1. **ElevenLabs.** Create an account and choose the **Starter** plan, the cheapest with instant voice cloning. Create an API
   key that may use text to speech and create and delete voices. Copy it.
2. **Twilio.** Create an account, upgrade it from trial, and buy one US **local** number with Voice. Copy the account's
   **Auth Token** from the "API keys & auth tokens" page.
3. **Railway service.** On the Hobby plan, create a project from the GitHub repo `Medkickfunding/personaplex`, then set these before the first deploy:
   - Branch: `claude/website-builder-t_xscdz-0fVTgT`, or `main` once the pull request is merged
   - Root directory: `/phone-bot`
   - Config file path: `/phone-bot/railway.toml`
   - Volume: mounted at `/data`
   - Public domain: generate one, target port `8000`
4. **Paste the keys** into that service's Variables tab, then deploy:

   | Variable | Value |
   |---|---|
   | `ELEVENLABS_API_KEY` | the key from step 1 |
   | `TWILIO_AUTH_TOKEN` | the Auth Token from step 2 |
   | `PHONEBOT_ADMIN_TOKEN` | a long password you make up; it opens the setup page |
   | `PORT` | `8000` |

5. **Make the voice.** Open the Railway address. Replace the sample bakery details with the real business, above all
   `owner_phone`, which is where callers are transferred. Read the script aloud for 30 to 60 seconds, enter the password and
   press Create. Listen to any lines it lists.
6. **Connect the number.** Copy the webhook address the page shows, `https://YOUR-ADDRESS/voice/BUSINESS/incoming`. In
   Twilio, open the number, find "A call comes in", choose **Webhook**, paste it, choose **HTTP POST**, and save.
7. **Call the number.** Ask for the hours, the location, and "can I talk to someone". Let the transfer ring out and leave a
   message. Messages are listed in `messages.jsonl` on the disk; listen to them under Recordings in Twilio.

## If something goes wrong

| What you see | Cause |
|---|---|
| Deploy log says "Missing settings" | A variable from step 4 is absent, or no domain was generated in step 3 |
| Deploy log says "Attach a Railway volume" | The volume is missing or not mounted at `/data` |
| Setup page shows "ElevenLabs returned 401" | Wrong key, or the key lacks a permission |
| Twilio says "an application error has occurred" | Usually the wrong Auth Token, or a webhook address that differs from the Railway domain. With a custom domain, set `PUBLIC_BASE_URL` to it |

Keep one replica. Changing a variable redeploys the server; voices and messages stay on the disk.

## Costs

Checked 24 December 2026 through web search of each company's own pages, because the build environment could not open the
pages themselves. Confirm them at checkout. Taxes are extra.

| | Monthly | Per use |
|---|---|---|
| [Twilio](https://www.twilio.com/en-us/voice/pricing/us) local number | $1.15 | $0.0085 per minute answered |
| Twilio speech recognition | | about $0.02 each time the bot listens; see the note |
| Twilio transfer to the owner | | $0.0140 per minute, on top of the answered minute |
| Twilio voicemail recording | | $0.0025 per minute, plus $0.0005 per minute stored each month |
| [ElevenLabs](https://elevenlabs.io/pricing) Starter | $6 (first month listed at $1) | Nothing per call; see the note |
| [Railway](https://docs.railway.com/pricing/plans) Hobby | $5, which includes $5 of usage | Expected to fit inside the $5 |

- **Fixed total:** about $12.15 a month.
- **A three minute call with four questions:** about 11 to 17 cents.
- **Speech recognition note:** the US page's text we could see listed only older models at $0.035. Twilio's default was
  $0.02 on its Puerto Rico page and others. The call estimate covers both.
- **ElevenLabs note:** calls play saved audio, so minutes on the phone cost nothing there. Each setup speaks about 1,900
  characters, roughly 950 of Starter's 30,000 monthly credits, and up to four times that if lines have to be redone.
