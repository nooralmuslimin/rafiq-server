import json, subprocess
RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
d = json.loads(subprocess.run(["curl","-s","https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward","-H","Authorization: Bearer "+RK],capture_output=True,text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
for e in logs:
    m = e.get('message') or ''
    ts = e.get('timestamp') or ''
    if ts < "2026-12-07T15:32:00": continue
    if '/stt' in m or ('audio/transcriptions' in m):
        print(ts, m[:120])
