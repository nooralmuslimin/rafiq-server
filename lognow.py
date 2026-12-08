import json, subprocess

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
d = json.loads(subprocess.run(["curl", "-s",
    "https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0&resource=srv-dcb7ogd9el5s73bpp9tg&limit=400&direction=backward",
    "-H", "Authorization: Bearer " + RK], capture_output=True, text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
print("window", logs[0].get('timestamp'), "->", logs[-1].get('timestamp'))
print("\n=== everything except /health, from 15:31:30Z ===")
for e in logs:
    ts = e.get('timestamp') or ''
    m = e.get('message') or ''
    if ts < "2026-12-07T15:31:30":
        continue
    if '/health' in m:
        continue
    print(" ", ts, m[:150])
