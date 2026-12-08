"""مفاتيح التطبيق: أكتر من مفتاح شغال، ومفتاح متقاعد بيقول للتطبيق يحدّث.

العقد اللي التطبيق بيعتمد عليه: كل فشل مصادقة بيرجع JSON فيه code وtext،
وكود المفتاح المتقاعد بالظبط KEY_RETIRED.
"""
import logging

from fastapi.testclient import TestClient

import main

client = TestClient(main.app, raise_server_exceptions=False)
_n = [0]


def ip():
    _n[0] += 1
    return {"x-forwarded-for": "10.80.0.%d" % (_n[0] % 200)}


def post(key=None, version=None):
    headers = dict(ip())
    if key is not None:
        headers["x-app-key"] = key
    if version is not None:
        headers["x-app-version"] = version
    return client.post("/ask", json={"query": "تفسير الفاتحة"}, headers=headers)


def test_key_list_parsing():
    assert main._valid_keys("a,b", "") == ["a", "b"]
    assert main._valid_keys(" a , , b ", "x") == ["a", "b"]
    # من غير APP_KEYS: المفتاح القديم لوحده بيفضل شغال.
    assert main._valid_keys("", "solo") == ["solo"]
    assert main._valid_keys("", "") == []
    # أول مفتاح في القايمة هو الحالي.
    assert main._valid_keys("first,second", "")[0] == "first"


def test_current_key_works():
    assert post(key="test-key").status_code == 200


def test_second_key_in_the_list_works(monkeypatch):
    monkeypatch.setattr(main, "VALID_KEYS", ["test-key", "second-key"])
    assert post(key="second-key").status_code == 200
    assert post(key="test-key").status_code == 200


def test_retired_key_gets_key_retired(monkeypatch):
    monkeypatch.setattr(main, "VALID_KEYS", ["test-key"])
    monkeypatch.setattr(main, "RETIRED_KEYS", ["old-key"])
    r = post(key="old-key")
    assert r.status_code == 401
    body = r.json()
    assert body["code"] == "KEY_RETIRED"
    assert body["text"] == main.KEY_RETIRED_TEXT
    assert "حدّث" in body["text"] or "تحديث" in body["text"]


def test_wrong_key_gets_key_invalid():
    r = post(key="not-a-key")
    assert r.status_code == 401
    body = r.json()
    assert body["code"] == "KEY_INVALID"
    assert body["text"] == main.KEY_INVALID_TEXT


def test_missing_key_still_401():
    r = post()
    assert r.status_code == 401
    assert r.json()["code"] == "KEY_INVALID"


def test_valid_key_with_no_app_version_works():
    # النسخ اللي على تليفونات الناس مبتبعتش X-App-Version خالص.
    assert post(key="test-key").status_code == 200


def test_app_version_is_logged_on_auth_fail(caplog):
    caplog.set_level(logging.WARNING, logger="rafiq")
    post(key="not-a-key", version="310")
    line = [r.getMessage() for r in caplog.records if "auth_fail" in r.getMessage()]
    assert line, "no auth_fail line"
    assert "app_version=310" in line[-1]
    assert "state=invalid" in line[-1]
    # المفتاح نفسه مبيتسجلش، بصمته القصيرة بس.
    assert "not-a-key" not in line[-1]


def test_odd_app_version_is_not_rejected():
    assert post(key="test-key", version="banana").status_code == 200
