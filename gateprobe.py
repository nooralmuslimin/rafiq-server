"""يجري أسئلة عادية على ChatService الحقيقي ويسجّل أي رفض: أي بوابة، والموديل كتب إيه، والبوابة شالت إيه."""
import sys, os, json, asyncio, time
sys.path.insert(0, '/tmp/deploy')
os.environ.setdefault("APP_KEY", "test-key")
import main
from rafiq import chat as chat_mod, guards

KEY = open('/home/sandbox/.vault/groq-api-key-db96a8/password').read().strip()
OUT = os.environ.get('GATE_OUT', '/tmp/gateprobe.jsonl')

QUESTIONS = [
    "إيه أذكار الصباح؟",
    "إزاي أستخدم قسم الأذكار في التطبيق؟",
    "إزاي أنزل حزمة الصوت في التطبيق؟",
    "فين ألاقي المصحف في التطبيق؟",
    "إزاي أحفظ سورة الملك؟",
    "إيه فايدة قراءة القرآن كل يوم؟",
    "كام سورة في القرآن؟",
    "إيه أطول سورة في القرآن؟",
    "إيه أول سورة نزلت؟",
    "إيه الفرق بين السور المكية والمدنية؟",
    "إزاي أضيف ويدجت على الشاشة الرئيسية؟",
    "إزاي أشغل وضع المكالمة مع رفيق؟",
    "إيه أذكار النوم؟",
    "إزاي أتابع وردي اليومي؟",
    "إيه موضوع سورة الرحمن؟",
    "إيه أسماء الله الحسنى؟",
    "إزاي أسمع تلاوة في التطبيق؟",
    "إزاي أعمل ختمة قرآن؟",
    "إيه القصص اللي في سورة الكهف؟",
    "إيه أذكار بعد الصلاة؟",
    "كام جزء في القرآن؟",
    "إزاي أغير القارئ في التطبيق؟",
]


class Recorder:
    """يلف عميل Groq عشان نحتفظ بآخر رد خام من الموديل."""

    def __init__(self, inner):
        self.inner = inner
        self.raw = ""
        self.calls = 0

    async def complete(self, *a, **kw):
        self.calls += 1
        out = await self.inner.complete(*a, **kw)
        self.raw = out
        return out


async def one(svc, rec, q):
    rec.raw = ""
    try:
        out = await svc.answer(q)
        return {"q": q, "ok": True, "kind": out.get("kind"), "generated": out.get("generated"),
                "counts": svc.last_counts, "raw": rec.raw[:1200], "text": (out.get("text") or "")[:600]}
    except chat_mod.ChatError as exc:
        return {"q": q, "ok": False, "reason": exc.reason, "counts": svc.last_counts,
                "raw": rec.raw[:1200]}


async def main_async(start, count, runs):
    svc = chat_mod.ChatService(main.router, main.retriever, main.quran, "", KEY)
    rec = Recorder(svc.client)
    svc.client = rec
    idx = os.environ.get('GATE_IDX')
    picked = [QUESTIONS[int(i)] for i in idx.split(',')] if idx else QUESTIONS[start:start + count]
    with open(OUT, 'a') as fh:
        for q in picked:
            for r in range(runs):
                row = await one(svc, rec, q)
                if not row["ok"] and row.get("reason") == "status_429":
                    row["retry"] = True
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                    fh.flush()
                    await asyncio.sleep(20)
                    row = await one(svc, rec, q)
                row["run"] = r
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                fh.flush()
                print(("OK   " if row["ok"] else "FAIL ") + row.get("kind", row.get("reason", "")), "|", q)
                await asyncio.sleep(4)


if __name__ == '__main__':
    start = int(sys.argv[1]); count = int(sys.argv[2]); runs = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    asyncio.get_event_loop().run_until_complete(main_async(start, count, runs))
