import json, subprocess, collections

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")

all_logs = []
end = None
for page in range(6):
    url = BASE + ("&endTime=" + end if end else "")
    out = subprocess.run(["curl", "-s", url, "-H", "Authorization: Bearer " + RK],
                         capture_output=True, text=True).stdout
    d = json.loads(out)
    logs = d.get('logs') or []
    if not logs:
        break
    all_logs.extend(logs)
    oldest = logs[-1].get('timestamp')
    print("page", page, len(logs), "->", oldest)
    if oldest < "2026-12-07T14:20:00":
        break
    end = d.get('nextEndTime') or oldest
    if not d.get('hasMore'):
        break

all_logs.sort(key=lambda e: e.get('timestamp') or "")
print("TOTAL", len(all_logs), "from", all_logs[0].get('timestamp'), "to", all_logs[-1].get('timestamp'))

traffic = [e for e in all_logs if '/health' not in (e.get('message') or '')]
print("non-health:", len(traffic))
codes = collections.Counter()
for e in traffic:
    m = e.get('message') or ''
    if 'POST /chat' in m or 'POST /stt' in m or 'POST /ask' in m:
        codes[m.split('POST ')[1][:40]] += 1
print("endpoint lines:", dict(codes))

print("=== traffic lines (last 60) ===")
for e in traffic[-60:]:
    print(e.get('timestamp'), (e.get('message') or '')[:170])
