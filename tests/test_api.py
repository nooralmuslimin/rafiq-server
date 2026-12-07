import io
import os
import wave

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402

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
    assert "الجهات المختصة" in b["text"]


def test_surah_tafsir_not_fatwa():
    b = ask("تفسير سورة الطلاق").json()
    assert b["kind"] == "tafsir"
    assert b["surah"] == 65


def test_out_of_range():
    b = ask("سورة البقرة 300").json()
    assert b["kind"] == "clarify"
    assert "٢٨٦" in b["question"]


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
