import json, subprocess

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")

d = json.loads(subprocess.run(["curl", "-s", BASE, "-H", "Authorization: Bearer " + RK],
                              capture_output=True, text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
print("window:", logs[0].get('timestamp'), "->", logs[-1].get('timestamp'))
print("\n=== his device / no-source / slow / fallback lines since 16:33:00Z ===")
for e in logs:
    ts = e.get('timestamp') or ''
    m = e.get('message') or ''
    if ts < "2026-12-07T16:33:00":
        continue
    if any(k in m for k in ("39b0a399", "chat_no_source", "slow_open", "chat_fallback",
                            "chat_reject", "chat_ruling_gate")):
        print(" ", ts, m[:190])
