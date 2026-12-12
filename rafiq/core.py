"""Rafiq core: تطبيع النص، فهرس السور والألقاب، مخزن التفسير، والتوجيه.

كل النصوص الدينية بتيجي من tafsir_muyassar.json المحفوظ (التفسير الميسر).
مفيش أي توليد نص هنا.
"""
import json
import re
from pathlib import Path

from . import translit

BASE = Path(__file__).resolve().parent.parent

MARKS = (
    set(range(0x0610, 0x061B))
    | set(range(0x064B, 0x0660))
    | {0x0670, 0x0640}
    | set(range(0x06D6, 0x06EE))
    | set(range(0x08D3, 0x0900))
    | set(range(0x200B, 0x2010))
    | set(range(0x202A, 0x202F))
    | {0xFEFF}
)

UNIFY = {
    0x0623: 0x0627, 0x0625: 0x0627, 0x0622: 0x0627, 0x0671: 0x0627, 0x0672: 0x0627,
    0x0649: 0x064A, 0x0626: 0x064A, 0x066E: 0x064A,
    0x0629: 0x0647, 0x0624: 0x0648, 0x0621: None,
}

PUNCT = set('،؛؟!.:"\'()[]{}/\\-,;?«»')


def normalize(text):
    """تطبيع عربي: نشيل التشكيل والعلامات، نوحّد الحروف، نحوّل الأرقام، ونلمّ المسافات."""
    out = []
    for ch in text or "":
        c = ord(ch)
        if c in MARKS:
            continue
        if 0x0660 <= c <= 0x0669:
            c = 0x30 + (c - 0x0660)
        elif 0x06F0 <= c <= 0x06F9:
            c = 0x30 + (c - 0x06F0)
        if c in UNIFY:
            c = UNIFY[c]
            if c is None:
                continue
        ch = chr(c)
        if ch in PUNCT or ch.isspace():
            out.append(" ")
        elif 0x0620 <= c <= 0x064A or 0x30 <= c <= 0x39:
            out.append(ch)
        else:
            out.append(" ")
    return re.sub(" +", " ", "".join(out)).strip()


def _stem(word):
    """تطبيع الكلمة وشيل "ال" من أولها: الميراث -> ميراث."""
    w = normalize(word)
    if w.startswith("ال") and len(w) > 3:
        w = w[2:]
    return w


CUE = [
    "تفسير", "فسر", "تفسار", "اشرح", "اشرحلي", "شرح", "معنى", "معنا", "معناها",
    "اقرا", "اقرالي", "تلاوة", "اتل", "عايز اعرف", "عاوز اعرف", "عايز افهم",
    "عاوز افهم", "اعرف", "كلام", "حديث", "حدثني", "احكي", "حكاية", "قصة", "سيرة",
    "ايات", "اية", "جزء", "معلومات", "نبذة", "كام اية", "كم اية", "اولها", "اخرها",
    "اول", "اخر", "بداية", "نهاية", "مكتوب", "مضمون",
]

WORDQ = ["كلمة", "كلمتين", "كلمات", "معنى كلمة", "معناها", "المعنى"]

# كلمات تدل على سؤال حكم. بتتقارن بعد التطبيع وشيل "ال" (شوف _stem)، فالمهم
# تكون مكتوبة زي ما بتتكتب في السؤال مش بالتشكيل.
FATWA = [
    # صيغ السؤال عن الحكم
    "يجوز", "تجوز", "حكم", "حلال", "حرام", "فتوى", "فتوي", "افتني", "مفتي",
    "بدعة", "تكفير", "مكروه", "كفارة", "ميراث", "طلاق",
    # وجوب وصحة
    "يجب", "تجب", "واجب", "واجبه", "وجوب", "يصح", "تصح", "صحيح", "باطل", "يبطل",
    "جائز", "مباح", "ناقض", "ينقض", "شروط", "اثم", "نفقه", "عده", "ركعه", "ركعات",
    # صيغ كانت بتفلت: «هل الغيبة جائزة»، «هل يحرم التصوير».
    "يحرم", "تحرم", "جائزة", "مباحة", "مكروهة", "يجوزلي",
    # مواضيع الأحكام نفسها
    "ربا", "خمر", "خنزير", "ميسر", "غرر", "عقد", "اجاره", "وقف", "وصيه",
    "نكاح", "زواج",
]

# كلمات مش حكم لوحدها: «ينفع» و«لازم» و«بيع» كلام عادي في أسئلة الأخلاق
# والقصص. دي بتترفض بس لما السؤال يكون عن عبادة أو معاملة بعينها.
FATWA_SOFT = ["ينفع", "تنفع", "لازم", "يلزم", "بيع"]

# أفعال العبادة والمعاملات: وجود واحد منها مع كلمة طرية = سؤال حكم.
PRACTICE = [
    "صلي", "يصلي", "اصلي", "نصلي", "صلاه", "صوم", "يصوم", "اصوم", "صيام",
    "فطر", "افطر", "افطار", "زكاه", "زكاة", "حج", "عمره", "وضوء", "توضا",
    "غسل", "تيمم", "سجود", "ركوع", "ركعه", "ركعات", "قراءه", "قرآن", "مسح",
    "قصر", "اضحي", "ذبح", "عقيقه", "صدقه", "تلاوه", "صفحه", "مصحف",
    "اسمع", "يسمع", "اكتب", "يلبس",
]

# بادئات أفعال العبادة: «ينفع أقراها» و«ينفع أصليها» لازم يتقروا كعبادة،
# والجذر هنا مش بيفصل اللاحقة (اقراها بتفضل اقراها).
PRACTICE_PREFIXES = (
    "اقرا", "يقرا", "تقرا", "نقرا", "قرا", "اصلي", "يصلي", "نصلي", "صلي",
    "اصوم", "يصوم", "صوم", "افطر", "يفطر", "فطر", "زكا", "عمر", "وضو",
    "توضا", "تيمم", "سجد", "ركع", "تلو", "اضح", "ذبح", "عقيق", "صدق",
    "غسل", "مسح",
)

# النص الثابت للرفض. التطبيق بياخده من /copy عشان مفيش نسختين مختلفتين.
FATWA_REPLY = (
    "أَنَا مِشْ بِفْتِي وَمِشْ بِرُدّ عَلَى أَسْئِلَةِ الْأَحْكَامِ الشَّرْعِيَّةِ. اِسْأَلِ الْجِهَاتِ الْمُخْتَصَّةِ: "
    "دَارُ الْإِفْتَاءِ الْمِصْرِيَّةِ (١٠٧ مِنْ دَاخِلِ مِصْرَ، أَوْ dar-alifta.org) أَوِ الْأَزْهَرُ الشَّرِيفُ."
)

# أسئلة الأحكام بالإنجليزي: التطبيع بيرمي الحروف اللاتينية كلها، فالسؤال
# الإنجليزي كان بيوصل لفاضي ويتحول لـ«مش واضح تقصد إيه» بدل الرفض. بنقارن
# النص الخام هنا، مش المطبَّع.
EN_RULING = (
    "haram", "halal", "haraam", "halaal", "ruling", "permissible", "permission",
    "fatwa", "forbidden", "allowed", "is it ok", "is it okay", "can i ", "may i ",
    "sinful", "islamically",
)

NOT_IN_FILE = "الآية دي مش موجودة في المصحف اللي عندي: سورة %s فيها %s آية."

SOURCE_LABEL = "التفسير الميسر"
SOURCE_ID = "muyassar-arabic-v1"

CLARIFY_DEFAULT = "مش واضح لي أي سورة أو آية تقصد. جرّب واحدة من دول:"
NOTFOUND_TEXT = "مفيش تفسير محفوظ للموضع ده."

MAX_AYAT = 15
# سورة كاملة من غير رقم بترجع MAX_AYAT آية، والعنوان بيقول "١–١٥ من ٢٨٦"
# ومعاها next_query، فمفيش قص ساكت.
WHOLE_SURAH_DEFAULT = MAX_AYAT

ALIASES = [
    ("قل هو الله أحد", (112,)),
    ("المعوذتين", (113, 114)),
    ("المعوذتان", (113, 114)),
    ("أم الكتاب", (1,)),
    ("فاتحة الكتاب", (1,)),
    ("السبع المثاني", (1,)),
    ("تبارك", (67,)),
    ("عم", (78,)),
    ("تبت", (111,)),
    ("اللهب", (111,)),
    ("بني إسرائيل", (17,)),
    ("بنو إسرائيل", (17,)),
    ("الكافرين", (109,)),
    ("المؤمنين", (23,)),
    ("يس", (36,)),
    ("ياسين", (36,)),
    ("طه", (20,)),
    ("ص", (38,)),
    ("ق", (50,)),
    ("ن", (68,)),
    ("عسق", (42,)),
    ("كهيعص", (19,)),
    ("المص", (7,)),
    ("طس", (27,)),
    ("لم يكن", (98,)),
    ("براءة", (9,)),
    ("الدهر", (76,)),
    ("الانشراح", (94,)),
    ("التوحيد", (112,)),
]

AYAH_ALIASES = [("آية الكرسي", 2, 255)]


class SurahIndex:
    def __init__(self, path=None):
        data = json.loads((path or BASE / "surahs.json").read_text(encoding="utf-8"))
        self.names = [d["name"] for d in data]
        self.counts = [d["ayahs"] for d in data]
        if len(self.names) != 114 or len(self.counts) != 114:
            raise ValueError("surahs.json لازم يكون ١١٤ سورة")
        entries = []
        for i, name in enumerate(self.names):
            entries.append((normalize(name), (i + 1,)))
        for name, surahs in ALIASES:
            entries.append((normalize(name), surahs))
        self._entries = sorted(entries, key=lambda e: -len(e[0]))
        self._ayah = [(normalize(n), s, a) for n, s, a in AYAH_ALIASES]
        self._cue = [normalize(w) for w in CUE]
        self._wordq = [normalize(w) for w in WORDQ]

    def alias_span(self, text, surah):
        """أرقام الكلمات اللي هي اسم السورة في النص المطبع.

        ده اللي بيسمح بـ"تفسير سورة الطلاق" من غير ما نعتبر "الطلاق" سؤال حكم،
        وبيمنع إن كلمة حكم في أول السؤال تتشال بالغلط.
        """
        pad = " " + text + " "
        best = None
        for alias, surahs in self._entries:
            if surah in surahs and (" " + alias + " ") in pad:
                if best is None or len(alias) > len(best):
                    best = alias
        if not best:
            return set()
        pos = pad.find(" " + best + " ")
        start = len(pad[:pos].split())
        return set(range(start, start + len(best.split(" "))))

    def name(self, surah):
        return self.names[surah - 1]

    def count(self, surah):
        return self.counts[surah - 1]

    def find(self, query):
        """يرجّع (surah, [سور إضافية], ayah أو None) أو None."""
        hit = self._find_arabic(normalize(query))
        if hit:
            return hit
        # الاسم بالإنجليزي: التطبيع بيرمي الحروف اللاتينية كلها، فسؤال زي
        # «tafsir surat al-ikhlas» كان بيوصل للسيرفر مطبَّع فاضي والسورة
        # ما بتتعرفش. الجدول اللاتيني بيملا الفجوة من غير شبكة ولا موديل.
        return translit.find(query)

    def _find_arabic(self, t):
        """البحث في الأسماء العربية المطبَّعة (السلوك القديم بالحرف)."""
        if not t:
            return None
        pad = " " + t + " "
        for alias, surah, ayah in self._ayah:
            if pad.find(" " + alias + " ") >= 0:
                return surah, [], ayah
        surah_word = pad.find(" سوره ") >= 0 or t.startswith("سوره ")
        cue = surah_word or any((" " + w + " ") in pad for w in self._cue if w)
        if not surah_word and any((" " + w + " ") in pad for w in self._wordq if w):
            cue = False
        if not cue:
            has_digit = any(ch.isdigit() for ch in t)
            for alias, surahs in self._entries:
                if t == alias or (has_digit and t.startswith(alias + ' ')):
                    return surahs[0], list(surahs[1:]), None
            return None
        used = " "
        for alias, surahs in self._entries:
            if not alias or (" " + alias + " ") not in pad:
                continue
            if (" " + alias + " ") in used:
                continue
            used += alias + " "
            return surahs[0], list(surahs[1:]), None
        return None


# التفسير الميسر كامل = تفسير كل آية من آيات المصحف (٦٢٣٦). ملف ناقص
# معناه إن فيه آيات هتترد عليها بـ«مفيش تفسير» من غير ما حد ياخد باله.
EXPECTED_TAFSIR_RECORDS = 6236


class TafsirStore:
    def __init__(self, path=None):
        rows = json.loads((path or BASE / "tafsir_muyassar.json").read_text(encoding="utf-8"))
        self._map = {}
        for row in rows:
            text = (row.get("text") or "").strip()
            if text:
                self._map[(int(row["surah"]), int(row["ayah"]))] = text
        if not self._map:
            raise ValueError("tafsir_muyassar.json فاضي")
        if len(self._map) != EXPECTED_TAFSIR_RECORDS:
            raise ValueError(
                "tafsir_muyassar.json: %d records, expected %d"
                % (len(self._map), EXPECTED_TAFSIR_RECORDS))

    def __len__(self):
        return len(self._map)

    def get(self, surah, ayah):
        return self._map.get((surah, ayah))


def _ar(n):
    return "".join(chr(0x0660 + int(d)) for d in str(n))


_NUM_REF = re.compile(r"(\d{1,3})\s*[:：]\s*(\d{1,3})")


def _num_ref(query):
    """«2:255» أو «٢:٢٥٥» → (سورة، آية). مش بنلمس أي حاجة تانية."""
    m = _NUM_REF.search(query or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def _numbers(tokens):
    return [int(t) for t in tokens if t.isdigit() and len(t) <= 3]


class Router:
    def __init__(self, index, store):
        self.index = index
        self.store = store
        self._fatwa = {_stem(w) for w in FATWA}
        self._fatwa_soft = {_stem(w) for w in FATWA_SOFT}
        self._practice = {_stem(w) for w in PRACTICE}

    def refusal(self, query):
        """بوابة الحكم الأولى. بترجّع الرد الثابت أو None."""
        lowered = (query or "").lower()
        if any(w in lowered for w in EN_RULING):
            return {"kind": "refusal", "code": "FATWA", "text": FATWA_REPLY}
        t = normalize(query)
        if not t:
            return None
        tokens = t.split(" ")
        hit = self.index.find(query)
        inside = self.index.alias_span(t, hit[0]) if hit else set()
        outside = [w for i, w in enumerate(tokens) if i not in inside]
        if any(_stem(w) in self._fatwa for w in outside):
            return {"kind": "refusal", "code": "FATWA", "text": FATWA_REPLY}
        # الكلمات الطرية (ينفع/لازم/بيع) بترفض بس لما السؤال عن عبادة أو معاملة
        # بعينها. «ينفع أتكلم في حاجة معرفهاش» و«لازم أقول الحق» أسئلة أخلاق،
        # و«سيدنا شعيب كان بينصح قومه في البيع» سؤال قصة، مش طلب حكم.
        if any(_stem(w) in self._fatwa_soft for w in outside):
            if any(_stem(w) in self._practice for w in tokens) or any(
                    w.startswith(p) for w in tokens for p in PRACTICE_PREFIXES):
                return {"kind": "refusal", "code": "FATWA", "text": FATWA_REPLY}
        return None

    def route(self, query):
        # الرفض الأول دايمًا، حتى لو النص العربي المطبَّع فاضي (سؤال إنجليزي).
        refusal = self.refusal(query)
        if refusal:
            return refusal
        t = normalize(query)
        hit = self.index.find(query)
        if not t and not hit:
            return self._clarify_default()
        tokens = t.split(" ")
        if not hit:
            ref = _num_ref(query)
            if ref and 1 <= ref[0] <= len(self.index.counts):
                return self._single(ref[0], ref[1])
        inside = self.index.alias_span(t, hit[0]) if hit else set()
        outside = [w for i, w in enumerate(tokens) if i not in inside]
        if not hit:
            return self._clarify_default()
        surah, also, ayah = hit
        if also:
            return self._multi([surah] + also)
        if ayah:
            return self._single(surah, ayah)
        nums = _numbers(outside)
        if nums:
            return self._range(surah, nums[0], nums[1] if len(nums) > 1 else None)
        return self._range(surah, None, None)

    def _single(self, surah, ayah):
        if not 1 <= ayah <= self.index.count(surah):
            return self._bad_ayah(surah, ayah)
        text = self.store.get(surah, ayah)
        if not text:
            return self._notfound()
        return {
            "kind": "tafsir",
            "generated": False,
            "source": SOURCE_LABEL,
            "source_id": SOURCE_ID,
            "title": "تفسير سورة %s، الآية %s" % (self.index.name(surah), _ar(ayah)),
            "surah": surah,
            "ayah": ayah,
            "ayahs": [{"surah": surah, "ayah": ayah, "text": text}],
            "truncated": False,
            "first_ayah": ayah,
            "last_ayah": ayah,
            "total_ayahs": self.index.count(surah),
        }

    def _range(self, surah, start, end):
        n = self.index.count(surah)
        cap = MAX_AYAT
        if start is None:
            start = 1
            end = n
            # سورة قصيرة بتطلع كاملة؛ الطويلة بترجع أول MAX_AYAT آية.
            cap = MAX_AYAT if n <= MAX_AYAT else WHOLE_SURAH_DEFAULT
        if not 1 <= start <= n:
            return self._bad_ayah(surah, start)
        end = start if end is None else max(start, min(end, n))
        wanted_end = end
        # مش بنقص الرد في السر: لو الطلب أكبر من الحد بنرجّع أول جزء
        # وبقولها صريحة في truncated و title، ومعاها next_query للتكملة.
        truncated = wanted_end - start + 1 > cap
        if truncated:
            end = start + cap - 1
        rows = []
        for a in range(start, end + 1):
            text = self.store.get(surah, a)
            if text:
                rows.append({"surah": surah, "ayah": a, "text": text})
        if not rows:
            return self._notfound()
        name = self.index.name(surah)
        if start == end:
            title = "تفسير سورة %s، الآية %s" % (name, _ar(start))
        elif start == 1 and end == n:
            title = "تفسير سورة %s" % name
        elif truncated:
            title = "تفسير سورة %s، الآيات %s–%s من %s" % (name, _ar(start), _ar(end), _ar(n))
        else:
            title = "تفسير سورة %s، الآيات %s–%s" % (name, _ar(start), _ar(end))
        result = {
            "kind": "tafsir",
            "generated": False,
            "source": SOURCE_LABEL,
            "source_id": SOURCE_ID,
            "title": title,
            "surah": surah,
            "ayah": start,
            "ayahs": rows,
            "truncated": truncated,
            "first_ayah": start,
            "last_ayah": end,
            "total_ayahs": n,
        }
        if truncated:
            result["next_query"] = "تفسير سورة %s %d" % (name, end + 1)
        return result

    def _multi(self, surahs):
        rows = []
        for s in surahs:
            for a in range(1, self.index.count(s) + 1):
                text = self.store.get(s, a)
                if text:
                    rows.append({"surah": s, "ayah": a, "text": text})
        if not rows:
            return self._notfound()
        return {
            "kind": "tafsir",
            "generated": False,
            "source": SOURCE_LABEL,
            "source_id": SOURCE_ID,
            "title": "تفسير " + " و".join("سورة %s" % self.index.name(s) for s in surahs),
            "surah": surahs[0],
            "ayah": 1,
            "ayahs": rows,
            "truncated": False,
            "total_ayahs": sum(self.index.count(s) for s in surahs),
        }

    def _notfound(self):
        return {"kind": "notfound", "code": "NO_TAFSIR", "text": NOTFOUND_TEXT}

    def _bad_ayah(self, surah, ayah):
        # رقم مش موجود: بنقولها صريحة بدل ما نسأل المستخدم «أي آية تقصد؟».
        n = self.index.count(surah)
        name = self.index.name(surah)
        return {
            "kind": "notfound",
            "code": "AYAH_NOT_FOUND",
            "text": NOT_IN_FILE % (name, _ar(n)),
            "surah": surah,
            "ayah": ayah,
            "total_ayahs": n,
        }

    def _clarify_default(self):
        return {
            "kind": "clarify",
            "code": "NO_ANCHOR",
            "question": CLARIFY_DEFAULT,
            "candidates": [
                {"label": "سورة الفاتحة", "query": "تفسير سورة الفاتحة"},
                {"label": "آية الكرسي", "query": "تفسير آية الكرسي"},
                {"label": "سورة الإخلاص", "query": "تفسير سورة الإخلاص"},
            ],
        }
