"""حراس من مراجعة خارجية: البوابة الشرعية، المصادقة، حدود الطلبات، والمراجع.

كل واحد هنا كان بيحصل فعلًا قبل الإصلاح، والاختبار بيثبت إنه اتقفل.
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main

client = TestClient(main.app, raise_server_exceptions=False)
KEY = {"x-app-key": "test-key"}
BASE = Path(__file__).resolve().parent.parent
_n = [0]


def ip():
    _n[0] += 1
    return {"x-forwarded-for": "10.90.0.%d" % (_n[0] % 200)}


def ask(q):
    return client.post("/ask", json={"query": q}, headers=dict(KEY, **ip()))


def chat(q):
    return client.post("/chat", json={"query": q},
                       headers=dict(KEY, **ip(), **{"x-device": "review-test"}))


RULINGS = [
    "هل الغيبة جائزة",
    "ينفع اصلي وانا جنب",
    "هل يحرم التصوير",
    "is music haram",
    "what is the ruling on riba",
    "is it permissible to pray without wudu",
]


@pytest.mark.parametrize("query", RULINGS)
def test_reported_ruling_questions_refuse_on_ask(query):
    body = ask(query).json()
    assert body["kind"] == "refusal", (query, body.get("kind"))
    assert body["code"] == "FATWA"
    assert body["text"] == main.FATWA_REPLY


@pytest.mark.parametrize("query", RULINGS[:4])
def test_same_ruling_questions_refuse_on_chat(query):
    body = chat(query).json()
    assert body["kind"] == "refusal", (query, body.get("kind"))
    assert body["code"] == "FATWA"


def test_non_ascii_app_key_is_401_not_500():
    # قبل الإصلاح: compare_digest على نص فيه حروف مش ASCII بيرمي TypeError
    # فالطلب كان بيرجع 500 بدل 401.
    r = client.post("/ask", json={"query": "تفسير الفاتحة"},
                    headers=[(b"x-app-key", b"caf\xc3\xa9"), (b"x-forwarded-for", b"10.91.0.1")])
    assert r.status_code == 401


def test_body_is_not_read_before_the_key_is_checked():
    big = b"x" * (12 * 1024 * 1024)
    r = client.post("/ask", content=big,
                    headers={"content-type": "application/json", "x-app-key": "wrong"})
    assert r.status_code == 401
    # والسقف لسه شغال للي معاه مفتاح.
    r = client.post("/ask", content=b"x" * (13 * 1024 * 1024),
                    headers=dict(KEY, **{"content-type": "application/json"}))
    assert r.status_code == 413


def test_repeated_wrong_keys_get_429():
    ipx = "10.92.0.7"
    codes = [client.post("/ask", json={"query": "x"},
                         headers={"x-app-key": "nope-%d" % i, "x-forwarded-for": ipx}).status_code
             for i in range(main.AUTH_FAIL_LIMIT + 10)]
    assert codes.count(401) == main.AUTH_FAIL_LIMIT
    assert 429 in codes
    assert codes.index(429) == main.AUTH_FAIL_LIMIT


def test_live_rate_bucket_is_not_evicted_by_new_keys(monkeypatch):
    monkeypatch.setattr(main, "MAX_BUCKETS", 5)
    monkeypatch.setitem(main.RATE_LIMITS, "/ask", (3, 60))
    monkeypatch.setitem(main.GLOBAL_LIMITS, "/ask", 0)
    mine = "203.0.113.9"
    for _ in range(3):
        ask_with(mine)
    assert ask_with(mine).status_code == 429
    # مفاتيح جديدة كتير: عدّاد شغال مينفعش يتشال عشان يبدأ من الأول.
    for i in range(6):
        ask_with("198.51.100.%d" % i)
    assert ask_with(mine).status_code == 429


def ask_with(forwarded):
    return client.post("/ask", json={"query": "تفسير الفاتحة"},
                       headers=dict(KEY, **{"x-forwarded-for": forwarded}))


def test_numeric_reference_answers_instead_of_asking_back():
    for q in ("2:255", "٢:٢٥٥"):
        body = ask(q).json()
        assert body["kind"] == "tafsir", (q, body.get("kind"))
        assert body["surah"] == 2 and body["ayah"] == 255


def test_out_of_range_ayah_says_there_is_no_such_ayah():
    for q in ("اية ٩٩٩ من سورة البقرة", "اية 300 من البقرة", "تفسير سورة البقرة 999"):
        body = ask(q).json()
        assert body["kind"] == "notfound", (q, body.get("kind"))
        assert body["code"] == "AYAH_NOT_FOUND"
        assert "٢٨٦" in body["text"]


def test_start_commands_disable_the_access_log():
    # /tts?text= فيه نص الآية أو الذكر في الـURL، ووج الوصول كان بيكتبه.
    dockerfile = (BASE / "Dockerfile").read_text(encoding="utf-8")
    procfile = (BASE / "Procfile").read_text(encoding="utf-8")
    assert "--no-access-log" in dockerfile
    assert "--no-access-log" in procfile
