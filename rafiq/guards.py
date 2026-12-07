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


# --- أسماء السور: الاسم المتشكل بييجي من quran.json، مش من تشكيل الموديل ---
_SURA_CUE = re.compile("سور[ةه]\\s*")
_DIAC_ONLY = re.compile("[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_UNIFY_NAMES = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
                              "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه"})


def _key_of(text):
    """(نص من غير تشكيل ومطبع، خريطة مواضع لكل حرف في النص الأصلي)"""
    out = []
    pos = []
    for i, ch in enumerate(text):
        if _DIAC_ONLY.match(ch):
            continue
        out.append(ch)
        pos.append(i)
    return "".join(out).translate(_UNIFY_NAMES), pos


def fix_surah_names(text, names):
    """بيستبدل اسم السورة اللي بعد «سورة» بالاسم المتشكل من quran.json.

    لو الاسم مش معروف بثقة، بنشيل تشكيله بدل ما نسيب تخمين الموديل،
    لأن الاسم الغلط في القرآن أفسد من الاسم من غير حركات.
    """
    if not text or not names:
        return text
    key, pos = _key_of(text)
    if not pos:
        return text
    table = []
    for name in names:
        k, _p = _key_of(name)
        if k:
            table.append((k, name))
    table.sort(key=lambda kv: -len(kv[0]))
    edits = []
    for m in _SURA_CUE.finditer(key):
        start = m.end()
        while start < len(key) and key[start] == " ":
            start += 1
        if start >= len(key):
            continue
        hit = None
        for k, name in table:
            if key.startswith(k, start):
                end = start + len(k)
                if end >= len(key) or not key[end].isalpha():
                    hit = (start, end, name)
                    break
        if hit is None:
            end = start
            while end < len(key) and key[end] != " ":
                end += 1
            if end < len(key) and key[start:end] == "ال":
                end += 1
                while end < len(key) and key[end] != " ":
                    end += 1
            a, b = pos[start], pos[end - 1] + 1
            edits.append((a, b, _DIAC_ONLY.sub("", text[a:b])))
        else:
            a, b = pos[hit[0]], pos[hit[1] - 1] + 1
            edits.append((a, b, hit[2]))
    if not edits:
        return text
    fixed = []
    for a, b, rep in edits:
        # من غير حركات الاسم القديمة اللي بعد آخر حرف
        while b < len(text) and _DIAC_ONLY.match(text[b]):
            b += 1
        fixed.append((a, b, rep))
    edits = fixed
    edits.sort(key=lambda e: e[0], reverse=True)
    out = text
    last = len(text) + 1
    for a, b, rep in edits:
        if b > last:
            continue
        out = out[:a] + rep + out[b:]
        last = a
    return out
