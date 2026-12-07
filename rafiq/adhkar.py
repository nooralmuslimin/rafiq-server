"""الأذكار كمصدر أول: النص من ملف التطبيق نفسه، حرف بحرف، من غير تأليف.

البيانات: adhkar.json (١�٢ قسم، كل قسم فيه أذكاره) و adhkar_info.json
(الفضل والمرجع لبعض الأذكار، مفتاحه "<id>:<index>").
الرد كله من البيانات: النص زي ما هو، والفضل والمرجع زي ما هما، ولو مفيش
شرح في البيانات بنقول كده صريح بدل ما نخترع.
"""
import json
import logging

from .core import _ar, normalize

log = logging.getLogger("rafiq.adhkar")

# كلمات بتتكرر في أسامي الأقسام ومش بتحدد قسم بعينه.
_GENERIC = {
    "اذكار", "الاذكار", "ذكر", "الذكر", "دعاء", "الدعاء", "دعاوي", "ادعيه",
    "ما", "ماذا", "يقول", "تقول", "عند", "اذا", "في", "من", "علي", "عن", "لي",
    "و", "او", "بعد", "قبل", "هو", "هي", "ايه", "معني", "تفسير", "فضل", "فايده",
    "وقت", "امتي", "متي", "ازاي", "كيف", "التطبيق", "بخصوص", "ليه", "لماذا",
    "ورد", "الورد", "تسبيح", "استغفار", "النبي", "صلي", "الله", "عليه", "وسلم",
    # حروف وأدوات ظهرت في سؤال تفسير فطابقت اسم قسم بالغلط:
    # «إن الله مع الصابرين» كان بيرجع قسم «التكبير عند رمي الجمار مع كل حصاة».
    "مع", "كل", "الا", "ان", "انه", "قد", "ثم", "حتي", "كان", "كانت", "هذا",
    "هذه", "ذلك", "تلك", "قوله", "تعالي", "سبحانه", "عز", "جل", "بين", "غير",
    "فيه", "فيها", "منه", "منها", "عليها", "واحد", "ايضا", "كما", "لقد", "ولا",
}

_CUES = ("اذكار", "الاذكار", "ذكر", "الذكر", "دعاء", "الدعاء", "دعاوي", "ادعيه",
         "ورد", "الورد", "تسبيح", "استغفار", "اقول", "نقول")

_MEANING_CUES = ("تفسير", "معني", "فضل", "فايده", "شرح", "اشرح", "ليه", "لماذا",
                 "معناها", "معناه", "الحكمه", "حكمه")

_CUE_WORDS = {normalize(w) for w in _CUES}

MAX_REPLY = 700
MAX_QUOTE = 220


def _azkar_count(n):
    return "فِيهِ ذِكْرٌ وَاحِدٌ" if n == 1 else "فِيهِ %s ذِكْرًا" % _ar(n)


def _clean(text):
    return " ".join((text or "").split())


class AdhkarIndex:
    def __init__(self, path="adhkar.json", info_path="adhkar_info.json"):
        try:
            with open(path, encoding="utf-8") as fh:
                raw = json.load(fh)
            with open(info_path, encoding="utf-8") as fh:
                info = json.load(fh)
        except Exception as exc:  # الملف ناقص ميعطلش السيرفر
            log.warning("adhkar_load_failed %s", exc)
            raw, info = [], {}
        self.sections = []
        self.total = 0
        for group in raw or []:
            name = _clean(group.get("category"))
            items = []
            for i, zikr in enumerate(group.get("array") or []):
                key = "%s:%s" % (group.get("id"), i)
                meta = info.get(key) or {}
                items.append({
                    "key": key,
                    "text": _clean(zikr.get("text")),
                    "count": zikr.get("count") or 1,
                    "fadl": _clean(meta.get("f")),
                    "ref": _clean(meta.get("r")),
                })
            self.sections.append({
                "id": group.get("id"),
                "name": name,
                "tokens": self._tokens(name),
                "items": items,
            })
            self.total += len(items)
        self.ready = bool(self.sections)
        self.with_fadl = sum(1 for s in self.sections for it in s["items"] if it["fadl"])
        self.with_ref = sum(1 for s in self.sections for it in s["items"] if it["ref"])
        log.info("adhkar_ready sections=%d azkar=%d with_fadl=%d with_ref=%d",
                 len(self.sections), self.total, self.with_fadl, self.with_ref)

    @staticmethod
    def _tokens(text):
        out = []
        for token in normalize(text).split(" "):
            if not token:
                continue
            # «والمساء» و«المساء» نفس الكلمة
            if token.startswith("و") and len(token) > 3:
                token = token[1:]
            if token not in _GENERIC:
                out.append(token)
        return out

    # ---------- المطابقة ----------

    def _match_section(self, words, cue=False):
        """قسم أذكار بعينه.

        من غير كلمة أذكار في السؤال، لازم التطابق يكون قوي: كلمتين، أو كلمة
        محددة (٥ حروف أو أكتر). كلمة عابرة واحدة مش كفاية، لأن ده كان بيرجّع
        قسم أذكار لسؤال تفسير.
        """
        if not cue:
            # من غير كلمة أذكار صريحة القسم مش بيتطابق: «فضل قراءة سورة يس قبل
            # النوم» كان بيرجع قسم «أذكار النوم»، وده مصدر غلط لسؤال تفسير.
            return None
        best, best_score = None, 0
        for section in self.sections:
            shared = set(section["tokens"]) & words
            score = len(shared)
            if score > best_score:
                best, best_score = section, score
        return best if best_score else None

    def _match_item(self, words):
        """ذكر بعينه: «اية الكرسي» مثلًا، بالمطابقة مع مرجع الذكر."""
        best, best_score = None, 0
        for section in self.sections:
            for item in section["items"]:
                ref_words = set(self._tokens(item["ref"]))
                score = len(ref_words & words)
                if score > best_score:
                    best, best_score = (section, item), score
        return best if best_score else None

    # ---------- الرد ----------

    # كلمة أذكار صريحة: وجودها كفاية إن السؤال عن الأذكار مش عن مفهوم.
    _PLURAL_CUES = {"اذكار", "الاذكار", "اذكاري", "أذكار"}

    def confident(self, norm):
        """نية أذكار واضحة: كلمة أذكار، أو قسم أذكار بعينه اتطابق."""
        if not self.ready or not (norm or "").strip():
            return False
        words = set(norm.split(" "))
        if any(w in self._PLURAL_CUES for w in words):
            return True
        cue = any(w in _CUE_WORDS for w in words)
        return self._match_section(words, cue) is not None

    def answer(self, norm):
        if not self.ready or not (norm or "").strip():
            return None
        words = set(norm.split(" "))
        # كلمة الأذكار بتتقارن كلمة كاملة مش جزء من كلمة: «ذكرت» في سؤال عن
        # عدد مرات ذكر كلمة في القرآن مش طلب أذكار.
        cue = any(w in _CUE_WORDS for w in words)
        wants_meaning = any(c in norm for c in _MEANING_CUES)
        section = self._match_section(words, cue)
        if section is not None:
            return self._section_reply(section, wants_meaning)
        # ذكر بعينه لازم يبقى السؤال عن الأذكار فعلًا: «اشرحلي سورة الإخلاص»
        # فيها كلمة الإخلاص اللي في مرجع ذكر، ومينفعش تتحول لرد أذكار.
        hit = self._match_item(words)
        if hit is not None and cue:
            return self._item_reply(*hit)
        if cue:
            return self._overview(wants_meaning)
        return None

    def _grounded(self, section, item=None):
        key = item["key"] if item else "%s:*" % section["id"]
        return [{"id": "adhkar:%s" % key}]

    def _section_reply(self, section, wants_meaning):
        items = section["items"]
        lines = ["قِسْمُ «%s» فِي التَّطْبِيقِ %s." % (section["name"], _azkar_count(len(items)))]
        if wants_meaning:
            explained = [it for it in items if it["fadl"]]
            if explained:
                for it in explained[:2]:
                    label = it["ref"] or "ذِكْر"
                    lines.append("«%s»: %s" % (label, it["fadl"]))
                rest = len(items) - len(explained)
                if rest > 0:
                    lines.append("وَالْبَاقِي مِنْهُ %s ذِكْرًا الْمُتَاحُ عَنْهُ النَّصُّ فَقَطْ." % _ar(rest))
            else:
                lines.append("الْبَيَانَاتُ الْمُتَاحَةُ فِيهَا نَصُّ الْأَذْكَارِ فَقَطْ، "
                             "وَمَفِيشْ شَرْحٌ أَوْ فَضْلٌ مَكْتُوبٌ لِهَذَا الْقِسْمِ.")
        else:
            quoted = 0
            for it in items:
                if quoted >= 2:
                    break
                # الأول ممكن يكون أطول شوية، التاني لأ.
                if len(it["text"]) > (400 if quoted == 0 else MAX_QUOTE):
                    continue
                lines.append("«%s»" % it["text"])
                quoted += 1
            if quoted == 0:
                lines.append("نَصُّ الْقِسْمِ طَوِيلٌ، وَهُوَ مَوْجُودٌ فِي نَفْسِ الْقِسْمِ فِي التَّطْبِيقِ.")
            elif quoted < len(items):
                lines.append("وَالْبَاقِي فِي نَفْسِ الْقِسْمِ فِي التَّطْبِيقِ.")
        return {
            "kind": "answer",
            "code": "ADHKAR",
            "generated": False,
            "text": self._fit(lines),
            "grounded_on": self._grounded(section),
        }

    def _item_reply(self, section, item):
        lines = ["«%s» مِنْ %s." % (item["ref"] or section["name"], section["name"])]
        if len(item["text"]) <= 400:
            lines.append("«%s»" % item["text"])
        if item["fadl"]:
            lines.append(item["fadl"])
        if item["ref"]:
            lines.append("الْمَرْجِعُ: %s." % item["ref"])
        if item["count"] and int(item["count"]) > 1:
            lines.append("يُقَالُ %s مَرَّاتٍ." % _ar(item["count"]))
        return {
            "kind": "answer",
            "code": "ADHKAR",
            "generated": False,
            "text": self._fit(lines),
            "grounded_on": self._grounded(section, item),
        }

    def _overview(self, wants_meaning):
        lines = ["التَّطْبِيقُ فِيهِ %s قِسْمَ أَذْكَارٍ وَ%s ذِكْرًا." % (
            _ar(len(self.sections)), _ar(self.total))]
        if wants_meaning:
            lines.append("الشَّرْحُ أَوِ الْفَضْلُ مَكْتُوبٌ لِ%s ذِكْرًا فَقَطْ، "
                         "وَالْبَاقِي نَصُّهُ مِنْ غَيْرِ شَرْحٍ." % _ar(self.with_fadl))
        lines.append("مِنْهَا: أَذْكَارُ الصَّبَاحِ وَالْمَسَاءِ، وَأَذْكَارُ النَّوْمِ، "
                     "وَدُعَاءُ السَّفَرِ. اِسْأَلْنِي عَنْ قِسْمٍ بِعَيْنِهِ.")
        return {
            "kind": "answer",
            "code": "ADHKAR",
            "generated": False,
            "text": self._fit(lines),
            "grounded_on": [],
        }

    @staticmethod
    def _fit(lines):
        out = ""
        for line in lines:
            candidate = (out + " " + line).strip()
            if len(candidate) > MAX_REPLY and out:
                break
            out = candidate
        return out
