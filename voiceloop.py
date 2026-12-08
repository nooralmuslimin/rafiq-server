import json, subprocess, wave, struct, sys

TEXT = sys.argv[1] if len(sys.argv) > 1 else "عامل ايه"
OUT = "/tmp/greet-voice.wav"

import sherpa_onnx

cfg = sherpa_onnx.OfflineTtsConfig(
    model=sherpa_onnx.OfflineTtsModelConfig(
        vits=sherpa_onnx.OfflineTtsVitsModelConfig(
            model="/tmp/kx/ar_JO-kareem-medium.onnx",
            tokens="/tmp/kx/tokens.txt",
            data_dir="/tmp/kx/espeak-ng-data",
        ),
        num_threads=2,
    ),
    max_num_sentences=1,
)
tts = sherpa_onnx.OfflineTts(cfg)
audio = tts.generate(TEXT, sid=0, speed=1.0)
print("synth samples:", len(audio.samples), "rate:", audio.sample_rate)
with wave.open(OUT, "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(audio.sample_rate)
    w.writeframes(b"".join(struct.pack("<h", max(-32768, min(32767, int(s * 32767)))) for s in audio.samples))
print("wrote", OUT)

KEY = open('/tmp/k1').read().strip()
BASE = "https://rafiq-api-lsu0.onrender.com"

out = subprocess.run(["curl", "-s", "-m", "90", "-w", "\n__code=%{http_code}",
                      BASE + "/stt", "-X", "POST", "-H", "X-App-Key: " + KEY,
                      "-H", "x-device-id: voice-probe",
                      "-F", "file=@" + OUT + ";type=audio/wav"], capture_output=True, text=True).stdout
code = out.rsplit("__code=", 1)[-1].strip()
body = out.rsplit("\n__code=", 1)[0]
print("/stt", code, body[:200])
try:
    transcript = json.loads(body).get("text", "")
except Exception:
    transcript = ""
print("transcript:", repr(transcript))
if transcript:
    out2 = subprocess.run(["curl", "-s", "-m", "90", "-w", "\n__code=%{http_code}",
                           BASE + "/chat", "-X", "POST", "-H", "X-App-Key: " + KEY,
                           "-H", "Content-Type: application/json", "-H", "x-device-id: voice-probe",
                           "-d", json.dumps({"query": transcript})], capture_output=True, text=True).stdout
    code2 = out2.rsplit("__code=", 1)[-1].strip()
    body2 = out2.rsplit("\n__code=", 1)[0]
    print("/chat", code2, body2[:400])
