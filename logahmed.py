import json, subprocess

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")

d = json.loads(subprocess.run(["curl", "-s", BASE, "-H", "Authorization: Bearer " + RK],
                              capture_output=True, text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
print("window:", logs[0].get('timestamp'), "->", logs[-1].get('timestamp'), "| entries", len(logs))

print("\n=== his device key 39b0a399 (every line) ===")
for e in logs:
    m = e.get('message') or ''
    if '39b0a399' in m:
        print(" ", e.get('timestamp'), m[:150])

print("\n=== every non-health line from 15:32:00Z ===")
for e in logs:
    ts = e.get('timestamp') or ''
    m = e.get('message') or ''
    if ts < "2026-12-07T15:32:00":
        continue
    if '/health' in m or 'HEAD /' in m:
        continue
    print(" ", ts, m[:150])

print("\n=== /health probe cadence (gaps over 8s) ===")
hs = [e.get('timestamp') for e in logs if '/health' in (e.get('message') or '') and 'GET /health 200' in (e.get('message') or '')]
from datetime import datetime
def parse(t):
    return datetime.strptime(t[:26] + "Z", "%Y-%m-%dT%H:%M:%S.%fZ")
prev = None
gaps = 0
for t in hs:
    if prev:
        dt = (parse(t) - parse(prev)).total_seconds()
        if dt > 8:
            gaps += 1
            print("  gap %.1fs between %s and %s" % (dt, prev, t))
    prev = t
print("  health lines:", len(hs), "| gaps over 8s:", gaps)
if hs:
    print("  first:", hs[0], "last:", hs[-1])
