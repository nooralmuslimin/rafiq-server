"""سجل المفاهيم: المستويات التلاتة، والراوتر ما يخطفش أسئلة التفسير ولا الحكم."""
import asyncio
import json
import os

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


def test_relations_are_thematic_only():
    for item in main.concepts.items:
        for verse in item.get("verses") or []:
            assert verse["relation"] == "thematic", item["name"]


# ----------------------------------------------------------------- الردود

def test_level_two_says_there_is_no_sourced_definition():
    out = ask("ايه معنى التقوى")
    assert out["code"] == "CONCEPT_THEMATIC"
    assert out["concept_level"] == 2
    assert out["text"].startswith("المصادر اللي عندي مش بتعرّف «التقوى» بكلمة.")
    assert "سورة البقرة" in out["text"]
    assert "مش تعريف" in out["text"]


def test_level_three_says_our_sources_hold_nothing():
    out = ask("ايه معنى الورع")
    assert out["code"] == "CONCEPT_NOTHING"
    assert out["concept_level"] == 3
    assert "مفيش عندي مواضع" in out["text"]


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
