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

print("=== /ask lines ===")
for e in all_logs:
    m = e.get('message') or ''
    if '/ask' in m:
        print(e.get('timestamp'), m[:120])

print("\n=== stt-related non-access lines ===")
for e in all_logs:
    m = e.get('message') or ''
    if 'stt' in m.lower() and 'POST /stt' not in m:
        print(e.get('timestamp'), m[:150])

print("\n=== middleware 429 (non-groq) ===")
n = 0
for e in all_logs:
    m = e.get('message') or ''
    if '429' in m and 'groq.com' not in m:
        n += 1
        print(e.get('timestamp'), m[:130])
print("total:", n)

print("\n=== busiest single-second clusters of /chat ===")
times = [e.get('timestamp')[11:19] for e in all_logs if 'POST /chat' in (e.get('message') or '')]
print("first /chat:", times[0] if times else None, " last /chat:", times[-1] if times else None,
      " count:", len(times))
print(collections.Counter(t[:5] for t in times).most_common(12))
