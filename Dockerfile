FROM python:3.11-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py surahs.json tafsir_muyassar.json quran.json adhkar.json adhkar_info.json ./
COPY data ./data
COPY rafiq ./rafiq

# مش بنشغل كـroot: الملفات محتاجة قراية بس، والمخازن (tts وrecitation) بتتكتب
# في /tmp/rafiq-cache اللي أي مستخدم يقدر يكتب فيه.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin app \
 && chown -R app:app /app
USER app

ENV PORT=8000 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000

# فحص صحة جوه الكونتينر لـdocker run محلي. Render بيستخدم فحصه هو (TCP أو
# HTTP على /health) ومش بيقرا الـHEALTHCHECK ده، فوجوده مش بيأثر على النشر.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import os,sys,urllib.request; p=os.environ.get('PORT','8000'); sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/health' % p, timeout=4).status == 200 else 1)"

# --no-access-log: مسار /tts?text= فيه نص الآية أو الذكر في الـURL، ولوج
# الوصول كان بيكتبه. الأخطاء واللوج اللي إحنا بنكتبه بإيدنا بيفضلوا زي ما هم.
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port $PORT --no-access-log"]
