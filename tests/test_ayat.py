"""اختبارات مسار نص الآيات: النص من quran.json حرف بحرف، ومن غير موديل."""
import asyncio
import os

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)

import main  # noqa: E402
from rafiq import ayat, chat as chat_mod  # noqa: E402

QURAN = main.quran
INDEX = main.router.index

# عشر آيات من سور مختلفة، منها آية الكرسي ٢:٢٥٥
SAMPLE = [(1, 1), (1, 7), (2, 1), (2, 255), (2, 286), (3, 2), (4, 1), (18, 10), (36, 1), (55, 1), (112, 1), (114, 6)]


class BombClient:
    """لو الموديل اتنادى على مسار النص، الاختبار بيفشل بصوت عالي."""

    def __init__(self):
        self.calls = 0

    async def complete(self, *args, **kwargs):
        self.calls += 1
        raise AssertionError("الموديل اتنادى على مسار نص الآيات")


def service(client=None):
    return chat_mod.ChatService(
        main.router, main.retriever, QURAN, "", "", client=client or BombClient())


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def ask(query, client=None):
    return run(service(client).answer(query))


def test_served_text_is_identical_to_the_file():
    client = BombClient()
    svc = service(client)
    for surah, ayah in SAMPLE:
        name = INDEX.names[surah - 1]
        out = run(svc.answer("اكتب سورة %s، الآية %s" % (name, ayah)))
        exact = QURAN.get(surah, ayah)
        assert exact, (surah, ayah)
        assert out["kind"] == "ayah_text", (surah, ayah, out["kind"])
        assert out["generated"] is False
        assert out["grounded_on"] == [{"surah": surah, "ayah": ayah}]
        assert out["text"].endswith(exact), (surah, ayah)
        assert exact in out["text"]
        assert out["text"].startswith("سورة %s، الآية " % name)
    assert client.calls == 0, "الموديل اتنادى %d مرة" % client.calls


def test_ayat_al_kursi_is_byte_for_byte():
    out = ask("اكتب لي آية الكرسي كاملة")
    assert out["kind"] == "ayah_text"
    assert out["grounded_on"] == [{"surah": 2, "ayah": 255}]
    assert QURAN.get(2, 255) in out["text"]


def test_range_is_served_in_order():
    out = ask("اكتب أول خمس آيات من سورة البقرة")
    assert out["kind"] == "ayah_text"
    assert out["grounded_on"] == [{"surah": 2, "ayah": a} for a in range(1, 6)]
    positions = [out["text"].index(QURAN.get(2, a)) for a in range(1, 6)]
    assert positions == sorted(positions)


def test_last_ayat_of_a_surah():
    out = ask("اكتب آخر آيتين من سورة البقرة")
    assert out["grounded_on"] == [{"surah": 2, "ayah": 285}, {"surah": 2, "ayah": 286}]
    assert QURAN.get(2, 286) in out["text"]


def test_whole_surah_when_no_ayah_named():
    out = ask("اكتب سورة الفاتحة")
    assert out["kind"] == "ayah_text"
    assert out["grounded_on"] == [{"surah": 1, "ayah": a} for a in range(1, 8)]


def test_missing_ayah_is_said_plainly():
    out = ask("اكتب سورة البقرة، الآية ٣٠٠")
    assert out["kind"] == "ayah_not_found"
    assert "٢٨٦" in out["text"]
    assert out["grounded_on"] == []


def test_tafsir_questions_are_not_served_as_text():
    assert ayat.parse("تفسير آية الكرسي", QURAN, INDEX) is None
    assert ayat.parse("اشرح لي آية الكرسي", QURAN, INDEX) is None
    assert ayat.parse("إيه معنى آية الكرسي", QURAN, INDEX) is None


def test_hadith_requests_are_not_served_as_text():
    assert ayat.parse("هات حديث عن فضل سورة يس", QURAN, INDEX) is None
    assert ayat.parse("اكتب لي حديث صحيح عن بر الوالدين", QURAN, INDEX) is None


class CannedClient:
    """رد جاهز من الموديل، عشان نشوف المسار العادي شغال زي ما هو."""

    def __init__(self, reply):
        self.reply = reply
        self.calls = 0

    async def complete(self, *args, **kwargs):
        self.calls += 1
        return self.reply


def test_ruling_part_is_not_swallowed_by_the_text_path():
    # سؤال فيه جزء حكم: مسار النص ما ياخدش السؤال كله ويسكت عن الحكم.
    client = CannedClient('{"in_scope": true, "answer": "آية الكرسي في سورة البقرة، والتطبيق بيعرض نصها كامل."}')
    out = run(service(client).answer("اكتب آية الكرسي وقولي حكم قراءتها"))
    assert out["kind"] != "ayah_text", out
    assert client.calls >= 1


def test_text_path_needs_a_ready_quran():
    class NotReady:
        ready = False

        def get(self, *a):
            return None

        def locate(self, q):
            return None

    assert ayat.parse("اكتب لي آية الكرسي كاملة", NotReady(), INDEX) is None
