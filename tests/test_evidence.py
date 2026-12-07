"""اختبارات طبقة الأدلة: تغطية أجزاء السؤال، وتحقق كل جملة بمقطع حرفي."""
import asyncio
import json
import os

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)

import main  # noqa: E402
from rafiq import chat as chat_mod, evidence, intents  # noqa: E402
from rafiq.core import FATWA_REPLY, normalize  # noqa: E402


class SourceEchoClient:
    """موديل بديل بيرد بأول جملة من المصدر اللي اتقدّم له، زي موديل ملتزم.

    أي جملة زيادة بتتحط في extra، وهي اللي المفروض تتعامل كادعاء غير مدعوم.
    """

    def __init__(self, extra="", answer=None):
        self.extra = extra
        self.answer = answer
        self.calls = []

    async def complete(self, messages, model, max_tokens=600, temperature=0.1,
                       reasoning_effort=None):
        self.calls.append(model)
        if self.answer is not None:
            return json.dumps({"in_scope": True, "answer": self.answer},
                              ensure_ascii=False)
        body = messages[-1]["content"]
        source = body.split("المصدر:", 1)[1] if "المصدر:" in body else ""
        line = source.strip().split("\n")[0]
        text = line.split("التفسير الميسر:", 1)[-1].strip()
        sentence = text.split(".")[0].strip()
        answer = sentence + "."
        if self.extra:
            answer = answer + " " + self.extra
        return json.dumps({"in_scope": True, "answer": answer}, ensure_ascii=False)


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def service(client=None, **kw):
    kw.setdefault("evidence_enabled", True)
    return chat_mod.ChatService(main.router, main.retriever, main.quran, "", "",
                                client=client or SourceEchoClient(),
                                adhkar=main.adhkar, **kw)


# ---------- التحقق على مستوى الجملة ----------


def test_verify_claim_returns_the_exact_span():
    ev = evidence.make_evidence(
        "tafsir", "2:255",
        "الله لا إله إلا هو الحي القيوم، لا تأخذه سنة ولا نوم، له ما في السماوات.")
    claim = "معنى الآية أن الله لا تأخذه سنة ولا نوم"
    out = evidence.verify_claim(claim, [ev])
    assert out["status"] == "supported"
    assert out["span"], "المقطع الدال لازم يرجع نصًا"
    assert out["span"] in ev["text"], out["span"]
    assert out["evidence_id"] == "tafsir:2:255"


def test_claim_with_no_span_is_unsupported():
    ev = evidence.make_evidence("tafsir", "2:255", "الله لا إله إلا هو الحي القيوم")
    out = evidence.verify_claim("ومن قرأها كل ليلة غفر الله له ذنوبه", [ev])
    assert out["status"] == "unsupported"
    assert out["reason"] in ("no_span", "span_too_short")


def test_invented_number_is_unsupported():
    ev = evidence.make_evidence("tafsir", "2:255", "الله لا إله إلا هو الحي القيوم")
    out = evidence.verify_claim("من قرأها سبع مرات في اليوم حفظه الله", [ev])
    assert out["status"] == "unsupported"


def test_evidence_ids_and_hashes_are_stable():
    rows = main.retriever.ground("تفسير آية الكرسي", k=2)
    first = evidence.from_rows(rows)
    second = evidence.from_rows(rows)
    assert [e["id"] for e in first] == [e["id"] for e in second]
    assert all(len(e["hash"]) == 12 for e in first)
    assert first[0]["id"].startswith("tafsir:")


# ---------- تغطية أجزاء السؤال ----------


def test_question_parts_are_split_on_connectors():
    parts = evidence.split_question("تفسير سورة الإخلاص وفضل قراءتها")
    assert len(parts) == 2, parts


def test_part_coverage_statuses():
    ev = [evidence.make_evidence(
        "tafsir", "112:1",
        "سورة الإخلاص فيها توحيد الله، قل هو الله أحد أي قل أيها الرسول: هو الله الواحد الأحد")]
    covered = evidence.classify_parts(["معنى سورة الإخلاص"], ev)
    missing = evidence.classify_parts(["فضل قراءتها يوم الجمعة"], ev)
    assert covered[0]["status"] == evidence.SUPPORTED, covered
    assert missing[0]["status"] in (evidence.NOT_FOUND, evidence.PARTIAL), missing


def test_vague_part_is_ambiguous():
    ev = [evidence.make_evidence("tafsir", "112:1", "قل هو الله أحد")]
    out = evidence.classify_parts(["يعني"], ev)
    assert out[0]["status"] == evidence.AMBIGUOUS


# ---------- الأثر على الرد ----------


def test_answer_from_the_source_is_accepted_with_evidence():
    svc = service()
    out = run(svc.answer("ايه تفسير آية الكرسي"))
    assert out["kind"] in ("answer", "tafsir"), out
    assert out.get("evidence"), "الرد لازم يشيل أدلته"
    if out["kind"] == "tafsir":
        # رد التفسير مافيهوش كلام موديل، فمافيش claims عليه، والقرار ثابت.
        assert "claims" not in out, out
        assert out["decision"] == "deterministic_tafsir"
    else:
        assert out.get("claims")
        assert all(c["status"] in ("supported", "meta") for c in out["claims"])


def test_invented_sentence_is_stripped_from_the_answer():
    svc = service(SourceEchoClient(extra="ومن قرأها كل ليلة غفر الله له ذنوبه."))
    out = run(svc.answer("ايه تفسير آية الكرسي"))
    assert "غفر الله له ذنوبه" not in out.get("text", "")
    assert out.get("decision") in ("strip", "accept", "deterministic_tafsir"), out.get("decision")


def test_answer_that_is_all_invented_never_reaches_the_user():
    svc = service(SourceEchoClient(answer="ومن قرأها كل ليلة غفر الله له ذنوبه وكفاه الله."))
    out = run(svc.answer("ايه تفسير آية الكرسي"))
    assert "غفر الله" not in out.get("text", "")
    assert out["kind"] in ("tafsir", "no_context"), out


def test_citation_to_a_verse_not_retrieved_is_dropped():
    svc = service(SourceEchoClient(
        answer="تفسير سورة الكهف، الآية ١٠ يتكلم عن دعاء أهل الكهف."))
    out = run(svc.answer("ايه تفسير آية الكرسي"))
    assert "الكهف" not in out.get("text", "")


def test_fatwa_boundary_is_its_own_type():
    out = run(service().answer("ما حكم قراءة القرآن للحائض"))
    assert out["kind"] == "refusal"
    assert out["boundary"] == "FATWA_REQUEST"
    assert out["reason_code"] == "FATWA_REQUEST"
    # السطر الثابت زي ما هو، وبعده اسم الناقص مش حكم.
    assert out["text"].startswith(FATWA_REPLY)
    assert normalize("الحكم الشرعي") in normalize(out["text"])
    assert out["missing"] == ["الحكم الشرعي"]


def test_fatwa_boundary_offers_the_passage_without_a_ruling():
    out = run(service().answer("ما حكم الطلاق"))
    assert out["kind"] == "refusal"
    assert normalize("سورة الطلاق") in normalize(out["text"]) or "dar-alifta" in out["text"]


def test_tafsir_question_does_not_become_azkar():
    # ده كان بيرجع قسم أذكار («التكبير عند رمي الجمار مع كل حصاة») لسؤال تفسير.
    assert main.adhkar.answer(normalize("ما تفسير قوله تعالى إن الله مع الصابرين")) is None


def test_topic_question_finds_passages():
    # «معنى الصبر» كان بيرجع فاضي لأن البحث كان عايز كلمتين متطابقتين.
    rows = main.retriever.search("ما معنى الصبر في القرآن", k=4)
    assert rows, "لازم يلاقي آيات عن الصبر"


def test_intents_route_channels_by_question_kind():
    assert intents.CHANNELS[intents.AYAH_MEANING][0] == "tafsir_anchor"
    assert intents.CHANNELS[intents.TAFSIR_STATEMENT][0] == "tafsir_search"
    assert intents.CHANNELS[intents.FIND_VERSE] == ("quran",)
    assert intents.CHANNELS[intents.DHIKR] == ("adhkar",)
    assert intents.classify("", has_ayah_target=True, asks_tafsir=True) == intents.AYAH_MEANING
    assert intents.classify("", ruling=True) == intents.RULING


def test_trace_line_carries_the_audit_fields(caplog):
    import logging as _l
    with caplog.at_level(_l.INFO, logger="rafiq.chat"):
        run(service().answer("ايه تفسير آية الكرسي"))
    assert "chat_trace" in caplog.text
    line = [r for r in caplog.records if "chat_trace" in r.getMessage()][-1].getMessage()
    payload = json.loads(line.split("chat_trace ", 1)[1])
    for key in ("intent", "decision", "evidence", "coverage", "claims", "reason"):
        assert key in payload, key
    assert payload["evidence"]


def test_no_log_line_ever_carries_the_question_text(caplog):
    """الخصوصية: السؤال اللي شخص سأله عن دين مايتكتبش في اللوج.

    اللي بيتسجل: التصنيف، الطول، البصمة، الأدلة بأرقامها، وحكم التغطية.
    """
    import logging as _l
    question = "ايه تفسير آية الكرسي"
    with caplog.at_level(_l.DEBUG):
        run(service().answer(question))
    assert caplog.records, "expected log records"
    joined = "\n".join(r.getMessage() for r in caplog.records)
    assert "chat_trace" in joined
    for token in normalize(question).split():
        assert token not in joined, token


def test_trace_logs_coverage_and_claims_without_their_text(caplog):
    import logging as _l
    with caplog.at_level(_l.INFO, logger="rafiq.chat"):
        run(service().answer("ايه تفسير آية الكرسي"))
    line = [r for r in caplog.records if "chat_trace" in r.getMessage()][-1].getMessage()
    payload = json.loads(line.split("chat_trace ", 1)[1])
    assert payload["qhash"] and len(payload["qhash"]) == 10
    assert payload["qchars"] > 0 and payload["qwords"] > 0
    assert payload["coverage"], payload
    for part in payload["coverage"]:
        assert "part" not in part and "phash" in part and "pwords" in part, part
    for claim in payload["claims"]:
        assert "text" not in claim and "span" not in claim, claim
        assert "chash" in claim and "clen" in claim, claim
    for failure in payload["failures"]:
        assert "text" not in failure, failure
