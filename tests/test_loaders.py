"""حراس الملفات المحفوظة: نص القرآن والتفسير.

الفكرة: أي ملف مش سليم (حرف اتغير، عدد ناقص) لازم يبان بصوت عالي، مش يتقدم
على إنه تمام. الآيات والتفسير نفسهم مبيتلمسوش هنا، بس الملفات المؤقتة اللي
بنعملها في الاختبار.
"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from rafiq.core import EXPECTED_TAFSIR_RECORDS, TafsirStore
from rafiq.quran import EXPECTED_AYAHS, EXPECTED_SHA256, QuranText

BASE = Path(__file__).resolve().parent.parent


def _corrupt_copy(tmp_path):
    """نسخة من quran.json فيها حرف واحد متغير في أول آية."""
    data = json.loads((BASE / "quran.json").read_text(encoding="utf-8"))
    first = data[0]["a"][0]
    data[0]["a"][0] = first[:4] + ("X" if first[4] != "X" else "Y") + first[5:]
    path = tmp_path / "quran.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_real_quran_file_is_ready():
    q = QuranText()
    assert q.ready is True
    assert q.error == ""
    assert q.sha256 == EXPECTED_SHA256
    assert len(q.rows) == EXPECTED_AYAHS
    assert q.get(2, 255)


def test_changed_character_is_not_served(tmp_path):
    # حرف واحد اتغير = البصمة مختلفة = مفيش خدمة للنص، ومش بنقول جاهز.
    path = _corrupt_copy(tmp_path)
    q = QuranText(path=path)
    assert q.ready is False
    assert q.error
    assert q.rows == []
    assert q.get(1, 1) is None
    status = q.status()
    assert status["ready"] is False
    assert status["error"] == q.error
    assert status["ayahs"] == 0


def test_missing_quran_file_is_not_ready(tmp_path):
    q = QuranText(path=tmp_path / "missing.json")
    assert q.ready is False
    assert q.error


def test_startup_refuses_when_quran_not_ready(tmp_path):
    q = QuranText(path=_corrupt_copy(tmp_path))
    with pytest.raises(RuntimeError) as err:
        main._require_ready_quran(q)
    assert "quran text not usable" in str(err.value)


def test_real_tafsir_has_every_ayah():
    store = TafsirStore()
    assert len(store) == EXPECTED_TAFSIR_RECORDS
    assert store.get(2, 255)


def test_short_tafsir_file_raises(tmp_path):
    rows = json.loads((BASE / "tafsir_muyassar.json").read_text(encoding="utf-8"))
    path = tmp_path / "tafsir_muyassar.json"
    path.write_text(json.dumps(rows[:5000], ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError) as err:
        TafsirStore(path=path)
    assert "expected %d" % EXPECTED_TAFSIR_RECORDS in str(err.value)


def test_empty_tafsir_file_raises(tmp_path):
    path = tmp_path / "tafsir_muyassar.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        TafsirStore(path=path)


def test_health_says_ok_on_a_good_deploy():
    body = TestClient(main.app).get("/health").json()
    assert body["status"] == "ok"
    assert body["tafsir_records"] == EXPECTED_TAFSIR_RECORDS


def test_health_says_degraded_when_quran_not_ready(monkeypatch):
    monkeypatch.setattr(main.quran, "ready", False)
    assert TestClient(main.app).get("/health").json()["status"] == "degraded"


def test_health_says_degraded_when_tafsir_short(monkeypatch):
    class ShortStore:
        def __len__(self):
            return 5000

    monkeypatch.setattr(main, "store", ShortStore())
    body = TestClient(main.app).get("/health", headers={"x-app-key": "test-key"}).json()
    assert body["status"] == "degraded"
    assert body["tafsir_records"] == 5000
