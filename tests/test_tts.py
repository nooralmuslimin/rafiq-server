import os
import pathlib

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("AZURE_SPEECH_KEY", None)
os.environ["RAFIQ_CACHE_DIR"] = "/tmp/rafiq-test-cache"

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402
from rafiq import tts as tts_mod  # noqa: E402

client = TestClient(main.app)
KEY = {"x-app-key": "test-key"}
FAKE = b"ID3" + b"\x00" * 512
TEST_CACHE = "/tmp/rafiq-test-cache"


def _fake_edge(text, voice_id, rate):
    async def run():
        return FAKE
    return run()


def setup_function(_):
    import shutil
    # المخزن بتاع الاختبار، حتى لو main اتحمّل قبله.
    tts_mod.CACHE_DIR = pathlib.Path(TEST_CACHE) / "tts"
    tts_mod.COUNTER_FILE = pathlib.Path(TEST_CACHE) / "tts_counters.json"
    shutil.rmtree(TEST_CACHE, ignore_errors=True)
    tts_mod._locks.clear()
    # عدادات الحد اليومي في main بتفضل بين الاختبارات، فبنفضّيها كل مرة.
    main._daily.clear()


def test_tts_requires_app_key():
    r = client.post("/tts", json={"text": "بسم الله"})
    assert r.status_code == 401


def test_tts_miss_then_hit(monkeypatch):
    monkeypatch.setattr(tts_mod, "_synth_edge", lambda t, v, r: _fake_edge(t, v, r))
    body = {"text": "التفسير الميسر: الله لا إله إلا هو الحي القيوم.", "voice": "hamed"}
    r1 = client.post("/tts", json=body, headers={**KEY, "x-device-id": "dev-1"})
    assert r1.status_code == 200
    assert r1.headers["content-type"] == "audio/mpeg"
    assert r1.headers["x-tts-cache"] == "miss"
    assert r1.headers["x-tts-engine"] == "edge"
    assert r1.headers["x-tts-voice"] == "ar-SA-HamedNeural"
    assert r1.headers["x-tts-chars"] == str(len(body["text"]))
    assert "max-age=2592000" in r1.headers["cache-control"]
    assert r1.content == FAKE
    key = r1.headers["x-tts-key"]

    r2 = client.post("/tts", json=body, headers={**KEY, "x-device-id": "dev-1"})
    assert r2.status_code == 200
    assert r2.headers["x-tts-cache"] == "hit"
    assert r2.headers["x-tts-key"] == key
    assert r2.headers["etag"] == r1.headers["etag"]

    r3 = client.post("/tts", json=body, headers={**KEY, "x-device-id": "dev-1",
                                                 "if-none-match": r1.headers["etag"]})
    assert r3.status_code == 304
    assert r3.headers["x-tts-cache"] == "revalidated"
    assert r3.content == b""


def test_tts_get_matches_post(monkeypatch):
    monkeypatch.setattr(tts_mod, "_synth_edge", lambda t, v, r: _fake_edge(t, v, r))
    text = "قل هو الله أحد."
    post = client.post("/tts", json={"text": text}, headers={**KEY, "x-device-id": "dev-2"})
    get = client.get("/tts", params={"text": text}, headers={**KEY, "x-device-id": "dev-2"})
    assert post.status_code == 200 and get.status_code == 200
    assert post.headers["x-tts-key"] == get.headers["x-tts-key"]
    assert get.headers["x-tts-cache"] == "hit"


def test_tts_rejects_long_text_and_bad_voice():
    long_text = "ا" * (tts_mod.MAX_CHARS + 1)
    r = client.post("/tts", json={"text": long_text}, headers={**KEY, "x-device-id": "dev-3"})
    assert r.status_code == 413
    r = client.post("/tts", json={"text": "نص", "voice": "nope"}, headers={**KEY, "x-device-id": "dev-3"})
    assert r.status_code == 400
    r = client.post("/tts", json={"text": "نص", "rate": "+99%"}, headers={**KEY, "x-device-id": "dev-3"})
    assert r.status_code == 400
    r = client.post("/tts", json={"text": ""}, headers={**KEY, "x-device-id": "dev-3"})
    assert r.status_code == 422


def test_tts_daily_device_limit(monkeypatch):
    """السقف اليومي لكل جهاز بيتحسب في الـmiddleware، زي /chat و/stt."""
    monkeypatch.setattr(tts_mod, "_synth_edge", lambda t, v, r: _fake_edge(t, v, r))
    monkeypatch.setitem(main.DAILY_PER_DEVICE, "/tts", 2)
    codes = []
    for i in range(3):
        r = client.post("/tts", json={"text": f"نص رقم {i}"}, headers={**KEY, "x-device-id": "dev-4"})
        codes.append(r.status_code)
    assert codes == [200, 200, 429]


def test_tts_voices_endpoint():
    r = client.get("/tts/voices", headers=KEY)
    assert r.status_code == 200
    body = r.json()
    assert body["default"] == "hamed"
    assert body["max_chars"] == tts_mod.MAX_CHARS
    assert any(v["id"] == "ar-SA-HamedNeural" for v in body["voices"])
    assert any(v["id"] == "ar-SA-ZariyahNeural" for v in body["voices"])


def test_health_reports_tts():
    # تفاصيل الصوت بقت ورا مفتاح التطبيق مش في الرد العام.
    r = client.get("/health", headers=KEY)
    assert r.status_code == 200
    block = r.json()["tts"]
    assert block["engine"] == "edge"
    assert block["edge_ready"] is True
    assert block["azure_configured"] is False
    assert block["max_chars"] == tts_mod.MAX_CHARS


def test_tts_hit_refreshes_lru_and_releases_lock(monkeypatch):
    """الطلب اللي بيجي من المخزن بيحدّث وقت الاستخدام، والقفل بيتمسح بعد ما يخلص."""
    monkeypatch.setattr(tts_mod, "_synth_edge", lambda t, v, r: _fake_edge(t, v, r))
    body = {"text": "الحمد لله رب العالمين.", "voice": "hamed"}
    r1 = client.post("/tts", json=body, headers={**KEY, "x-device-id": "dev-5"})
    assert r1.status_code == 200 and r1.headers["x-tts-cache"] == "miss"
    key = r1.headers["x-tts-key"]
    mp3 = tts_mod.CACHE_DIR / "ar-SA-HamedNeural" / (key + ".mp3")
    assert mp3.exists()
    import time as _time
    old = _time.time() - 3600  # ساعة واحدة: لسه طازة، بس أقدم من أي طلب جديد
    os.utime(mp3, (old, old))
    r2 = client.post("/tts", json=body, headers={**KEY, "x-device-id": "dev-5"})
    assert r2.headers["x-tts-cache"] == "hit"
    assert mp3.stat().st_mtime > old + 60
    assert tts_mod._locks == {} and tts_mod._lock_users == {}


def test_tts_counter_moves_once_per_new_text(monkeypatch):
    """الحصة بتتحسب مرة واحدة للنص الجديد، والطلب المتكرر من المخزن مش بيخصم تاني."""
    monkeypatch.setattr(tts_mod, "_synth_edge", lambda t, v, r: _fake_edge(t, v, r))
    text = "قل أعوذ برب الفلق."
    r1 = client.post("/tts", json={"text": text}, headers={**KEY, "x-device-id": "dev-6"})
    assert r1.headers["x-tts-cache"] == "miss"
    after_first = tts_mod.counters()["edge_chars"]
    for _ in range(3):
        r = client.post("/tts", json={"text": text}, headers={**KEY, "x-device-id": "dev-6"})
        assert r.headers["x-tts-cache"] == "hit"
    assert tts_mod.counters()["edge_chars"] == after_first
    assert after_first >= len(text)
