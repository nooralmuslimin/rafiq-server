import asyncio, json, os
os.environ["GROQ_API_KEY"] = open("/home/sandbox/.vault/groq-api-key-db96a8/password").read().strip()
os.environ.setdefault("APP_KEY", "test-key"); os.environ.pop("RAFIQ_DEV_STUB", None)
os.environ["RAFIQ_EVIDENCE"] = "1"
import main
from rafiq import chat as chat_mod
QS = ["اشرحلي سورة الإخلاص", "ايه تفسير آية الكرسي", "ايه موضوع سورة الكهف", "تفسير سورة الفاتحة"]
async def run():
    svc = chat_mod.ChatService(main.router, main.retriever, main.quran, main.APP_HELP,
        os.environ["GROQ_API_KEY"], model=main.CHAT_MODEL, gate_model=main.CHAT_GATE_MODEL,
        max_tokens=main.CHAT_MAX_TOKENS, fallback_model=main.CHAT_FALLBACK_MODEL,
        adhkar=main.adhkar, evidence_enabled=True)
    for q in QS:
        try:
            out = await svc.answer(q)
        except chat_mod.ChatError as e:
            print(q, "ERR", e.reason); await asyncio.sleep(7); continue
        cl = svc.last_trace.get("claims") or []
        print(json.dumps({"q": q, "kind": out["kind"], "chars": len(out.get("text") or ""),
                          "decision": out.get("decision"),
                          "claims": [{"st": c["status"], "r": c["ratio"], "why": c["reason"]} for c in cl]},
                         ensure_ascii=False))
        await asyncio.sleep(7)
asyncio.run(run())
