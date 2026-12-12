"""POST /resolve — حسم المراجع القرآنية بدون توليد نص.

الترتيب:
1. فحص اللغة غير المدعومة والأسئلة المبهمة.
2. بوابة رفض الأحكام الشرعية (قبل أي استرجاع).
3. مطابقة المرجع الصريح والألقاب والاقتباسات الحرفية.
4. خريطة المفاهيم المعتمدة (concepts).
5. البحث المعجمي في نص المصحف والتفسير الميسر.
"""
import hashlib
import hmac
import logging
import os
import re
import time

from . import ayat, chat as chat_mod
from .core import _stem, normalize

log = logging.getLogger("rafiq.resolve")

GROQ_PROMPT = (
    "أنت محوّل أسئلة إلى مراجع قرآنية. ردّك JSON فقط، بدون أي شرح أو نص آخر.\n"
    "الشكل: {\"status\": \"match\" أو \"none\", \"confirm\": true أو false, "
    "\"ranges\": [{\"from\": \"سورة:آية\", \"to\": \"سورة:آية\"}]}\n"
    "قواعد: نطاق واحد لكل معنى، من سورة واحدة، من ٣٠ آية أو أقل، وخمسة نطاقات على الأكثر. "
    "لو السؤال مش واضح أو مفيش آية بتجاوبه، ارجع status none ومصفوفة فاضية. "
    "متكتبش أي نص من القرآن ولا تفسير ولا تعليق. متخمّنش: لو مش متأكد، none."
)

MAX_RANGES = 5
MODEL_BUDGET_SECONDS = 2.2
MAX_VERSES_PER_RANGE = 30
ROTATE_SECONDS = 30 * 86400

_PROCESS_SECRET = os.urandom(32)
_LATIN_OR_OTHER_ALPHA = re.compile(r"[A-Za-z\u0400-\u04FF\u4E00-\u9FFF]")
_ARABIC_LETTER = re.compile(r"[\u0621-\u064A]")
_EXPLICIT_REF = re.compile(r"(?<!\d)(\d{1,3})\s*:\s*(\d{1,3})(?:\s*[-–—]\s*(\d{1,3}))?(?!\d)")


def _persistent_secret():
    """مفتاح ثابت مطلوب. مفتاح عشوائي لكل عملية معناه إن البصمة بتتغير مع كل
       إعادة تشغيل، وده يناقض وعد الإشعار بمفتاح بيتجدد كل ٣٠ يوم."""
    v = os.getenv("RAFIQ_LOG_SECRET") or os.getenv("APP_KEY") or ""
    if not v:
        raise RuntimeError("RAFIQ_LOG_SECRET or APP_KEY must be set: fingerprints need a "
                           "persistent secret, a per-process key breaks the 30-day promise")
    return v


def _rotating_key(secret=None, now=None):
    base = secret if secret is not None else _persistent_secret().encode("utf-8")
    if not base:
        base = _PROCESS_SECRET
    elif isinstance(base, str):
        base = base.encode("utf-8")
    period = int((now if now is not None else time.time()) // ROTATE_SECONDS)
    return hmac.new(base, ("resolve-log-v1:%d" % period).encode("utf-8"), hashlib.sha256).digest()


def query_fingerprint(query, secret=None, now=None):
    """بصمة HMAC-SHA256 بمفتاح يتجدد كل 30 يوم — بدون تخزين نص السؤال."""
    key = _rotating_key(secret=secret, now=now)
    norm = normalize(query or "")
    return hmac.new(key, norm.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def query_counts(query):
    q = query or ""
    letters = sum(1 for ch in q if ch.isalpha())
    words = len([w for w in q.split() if w])
    return letters, words


def _is_unsupported_language(raw):
    text = raw or ""
    if _ARABIC_LETTER.search(text):
        return False
    if _EXPLICIT_REF.search(text):
        return False
    return bool(_LATIN_OR_OTHER_ALPHA.search(text))


def _split_range(surah, start, end):
    """تقسيم النطاق إلى مقاطع متتالية بحد أقصى 30 آية للمقطع."""
    out = []
    cur = start
    while cur <= end and len(out) < MAX_RANGES:
        chunk_end = min(end, cur + MAX_VERSES_PER_RANGE - 1)
        out.append({"from": "%d:%d" % (surah, cur), "to": "%d:%d" % (surah, chunk_end)})
        cur = chunk_end + 1
    return out


def _parse_ref(ref_str, index=None):
    """مرجع «سورة:آية». السورة ممكن تكون رقم أو اسم عربي («البقرة:٣٠»).

    الموديل بيكتب الاسم العربي مهما اتقال له أرقام، وردّه صح؛ رفضه بسبب شكله
    غلط من عندنا. الاسم بيتحوّل من SurahIndex، ولو مش معروف المرجع بيترفض.
    """
    parts = str(ref_str).split(":", 1)
    if len(parts) != 2:
        return None
    left = parts[0].strip().strip("«»\"' ")
    right = parts[1].strip()
    if not right.isdigit():
        return None
    ayah = int(right)
    if left.isdigit():
        return int(left), ayah
    if index is not None and left:
        hit = index.find(left)
        if hit:
            return hit[0], ayah
    return None


def validate_matches(matches, index):
    """التحقق الصارم من كل النطاقات: سورة 1..114، آية صحيحة، from <= to، سورة واحدة، <= 30، بحد أقصى 5."""
    if not isinstance(matches, list) or len(matches) > MAX_RANGES:
        return False
    for item in matches:
        if not isinstance(item, dict):
            return False
        p_from = _parse_ref(item.get("from", ""), index)
        p_to = _parse_ref(item.get("to", ""), index)
        if p_from is None or p_to is None:
            return False
        s1, a1 = p_from
        s2, a2 = p_to
        if s1 != s2:
            return False
        if not 1 <= s1 <= 114:
            return False
        max_a = index.count(s1)
        if not (1 <= a1 <= a2 <= max_a):
            return False
        if (a2 - a1 + 1) > MAX_VERSES_PER_RANGE:
            return False
    return True


def _pack_verses(pairs, index):
    """ترتيب الآيات بترتيب المصحف ودمج المتجاورين في نطاقات <= 30 بحد أقصى 5."""
    clean = sorted({(int(s), int(a)) for (s, a) in pairs if 1 <= int(s) <= 114 and 1 <= int(a) <= index.count(int(s))})
    if not clean:
        return []
    ranges = []
    cur_s, start_a, prev_a = clean[0][0], clean[0][1], clean[0][1]
    for s, a in clean[1:]:
        if s == cur_s and a == prev_a + 1 and (a - start_a + 1) <= MAX_VERSES_PER_RANGE:
            prev_a = a
            continue
        ranges.append({"from": "%d:%d" % (cur_s, start_a), "to": "%d:%d" % (cur_s, prev_a)})
        if len(ranges) >= MAX_RANGES:
            break
        cur_s, start_a, prev_a = s, a, a
    if len(ranges) < MAX_RANGES:
        ranges.append({"from": "%d:%d" % (cur_s, start_a), "to": "%d:%d" % (cur_s, prev_a)})
    return ranges[:MAX_RANGES]


def require_secret():
    """يتنادى وقت الإقلاع: مفيش مفتاح = الخدمة ما تقومش، مش أول طلب يفشل."""
    return _persistent_secret()


class ResolveService:
    def __init__(self, index, store, router, quran, retriever, concepts=None,
                 client=None, model=None):
        self.index = index
        self.store = store
        self.router = router
        self.quran = quran
        self.retriever = retriever
        self.concepts = concepts
        self.client = client
        self.model = model or os.getenv("RAFIQ_RESOLVE_MODEL", "openai/gpt-oss-120b")

    def _is_ruling(self, raw):
        """بوابة السؤال: حكم صريح، أو كلمة طرية (ينفع/لازم/بيع) مع عبادة بعينها.

        الكلام الأخلاقي («لازم أقول الحق») وسؤال القصة («في البيع») مش طلب حكم،
        وكانوا بيترفضوا غلط لما كانت الكلمات دي بتعدّي لوحدها.
        """
        return bool(self.router.refusal(raw))

    def _lookup_reference(self, raw):
        """المرحلة 1: المرجع الصريح والألقاب والاقتباسات الحرفية.

        ترجّع (found_flag, status, confirm, matches).
        """
        m = _EXPLICIT_REF.search(raw or "")
        if m:
            s = int(m.group(1))
            a1 = int(m.group(2))
            a2 = int(m.group(3)) if m.group(3) else a1
            if not 1 <= s <= 114 or not (1 <= a1 <= a2 <= self.index.count(s)):
                return True, "none", False, []
            return True, "match", False, _split_range(s, a1, a2)

        if self.quran is not None and getattr(self.quran, "ready", False):
            for quote in ayat._quotes(raw):
                pos = self.quran.locate(quote)
                if pos:
                    return True, "match", False, _split_range(pos[0], pos[1], pos[1])
            phrase = ayat.quote_phrase(raw)
            if phrase:
                pos = self.quran.locate(phrase)
                if pos:
                    return True, "match", False, _split_range(pos[0], pos[1], pos[1])

        hit = self.index.find(raw)
        if hit:
            surah, also, alias_ayah = hit
            t = normalize(raw)
            words = [w for w in t.split(" ") if w]
            inside = self.index.alias_span(t, surah)
            outside = [w for i, w in enumerate(words) if i not in inside]
            # اسم السورة لوحده أو مع طلب صريح = طلب سورة. اسم السورة جوه سؤال أطول
            # (زي «إيه قصة البقرة اللي بني إسرائيل…») مش طلب سورة، ولو رجّعنا السورة
            # كلها هنا بنغرّق الشاشة بـ٣٠ آية في مكان غلط.
            surah_request = not outside or t.startswith("سوره ") or t.startswith("سورة ")
            if also and surah_request:
                ranges = []
                for s in [surah] + list(also):
                    if len(ranges) >= MAX_RANGES:
                        break
                    ranges.extend(_split_range(s, 1, self.index.count(s)))
                return True, "match", False, ranges[:MAX_RANGES]

            count, from_first = ayat._range_count(words)
            total = self.index.count(surah)
            if count:
                if count < 1:
                    return True, "none", False, []
                if from_first:
                    first, last = 1, min(count, total)
                else:
                    first, last = max(1, total - count + 1), total
                return True, "match", False, _split_range(surah, first, last)

            if alias_ayah is not None:
                if not 1 <= alias_ayah <= total:
                    return True, "none", False, []
                return True, "match", False, _split_range(surah, alias_ayah, alias_ayah)

            ayah_num = ayat._ayah_number(words)
            if ayah_num is not None:
                if not 1 <= ayah_num <= total:
                    return True, "none", False, []
                return True, "match", False, _split_range(surah, ayah_num, ayah_num)

            nums = [int(w) for w in outside if w.isdigit() and len(w) <= 3]
            if nums:
                a1 = nums[0]
                a2 = nums[1] if len(nums) > 1 else a1
                if not (1 <= a1 <= a2 <= total):
                    return True, "none", False, []
                return True, "match", False, _split_range(surah, a1, a2)

            if surah_request:
                return True, "match", False, _split_range(surah, 1, total)
            # اسم السورة جزء من سؤال أطول: نكمل للمفاهيم والبحث المعجمي.
            return False, "none", False, []

        if self.quran is not None and getattr(self.quran, "ready", False):
            phrase = ayat.quote_phrase(raw)
            q_hits = self.quran.find_phrase(phrase or raw, min_words=3, limit=MAX_RANGES)
            if q_hits:
                ranges = _pack_verses(q_hits, self.index)
                weak = len(ranges) == 1 and len((phrase or raw).split()) <= 4
                return True, "match", weak, ranges

        return False, "none", False, []

    def _groq_ranges(self, raw, client, model):
        """مراجع من Groq: JSON بس، خمس نطاقات على الأكثر، ومن غير أي نص.

        الرد بيتفحص هنا قبل ما يطلع: أي نطاق مش موجود في جدول 6236 بيرفض الرد كله.
        """
        import asyncio
        import json as _json

        messages = [
            {"role": "system", "content": GROQ_PROMPT},
            {"role": "user", "content": raw},
        ]
        async def _ask():
            return await asyncio.wait_for(
                client.complete(messages, model=model, max_tokens=600,
                                temperature=0.0, retries=1),
                timeout=MODEL_BUDGET_SECONDS)

        try:
            try:
                text = asyncio.get_event_loop().run_until_complete(_ask())
            except RuntimeError:
                text = asyncio.run(_ask())
        except Exception as exc:
            # موديل بيرفض أو الشبكة بتقع: مش معناها «مفيش آية»، معناها نكمّل بالمحلي.
            log.warning('resolve_groq_err err=%s', exc.__class__.__name__)
            return 'none', False, []
        raw_text = (text or "").strip()
        start = raw_text.find("{")
        end = raw_text.rfind("}")
        if start < 0 or end <= start:
            return "none", False, []
        try:
            obj = _json.loads(raw_text[start:end + 1])
        except Exception:
            return "none", False, []
        if not isinstance(obj, dict):
            return "none", False, []
        status = str(obj.get("status") or "none")
        if status not in ("match", "none"):
            return "none", False, []
        items = obj.get("ranges")
        if not isinstance(items, list) or not items:
            return "none", False, []
        matches = []
        for it in items[:MAX_RANGES]:
            if not isinstance(it, dict):
                return "none", False, []
            f = str(it.get("from", "")).strip()
            t = str(it.get("to", "")).strip()
            matches.append({"from": f, "to": t})
        if not validate_matches(matches, self.index):
            # نطاق واحد بايظ = الرد كله مرفوض، ومفيش أي نص بيوصل للتطبيق.
            return "none", False, []
        # التطبيق بيقرا «سورة:آية» أرقام: بنحوّل أي اسم سورة كتبه الموديل.
        canonical = []
        for item in matches:
            p_from = _parse_ref(item["from"], self.index)
            p_to = _parse_ref(item["to"], self.index)
            canonical.append({"from": "%d:%d" % p_from, "to": "%d:%d" % p_to})
        confirm = bool(obj.get("confirm"))
        return "match", confirm, canonical

    def _lookup_concepts(self, raw):
        if self.concepts is None:
            return False, "none", False, []
        item = None
        matched = self.concepts.match(raw)
        if matched:
            item = matched[0]
        else:
            subjects = self.concepts.subjects(raw)
            if len(subjects) == 1:
                item = subjects[0]
        if not item:
            return False, "none", False, []
        refs = []
        for v in item.get("verses") or []:
            p = _parse_ref(v.get("ref", ""))
            if p:
                refs.append(p)
        for t in item.get("tafsir_map") or []:
            p = _parse_ref(t.get("ref", ""))
            if p:
                refs.append(p)
        if not refs:
            return False, "none", False, []
        ranges = _pack_verses(refs, self.index)
        if not ranges:
            return False, "none", False, []
        return True, "match", False, ranges

    def _lookup_lexical(self, raw):
        from .retrieval import _tokens

        toks = _tokens(raw)
        if not toks:
            return "none", False, []
        rows = self.retriever.search(raw, k=MAX_RANGES, min_hits=2)
        if not rows:
            return "none", False, []

        # قوة التطابق: كام كلمة من كلمات السؤال موجودة في الآية.
        # حد الثقة: كلمتين على الأقل، وما يقلّش عن نص كلمات السؤال، وبحد أقصى
        # نتيجتين. الآية اللي بتشترك في كلمة واحدة بس بتتساب: خمس آيات غلط
        # أسوأ من «تقصد أي آية؟»، لأن التطبيق بيعرض تفسيرها كأنها الجواب.
        q_set = set(toks)
        need = 1 if len(q_set) == 1 else max(2, (len(q_set) + 1) // 2)
        scored = []
        for row in rows:
            s, a = int(row["surah"]), int(row["ayah"])
            r_toks = set(_tokens(row.get("text") or ""))
            if self.quran is not None and getattr(self.quran, "ready", False):
                r_toks |= self.quran._verse_words.get((s, a), set())
            overlap = len(q_set & r_toks)
            if overlap >= need:
                scored.append((overlap, s, a))

        if not scored:
            return "none", False, []
        scored.sort(key=lambda c: -c[0])
        best = scored[0][0]
        top = [c for c in scored if c[0] == best][:2]
        ranges = _pack_verses([(s, a) for _o, s, a in top], self.index)
        confirm = len(ranges) == 1 and len(q_set) <= 2
        return "match", confirm, ranges

    def _local_first(self, raw):
        """سؤال قصير، أو فيه رقم/مرجع، أو ضرب لقب سورة: المحلي الأول.

        الأسئلة دي المحلي بيحسمها غالبًا، والسؤال للموديل بيضيف ١.٥ ثانية على
        الفاضي.
        """
        norm = normalize(raw)
        words = [w for w in norm.split(" ") if w]
        if len(words) <= 5:
            return True
        if any(ch.isdigit() for ch in norm):
            return True
        if _EXPLICIT_REF.search(raw or ""):
            return True
        return bool(self.index.find(raw))

    def _local_lookup(self, raw):
        """المفاهيم، وبعدها البحث المعجمي. (found, status, confirm, matches)."""
        found_c, st_c, cf_c, cand_c = self._lookup_concepts(raw)
        if found_c:
            return True, st_c, cf_c, cand_c
        if self._is_vague(raw):
            return False, "vague", False, []
        st_l, cf_l, cand_l = self._lookup_lexical(raw)
        return st_l == "match" and bool(cand_l), st_l, cf_l, cand_l

    def _is_vague(self, raw):
        norm = normalize(raw)
        if not norm:
            return True
        if chat_mod.strip_greeting(raw) == "":
            return True
        from .retrieval import _tokens
        if not _tokens(raw) and not _EXPLICIT_REF.search(raw or "") and len(norm) < 4:
            return True
        # جملة كلها كلمات استفهام أو طلب عام من غير موضوع
        if not _tokens(raw) and not any(ch.isdigit() for ch in norm):
            return True
        return False

    def resolve(self, request_id, query):
        started = time.time()
        raw = (query or "").strip()
        qfp = query_fingerprint(raw)
        qchars, qwords = query_counts(raw)
        status = "none"
        confirm = False
        matches = []
        try:
            if _is_unsupported_language(raw):
                status = "unsupported"
            elif self._is_ruling(raw):
                status = "ruling"
            else:
                found, st, cf, cand = self._lookup_reference(raw)
                if found:
                    status, confirm, matches = st, cf, cand
                else:
                    local_done = False
                    if self._local_first(raw):
                        _f, status, confirm, matches = self._local_lookup(raw)
                        local_done = True
                        if matches and len(matches) > 1:
                            # نطاقات كتير من البحث المعجمي = تخمين واسع، مش جواب.
                            # بنسيب الموديل يحاول، ولو مردّش يبقى «مفيش».
                            status, confirm, matches = "none", False, []
                    if not matches and status != "vague" and self.client is not None:
                        st_g, cf_g, cand_g = self._groq_ranges(raw, self.client, self.model)
                        if st_g == "match" and cand_g:
                            status, confirm, matches = st_g, cf_g, cand_g
                    if not local_done and not matches:
                        _f, status, confirm, matches = self._local_lookup(raw)
                        if matches and len(matches) > 1:
                            status, confirm, matches = "none", False, []

            if matches and not validate_matches(matches, self.index):
                status = "none"
                confirm = False
                matches = []
        except Exception as exc:
            log.warning("resolve_err qfp=%s qchars=%d qwords=%d err=%s",
                        qfp, qchars, qwords, exc.__class__.__name__)
            status = "none"
            confirm = False
            matches = []

        elapsed_ms = (time.time() - started) * 1000.0
        log.info("resolve qfp=%s qchars=%d qwords=%d status=%s confirm=%s ranges=%d ms=%.1f",
                 qfp, qchars, qwords, status, confirm, len(matches), elapsed_ms)
        return {
            "request_id": request_id,
            "status": status,
            "confirm": confirm,
            "matches": matches,
        }

