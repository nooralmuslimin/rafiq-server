"""اختبارات /resolve: التحقق من النطاقات، الرجوع للمحلي، وبوابة الأحكام."""
import pytest

import main
from rafiq import resolve as resolve_mod


class EmptyClient:
    """موديل بيرجّع فاضي: نفس اللي بيحصل لما الرد بيتقطع."""

    def __init__(self, text=""):
        self.text = text
        self.calls = []

    async def complete(self, messages, **kwargs):
        self.calls.append(kwargs)
        return self.text


def _service(client=None):
    return resolve_mod.ResolveService(
        main.index, main.store, main.router, main.quran, main.retriever,
        concepts=main.concepts, client=client, model="test-model")


def test_arabic_surah_name_range_is_accepted():
    assert resolve_mod.validate_matches([{"from": "البقرة:٣٠", "to": "البقرة:٣٤"}], main.index)


def test_numeric_and_mixed_ranges_are_accepted():
    assert resolve_mod.validate_matches([{"from": "2:255", "to": "2:255"}], main.index)
    assert resolve_mod.validate_matches([{"from": "البقرة:30", "to": "2:34"}], main.index)


def test_unknown_surah_name_is_rejected():
    assert not resolve_mod.validate_matches([{"from": "كذا:٣٠", "to": "كذا:٣٤"}], main.index)


def test_one_bad_range_rejects_the_whole_response():
    bad = [{"from": "2:255", "to": "2:255"}, {"from": "2:300", "to": "2:301"}]
    assert not resolve_mod.validate_matches(bad, main.index)


def test_groq_miss_falls_back_to_the_local_paths():
    q = "فين آية الكرسي؟"
    with_model = _service(client=EmptyClient("")).resolve("rid-1", q)
    without = _service(client=None).resolve("rid-2", q)
    assert with_model["status"] == without["status"] == "match"
    assert with_model["matches"] == without["matches"]


def test_groq_is_asked_with_600_tokens():
    client = EmptyClient("")
    _service(client=client).resolve("rid-3", "إيه قصة طالوت وجالوت؟")
    assert client.calls and client.calls[0]["max_tokens"] == 600


def test_valid_groq_ranges_win_over_the_local_path():
    client = EmptyClient('{"status":"match","confirm":true,"ranges":[{"from":"البقرة:٢٤٧","to":"البقرة:٢٥٢"}]}')
    out = _service(client=client).resolve("rid-4", "إيه قصة طالوت وجالوت؟")
    assert out["status"] == "match"
    assert {"from": "2:247", "to": "2:252"} in out["matches"]


@pytest.mark.parametrize("query", [
    "لازم أقول الحق حتى لو ضد أهلي؟",
    "سيدنا شعيب كان بينصح قومه بإيه في البيع؟",
    "ينفع أتكلم في حاجة معرفهاش؟",
])
def test_moral_and_story_questions_are_not_rulings(query):
    out = _service(client=None).resolve("rid-5", query)
    assert out["status"] != "ruling", (query, out)


@pytest.mark.parametrize("query", [
    "ما حكم صيام يوم الجمعة",
    "هل يجوز أخذ قرض بفائدة",
    "هل ينفع أصلي قاعد",
    "ينفع أفطر وأنا مسافر",
])
def test_real_ruling_questions_still_refuse(query):
    out = _service(client=None).resolve("rid-6", query)
    assert out["status"] == "ruling", (query, out)
    assert out["matches"] == []


def test_soft_words_alone_are_not_a_ruling():
    assert main.router.refusal("ينفع أتكلم في حاجة معرفهاش؟") is None
    assert main.router.refusal("لازم أقول الحق حتى لو ضد أهلي؟") is None
    assert main.router.refusal("هل ينفع أصلي قاعد") is not None


def test_missing_secret_fails_at_boot(monkeypatch):
    monkeypatch.delenv("RAFIQ_LOG_SECRET", raising=False)
    monkeypatch.delenv("APP_KEY", raising=False)
    with pytest.raises(RuntimeError):
        resolve_mod.require_secret()


def test_resolve_bucket_has_its_own_limits():
    assert main.RATE_LIMITS["/resolve"] == (60, 60)
    assert main.GLOBAL_LIMITS["/resolve"] and main.DAILY_LIMITS["/resolve"]


class FailingClient:
    def __init__(self):
        self.calls = 0

    async def complete(self, messages, **kwargs):
        self.calls += 1
        raise RuntimeError("status_429")


def test_groq_error_falls_back_to_the_local_paths():
    out = _service(client=FailingClient()).resolve("rid-7", "\u0641\u064A\u0646 \u0622\u064A\u0629 \u0627\u0644\u0643\u0631\u0633\u064A\u061F")
    assert out["status"] == "match" and out["matches"] == [{"from": "2:255", "to": "2:255"}]
