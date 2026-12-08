"""/health بره للكل: الحالة والأعداد بس. التفاصيل بمفتاح التطبيق.

والحاجات اللي مش بايثون (Dockerfile، keep-warm) بنتأكد منها هنا كمان عشان
متترجعش بالغلط في تعديل جاي.
"""
from pathlib import Path

from fastapi.testclient import TestClient

import main
from rafiq.core import EXPECTED_TAFSIR_RECORDS

client = TestClient(main.app)
KEY = {"x-app-key": "test-key"}
PUBLIC = {"status", "surahs", "tafsir_records"}
DETAILS = {"api", "stt", "recitation", "recitation_cache", "tts", "rate_429", "chat"}
BASE = Path(__file__).resolve().parent.parent


def test_public_body_is_status_and_counts_only():
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == PUBLIC
    assert body["status"] == "ok"
    assert body["surahs"] == 114
    assert body["tafsir_records"] == EXPECTED_TAFSIR_RECORDS


def test_wrong_key_still_gets_the_public_body():
    body = client.get("/health", headers={"x-app-key": "wrong"}).json()
    assert set(body) == PUBLIC


def test_key_gets_the_details():
    body = client.get("/health", headers=KEY).json()
    assert set(body) == PUBLIC | DETAILS
    assert body["chat"]["quran"]["ready"] is True
    assert body["tts"]["engine"] == "edge"


def test_degraded_status_is_public_too(monkeypatch):
    monkeypatch.setattr(main.quran, "ready", False)
    body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert set(body) == PUBLIC


def test_degraded_status_with_key(monkeypatch):
    class ShortStore:
        def __len__(self):
            return 5000

    monkeypatch.setattr(main, "store", ShortStore())
    body = client.get("/health", headers=KEY).json()
    assert body["status"] == "degraded"
    assert body["tafsir_records"] == 5000


def test_dockerfile_runs_as_non_root_with_a_healthcheck():
    text = (BASE / "Dockerfile").read_text(encoding="utf-8")
    users = [ln.split()[1] for ln in text.splitlines() if ln.strip().startswith("USER ")]
    assert users == ["app"], users
    assert "HEALTHCHECK" in text
    assert "/health" in text
