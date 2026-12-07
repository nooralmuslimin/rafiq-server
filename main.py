"""Rafiq backend — خدمة التفسير المحفوظ وتحويل الكلام العربي.

- مفيش أي توليد نص ديني: كل التفسير من tafsir_muyassar.json (التفسير الميسر).
- الفلتر الشرعي بيشتغل قبل البحث.
- المصادقة بمفتاح تطبيق، حد لحجم الطلب، وحد لعدد الطلبات لكل IP.
"""
import hmac
import logging
import os
import time
from collections import defaultdict, deque

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from rafiq import stt as stt_mod
from rafiq.core import Router, SurahIndex, TafsirStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("rafiq")

APP_KEY = os.getenv("APP_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
DEV_STUB = os.getenv("RAFIQ_DEV_STUB", "") == "1"
MAX_BODY = 12 * 1024 * 1024
RATE_LIMITS = {"/ask": (30, 60), "/stt": (10, 60)}
MAX_QUERY = 500

index = SurahIndex()
store = TafsirStore()
router = Router(index, store)

app = FastAPI(title="Rafiq backend", version="1.0")
_hits = defaultdict(deque)


def _client_ip(request):
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _limited(bucket, ip):
    limit, window = RATE_LIMITS[bucket]
    now = time.time()
    q = _hits[(bucket, ip)]
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= limit:
        return int(window - (now - q[0])) + 1
    q.append(now)
    return 0


@app.middleware("http")
async def guard(request: Request, call_next):
    started = time.time()
    path = request.url.path
    if request.method == "POST":
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY:
            return JSONResponse({"detail": "الطلب أكبر من الحد المسموح."}, status_code=413)
    if path != "/health":
        if not APP_KEY:
            return JSONResponse({"detail": "السيرفر مش متظبط: مفتاح التطبيق ناقص."}, status_code=503)
        given = request.headers.get("x-app-key", "")
        if not hmac.compare_digest(given, APP_KEY):
            return JSONResponse({"detail": "مفتاح التطبيق غلط."}, status_code=401)
        bucket = "/stt" if path.startswith("/stt") else "/ask"
        wait = _limited(bucket, _client_ip(request))
        if wait:
            return JSONResponse(
                {"detail": "طلبات كتير في وقت قصير. جرّب بعد شوية."},
                status_code=429,
                headers={"Retry-After": str(wait)},
            )
    response = await call_next(request)
    log.info("%s %s %s %.0fms", request.method, path, response.status_code, (time.time() - started) * 1000)
    return response


class AskBody(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "surahs": len(index.names),
        "tafsir_records": len(store),
        "stt": "groq" if GROQ_API_KEY else ("stub" if DEV_STUB else "disabled"),
    }


@app.post("/ask")
def ask(body: AskBody):
    result = router.route(body.query)
    result["query"] = body.query
    return result


@app.post("/stt")
async def stt(file: UploadFile = File(...)):
    data = await file.read()
    try:
        return await stt_mod.transcribe(file.filename, data, GROQ_API_KEY, DEV_STUB)
    except stt_mod.SttError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
