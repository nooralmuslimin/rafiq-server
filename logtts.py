import json, subprocess

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")

d = json.loads(subprocess.run(["curl", "-s", BASE, "-H", "Authorization: Bearer " + RK],
                              capture_output=True, text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
print("=== /tts and /chat completions since 16:33:00Z ===")
for e in logs:
    ts = e.get('timestamp') or ''
    m = e.get('message') or ''
    if ts < "2026-12-07T16:33:00":
        continue
    if ("POST /tts" in m or "POST /chat" in m or "chat_out" in m) and "HTTP/1.1" not in m:
        print(" ", ts, m[:120])
print("\n=== device_key lines since 16:33:00Z ===")
for e in logs:
    ts = e.get('timestamp') or ''
    m = e.get('message') or ''
    if ts >= "2026-12-07T16:33:00" and "device_key" in m:
        print(" ", ts, m[:120])
