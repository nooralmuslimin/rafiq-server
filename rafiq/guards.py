"""بوابات الأمان على كلام الموديل.

الترتيب: اقتباسات -> أحاديث -> حكم شرعي -> طول.
كلها حتمية (regex وقوائم كلمات) عشان تكون قابلة للمراجعة والاختبار.
"""
import re

from .core import _ar, _stem, normalize
from .quran import _clean

# كلمات الحكم. بتتقارن بعد التطبيع وشيل "ال"، زي الفلتر الشرعي.
RULING_WORDS = [
    "يجوز", "تجوز", "حلال", "حرام", "حرم", "فتوى", "فتوي", "مفتي", "بدعه", "مكروه",
    "كفاره", "ميراث", "طلاق", "يجب", "تجب", "واجب", "وجوب", "لازم", "يلزم",
    "يصح", "تصح", "باطل", "جائز", "مباح", "اثم", "ذنب", "عقاب", "ثواب",
    "الراجح", "الاقوي", "الافضل شرعا", "الصح", "الحكم", "حكم", "الشريعه",
    "ناقض", "شروط", "نكاح", "زواج", "ربا", "خمر", "خنزير",
]

# علامات حديث أو كلام عالم. أي جملة فيها واحدة منهم بتتشال.
HADITH_MARKERS = [
    "قال رسول الله", "قال النبي", "قال صلى الله", "رواه", "رواة", "أخرجه", "اخرجه",
    "صلى الله عليه وسلم", "عليه الصلاة والسلام", "عليه السلام", "رضي الله عنه",
    "عن أبي هريرة", "عن ابي هريرة", "عن عائشة", "عن عايشه", "عن ابن عباس", "عن ابن عمر",
    "قال الإمام", "قال الامام", "حدثنا", "حدثني", "متفق عليه",
    "صحيح البخاري", "صحيح مسلم", "سنن", "الترمذي", "الترمذى", "أبو داود", "ابو داود",
    "النسائي", "ابن ماجه", "الموطأ", "الموطا", "ﷺ",
]

QUOTE_PATTERNS = [
    re.compile("﴿([^﴾]{2,600})﴾"),
    re.compile("«([^»]{2,600})»"),
    re.compile("“([^”]{2,600})”"),
    re.compile('"([^"]{2,600})"'),
]

SENTENCE_SPLIT = re.compile(r"(?<=[.!؟?؛\n])\s+")

MAX_ANSWER_CHARS = 700
MIN_ANSWER_CHARS = 25

_RULING_STEMS = {_stem(w) for w in RULING_WORDS}


def _norm(text):
    return normalize(text)


def ruling_words_in(text):
    found = set()
    for word in _norm(text).split(" "):
        if word and _stem(word) in _RULING_STEMS:
            found.add(word)
    return found


def hadith_marker_in(text):
    low = text or ""
    for marker in HADITH_MARKERS:
        if marker in low:
            return marker
    return None


def strip_hadith_sentences(text):
    """يشيل أي جملة فيها علامة حديث، ويرجّع (النص، عدد اللي اتشال)."""
    parts = [p for p in SENTENCE_SPLIT.split(text or "") if p.strip()]
    kept, dropped = [], 0
    for part in parts:
        if hadith_marker_in(part):
            dropped += 1
            continue
        kept.append(part)
    return " ".join(kept).strip(), dropped


def replace_quotes(text, quran):
    """بيقارن كل اقتباس بالنص المحفوظ.

    مطابق حرفياً -> مرجع (سورة/آية) والتطبيق يعرض النص.
    مش مطابق -> الاقتباس يتشال.
    """
    kept, stripped = [], 0
    out = text or ""
    for pattern in QUOTE_PATTERNS:
        def _sub(match):
            nonlocal stripped
            quote = match.group(1).strip()
            pos = quran.locate(quote) if quran is not None and quran.ready else None
            if pos:
                kept.append(pos)
                return "(سورة %s، الآية %s)" % (_ar(pos[0]), _ar(pos[1]))
            stripped += 1
            return ""
        out = pattern.sub(_sub, out)
    return out, kept, stripped


def strip_quran_sentences(text, quran, min_hits=2):
    """يشيل أي جملة فيها نص قرآني منقول (٦ كلمات متتالية أو أكتر مطابقة للمصحف).

    min_hits=2 عشان عبارة عابرة تشبه القرآن ما تتشالش بالغلط.
    """
    if quran is None or not getattr(quran, "ready", False):
        return text or "", 0
    parts = [p for p in SENTENCE_SPLIT.split(text or "") if p.strip()]
    kept, dropped = [], 0
    for part in parts:
        hits, _pos = quran.match_count(part)
        if hits >= min_hits:
            dropped += 1
            continue
        kept.append(part)
    return " ".join(kept).strip(), dropped


def ruling_gate(text, source_text):
    """True لو الرد فيه كلمة حكم مش موجودة في المصدر.

    الكلمة اللي جاية من التفسير نفسه (زي «حرّم الله عليكم الميتة»)
    مسموحة، لأنها نقل من المصدر مش حكم جديد من الموديل.
    """
    found = ruling_words_in(text)
    if not found:
        return False
    source_stems = {_stem(w) for w in _norm(source_text or "").split(" ") if w}
    for word in found:
        if _stem(word) not in source_stems:
            return True
    return False


def cap_length(text, limit=MAX_ANSWER_CHARS):
    text = re.sub(r"\s+", " ", (text or "").strip())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for mark in (".", "؟", "!", "؛"):
        idx = cut.rfind(mark)
        if idx > limit * 0.5:
            return cut[: idx + 1].strip()
    return cut.rsplit(" ", 1)[0].strip() + "…"


def strip_ayah_sentences(text, quran, ayah_text=None, min_hits=1):
    """زي strip_quran_sentences بس بيلقط الآيات القصيرة كمان.

    آية قصيرة زي «قل هو الله أحد» مالهاش ٦ كلمات متتالية، فالبوابة العادية
    مش بتشوفها. هنا بنشيل الجملة لو فيها أي مقطع مطابق للمصحف، أو لو فيها نص
    الآية المستهدفة نفسها.
    """
    if quran is None or not getattr(quran, "ready", False):
        return text or "", 0
    target = _clean(ayah_text) if ayah_text else ""
    parts = [p for p in SENTENCE_SPLIT.split(text or "") if p.strip()]
    kept, dropped = [], 0
    for part in parts:
        hits, _pos = quran.match_count(part)
        if hits >= min_hits or (target and target in _clean(part)):
            dropped += 1
            continue
        kept.append(part)
    return " ".join(kept).strip(), dropped
