import json, subprocess
from datetime import datetime

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")

d = json.loads(subprocess.run(["curl", "-s", BASE, "-H", "Authorization: Bearer " + RK],
                              capture_output=True, text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")

print("=== 15:39:40Z -> 15:41:40Z, everything ===")
for e in logs:
    ts = e.get('timestamp') or ''
    if "2026-12-07T15:39:4" <= ts <= "2026-12-07T15:41:40":
        print(" ", ts, (e.get('message') or '')[:150])

print("\n=== restart markers anywhere in window ===")
for e in logs:
    m = e.get('message') or ''
    if any(k in m for k in ("Started server process", "Application startup complete",
                            "Your service is live", "Deploying...", "Shutting down",
                            "Stopping", "restart", "Memory", "OOM")):
        print(" ", e.get('timestamp'), m[:140])
