"""آية واحدة بعينها في /chat: نص الآية والتفسير المحفوظ، من غير موديل.

الوعد الأساسي للتطبيق إن نص القرآن بالحرف. اللي يسأل «الآية ٢٥٥ من سورة
البقرة» لازم يشوف الآية نفسها، مش كلامًا عنها. الاختبارات دي بتقفل الباب ده
وبتتأكد إن الأوسع من آية واحدة (سورة كاملة، موضوع، سؤال فيه رقم بس) ما اتغيرش.
"""
import asyncio
import os

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)

import main  # noqa: E402
from rafiq import chat as chat_mod  # noqa: E402


class FakeClient:
    """عميل بديل: أي نداء للموديل بيتسجّل، ومفيش نداء شبكة."""

    def __init__(self, replies=()):
        self.replies = list(replies)
        self.calls = []

    async def complete(self, messages, model, max_tokens=600, temperature=0.1,
                       reasoning_effort=None):
        self.calls.append(messages[-1].get("content", ""))
        if not self.replies:
            raise chat_mod.ChatError("no_more_replies")
        return self.replies.pop(0)


def run(query, replies=()):
    fake = FakeClient(replies)
    svc = chat_mod.ChatService(main.router, main.retriever, main.quran, "", "",
                               client=fake)
    out = asyncio.get_event_loop().run_until_complete(svc.answer(query))
    return out, fake


def assert_deterministic_ayah(out, fake, surah, ayah):
    assert out["kind"] == "tafsir"
    assert out["generated"] is False
    assert out["decision"] == "deterministic_tafsir"
    assert out["surah"] == surah and out["ayah"] == ayah
    verse = main.quran.get(surah, ayah)
    assert verse and out["ayah_text"] == verse
    # نص الآية بيرجع في ayah_text، والتطبيق بيرسمه من نسخته (زي باقي ردود
    # الآية الواحدة في المشروع)، وtext بيفتح بالمرجع وبعده التفسير المحفوظ.
    assert verse not in out["text"]
    assert out["text"].startswith("سورة ")
    stored = main.retriever.store.get(surah, ayah)
    assert stored and stored in out["text"]
    assert fake.calls == []


def test_bare_arabic_ayah_number_is_answered_with_the_verse():
    out, fake = run("الآية ٢٥٥ من سورة البقرة")
    assert_deterministic_ayah(out, fake, 2, 255)


def test_ayah_number_with_the_word_tafsir_is_answered_with_the_verse():
    out, fake = run("تفسير الآية ٢٥٥ من سورة البقرة")
    assert_deterministic_ayah(out, fake, 2, 255)


def test_transliterated_surah_name_plus_a_number_is_answered_with_the_verse():
    out, fake = run("surat al-baqara 255")
    assert_deterministic_ayah(out, fake, 2, 255)


def test_out_of_range_ayah_is_a_clean_not_found():
    out, fake = run("الآية ٣٠٠ من سورة البقرة")
    assert out["kind"] == "notfound"
    assert out["code"] == "AYAH_NOT_FOUND"
    assert out["generated"] is False
    assert "٢٨٦" in out["text"]
    assert out.get("ayah_text") is None
    assert fake.calls == []


def test_a_question_that_merely_mentions_a_number_still_goes_to_the_model():
    reply = '{"in_scope": true, "answer": "الرقم تسعتاشر بيتكرر في مواضع، ومش مقصود بيه آية واحدة."}'
    out, fake = run("هل الرقم ١٩ له معنى خاص في القرآن", [reply])
    assert out.get("ayah_text") is None
    assert out.get("decision") != "deterministic_tafsir"
    assert len(fake.calls) == 1
    assert out["kind"] == "answer" and out["generated"] is True


def test_a_whole_surah_question_is_not_turned_into_a_single_ayah_lookup():
    out, fake = run("تفسير سورة الإخلاص",
                    ['{"in_scope": true, "answer": "سورة الإخلاص عن التوحيد."}'])
    assert out.get("ayah_text") is None
    assert out.get("surah") is None and out.get("ayah") is None
    assert len(fake.calls) == 1
