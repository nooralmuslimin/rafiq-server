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
