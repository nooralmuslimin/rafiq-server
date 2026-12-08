"""إعداد مشترك للاختبارات.

طبقة الأدلة (تغطية الأجزاء + تحقق كل جملة بمقطع) بتتقفل هنا، لأن اختبارات
البوابات والتوجيه بتستخدم ردود موديل مكتوبة بالإيد مش من المصدر، فكانت
هتتشال كلها كجمل غير مدعومة. اختبارات طبقة الأدلة نفسها بتفتحها صريح.
"""
import os

os.environ.setdefault("APP_KEY", "test-key")
os.environ.setdefault("RAFIQ_DEV_STUB", "1")
os.environ.pop("GROQ_API_KEY", None)
os.environ["RAFIQ_EVIDENCE"] = "0"


import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_rate_limit_state():
    """عدّادات الحدود بقت بتفضل شغالة لآخر شباكها (مفيش طرد للعدّاد الشغال)،
    فالاختبارات لازم تبدأ نضيفة عشان كل اختبار يقيس اللي هو بيعمله بس."""
    import main

    main._hits.clear()
    main._auth_fails.clear()
    main._daily.clear()
    main._429.clear()
    yield
