import sys, json, re, subprocess, time
sys.path.insert(0, '/tmp/deploy')
import main
from rafiq import guards
K = open('/tmp/k1').read().strip()
B = "https://rafiq-api-lsu0.onrender.com/chat"
names = main.quran.names
table = sorted(((guards._key_of(n)[0], n) for n in names if n), key=lambda kv: -len(kv[0]))
qs = ["إزاي أحفظ سورة الملك؟", "إيه موضوع سورة الرحمن؟", "إيه القصص اللي في سورة الكهف؟",
      "إيه موضوع سورة يوسف؟", "إيه موضوع سورة البقرة؟", "إيه موضوع سورة مريم؟",
      "إيه موضوع سورة النور؟", "إيه موضوع سورة الحجر؟", "كام آية في سورة الكهف؟",
      "إيه موضوع سورة الفاتحة؟"]
checked = 0
bad = []
empty = 0
for q in qs:
    for rep in range(1):
        out = subprocess.run(["curl", "-s", "--max-time", "60", "-X", "POST", B,
                              "-H", "content-type: application/json",
                              "-H", "x-app-key: " + K,
                              "-d", json.dumps({"query": q}, ensure_ascii=False)],
                             capture_output=True, text=True).stdout
        d = json.loads(out)
        t = d.get("text") or ""
        kind = d.get("kind")
        if not t:
            empty += 1
            print("EMPTY", kind, "|", q)
            continue
        key, pos = guards._key_of(t)
        found = False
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
                bad.append((q, "UNMATCHED", t[pos[s]:pos[s] + 20]))
                continue
            a, b = pos[hit[0]], pos[hit[1] - 1] + 1
            while b < len(t) and guards._DIAC_ONLY.match(t[b]):
                b += 1
            got = t[a:b]
            checked += 1
            found = True
            if got != hit[2]:
                bad.append((q, "MISMATCH", got + " vs " + hit[2]))
        time.sleep(8)
        if not found:
            print("no surah name in answer:", kind, "|", q)
print("names checked:", checked, "bad:", len(bad), "empty:", empty)
for row in bad[:12]:
    print("  BAD", row)
