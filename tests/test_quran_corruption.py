"""إثبات إن النص المتغيّر مش بيتقدم على إنه قرآن.

تلات طبقات:
1. الملف نفسه لو حرف فيه اتغير: السيرفر مش بيقوم أصلًا (عملية حقيقية، مش
   استدعاء دالة).
2. اقتباس متغيّر جاي من المستخدم: مش بيتقبل كآية، ومش بيلاقي مكانه في النص
   المحفوظ، بينما النص الصح بيلاقي.
3. الطلب نفسه: /ask على سؤال فيه اقتباس متغيّر مبيرجعش آية إلا بنصها المحفوظ.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

import main
from rafiq.quran import QuranText, _clean

BASE = Path(__file__).resolve().parent.parent
KEY = {"x-app-key": "test-key"}
COPIES = ("main.py", "surahs.json", "tafsir_muyassar.json",
          "adhkar.json", "adhkar_info.json", "rafiq", "data")


def _altered(text):
    """بدّل حرف عربي واحد بحرف تاني، من غير ما نلمس الملف الأصلي.

    البديل لازم يكون حرف عربي: لو حطينا حرف لاتيني، التنظيف بيرميه والتغيير
    بيختفي، فمش بنكون بنختبر حاجة.
    """
    swap = {"ب": "ق", "ق": "ب"}
    for i, ch in enumerate(text):
        if "\u0621" <= ch <= "\u064a" and ch not in "ًٌٍَُِّْ":
            return text[:i] + swap.get(ch, "ب") + text[i + 1:]
    raise AssertionError("no letter to alter")


def _shadow_tree(tmp_path):
    """نسخة من المشروع في مجلد مؤقت، عشان quran.json يبقى بتاعنا إحنا."""
    d = tmp_path / "app"
    d.mkdir()
    for name in COPIES:
        src = BASE / name
        if src.is_dir():
            shutil.copytree(src, d / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(src, d / name)
    return d


def _start(d):
    env = dict(os.environ, APP_KEY="test-key", RAFIQ_DEV_STUB="1")
    env.pop("PYTHONPATH", None)
    return subprocess.run([sys.executable, "-c", "import main"], cwd=str(d),
                          env=env, capture_output=True, text=True, timeout=180)


def test_server_refuses_to_start_on_altered_quran_file(tmp_path):
    d = _shadow_tree(tmp_path)
    data = json.loads((BASE / "quran.json").read_text(encoding="utf-8"))
    data[1]["a"][254] = _altered(data[1]["a"][254])  # آية الكرسي ٢:٢٥٥
    (d / "quran.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    done = _start(d)
    assert done.returncode != 0, done.stdout
    assert "quran text not usable" in done.stderr
    assert "بصمة الملف مش مطابقة" in done.stderr


def test_server_starts_on_the_real_file(tmp_path):
    # نفس المسار بالظبط بملف سليم: لازم يقوم، وإلا الاختبار اللي فوق مش بيثبت حاجة.
    d = _shadow_tree(tmp_path)
    shutil.copy2(BASE / "quran.json", d / "quran.json")
    done = _start(d)
    assert done.returncode == 0, done.stderr


def test_altered_quote_is_not_accepted_as_a_verse():
    q = QuranText()
    real = q.get(2, 255)
    assert q.locate(real) == (2, 255)
    bad = _altered(real)
    # مش آية معروفة بأي شكل: لا مطابقة كاملة، ولا مقطع ٦ كلمات فيه الحرف المتغير.
    assert q.locate(bad) is None
    real_words = _clean(real).split()
    bad_words = _clean(bad).split()
    changed = next(i for i, (a, b) in enumerate(zip(real_words, bad_words)) if a != b)
    start = min(max(0, changed - 2), len(bad_words) - 6)
    window = " ".join(bad_words[start:start + 6])
    assert len(window.split()) == 6
    assert q.match_count(window)[0] == 0
    # ونفس المقطع من النص الصح موجود فعلًا، يعني الاختبار مش بيمرر أي حاجة.
    assert q.match_count(" ".join(real_words[start:start + 6]))[0] >= 1


def test_ask_returns_only_stored_verse_text():
    q = QuranText()
    real = q.get(2, 255)
    bad = _altered(real)
    body = TestClient(main.app).post(
        "/ask", json={"query": "تفسير %s" % bad},
        headers=dict(KEY, **{"x-forwarded-for": "10.4.4.4"})).json()
    # الرد ممكن يردد سؤال المستخدم، لكن أي آية فيه لازم تكون نصها المحفوظ بالحرف.
    for ayah in body.get("ayahs") or []:
        assert ayah["text"] == q.get(ayah["surah"], ayah["ayah"])
    shown = " ".join(a["text"] for a in body.get("ayahs") or [])
    assert bad not in shown
