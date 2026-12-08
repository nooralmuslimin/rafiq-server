import sys, json, re, subprocess, time
sys.path.insert(0, '/tmp/deploy')
import main
from rafiq import guards

K = open('/tmp/k1').read().strip()
B = "https://rafiq-api-lsu0.onrender.com/chat"
names = main.quran.names
table = sorted(((guards._key_of(n)[0], n) for n in names if n), key=lambda kv: -len(kv[0]))
qs = ["إيه موضوع سورة الأنفال؟", "إيه موضوع سورة طه؟", "إيه موضوع سورة الصافات؟",
      "إيه موضوع سورة الزخرف؟", "إيه موضوع سورة الحديد؟", "إيه موضوع سورة نوح؟",
      "إيه موضوع سورة المزمل؟", "إيه موضوع سورة التكوير؟"]

checked = 0
bad = []
word_only = 0
answers = 0
unparseable = 0
refusals = 0
fallbacks = 0
for q in qs:
    out = subprocess.run(["curl", "-s", "--max-time", "90", "-X", "POST", B,
                          "-H", "content-type: application/json",
                          "-H", "x-app-key: " + K,
                          "-H", "x-device-id: name-battery-final",
                          "-d", json.dumps({"query": q}, ensure_ascii=False)],
                         capture_output=True, text=True).stdout
    d = json.loads(out)
    t = d.get("text") or ""
    if d.get("fallback"):
        fallbacks += 1
    if d.get("kind") == "answer":
        answers += 1
    elif d.get("fallback_reason") == "unparseable":
        unparseable += 1
    else:
        refusals += 1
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
            word_only += 1
            continue
        a, b = pos[hit[0]], pos[hit[1] - 1] + 1
        while b < len(t) and guards._DIAC_ONLY.match(t[b]):
            b += 1
        got = t[a:b]
        checked += 1
        if got != hit[2]:
            bad.append((q, got, hit[2]))
    print(d.get("kind"), "|fb", d.get("fallback"), d.get("fallback_reason"), "|", q, "|", t[:45], flush=True)
    time.sleep(10)
print("answers:", answers, "refusals:", refusals, "unparseable:", unparseable, "fallback_used:", fallbacks)
print("names checked:", checked, "mismatched:", len(bad), "surah-word-without-name:", word_only)
for row in bad:
    print("  BAD", row)
