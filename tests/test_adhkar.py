import asyncio
import json
import os

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)

import main  # noqa: E402
from rafiq import chat as chat_mod  # noqa: E402
from rafiq.adhkar import AdhkarIndex  # noqa: E402
from rafiq.core import FATWA_REPLY, normalize  # noqa: E402


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


class FakeClient:
    def __init__(self):
        self.calls = []

    async def complete(self, messages, model, max_tokens=600, temperature=0.1, reasoning_effort=None):
        self.calls.append(model)
        raise chat_mod.ChatError("no_more_replies")


def service():
    return chat_mod.ChatService(main.router, main.retriever, main.quran, "", "",
                                client=FakeClient(), adhkar=main.adhkar)


RAW = json.load(open("adhkar.json", encoding="utf-8"))
INFO = json.load(open("adhkar_info.json", encoding="utf-8"))


def test_corpus_is_loaded_whole():
    idx = AdhkarIndex()
    assert len(idx.sections) == len(RAW)
    assert idx.total == sum(len(g["array"]) for g in RAW)


def test_morning_azkar_answer_quotes_the_app_text_verbatim():
    out = run(service().answer("اذكار الصباح"))
    assert out["kind"] == "answer" and out["code"] == "ADHKAR"
    assert "أذكار الصباح والمساء" in out["text"]
    # النص اللي في الرد لازم يكون موجود حرفيًا في ملف التطبيق
    morning = [z["text"] for g in RAW if g["category"] == "أذكار الصباح والمساء" for z in g["array"]]
    quoted = [t for t in morning if t[:60] in out["text"]]
    assert quoted, out["text"]


def test_meaning_question_uses_the_stored_virtue_not_an_invention():
    out = run(service().answer("ايه تفسير اذكار الصباح"))
    assert out["kind"] == "answer" and out["code"] == "ADHKAR"
    fadl = [v["f"] for v in INFO.values() if (v.get("f") or "").strip()]
    assert any(f[:40] in out["text"] for f in fadl), out["text"]
    # ومفيش شرح مخترع للباقي: بنقول صريح إن المتاح نصه فقط
    assert "النَّصُّ فَقَطْ" in out["text"]


def test_azkar_question_does_not_call_the_model():
    fake = FakeClient()
    svc = chat_mod.ChatService(main.router, main.retriever, main.quran, "", "",
                               client=fake, adhkar=main.adhkar)
    for q in ("اذكار الصباح", "اذكار النوم", "اذكار", "ايه تفسير اذكار الصباح"):
        out = run(svc.answer(q))
        assert out["code"] == "ADHKAR", q
    assert fake.calls == []


def test_ruling_gate_still_wins_over_azkar():
    out = run(service().answer("ما حكم قراءة اذكار الصباح بعد الفجر"))
    assert out["kind"] == "refusal"
    assert out["text"].startswith(FATWA_REPLY)


def test_quran_word_questions_are_not_swallowed_by_azkar():
    assert main.adhkar.answer(normalize("معنى كلمة عامل في القرآن")) is None
    assert main.adhkar.answer(normalize("اشرحلي سورة الإخلاص")) is None


def test_no_source_logs_metadata_not_the_query_text(caplog):
    import logging as _l
    # بطبقة الأدلة شغالة: سؤال مالوش مصدر لازم يتوقف قبل الموديل، ويتسجل
    # نوعه وبصمته وطوله، من غير نص السؤال نفسه.
    svc = chat_mod.ChatService(main.router, main.retriever, main.quran, "", "",
                               client=FakeClient(), adhkar=main.adhkar,
                               evidence_enabled=True)
    question = "كلام غريب مالوش علاقة بأي حاجة"
    with caplog.at_level(_l.WARNING):
        out = run(svc.answer(question))
    assert out["kind"] in ("out_of_scope", "no_context")
    assert "chat_no_source" in caplog.text
    assert "qhash=" in caplog.text and "qwords=" in caplog.text
    assert "كلام غريب" not in caplog.text
    assert question not in caplog.text
