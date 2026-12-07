"""تحويل الكلام العربي لنص عبر Groq Whisper — مع فحص الحجم والمدة والصيغة."""
import os
import shutil
import subprocess
import tempfile

import httpx

MAX_BYTES = 10 * 1024 * 1024
MAX_SECONDS = 60
ALLOWED_EXT = {".m4a", ".ogg", ".opus", ".wav", ".3gp", ".mp3", ".mp4", ".aac"}
GROQ_BASE = os.getenv("GROQ_BASE_URL", "https://api.groq.com").rstrip("/")
GROQ_URL = GROQ_BASE + "/openai/v1/audio/transcriptions"
MODEL = "whisper-large-v3"


class SttError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def probe_seconds(path):
    """مدة الملف بالثواني عبر ffprobe، أو None لو تعذّر."""
    if not shutil.which("ffprobe"):
        return None
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, timeout=20, check=True,
        ).stdout.strip()
        return float(out) if out else None
    except Exception:
        return None


def check_upload(filename, data):
    if not data:
        raise SttError(400, "ملف الصوت فاضي.")
    if len(data) > MAX_BYTES:
        raise SttError(413, "حجم الملف أكبر من ١٠ ميجا.")
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in ALLOWED_EXT:
        raise SttError(415, "صيغة الصوت مش مدعومة.")


async def transcribe(filename, data, api_key, dev_stub=False):
    check_upload(filename, data)
    ext = os.path.splitext(filename or "")[1].lower() or ".m4a"
    tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
    try:
        tmp.write(data)
        tmp.close()
        seconds = probe_seconds(tmp.name)
        if seconds is not None and seconds > MAX_SECONDS + 0.5:
            raise SttError(400, "التسجيل أطول من ٦٠ ثانية.")
        if not api_key:
            if dev_stub:
                return {"text": "تفسير سورة الإخلاص", "stub": True, "seconds": seconds}
            raise SttError(503, "خدمة تحويل الصوت مش متظبطة على السيرفر.")
        with open(tmp.name, "rb") as fh:
            files = {"file": (filename or "audio" + ext, fh, "application/octet-stream")}
            payload = {"model": MODEL, "language": "ar", "response_format": "json", "temperature": "0"}
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(
                    GROQ_URL,
                    headers={"Authorization": "Bearer " + api_key},
                    data=payload,
                    files=files,
                )
        if resp.status_code >= 400:
            raise SttError(502, "خدمة تحويل الصوت رجّعت خطأ.")
        body = resp.json()
        text = (body.get("text") or "").strip()
        if not text:
            raise SttError(422, "مقدرتش أسمع كلام في التسجيل.")
        return {"text": text, "seconds": seconds}
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
