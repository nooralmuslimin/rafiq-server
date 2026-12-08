"""نص القرآن المحفوظ على السيرفر، ومقارنة أي اقتباس بيه حرفياً.

الموديل ممنوع يكتب نص آية. الاقتباس اللي بيطلع منه بيتقارن بالنص المحفوظ:
لو طابق حرفياً بيتحول لمرجع (سورة/آية) والتطبيق هو اللي يعرض النص،
ولو مش مطابق بيتشال خالص.
"""
import hashlib
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

# البصمة اللي المفروض تكون لنفس الملف اللي في التطبيق.
EXPECTED_SHA256 = "852ffb84b48620143779d6e56cfaf3a191f0c2474b3c197010992871639bfea2"
EXPECTED_AYAHS = 6236
EXPECTED_SURAHS = 114
NGRAM = 6

_DIACRITICS = re.compile("[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_NON_TEXT = re.compile("[^\u0621-\u064Aa-z0-9 ]")
_UNIFY = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه"})


def _clean(text):
    text = _DIACRITICS.sub("", text or "")
    text = text.translate(_UNIFY)
    text = _NON_TEXT.sub(" ", text)
    return re.sub(" +", " ", text).strip()


class QuranText:
    """فهرس نص القرآن للمقارنة السريعة."""

    def __init__(self, path=None):
        self.path = Path(path or BASE / "quran.json")
        self.rows = []
        self.by_key = {}
        self._clean_index = {}
        self._ngrams = {}
        self._short = {}
        self._verse_words = {}
        self.ready = False
        self.names = []
        self.sha256 = ""
        self.error = ""
        try:
            raw = self.path.read_bytes()
        except OSError:
            self.error = "quran.json مش موجود"
            return
        self.sha256 = hashlib.sha256(raw).hexdigest()
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError:
            self.error = "quran.json مش JSON صالح"
            return
        if isinstance(data, list):
            for row in data:
                if isinstance(row, dict) and row.get("name"):
                    self.names.append(str(row["name"]))
        rows = self._rows_from(data)
        if rows is None:
            self.error = "شكل quran.json مش معروف"
            return
        if len(rows) != EXPECTED_AYAHS:
            self.error = "عدد الآيات %d مش %d" % (len(rows), EXPECTED_AYAHS)
            return
        surahs = {r["surah"] for r in rows}
        if len(surahs) != EXPECTED_SURAHS:
            self.error = "عدد السور %d مش %d" % (len(surahs), EXPECTED_SURAHS)
            return
        if self.sha256 != EXPECTED_SHA256:
            # البصمة مش مطابقة: النص اللي على السيرفر مش هو اللي اتأكد في
            # التطبيق. مش بنخدمه ومبنعتبرهوش جاهز، بدل ما نرد بآيات متغيرة.
            self.error = "بصمة الملف مش مطابقة للبصمة المعتمدة"
            return
        self.rows = rows
        for r in rows:
            self.by_key[(r["surah"], r["ayah"])] = r["text"]
            self._clean_index.setdefault(_clean(r["text"]), (r["surah"], r["ayah"]))
        for r in rows:
            words = _clean(r["text"]).split(" ")
            self._verse_words[(r["surah"], r["ayah"])] = set(words)
            for i in range(len(words) - NGRAM + 1):
                self._ngrams.setdefault(" ".join(words[i:i + NGRAM]), (r["surah"], r["ayah"]))
            # فهرس ثلاثي: عشان نلاقي مقطع زي «إن الله مع الصابرين» (٤ كلمات)
            # أو أي جزء من آية المستخدم بيقتبسه في نص سؤاله.
            for i in range(len(words) - 2):
                self._short.setdefault(" ".join(words[i:i + 3]), (r["surah"], r["ayah"]))
        self.ready = True

    @staticmethod
    def _rows_from(data):
        rows = []
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    return None
                if {"surah", "ayah", "text"} <= set(item):
                    rows.append({"surah": int(item["surah"]), "ayah": int(item["ayah"]), "text": str(item["text"])})
                elif "n" in item and isinstance(item.get("a"), list):
                    # شكل التطبيق نفسه: [{n, name, t, a:[نص الآية...], p, j}]
                    for i, t in enumerate(item["a"], 1):
                        rows.append({"surah": int(item["n"]), "ayah": i, "text": str(t)})
                elif {"sura", "aya"} <= set(item) or {"s", "a"} <= set(item):
                    s = item.get("surah") or item.get("sura") or item.get("s")
                    a = item.get("ayah") or item.get("aya") or item.get("a")
                    t = item.get("text") or item.get("arabic") or item.get("content")
                    rows.append({"surah": int(s), "ayah": int(a), "text": str(t)})
                else:
                    return None
            return rows
        if isinstance(data, dict):
            for key in ("ayahs", "verses", "data", "quran"):
                if key in data:
                    return QuranText._rows_from(data[key])
            # {surah: {ayah: text}} أو {surah: [text, ...]}
            for s, val in data.items():
                try:
                    sn = int(s)
                except (TypeError, ValueError):
                    return None
                if isinstance(val, dict):
                    for a, t in val.items():
                        rows.append({"surah": sn, "ayah": int(a), "text": str(t)})
                elif isinstance(val, list):
                    for i, t in enumerate(val, 1):
                        if isinstance(t, dict):
                            t = t.get("text") or t.get("arabic") or ""
                        rows.append({"surah": sn, "ayah": i, "text": str(t)})
                else:
                    return None
            return sorted(rows, key=lambda r: (r["surah"], r["ayah"]))
        return None

    def __len__(self):
        return len(self.rows)

    def get(self, surah, ayah):
        return self.by_key.get((surah, ayah))

    def name(self, surah):
        """اسم السورة المتشكل زي ما هو في quran.json."""
        if 0 < surah <= len(self.names):
            return self.names[surah - 1]
        return ""

    def surah_count(self):
        """عدد السور الموجود فعلاً في quran.json."""
        return len({s for (s, _a) in self.by_key})

    def ayah_count(self, surah):
        """عدد آيات سورة معينة حسب الملف."""
        return sum(1 for (s, _a) in self.by_key if s == surah)

    def locate(self, quote):
        """يرجّع (surah, ayah) لو الاقتباس مطابق حرفياً لآية، وإلا None."""
        key = _clean(quote)
        if len(key) < 12:
            return None
        hit = self._clean_index.get(key)
        if hit:
            return hit
        # بعض الاقتباسات بتقتبس جزء من آية طويلة: بنقبل الجزء لو طويل ومطابق.
        if len(key) < 40:
            return None
        for text, pos in self._clean_index.items():
            if key in text:
                return pos
        return None

    def match_count(self, text):
        """عدد مقاطع ٦ كلمات في النص اللي موجودة حرفياً في القرآن، وأول موضع لقياه."""
        words = _clean(text).split(" ")
        hits, first = 0, None
        for i in range(len(words) - NGRAM + 1):
            pos = self._ngrams.get(" ".join(words[i:i + NGRAM]))
            if pos:
                hits += 1
                if first is None:
                    first = pos
        return hits, first

    def find_phrase(self, text, min_words=3, limit=3):
        """الآيات اللي فيها المقطع ده حرفيًا، الأقرب لكلمات السؤال الأول.

        المستخدم بيسأل «ما تفسير قوله تعالى: إن الله مع الصابرين» والمقطع ده
        نص آية، فبنلاقي موضعه من المصحف بدل ما نرجع «المصدر مش بيغطي».
        """
        words = [w for w in _clean(text).split(" ") if w]
        if len(words) < min_words:
            return []
        candidates = []
        seen = set()
        for size in (NGRAM, 3):
            index = self._ngrams if size == NGRAM else self._short
            if size > len(words):
                continue
            for i in range(len(words) - size + 1):
                pos = index.get(" ".join(words[i:i + size]))
                if pos and pos not in seen:
                    seen.add(pos)
                    candidates.append(pos)
        if not candidates:
            return []
        # ترتيب: الآية اللي فيها أكتر كلمات من سؤال المستخدم الأول.
        wanted = set(words)

        def score(pos):
            return (-len(wanted & self._verse_words.get(pos, set())), pos)

        return sorted(candidates, key=score)[:limit]

    def status(self):
        return {
            "ready": self.ready,
            "ayahs": len(self.rows),
            "sha256": self.sha256,
            "error": self.error,
        }
