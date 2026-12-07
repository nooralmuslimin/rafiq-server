"""تحويل النص لكلام عربي بصوت Azure العصبي (ar-SA-HamedNeural).

طريقتين للوصول، بنفس الواجهة:
1. مفتاح Azure Speech الرسمي لو موجود (AZURE_SPEECH_KEY + AZURE_SPEECH_REGION).
   ده المسار المفضّل، ومحدود بـ ٥٠٠ ألف حرف شهريًا في الخطة المجانية، فالسيرفر
   بيوقف عنده عند ٤٥٠ ألف حرف ويحوّل تلقائي على المسار التاني.
2. خدمة القراءة الصوتية بتاعة Edge من غير مفتاح (نفس اللي بيستخدمها المتصفح).
   شغالة من غير حساب، ومفيش عليها ضمان من مايكروسوفت، فهي مسار احتياطي
   وبتتحط في الحساب لو المفتاح مش موجود.

الصوت بيتخزن على السيرفر، فالنص اللي اتولّد قبل كده مبيتدفعش تاني ومبيتولدش تاني.
"""
import asyncio
import contextlib
import hashlib
import html
import json
import os
import time
from pathlib import Path

import httpx

try:  # مكتبة Edge اختيارية: لو مش متسطبة بنرجع خطأ واضح بدل ما السيرفر يقع.
    import edge_tts
except Exception:  # pragma: no cover
    edge_tts = None

CACHE_DIR = Path(os.getenv("RAFIQ_CACHE_DIR", "/tmp/rafiq-cache")) / "tts"
COUNTER_FILE = CACHE_DIR.parent / "tts_counters.json"
TTL_SECONDS = int(os.getenv("RAFIQ_TTS_TTL_DAYS", "30")) * 24 * 3600
MAX_CACHE_BYTES = int(os.getenv("RAFIQ_TTS_CACHE_MB", "300")) * 1024 * 1024
HTTP_TIMEOUT = 30.0

MAX_CHARS = int(os.getenv("RAFIQ_TTS_MAX_CHARS", "1200"))
# الخطة المجانية في Azure: ٥٠٠ ألف حرف عصبي في الشهر. بنقف قبلها بمساحة أمان.
AZURE_MONTHLY_CHARS = int(os.getenv("RAFIQ_TTS_AZURE_MONTHLY", "450000"))
# سقف عام للمسار المجاني، عشان الخدمة متتستغلش من حد.
EDGE_DAILY_CHARS = int(os.getenv("RAFIQ_TTS_EDGE_DAILY", "300000"))

VOICES = {
    "hamed": {"id": "ar-SA-HamedNeural", "ar": "حامد (سعودي)", "en": "Hamed (ar-SA)", "gender": "male"},
    "zariyah": {"id": "ar-SA-ZariyahNeural", "ar": "زارية (سعودية)", "en": "Zariyah (ar-SA)", "gender": "female"},
}
DEFAULT_VOICE = "hamed"
RATES = {"-20%", "-10%", "+0%", "+10%", "+20%"}
DEFAULT_RATE = "+0%"

AZURE_KEY = os.getenv("AZURE_SPEECH_KEY", "")
AZURE_REGION = os.getenv("AZURE_SPEECH_REGION", "westeurope")
AZURE_FORMAT = os.getenv("AZURE_TTS_FORMAT", "audio-24khz-48kbitrate-mono-mp3")
UA = "rafiq-server/1.0 (+https://github.com/nooralmuslimin/rafiq-server)"

_locks: dict = {}
_lock_users: dict = {}


@contextlib.asynccontextmanager
async def _key_lock(key):
    """قفل لكل نص على حدة.

    الطلبات المتزامنة على نفس النص بتستنى نتيجة واحدة بدل ما كل واحد يولّد
    من جديد ويستهلك من الحصة. القفل بيتمسح بعد آخر مستخدم عشان الذاكرة متكبرش.
    """
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    _lock_users[key] = _lock_users.get(key, 0) + 1
    try:
        async with lock:
            yield
    finally:
        _lock_users[key] -= 1
        if _lock_users[key] <= 0:
            _lock_users.pop(key, None)
            _locks.pop(key, None)


def _touch(path):
    """تحديث وقت آخر استخدام، عشان الإخلاء (LRU) يمسح الأقدم استخدامًا مش الأقدم إنشاءً."""
    try:
        os.utime(path, None)
    except OSError:
        pass


class TtsError(Exception):
    def __init__(self, status, message, retry_after=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.retry_after = retry_after


def _today():
    return time.strftime("%Y-%m-%d")


def _this_month():
    return time.strftime("%Y-%m")


def _load_counters():
    try:
        data = json.loads(COUNTER_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if data.get("month") != _this_month():
        data["month"] = _this_month()
        data["azure_chars"] = 0
    if data.get("day") != _today():
        data["day"] = _today()
        data["edge_chars"] = 0
    data.setdefault("azure_chars", 0)
    data.setdefault("edge_chars", 0)
    return data


def _save_counters(data):
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = COUNTER_FILE.with_suffix(".part")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, COUNTER_FILE)
    except OSError:
        pass


def counters():
    return _load_counters()


def cache_stats():
    try:
        files = list(CACHE_DIR.rglob("*.mp3"))
    except OSError:
        return {"files": 0, "bytes": 0}
    return {"files": len(files), "bytes": sum(f.stat().st_size for f in files if f.exists())}


def status():
    """حالة الصوت للسيرفر: المحرك الشغال، والحصص، والمخزن. بتظهر في /health."""
    data = _load_counters()
    azure_ok = bool(AZURE_KEY) and data["azure_chars"] < AZURE_MONTHLY_CHARS
    return {
        "engine": "azure" if azure_ok else "edge",
        "azure_configured": bool(AZURE_KEY),
        "edge_ready": edge_tts is not None,
        "azure_month_chars": data["azure_chars"],
        "azure_month_limit": AZURE_MONTHLY_CHARS,
        "edge_day_chars": data["edge_chars"],
        "edge_day_limit": EDGE_DAILY_CHARS,
        "max_chars": MAX_CHARS,
        "cache": cache_stats(),
        "voices": {slug: info["id"] for slug, info in VOICES.items()},
    }


def voice(slug):
    key = (slug or DEFAULT_VOICE).strip().lower()
    if key in VOICES:
        return key, VOICES[key]
    for k, info in VOICES.items():
        if key == info["id"].lower():
            return k, info
    raise TtsError(400, "الصوت ده مش متاح. المتاح: " + ", ".join(VOICES))


def check_rate(rate):
    r = (rate or DEFAULT_RATE).strip()
    if r not in RATES:
        raise TtsError(400, "سرعة القراءة لازم تكون واحدة من: " + ", ".join(sorted(RATES)))
    return r


def clean_text(text):
    t = (text or "").strip()
    if not t:
        raise TtsError(400, "النص فاضي.")
    if len(t) > MAX_CHARS:
        raise TtsError(413, f"النص أطول من {MAX_CHARS} حرف. قسّمه لجزئين.")
    return t


def cache_key(voice_id, rate, text):
    raw = f"{voice_id}|{rate}|{text}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:32]


def _paths(voice_id, key):
    base = CACHE_DIR / voice_id / key
    return base.with_suffix(".mp3"), base.with_suffix(".json")


def _fresh(mp3):
    try:
        return mp3.exists() and (time.time() - mp3.stat().st_mtime) < TTL_SECONDS
    except OSError:
        return False


def _prune():
    try:
        files = sorted(CACHE_DIR.rglob("*.mp3"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return
    total = sum(p.stat().st_size for p in files if p.exists())
    for path in files:
        if total <= MAX_CACHE_BYTES:
            break
        try:
            size = path.stat().st_size
            path.unlink()
            path.with_suffix(".json").unlink(missing_ok=True)
            total -= size
        except OSError:
            continue


async def _synth_azure(text, voice_id, rate):
    if not AZURE_KEY:
        raise TtsError(503, "مفتاح Azure مش متظبط.")
    ssml = (
        "<speak version='1.0' xml:lang='ar-SA'>"
        f"<voice xml:lang='ar-SA' name='{voice_id}'>"
        f"<prosody rate='{rate}'>{html.escape(text)}</prosody>"
        "</voice></speak>"
    )
    url = f"https://{AZURE_REGION}.tts.speech.microsoft.com/cognitiveservices/v1"
    headers = {
        "Ocp-Apim-Subscription-Key": AZURE_KEY,
        "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": AZURE_FORMAT,
        "User-Agent": UA,
    }
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as client:
        resp = await client.post(url, headers=headers, content=ssml.encode("utf-8"))
    if resp.status_code == 429:
        raise TtsError(429, "حصة Azure خلصت مؤقتًا.")
    if resp.status_code >= 400 or not resp.content:
        raise TtsError(502, f"Azure رجّع خطأ {resp.status_code}.")
    return resp.content


async def _synth_edge(text, voice_id, rate):
    if edge_tts is None:
        raise TtsError(503, "مسار الصوت المجاني مش متسطّب على السيرفر.")
    buf = bytearray()
    try:
        communicate = edge_tts.Communicate(text, voice_id, rate=rate)
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                buf.extend(chunk["data"])
    except Exception as exc:  # الشبكة أو الخدمة وقعت
        raise TtsError(502, f"خدمة الصوت المجانية مش راجعة دلوقتي ({type(exc).__name__}).")
    if not buf:
        raise TtsError(502, "خدمة الصوت المجانية رجّعت ملف فاضي.")
    return bytes(buf)


def pick_engine():
    """المفتاح الرسمي الأول لو موجود وحصته باقية، وبعده المسار المجاني."""
    data = _load_counters()
    if AZURE_KEY and data["azure_chars"] < AZURE_MONTHLY_CHARS:
        return "azure"
    if data["edge_chars"] < EDGE_DAILY_CHARS:
        return "edge"
    raise TtsError(429, "حد الصوت اليومي للسيرفر خلص. جرّب بكرة أو استخدم الصوت المحلي في التطبيق.", retry_after=3600)


async def get_audio(text, voice_slug=None, rate=None):
    """بيرجّع (مسار الملف، حالة المخزن، المحرك، تفاصيل)."""
    slug, info = voice(voice_slug)
    voice_id = info["id"]
    rate = check_rate(rate)
    text = clean_text(text)
    key = cache_key(voice_id, rate, text)
    mp3, meta = _paths(voice_id, key)

    if _fresh(mp3):
        _touch(mp3)
        engine = ""
        try:
            engine = json.loads(meta.read_text(encoding="utf-8")).get("engine", "")
        except (OSError, ValueError):
            pass
        return mp3, "hit", engine, {"chars": len(text), "key": key, "voice": slug}

    async with _key_lock(key):
        if _fresh(mp3):
            _touch(mp3)
            engine = ""
            try:
                engine = json.loads(meta.read_text(encoding="utf-8")).get("engine", "")
            except (OSError, ValueError):
                pass
            return mp3, "hit", engine, {"chars": len(text), "key": key, "voice": slug}

        engine = pick_engine()
        audio = None
        used = engine
        if engine == "azure":
            try:
                audio = await _synth_azure(text, voice_id, rate)
            except TtsError as exc:
                # لو المفتاح رفض أو حصته خلصت، بنكمّل بالمسار المجاني بدل ما الطلب يفشل.
                if exc.status in (429, 502, 503) and _load_counters()["edge_chars"] < EDGE_DAILY_CHARS:
                    audio = await _synth_edge(text, voice_id, rate)
                    used = "edge"
                else:
                    raise
        else:
            audio = await _synth_edge(text, voice_id, rate)
            used = "edge"

        mp3.parent.mkdir(parents=True, exist_ok=True)
        tmp = mp3.with_suffix(".part")
        tmp.write_bytes(audio)
        os.replace(tmp, mp3)
        meta.write_text(
            json.dumps(
                {"engine": used, "voice": voice_id, "rate": rate, "chars": len(text),
                 "fetched_at": int(time.time())},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        data = _load_counters()
        if used == "azure":
            data["azure_chars"] += len(text)
        else:
            data["edge_chars"] += len(text)
        _save_counters(data)
        _prune()
        return mp3, "miss", used, {"chars": len(text), "key": key, "voice": slug}
