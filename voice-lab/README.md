# Voice lab: PersonaPlex with your own voice

PersonaPlex is NVIDIA's free 7B voice model. It listens and talks at the same time, so it can be interrupted, say "mm-hm", and take turns like a person. You give it two things: a short clip of a voice (it then speaks in that voice) and a short text prompt (who it is and what it knows).

## What it is good at, and what it isn't

Good at: natural back-and-forth practice conversations, role play, demos that sound human.

Weak at: facts it wasn't given (it will make up a price or a drug dose), looking anything up, booking on a calendar, sending a text, or remembering more than the last 2.5 minutes. English only. It is a 7B model, so it gets things wrong more often than Claude.

So use it for practice and training first. For a real shop phone line that books appointments, it needs a helper program around it (see "Phone line" below), or a booking tool like the GoHighLevel voice agent.

## Use cases, with the prompt file for each

| Where | Use | Prompt file |
|---|---|---|
| Job search | Mock interview with a hiring manager, Director of Applied AI | prompts/interview_director_ai.txt |
| Job search | Mock interview, Director of Risk Adjustment | prompts/interview_risk_adjustment.txt |
| Job search | Recruiter phone screen, including the salary question | prompts/recruiter_phone_screen.txt |
| Sireen AI / local shops | Practice pitching a skeptical shop owner | prompts/shop_owner_sales_practice.txt |
| Sireen AI / local shops | Demo of a barbershop front desk (hours, prices, takes a message) | prompts/barbershop_front_desk.txt |
| Care management training | Angry, distrustful patient on a monthly check-in call | prompts/difficult_patient_care_coordinator.txt |
| Q1 / PRA practice | Patient who only answers what you ask (history taking) | prompts/history_taking_patient.txt |
| TDM prep | Reads a case out loud, asks for the treatment, checks your answer against the key in the prompt | prompts/tdm_case_coach.txt |

Ideas for later: a training-manager drill for new care coordinators (one prompt per patient type), a hiring screen where candidates practice with "you" before a real interview, a spoken TDM drill for each topic (one case and its answer key per prompt), a sales role play for every niche you sell to.

Keep every prompt under about 250 words. The voice clip and the prompt share one small memory slot (512 frames: 10 seconds of voice uses about 125, and each word uses about 1.3).

## Your voice files

- voice/sadik_voice.wav: 10-second clip, the one to use
- voice/sadik_voice_long.wav: 14-second backup
- voice/Sadik_voice_full_24k.wav: your full 80-second sample, converted
- my_voice.pt: made the first time the notebook runs; faster to reuse

These are your voice. Keep them private: anyone with the file can make the model talk as you.

## Run it free on Kaggle (click by click)

One time on Hugging Face:
1. Go to huggingface.co/nvidia/personaplex-7b-v1 and sign in.
2. Click "Agree and access repository" (the license box at the top).
3. Click your picture (top right) > Settings > Access Tokens > Create new token. Pick "Read", name it kaggle, click Create, and copy the token.

One time on Kaggle:
4. Go to kaggle.com and sign in (a Google account works).
5. Click your picture > Settings > Phone verification, and verify your phone. Kaggle only gives GPUs to verified accounts.
6. Click Create > New Notebook. Then File > Import Notebook, and upload PersonaPlex_my_voice.ipynb.
7. In the right panel, under Session options: Accelerator = GPU T4 x2, Internet = On.
8. Click Add-ons (top menu) > Secrets > Add a new secret. Label: HF_TOKEN. Value: the token from step 3. Tick the box next to it.
9. In the right panel, click Add Input > Upload, drag in sadik_voice.wav, name the dataset my-voice, keep it Private, click Create.
10. Click Run All. Wait. The first run downloads about 17 GB.
11. When it finishes, the results play inside the notebook. Click the Output tab to download personaplex_results.zip and my_voice.pt.

Kaggle gives about 30 free GPU hours a week (the exact quota shows in your Kaggle settings), and each session runs up to 12 hours.

If step 7 shows an "out of memory" message, the notebook switches to a slower mode by itself.

## Live demo and phone line

Browser demo (a button on a sample shop site): the notebook's last cell starts a live page with a temporary link. A free T4 is probably too slow for smooth live talk. NVIDIA's guide asks for a 24 GB GPU for real time. Renting one costs about $0.69 an hour (RunPod L4), so a one-hour demo costs under a dollar, and keeping it on all month costs about $500.

Phone line: a phone number (Twilio) passes the call audio to the model and back. Twilio prices: number $1.15 a month, incoming calls $0.0085 a minute, audio streaming $0.0044 a minute, so a 3-minute call costs about 4 cents in phone fees, plus the GPU time. The bridge program has to be written (phone audio is 8 kHz and the model uses 24 kHz). Before any real customer hears it: the caller must be told they're talking to an AI, recording needs both sides' consent in Massachusetts, and no outbound AI calls without the person's written consent.

## Files

- PersonaPlex_my_voice.ipynb: the notebook
- prompts/: role prompts
- caller_scripts/: the test "caller" lines for each role (SAY = words, WAIT = seconds for the model to answer)
- scripts/prepare_voice.py: turns any recording into a 10-second voice clip
- scripts/make_caller_audio.py: turns a caller script into audio with a free text-to-speech
