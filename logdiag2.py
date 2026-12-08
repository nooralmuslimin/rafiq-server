import json, subprocess, collections

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")

all_logs = []
end = None
for page in range(8):
    url = BASE + ("&endTime=" + end if end else "")
    out = subprocess.run(["curl", "-s", url, "-H", "Authorization: Bearer " + RK],
                         capture_output=True, text=True).stdout
    d = json.loads(out)
    logs = d.get('logs') or []
    if not logs:
        break
    all_logs.extend(logs)
    oldest = logs[-1].get('timestamp')
    if oldest < "2026-12-07T14:25:00":
        break
    end = d.get('nextEndTime') or oldest
    if not d.get('hasMore'):
        break
all_logs.sort(key=lambda e: e.get('timestamp') or "")
print("window", all_logs[0].get('timestamp'), "->", all_logs[-1].get('timestamp'), "entries", len(all_logs))

stt = [e for e in all_logs if '/stt' in (e.get('message') or '')]
print("\n=== /stt lines:", len(stt))
for e in stt:
    print(e.get('timestamp'), (e.get('message') or '')[:140])

print("\n=== traffic per 5 min (POST lines) ===")
buckets = collections.Counter()
for e in all_logs:
    m = e.get('message') or ''
    if 'POST /chat' in m or 'POST /stt' in m or 'POST /ask' in m:
        ts = e.get('timestamp') or ''
        buckets[ts[11:15] + '0s'] += 1
for k in sorted(buckets):
    print(" ", k, buckets[k])

print("\n=== last 15 non-health, non-build traffic lines ===")
traffic = [e for e in all_logs if ('POST /' in (e.get('message') or '') or 'GET /' in (e.get('message') or ''))
           and '/health' not in (e.get('message') or '')]
for e in traffic[-15:]:
    print(e.get('timestamp'), (e.get('message') or '')[:120])
