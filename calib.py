"""معايرة: نقيس على كلام الموديل الحقيقي نسبة الدعم لكل جملة.

بنسأل نفس الأسئلة بالمسار القديم (من غير طبقة الأدلة)، وبعدين نحسب على
نص الرد نفسه: كام جملة هتلاقي مقطع حرفي في دليل مسترجع، وكام هتتشال.
"""
import asyncio
import json
import os
import sys

os.environ["GROQ_API_KEY"] = open("/home/sandbox/.vault/groq-api-key-db96a8/password").read().strip()
os.environ.setdefault("APP_KEY", "test-key")
os.environ.pop("RAFIQ_DEV_STUB", None)

import main  # noqa: E402
from rafiq import chat as chat_mod, evidence, intents, ayat  # noqa: E402
from rafiq.core import normalize  # noqa: E402


def rows_for(q):
    """نفس القنوات اللي الكود بيروحها للسؤال ده."""
    norm = normalize(q)
    asks = any(cue in norm for cue in chat_mod.TAFSIR_CUES)
    hit = main.router.index.find(q)
    surah_level = bool(hit) and hit[2] is None and not any(
        t.isdigit() for t in norm.split(" "))
    tafsir_hit = ayat.tafsir_target(q, main.router.index)
    intent = intents.classify(
        norm, has_ayah_target=bool(tafsir_hit or hit), surah_level=surah_level,
        asks_tafsir=asks, app_like=chat_mod.looks_like_app_question(norm))
    return main.retriever.ground_planned(q, intent), intent

QUESTIONS = [
    "اشرحلي سورة الإخلاص",
    "ايه تفسير آية الكرسي",
    "ما معنى الصبر في القرآن",
    "ايه موضوع سورة الكهف",
    "تفسير سورة الفاتحة",
    "ايه معنى التقوى",
    "ما تفسير قوله تعالى إن الله مع الصابرين",

]


async def run():
    svc = chat_mod.ChatService(
        main.router, main.retriever, main.quran, main.APP_HELP,
        os.environ["GROQ_API_KEY"], model=main.CHAT_MODEL,
        gate_model=main.CHAT_GATE_MODEL, max_tokens=main.CHAT_MAX_TOKENS,
        fallback_model=main.CHAT_FALLBACK_MODEL, adhkar=main.adhkar,
        evidence_enabled=False)
    out = []
    for q in QUESTIONS:
        try:
            result = await svc.answer(q)
        except chat_mod.ChatError as exc:
            print("ERR", q, exc.reason)
            out.append({"q": q, "error": exc.reason})
            await asyncio.sleep(6)
            continue
        text = result.get("text") or ""
        rows, intent = rows_for(q)
        ev_list = evidence.from_rows(rows, "tafsir")
        verdict = evidence.validate_answer(text, ev_list)
        row = {
            "q": q, "kind": result.get("kind"), "chars": len(text),
            "intent": intent,
            "decision": verdict["decision"],
            "claims": [{"t": c["text"][:70], "ratio": c["ratio"],
                        "span": (c.get("span") or "")[:40], "st": c["status"],
                        "why": c["reason"]} for c in verdict["claims"]],
        }
        out.append(row)
        print(json.dumps(row, ensure_ascii=False, indent=1))
        await asyncio.sleep(6)
    with open("/downloads/calib.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    ok = [c for r in out if "claims" in r for c in r["claims"] if c["st"] == "supported"]
    bad = [c for r in out if "claims" in r for c in r["claims"] if c["st"] != "supported"]
    print("\nSUPPORTED %d / UNSUPPORTED %d" % (len(ok), len(bad)))
    if ok:
        print("ratios supported:", sorted(round(c["ratio"], 2) for c in ok))
    if bad:
        print("ratios unsupported:", sorted(round(c["ratio"], 2) for c in bad))


asyncio.run(run())
