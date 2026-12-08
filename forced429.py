import json, subprocess, threading, time

KEY = open('/tmp/k1').read().strip()
BASE = "https://rafiq-api-lsu0.onrender.com"
RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()

QUERIES = [
    "تفسير سورة الفاتحة",
    "تفسير آية الكرسي",
    "تفسير سورة الإخلاص",
    "تفسير سورة الكوثر",
    "تفسير سورة الفلق",
    "تفسير سورة الناس",
    "تفسير سورة العصر",
    "تفسير سورة قريش",
]
results = []
lock = threading.Lock()

def worker(i, q):
    args = ["curl", "-s", "-m", "180", "-w", "\n__code=%{http_code} __time=%{time_total}",
            BASE + "/chat", "-X", "POST", "-H", "X-App-Key: " + KEY,
            "-H", "Content-Type: application/json", "-H", "x-device: burst-%d" % i,
            "-d", json.dumps({"query": q})]
    out = subprocess.run(args, capture_output=True, text=True).stdout
    meta = out.rsplit("__code=", 1)[-1].strip()
    body = out.rsplit("\n__code=", 1)[0]
    try:
        j = json.loads(body)
        nonempty = bool((j.get("text") or j.get("answer") or j.get("title") or "").strip())
        kind = j.get("kind")
        code = j.get("code")
        fb = j.get("fallback")
    except Exception:
        nonempty, kind, code, fb = False, "?", "?", "?"
    with lock:
        results.append((i, meta, kind, code, fb, nonempty, len(body), body[:90]))

t0 = time.time()
threads = [threading.Thread(target=worker, args=(i, q)) for i, q in enumerate(QUERIES)]
for t in threads:
    t.start()
for t in threads:
    t.join()
print("burst finished in %.1fs" % (time.time() - t0))
for r in sorted(results):
    print("  q%d %s kind=%s code=%s fallback=%s nonempty=%s len=%d | %s" % r)

print("\n=== server log: groq 429s / fallback / busy in last 300 entries ===")
d = json.loads(subprocess.run(["curl", "-s",
    "https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0&resource=srv-dcb7ogd9el5s73bpp9tg&limit=300&direction=backward",
    "-H", "Authorization: Bearer " + RK], capture_output=True, text=True).stdout)
logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
c429 = cf = cb = 0
for e in logs:
    m = e.get('message') or ''
    if 'groq.com' in m and '429' in m:
        c429 += 1
    if 'chat_fallback_model' in m:
        cf += 1
        print("  ", e.get('timestamp'), m[:90])
    if 'busy' in m.lower() and 'chat' in m.lower():
        cb += 1
        print("  ", e.get('timestamp'), m[:90])
print("groq 429 lines:", c429, "| fallback lines:", cf, "| busy lines:", cb)
print("\n=== chat responses in the same window ===")
for e in logs:
    m = e.get('message') or ''
    if 'POST /chat' in m and 'HTTP/1.1' not in m:
        print("  ", e.get('timestamp'), m[:80])
