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
    if oldest < "2026-12-07T14:20:00":
        break
    end = d.get('nextEndTime') or oldest
    if not d.get('hasMore'):
        break

all_logs.sort(key=lambda e: e.get('timestamp') or "")

print("=== /stt lines (all) ===")
for e in all_logs:
    m = e.get('message') or ''
    if '/stt' in m:
        print(e.get('timestamp'), m[:160])

print("=== 429 lines ===")
for e in all_logs:
    m = e.get('message') or ''
    if '429' in m:
        print(e.get('timestamp'), m[:120])

print("=== 5xx / errors ===")
for e in all_logs:
    m = e.get('message') or ''
    if any(k in m for k in (' 500 ', ' 502 ', ' 503 ', ' 504 ', 'Traceback', 'ERROR')):
        print(e.get('timestamp'), m[:160])

print("=== last 12 /chat request lines ===")
chat = [e for e in all_logs if 'POST /chat' in (e.get('message') or '')]
for e in chat[-12:]:
    print(e.get('timestamp'), (e.get('message') or '')[:120])

print("=== chat_reject / chat_empty_body / chat_ruling_gate (last 20) ===")
marks = [e for e in all_logs if any(k in (e.get('message') or '')
         for k in ('chat_reject', 'chat_empty_body', 'chat_ruling_gate', 'chat_fallback_model'))]
for e in marks[-20:]:
    print(e.get('timestamp'), (e.get('message') or '')[:150])
print("counts:", collections.Counter(
    (e.get('message') or '').split('WARNING ')[-1].split(' ')[0] for e in marks))
