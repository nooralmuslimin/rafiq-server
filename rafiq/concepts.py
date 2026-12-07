"""سجل المفاهيم القرآنية: تعريف من مصدر لو الموجود، وإلا مواضع الآيات وتفسيرها.

الملف بيتولد بـtools/build_concepts.py، وكل تعريف فيه بييجي بنصه من كتاب
مصدر مع موضعه، ومايتنشرش غير بعد مراجعة بشرية مسجّلة في
data/concept_review.json. لو مفيش تعريف مراجَع، الرد بيقول صريح إن المصادر
اللي عندنا مش بتعرّف الكلمة، وبيعرض الآيات والتفسير اللي بيشرحها في موضعها.
"""
import hashlib
import json
import logging
import os
import re

log = logging.getLogger("rafiq.concepts")

def fingerprint(text, candidate=None):
    """بصمة نص التعريف + رقم المرشّح: التعريف مايتعرضش لو النص اتغيّر بعد المراجعة."""
    base = norm(text or "").strip() + "|" + str(candidate if candidate is not None else "")
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]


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


# أدوات السؤال عن معنى الكلمة: اللي بعدها هو الكلمة المسؤول عنها.
MEANING_MARKERS = _cues(("معني", "معنى", "معناها", "معناه", "كلمه", "كلمة",
                         "لفظ", "اللفظ", "تعريف", "المقصود", "يعني", "قوله", "قول"))
# حشو بين أداة المعنى والكلمة: «قوله تعالى الصابرين».
TERM_FILLERS = set(_cues(("تعالي", "عز", "وجل", "سبحانه", "تبارك", "الكريم")))
# حروف وأدوات بتقفل الكلمة المسؤول عنها.
TERM_STOP = set(_cues(("في", "من", "علي", "عن", "الي", "عند", "هل", "ولا", "او",
                       "و", "يعني", "كدا", "كده")))


def asked_term(query):
    """الكلمة اللي السؤال بيسأل عن معناها («ايه معنى كلمة X»)، أو None."""
    toks = words(query)
    i, n = 0, len(toks)
    while i < n:
        if toks[i] in MEANING_MARKERS:
            j = i + 1
            while j < n and (toks[j] in MEANING_MARKERS or toks[j] in TERM_FILLERS):
                j += 1
            out = []
            while j < n and toks[j] not in TERM_STOP:
                if toks[j] not in TERM_FILLERS:
                    out.append(toks[j])
                j += 1
            if out:
                return " ".join(out)
            i = j
            continue
        i += 1
    return None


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
                if not k:
                    continue
                if k not in self.by_key:
                    self.by_key[k] = item
                # الناس بتكتب الاسم معرّف: «ايه معنى الكريم» مش «كريم».
                if not k.startswith("ال"):
                    self.by_key.setdefault("ال" + k, item)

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

    # حروف جر بتخلي الاسم مكانًا أو وعاءً، مش موضوع السؤال: «الصبر في القرآن».
    PREPS = set(_cues(("في", "من", "علي", "عن", "الي", "عند", "داخل", "ضمن")))

    def matches(self, query):
        """[(موضع، مفهوم)] لكل مفهوم اسمه في السؤال، أطول تطابق."""
        toks = words(query)
        out = []
        i = 0
        while i < len(toks):
            hit = None
            for j in range(len(toks), i, -1):
                item = self._key(" ".join(toks[i:j]))
                if item:
                    hit = (j, item)
                    break
            if hit:
                out.append((i, hit[1]))
                i = hit[0]
            else:
                i += 1
        return out

    def subjects(self, query):
        """المفاهيم اللي السؤال بيتكلم عنها، مش ذكر «في القرآن» وحشو المكان."""
        toks = words(query)
        found = []
        for idx, item in self.matches(query):
            prev = toks[idx - 1] if idx else ""
            if prev in self.PREPS or toks[idx].startswith(("بال", "لل", "كال")):
                continue
            if item not in found:
                found.append(item)
        return found

    def asked_concept(self, query):
        """(المفهوم اللي السؤال بيسأل عن معناه، فيه سؤال عن كلمة ولا لأ)."""
        term = asked_term(query)
        if not term:
            return None, False
        toks = term.split()
        for j in range(len(toks), 0, -1):
            item = self._key(" ".join(toks[:j]))
            if item:
                return item, True
        return None, True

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
        asked, has_term = self.asked_concept(query)
        if has_term:
            # «معنى كلمة X»: لازم X نفسه يكون مفهوم عندنا. لو المطابقة وقعت على
            # كلمة تانية اتذكرت في السؤال، المسار مايشتغلش، بدل ما نجاوب عن
            # غير اللي اتسأل عنه.
            if asked is not item:
                return None
            if len({id(it) for _, it in self.matches(asked_term(query) or "")}) > 1:
                return None
            return item, kind
        if len(self.subjects(query)) > 1:
            # أكتر من مفهوم في السؤال ومفيش كلمة محددة مسؤول عنها: السكوت
            # أأمن من اختيار واحد منهم.
            return None
        return item, kind

    # ------------------------------------------------------------- الردود

    def reply(self, item, kind, surah_name=None, surah_only=None):
        """رد جاهز: تعريف مسنَد ومراجَع، أو مواضع وتفسير، أو رفض صريح.

        surah_only: السؤال سمّى سورة، فالمواضع بتتحصر فيها. لو مفيش مواضع
        للكلمة في السورة، بنقولها صريح بدل ما نرجع لتفسير السورة كلها.
        """
        name = item.get("name")
        definition = item.get("definition")
        verses = item.get("verses") or []
        tafsir_map = item.get("tafsir_map") or []
        if surah_only:
            pre = "%s:" % surah_only
            verses = [v for v in verses if str(v.get("ref") or "").startswith(pre)]
            tafsir_map = [t for t in tafsir_map if str(t.get("ref") or "").startswith(pre)]
            if not verses and not tafsir_map:
                return self._surah_gap(item, surah_only, surah_name)
        scope = item.get("scope") or ""
        span = self._pick_span(verses, tafsir_map)

        if self._definition_ok(definition):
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
                             "concept_definition", text, definition=definition, span=span)

        if kind == "thematic" and (verses or tafsir_map):
            # سؤال «فين ذكر كذا»: المواضع نفسها هي الجواب، من غير مقدمة.
            text = self._places(verses, tafsir_map, surah_name, span)
            return self._out(item, LEVEL_THEMATIC, "CONCEPT_THEMATIC",
                             "concept_thematic", text, span=span)

        if verses or tafsir_map:
            # كلام عن اللي عندنا إحنا، مش عن المصادر نفسها: ممكن يكون فيه مرشّح
            # لسه مااتراجعش، فمش صح نقول إن المصادر مش بتعرّف الكلمة.
            text = ("مفيش عندي تعريف مسنَد ومراجَع لـ«%s» لحد دلوقتي.\n\n" % name
                    + self._places(verses, tafsir_map, surah_name, span))
            return self._out(item, LEVEL_THEMATIC, "CONCEPT_THEMATIC",
                             "concept_thematic", text, span=span)

        return self._out(item, LEVEL_NOTHING, "CONCEPT_NOTHING", "concept_nothing",
                         "الكلمة دي مش موجودة في نص القرآن اللي عندي، "
                         "ومفيش عندي تعريف مسنَد ليها.")

    def _surah_gap(self, item, surah, surah_name=None):
        """مفيش مواضع للكلمة في السورة اللي السؤال سمّاها: بنقولها صريح."""
        name = item.get("name")
        sname = surah_name(surah) if surah_name else str(surah)
        text = "مفيش عندي مواضع لـ«%s» في سورة %s." % (name, sname)
        others = [v.get("ref") for v in (item.get("verses") or []) if v.get("ref")]
        if others:
            def label(ref):
                s, a = [int(x) for x in ref.split(":")]
                return ("سورة %s، الآية %s" % (surah_name(s), _ar(a))
                        if surah_name else "الآية %s" % ref)
            shown = others[:5]
            line = "المواضع اللي عندي لـ«%s» في سور تانية: %s" % (
                name, "؛ ".join(label(r) for r in shown))
            if len(others) > len(shown):
                line += "، وفي %s مواضع تانية" % _ar(len(others) - len(shown))
            text = text + "\n\n" + line + "."
        text = text + "\n\nده مش تعريف، ومش حكم شرعي."
        return self._out(item, LEVEL_THEMATIC if others else LEVEL_NOTHING,
                         "CONCEPT_NO_PLACES", "concept_surah_gap", text)

    def _definition_ok(self, definition):
        """التعريف مايتعرضش إلا لو مسنَد لكتاب بموضع، ومراجَع، وبصمته مطابقة."""
        if not isinstance(definition, dict):
            return False
        text = (definition.get("text") or "").strip()
        src = definition.get("source") or {}
        if not text or not src.get("book") or not src.get("locator"):
            return False
        if not (definition.get("reviewed_by") or "").strip():
            return False
        if not (definition.get("reviewed_on") or "").strip():
            return False
        want = definition.get("fingerprint") or ""
        return bool(want) and want == fingerprint(text, definition.get("candidate"))

    def _pick_span(self, verses, tafsir_map):
        """جملة تفسير على آية من آيات المفهوم نفسها، مش على سياق تاني."""
        refs = [v["ref"] for v in verses]
        for entry in tafsir_map or []:
            if not refs or entry.get("ref") in refs:
                return entry
        return None

    def _places(self, verses, tafsir_map, surah_name=None, span=None, limit=5):
        """الآيات وموضع التفسير، بترتيبها في المصحف، والتفسير على آية معروضة."""
        def label(ref):
            s, a = [int(x) for x in ref.split(":")]
            return ("سورة %s، الآية %s" % (surah_name(s), _ar(a))
                    if surah_name else "الآية %s" % ref)

        all_refs = [v["ref"] for v in verses]
        shown = list(all_refs[:limit])
        if span and span.get("ref") and span["ref"] not in shown:
            # التفسير لازم يبقى على آية معروضة: ندخلها ونشيل آخر واحدة.
            shown = sorted(set(shown[:limit - 1] + [span["ref"]]),
                           key=lambda r: [int(x) for x in r.split(":")])
        parts = []
        if shown:
            line = "بيجي في القرآن في: " + "؛ ".join(label(r) for r in shown)
            extra = len(all_refs) - len(shown)
            if extra > 0:
                line += "، وفي %s مواضع تانية" % _ar(extra)
            parts.append(line + ".")
        if span:
            parts.append("وفي التفسير الميسر عند %s: %s"
                         % (label(span["ref"]), span["span"].strip()))
        parts.append("ده شرح للمعنى في موضعه، مش تعريف، ومش حكم شرعي.")
        return "\n\n".join(parts)

    def _out(self, item, level, code, decision, text, definition=None, span=None):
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
        if span and span.get("ref"):
            s, a = [int(x) for x in span["ref"].split(":")]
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
