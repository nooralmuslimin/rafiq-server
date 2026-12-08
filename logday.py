import json, subprocess, collections

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
BASE = ("https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0"
        "&resource=srv-dcb7ogd9el5s73bpp9tg&limit=500&direction=backward")

all_logs, end = [], None
for _ in range(30):
    url = BASE + ("&endTime=" + end if end else "")
    d = json.loads(subprocess.run(["curl", "-s", url, "-H", "Authorization: Bearer " + RK],
                                  capture_output=True, text=True).stdout)
    logs = d.get('logs') or []
    if not logs:
        break
    all_logs.extend(logs)
    oldest = logs[-1].get('timestamp') or ""
    if oldest < "2026-12-07T10:00:00":
        break
    end = d.get('nextEndTime') or oldest
    if not d.get('hasMore'):
        break
all_logs.sort(key=lambda e: e.get('timestamp') or "")
print("window", all_logs[0].get('timestamp'), "->", all_logs[-1].get('timestamp'), len(all_logs), "entries")

per = collections.Counter()
for e in all_logs:
    m = e.get('message') or ''
    for route in ('/chat', '/ask', '/stt'):
        if 'POST ' + route + ' ' in m and 'HTTP/1.1' not in m:
            per[route + ' ' + m.split('POST ' + route + ' ')[1].split(' ')[0]] += 1
for k, v in sorted(per.items()):
    print(" ", k, v)

print("\n=== /ask request lines (all found) ===")
n = 0
for e in all_logs:
    m = e.get('message') or ''
    if 'POST /ask' in m and 'HTTP/1.1' not in m:
        n += 1
        print(" ", e.get('timestamp'), m[:110])
print("total /ask:", n)

print("\n=== first request of the day per hour (chat) ===")
h = collections.Counter(e.get('timestamp')[11:13] for e in all_logs
                        if 'POST /chat' in (e.get('message') or '') and 'HTTP/1.1' not in (e.get('message') or ''))
for k in sorted(h):
    print("  hour", k, "UTC:", h[k])
