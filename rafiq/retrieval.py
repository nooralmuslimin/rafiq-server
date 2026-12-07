"""استرجاع المصدر اللي الموديل مسموح يجاوب منه.

طريقتين: المرساة (السورة/الآية اللي المستخدم ذكرها) من الراوتر الموجود،
والبحث الموضوعي في نصوص التفسير نفسها لو مفيش مرساة.
"""
import math
import re

from .core import _ar, normalize

_STOP_RAW = """
من في على عن الي إلى الى مع كان كانت يكون تكون هو هي هم انا انت انه انها ده دي دا
ايه إيه يعني ولا أو او ثم لكن كمان بس كل بعض غير بين عند قد لقد ما لا لم لن هل
ازاي إزاي ليه لماذا ايه إيه ممكن عايز عاوز نفس اي أي شيء شي حاجة حاجه فيه فيها
عليه عليها منه منها له لها بيه بيه كده كدا زي كذا دة
"""

CUE_RAW = """
تفسير فسر اشرح اشرحلي شرح معنى معنا معناها اقرا اقرالي تلاوة اقللي عايز اعرف
عاوز اعرف عايز افهم عاوز افهم اعرف كلام معلومات نبذة
"""

# المجموعتين بيتطبعوا قبل الاستخدام: الكلمة في السؤال بتوصل مطبعة، فمقارنتها
# بشكلها المشكّل الأصلي عمرها ما بتطابق («معنى» في القايمة مقابل «معني» في السؤال).
STOPWORDS = {normalize(w) for w in _STOP_RAW.split()}
CUE_WORDS = {normalize(w) for w in CUE_RAW.split()}


def _tokens(text):
    out = []
    for word in normalize(text).split(" "):
        if len(word) < 3:
            continue
        if word in STOPWORDS or word in CUE_WORDS:
            continue
        out.append(word)
    return out


class Retriever:
    def __init__(self, index, store, router):
        self.index = index
        self.store = store
        self.router = router
        self.postings = {}
        self.lengths = {}
        for (surah, ayah), text in store._map.items():
            toks = _tokens(text)
            self.lengths[(surah, ayah)] = len(toks)
            for tok in set(toks):
                self.postings.setdefault(tok, []).append((surah, ayah))
        self.n_docs = max(1, len(store))

    def _idf(self, term):
        df = len(self.postings.get(term, ()))
        return math.log((self.n_docs + 1) / (df + 0.5))

    def search(self, query, k=4, min_hits=2):
        """بحث موضوعي بحد أدنى للتطابق.

        من غير الحد ده أي آية فيها كلمة واحدة مشتركة بتدخل المصدر، فالموديل
        بيلاقي مصدر مالوش علاقة بالسؤال ويقول «المصدر مش بيغطي».
        """
        toks = _tokens(query)
        if not toks:
            return []
        need = min(min_hits, len(set(toks)))
        scores = {}
        hits = {}
        for tok in set(toks):
            weight = self._idf(tok)
            for key in self.postings.get(tok, ()):
                scores[key] = scores.get(key, 0.0) + weight
                hits[key] = hits.get(key, 0) + 1
        ranked = [kv for kv in scores.items() if hits[kv[0]] >= need]
        if not ranked and need > 1:
            # مفيش آية فيها كلمتين من السؤال: بنقبل كلمة واحدة، بشرط تكون
            # مميزة (مش كلمة عابرة)، بدل ما نرجع بمصدر فاضي لسؤال زي «معنى الصبر».
            single = {}
            for tok in set(toks):
                postings = self.postings.get(tok, ())
                if not postings or len(postings) > max(20, self.n_docs // 20):
                    continue
                weight = self._idf(tok)
                for key in postings:
                    if key not in single or weight > single[key]:
                        single[key] = weight
            ranked = list(single.items())
        ranked.sort(key=lambda kv: (-kv[1], self.lengths.get(kv[0], 0)))
        ranked = ranked[:k]
        return [{"surah": s, "ayah": a, "text": self.store.get(s, a)} for (s, a), _ in ranked]

    def ground(self, query, k=6):
        """بيرجّع الآيات اللي هتتبعت للموديل كمصدر وحيد."""
        rows = []
        seen = set()
        result = self.router.route(query)
        if result.get("kind") == "tafsir":
            for row in result.get("ayahs", [])[:k]:
                key = (row["surah"], row["ayah"])
                if key not in seen:
                    seen.add(key)
                    rows.append({"surah": key[0], "ayah": key[1], "text": row["text"]})
        if len(rows) < k:
            for row in self.search(query, k=k):
                key = (row["surah"], row["ayah"])
                if key not in seen and row["text"]:
                    seen.add(key)
                    rows.append(row)
                if len(rows) >= k:
                    break
        return rows

    def ground_planned(self, query, intent, budgets=None, k=6):
        """استرجاع بالقنوات وبترتيب نوع السؤال، وكل قناة بسقفها.

        مصدر كبير (التفسير) مش بياخد كل المقاعد: المرساة والبحث قناتين
        منفصلتين، ولو النية عايزة المرساة الأول بتيجي الأول.
        """
        from . import intents as _intents
        budgets = budgets or _intents.BUDGETS
        channels = _intents.CHANNELS.get(intent, ("tafsir_search", "tafsir_anchor"))
        anchor = []
        routed = self.router.route(query)
        if routed.get("kind") == "tafsir":
            anchor = [{"surah": r["surah"], "ayah": r["ayah"], "text": r["text"]}
                      for r in routed.get("ayahs", [])]
        rows, seen = [], set()
        for channel in channels:
            if channel == "tafsir_anchor":
                pool = anchor
            elif channel == "tafsir_search":
                pool = self.search(query, k=max(k, budgets.get(channel, 4) + len(rows)))
            else:
                continue
            budget = budgets.get(channel, 3)
            added = 0
            for row in pool:
                key = (row.get("surah"), row.get("ayah"))
                if key in seen or not (row.get("text") or "").strip():
                    continue
                seen.add(key)
                rows.append(row)
                added += 1
                if added >= budget:
                    break
        if not rows:
            # خطة احتياطية: السلوك القديم، عشان ما نرجعش بمصدر فاضي بالغلط.
            return self.ground(query, k=k)
        return rows[:k]

    def render_source(self, rows, app_help=""):
        parts = []
        for row in rows:
            name = self.index.name(row["surah"])
            parts.append("سورة %s، الآية %s — التفسير الميسر: %s" % (
                name, _ar(row["ayah"]), row["text"].strip()))
        if app_help:
            parts.append("دليل التطبيق: " + app_help.strip())
        return "\n".join(parts)
