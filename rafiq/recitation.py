"""تلاوة الآيات بصوت قارئ حقيقي عبر واجهة مؤسسة القرآن (Quran Foundation).

- مفيش أي توليد صوت هنا: الملفات بتيجي من مصادر المؤسسة الرسمية.
- شروط الاستخدام بتسمح بتخزين الملفات على السيرفر أسبوع كحد أقصى، فالمخزن
  هنا ٦ أيام وبعدها الملف بيتمسح ويتجاب من جديد.
- التطبيق لازم ينسب مؤسسة القرآن والقارئ في مكان واضح للمستخدم.
"""
import asyncio
import json
import os
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

API_BASE = os.getenv("QURAN_API_BASE", "https://api.quran.com/api/v4").rstrip("/")
AUDIO_BASE = os.getenv("QURAN_AUDIO_BASE", "https://verses.quran.com").rstrip("/")
# مرآة بديلة لو الأصل رد بخطأ.
ALT_AUDIO_BASE = os.getenv("QURAN_AUDIO_ALT_BASE", "https://audio.qurancdn.com").rstrip("/")
UA = "rafiq-server/1.0 (+https://github.com/nooralmuslimin/rafiq-server)"
CACHE_DIR = Path(os.getenv("RAFIQ_CACHE_DIR", "/tmp/rafiq-cache")) / "recitation"
# شروط المؤسسة: أسبوع كحد أقصى للملفات المحفوظة على السيرفر.
TTL_SECONDS = 6 * 24 * 3600
MAX_CACHE_BYTES = 400 * 1024 * 1024
HTTP_TIMEOUT = 25.0

# المضيفين المسموح نجيب منهم صوت. الرابط بييجي من واجهة المؤسسة، لكن لو
# الواجهة اتهاجمت أو اتغيّرت مش عايزين السيرفر يجيب من أي عنوان في الدنيا.
ALLOWED_HOSTS = {
    "verses.quran.com",
    "audio.qurancdn.com",
    "mirrors.quranicaudio.com",
    "download.quranicaudio.com",
    "quranicaudio.com",
}
ALLOWED_HOSTS |= {
    h.strip().lower()
    for h in os.getenv("QURAN_AUDIO_HOSTS", "").split(",")
    if h.strip()
}
MAX_REDIRECTS = 3

ATTRIBUTION = (
    "Recitations from Quran Foundation (quran.foundation). "
    "Credit Quran Foundation and the reciter in the app."
)

RECITERS = {
    "alafasy": {"id": 7, "ar": "مشاري راشد العفاسي", "en": "Mishari Rashid al-Afasy"},
    "abdulbaset": {"id": 2, "ar": "عبد الباسط عبد الصمد", "en": "AbdulBaset AbdulSamad (Murattal)"},
    "husary": {"id": 6, "ar": "محمود خليل الحصري", "en": "Mahmoud Khalil Al-Husary"},
    "sudais": {"id": 3, "ar": "عبدالرحمن السديس", "en": "Abdur-Rahman as-Sudais"},
    "shatri": {"id": 4, "ar": "أبو بكر الشاطري", "en": "Abu Bakr ash-Shaatree"},
    "rifai": {"id": 5, "ar": "هاني الرفاعي", "en": "Hani ar-Rifai"},
    "minshawi": {"id": 9, "ar": "محمد صديق المنشاوي", "en": "Mohamed Siddiq al-Minshawi (Murattal)"},
    "shuraym": {"id": 10, "ar": "سعود الشريم", "en": "Saud ash-Shuraym"},
    "tablawi": {"id": 11, "ar": "محمد محمود الطبلاوي", "en": "Mohammad al-Tablaway"},
    "husary_muallim": {"id": 12, "ar": "محمود خليل الحصري (المعلّم)", "en": "Mahmoud Khalil Al-Husary (Muallim)"},
}
DEFAULT_RECITER = "alafasy"

_locks: dict = {}


class RecitationError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def reciter(slug):
    key = (slug or DEFAULT_RECITER).strip().lower()
    if key in RECITERS:
        return key, RECITERS[key]
    raise RecitationError(404, "القارئ ده مش متاح.")


def _paths(reciter_id, surah, ayah):
    base = CACHE_DIR / str(reciter_id) / f"{surah:03d}{ayah:03d}"
    return base.with_suffix(".mp3"), base.with_suffix(".json")


def _fresh(mp3, meta):
    try:
        age = time.time() - meta.stat().st_mtime
    except OSError:
        return False
    return mp3.exists() and age < TTL_SECONDS


def _prune():
    """يمسح أقدم الملفات لو المخزن كبر عن الحد."""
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


def cache_stats():
    try:
        files = list(CACHE_DIR.rglob("*.mp3"))
    except OSError:
        return {"files": 0, "bytes": 0}
    return {"files": len(files), "bytes": sum(f.stat().st_size for f in files if f.exists())}


def _absolute(rel):
    """بيركّب الرابط الكامل: بعض القراء بيرجّعوا رابط بروتوكول-نسبي (//host/...)."""
    rel = (rel or "").strip()
    if rel.startswith("//"):
        return "https:" + rel
    if rel.startswith("http://") or rel.startswith("https://"):
        return rel
    return f"{AUDIO_BASE}/{rel.lstrip('/')}"


async def _resolve_url(client, reciter_id, surah, ayah):
    """بيرجّع رابط الملف من واجهة المؤسسة الرسمية."""
    api = f"{API_BASE}/recitations/{reciter_id}/by_ayah/{surah}:{ayah}"
    try:
        resp = await client.get(api)
    except httpx.HTTPError:
        raise RecitationError(502, "مقدرتش أوصل لخدمة التلاوة دلوقتي.")
    if resp.status_code >= 400:
        raise RecitationError(502, "خدمة التلاوة رجّعت خطأ.")
    try:
        files = resp.json().get("audio_files") or []
        rel = files[0]["url"]
    except (ValueError, KeyError, IndexError):
        raise RecitationError(502, "مفيش ملف تلاوة للآية دي.")
    return rel, _absolute(rel)


def _host_ok(url):
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host in ALLOWED_HOSTS


async def _fetch_checked(client, url):
    """بينزّل من عنوان مسموح بس، ويتابع التحويلات بإيده مع فحص كل خطوة."""
    for _ in range(MAX_REDIRECTS + 1):
        if not _host_ok(url):
            raise RecitationError(502, "مصدر التلاوة مش مسموح.")
        try:
            resp = await client.get(url)
        except httpx.HTTPError:
            raise RecitationError(502, "ملف التلاوة مش متاح دلوقتي.")
        if resp.status_code in (301, 302, 303, 307, 308):
            location = resp.headers.get("location")
            if not location:
                raise RecitationError(502, "ملف التلاوة مش متاح دلوقتي.")
            url = urljoin(url, location)
            continue
        if resp.status_code < 400 and resp.content:
            return resp
        raise RecitationError(502, "ملف التلاوة مش متاح دلوقتي.")
    raise RecitationError(502, "ملف التلاوة مش متاح دلوقتي.")


async def _download(client, rel, url):
    """بينزّل الملف، ولو الأصل فشل بيجرّب المرآة البديلة لو الرابط نسبي."""
    targets = [url]
    if not rel.startswith(("http://", "https://", "//")):
        targets.append(f"{ALT_AUDIO_BASE}/{rel.lstrip('/')}")
    for target in targets:
        try:
            return await _fetch_checked(client, target)
        except RecitationError:
            continue
    raise RecitationError(502, "ملف التلاوة مش متاح دلوقتي.")


async def get_audio(surah, ayah, reciter_slug):
    """يرجّع (مسار الملف، حالة المخزن، رابط المصدر)."""
    slug, info = reciter(reciter_slug)
    rid = info["id"]
    mp3, meta = _paths(rid, surah, ayah)
    if _fresh(mp3, meta):
        try:
            source = json.loads(meta.read_text(encoding="utf-8")).get("source", "")
        except (OSError, ValueError):
            source = ""
        return mp3, "hit", source

    key = (rid, surah, ayah)
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        if _fresh(mp3, meta):
            try:
                source = json.loads(meta.read_text(encoding="utf-8")).get("source", "")
            except (OSError, ValueError):
                source = ""
            return mp3, "hit", source

        async with httpx.AsyncClient(
            timeout=HTTP_TIMEOUT, follow_redirects=False, headers={"User-Agent": UA}
        ) as client:
            rel, url = await _resolve_url(client, rid, surah, ayah)
            audio = await _download(client, rel, url)

        mp3.parent.mkdir(parents=True, exist_ok=True)
        tmp = mp3.with_suffix(".part")
        tmp.write_bytes(audio.content)
        os.replace(tmp, mp3)
        meta.write_text(
            json.dumps({"source": url, "relative": rel, "fetched_at": int(time.time()), "reciter": rid},
                       ensure_ascii=False),
            encoding="utf-8",
        )
        _prune()
        return mp3, "miss", url
