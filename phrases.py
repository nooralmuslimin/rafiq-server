import json, subprocess, sys, time

KEY = open('/tmp/k1').read().strip()
PHRASES = ["عامل اي", "عامل ايه", "ازيك", "اخبارك", "صباح الخير", "شكرا", "تمام", "ماشي", "سلام", "الحمد لله", "ايه الاخبار", "تصبح على خير"]

def ask(q):
    out = subprocess.run(["curl", "-s", "-m", "90", "-w", "\n__code=%{http_code}",
                          "https://rafiq-api-lsu0.onrender.com/chat", "-X", "POST",
                          "-H", "X-App-Key: " + KEY, "-H", "Content-Type: application/json",
                          "-H", "x-device-id: phrase-probe",
                          "-d", json.dumps({"query": q})], capture_output=True, text=True).stdout
    code = out.rsplit("__code=", 1)[-1].strip()
    body = out.rsplit("\n__code=", 1)[0]
    try:
        j = json.loads(body)
        return code, j.get("kind"), j.get("code"), (j.get("text") or "")[:300], len(j.get("text") or "")
    except Exception:
        return code, "?", "?", body[:200], 0

tag = sys.argv[1] if len(sys.argv) > 1 else "before"
rows = []
for p in PHRASES:
    code, kind, c, text, ln = ask(p)
    rows.append({"phase": tag, "q": p, "status": code, "kind": kind, "code": c, "len": ln, "text": text})
    print("%-14s %s kind=%-10s code=%-12s len=%4d | %s" % (p, code, kind, c, ln, text.replace("\n", " ")[:160]))
    time.sleep(1.2)
open("/downloads/phrases-%s.jsonl" % tag, "w").write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
print("saved /downloads/phrases-%s.jsonl" % tag)
