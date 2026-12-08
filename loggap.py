import json, subprocess
from datetime import datetime

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
d = json.loads(subprocess.run(["curl", "-s",
    "https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward",
    "-H", "Authorization: Bearer " + RK], capture_output=True, text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
print("window", logs[0].get('timestamp'), "->", logs[-1].get('timestamp'))
print("\n=== 16:28:30Z -> 16:31:30Z, everything except plain health ===")
for e in logs:
    ts = e.get('timestamp') or ''
    m = e.get('message') or ''
    if "2026-12-07T16:28:30" <= ts <= "2026-12-07T16:31:30":
        if 'GET /health 200' in m or 'GET /health HTTP' in m:
            continue
        print(" ", ts, m[:140])

def parse(t):
    return datetime.strptime(t[:26] + "Z", "%Y-%m-%dT%H:%M:%S.%fZ")
hs = [e.get('timestamp') for e in logs if 'GET /health 200' in (e.get('message') or '')]
prev = None
print("\n=== health gaps over 8s ===")
for t in hs:
    if prev:
        dt = (parse(t) - parse(prev)).total_seconds()
        if dt > 8:
            print("  gap %.1fs: %s -> %s" % (dt, prev, t))
    prev = t
print("health lines:", len(hs), "first", hs[0] if hs else None, "last", hs[-1] if hs else None)
