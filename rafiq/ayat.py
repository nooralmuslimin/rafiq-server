"""عرض نص الآيات من المصحف المحفوظ.

النص هنا بيتقرأ من quran.json حرف بحرف. مفيش أي توليد ومفيش أي نداء للموديل
على المسار ده: لو الطلب بيطلب نص آية، السيرفر هو اللي بيجيب النص من الملف
ويحط معاه سطر المرجع (سورة X، الآية Y).
"""
import re

from .core import _ar, normalize

# أفعال/إشارات طلب النص. الكلمة بتتقارن بعد التطبيع، فـ"اكتبهالي" و"اكتبهالى" واحدة.
TEXT_CUES = (
    "اكتب", "اكتبه", "اكتبها", "اكتبهالي", "اكتبهالى", "اكتبهولي", "هات", "هاتي",
    "هاتلي", "هاتلى", "اعرض", "اعرضي", "اقرا", "اقرالي", "عايز", "عاوز", "محتاج",
    "كامل", "كامله", "كاملة", "نص", "اظهر", "وريني", "قولي", "اكتبلى",
)

# "من غير تفسير" معناه طلب نص صريح، حتى لو فيه كلمة تفسير.
NO_TAFSIR = ("من غير تفسير", "بدون تفسير", "من غير شرح", "بدون شرح", "من غير معني")

TAFSIR_CUES = ("تفسير", "فسر", "فسري", "اشرح", "اشرحي", "شرح", "معني", "معانا", "تاويل")

# طلب حديث مش طلب نص قرآني، حتى لو فيه فعل زي «هات». يسيب المسار العادي.
HADITH_CUES = ("حديث", "احاديث", "حديثه", "سنه", "سيره")

AYAH_WORDS = ("ايه", "الايه", "ايات", "الايات", "ايهرقم")
AYAH_WORDS_SET = set(AYAH_WORDS) | {"ايتين", "ايتان"}

WORD_NUMBERS = {
    "واحد": 1, "واحده": 1, "اولي": 1, "اول": 1,
    "اثنين": 2, "اتنين": 2, "اثنتين": 2, "ثاني": 2, "ثانيه": 2, "ثاني": 2,
    "ثلاث": 3, "ثلاثه": 3, "تلاته": 3, "ثالث": 3, "ثالثه": 3,
    "اربع": 4, "اربعه": 4, "رابع": 4, "رابعه": 4,
    "خمس": 5, "خمسه": 5, "خامس": 5, "خامسه": 5,
    "ست": 6, "سته": 6, "سادس": 6, "سادسه": 6,
    "سبع": 7, "سبعه": 7, "سابع": 7, "سابعه": 7,
    "ثمان": 8, "ثمانيه": 8, "ثامن": 8, "ثامنه": 8,
    "تسع": 9, "تسعه": 9, "تاسع": 9, "تاسعه": 9,
    "عشر": 10, "عشره": 10, "عاشر": 10, "عاشره": 10,
    "ايتين": 2, "ايتان": 2, "ايتين": 2,
    "احدعشر": 11, "اثناعشر": 12, "عشرين": 20, "ثلاثين": 30,
}

FIRST_WORDS = ("اول", "اولي", "اولى")
LAST_WORDS = ("اخر", "اخيره", "اخرها")

QUOTE_PATTERNS = (
    re.compile(r"«([^»]{4,600})»"),
    re.compile(r"﴿([^﴾]{4,600})﴾"),
    re.compile(r"\"([^\"]{4,600})\""),
    re.compile(r"“([^”]{4,600})”"),
)

NOT_IN_FILE = "الآية دي مش موجودة في المصحف اللي عندي: سورة %s فيها %s آية."
BAD_RANGE = "مش قادر أحدد الآيات من سؤالك. اكتب مثلًا: سورة البقرة، الآية ٢٥٥."
NO_TEXT = "المصحف اللي عندي مش محمّل، فمش قادر أعرض النص دلوقتي."


# كلمات الصياغة اللي بتلف حوالين الآية المقتبسة. بتتشال من الأول بس، عشان
# «إن الله مع الصابرين» تفضل زي ما هي.
QUOTE_FRAMES = (
    "ما", "ماذا", "ايه", "إيه", "تفسير", "فسر", "فسري", "اشرح", "اشرحلي", "اشرحي",
    "معني", "معنى", "معناها", "معناه", "تاويل", "تأويل", "قوله", "قول", "تعالى",
    "تعالي", "تبارك", "عز", "جل", "يقول", "قال", "الايه", "ايه", "يعني", "توضيح",
    "وضح", "لي", "من", "في", "عن", "هو", "هي", "ده", "دي", "كلمة",
)


def quote_phrase(query):
    """الجزء اللي جوه السؤال اللي ممكن يكون نص آية، بعد شيل صياغة السؤال."""
    words = [w for w in normalize(query).split(" ") if w]
    while words and words[0] in QUOTE_FRAMES:
        words.pop(0)
    return " ".join(words)


def _tokens(norm):
    return [t for t in norm.split(" ") if t]


def _number_after(words, start):
    """رقم بعد موضع معيّن: رقم أو كلمة عدد. يرجّع (الرقم، الموضع) أو (None, None)."""
    for i in range(start, min(start + 3, len(words))):
        w = words[i]
        if w.isdigit() and len(w) <= 3:
            return int(w), i
        if w in WORD_NUMBERS:
            return WORD_NUMBERS[w], i
    return None, None


def _ayah_number(words):
    """رقم الآية لو السؤال بيقول «الآية ٢٥٥» أو «آية رقم ٢٥٥»."""
    for i, w in enumerate(words):
        if w in ("ايه", "الايه", "ايهرقم") or (w == "رقم" and i and words[i - 1] in ("ايه", "الايه")):
            num, _ = _number_after(words, i + 1)
            if num is not None:
                return num
    return None


def _range_count(words):
    """(عدد، من الأول/من الآخر) لو السؤال بيقول «أول خمس آيات» أو «آخر آيتين»."""
    for i, w in enumerate(words):
        if w in FIRST_WORDS or w in LAST_WORDS:
            num, pos = _number_after(words, i + 1)
            if num is None:
                continue
            # لازم يكون جنبها كلمة آية/آيات، وإلا يبقى مش طلب نص
            near = words[pos:pos + 3]
            if any(x in AYAH_WORDS_SET for x in near) or any(
                    x in AYAH_WORDS_SET for x in words[max(0, i - 2):i + 1]):
                return num, (w in FIRST_WORDS)
    return None, None


def _quotes(raw):
    found = []
    for pattern in QUOTE_PATTERNS:
        found.extend(m.group(1).strip() for m in pattern.finditer(raw or ""))
    return found


def _surah_name(index, surah):
    try:
        return index.names[surah - 1]
    except (IndexError, TypeError):
        return None


def render(quran, index, surah, first, last=None):
    """النص الحرفي للآيات من الملف، مع سطر المرجع قبل كل آية."""
    last = first if last is None else last
    name = _surah_name(index, surah)
    if name is None:
        return None
    blocks, grounded = [], []
    for ayah in range(first, last + 1):
        text = quran.get(surah, ayah)
        if text is None:
            return None
        blocks.append("سورة %s، الآية %s\n%s" % (name, _ar(ayah), text))
        grounded.append({"surah": surah, "ayah": ayah})
    return {
        "kind": "ayah_text",
        "code": "AYAH_TEXT",
        "generated": False,
        "source": "quran.json",
        "text": "\n\n".join(blocks),
        "grounded_on": grounded,
    }


def not_in_file(index, surah, ayah):
    name = _surah_name(index, surah) or "؟"
    try:
        count = index.counts[surah - 1]
    except (IndexError, TypeError):
        count = "؟"
    return {
        "kind": "ayah_not_found",
        "code": "AYAH_NOT_FOUND",
        "generated": False,
        "source": "quran.json",
        "text": NOT_IN_FILE % (name, _ar(count) if isinstance(count, int) else count),
        "grounded_on": [],
    }


def parse(query, quran, index):
    """يرجّع الرد الجاهز لو الطلب طلب نص آية/آيات، وإلا None."""
    if quran is None or not getattr(quran, "ready", False) or not callable(getattr(quran, "get", None)):
        return None
    raw = query or ""
    norm = normalize(raw)
    if not norm:
        return None
    words = _tokens(norm)
    no_tafsir = any(p in norm for p in NO_TAFSIR)
    if not no_tafsir and any(w in TAFSIR_CUES for w in words):
        return None
    if any(w in HADITH_CUES for w in words):
        return None
    hit = index.find(raw) if index is not None else None
    surah = hit[0] if hit else None
    alias_ayah = hit[2] if hit else None

    # «آية الكرسي» لوحدها طلب نص، حتى من غير فعل زي «اكتب».
    cue = no_tafsir or any(w in TEXT_CUES for w in words) or alias_ayah is not None
    if not cue:
        return None

    # اقتباس حرفي في السؤال: نجيب الآية اللي الاقتباس ده منها.
    for quote in _quotes(raw):
        pos = quran.locate(quote)
        if pos:
            return render(quran, index, pos[0], pos[1])

    if surah is None:
        # آية معروفة بالاسم (آية الكرسي) بيجي رقمها من فهرس السور نفسه.
        return None

    count, from_first = _range_count(words)
    if count:
        total = index.counts[surah - 1]
        if from_first:
            first, last = 1, min(count, total)
        else:
            first, last = max(1, total - count + 1), total
        return render(quran, index, surah, first, last)

    ayah = alias_ayah if alias_ayah is not None else _ayah_number(words)
    if ayah is None:
        # سورة كاملة: النص كله بالترتيب.
        total = index.counts[surah - 1]
        return render(quran, index, surah, 1, total)

    total = index.counts[surah - 1]
    if ayah < 1 or ayah > total:
        return not_in_file(index, surah, ayah)
    out = render(quran, index, surah, ayah)
    return out if out is not None else not_in_file(index, surah, ayah)


def tafsir_target(query, index):
    """(surah, ayah أو None) لو السؤال طلب تفسير آية/سورة، وإلا None.

    بيستخدمه الشات عشان يضمن إن رد التفسير فيه نص حقيقي: الآية من quran.json
    والتفسير من tafsir_muyassar.json، حتى لو الموديل كتب نص الآية فاتشال بالبوابة.
    """
    norm = normalize(query or "")
    if not norm or index is None:
        return None
    words = _tokens(norm)
    if any(w in HADITH_CUES for w in words):
        return None
    if not any(w in TAFSIR_CUES for w in words):
        return None
    hit = index.find(query)
    if not hit:
        return None
    ayah = hit[2] if hit[2] is not None else _ayah_number(words)
    return hit[0], ayah
