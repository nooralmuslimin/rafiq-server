import json, subprocess, time

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
KEY = open('/tmp/k1').read().strip()
DEP = "dep-dcbd46m8bjmc73d0j240"
status = None
for _ in range(11):
    d = json.loads(subprocess.run(["curl", "-s",
        "https://api.render.com/v1/services/srv-dcb7ogd9el5s73bpp9tg/deploys/" + DEP,
        "-H", "Authorization: Bearer " + RK], capture_output=True, text=True).stdout)
    dep = d.get('deploy') or d
    status = dep.get('status')
    print("deploy:", status, flush=True)
    if status in ("live", "build_failed", "canceled", "deactivated", "pre_deploy_failed"):
        break
    time.sleep(10)

if status == "live":
    print("\n=== one probe /chat ===")
    out = subprocess.run(["curl", "-s", "-m", "60", "-w", "\n__code=%{http_code} __time=%{time_total}",
                          "https://rafiq-api-lsu0.onrender.com/chat", "-X", "POST",
                          "-H", "X-App-Key: " + KEY, "-H", "Content-Type: application/json",
                          "-H", "x-device: probe-chatout", "-H", "x-device-id: probe-chatout",
                          "-d", json.dumps({"query": "كم عدد سور القرآن؟"})],
                         capture_output=True, text=True).stdout
    print(out[:300])
    time.sleep(4)
    print("\n=== log lines since the deploy ===")
    d = json.loads(subprocess.run(["curl", "-s",
        "https://api.render.com/v1/logs?ownerId=tea-dcb7k4om7kps73b6f0s0&resource=srv-dcb7ogd9el5s73bpp9tg&limit=200&direction=backward",
        "-H", "Authorization: Bearer " + RK], capture_output=True, text=True).stdout)
    logs = sorted(d.get('logs') or [], key=lambda e: e.get('timestamp') or "")
    for e in logs:
        m = e.get('message') or ''
        if 'device_key' in m or 'chat_out' in m or 'slow_open' in m or ('POST /chat' in m and 'HTTP/1.1' not in m):
            print(" ", e.get('timestamp'), m[:130])
