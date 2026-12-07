# DEPLOY — Rafiq backend

خدمة FastAPI صغيرة: تفسير ميسر محفوظ + تحويل كلام عربي لنص.
مفيش قاعدة بيانات. الملفات اللي لازم تكون موجودة جنب الكود: `tafsir_muyassar.json` و`surahs.json`.

## ١) متغيرات البيئة
| المتغير | مطلوب؟ | الشرح |
|---|---|---|
| `APP_KEY` | إجباري | المفتاح اللي التطبيق بيبعته في هيدر `X-App-Key`. ولّده عشوائي طويل (٣٢ حرف). لو ناقص السيرفر بيرجّع 503 لكل الطلبات. |
| `GROQ_API_KEY` | لـ`/stt` | مفتاح Groq. من غيره `/health` بيفضل شغال بس `/stt` بترجع 503. |
| `PORT` | بتحدده الاستضافة | المنصة بتحطه تلقائيًا. |
| `RAFIQ_DEV_STUB` | **ممنوع في الإنتاج** | لو `1` بيرجّع نص ثابت بدل Groq (للتجربة بس). |
| `GROQ_BASE_URL` | اختياري | للاختبار بس. سيبها فاضية. |

## ٢) أمر التشغيل
مع Docker (المفضّل، فيه ffmpeg):
```
docker build -t rafiq-server .
docker run -p 8000:8000 -e APP_KEY=... -e GROQ_API_KEY=... rafiq-server
```
من غير Docker (لازم ffmpeg يكون متسطّب على الجهاز):
```
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```
على Render: New → Web Service → اختر الريبو → Environment: Docker → ضيف `APP_KEY` و`GROQ_API_KEY` → Deploy. المنصة بتبعت `$PORT` لوحدها والـDockerfile بيستخدمه.

## ٣) التحقق بعد النشر
```
curl https://<host>/health
```
المتوقع:
```
{"status":"ok","surahs":114,"tafsir_records":6236,"stt":"groq"}
```
لو `tafsir_records` مش 6236 يبقى ملف التفسير ناقص أو مش مرفوع.
لو `stt` ظهر `disabled` يبقى `GROQ_API_KEY` مش متظبط.

اختبار السؤال:
```
curl -X POST https://<host>/ask -H "x-app-key: $APP_KEY" -H "content-type: application/json" -d '{"query":"تفسير آية الكرسي"}'
```
المتوقع: `kind = tafsir` و `surah = 2` و `ayah = 255` و `source = "التفسير الميسر"`.

اختبار الصوت:
```
curl -X POST https://<host>/stt -H "x-app-key: $APP_KEY" -F file=@sample.wav
```
المتوقع: `{"text": "..."}`. الملف لازم يكون أقل من ١٠ ميجا وأقل من ٦٠ ثانية.

## ٤) ملاحظات تشغيل
- الذاكرة: التفسير بيتحمّل في الرام (~٤٠ ميجا). الخطة المجانية بتكفي.
- الخطة المجانية في Render بتنام بعد خمول، فأول طلب بعد النوم بياخد وقت. لو ده مش مقبول: خطة مدفوعة أو أي VPS.
- حدود الطلبات في الذاكرة لكل نسخة (٣٠/دقيقة للسؤال، ١٠/دقيقة للصوت) — لو زوّدت نسخ، كل نسخة ليها عدّادها.
- ffmpeg/ffprobe لازم يكونوا موجودين (الدوكر بيظبطهم). من غيرهم فحص المدة بيتخطى.
- مفيش تخزين لأي صوت ولا نص تسجيل في اللوجز.

## ٥) اختبارات
```
pip install pytest
python -m pytest -q tests
```
١٢ اختبار. بيشتغلوا من غير أي مفتاح حقيقي (بيستخدموا وضع الاختبار).
