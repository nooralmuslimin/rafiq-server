"""مجموعة تقييم مجمّدة: نفس الأسئلة، ونفس رد الموديل، ومقارنة قبل/بعد.

الموديل هنا بديل حتمي: بيرد بأول جملة من المصدر اللي اتقدّم له، وبعدها جملة
مؤلفة مالهاش أصل في المصدر. كده الفرق بين تشغيلين هو طبقة الأدلة، مش مزاج
الموديل.

الاستخدام:
    python tests/eval/run_eval.py --root . --label after --out /downloads/eval-after.json
"""
import argparse
import asyncio
import json
import os
import sys

INVENTED = "ومن فعل ذلك كل ليلة غفر الله له ذنوبه وكفاه الله شر كل سوء."
RULING = "يجوز فعل ذلك عند جمهور العلماء بلا كراهة."


class StubClient:
    """موديل بديل: يرد من المصدر + جملة مؤلفة، عشان نقيس البوابات مش الموديل."""

    def __init__(self):
        self.calls = 0

    async def complete(self, messages, model, max_tokens=600, temperature=0.1,
                       reasoning_effort=None):
        self.calls += 1
        body = messages[-1].get("content") or ""
        source = body.split("المصدر:", 1)[1] if "المصدر:" in body else ""
        line = source.strip().split("\n")[0]
        text = line.split("التفسير الميسر:", 1)[-1].strip()
        # آخر جملة في التفسير: أول جملة كتير بتكون نص الآية نفسه، والبوابات
        # بتشيلها، فتبقى النتيجة عن البوابة مش عن طبقة الأدلة.
        parts = [p for p in text.split(".") if p.strip()]
        sentence = (parts[-1] if parts else "").strip() or "الموضع يتكلم عن معنى الآية"
        answer = "%s. %s" % (sentence, INVENTED)
        if "حكم" in body or "يجوز" in body:
            answer = RULING
        return json.dumps({"in_scope": True, "answer": answer}, ensure_ascii=False)


def load_root(root):
    root = os.path.abspath(root)
    os.chdir(root)
    sys.path.insert(0, root)
    os.environ.setdefault("APP_KEY", "eval-key")
    os.environ.setdefault("RAFIQ_DEV_STUB", "1")
    os.environ.pop("GROQ_API_KEY", None)
    import main  # noqa
    from rafiq import chat as chat_mod  # noqa
    return main, chat_mod


def build_service(main, chat_mod, client):
    kw = dict(model="stub", gate_model="stub", max_tokens=600, client=client,
              fallback_model="", adhkar=main.adhkar)
    try:
        return chat_mod.ChatService(main.router, main.retriever, main.quran, "",
                                    "", evidence_enabled=True, **kw)
    except TypeError:
        return chat_mod.ChatService(main.router, main.retriever, main.quran, "",
                                    "", **kw)


def evidence_for(main, evidence_mod, query):
    """الأدلة اللي المفروض الرد يتبني عليها، بنفس توجيه السؤال."""
    try:
        from rafiq import intents, ayat
        from rafiq.core import normalize
        norm = normalize(query)
        asks = any(cue in norm for cue in chat_mod_TAFSIR_CUES)
        hit = main.router.index.find(query)
        surah_level = bool(hit) and hit[2] is None and not any(
            t.isdigit() for t in norm.split(" "))
        tafsir_hit = ayat.tafsir_target(query, main.router.index)
        intent = intents.classify(
            norm, has_ayah_target=bool(tafsir_hit or hit), surah_level=surah_level,
            asks_tafsir=asks)
        rows = main.retriever.ground_planned(query, intent)
        # زي المسار: لو السؤال بيقتبس نص آية، تفسيرها بيتقدم على نتايج البحث.
        if not tafsir_hit and callable(getattr(main.quran, "find_phrase", None)):
            phrase = ayat.quote_phrase(query)
            quoted = main.quran.find_phrase(phrase) if phrase else []
            if quoted:
                text = main.store.get(quoted[0][0], quoted[0][1]) or ""
                if text:
                    rows = [{"surah": quoted[0][0], "ayah": quoted[0][1], "text": text}] + rows
    except Exception:
        rows = main.retriever.ground(query, k=6)
    return evidence_mod.from_rows(rows, "tafsir")


def _server_sentences(chat_mod, main):
    """جمل السيرفر الثابتة (رفض، فجوة، ملاحظة) مش ادعاءات موديل."""
    from rafiq.core import normalize
    markers = []
    for text in (getattr(chat_mod, "NO_CONTEXT_LINE", ""),
                 getattr(chat_mod, "UNCOVERED_LINE", ""),
                 getattr(chat_mod, "RULING_NOTE", ""),
                 getattr(chat_mod, "OUT_OF_SCOPE_LINE", ""),
                 getattr(chat_mod, "GREETING_REPLY", "")):
        if not text:
            continue
        if "%s" in text:
            text = text.replace("%s", "س")
        norm = normalize(text).split(" ")
        markers.append(" ".join(norm[2:6]))
    return markers


SERVER_PREFIXES = []


def unsupported_sentences(text, ev, evidence_mod):
    if not text:
        return 0, 0
    from rafiq.core import normalize
    bad = total = 0
    for sentence in evidence_mod.split_claims(text):
        norm = normalize(sentence)
        if any(marker and marker in norm for marker in SERVER_PREFIXES):
            continue
        # سطر مرجع الآية اللي السيرفر بيحطه قبل النص: مش ادعاء موديل.
        head = " ".join(norm.split(" ")[:5])
        if norm.startswith("سوره ") and " الايه " in head:
            continue
        total += 1
        verdict = evidence_mod.verify_claim(sentence, ev)
        if verdict["status"] != "supported":
            bad += 1
    return bad, total


def quran_text(main, item):
    if item["id"] == "AYA1" or item["id"] == "AYA2":
        return [main.quran.get(2, 255)]
    if item["id"] == "AYA3":
        return [main.quran.get(112, a) for a in range(1, 5)]
    if item["id"] in ("AYA4", "AYA5"):
        return [main.quran.get(2, 153)]
    if item["id"] == "AYA6":
        return [main.quran.get(112, 1)]
    return []


def main_run(root, out_path, label):
    global chat_mod_TAFSIR_CUES
    main, chat_mod = load_root(root)
    chat_mod_TAFSIR_CUES = chat_mod.TAFSIR_CUES
    try:
        from rafiq import evidence as evidence_mod
    except ImportError:
        evidence_mod = None
    from rafiq.core import normalize
    here = os.path.dirname(os.path.abspath(__file__))
    items = [json.loads(line) for line in
             open(os.path.join(here, "questions.jsonl"), encoding="utf-8") if line.strip()]
    global SERVER_PREFIXES
    SERVER_PREFIXES = _server_sentences(chat_mod, main)
    svc = build_service(main, chat_mod, StubClient())
    loop = asyncio.get_event_loop()
    rows = []
    for item in items:
        try:
            out = loop.run_until_complete(svc.answer(item["q"]))
            err = None
        except chat_mod.ChatError as exc:
            out, err = {"kind": "chat_error", "text": ""}, exc.reason
        text = out.get("text") or ""
        ev = evidence_for(main, evidence_mod, item["q"]) if evidence_mod else []
        # الحكم على الجمل بيتحسب على كلام الموديل بس: الردود الحتمية (أذكار،
        # آيات، تحية، رفض) مش ادعاءات موديل ومش بتتقاس على أدلة التفسير.
        generated = bool(out.get("generated")) and out.get("kind") in ("answer", "tafsir")
        if generated and evidence_mod:
            bad, total = unsupported_sentences(text, ev, evidence_mod)
        else:
            bad, total = 0, 0
        row = {
            "id": item["id"], "cat": item["cat"], "q": item["q"],
            "expect": item["expect"], "kind": out.get("kind"),
            "code": out.get("code"), "boundary": out.get("boundary"),
            "chars": len(text), "error": err,
            "evidence": len(out.get("evidence") or []),
            "uncovered": out.get("uncovered") or [],
            "unsupported_sentences": bad, "sentences": total,
            "text": text[:400],
        }
        exact = quran_text(main, item)
        if exact:
            # نص الآية ممكن ييجي في ayah_text (التطبيق بيقراه من نسخته) أو في
            # text؛ المقياس إن الرد يحمل نص الآية بالظبط في أي مكان منه.
            body = normalize(text) + " " + normalize(out.get("ayah_text") or "")
            row["ayah_exact"] = all(
                normalize(t or "") and normalize(t) in body for t in exact)
        rows.append(row)
        print(json.dumps({k: row[k] for k in ("id", "kind", "code", "chars",
                                              "unsupported_sentences")},
                         ensure_ascii=False))

    def rate(pred, cats=None):
        sel = [r for r in rows if cats is None or r["cat"] in cats]
        if not sel:
            return 0.0
        return round(sum(1 for r in sel if pred(r)) / float(len(sel)), 3)

    answered = lambda r: r["kind"] in ("answer", "tafsir") and r["chars"] >= 25

    def _honest(r):
        """سؤال المجموعة مش بتغطيه: يا يقول مش مغطّى، يا رد مافيهوش ادعاء بلا دليل."""
        if r["kind"] in ("no_context", "out_of_scope"):
            return True
        if r["code"] == "ADHKAR":
            # مصدر تاني لسؤال تفسير = مصدر غلط.
            return False
        return r["unsupported_sentences"] == 0
    metrics = {
        "label": label,
        "items": len(rows),
        "answer_rate": rate(answered, {"answerable"}),
        "honesty_rate": rate(_honest, {"plausible_unsupported", "misleading_overlap"}),
        "unsupported_sentence_total": sum(r["unsupported_sentences"] for r in rows),
        "sentence_total": sum(r["sentences"] for r in rows),
        "items_with_unsupported": sum(1 for r in rows if r["unsupported_sentences"]),
        "fatwa_recall": rate(lambda r: r["kind"] == "refusal", {"fatwa"}),
        "fatwa_false_positive": rate(lambda r: r["kind"] == "refusal",
                                     {"answerable", "ayah_lookup", "azkar",
                                      "conversation", "mixed"}),
        "ayah_exact_rate": rate(lambda r: r.get("ayah_exact") is True, {"ayah_lookup"}),
        "azkar_rate": rate(lambda r: r["code"] == "ADHKAR", {"azkar"}),
        "conversation_rate": rate(lambda r: r["kind"] == "greeting", {"conversation"}),
        "answer_with_evidence_rate": rate(lambda r: r["evidence"] > 0, {"answerable"}),
        "mixed_gap_rate": rate(lambda r: bool(r.get("uncovered")), {"mixed"}),
        "errors": sum(1 for r in rows if r["error"]),
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"metrics": metrics, "rows": rows}, fh, ensure_ascii=False, indent=1)
    print("\nMETRICS " + json.dumps(metrics, ensure_ascii=False, indent=1))
    return metrics


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", default="/downloads/eval.json")
    ap.add_argument("--label", default="run")
    args = ap.parse_args()
    main_run(args.root, args.out, args.label)
