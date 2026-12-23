import json, os, sys
base = sys.argv[1]
out = sys.argv[2]
def read(p): return open(os.path.join(base, p), encoding="utf-8").read()
roles = sorted(f[:-4] for f in os.listdir(os.path.join(base, "prompts")) if f.endswith(".txt"))
prompts = {r: read(f"prompts/{r}.txt").strip() for r in roles}
calls = {r: read(f"caller_scripts/{r}.txt").strip() for r in roles}
cells = []
def md(t): cells.append({"cell_type": "markdown", "metadata": {}, "source": t})
def code(t): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": t})

md("""# PersonaPlex in my voice

This notebook runs NVIDIA PersonaPlex on a free Kaggle GPU (or Colab), uses **your own voice file** as the voice, and plays each role prompt back to you.

Before running, in the right-hand panel: **Accelerator = GPU T4 x2**, **Internet = On**, your Hugging Face token saved as a secret named **HF_TOKEN**, and your voice file added under **Input**.

Then click **Run All**. The first run downloads about 17 GB and can take 15 to 30 minutes.""")

code("""# 1. Check the GPU
!nvidia-smi --query-gpu=name,memory.total --format=csv""")

code("""# 2. Install PersonaPlex (from your fork) and a free text-to-speech for test callers
import os
WORK = "/kaggle/working" if os.path.isdir("/kaggle/working") else "/content"
REPO = f"{WORK}/personaplex"
!apt-get -qq install -y libopus-dev > /dev/null
if not os.path.isdir(REPO):
    !git clone -q -b voice-lab https://github.com/Medkickfunding/personaplex.git {REPO}
!pip -q install {REPO}/moshi accelerate piper-tts
print("Installed")""")

code("""# 3. Your Hugging Face token (saved as a secret named HF_TOKEN)
try:
    from kaggle_secrets import UserSecretsClient
    os.environ["HF_TOKEN"] = UserSecretsClient().get_secret("HF_TOKEN")
except Exception:
    from google.colab import userdata
    os.environ["HF_TOKEN"] = userdata.get("HF_TOKEN")
print("Token loaded" if os.environ.get("HF_TOKEN") else "No token found")""")

code("""# 4. Find your voice file and turn it into a 10-second voice prompt
import glob, shutil, subprocess
VOICES = f"{WORK}/voices"; os.makedirs(VOICES, exist_ok=True)
found = [p for ext in ("wav", "m4a", "mp3", "aac", "flac", "ogg")
         for p in glob.glob(f"/kaggle/input/**/*.{ext}", recursive=True)]
if not found and os.path.isdir("/content"):
    from google.colab import files
    up = files.upload(); found = [os.path.abspath(n) for n in up]
ready = [p for p in found if os.path.basename(p) == "sadik_voice.wav"]
if ready:
    shutil.copy(ready[0], f"{VOICES}/my_voice.wav")
    print("Using the ready-made clip", ready[0])
else:
    src = found[0]
    subprocess.run(["python", f"{REPO}/voice-lab/scripts/prepare_voice.py", src, f"{VOICES}/my_voice.wav"], check=True)
from IPython.display import Audio, display
display(Audio(f"{VOICES}/my_voice.wav"))""")

code("# 5. Role prompts (edit any of them, then re-run this cell)\nPROMPTS = " + json.dumps(prompts, indent=1) + "\nprint(len(PROMPTS), 'roles:', ', '.join(PROMPTS))")

code("# 6. Test callers: who talks to PersonaPlex in each role (SAY = words, WAIT = seconds it has to answer)\nCALLER_SCRIPTS = " + json.dumps(calls, indent=1) + """
from huggingface_hub import hf_hub_download
CALLS = f"{WORK}/callers"; os.makedirs(CALLS, exist_ok=True)
piper_model = hf_hub_download("rhasspy/piper-voices", "en/en_US/ryan/medium/en_US-ryan-medium.onnx")
hf_hub_download("rhasspy/piper-voices", "en/en_US/ryan/medium/en_US-ryan-medium.onnx.json")
for role, script in CALLER_SCRIPTS.items():
    sp = f"{CALLS}/{role}.txt"; open(sp, "w").write(script)
    subprocess.run(["python", f"{REPO}/voice-lab/scripts/make_caller_audio.py", sp, f"{CALLS}/{role}.wav",
                    "--piper-model", piper_model], check=True)""")

code("""# 7. Run each role in your voice. The first run also saves your voice as my_voice.pt (faster to reuse).
import json as _json
OUT = f"{WORK}/results"; os.makedirs(OUT, exist_ok=True)
ENV = dict(os.environ, CUDA_VISIBLE_DEVICES="0")
SAVE_PT = '''
import sys, torch
from moshi.offline import run_inference
a = sys.argv
with torch.no_grad():
    run_inference(input_wav=a[1], output_wav=a[2], output_text=a[3], text_prompt=open(a[4]).read(),
        voice_prompt_path=a[5], tokenizer_path=None, moshi_weight=None, mimi_weight=None,
        hf_repo="nvidia/personaplex-7b-v1", device="cuda", seed=42424242, temp_audio=0.8, temp_text=0.7,
        topk_audio=250, topk_text=25, greedy=False, save_voice_prompt_embeddings=True,
        cpu_offload=(a[6] == "1"))
'''
open(f"{WORK}/save_pt.py", "w").write(SAVE_PT)
OFFLOAD = False

def run_role(role):
    global OFFLOAD
    voice_pt = f"{VOICES}/my_voice.pt"
    o_wav, o_txt = f"{OUT}/{role}.wav", f"{OUT}/{role}.json"
    if not os.path.exists(voice_pt):
        pf = f"{WORK}/prompt_{role}.txt"; open(pf, "w").write(PROMPTS[role])
        cmd = ["python", f"{WORK}/save_pt.py", f"{CALLS}/{role}.wav", o_wav, o_txt, pf,
               f"{VOICES}/my_voice.wav", "1" if OFFLOAD else "0"]
    else:
        cmd = ["python", "-m", "moshi.offline", "--voice-prompt-dir", VOICES, "--voice-prompt", "my_voice.pt",
               "--text-prompt", PROMPTS[role], "--input-wav", f"{CALLS}/{role}.wav",
               "--output-wav", o_wav, "--output-text", o_txt, "--seed", "42424242"]
        if OFFLOAD: cmd.append("--cpu-offload")
    r = subprocess.run(cmd, env=ENV, capture_output=True, text=True)
    log = r.stdout + r.stderr
    if r.returncode != 0 and not OFFLOAD and "out of memory" in log.lower():
        print("Not enough GPU memory, switching to CPU offload (slower) and trying again...")
        OFFLOAD = True
        return run_role(role)
    if r.returncode != 0:
        print(log[-3000:]); raise RuntimeError(f"{role} failed")
    words = [t for t in _json.load(open(o_txt)) if t not in ("PAD", "EPAD", "BOS", "EOS")]
    print(f"--- {role} ---\\nPersonaPlex said:", "".join(words).strip())
    display(Audio(o_wav))

# Start with two roles; change the list to run more, or use list(PROMPTS) for all.
for role in ["barbershop_front_desk", "interview_director_ai"]:
    run_role(role)""")

code("""# 8. Save everything (your voice .pt + results) to one zip in the Output tab
shutil.make_archive(f"{WORK}/personaplex_results", "zip", WORK, "results")
if os.path.exists(f"{VOICES}/my_voice.pt"):
    shutil.copy(f"{VOICES}/my_voice.pt", f"{WORK}/my_voice.pt")
print("Download from the Output tab: personaplex_results.zip and my_voice.pt")""")

md("""## Optional: talk to it live in your browser

Run the next cell only when you want to try a live conversation. It prints a temporary **public link**: anyone with that link can talk to the model while this notebook runs, so don't share it, and stop the cell when done.

A free T4 is likely too slow for a smooth live chat. If the voice stutters, that is the GPU, not your setup.

In the page that opens, pick the voice **NATM0** (that slot holds your voice) and paste a role prompt.""")

code("""# 9. Live mode (optional)
!pip -q install gradio
import tarfile
if not os.path.exists(f"{VOICES}/my_voice.pt"):
    raise SystemExit("Run step 7 first, so your voice file my_voice.pt exists.")
LIVE = f"{WORK}/voices_live"
if not os.path.isdir(LIVE):
    tgz = hf_hub_download("nvidia/personaplex-7b-v1", "voices.tgz")
    with tarfile.open(tgz) as t: t.extractall(f"{WORK}/_v")
    shutil.copytree(f"{WORK}/_v/voices", LIVE)
shutil.copy(f"{VOICES}/my_voice.pt", f"{LIVE}/NATM0.pt")
extra = "--cpu-offload" if OFFLOAD else ""
!CUDA_VISIBLE_DEVICES=0 python -m moshi.server --voice-prompt-dir {LIVE} --gradio-tunnel {extra}""")

nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
      "language_info": {"name": "python"}, "accelerator": "GPU"}, "nbformat": 4, "nbformat_minor": 5}
json.dump(nb, open(out, "w"), indent=1)
print("wrote", out, len(cells), "cells")
