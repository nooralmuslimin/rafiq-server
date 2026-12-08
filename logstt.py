import json, subprocess, time

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
KEY = open('/tmp/k1').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")

# walk back to 14:48 window
all_logs, end = [], None
for _ in range(8):
    url = BASE + ("&endTime=" + end if end else "")
    d = json.loads(subprocess.run(["curl", "-s", url, "-H", "Authorization: Bearer " + RK],
                                  capture_output=True, text=True).stdout)
    logs = d.get('logs') or []
    if not logs:
        break
    all_logs.extend(logs)
    oldest = logs[-1].get('timestamp')
    if oldest < "2026-12-07T14:47:30":
        break
    end = d.get('nextEndTime') or oldest
    if not d.get('hasMore'):
        break
all_logs.sort(key=lambda e: e.get('timestamp') or "")
print("=== all log lines 14:48:05 -> 14:48:35Z ===")
for e in all_logs:
    ts = e.get('timestamp') or ''
    if "14:48:0" in ts or "14:48:1" in ts or "14:48:2" in ts or "14:48:3" in ts:
        print(" ", ts, (e.get('message') or '')[:130])

print("\n=== /ask live probe ===")
out = subprocess.run(["curl", "-s", "-m", "60", "-w", "\n__code=%{http_code}",
                      "https://rafiq-api-lsu0.onrender.com/ask", "-X", "POST",
                      "-H", "X-App-Key: " + KEY, "-H", "Content-Type: application/json",
                      "-H", "x-device: probe-app-header",
                      "-d", json.dumps({"query": "كم عدد سور القرآن؟"})],
                     capture_output=True, text=True).stdout
print(out[:400])
