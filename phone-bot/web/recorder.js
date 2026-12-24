// Voice recorder shared by the setup page and Site Pitch Studio.
// Any recording or file goes in; a checked 24 kHz mono WAV comes out.
const VOICE_MIN = 20, VOICE_MAX = 60, VOICE_RATE = 24000;

async function voiceToWav(blob) {
  const ctx = new OfflineAudioContext(1, 1, VOICE_RATE);
  let audio;
  try { audio = await ctx.decodeAudioData(await blob.arrayBuffer()); }
  catch { throw new Error("That file could not be read as audio. Try an MP3, M4A or WAV recording."); }
  if (audio.duration < VOICE_MIN) throw new Error("That is " + Math.round(audio.duration) + " seconds. Record at least " + VOICE_MIN + ", ideally 30 to 60.");
  const seconds = Math.min(audio.duration, VOICE_MAX);
  const mix = new OfflineAudioContext(1, Math.round(seconds * VOICE_RATE), VOICE_RATE);
  const src = mix.createBufferSource(); src.buffer = audio; src.connect(mix.destination); src.start();
  const data = (await mix.startRendering()).getChannelData(0);
  let sum = 0; for (const v of data) sum += v * v;
  if (Math.sqrt(sum / data.length) < 0.008) throw new Error("That recording is very quiet. Move closer to the microphone and try again.");
  const view = new DataView(new ArrayBuffer(44 + data.length * 2));
  const text = (at, s) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF"); view.setUint32(4, 36 + data.length * 2, true); text(8, "WAVEfmt ");
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, VOICE_RATE, true); view.setUint32(28, VOICE_RATE * 2, true);
  view.setUint16(32, 2, true); view.setUint16(34, 16, true); text(36, "data"); view.setUint32(40, data.length * 2, true);
  data.forEach((v, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, v)) * 32767, true));
  return { blob: new Blob([view], { type: "audio/wav" }), seconds: Math.round(seconds) };
}

// Starts recording. Returns {stop}: call it to end early. onTick(seconds), then onDone(blob).
async function startVoice(onTick, onDone) {
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false } }); }
  catch { throw new Error("The microphone is not available here. Record on a phone and upload the file instead."); }
  const rec = new MediaRecorder(stream), parts = [], began = Date.now();
  const stop = () => { if (rec.state !== "inactive") rec.stop(); };
  const timer = setInterval(() => { const s = Math.floor((Date.now() - began) / 1000); onTick(s); if (s >= VOICE_MAX) stop(); }, 250);
  rec.ondataavailable = (e) => parts.push(e.data);
  rec.onstop = () => { clearInterval(timer); stream.getTracks().forEach((t) => t.stop()); onDone(new Blob(parts, { type: rec.mimeType })); };
  rec.start();
  return { stop };
}
