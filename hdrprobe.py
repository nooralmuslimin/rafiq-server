import json, subprocess, time, threading

KEY = open('/tmp/k1').read().strip()
BASE = "https://rafiq-api-lsu0.onrender.com"
RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()

def chat(query, headers, timeout=150):
    args = ["curl", "-s", "-m", str(timeout), "-w", "\n__code=%{http_code} __time=%{time_total}",
            BASE + "/chat", "-X", "POST", "-H", "X-App-Key: " + KEY,
            "-H", "Content-Type: application/json"]
    for h in headers:
        args += ["-H", h]
    args += ["-d", json.dumps({"query": query})]
    out = subprocess.run(args, capture_output=True, text=True).stdout
    meta = out.rsplit("__code=", 1)[-1].strip()
    body = out.rsplit("\n__code=", 1)[0]
    return meta, body

print("=== header acceptance probes ===")
for label, hs in [
    ("only x-device (vc90 shape)", ["x-device: probe-legacy-only"]),
    ("both headers", ["x-device-id: probe-new-both", "x-device: probe-old-both"]),
    ("neither header", []),
]:
    meta, body = chat("كم عدد سور القرآن؟", hs)
    print(f"  {label}: {meta} -> {body[:110]}")

print("\n=== device_key log lines (last 300 entries) ===")
d = json.loads(subprocess.run(["curl", "-s",
    "https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0&resource=srv-dcb7ogd9el5s73bpp9tg&limit=300&direction=backward",
    "-H", "Authorization: Bearer " + RK], capture_output=True, text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
for e in logs:
    m = e.get('message') or ''
    if 'device_key' in m:
        print("  ", e.get('timestamp'), m[:130])
