import json, subprocess, sys, time

RK = open('/home/sandbox/.vault/render-api-key-2f3f6a/password').read().strip()
DEP = "dep-dcbd2me7bikc73d9p3t0"
deadline = time.time() + 100
status = None
while time.time() < deadline:
    out = subprocess.run(["curl", "-s", "https://api.render.com/v1/services/srv-dcb7ogd9el5s73bpp9tg/deploys/" + DEP,
                          "-H", "Authorization: Bearer " + RK], capture_output=True, text=True).stdout
    try:
        d = json.loads(out)
    except Exception:
        d = {}
    dep = d.get('deploy') or d
    status = dep.get('status')
    print(round(time.time() - (deadline - 100)), status, flush=True)
    if status in ("live", "build_failed", "canceled", "deactivated", "pre_deploy_failed"):
        break
    time.sleep(10)
print("final:", status)
