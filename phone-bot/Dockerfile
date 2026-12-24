# Hosted server: ElevenLabs makes the voice, so PyTorch and Chatterbox are left out.
# Railway: set the service's root directory to /phone-bot. See RAILWAY.md.
FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PHONEBOT_ENGINE=elevenlabs PHONEBOT_DATA=/data PHONEBOT_LISTENER=/opt/listener

COPY requirements-server.txt .
# imageio-ffmpeg carries a single ffmpeg program, far smaller than Debian's package.
RUN pip install --no-cache-dir -r requirements-server.txt \
 && ln -s "$(python -c 'import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())')" /usr/local/bin/ffmpeg

# The model that checks the consent sentence and each rendered line, so nothing is downloaded while running.
RUN HF_HUB_DISABLE_XET=1 python -c "from faster_whisper.utils import download_model; \
 download_model('base.en', output_dir='$PHONEBOT_LISTENER', revision='3d3d5dee26484f91867d81cb899cfcf72b96be6c')"

COPY phonebot phonebot
COPY web web
COPY examples examples

# Runs as root because Railway mounts its disks owned by root. One worker: setup holds a lock in memory.
CMD ["sh", "-c", "exec uvicorn --factory phonebot.app:create_app --host 0.0.0.0 --port ${PORT:-8000}"]
