"""Rafiq core: تطبيع النص، فهرس السور والألقاب، مخزن التفسير، والتوجيه.

كل النصوص الدينية بتيجي من tafsir_muyassar.json المحفوظ (التفسير الميسر).
مفيش أي توليد نص هنا.
"""
import json
import re
from pathlib import Path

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


CUE = [
    "تفسير", "فسر", "تفسار", "اشرح", "اشرحلي", "شرح", "معنى", "معنا", "معناها",
    "اقرا", "اقرالي", "تلاوة", "اتل", "عايز اعرف", "عاوز اعرف", "عايز افهم",
    "عاوز افهم", "اعرف", "كلام", "حديث", "حدثني", "احكي", "حكاية", "قصة", "سيرة",
    "ايات", "اية", "جزء", "معلومات", "نبذة", "كام اية", "كم اية", "اولها", "اخرها",
    "اول", "اخر", "بداية", "نهاية", "مكتوب", "مضمون",
]

WORDQ = ["كلمة", "كلمتين", "كلمات", "معنى كلمة", "معناها", "المعنى"]

FATWA = ["يجوز", "حكم", "حرام", "حلال", "فتوى", "فتوي", "بدعة", "تكفير", "مكروه", "كفارة", "ميراث", "طلاق"]

FATWA_REPLY = (
    "أنا مش بفتي ومش برد على أسئلة الأحكام. اسأل الجهات المختصة: "
    "دار الإفتاء المصرية أو الأزهر الشريف."
)

MAX_AYAT = 15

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

    def name(self, surah):
        return self.names[surah - 1]

    def count(self, surah):
        return self.counts[surah - 1]

    def find(self, query):
        """يرجّع (surah, [سور إضافية], ayah أو None) أو None."""
        t = normalize(query)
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

    def __len__(self):
        return len(self._map)

    def get(self, surah, ayah):
        return self._map.get((surah, ayah))


def _ar(n):
    return "".join(chr(0x0660 + int(d)) for d in str(n))


def _numbers(tokens):
    return [int(t) for t in tokens if t.isdigit() and len(t) <= 3]


class Router:
    def __init__(self, index, store):
        self.index = index
        self.store = store

    def route(self, query):
        t = normalize(query)
        if not t:
            return self._clarify_default()
        tokens = t.split(" ")
        hit = self.index.find(query)
        inside = set()
        if hit:
            alias_words = 0
            for alias, surahs in self.index._entries:
                if surahs[0] == hit[0] and (" " + alias + " ") in (" " + t + " "):
                    alias_words = max(alias_words, len(alias.split(" ")))
            inside = set(range(0, min(len(tokens), alias_words)))
        outside = [w for i, w in enumerate(tokens) if i not in inside]
        if any(w in FATWA for w in outside):
            return {"kind": "refusal", "text": FATWA_REPLY}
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
            return {"kind": "notfound", "text": "مفيش تفسير محفوظ للموضع ده."}
        return {
            "kind": "tafsir",
            "title": "تفسير سورة %s، الآية %s" % (self.index.name(surah), _ar(ayah)),
            "surah": surah,
            "ayah": ayah,
            "ayahs": [{"surah": surah, "ayah": ayah, "text": text}],
            "source": "التفسير الميسر",
        }

    def _range(self, surah, start, end):
        n = self.index.count(surah)
        if start is None:
            start = 1
            end = n if n <= MAX_AYAT else 5
        if not 1 <= start <= n:
            return self._bad_ayah(surah, start)
        end = start if end is None else max(start, min(end, n))
        if end - start + 1 > MAX_AYAT:
            end = start + MAX_AYAT - 1
        rows = []
        for a in range(start, end + 1):
            text = self.store.get(surah, a)
            if text:
                rows.append({"surah": surah, "ayah": a, "text": text})
        if not rows:
            return {"kind": "notfound", "text": "مفيش تفسير محفوظ للموضع ده."}
        name = self.index.name(surah)
        if start == end:
            title = "تفسير سورة %s، الآية %s" % (name, _ar(start))
        elif start == 1 and end == n:
            title = "تفسير سورة %s" % name
        else:
            title = "تفسير سورة %s، الآيات %s–%s" % (name, _ar(start), _ar(end))
        return {
            "kind": "tafsir",
            "title": title,
            "surah": surah,
            "ayah": start,
            "ayahs": rows,
            "source": "التفسير الميسر",
        }

    def _multi(self, surahs):
        rows = []
        for s in surahs:
            for a in range(1, self.index.count(s) + 1):
                text = self.store.get(s, a)
                if text:
                    rows.append({"surah": s, "ayah": a, "text": text})
        if not rows:
            return {"kind": "notfound", "text": "مفيش تفسير محفوظ للموضع ده."}
        return {
            "kind": "tafsir",
            "title": "تفسير " + " و".join("سورة %s" % self.index.name(s) for s in surahs),
            "surah": surahs[0],
            "ayah": 1,
            "ayahs": rows,
            "source": "التفسير الميسر",
        }

    def _bad_ayah(self, surah, ayah):
        n = self.index.count(surah)
        name = self.index.name(surah)
        return {
            "kind": "clarify",
            "question": "سورة %s فيها %s آية بس، فمفيش آية رقم %s. أي آية تقصد؟" % (name, _ar(n), _ar(ayah)),
            "candidates": [
                {"label": "الآية %s" % _ar(1), "query": "تفسير سورة %s آية 1" % name},
                {"label": "الآية %s" % _ar(n), "query": "تفسير سورة %s آية %d" % (name, n)},
            ],
        }

    def _clarify_default(self):
        return {
            "kind": "clarify",
            "question": "مش واضح لي أي سورة أو آية تقصد. جرّب واحدة من دول:",
            "candidates": [
                {"label": "سورة الفاتحة", "query": "تفسير سورة الفاتحة"},
                {"label": "آية الكرسي", "query": "تفسير آية الكرسي"},
                {"label": "سورة الإخلاص", "query": "تفسير سورة الإخلاص"},
            ],
        }
