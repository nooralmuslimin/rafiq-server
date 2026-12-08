import json, subprocess
from datetime import datetime

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")

def parse(t):
    return datetime.strptime(t[:26] + "Z", "%Y-%m-%dT%H:%M:%S.%fZ")

d = json.loads(subprocess.run(["curl", "-s", BASE, "-H", "Authorization: Bearer " + RK],
                              capture_output=True, text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
print("window:", logs[0].get('timestamp'), "->", logs[-1].get('timestamp'), "| entries", len(logs))

print("\n=== every line mentioning his key 39b0a399 ===")
for e in logs:
    m = e.get('message') or ''
    if '39b0a399' in m:
        print(" ", e.get('timestamp'), m[:140])

print("\n=== all POST /chat completions with computed start ===")
for e in logs:
    m = e.get('message') or ''
    if 'INFO POST /chat ' in m:
        ts = e.get('timestamp')
        try:
            ms = float(m.split()[-1].replace('ms', ''))
            start = parse(ts).timestamp() - ms / 1000.0
            st = datetime.fromtimestamp(start).strftime("%H:%M:%S.%f")[:12]
        except Exception:
            st = "?"
        print("  end %s  start %s  %s" % (ts[11:23], st, m.split('INFO ')[-1]))

print("\n=== anything at all after 15:32:44Z (excluding health) ===")
for e in logs:
    ts = e.get('timestamp') or ''
    m = e.get('message') or ''
    if ts > "2026-12-07T15:32:44" and '/health' not in m:
        print(" ", ts, m[:130])
