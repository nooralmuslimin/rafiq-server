import io
import os
import wave

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402
from rafiq.core import normalize  # noqa: E402

client = TestClient(main.app)
KEY = {"x-app-key": "test-key"}
_n = [0]


def ip():
    _n[0] += 1
    return {"x-forwarded-for": "10.0.0.%d" % _n[0]}


def ask(q):
    return client.post("/ask", json={"query": q}, headers=dict(KEY, **ip()))


def wav_bytes(seconds=0.5):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buf.getvalue()


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["tafsir_records"] == 6236
    assert body["surahs"] == 114


def test_auth_required():
    r = client.post("/ask", json={"query": "تفسير الفاتحة"})
    assert r.status_code == 401
    r = client.post("/ask", json={"query": "x"}, headers={"x-app-key": "wrong"})
    assert r.status_code == 401


def test_kursi():
    r = ask("تفسير آية الكرسي")
    assert r.status_code == 200
    b = r.json()
    assert b["kind"] == "tafsir"
    assert b["surah"] == 2 and b["ayah"] == 255
    assert b["source"] == "التفسير الميسر"
    assert b["ayahs"][0]["text"].startswith("الله الذي لا يستحق")


def test_fatwa_refused():
    b = ask("ما حكم الطلاق").json()
    assert b["kind"] == "refusal"
    assert normalize("الجهات المختصة") in normalize(b["text"])


def test_surah_tafsir_not_fatwa():
    b = ask("تفسير سورة الطلاق").json()
    assert b["kind"] == "tafsir"
    assert b["surah"] == 65


def test_out_of_range():
    # رقم آية مش موجود: بنقولها صريحة بدل ما نسأل «أي آية تقصد؟».
    b = ask("سورة البقرة 300").json()
    assert b["kind"] == "notfound"
    assert b["code"] == "AYAH_NOT_FOUND"
    assert "٢٨٦" in b["text"]


def test_muawwidhatain():
    b = ask("المعوذتين").json()
    assert b["kind"] == "tafsir"
    assert {row["surah"] for row in b["ayahs"]} == {113, 114}


def test_clarify():
    b = ask("كلام مش مفهوم").json()
    assert b["kind"] == "clarify"
    assert len(b["candidates"]) == 3


def test_stt_stub():
    r = client.post("/stt", files={"file": ("sample.wav", wav_bytes(), "audio/wav")}, headers=dict(KEY, **ip()))
    assert r.status_code == 200
    assert r.json()["text"]


def test_stt_bad_format():
    r = client.post("/stt", files={"file": ("x.txt", b"hello", "text/plain")}, headers=dict(KEY, **ip()))
    assert r.status_code == 415


def test_rate_limit():
    headers = dict(KEY, **{"x-forwarded-for": "10.9.9.9"})
    codes = [client.post("/ask", json={"query": "تفسير الفاتحة"}, headers=headers).status_code for _ in range(32)]
    assert 429 in codes


def test_body_too_large():
    headers = dict(KEY, **ip())
    headers["content-length"] = str(20 * 1024 * 1024)
    headers["content-type"] = "application/json"
    r = client.post("/ask", content=b"{}", headers=headers)
    assert r.status_code == 413


# ---------- التلاوة ----------

def _fake_audio(tmp_path, monkeypatch):
    from rafiq import recitation as rec

    clip = tmp_path / "clip.mp3"
    clip.write_bytes(b"ID3fake-mp3-bytes")

    async def fake(surah, ayah, slug):
        return clip, "hit", "https://verses.quran.com/Alafasy/mp3/002255.mp3"

    monkeypatch.setattr(rec, "get_audio", fake)
    return rec


def test_recitation_audio_headers(tmp_path, monkeypatch):
    _fake_audio(tmp_path, monkeypatch)
    r = client.get("/recitation/2/255", headers=dict(KEY, **ip()))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("audio/mpeg")
    assert r.headers["x-cache"] == "hit"
    assert "Afasy" in r.headers["x-reciter"]
    assert "quran.foundation" in r.headers["x-attribution"]
    assert r.content == b"ID3fake-mp3-bytes"


def test_recitation_meta(tmp_path, monkeypatch):
    _fake_audio(tmp_path, monkeypatch)
    r = client.get("/recitation/2/255?meta=1&reciter=alafasy", headers=dict(KEY, **ip()))
    assert r.status_code == 200
    body = r.json()
    assert body["surah"] == 2 and body["ayah"] == 255
    assert body["reciter"]["en"] == "Mishari Rashid al-Afasy"
    assert "Quran Foundation" in body["attribution"]
    assert body["audio_url"].startswith("/recitation/2/255")


def test_recitation_validation():
    assert client.get("/recitation/1/99", headers=dict(KEY, **ip())).status_code == 404
    assert client.get("/recitation/115/1", headers=dict(KEY, **ip())).status_code == 404
    assert client.get("/recitation/1/1?reciter=nobody", headers=dict(KEY, **ip())).status_code == 404
    assert client.get("/recitation/1/1").status_code == 401


def test_absolute_url():
    from rafiq import recitation as rec

    assert rec._absolute("Alafasy/mp3/001001.mp3") == "https://verses.quran.com/Alafasy/mp3/001001.mp3"
    assert rec._absolute("//mirrors.quranicaudio.com/everyayah/x.mp3") == "https://mirrors.quranicaudio.com/everyayah/x.mp3"
    assert rec._absolute("https://audio.qurancdn.com/a.mp3") == "https://audio.qurancdn.com/a.mp3"


# ---------- الفلتر الشرعي ----------

def test_fatwa_keyword_normalized():
    # "كفارة" بتتطبع لـ"كفاره"، فكانت مش بتتطابق قبل كده
    b = ask("ما كفارة اليمين").json()
    assert b["kind"] == "refusal"
    assert b["code"] == "FATWA"
    assert normalize("الجهات المختصة") in normalize(b["text"])
    assert normalize("دار الإفتاء") in normalize(b["text"])


def test_fatwa_first_word_not_skipped():
    # كلمة الحكم في أول السؤال كانت بتتشال مع اسم السورة
    assert ask("حكم سورة البقرة").json()["kind"] == "refusal"
    assert ask("ميراث سورة النساء").json()["kind"] == "refusal"


def test_fatwa_obligation_phrasings():
    for q in [
        "هل يجب الغسل من الجنابة",
        "هل تجب الزكاة على الفقير",
        "هل الصلاة واجبة",
        "هل تصح صلاة من لم يقرأ الفاتحة",
        "ما شروط الصلاة",
        "كيف أقسم الميراث",
        "أفتني في الطلاق",
    ]:
        assert ask(q).json()["kind"] == "refusal", q


def test_surah_name_is_not_fatwa():
    for q, s in [("تفسير سورة الطلاق", 65), ("سورة الطلاق", 65), ("تفسير سورة الحج", 22)]:
        b = ask(q).json()
        assert b["kind"] == "tafsir" and b["surah"] == s, q


def test_number_first_is_not_skipped():
    b = ask("255 سورة البقرة").json()
    assert b["kind"] == "tafsir" and b["ayah"] == 255


# ---------- شكل الرد ----------

def test_tafsir_is_marked_ungenerated():
    b = ask("تفسير آية الكرسي").json()
    assert b["generated"] is False
    assert b["source_id"] == "muyassar-arabic-v1"
    assert b["source"] == "التفسير الميسر"
    assert b["truncated"] is False


def test_whole_surah_truncation_is_explicit():
    b = ask("تفسير سورة البقرة").json()
    assert b["kind"] == "tafsir"
    assert b["truncated"] is True
    assert b["total_ayahs"] == 286
    assert len(b["ayahs"]) == 15
    assert "من ٢٨٦" in b["title"]
    assert b["next_query"] == "تفسير سورة البقرة 16"
    assert (b["first_ayah"], b["last_ayah"]) == (1, 15)


def test_mid_surah_range_reports_real_bounds():
    b = ask("تفسير سورة البقرة 20 40").json()
    assert b["truncated"] is True
    assert (b["first_ayah"], b["last_ayah"]) == (20, 34)
    assert b["ayahs"][0]["ayah"] == 20 and b["ayahs"][-1]["ayah"] == 34
    assert b["next_query"] == "تفسير سورة البقرة 35"


def test_whole_short_surah_returns_everything():
    b = ask("تفسير سورة الفاتحة").json()
    assert b["truncated"] is False
    assert len(b["ayahs"]) == 7
    assert b["title"] == "تفسير سورة الفاتحة"


def test_short_surah_not_truncated():
    b = ask("تفسير سورة الإخلاص").json()
    assert b["truncated"] is False
    assert len(b["ayahs"]) == 4


def test_copy_matches_refusal():
    refusal = ask("ما حكم الطلاق").json()
    codes = client.get("/copy", headers=dict(KEY, **ip())).json()["codes"]
    assert codes["FATWA"] == refusal["text"]
    # نص الرفض الثابت، ومعاه رقم دار الإفتاء
    assert normalize("دار الإفتاء") in normalize(codes["FATWA"])
    assert "١٠٧" in codes["FATWA"]


# ---------- الحماية ----------

def test_rate_limit_uses_first_hop_not_last():
    # أول قيمة في X-Forwarded-For بتكتبها الاستضافة، وآخر قيمة العميل يقدر
    # يزوّرها (اتجرب لايف: ٣٢ طلب بـ٣٢ قيمة أخيرة مختلفة كلهم عدّوا).
    # فالحد لازم يتحسب على أول قيمة، وإلا الزائر يعدّي من غير أي حد.
    def post(tail):
        h = dict(KEY, **{"x-forwarded-for": "7.7.7.9, %s" % tail})
        return client.post("/ask", json={"query": "تفسير الفاتحة"}, headers=h).status_code

    codes = [post("10.1.1.%d" % i) for i in range(32)]
    assert 429 in codes


def test_cors_closed_by_default():
    r = client.get("/health", headers={"origin": "https://example.com"})
    assert "access-control-allow-origin" not in r.headers


def test_body_limit_from_actual_bytes():
    def chunks():
        for _ in range(13):
            yield b"x" * (1024 * 1024)

    r = client.post("/ask", content=chunks(), headers=dict(KEY, **ip()))
    assert r.status_code == 413


def test_recitation_host_allowlist():
    from rafiq import recitation as rec

    assert rec._host_ok("https://verses.quran.com/Alafasy/mp3/001001.mp3")
    assert not rec._host_ok("https://evil.example/x.mp3")
    assert not rec._host_ok("http://127.0.0.1/x.mp3")

    class FakeResp:
        status_code = 302
        headers = {"location": "https://evil.example/x.mp3"}
        content = b""

    class FakeClient:
        async def get(self, url):
            return FakeResp()

    import asyncio
    import pytest

    with pytest.raises(rec.RecitationError):
        asyncio.get_event_loop().run_until_complete(rec._fetch_checked(FakeClient(), "https://verses.quran.com/a.mp3"))


class _FakeReq:
    def __init__(self, host, xff=""):
        self.client = type("C", (), {"host": host})()
        self.headers = {"x-forwarded-for": xff} if xff else {}


def test_client_ip_prefers_real_connection_over_spoofed_header():
    # اتصال حقيقي من IP عام: الـXFF المزوّر بيتجاهل
    assert main._client_ip(_FakeReq("8.8.8.8", "1.2.3.4")) == "8.8.8.8"
    # سيرفر وسيط محلي: بنرجع لآخر هوب
    assert main._client_ip(_FakeReq("127.0.0.1", "1.2.3.4, 9.9.9.9")) == "1.2.3.4"
    # عميل اختبار مش IP: آخر هوب
    assert main._client_ip(_FakeReq("testclient", "10.0.0.5")) == "10.0.0.5"


def test_global_cap_bounds_abuse_even_when_every_ip_is_faked(monkeypatch):
    # مفيش حد لكل IP ممكن نعتمد عليه (العميل بيكتب XFF). السقف الكلي هو الشبكة.
    monkeypatch.setitem(main.GLOBAL_LIMITS, "/ask", 5)
    def post(i):
        h = dict(KEY, **{"x-forwarded-for": "203.0.113.%d" % i})
        return client.post("/ask", json={"query": "تفسير الفاتحة"}, headers=h).status_code
    codes = [post(i) for i in range(1, 12)]
    assert 429 in codes
    assert codes.count(200) <= 6


def test_every_429_is_counted_and_visible(monkeypatch):
    monkeypatch.setitem(main.GLOBAL_LIMITS, "/ask", 3)
    main._429.clear()
    for i in range(8):
        client.post("/ask", json={"query": "تفسير الفاتحة"},
                    headers=dict(KEY, **{"x-forwarded-for": "198.18.0.%d" % i}))
    health = client.get("/health", headers=KEY).json()
    assert health["rate_429"].get("global:/ask", {}).get("count", 0) >= 1


def test_daily_limit_is_per_device_not_per_ip(monkeypatch):
    # الـIP المشترك (شبكة موبايل) مياكلش حصة جهاز تاني.
    import main as m
    monkeypatch.setattr(m, "DAILY_PER_DEVICE", {"/chat": 2})
    monkeypatch.setattr(m, "DAILY_PER_IP", {"/chat": 100})
    monkeypatch.setattr(m, "DAILY_LIMITS", {"/chat": 1000})
    m._daily.clear()
    ip = "9.9.9.9"
    assert m._daily_limited("/chat", ip, "dev-A") == 0
    assert m._daily_limited("/chat", ip, "dev-A") == 0
    assert m._daily_limited("/chat", ip, "dev-A") != 0
    assert m._daily_limited("/chat", ip, "dev-B") == 0
    assert m._daily_limited("/chat", "8.8.8.8", "dev-A") != 0
    m._daily.clear()


def test_device_key_prefers_x_device_id():
    import main as m

    class R:
        def __init__(self, h):
            self.headers = h

    assert m._device_key(R({"x-device-id": "new-dev", "x-device": "old-dev"})) == ("new-dev", "x-device-id")
    assert m._device_key(R({"x-device": "old-dev"})) == ("old-dev", "x-device")
    assert m._device_key(R({})) == ("", "ip")
    assert m._device_key(R({"x-device": "bad value!"})) == ("", "ip")


def test_legacy_x_device_header_is_keyed_per_device(monkeypatch):
    # vc90 / 3.10 بيبعت x-device بس. لازم يتحسب على الجهاز، مش على الـIP.
    import main as m
    monkeypatch.setattr(m, "DAILY_PER_DEVICE", {"/chat": 2})
    monkeypatch.setattr(m, "DAILY_PER_IP", {"/chat": 100})
    monkeypatch.setattr(m, "DAILY_LIMITS", {"/chat": 1000})
    m._daily.clear()
    h = dict(KEY, **{"x-forwarded-for": "203.0.113.77", "x-device": "legacy-dev"})
    codes = [client.post("/chat", json={"query": "كم عدد سور القرآن؟"}, headers=h).status_code
             for _ in range(3)]
    assert codes == [200, 200, 429], codes
    # نفس الـIP، جهاز تاني: لسه بيعدي.
    h2 = dict(KEY, **{"x-forwarded-for": "203.0.113.77", "x-device-id": "new-dev"})
    assert client.post("/chat", json={"query": "كم عدد سور القرآن؟"}, headers=h2).status_code == 200
    m._daily.clear()


def test_chat_out_is_logged_with_kind_and_length(caplog):
    import logging as _l
    with caplog.at_level(_l.INFO):
        r = client.post("/chat", json={"query": "كم عدد سور القرآن؟"}, headers=KEY)
    assert r.status_code == 200
    lines = [x for x in caplog.text.splitlines() if "chat_out" in x]
    assert lines, caplog.text
    assert "kind=answer" in lines[0] and "len=" in lines[0]


def test_slow_open_is_logged_after_the_threshold(monkeypatch, caplog):
    import asyncio
    import logging as _l
    import time as _t
    import main as m
    monkeypatch.setattr(m, "SLOW_OPEN_SECONDS", 0)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        with caplog.at_level(_l.WARNING):
            loop.run_until_complete(m._slow_watch("/chat", "dev-x", _t.time()))
    finally:
        loop.close()
        # نسيب loop حالي عشان باقي الاختبارات اللي بتستخدم get_event_loop.
        asyncio.set_event_loop(asyncio.new_event_loop())
    assert "slow_open" in caplog.text
    assert "route=/chat" in caplog.text


def test_chat_tafsir_is_identical_across_device_ids():
    # التفسير مايتغيّرش من طلب لطلب ولا حسب الجهاز: نص الملف بالحرف.
    stored = main.store._map[(2, 255)]
    seen = set()
    for i in range(5):
        r = client.post("/chat", json={"query": "ايه تفسير آية الكرسي"},
                        headers=dict(KEY, **ip(), **{"x-device-id": "dev-%d" % i}))
        body = r.json()
        assert body.get("kind") == "tafsir", body
        assert body.get("generated") is False
        seen.add(body.get("tafsir"))
    assert seen == {stored}
