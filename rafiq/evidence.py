"""تغطية السؤال على مستوى الأجزاء، والتحقق على مستوى الجملة.

الفكرة: الرد مش بياخد درجة تشابه واحدة. السؤال بيتقسم أجزاء، كل جزء بياخد
حالة (مدعوم/جزئي/غير موجود/غامض)، وكل جملة في رد الموديل لازم تلاقي مقطع
حرفي في دليل مسترجع، وإلا تتعامل كجملة غير مدعومة وتتشال.

كل دليل ليه id ثابت (المصدر:الموضع) وهاش على نصه، فالرد بيقدر يشاور على
الأدلة اللي استخدمها فعلاً، والمراجعة بعدين تقدر تتأكد إن النص ما اتغيرش.
"""
import hashlib
import re

from .core import normalize
from .retrieval import CUE_WORDS, STOPWORDS

SUPPORTED = "SUPPORTED"
PARTIAL = "PARTIAL"
NOT_FOUND = "NOT_FOUND"
AMBIGUOUS = "AMBIGUOUS"

# نسبة كلمات الجزء اللي لازم تتلاقى في دليل واحد عشان نعتبره مغطّى.
PART_SUPPORT_RATIO = 0.5
# نسبة كلمات الجملة اللي لازم تتلاقى في الدليل عشان نعتبر الجملة مدعومة.
MIN_CLAIM_RATIO = 0.45
# أقل عدد كلمات متصلة لازم تتطابق حرفيًا (المقطع الدال).
MIN_SPAN_TOKENS = 3

SENTENCE_SPLIT = re.compile(r"(?<=[.!؟?؛\n])\s+")
# أدوات ربط بتفصل أجزاء السؤال: «تفسير كذا وفضل كذا»
CONNECTOR_RE = re.compile(r"\s+(?:و|ثم|كمان|كذلك|أيضا|ايضا|بعدين|وبعدين)\s+")
# أدوات استفهام لو اتكررت في نفس الرسالة بتدل على أكتر من سؤال.
QUESTION_WORDS = ("ايه", "إيه", "مين", "كام", "كم", "ليه", "لماذا", "ازاي", "إزاي",
                  "هل", "فين", "امتى", "إمتى")


def words(text):
    """[(كلمة مطبعة, الكلمة زي ما هي)] — المقطع الدال بيتعرض من الأصل."""
    out = []
    for raw in (text or "").split():
        norm = normalize(raw)
        if norm:
            out.append((norm, raw))
    return out


def bare(token):
    """الكلمة من غير «ال»: «الاخلاص» و«اخلاص» نفس الكلمة في المقارنة."""
    if token.startswith("ال") and len(token) > 4:
        return token[2:]
    return token


def content_tokens(text):
    """كلمات السؤال المعتبرة: من غير أدوات و«ال»."""
    out = set()
    for norm, _raw in words(text):
        for piece in norm.split(" "):
            if len(piece) < 3 or piece in STOPWORDS or piece in CUE_WORDS:
                continue
            out.add(bare(piece))
    return out


def passage_hash(text):
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()[:12]


def make_evidence(source, ref, text, rank=0, extra=None):
    """دليل واحد: id ثابت، هاش على النص، وكلماته المطبعة."""
    item = {
        "id": "%s:%s" % (source, ref),
        "source": source,
        "ref": ref,
        "rank": int(rank),
        "hash": passage_hash(text),
        "text": (text or "").strip(),
        "tokens": [n for n, _r in words(text)],
    }
    # المقارنة على الكلمات من غير «ال»، والمقطع المتصل على نفس الشكل.
    item["bare"] = [bare(n) for n in item["tokens"]]
    item["token_set"] = set(item["bare"])
    if extra:
        item.update(extra)
    return item


def from_rows(rows, source="tafsir", start_rank=0):
    out = []
    for i, row in enumerate(rows or []):
        text = row.get("text") or ""
        if not text.strip():
            continue
        ref = "%s:%s" % (row.get("surah"), row.get("ayah"))
        out.append(make_evidence(source, ref, text, start_rank + i,
                                 {"surah": row.get("surah"), "ayah": row.get("ayah")}))
    return out


def public(evidence):
    """الشكل اللي بيرجع في الرد: من غير نص الدليل كامل."""
    return [{"id": e["id"], "source": e["source"], "ref": e["ref"],
             "rank": e["rank"], "hash": e["hash"]} for e in evidence]


def split_question(query):
    """أجزاء السؤال: فاصل، أو «و»/«ثم» بتبدأ جزء جديد، أو سؤالين في رسالة.

    الجزء اللي مالوش كلمتين معتبرتين بيترجع للجزء اللي قبله، عشان «وسورة»
    وسط الجملة ما تبقاش جزء لوحده.
    """
    text = (query or "").strip()
    if not text:
        return []
    raw = []
    for piece in re.split(r"[،,؛;؟?\n]+", text):
        for chunk in re.split(r"\s+(?:و|ثم|كمان|كذلك|أيضا|ايضا|بعدين|وبعدين)\s+", piece):
            for sub in re.split(r"\s+و(?=\S)", chunk):
                sub = sub.strip()
                if sub:
                    raw.append(sub)
    # سؤالين في رسالة واحدة من غير فاصل: «تفسير كذا ايه فضل كذا»
    expanded = []
    for chunk in raw:
        padded = " " + chunk + " "
        marks = [m.start() for m in re.finditer(
            r"\s(?:%s)\s" % "|".join(QUESTION_WORDS), padded)]
        if len(marks) > 1:
            start = 0
            for end in marks[1:] + [len(padded)]:
                part = padded[start:end].strip()
                if part:
                    expanded.append(part)
                start = end
        else:
            expanded.append(chunk)
    keep = []
    for part in expanded:
        if len(content_tokens(part)) >= 2 or not keep:
            keep.append(part)
        else:
            keep[-1] = (keep[-1] + " " + part).strip()
    keep = [p for p in keep if content_tokens(p)]
    return keep or ([text] if content_tokens(text) else [])


def classify_parts(parts, evidence):
    """حالة كل جزء من السؤال على الأدلة المسترجعة."""
    result = []
    for part in parts:
        toks = content_tokens(part)
        entry = {"part": part, "tokens": len(toks), "evidence": [], "ratio": 0.0}
        if len(toks) < 2:
            entry["status"] = AMBIGUOUS
            result.append(entry)
            continue
        scored = []
        for ev in evidence:
            matched = toks & ev["token_set"]
            if not matched:
                continue
            scored.append((len(matched) / float(len(toks)), len(matched), ev))
        if not scored:
            entry["status"] = NOT_FOUND
            result.append(entry)
            continue
        scored.sort(key=lambda t: (-t[0], -t[1], t[2]["rank"]))
        best_ratio, best_hits, best_ev = scored[0]
        entry["ratio"] = round(best_ratio, 3)
        entry["evidence"] = [best_ev["id"]]
        # تعادل بين مصدرين مختلفين بنفس الدرجة: مش هنختار واحد بالعافية.
        tied = [s for s in scored[1:]
                if abs(s[0] - best_ratio) < 0.05 and s[2]["source"] != best_ev["source"]
                and s[0] >= PART_SUPPORT_RATIO]
        if tied:
            entry["status"] = AMBIGUOUS
            entry["evidence"] = [best_ev["id"], tied[0][2]["id"]]
        elif best_ratio >= PART_SUPPORT_RATIO and best_hits >= 2:
            entry["status"] = SUPPORTED
        else:
            entry["status"] = PARTIAL
        result.append(entry)
    return result


def _longest_span(claim_tokens, passage_tokens):
    """أطول مقطع متصل من كلمات الجملة موجود حرفيًا في الدليل.

    بيرجّع (طول المقطع, بداية في الجملة, بداية في الدليل).
    """
    best = (0, 0, 0)
    if not claim_tokens or not passage_tokens:
        return best
    positions = {}
    for j, tok in enumerate(passage_tokens):
        positions.setdefault(tok, []).append(j)
    for i, tok in enumerate(claim_tokens):
        for j in positions.get(tok, ()):
            k = 0
            while (i + k < len(claim_tokens) and j + k < len(passage_tokens)
                   and claim_tokens[i + k] == passage_tokens[j + k]):
                k += 1
            if k > best[0]:
                best = (k, i, j)
    return best


def verify_claim(claim, evidence, min_ratio=MIN_CLAIM_RATIO, min_span=MIN_SPAN_TOKENS):
    """جملة واحدة ضد الأدلة: مدعومة بمقطع حرفي، أو غير مدعومة.

    المقطع نفسه هو اللي بيرجع في span، مش مجرد «أيوه/لأ».
    """
    claim_words = words(claim)
    toks = content_tokens(claim)
    out = {"text": (claim or "").strip(), "status": "unsupported",
           "evidence_id": None, "span": "", "ratio": 0.0, "reason": "no_evidence"}
    if not claim_words:
        return out
    if not toks:
        # جملة كلها أدوات (زي «وده كلام واضح»): مفيش ادعاء ديني يتأكد، بتتشال.
        out["reason"] = "no_content_tokens"
        return out
    if not evidence:
        out["reason"] = "empty_evidence"
        return out
    best = None
    for ev in evidence:
        matched = toks & ev["token_set"]
        ratio = len(matched) / float(len(toks))
        span_len, _ci, pi = _longest_span([bare(n) for n, _r in claim_words], ev["bare"])
        if best is None or (ratio, span_len) > (best[0], best[1]):
            best = (ratio, span_len, ev, pi)
    ratio, span_len, ev, pi = best
    out["ratio"] = round(ratio, 3)
    out["evidence_id"] = ev["id"]
    if span_len:
        ev_words = words(ev["text"])
        out["span"] = " ".join(raw for _n, raw in ev_words[pi:pi + span_len])
    # أي رقم في الجملة لازم يكون في الدليل نفسه، وإلا يبقى الرقم مخترع.
    digits = {d for d in re.findall(r"\d+", normalize(claim))}
    ev_digits = set(re.findall(r"\d+", normalize(ev["text"])))
    ev_digits |= set(re.findall(r"\d+", normalize(str(ev.get("ref") or ""))))
    if digits - ev_digits:
        out["reason"] = "unsupported_number"
        return out
    if ratio >= min_ratio and span_len >= min_span:
        out["status"] = "supported"
        out["reason"] = "span_match"
    else:
        out["reason"] = "no_span" if ratio < min_ratio else "span_too_short"
    return out


def split_claims(text):
    return [p.strip() for p in SENTENCE_SPLIT.split(text or "") if p.strip()]


def validate_answer(text, evidence, min_chars=25):
    """كل جملة في الرد لازم دليل. الجملة اللي مالها دليل بتتشال.

    القرار: accept (كله مدعوم)، strip (اتشال جزء)، reject (مفيش حاجة تستاهل).
    """
    claims = []
    kept = []
    failures = []
    for sentence in split_claims(text):
        verdict = verify_claim(sentence, evidence)
        if verdict["status"] != "supported" and normalize("التطبيق") in normalize(sentence):
            # جملة عن التطبيق نفسه (الشاشة بتعرض كذا) مش ادعاء ديني،
            # ومحتواها من التطبيق مش من المصدر، فبتعدي كجملة تعريفية.
            verdict["status"] = "meta"
            verdict["reason"] = "app_meta"
        claims.append(verdict)
        if verdict["status"] in ("supported", "meta"):
            kept.append(sentence)
        else:
            failures.append({"text": sentence[:120], "reason": verdict["reason"],
                             "ratio": verdict["ratio"]})
    kept_text = " ".join(kept).strip()
    supported = [c for c in claims if c["status"] == "supported"]
    if claims and not supported:
        # مفيش ولا جملة مدعومة: الجمل التعريفية لوحدها مش إجابة.
        return {"claims": claims, "kept_text": kept_text, "failures": failures,
                "decision": "reject", "reason": "no_supported_claim"}
    if not claims:
        decision = "reject"
        reason = "no_claims"
    elif not failures:
        decision = "accept"
        reason = "all_claims_supported"
    elif len(kept_text) >= min_chars:
        decision = "strip"
        reason = "unsupported_claims_removed"
    else:
        decision = "reject"
        reason = "no_supported_claim"
    return {"claims": claims, "kept_text": kept_text, "failures": failures,
            "decision": decision, "reason": reason}


_CITATION_RE = re.compile(
    r"سور[ةه]\s+(?P<name>[^\s،,.]+)(?:\s*،?\s*الآي[ةه]\s*(?P<ayah>\d+))?")


def citations_in(text, index):
    """المواضع اللي الرد بيشاور عليها بالنص: (سورة, آية أو None)."""
    names = {}
    for i, name in enumerate(getattr(index, "names", []) or []):
        names[normalize(name)] = i + 1
    out = []
    for m in _CITATION_RE.finditer(normalize(text)):
        surah = names.get(m.group("name"))
        if not surah:
            continue
        ayah = int(m.group("ayah")) if m.group("ayah") else None
        item = (surah, ayah)
        if item not in out:
            out.append(item)
    return out


def check_citations(text, evidence, index):
    """كل إشارة لموضع لازم تكون من الأدلة اللي اتجابت فعلاً.

    الموضع اللي مش مسترجع = استشهاد بمصدر مش عندنا، وده مرفوض.
    """
    allowed = set()
    for ev in evidence:
        if ev.get("surah") and ev.get("ayah"):
            allowed.add((ev["surah"], ev["ayah"]))
    bad = []
    for surah, ayah in citations_in(text, index):
        if (surah, ayah) in allowed:
            continue
        if ayah is None and any(s == surah for s, _a in allowed):
            continue
        bad.append({"surah": surah, "ayah": ayah})
    return bad
