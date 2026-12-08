import json, subprocess
RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")
out = subprocess.run(["curl", "-s", BASE, "-H", "Authorization: Bearer " + RK],
                     capture_output=True, text=True).stdout
d = json.loads(out)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
print("newest 8 entries:")
for e in logs[-8:]:
    print(" ", e.get('timestamp'), (e.get('message') or '')[:110])
print("\nhealth probe count in page:", sum(1 for e in logs if '/health' in (e.get('message') or '')))
print("429 lines that are NOT groq:")
for e in logs:
    m = e.get('message') or ''
    if '429' in m and 'groq.com' not in m:
        print(" ", e.get('timestamp'), m[:130])
