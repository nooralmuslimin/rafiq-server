import sys, asyncio, json
sys.path.insert(0, '/tmp/deploy')
import main
from rafiq import chat as C
from rafiq import guards

KEY = open('/home/sandbox/.vault/groq-api-key-db96a8/password').read().strip()
svc = C.ChatService(main.router, main.retriever, main.quran, main.APP_HELP, KEY)


class Rec:
    def __init__(self, inner):
        self.inner = inner
        self.raw = ""

    async def complete(self, *a, **kw):
        self.raw = await self.inner.complete(*a, **kw)
        return self.raw


async def go():
    rec = Rec(svc.client)
    svc.client = rec
    for q in ["إيه موضوع سورة النور؟", "إيه موضوع سورة النور؟"]:
        rec.raw = ""
        try:
            out = await svc.answer(q)
            print("KIND", out.get("kind"), "| counts", svc.last_counts)
            print("TEXT", (out.get("text") or "")[:200])
        except C.ChatError as e:
            print("ChatError", e.reason, svc.last_counts)
        print("RAW", (rec.raw or "")[:400])
        print("RULING_GATE on raw answer:", guards.ruling_gate(rec.raw or "", ""))
        await asyncio.sleep(5)

asyncio.get_event_loop().run_until_complete(go())
