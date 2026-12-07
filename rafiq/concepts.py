"""سجل المفاهيم القرآنية: تعريف من مصدر لو الموجود، وإلا مواضع الآيات وتفسيرها.

الملف بيتولد بـtools/build_concepts.py، وكل تعريف فيه بييجي بنصه من كتاب
مصدر مع موضعه، ومايتنشرش غير بعد مراجعة بشرية مسجّلة في
data/concept_review.json. لو مفيش تعريف مراجَع، الرد بيقول صريح إن المصادر
اللي عندنا مش بتعرّف الكلمة، وبيعرض الآيات والتفسير اللي بيشرحها في موضعها.
"""
import json
import logging
import os
import re

log = logging.getLogger("rafiq.concepts")

LEVEL_DEFINED = 1
LEVEL_THEMATIC = 2
LEVEL_NOTHING = 3

# كلمات السؤال اللي مش جزء من المفهوم.
ASK_WORDS = {"ايه", "اي", "ما", "ماذا", "شنو", "يعني", "معني", "معنى", "كلمه",
             "كلمة", "في", "القران", "القرآن", "الكريم", "تعريف", "المقصود",
             "ب", "عن", "لي", "اشرح", "اشرحي", "هو", "هي", "تعالي", "الله"}


def _diac(text):
    return re.sub(r"[\u064B-\u0652\u0670\u0653-\u0655\u06D6-\u06ED\u0640]", "", text or "")


def norm(text):
    s = _diac(text).replace("ٱ", "ا")
    s = re.sub(r"[إأآا]", "ا", s)
    return s.replace("ى", "ي").replace("ة", "ه")


def words(text):
    return [norm(w) for w in re.split(r"\s+", (text or "").strip()) if w]


# صيغ سؤال التعريف: «ايه معنى التقوى»، «ما المقصود بالتقوى»، «عرّف لي التقوى».
# بتتطبع بنفس تطبيع السؤال، وإلا «معنى» ما تلاقيش «معني» بعد التطبيع.
def _cues(items):
    return tuple(norm(i) for i in items)


DEF_CUES = _cues(("معنى", "معني", "المقصود", "تعريف", "يعني", "اشرح", "اشرحي",
                  "فسر لي معنى", "ايه معناها", "ما معناها"))
# صيغ سؤال الموضوع: «ايه الآيات اللي بتتكلم عن التقوى».
THEME_CUES = _cues(("ايات عن", "آيات عن", "مواضع", "فين ذكر", "اين ذكر",
                    "ايات تتكلم", "آيات تتكلم", "الايات اللي", "الآيات اللي",
                    "الآيات التي", "ايات بتتكلم", "آيات بتتكلم", "فين ذكرت"))

class Concepts:
    """فهرس المفاهيم: مطابقة بالاسم أو بأي اسم بديل، والرد على مستويين."""

    def __init__(self, doc=None, path=None):
        if doc is None:
            doc = {}
            if path and os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    doc = json.load(fh)
        self.doc = doc or {}
        self.items = self.doc.get("concepts") or []
        self.by_key = {}
        for item in self.items:
            for key in [item.get("name")] + list(item.get("aliases") or []):
                k = norm(key)
                if k and k not in self.by_key:
                    self.by_key[k] = item

    # ---------------------------------------------------------- المطابقة

    # حروف جر بتلزق بالكلمة: «بالتقوى»، «للتقوى»، «الآيات عن التقوى».
    PREFIXES = ("بال", "كال", "فال", "وال", "لل")

    def _key(self, token):
        """المفتاح لو الكلمة اسم مفهوم، ومعاها صورها المسبوقة بحرف جر."""
        if not token:
            return None
        item = self.by_key.get(token)
        if item:
            return item
        for pre in self.PREFIXES:
            if token.startswith(pre) and len(token) > len(pre) + 1:
                item = self.by_key.get(token[len(pre):])
                if item:
                    return item
        return None

    def find(self, query):
        """أطول اسم مفهوم موجود في السؤال كلمة كاملة."""
        toks = words(query)
        best = None
        for i in range(len(toks)):
            for j in range(len(toks), i, -1):
                item = self._key(" ".join(toks[i:j]))
                if item and (best is None or (j - i) > best[0]):
                    best = ((j - i), item)
        return best[1] if best else None

    def kind(self, query):
        """نوع السؤال: تعريف ولا موضوعي ولا مش سؤال مفهوم."""
        n = norm(query)
        if any(cue in n for cue in THEME_CUES):
            return "thematic"
        if any(cue in n for cue in DEF_CUES):
            return "definition"
        # سؤال قصير كل كلماته عن المفهوم نفسه: «ايه التقوى».
        rest = [t for t in words(query) if t not in ASK_WORDS]
        item = self.find(query)
        if item and rest:
            keys = {norm(item.get("name"))} | {norm(a) for a in item.get("aliases") or []}
            if all(t in keys for t in rest):
                return "definition"
        return None

    def match(self, query):
        """(المفهوم، نوع السؤال) لو السؤال سؤال مفهوم، وإلا None."""
        kind = self.kind(query)
        if not kind:
            return None
        item = self.find(query)
        if not item:
            return None
        return item, kind

    # ------------------------------------------------------------- الردود

    def reply(self, item, kind, surah_name=None):
        """رد جاهز: تعريف مسنَد، أو مواضع وتفسير، أو رفض صريح."""
        name = item.get("name")
        level = item.get("level") or LEVEL_NOTHING
        definition = item.get("definition")
        verses = item.get("verses") or []
        tafsir_map = item.get("tafsir_map") or []
        scope = item.get("scope") or ""

        if definition:
            book = definition["source"].get("book") or ""
            author = definition["source"].get("author") or ""
            locator = definition["source"].get("locator") or ""
            credit = "المصدر: %s" % book
            if author:
                credit += " — %s" % author
            if locator:
                credit += "، عند %s" % locator
            text = "«%s»: %s\n\n%s.\n%s" % (name, definition["text"].strip(), credit, scope)
            return self._out(item, LEVEL_DEFINED, "CONCEPT_DEFINITION",
                             "concept_definition", text, definition=definition)

        if kind == "thematic" and (verses or tafsir_map):
            # سؤال «فين ذكر كذا»: المواضع نفسها هي الجواب، من غير مقدمة.
            text = self._places(item, verses, surah_name, tafsir_map)
            return self._out(item, LEVEL_THEMATIC, "CONCEPT_THEMATIC",
                             "concept_thematic", text)

        if verses or tafsir_map:
            text = ("المصادر اللي عندي مش بتعرّف «%s» بكلمة.\n\n" % name
                    + self._places(item, verses, surah_name, tafsir_map))
            return self._out(item, LEVEL_THEMATIC, "CONCEPT_THEMATIC",
                             "concept_thematic", text)

        return self._out(item, LEVEL_NOTHING, "CONCEPT_NOTHING", "concept_nothing",
                         "مفيش عندي مواضع للكلمة دي في المصادر اللي عندي، "
                         "ومفيش عندي تعريف مسنَد ليها.")

    def _places(self, item, verses, surah_name, tafsir_map, limit=5):
        """الآيات وموضع التفسير، بترتيبها في المصحف."""
        parts = []
        refs = []
        for v in verses[:limit]:
            s, a = [int(x) for x in v["ref"].split(":")]
            label = ("سورة %s، الآية %s" % (surah_name(s), _ar(a))
                     if surah_name else "الآية %s" % v["ref"])
            if label not in refs:
                refs.append(label)
        if refs:
            line = "بيجي في القرآن في: " + "؛ ".join(refs)
            extra = len(verses) - len(refs)
            if extra > 0:
                line += "، وفي %s مواضع تانية" % _ar(extra)
            parts.append(line + ".")
        for entry in tafsir_map[:1]:
            s, a = [int(x) for x in entry["ref"].split(":")]
            where = ("سورة %s، الآية %s" % (surah_name(s), _ar(a))
                     if surah_name else entry["ref"])
            parts.append("وفي التفسير الميسر عند %s: %s" % (where, entry["span"].strip()))
        parts.append("ده شرح للمعنى في موضعه، مش تعريف، ومش حكم شرعي.")
        return "\n\n".join(parts)

    def _out(self, item, level, code, decision, text, definition=None):
        out = {
            "kind": "answer" if level != LEVEL_NOTHING else "no_context",
            "code": code,
            "generated": False,
            "text": text,
            "concept": item.get("name"),
            "concept_level": level,
            "grounded_on": [],
            "decision": decision,
            "reason_code": code,
        }
        if definition:
            out["source"] = definition["source"]
        refs = []
        for entry in (item.get("tafsir_map") or [])[:1]:
            s, a = [int(x) for x in entry["ref"].split(":")]
            refs.append({"surah": s, "ayah": a})
        out["grounded_on"] = refs
        if refs:
            out["evidence"] = [{"id": "tafsir:%d:%d" % (r["surah"], r["ayah"]),
                                "source": "tafsir", "rank": 0}
                               for r in refs]
        return out


_AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def _ar(n):
    return str(n).translate(_AR_DIGITS)
