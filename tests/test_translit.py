"""أسماء السور بالإنجليزي: الجدول، والحماية من المطابقة الغلط، والمسار كامل.

الجدول نفسه بيتختبر هنا (١١٤ سورة، مفيش مفتاح بيطابق سورتين، كل شكل مكتوب
بيروح لسورته)، والحماية بتتختبر بكلمات إنجليزي عادية لازم تفضل «مش سورة»،
والمسار من أول السؤال لحد التفسير بيتختبر على الراوتر وعلى /ask.
"""
import os

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)

import main  # noqa: E402
from rafiq import translit  # noqa: E402
from rafiq.core import normalize  # noqa: E402


# كلمات إنجليزي عادية. لو أي واحدة منها بقت مفتاح في الجدول، يبقى فيه
# مطابقة غلط مستنية تحصل في أول سؤال إنجليزي.
ENGLISH_WORDS = """
sad tin nas nun rum rad ala fat nor sura sar shar sin son sun man men god all
ill air ear eye way day night time life love you the and for not but with from
have this that what when where which who why how are was were will can may
read book word name story people world heart mind hand head home work food
water earth fire light dark good bad best more less very much many some any
""".split()


def test_table_has_one_entry_per_surah():
    assert len(translit.BASE) == 114
    assert translit.INDEX
    assert {s for s in translit.INDEX.values()} == set(range(1, 115))


def test_no_key_matches_two_surahs():
    # _build بيشيل أي مفتاح بيطابق أكتر من سورة، فالقايمة دي لازم تفضل فاضية.
    assert translit.DROPPED == {}
    seen = {}
    for key, surah in translit.INDEX.items():
        assert seen.setdefault(key, surah) == surah


def test_every_surah_has_several_spellings():
    per_surah = {}
    for key, surah in translit.INDEX.items():
        per_surah.setdefault(surah, set()).add(key)
    thin = {s: k for s, k in per_surah.items() if len(k) < 3}
    assert thin == {}


def test_no_english_word_is_a_key_except_the_documented_ones():
    clash = sorted(set(ENGLISH_WORDS) & set(translit.INDEX))
    # الأسماء اللي بتتصادم مع كلمة إنجليزي مسموحة في الجدول، بشرط تكون
    # محمية في AMBIGUOUS_BARE ومحتاجة «ال» أو كلمة دالة.
    assert set(clash) <= translit.AMBIGUOUS_BARE


def test_every_spelling_typed_alone_reaches_its_surah():
    """كل شكل في BASE بيروح لسورته، ما عدا الأسماء الملتبسة."""
    missed = []
    for surah, spellings in enumerate(translit.BASE, 1):
        for raw in spellings:
            got = translit.find(raw)
            if got and got[0] == surah:
                continue
            plain = translit._plain(raw)
            if plain in translit.AMBIGUOUS_BARE:
                # مقصود: «tin» لوحدها مش سورة، «at-tin» سورة.
                assert got is None, (raw, got)
                continue
            missed.append((surah, raw, got))
    assert missed == []


def test_the_forms_the_audit_named_work():
    cases = {
        "al-ikhlas": 112, "ikhlas": 112, "al ikhlas": 112, "al-ikhlaas": 112,
        "al-fatiha": 1, "fatiha": 1, "al fatihah": 1,
        "al-baqara": 2, "baqarah": 2, "baqara": 2,
        "yasin": 36, "ya-sin": 36, "yaseen": 36,
        "surat al kahf": 18, "tafsir surat al-ikhlas": 112,
        "al-mulk": 67, "el-ikhlas": 112, "alikhlas": 112,
    }
    for query, surah in cases.items():
        assert translit.find(query) == (surah, [], None), query


def test_ambiguous_names_need_an_article_or_a_cue():
    for bare in sorted(translit.AMBIGUOUS_BARE):
        assert translit.find(bare) is None, bare
    assert translit.find("at-tin") == (95, [], None)
    assert translit.find("an-nas") == (114, [], None)
    assert translit.find("surat sad") == (38, [], None)
    assert translit.find("surah an-nas") == (114, [], None)


def test_ordinary_english_never_becomes_a_surah():
    for query in (
        "I love you",
        "I feel sad",
        "nasty weather today",
        "getting better",
        "the tin foil",
        "what is the meaning of life",
        "who was muhammad",
        "muhammad ali was a boxer",
        "i read that nas is a word",
        "alas, we lost",
        "rumor has it",
        "radical idea",
        "sadness and joy",
        "nasal congestion",
        "the quran",
    ):
        assert translit.find(query) is None, query


def test_a_name_inside_a_longer_word_does_not_fire():
    for query in ("nasty", "getting", "ikhlasn't", "yasinful", "tinfoil"):
        assert translit.find(query) is None, query


def test_two_different_surahs_in_one_question_are_not_guessed():
    assert translit.find("al-fatiha or al-ikhlas") is None


def test_arabic_text_alone_is_left_to_the_arabic_index():
    assert translit.find("تفسير سورة الإخلاص") is None


# --- المسار الكامل -------------------------------------------------------

def test_router_answers_a_transliterated_surah():
    out = main.router.route("tafsir surat al-ikhlas")
    assert out["kind"] == "tafsir"
    assert out["surah"] == 112
    assert [a["ayah"] for a in out["ayahs"]] == [1, 2, 3, 4]


def test_router_still_asks_when_the_text_is_not_a_surah():
    out = main.router.route("I love you")
    assert out["kind"] == "clarify" and out["code"] == "NO_ANCHOR"


def test_ask_endpoint_serves_the_transliterated_surah():
    from fastapi.testclient import TestClient

    client = TestClient(main.app)
    r = client.post("/ask", headers={"X-App-Key": "test-key",
                                     "Content-Type": "application/json"},
                    json={"query": "surat al kahf"})
    assert r.status_code == 200
    body = r.json()
    assert body["kind"] == "tafsir" and body["surah"] == 18
    assert body["ayahs"] and body["total_ayahs"] == 110


def test_ask_endpoint_leaves_ordinary_english_alone():
    from fastapi.testclient import TestClient

    client = TestClient(main.app)
    r = client.post("/ask", headers={"X-App-Key": "test-key",
                                     "Content-Type": "application/json"},
                    json={"query": "I love you"})
    assert r.status_code == 200
    assert r.json()["kind"] == "clarify"


def test_fatwa_gate_still_wins_over_a_transliterated_surah():
    for query in ("is it haram to read surat al-ikhlas",
                  "هل يجوز قراءة سورة al-ikhlas"):
        out = main.router.route(query)
        assert out["kind"] == "refusal" and out["code"] == "FATWA", query


def test_arabic_surah_questions_are_unchanged():
    out = main.router.route("تفسير سورة الإخلاص")
    assert out["kind"] == "tafsir" and out["surah"] == 112
    assert normalize("تفسير سورة الإخلاص") == "تفسير سوره الاخلاص"


def test_cue_spellings_people_type():
    """«soorat» و«sourate» و«soura» و«sura» بتعدّي ككلمة دالة زي surat."""
    assert translit.find("soorat al-ikhlas") == (112, [], None)
    assert translit.find("sourate al-ikhlas") == (112, [], None)
    assert translit.find("soura al-kahf") == (18, [], None)
    assert translit.find("sura al-mulk") == (67, [], None)
    assert translit.find("soorah yasin") == (36, [], None)
    for cue in ("soorat", "sourate", "soura", "sura"):
        assert cue in translit.LATIN_CUES and cue in translit.STRONG_CUES
