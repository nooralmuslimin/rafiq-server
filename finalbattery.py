import sys, json, re, subprocess
sys.path.insert(0, '/tmp/deploy')
import main
from rafiq import guards

K = open('/tmp/k1').read().strip()
B = "https://rafiq-api-lsu0.onrender.com/chat"
names = main.quran.names
table = sorted(((guards._key_of(n)[0], n) for n in names if n), key=lambda kv: -len(kv[0]))
qs = ["إيه موضوع سورة يوسف؟", "إزاي أحفظ سورة الملك؟", "إيه موضوع سورة النور؟",
      "إيه موضوع سورة الفلق؟", "إيه موضوع سورة قريش؟"]

checked = 0
bad = []
answers = 0
unparseable = 0
other = 0
for q in qs:
    out = subprocess.run(["curl", "-s", "--max-time", "90", "-X", "POST", B,
                          "-H", "content-type: application/json",
                          "-H", "x-app-key: " + K,
                          "-H", "x-device-id: battery-final",
                          "-d", json.dumps({"query": q}, ensure_ascii=False)],
                         capture_output=True, text=True).stdout
    d = json.loads(out)
    t = d.get("text") or ""
    reason = d.get("fallback_reason")
    if d.get("kind") == "answer":
        answers += 1
    elif reason == "unparseable":
        unparseable += 1
    else:
        other += 1
    key, pos = guards._key_of(t)
    for m in re.finditer("سور[ةه]\\s*", key):
        s = m.end()
        while s < len(key) and key[s] == " ":
            s += 1
        hit = None
        for k, n in table:
            if key.startswith(k, s):
                e = s + len(k)
                if e >= len(key) or not key[e].isalpha():
                    hit = (s, e, n)
                    break
        if hit is None:
            frag = t[pos[s]:pos[s] + 20] if s < len(pos) else ""
            bad.append((q, "UNMATCHED", frag))
            continue
        a, b = pos[hit[0]], pos[hit[1] - 1] + 1
        while b < len(t) and guards._DIAC_ONLY.match(t[b]):
            b += 1
        got = t[a:b]
        checked += 1
        if got != hit[2]:
            bad.append((q, "MISMATCH", got + " vs " + hit[2]))
    print(d.get("kind"), "|fb", d.get("fallback"), reason, "|", q, "|", t[:55], flush=True)
print("answers:", answers, "unparseable:", unparseable, "other:", other)
print("names checked:", checked, "bad:", len(bad))
for row in bad[:10]:
    print("  BAD", row)
