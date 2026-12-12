"""Rafiq backend — خدمة التفسير المحفوظ وتحويل الكلام العربي.

- مفيش أي توليد نص ديني: كل التفسير من tafsir_muyassar.json (التفسير الميسر).
- الفلتر الشرعي بيشتغل قبل البحث.
- المصادقة بمفتاح تطبيق، حد لحجم الطلب، وحد لعدد الطلبات لكل IP.
"""
import hmac
import ipaddress
import json
import logging
import asyncio
import hashlib
import os
import threading
import time
from collections import OrderedDict, deque

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from rafiq import chat as chat_mod
from rafiq import concepts as concepts_mod
from rafiq import recitation as recitation_mod
from rafiq import resolve as resolve_mod
from rafiq import stt as stt_mod
from rafiq import tts as tts_mod
from rafiq.adhkar import AdhkarIndex
from rafiq.app_help import APP_HELP
from rafiq.core import (
    CLARIFY_DEFAULT,
    EXPECTED_TAFSIR_RECORDS,
    FATWA_REPLY,
    NOTFOUND_TEXT,
    SOURCE_ID,
    SOURCE_LABEL,
    Router,
    SurahIndex,
    TafsirStore,
)
from rafiq.quran import QuranText
from rafiq.retrieval import Retriever

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("rafiq")

APP_KEY = os.getenv("APP_KEY", "")


def _key_list(raw):
    """قايمة مفاتيح من متغير فيه فواصل: المسافات والفراغ بيتشالوا."""
    return [k.strip() for k in (raw or "").split(",") if k.strip()]


def _valid_keys(app_keys, app_key):
    """المفاتيح المقبولة. APP_KEYS لو متظبط، وإلا APP_KEY القديم لوحده.

    أول مفتاح في APP_KEYS هو المفتاح الحالي، والباقي مفاتيح فترة الانتقال
    (نسخة قديمة لسه على تليفونات الناس).
    """
    listed = _key_list(app_keys)
    if listed:
        return listed
    return [app_key] if app_key else []


APP_KEYS = _key_list(os.getenv("APP_KEYS", ""))
RETIRED_KEYS = _key_list(os.getenv("APP_KEYS_RETIRED", ""))
VALID_KEYS = _valid_keys(os.getenv("APP_KEYS", ""), APP_KEY)
CURRENT_KEY = VALID_KEYS[0] if VALID_KEYS else ""

KEY_INVALID_TEXT = "مفتاح التطبيق غلط."
# النص اللي بيشوفه اللي على نسخة قديمة اتقفلت. التطبيق بيمسك على code مش على
# النص، فالكود ده ثابت: KEY_RETIRED.
KEY_RETIRED_TEXT = "النسخة دي من التطبيق اتوقفت. نزّل آخر تحديث من المتجر وارجع جرّب."


def _key_state(given):
    """ok / retired / invalid. المقارنة بالبايتات عشان الهيدر ممكن يبقى UTF-8."""
    raw = (given or "").encode("utf-8", "ignore")
    for key in RETIRED_KEYS:
        if hmac.compare_digest(raw, key.encode("utf-8")):
            return "retired"
    for key in VALID_KEYS:
        if hmac.compare_digest(raw, key.encode("utf-8")):
            return "ok"
    return "invalid"


def _app_version(request):
    """X-App-Version لو رقم صحيح. أي حاجة تانية بترجع فاضي ومش بترفض الطلب."""
    raw = (request.headers.get("x-app-version") or "").strip()
    return raw if raw.isdigit() else ""
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
DEV_STUB = os.getenv("RAFIQ_DEV_STUB", "") == "1"
MAX_BODY = 12 * 1024 * 1024
RATE_LIMITS = {"/ask": (30, 60), "/chat": (60, 60), "/resolve": (60, 60), "/stt": (10, 60),
               "/tts": (60, 60), "/recitation": (120, 60)}
MAX_QUERY = 500

# سقوف يومية: مفتاح التطبيق موجود جوه الـAPK، فأي حد يقدر يستخرجه.
# السقف اليومي هو اللي بيمنع إن حد يحرق رصيد Groq بتاع أحمد (نفس حساب التسميع).
# سقف كلي لكل المسارات: مفيش حد لكل IP ممكن نعتمد عليه، لأن العميل بيقدر
# يكتب X-Forwarded-For بنفسه (اتجرب لايف: ٣٢ طلب بـ٣٢ قيمة مختلفة كلهم عدّوا).
# السقف ده بيحد أقصى الضرر لو حد لف على حد الـIP.
GLOBAL_LIMITS = {
    "/chat": int(os.getenv("RAFIQ_GLOBAL_CHAT_PER_MIN", "60")),
    "/ask": int(os.getenv("RAFIQ_GLOBAL_ASK_PER_MIN", "240")),
    "/resolve": int(os.getenv("RAFIQ_GLOBAL_RESOLVE_PER_MIN", "240")),
    "/stt": int(os.getenv("RAFIQ_GLOBAL_STT_PER_MIN", "20")),
    "/tts": int(os.getenv("RAFIQ_GLOBAL_TTS_PER_MIN", "60")),
    "/recitation": int(os.getenv("RAFIQ_GLOBAL_RECITATION_PER_MIN", "900")),
}

DAILY_LIMITS = {
    "/chat": int(os.getenv("RAFIQ_DAILY_CHAT", "1500")),
    "/ask": int(os.getenv("RAFIQ_DAILY_ASK", "20000")),
    "/resolve": int(os.getenv("RAFIQ_DAILY_RESOLVE", "20000")),
    "/stt": int(os.getenv("RAFIQ_DAILY_STT", "600")),
    "/tts": int(os.getenv("RAFIQ_DAILY_TTS", "3000")),
    "/recitation": int(os.getenv("RAFIQ_DAILY_RECITATION", "100000")),
}
# سقف لكل جهاز في اليوم: ده السقف اللي بيخص المستخدم نفسه.
# الـIP في مصر بيبقى مشترك بين ناس كتير (شبكة الموبايل)، فسقف الـIP
# كان ممكن يتصرف قبل ما أحمد يسأل سؤال واحد.
DAILY_PER_DEVICE = {
    "/chat": int(os.getenv("RAFIQ_DAILY_CHAT_PER_DEVICE", "600")),
    "/stt": int(os.getenv("RAFIQ_DAILY_STT_PER_DEVICE", "100")),
    "/tts": int(os.getenv("RAFIQ_DAILY_TTS_PER_DEVICE", "600")),
    "/resolve": int(os.getenv("RAFIQ_DAILY_RESOLVE_PER_DEVICE", "1000")),
}
# سقف الـIP اليومي بقى سقف إساءة عالي، مش حصة مستخدم.
DAILY_PER_IP = {"/chat": int(os.getenv("RAFIQ_DAILY_CHAT_PER_IP", "3000")),
                "/stt": int(os.getenv("RAFIQ_DAILY_STT_PER_IP", "600")),
                "/tts": int(os.getenv("RAFIQ_DAILY_TTS_PER_IP", "3000"))}
MAX_DEVICE_KEYS = 50000
# أقصى عدد مفاتيح في عدّاد الدقيقة، عشان الهيدر المزوّر ميكبّرش الذاكرة.
MAX_BUCKETS = 5000
# CORS مقفول افتراضيًا. لو صفحة الاختبار محتاجاه، حدد الأوريجن بالظبط:
# RAFIQ_CORS_ORIGINS=https://example.com
CORS_ORIGINS = [o.strip() for o in os.getenv("RAFIQ_CORS_ORIGINS", "").split(",") if o.strip()]

CHAT_MODEL = os.getenv("RAFIQ_CHAT_MODEL", "openai/gpt-oss-120b")
CHAT_GATE_MODEL = os.getenv("RAFIQ_CHAT_GATE_MODEL", "qwen/qwen3.8-27b")
CHAT_MAX_TOKENS = int(os.getenv("RAFIQ_CHAT_MAX_TOKENS", "400"))
CHAT_FALLBACK_MODEL = os.getenv("RAFIQ_CHAT_FALLBACK_MODEL", "openai/gpt-oss-20b")
# لما Groq يقول 429 بنستنى شوية ونحاول تاني بدل ما نرد «مشغول» على طول.
CHAT_QUEUE_SECONDS = float(os.getenv("RAFIQ_CHAT_QUEUE_SECONDS", "20"))
CHAT_QUEUE_STEP = float(os.getenv("RAFIQ_CHAT_QUEUE_STEP", "4"))

index = SurahIndex()
store = TafsirStore()
router = Router(index, store)
quran = QuranText()


def _require_ready_quran(q):
    # نص القرآن أساس أي رد فيه آية: لو الملف مش سليم (بصمة مختلفة، عدد آيات
    # غلط) الخدمة مش بتقوم أصلًا، بدل ما ترد بنص مش مطابق للمعتمد. النشر بيفشل
    # بصوت عالي والنسخة الشغالة القديمة بتفضل زي ما هي.
    if not q.ready:
        raise RuntimeError(
            "quran text not usable: %s (%s)"
            % (q.error or "unknown error", q.path))


_require_ready_quran(quran)
adhkar = AdhkarIndex()
retriever = Retriever(index, store, router)
# سجل المفاهيم لازم يكون موجود فعلًا: ملف ناقص معناها الراوتر ميت من غير ما
# حد ياخد باله، فبنفشل بصراحة وقت التشغيل بدل ما نسكت.
CONCEPTS_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "data", "concepts.json")
if not os.path.exists(CONCEPTS_PATH):
    raise RuntimeError("concept index missing: %s (copy data/ into the image)" % CONCEPTS_PATH)
concepts = concepts_mod.Concepts(path=CONCEPTS_PATH)
if not concepts.items:
    raise RuntimeError("concept index empty: %s" % CONCEPTS_PATH)

chat_service = chat_mod.ChatService(
    router, retriever, quran, APP_HELP, GROQ_API_KEY,
    model=CHAT_MODEL, gate_model=CHAT_GATE_MODEL, max_tokens=CHAT_MAX_TOKENS,
    fallback_model=CHAT_FALLBACK_MODEL, adhkar=adhkar, concepts=concepts,
)

resolve_mod.require_secret()          # مفيش RAFIQ_LOG_SECRET/APP_KEY = ما تقومش أصلاً
resolve_service = resolve_mod.ResolveService(
    index, store, router, quran, retriever, concepts=concepts,
    client=chat_mod.GroqClient(GROQ_API_KEY),
    model=os.getenv("RAFIQ_RESOLVE_MODEL", CHAT_MODEL),
)

API_VERSION = "1.1"
app = FastAPI(title="Rafiq backend", version=API_VERSION)
if CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["X-App-Key", "Content-Type"],
        max_age=600,
    )
_hits = OrderedDict()
_hits_lock = threading.Lock()
_daily = {}
_daily_lock = threading.Lock()
_day = {"date": ""}


def _is_ip(value):
    try:
        ipaddress.ip_address(value)
    except (ValueError, TypeError):
        return False
    return True


def _is_public_ip(value):
    try:
        addr = ipaddress.ip_address(value)
    except (ValueError, TypeError):
        return False
    return addr.is_global


def _client_ip(request):
    """IP العميل الحقيقي.

    X-Forwarded-For كله بيتكتب من العميل، ومفيش ضمان إن الاستضافة تضيف IP
    الحقيقي في آخر القايمة: اتجرب على Render بـ٣٢ طلب، كل واحد بـXFF مزوّر
    مختلف، وكلهم عدّوا (٣٢×200). فالأساس هو IP الاتصال نفسه
    (request.client.host)، وهو اللي الاستضافة بتحطه ومحدش يقدر يزوّره.

    بنرجع لآخر هوب في XFF في حالتين بس: لما الاتصال نفسه جاي من IP خاص
    أو محلي (سيرفر وسيط على نفس الجهاز)، أو لما يكون مش IP أصلاً.
    """
    host = request.client.host if request.client else ""
    if _is_public_ip(host):
        return host
    forwarded = request.headers.get("x-forwarded-for", "")
    hops = [h.strip() for h in forwarded.split(",") if h.strip()]
    if hops:
        # الاستضافة بتحط IP الحقيقي في أول القايمة، والباقي بيتكتب من العميل.
        # (اتجرب: آخر قيمة بتتزوّر، والطلبات كلها بتعدّي.)
        # ريندر بتقول بنفسها إن أول قيمة هي IP العميل الحقيقي:
        # https://render.com/articles/how-render-handles-ddos-attacks
        # و«we set the first IP in the list to the real client IP» على
        # feedback.render.com/p/send-the-correct-x_forwarded_for.
        # اللي مش IP صالح (نص، بورت) بيتجاهل.
        first = hops[0].split(":")[0] if hops[0].count(":") == 1 else hops[0]
        if _is_ip(first):
            return first
    return host or "unknown"


def _prune_hits(now):
    """بنشيل العدّادات اللي شباكها خلص بس.

    قبل كده كانت أي مفاتيح جديدة بتطرد أقدم عدّاد، فحد عنده 30 طلب في الدقيقة
    يقدر يبعت مفاتيح X-Forwarded-For جديدة تفضّي عدّاده ويبدأ من الأول.
    """
    dead = [k for k, q in _hits.items()
            if not q or now - q[-1] > RATE_LIMITS.get(k[0], (0, 60))[1]]
    for key in dead:
        _hits.pop(key, None)


def _limited(bucket, ip):
    limit, window = RATE_LIMITS[bucket]
    now = time.time()
    key = (bucket, ip)
    with _hits_lock:
        q = _hits.get(key)
        if q is None:
            _prune_hits(now)
            if len(_hits) >= MAX_BUCKETS:
                # الذاكرة وصلت حدها وكل اللي فيها شغال: بنرد 429 بدل ما نطرد
                # عدّاد شغال ونفتح الباب لحد يفضّي عدّاده.
                return window
            q = deque()
            _hits[key] = q
        else:
            _hits.move_to_end(key)
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return int(window - (now - q[0])) + 1
        q.append(now)
    return 0


# محاولات المفتاح الغلط: مش بتتسجل في عدّاد المسار، فكانت بتعدي بلا حد.
AUTH_FAIL_LIMIT = int(os.getenv("RAFIQ_AUTH_FAIL_PER_MIN", "30"))
_auth_fails = {}
_auth_fails_lock = threading.Lock()


def _failed_auth(ip):
    """عدّاد صغير لكل IP على المفاتيح الغلط. بيرجّع ثواني الانتظار أو 0."""
    now = time.time()
    with _auth_fails_lock:
        q = _auth_fails.get(ip)
        if q is None:
            dead = [k for k, dq in _auth_fails.items() if not dq or now - dq[-1] > 60]
            for k in dead:
                _auth_fails.pop(k, None)
            if len(_auth_fails) >= MAX_BUCKETS:
                return 60
            q = deque()
            _auth_fails[ip] = q
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= AUTH_FAIL_LIMIT:
            return int(60 - (now - q[0])) + 1
        q.append(now)
    return 0


_429 = {}
_429_lock = threading.Lock()


def _note_429(kind, bucket):
    """كل 429 بيتسجل: النوع والمسار والوقت والعدد التراكمي.

    عشان نعرف قبل المستخدم إن فيه حد بيترد عليه، والعداد بيظهر في /health.
    """
    key = "%s:%s" % (kind, bucket)
    with _429_lock:
        cur = _429.get(key) or {"count": 0, "last": 0}
        _429[key] = {"count": cur["count"] + 1, "last": int(time.time())}
    log.warning("rate limited %s", key)


def _over_global(bucket):
    """True لو السقف الكلي للمسار اتعدّى في الدقيقة الأخيرة."""
    limit = GLOBAL_LIMITS.get(bucket)
    if not limit:
        return False
    now = time.time()
    key = (bucket, "*")
    with _hits_lock:
        q = _hits.get(key)
        if q is None:
            q = deque()
            _hits[key] = q
        else:
            _hits.move_to_end(key)
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(now)
    return False


def _seconds_to_midnight():
    now = time.localtime()
    return max(60, 24 * 3600 - (now.tm_hour * 3600 + now.tm_min * 60 + now.tm_sec))


def _daily_limited(bucket, ip, device=""):
    """سقف يومي عام، وسقف لكل جهاز، وسقف إساءة لكل IP."""
    limit = DAILY_LIMITS.get(bucket)
    per_device = DAILY_PER_DEVICE.get(bucket)
    per_ip = DAILY_PER_IP.get(bucket)
    if not limit and not per_ip:
        return 0
    day = time.strftime("%Y-%m-%d")
    with _daily_lock:
        if _day["date"] != day:
            _day["date"] = day
            _daily.clear()
        if limit:
            key = (bucket, "global")
            _daily[key] = _daily.get(key, 0) + 1
            if _daily[key] > limit:
                return _seconds_to_midnight()
        if per_device and device and len(_daily) < MAX_DEVICE_KEYS:
            key = (bucket, "dev", device)
            _daily[key] = _daily.get(key, 0) + 1
            if _daily[key] > per_device:
                return _seconds_to_midnight()
        if per_ip:
            key = (bucket, "ip", ip)
            _daily[key] = _daily.get(key, 0) + 1
            if _daily[key] > per_ip:
                return _seconds_to_midnight()
    return 0


def _device_key(request):
    """مفتاح الجهاز للسقف اليومي.

    النسخ الجديدة بتبعت x-device-id، والنسخ اللي على تليفونات الناس (vc90 / 3.10)
    بتبعت x-device بس. لو الاتنين موجودين، x-device-id هو اللي بيتحسب.
    """
    for name in ("x-device-id", "x-device"):
        value = (request.headers.get(name) or "").strip()[:64]
        if value and all(c.isalnum() or c in "-_.:" for c in value):
            return value, name
    return "", "ip"


SLOW_OPEN_SECONDS = 10


def _short_key(device):
    return hashlib.sha256(device.encode()).hexdigest()[:8] if device else "-"


def _log_chat_out(result):
    """كل رد /chat بيتسجل بنوعه وحجمه: عشان نعرف هل السيرفر سلّم رد يتعرض ولا لأ."""
    try:
        size = len(json.dumps(result, ensure_ascii=False))
    except Exception:
        size = -1
    log.info("chat_out kind=%s len=%d fallback=%s",
             result.get("kind"), size, bool(result.get("fallback")))


async def _slow_watch(path, device, started):
    """لو الطلب لسه مفتوح بعد SLOW_OPEN_SECONDS، نقول كده في اللوج.

    بيفرّق بين رد بطيء ورد التطبيق استسلم قبل ما يوصله الرد.
    """
    await asyncio.sleep(SLOW_OPEN_SECONDS)
    log.warning("slow_open route=%s key=%s age=%.1fs", path, _short_key(device),
                time.time() - started)


@app.middleware("http")
async def guard(request: Request, call_next):
    started = time.time()
    device = ""
    path = request.url.path
    if path != "/health":
        if not VALID_KEYS:
            return JSONResponse({"code": "SERVER_KEY_MISSING",
                                 "text": "السيرفر مش متظبط: مفتاح التطبيق ناقص."},
                                status_code=503)
        # المقارنة بالبايتات: المفتاح ممكن يوصل بحروف مش ASCII في هيدر،
        # وhmac.compare_digest بيرمي TypeError على نص مش ASCII، فكان بيبقى 500.
        given = request.headers.get("x-app-key", "")
        state = _key_state(given)
        if state != "ok":
            ip_now = _client_ip(request)
            log.warning("auth_fail state=%s app_version=%s key=%s ip=%s", state,
                        _app_version(request) or "-",
                        hashlib.sha256(given.encode("utf-8", "ignore")).hexdigest()[:8] if given else "-",
                        ip_now)
            if state == "retired":
                # مفتاح متقاعد: 401 بكود ثابت عشان التطبيق يعرف يقول «حدّث».
                # مش بيدخل عدّاد المحاولات الغلط: صاحبه مش بيكسّر، نسخته قديمة.
                return JSONResponse({"code": "KEY_RETIRED", "text": KEY_RETIRED_TEXT},
                                    status_code=401)
            wait = _failed_auth(ip_now)
            if wait:
                _note_429("auth", "fail")
                return JSONResponse({"code": "AUTH_LIMITED",
                                     "text": "محاولات مفتاح غلط كتير. استنى شوية."},
                                    status_code=429, headers={"Retry-After": str(wait)})
            return JSONResponse({"code": "KEY_INVALID", "text": KEY_INVALID_TEXT},
                                status_code=401)
    # قراءة الجسم بعد المصادقة: قبل كده كان بيقرأ ١٢ ميجا من طلب مفيهوش مفتاح
    # صحيح وبعدين يرد 413، يعني حد من غير مفتاح يقدر يشغل السيرفر بحجم.
    if request.method == "POST":
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY:
            return JSONResponse({"detail": "الطلب أكبر من الحد المسموح."}, status_code=413)
        # الحجم بيتقاس من البايتات الفعلية كمان، مش من الهيدر بس،
        # عشان الطلب المقسّم (chunked) من غير content-length ميتعداش الحد.
        body = bytearray()
        try:
            async for chunk in request.stream():
                body += chunk
                if len(body) > MAX_BODY:
                    return JSONResponse({"detail": "الطلب أكبر من الحد المسموح."}, status_code=413)
        except Exception:
            return JSONResponse({"detail": "الطلب اتقطع."}, status_code=400)
        # بنحفظ اللي قرياه عشان الـendpoint تقراه من غير ما تستهلك الـstream تاني.
        request._body = bytes(body)
    if path != "/health":
        if path.startswith("/chat"):
            bucket = "/chat"
        elif path.startswith("/stt"):
            bucket = "/stt"
        elif path.startswith("/tts"):
            bucket = "/tts"
        elif path.startswith("/recitation"):
            bucket = "/recitation"
        elif path.startswith("/resolve"):
            # /resolve ليه سقفه هو؛ من غير السطر ده كان بيتحسب على /ask
            # ويستهلك حصته اليومية.
            bucket = "/resolve"
        else:
            bucket = "/ask"
        ip = _client_ip(request)
        device, device_src = _device_key(request)
        if bucket in ("/chat", "/stt", "/tts", "/resolve"):
            # دليل مرئي في اللوج على أي هيدر اتحسب: من غيره مفيش طريقة نعرف
            # هل الطلب اتحسب على الجهاز ولا على الـIP.
            log.info("device_key route=%s src=%s key=%s", bucket, device_src,
                     hashlib.sha256(device.encode()).hexdigest()[:8] if device else "-")
        wait = _limited(bucket, ip)
        if wait:
            _note_429("minute", bucket)
            return JSONResponse(
                {"detail": "طلبات كتير في وقت قصير. جرّب بعد شوية."},
                status_code=429,
                headers={"Retry-After": str(wait)},
            )
        if _over_global(bucket):
            _note_429("global", bucket)
            return JSONResponse(
                {"detail": "السيرفر مشغول دلوقتي. جرّب بعد شوية."},
                status_code=429,
                headers={"Retry-After": "30"},
            )
        wait = _daily_limited(bucket, ip, device)
        if wait:
            _note_429("daily", bucket)
            return JSONResponse(
                {"detail": "الحد اليومي خلص. جرّب بكرة."},
                status_code=429,
                headers={"Retry-After": str(wait)},
            )
    slow_task = None
    if request.method == "POST" and path.startswith(("/chat", "/stt", "/tts")):
        slow_task = asyncio.create_task(_slow_watch(path, device, started))
    try:
        response = await call_next(request)
    finally:
        if slow_task is not None:
            slow_task.cancel()
    log.info("%s %s %s %.0fms", request.method, path, response.status_code, (time.time() - started) * 1000)
    return response


class AskBody(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY)


@app.get("/health")
def health(request: Request):
    tafsir_records = len(store)
    healthy = bool(quran.ready) and tafsir_records == EXPECTED_TAFSIR_RECORDS
    body = {
        "status": "ok" if healthy else "degraded",
        "surahs": len(index.names),
        "tafsir_records": tafsir_records,
    }
    # /health مفتوح للكل (keep-warm وRender بيضربوه من غير مفتاح): بره بيرجع
    # الحالة والأعداد بس. التفاصيل (الصوت، الحصص، الموديل، حالة النص) لمين
    # معاه مفتاح التطبيق.
    given = request.headers.get("x-app-key", "")
    if given and _key_state(given) == "ok":
        body.update({
            "api": API_VERSION,
            "stt": "groq" if GROQ_API_KEY else ("stub" if DEV_STUB else "disabled"),
            "recitation": "quran-foundation",
            "recitation_cache": recitation_mod.cache_stats(),
            "tts": tts_mod.status(),
            "rate_429": dict(_429),
            "chat": {
                "model": CHAT_MODEL,
                "enabled": bool(GROQ_API_KEY),
                "quran": quran.status(),
            },
        })
    return body


@app.get("/copy")
def copy_codes():
    """النصوص الثابتة اللي التطبيق بيعرضها، من مكان واحد عشان مفيش نسختين."""
    return {
        "codes": {
            "FATWA": FATWA_REPLY,
            "NO_ANCHOR": CLARIFY_DEFAULT,
            "NO_TAFSIR": NOTFOUND_TEXT,
        },
        "source": {"id": SOURCE_ID, "label": SOURCE_LABEL},
    }


class ResolveBody(BaseModel):
    request_id: str = Field(max_length=256)
    query: str = Field(min_length=1, max_length=MAX_QUERY)


@app.post("/resolve")
def resolve(body: ResolveBody):
    return resolve_service.resolve(body.request_id, body.query)


@app.post("/ask")
def ask(body: AskBody):
    result = router.route(body.query)
    result["query"] = body.query
    return result


class ChatBody(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY)
    history: list = Field(default_factory=list)


def _never_empty(result, query, reason=""):
    """مفيش رد فاضي للمستخدم: يا نص حقيقي يا سطر صريح إن المصدر مش بيغطي."""
    if (result.get("text") or "").strip():
        _log_chat_out(result)
        return result
    logging.getLogger("rafiq.chat").warning(
        "chat_empty_body %s kind=%s reason=%s",
        chat_mod.qmeta(query), result.get("kind"), reason)
    if reason.startswith("status_429") or reason == "network":
        # مشغول مش زي «المصدر مش بيغطي»: لازم المستخدم يعرف إن المشكلة وقتية.
        result["text"] = chat_mod.BUSY_LINE
        result["kind"] = "busy"
        result["code"] = "BUSY"
    else:
        result["text"] = chat_mod.NO_CONTEXT_LINE
        result["kind"] = "no_context"
        result["code"] = "NO_CONTEXT"
    result["generated"] = False
    _log_chat_out(result)
    return result


@app.post("/chat")
async def chat(body: ChatBody):
    """رد مبني على موديل، محصور في المصدر، وبيرجع للسلوك القديم لو الموديل وقع."""
    deadline = time.time() + CHAT_QUEUE_SECONDS
    while True:
        try:
            result = await chat_service.answer(body.query, body.history)
            break
        except chat_mod.ChatError as exc:
            # طابور قصير: لو الموديل مشغول، نستنى ونحاول تاني قبل ما نقول «مشغول».
            if exc.reason == "status_429" and time.time() < deadline:
                await asyncio.sleep(CHAT_QUEUE_STEP)
                continue
            result = router.route(body.query)
            result["fallback"] = True
            result["fallback_reason"] = exc.reason
            result["query"] = body.query
            return _never_empty(result, body.query, exc.reason)
    result["fallback"] = False
    result["query"] = body.query
    return _never_empty(result, body.query, "empty_text")


@app.post("/stt")
async def stt(file: UploadFile = File(...)):
    data = await file.read()
    try:
        return await stt_mod.transcribe(file.filename, data, GROQ_API_KEY, DEV_STUB)
    except stt_mod.SttError as e:
        raise HTTPException(status_code=e.status, detail=e.message)


@app.get("/recitation")
async def recitation_reciters():
    """قائمة القراء المتاحين للاختيار في التطبيق."""
    return {
        "default": recitation_mod.DEFAULT_RECITER,
        "attribution": recitation_mod.ATTRIBUTION,
        "reciters": [
            {"slug": slug, "id": info["id"], "name_ar": info["ar"], "name_en": info["en"]}
            for slug, info in recitation_mod.RECITERS.items()
        ],
    }


@app.get("/recitation/{surah}/{ayah}")
async def recitation(surah: int, ayah: int, reciter: str = recitation_mod.DEFAULT_RECITER, meta: int = 0):
    """تلاوة الآية بصوت قارئ حقيقي. الملف بيتخزن ٦ أيام كحد أقصى حسب شروط المؤسسة."""
    if not 1 <= surah <= 114:
        raise HTTPException(status_code=404, detail="رقم السورة غلط.")
    if not 1 <= ayah <= index.count(surah):
        raise HTTPException(status_code=404, detail="رقم الآية غلط في السورة دي.")
    try:
        path, state, source = await recitation_mod.get_audio(surah, ayah, reciter)
        _, info = recitation_mod.reciter(reciter)
    except recitation_mod.RecitationError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    if meta:
        return JSONResponse({
            "surah": surah,
            "ayah": ayah,
            "reciter": {"slug": reciter.lower(), "ar": info["ar"], "en": info["en"]},
            "audio_url": f"/recitation/{surah}/{ayah}?reciter={reciter.lower()}",
            "cache": state,
            "source": source,
            "attribution": recitation_mod.ATTRIBUTION,
        })
    headers = {
        "Cache-Control": "public, max-age=604800",
        "X-Cache": state,
        "X-Reciter": info["en"],
        "X-Reciter-Id": str(info["id"]),
        "X-Attribution": "Quran Foundation (quran.foundation) - credit Quran Foundation and the reciter",
    }
    return FileResponse(path, media_type="audio/mpeg", headers=headers)


class TtsBody(BaseModel):
    text: str = Field(min_length=1)
    voice: str = tts_mod.DEFAULT_VOICE
    rate: str = tts_mod.DEFAULT_RATE


def _tts_headers(state, engine, details, latency_ms):
    counters = tts_mod.counters()
    remaining = tts_mod.EDGE_DAILY_CHARS - counters["edge_chars"]
    if tts_mod.AZURE_KEY and counters["azure_chars"] < tts_mod.AZURE_MONTHLY_CHARS:
        remaining = min(remaining, tts_mod.AZURE_MONTHLY_CHARS - counters["azure_chars"])
    return {
        "Cache-Control": "public, max-age=2592000",
        "ETag": '"tts-%s"' % details["key"],
        "X-TTS-Engine": engine or "cache",
        "X-TTS-Voice": tts_mod.VOICES[details["voice"]]["id"],
        "X-TTS-Cache": state,
        "X-TTS-Chars": str(details["chars"]),
        "X-TTS-Key": details["key"],
        "X-TTS-Quota-Remaining": str(max(0, remaining)),
        "X-TTS-Latency-Ms": str(int(latency_ms)),
    }


async def _tts_serve(request: Request, text: str, voice: str, rate: str):
    """الصوت من المخزن لو موجود، وإلا بيتولد مرة واحدة وبيتخزن.

    الهيدرز بتخلي التطبيق يعرف المحرك والصوت وهل جه من المخزن وباقي الحصة،
    والـETag بيوفر عليه التحميل لو الملف عنده أصلاً (304).
    """
    started = time.time()
    try:
        path, state, engine, details = await tts_mod.get_audio(text, voice, rate)
    except tts_mod.TtsError as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        raise HTTPException(status_code=exc.status, detail=exc.message, headers=headers)
    headers = _tts_headers(state, engine, details, (time.time() - started) * 1000)
    if (request.headers.get("if-none-match") or "").strip() == headers["ETag"]:
        not_modified = {k: v for k, v in headers.items()
                        if k.startswith(("Cache-Control", "ETag", "X-TTS"))}
        not_modified["X-TTS-Cache"] = "revalidated"
        return Response(status_code=304, headers=not_modified)
    return FileResponse(path, media_type="audio/mpeg", headers=headers)


@app.get("/tts/voices")
def tts_voices():
    """الأصوات المتاحة والسرعة المسموحة، عشان التطبيق يبني منها القائمة."""
    return {
        "default": tts_mod.DEFAULT_VOICE,
        "max_chars": tts_mod.MAX_CHARS,
        "rates": sorted(tts_mod.RATES),
        "voices": [
            {"slug": slug, "id": info["id"], "name_ar": info["ar"],
             "name_en": info["en"], "gender": info["gender"]}
            for slug, info in tts_mod.VOICES.items()
        ],
    }


@app.post("/tts")
async def tts(request: Request, body: TtsBody):
    """تحويل نص التفسير لكلام. الملف بيرجع mp3 جاهز للتشغيل."""
    return await _tts_serve(request, body.text, body.voice, body.rate)


@app.get("/tts")
async def tts_get(request: Request, text: str = "", voice: str = tts_mod.DEFAULT_VOICE,
                  rate: str = tts_mod.DEFAULT_RATE):
    """نفس /tts بالـGET: أسهل للعملاء اللي مش بتبعت JSON."""
    return await _tts_serve(request, text, voice, rate)
