---
title: Rafiq API
emoji: 🕌
colorFrom: green
colorTo: gray
sdk: docker
app_port: 8000
pinned: false
short_description: Tafsir lookup and Arabic speech-to-text API
---

# Rafiq backend

خدمة صغيرة لرفيق: التفسير الميسر المحفوظ + تحويل الكلام العربي لنص.

## المبدأ
- مفيش أي توليد نص ديني. كل التفسير من `tafsir_muyassar.json` (٦٢٣٦ آية، نفس النص اللي في التطبيق).
- فلتر الفتوى بيشتغل قبل أي بحث: أسئلة الأحكام بترجع رفض وإحالة للجهات المختصة.
- الصوت بيتحول عبر Groq Whisper (whisper-large-v3، لغة عربية) — المفتاح على السيرفر بس، مش في التطبيق.

## نقاط النهاية
- `GET /health` — من غير مفتاح. بيرجّع الحالة وعدد السور وسجلات التفسير بس. التفاصيل (الصوت، الحصص، الموديل، حالة النص) بترجع لما الهيدر `X-App-Key` يتبعت.
- `POST /ask` — `{"query": "تفسير آية الكرسي"}` → تفسير محفوظ أو توضيح أو رفض.
- `POST /stt` — multipart `file` (حد ١٠ ميجا و٦٠ ثانية) → `{"text": "..."}`.
- `GET /recitation` — قائمة القراء المتاحين والقارئ الافتراضي.
- `GET /recitation/{surah}/{ayah}` — صوت تلاوة الآية (`audio/mpeg`) من قارئ حقيقي. باراميترات اختيارية: `reciter` (افتراضي `alafasy`)، `meta=1` بيرجّع بيانات بس من غير الملف.

كل الطلبات غير `/health` محتاجة هيدر `X-App-Key`.

## متغيرات البيئة
- `APP_KEY` — مفتاح التطبيق (مطلوب).
- `GROQ_API_KEY` — مفتاح Groq لتحويل الصوت (اختياري؛ من غيره `/stt` بترجع 503).
- `RAFIQ_DEV_STUB=1` — للاختبار المحلي بس: `/stt` بترجع نص ثابت من غير Groq.
- `GROQ_BASE_URL` — للاختبار بس (بيتحول لسيرفر وهمي).
- `RAFIQ_CACHE_DIR` — مكان كاش التلاوة على السيرفر (افتراضي `/tmp/rafiq-cache`).
- `QURAN_API_BASE` / `QURAN_AUDIO_BASE` / `QURAN_AUDIO_ALT_BASE` — مصادر التلاوة (افتراضيًا سيرفرات مؤسسة القرآن).

## التلاوة
الصوت مش توليد — بتيجي تسجيلات حقيقية من واجهة مؤسسة القرآن (`api.quran.com`، التوثيق على `api-docs.quran.com`).

- `GET /recitation/{surah}/{ayah}?reciter=alafasy` بيرجّع الملف نفسه (`audio/mpeg`) مع هيدرات `X-Reciter` و`X-Cache` و`X-Attribution`.
- `GET /recitation/{surah}/{ayah}?meta=1` بيرجّع JSON فيه القارئ والرابط والنسبة من غير ما ينزّل الصوت.
- الملفات بتتخزن على السيرفر ٦ أيام كحد أقصى، وبعدها بتتمسح وتتجاب من المصدر تاني. شروط المؤسسة بتسمح بأسبوع واحد.
- مفيش أي ملف صوت في الريبو ده (الريبو عام، والشروط بتمنع إعادة النشر).
- النسبة إلزامية في واجهة التطبيق: «التلاوة من مؤسسة القرآن — القارئ فلان».

## حماية
- مفتاح تطبيق بمقارنة ثابتة الزمن.
- حد حجم الطلب ١٢ ميجا (413).
- حد طلبات لكل IP: ٣٠/دقيقة لـ`/ask` و١٠/دقيقة لـ`/stt` و١٢٠/دقيقة لـ`/recitation` (429 مع Retry-After).
- اللوجز مفيها نص التسجيل ولا محتوى الصوت.

## التشغيل
```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
APP_KEY=devkey GROQ_API_KEY=... .venv/bin/uvicorn main:app --port 8000
```

## الاختبار
```
.venv/bin/python -m pytest -q tests
```
