"""اختبارات رد التفسير لآية محددة: نص الآية من quran.json، والتفسير ما يكونش فاضي."""
import asyncio
import os

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)

import main  # noqa: E402
from rafiq import chat as chat_mod  # noqa: E402

QURAN = main.quran
AYAH_CASES = [(2, 255, "فسر لي آية الكرسي"), (1, 1, "فسر سورة الفاتحة، الآية ١"),
              (112, 1, "تفسير سورة الإخلاص الآية ١")]


class QuotingClient:
    """موديل بيكتب نص الآية جوه رده، زي اللي البوابة كانت بتشيله ويسيب رد فاضي."""

    def __init__(self):
        self.calls = 0

    async def complete(self, messages, model, **kwargs):
        self.calls += 1
        text = messages[-1]["content"]
        surah, ayah = AYAH_CASES[min(self.calls - 1, len(AYAH_CASES) - 1)][:2]
        ayah_text = QURAN.get(surah, ayah)
        return '{"in_scope": true, "answer": "الآية بتقول %s وده معناه كده."}' % ayah_text


class CleanClient:
    def __init__(self, answer):
        self.answer = answer
        self.calls = 0

    async def complete(self, messages, model, **kwargs):
        self.calls += 1
        return '{"in_scope": true, "answer": "%s"}' % self.answer


class DeadClient:
    def __init__(self):
        self.calls = 0

    async def complete(self, *args, **kwargs):
        self.calls += 1
        raise chat_mod.ChatError("network")


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def ask(query, client):
    svc = chat_mod.ChatService(main.router, main.retriever, QURAN, "", "", client=client)
    return run(svc.answer(query))


def assert_real_tafsir(out, surah, ayah):
    assert out, "رد فاضي"
    assert out["text"].strip(), out
    assert out["tafsir"].strip(), out
    assert out["ayah_text"] == QURAN.get(surah, ayah)
    # نص الآية في ayah_text بس: التطبيق بيقراه من نسخته. text بيفتح بالمرجع
    # وبعده الشرح، عشان السؤال «ما تفسير …» ياخد تفسيرًا.
    assert QURAN.get(surah, ayah) not in out["text"]
    assert out["text"].startswith("سورة "), out["text"]
    assert "\n" in out["text"], out["text"]
    assert out["grounded_on"], out


def test_tafsir_survives_a_model_that_quotes_the_ayah():
    client = QuotingClient()
    for surah, ayah, query in AYAH_CASES:
        out = ask(query, client)
        assert_real_tafsir(out, surah, ayah)
        assert out["kind"] == "tafsir" and out["generated"] is False, out["kind"]


def test_tafsir_survives_a_dead_model():
    for surah, ayah, query in AYAH_CASES:
        out = ask(query, DeadClient())
        assert_real_tafsir(out, surah, ayah)
        # الموديل ما كتبش حاجة: التفسير المحفوظ نفسه هو اللي بيتقرا ويسمع.
        assert out["tafsir"] in out["text"], out["text"]


def test_tafsir_with_a_clean_model_answer_keeps_it_out_of_the_tafsir():
    # كلام الموديل مايدخلش نص التفسير: حقل منفصل معلَّم، والتفسير نص الملف.
    explanation = "الآية بتتكلم عن عظمة الله وقيوميته، والتطبيق بيعرض تفسيرها كامل."
    out = ask("فسر لي آية الكرسي", CleanClient(explanation))
    assert_real_tafsir(out, 2, 255)
    assert out["kind"] == "tafsir" and out["generated"] is False
    assert out["tafsir"] == main.store._map[(2, 255)]
    assert explanation not in out["text"]
    assert explanation not in out["tafsir"]
    assert out["explanation"] == explanation
    assert out["explanation_label"]


def test_tafsir_text_is_identical_every_run():
    # نفس السؤال خمس مرات بموديل بيعيد الصياغة كل مرة: التفسير ثابت حرفيًا.
    stored = main.store._map[(2, 255)]
    runs = [ask("ايه تفسير آية الكرسي", CleanClient(
        "لكن الله الذي لا يستحق الألوهية غيره، الحي القيوم %d" % i)) for i in range(5)]
    assert len({r["tafsir"] for r in runs}) == 1
    for r in runs:
        assert r["tafsir"] == stored
        assert "لكن الله الذي" not in r["text"]


def test_surah_level_tafsir_has_text_and_tafsir():
    explanation = "سورة الفاتحة بتجمع توحيد الله وطلب الهداية، والتطبيق بيعرض تفسيرها كامل."
    out = ask("تفسير سورة الفاتحة", CleanClient(explanation))
    assert out["text"].strip()
    assert out["tafsir"].strip()
    assert out["grounded_on"]


def test_ayah_text_is_never_invented():
    # مهما كتب الموديل، النص اللي بيتعرض هو نص الملف بالحرف.
    out = ask("فسر لي آية الكرسي", CleanClient("الآية عن قيومية الله سبحانه."))
    assert out["ayah_text"] == QURAN.get(2, 255)
    assert "سورة البقرة، الآية ٢٥٥" in out["text"]


def test_mixed_question_keeps_the_tafsir_verbatim():
    # سؤال مختلط (تفسير + جزء بره المصدر): نص التفسير زي ما هو، والجزء
    # الناقص بيتقال في text بره نص التفسير.
    out = ask("ايه تفسير آية الكرسي وكم مرة تقرأ في اليوم",
              CleanClient("آية الكرسي بتتكلم عن قيومية الله."))
    assert out["kind"] == "tafsir"
    assert out["tafsir"] == main.store._map[(2, 255)]
    assert out["text"].startswith("سورة البقرة، الآية ٢٥٥")
