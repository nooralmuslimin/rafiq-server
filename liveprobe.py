import json, time, subprocess, wave, struct, io, os

KEY = open('/tmp/k1').read().strip()
BASE = "https://rafiq-api-lsu0.onrender.com"

def post(path, body, headers, timeout=120):
    hdr = ["-H", "X-App-Key: " + KEY] + sum([["-H", h] for h in headers], [])
    t0 = time.time()
    out = subprocess.run(["curl", "-s", "-m", str(timeout), "-w", "\n__code=%{http_code} time=%{time_total}",
                          BASE + path, "-X", "POST"] + hdr + body,
                         capture_output=True, text=True).stdout
    dt = time.time() - t0
    code = out.rsplit("__code=", 1)[-1].strip() if "__code=" in out else "?"
    body_txt = out.rsplit("\n__code=", 1)[0]
    return code, round(dt, 2), body_txt[:300]

print("== /chat probe (x-device-id) ==")
c, t, b = post("/chat", ["-H", "Content-Type: application/json",
                         "-d", json.dumps({"query": "كم عدد سور القرآن؟"}),
                         "-H", "x-device-id: probe-ahmed-diagnostic"], [])
print("status", c, "in", t, "s ->", b)

print("\n== /chat probe (header the app actually sends: x-device) ==")
c, t, b = post("/chat", ["-H", "Content-Type: application/json",
                         "-d", json.dumps({"query": "كم عدد سور القرآن؟"}),
                         "-H", "x-device: probe-app-header"], [])
print("status", c, "in", t, "s ->", b)

# 1.5s of 16kHz mono speech-ish tone, written as WAV
p = "/tmp/probe.wav"
with wave.open(p, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
    frames = b"".join(struct.pack("<h", int(3000 * __import__("math").sin(i / 8.0)))
                      for i in range(24000))
    w.writeframes(frames)
print("\n== /stt probe (wav %d bytes) ==" % os.path.getsize(p))
c, t, b = post("/stt", ["-F", "file=@" + p + ";type=audio/wav"], [])
print("status", c, "in", t, "s ->", b)
