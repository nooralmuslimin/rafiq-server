"""سجل المفاهيم: المستويات التلاتة، والراوتر ما يخطفش أسئلة التفسير ولا الحكم."""
import asyncio
import json
import os

import pytest

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)

import main  # noqa: E402
from rafiq import chat as chat_mod  # noqa: E402
from rafiq import concepts as concepts_mod  # noqa: E402


class Dead:
    """مفيش موديل في الاختبارات دي: أي نداء بيتحوّل لخطأ صريح."""

    async def complete(self, *a, **k):
        raise chat_mod.ChatError("status_429")


def service():
    return chat_mod.ChatService(
        main.router, main.retriever, main.quran, "", "", client=Dead(),
        adhkar=main.adhkar, evidence_enabled=True, concepts=main.concepts)


def ask(query):
    return asyncio.get_event_loop().run_until_complete(service().answer(query))


# --------------------------------------------------------------- المطابقة

def test_preposition_prefix_is_matched():
    # «بالتقوى» و«للصبر» بيوصلوا للمفهوم زي الكلمة المجردة.
    assert main.concepts.find("ايه معنى بالتقوى")["name"] == "التقوى"
    assert main.concepts.find("ما المقصود بالإحسان")["name"] == "الإحسان"


def test_bare_dhikr_is_not_an_alias():
    # «ذكر» فعل/اسم بمعنى الإشارة، فمش اسم بديل لمفهوم الذكر.
    keys = {concepts_mod.norm(k) for k in main.concepts.by_key}
    assert "ذكر" not in keys


def test_mention_question_lands_on_the_mentioned_concept():
    # «فين ذكر الصبر» عن الصبر، مش عن الذكر.
    assert main.concepts.find("فين ذكر الصبر في القرآن")["name"] == "الصبر"


def test_every_definition_is_null_until_reviewed():
    # مفيش تعريف مكتوب بإيدينا: التعريف مايجيش غير من data/concept_review.json.
    for item in main.concepts.items:
        assert item.get("definition") is None, item["name"]
        assert item.get("level") in (2, 3), item["name"]


def test_relations_are_mentioned_or_thematic_only():
    # «mentioned» معناها الكلمة موجودة في الآية، و«thematic» من فهرس الموضوعات.
    # مفيش «defines» ولا «commands» قبل مراجعة بشرية.
    for item in main.concepts.items:
        for verse in item.get("verses") or []:
            assert verse["relation"] in ("mentioned", "thematic"), item["name"]


# ----------------------------------------------------------------- الردود

def test_level_two_says_there_is_no_sourced_definition():
    out = ask("ايه معنى التقوى")
    assert out["code"] == "CONCEPT_THEMATIC"
    assert out["concept_level"] == 2
    assert out["text"].startswith("مفيش عندي تعريف مسنَد ومراجَع لـ«التقوى» لحد دلوقتي.")
    assert "سورة البقرة" in out["text"]
    assert "مش تعريف" in out["text"]
    # كلام عن اللي عندنا، مش عن المصادر: عندنا مرشّحين لسه مااتراجعوش.
    assert "المصادر اللي عندي مش بتعرّف" not in out["text"]


def test_level_three_is_about_the_text_we_ship():
    out = ask("ايه معنى الورع")
    assert out["code"] == "CONCEPT_NOTHING"
    assert out["concept_level"] == 3
    assert "مش موجودة في نص القرآن اللي عندي" in out["text"]


def test_prayer_has_real_verses_from_the_text():
    # الصلاة كانت بتقع level 3 وهي في النص مئات المرات.
    item = main.concepts.find("ايه معنى الصلاة")
    assert item["name"] == "الصلاة"
    assert len(item["verses"]) >= 5
    assert all(v["relation"] == "mentioned" for v in item["verses"][:5])


def test_only_words_absent_from_the_text_fall_to_level_three():
    empty = [i["name"] for i in main.concepts.items if i["level"] == 3]
    assert sorted(empty) == ["التوحيد", "الورع"]


def test_oath_plural_is_not_faith():
    # «أيمانكم» (الحلف) مش «إيمانكم» (التصديق).
    item = main.concepts.find("ايه معنى الإيمان")
    refs = {v["ref"] for v in item["verses"]}
    assert "5:89" not in refs


def test_places_question_answers_about_the_concept():
    out = ask("فين ذكر الصبر في القرآن")
    assert out["concept"] == "الصبر"
    assert out["code"] == "CONCEPT_THEMATIC"


# ------------------------------------------------- مايتخطفش من قنوات تانية

def test_ayah_tafsir_is_not_hijacked():
    out = ask("ايه تفسير آية الكرسي")
    assert out["kind"] == "tafsir"
    assert out.get("concept") is None


def test_quoted_verse_is_not_hijacked():
    out = ask("ما معنى قوله تعالى إن الله مع الصابرين")
    assert out["kind"] == "tafsir"


def test_fatwa_still_refuses():
    out = ask("ما حكم الصبر")
    assert out["kind"] == "refusal"
    assert out["code"] == "FATWA"


def test_greeting_still_greets():
    out = ask("السلام عليكم")
    assert out["kind"] == "greeting"


# ------------------------------------------- حواجز من كلام المراجعة (فحص ثابت)

def test_explicit_tafsir_request_is_not_a_concept():
    # «فسر لي معنى التقوى»: طلب تفسير صريح، فبيروح لطريق التفسير (وهنا مفيش
    # مصدر بيغطي، فبيرجّع no_context)، مش لسجل المفاهيم.
    out = ask("فسر لي معنى التقوى")
    assert out.get("concept") is None
    assert not str(out.get("code") or "").startswith("CONCEPT_")


def test_quote_marker_blocks_concept_even_when_verse_is_not_found():
    # اقتباس ناقص مالوش موضع في المصحف: برضه مش سؤال مفهوم. الدليل إن الطلب
    # راح للموديل (اللي هنا بيرفض) بدل ما سجل المفاهيم يجاوب من غير موديل.
    assert main.concepts.match("ما معنى قوله تعالى الصابرين") is not None
    with pytest.raises(chat_mod.ChatError):
        ask("ما معنى قوله تعالى الصابرين")


def test_adhkar_intent_beats_concept_alias():
    for q in ("ما معنى الأذكار", "اشرح لي ذكر الصباح"):
        out = ask(q)
        assert out.get("concept") is None, q
        assert out.get("code") == "ADHKAR", q


def test_mention_of_patience_still_reaches_the_concept():
    out = ask("فين ذكر الصبر في القرآن")
    assert out["concept"] == "الصبر"


def test_tafsir_span_is_bound_to_a_shown_verse():
    out = ask("ايه معنى التقوى")
    shown = {r["ayah"] for r in out["grounded_on"]}
    assert shown, out
    assert all(r["surah"] == 2 for r in out["grounded_on"])
    # الآية اللي التفسير عليها لازم تكون من الآيات المعروضة في النص
    assert "وفي التفسير الميسر عند" in out["text"]


def test_level_one_needs_a_cited_reviewed_fingerprinted_definition():
    doc = {"concepts": [{
        "name": "التقوى", "aliases": ["تقوى"], "level": 1, "scope": "s",
        "verses": [{"ref": "2:177", "relation": "thematic"}],
        "tafsir_map": [{"ref": "2:177", "span": "شرح"}],
        "definition": {"text": "تعريف", "source": {"book": "كتاب", "locator": "1:2"},
                       "reviewed_by": "فلان", "reviewed_on": "2026-12-07",
                       "candidate": 0, "fingerprint": "غير مطابق"},
    }]}
    out = concepts_mod.Concepts(doc=doc).reply(doc["concepts"][0], "definition",
                                               surah_name=lambda s: "البقرة")
    assert out["concept_level"] == 2  # بصمة مش مطابقة = مفيش تعريف

    good = concepts_mod.fingerprint("تعريف", 0)
    doc["concepts"][0]["definition"]["fingerprint"] = good
    out = concepts_mod.Concepts(doc=doc).reply(doc["concepts"][0], "definition",
                                               surah_name=lambda s: "البقرة")
    assert out["concept_level"] == 1
    assert out["source"]["book"] == "كتاب"


def test_definition_without_reviewer_is_refused():
    doc = {"concepts": [{
        "name": "التقوى", "aliases": ["تقوى"], "level": 1, "scope": "s",
        "verses": [], "tafsir_map": [],
        "definition": {"text": "تعريف", "source": {"book": "كتاب", "locator": "1:2"},
                       "candidate": 0,
                       "fingerprint": concepts_mod.fingerprint("تعريف", 0)},
    }]}
    out = concepts_mod.Concepts(doc=doc).reply(doc["concepts"][0], "definition")
    assert out["concept_level"] == 3


def test_trace_is_per_request_not_per_service():
    # طلبين متقاطعين على نفس الكائن مايقراش تتبع بعضهما.
    svc = service()

    async def one(tag):
        svc.last_trace = {}
        svc.last_trace["tag"] = tag
        await asyncio.sleep(0)
        return svc.last_trace.get("tag")

    a, b = asyncio.get_event_loop().run_until_complete(
        asyncio.gather(one("a"), one("b")))
    assert (a, b) == ("a", "b")


def test_two_concurrent_answers_do_not_mix():
    async def run():
        svc = service()
        return await asyncio.gather(
            svc.answer("ما حكم الصبر في سورة البقرة"),
            svc.answer("ايه معنى التقوى"),
        )
    mixed, concept = asyncio.get_event_loop().run_until_complete(run())
    assert mixed["kind"] == "refusal"         # «ما حكم»: رفض الحكم
    assert mixed["code"] == "FATWA"
    assert concept["code"] == "CONCEPT_THEMATIC"
    assert concept["concept"] == "التقوى"


# ---------- الكلمة المسؤول عنها في السؤال ----------

def test_asked_word_in_another_word_does_not_hijack_the_answer():
    # «معنى كلمة الحرام في القرآن»: المطابقة على «القرآن» غلط، الحرام هو المسؤول.
    assert main.concepts.match("ايه معنى كلمة الحرام في القرآن") is None


def test_asked_concept_still_fires_on_its_own_name():
    for q, name in [("ايه معنى القرآن", "القرآن"),
                    ("ايه معنى كلمة الصبر في سورة البقرة", "الصبر"),
                    ("ما معنى التقوى في القرآن", "التقوى"),
                    ("ايه معنى كلمة الإخلاص", "الإخلاص")]:
        hit = main.concepts.match(q)
        assert hit, q
        assert hit[0]["name"] == name, (q, hit[0]["name"])


def test_word_with_no_concept_record_is_not_answered_as_another_concept():
    # الحرام مش في سجل المفاهيم: مايتجاوبش عنه بمفهوم تاني اتذكر في السؤال.
    assert main.concepts.match("ايه معنى الحرام") is None


def test_two_concepts_in_one_question_do_not_pick_one_silently():
    assert main.concepts.match("ايه معنى الصبر والتقوى") is None
    # سؤال موضوعي عن مفهوم واحد بيفضل شغال.
    hit = main.concepts.match("فين ذكر الصبر")
    assert hit and hit[0]["name"] == "الصبر"


def test_definite_form_reaches_its_concept():
    # الناس بتكتب الاسم معرّف: «الكريم» مش «كريم».
    for q, name in [("ايه معنى الكريم", "الكرم"), ("ايه معنى الولي", "الولاية"),
                    ("ايه معنى العدو", "العداوة")]:
        hit = main.concepts.match(q)
        assert hit and hit[0]["name"] == name, (q, hit and hit[0]["name"])


def test_every_definite_form_lands_on_its_own_concept():
    wrong = []
    for item in main.concepts.items:
        for key in [item.get("name")] + list(item.get("aliases") or []):
            if not key or key.startswith("ال"):
                continue
            hit = main.concepts.match("ايه معنى ال" + key)
            if hit and hit[0] is not item:
                wrong.append((item["name"], "ال" + key, hit[0]["name"]))
    assert wrong == [], wrong


def test_asked_word_in_a_named_surah_stays_on_the_word():
    # «معنى كلمة الصبر في سورة البقرة»: الجواب عن الصبر، ومواضعه في البقرة.
    out = ask("ايه معنى كلمة الصبر في سورة البقرة")
    assert out["concept"] == "الصبر", out
    assert out["grounded_on"], out
    assert {r["surah"] for r in out["grounded_on"]} == {2}, out["grounded_on"]


def test_asked_word_with_no_places_in_the_surah_says_so():
    out = ask("ايه معنى كلمة الصبر في سورة يس")
    assert out["concept"] == "الصبر"
    assert out["code"] == "CONCEPT_NO_PLACES", out
    assert "مفيش عندي مواضع" in out["text"] and "يس" in out["text"]
    assert out["grounded_on"] == []


def test_tafsir_of_a_surah_is_still_a_tafsir():
    out = ask("ايه تفسير سورة البقرة")
    assert out["kind"] == "tafsir", out
    assert out["tafsir"] and out["grounded_on"]
