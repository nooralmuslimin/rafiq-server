"""بناء ملف المفاهيم: تعريف من مصدر، آيات بعلاقتها، وموضع تفسيري لكل مفهوم.

القاعدة الحاكمة: مفيش تعريف من عندنا. التعريف يا إما لفظ من كتاب غريب
القرآن بنصه وموضعه، يا إما جملة من التفسير الميسر بتقول معنى الكلمة (مش
بتذكرها بس)، وبنحط موضعها. المفهوم اللي مفيش له واحد من الاتنين بيتسجل من
غير تعريف، والرد عليه بيبقى موضوعي (آيات + تفسير) أو رفض لو مفيش حاجة.

المصدر الخارجي الوحيد: تفريغات «الموسوعة القرآنية» (quranpedia.net) لموضوعات
القرآن ولغريب القرآن، ورخصتها تسمح بالاستعمال داخل التطبيقات من غير شرط ذكر
المصدر، وبنحط سطر الإسناد ونسخة التفريغ في رأس الملف برضه.

التشغيل:
    python tools/build_concepts.py [--qp /path/to/dumps] [--out data/concepts.json]
"""
import argparse
import json
import os
import re
import sys
import gzip

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from rafiq.concepts import fingerprint  # noqa: E402  (نفس البصمة اللي بيراجعها الرد)

# ---------------------------------------------------------------- التطبيع

# الألف الخنجرية (\u0670) بتتحوّل «ا» مش تتشال: «ٱلْقِيَٰمَة» بترسم كده، ولو
# شيلناها تبقى «القيمه» وما تلاقيش «القيامة».
DIAC = re.compile(r"[\u064B-\u0652\u0653-\u0655\u06D6-\u06ED\u0640]")


def norm(text):
    """تطبيع للمقارنة بس: نشيل التشكيل ونوحّد الألف والياء والتاء المربوطة.

    الهمزة المستقلة بتتشال كمان: الرسم العثماني بيكتب «الءاخرة»، والكلمة
    المطبَّعة لازم تساوي «الاخرة» عشان تلاقيها.
    """
    s = DIAC.sub("", (text or "").replace("\u0670", "ا")).replace("ٱ", "ا").replace("\u0621", "")
    s = re.sub(r"[إأآا]", "ا", s)
    return s.replace("ى", "ي").replace("ة", "ه")


# صيغ الكلمة في النص: البادئات واللواحق اللي بتتلزق بالأصل.
WORD_PREFIXES = ("", "ال", "و", "ف", "ب", "ك", "ل", "س",
                 "وال", "بال", "فال", "كال", "لل", "ولل", "وبال", "فبال")
# اللواحق المقبولة: صيغ إعراب/جمع، مش ضمائر زي «نا» لأنها بتخلي «ورعنا»
# (من راعنا) تتحسب ورع.
WORD_SUFFIXES = ("", "ه", "ها", "هم", "هن", "كم", "ي", "ك",
                 "ات", "ين", "ون", "ان", "وا")

# كلمات اتطابقت بالصيغ دي وطلع منها معنى تاني، اتفحصت واحدة واحدة:
# «الرءيا» رؤيا مش رياء، «ورعنا» من راعنا، «بشرا» بشارة مش شر، «صدقة» مال مش صدق،
# «بالعدوة» جانب الوادي مش عداوة، «سربا» و«سرجا» و«سموت» مش من الجذور دي.
EXCLUDE_TOKENS = {
    "الرياء": ("رءيا", "رءياك", "رءياه", "للرءيا", "ورءيا", "بريا", "سريا",
               "سمرا", "فريا", "مراء", "ٱلرءيا", "الرءيا", "ءالرءيا"),
    "البر": ("براء", "براءة", "فبرأه", "برءاء"),
    "الجزاء": ("جزءا", "جزء", "جزءان"),
    "الورع": ("ورعنا",),
    "العداوة": ("سعدوا", "بٱلعدوة", "عدوة", "ٱلعدوة"),
    "الربا": ("سربا",),
    "الرجاء": ("سرجا",),
    "الشر": ("بشرا", "بشر", "ٱلشرك", "ٱلشركي"),
    "الصدق": ("بصدقة", "صدقة", "صدقات", "صدقتكم"),
    "الموت": ("سموت",),
}


def norm_tok(text):
    """تطبيع التوكنز في النص: بيفرّق «أ» عن «إ».

    «أيمانكم» (الحلف) و«إيمانكم» (التصديق) بيتكتبوا بنفس الحروف بعد التطبيع
    العادي، فبنحتفظ بهمزة الألف هنا، وصيغ الكلمة بتتولد بالصيغتين.
    """
    s = DIAC.sub("", (text or "").replace("\u0670", "ا")).replace("ٱ", "ا")
    s = s.replace("\u0621", "").replace("آ", "ا")
    return s.replace("ى", "ي").replace("ة", "ه")


def alef_variants(key):
    """الصيغ اللي بيفرق بينها همزة الألف: «ايمان» و«إيمان» و«أيمان»."""
    if "ا" not in key:
        return {key}
    return {key, key.replace("ا", "إ"), key.replace("ا", "أ")}


def word_forms(key):
    """كل صيغ الكلمة اللي بنقبلها في نص القرآن.

    الكلمة بتيجي في الرسم العثماني بصيغة تانية: «الصلاة» مكتوبة «الصلوة»،
    فبنولّد صيغة «وه» كمان. والكلمات القصيرة (أقل من ٣ حروف) ما بنطابقهاش
    خالص عشان ما نلمّش كل كلمة فيها الحروف دي.
    """
    key = (key or "").strip()
    if len(key) < 3:
        return set()
    variants = {key}
    if key.endswith("اه"):
        # «الصلاة» بترسم «الصلوة»، وبعد ما الألف الخنجرية بقت «ا» بترسم
        # «الصلواه»، فبنولّد الصيغتين.
        variants.add(key[:-2] + "وه")
        variants.add(key[:-2] + "واه")
    if key.endswith("ه") and len(key) > 3:
        variants.add(key[:-1] + "وه")
        variants.add(key[:-1] + "واه")
    forms = set()
    for v in variants:
        for spelled in alef_variants(v):
            for pre in WORD_PREFIXES:
                for suf in WORD_SUFFIXES:
                    forms.add(pre + spelled + suf)
    return forms


QURAN_MARKS = re.compile(r"[\u06D6-\u06ED\u0670\u0653-\u0655\u0640]")


def is_imperative(raw_text, form):
    """صيغة الأمر بعلامتها في النص العثماني، مش بمطابقة الحروف بس.

    «اتَّقُوا» أمر، و«اتَّقَوْا» فعل ماضي — نفس الحروف بالظبط بعد شيل التشكيل.
    فبنشوف الحركة: الأمر بضمة قبل الواو أو سكون في الآخر، والماضي بفتحة.
    """
    for tok in (raw_text or "").split():
        bare_tok = QURAN_MARKS.sub("", tok)
        if norm(bare_tok) != form:
            continue
        if "َوْ" in bare_tok:
            continue
        if "ُو" in bare_tok or bare_tok.endswith("ْ"):
            return True
    return False


def tokens(text):
    return [norm(w) for w in re.split(r"\s+", (text or "").strip()) if w]


def bare(name):
    n = norm(name)
    return n[2:] if n.startswith("ال") else n


# ------------------------------------------------------- قائمة المفاهيم

# (الاسم، أسماء بديلة، صيغ الأمر) — الصيغ دي بتخلّي العلاقة «أمر» مبنية على
# إن الآية نفسها بتأمر بالمفهوم، مش على تخمين.
CONCEPTS = [
    ("التقوى", ["تقوى", "المتقين", "المتقون", "اتقوا"], ["اتقوا", "اتق", "فاتقوا"]),
    ("الصبر", ["صبر", "الصابرين", "صابرين", "اصبروا"], ["اصبر", "اصبروا", "اصطبر"]),
    ("الإحسان", ["احسان", "المحسنين", "محسنين", "أحسنوا"], ["أحسن", "أحسنوا", "احسنوا"]),
    ("العدل", ["عدل", "بالعدل", "عدلا"], ["اعدلوا", "اعدل"]),
    ("القسط", ["قسط", "المقسطين", "أقسطوا"], ["أقسطوا"]),
    ("التوبة", ["توبة", "تابوا", "يتوبون"], ["توبوا"]),
    ("الشكر", ["شكر", "الشاكرين", "شاكرين", "اشكروا"], ["اشكر", "اشكروا"]),
    ("التوكل", ["توكل", "يتوكل", "المتوكلين", "متوكل"], ["توكل", "فتوكل"]),
    ("الإخلاص", ["اخلاص", "مخلصين", "المخلصين", "مخلصا"], []),
    ("الرياء", ["رياء", "يراءون", "مراء"], []),
    ("اليقين", ["يقين", "أيقنوا", "الموقنين", "موقنين"], []),
    ("الحياء", ["حياء", "يستحيون", "تستحي", "يستحي"], []),
    ("الغفلة", ["غفلة", "الغافلين", "غافلون", "غافلين"], []),
    ("الاستغفار", ["استغفار", "استغفروا", "يستغفرون"], ["استغفر", "استغفروا"]),
    ("الرضا", ["رضا", "راضية", "يرضون", "مرضية"], []),
    ("الخشوع", ["خشوع", "الخاشعين", "خاشعين"], []),
    ("الزهد", ["زهد", "زاهدين"], []),
    ("الورع", ["ورع"], []),
    ("البر", ["بر", "البار", "برا"], []),
    ("العلم", ["علم", "العلماء", "يعلمون", "علماء"], []),
    ("الحكمة", ["حكمة", "بالحكمة", "الحكمة"], []),
    ("الرحمة", ["رحمة", "رحمة", "برحمته", "رحمته"], []),
    ("الصدق", ["صدق", "الصادقين", "صادقين", "صدقوا"], []),
    ("الأمانة", ["أمانة", "الأمانات", "أماناتهم", "امانة"], []),
    ("الجهل", ["جهل", "الجاهلين", "جاهلون", "بجهالة"], []),
    ("النفاق", ["نفاق", "المنافقين", "نافقوا", "منافقين"], []),
    ("الشرك", ["شرك", "مشركين", "أشركوا", "يشركون"], []),
    ("الإيمان", ["إيمان", "المؤمنين", "آمنوا", "يؤمنون"], ["آمنوا", "امنوا"]),
    ("الظلم", ["ظلم", "الظالمين", "يظلمون", "ظلموا"], []),
    ("الغيبة", ["غيبة", "يغتب", "اغتب"], []),
    ("الكذب", ["كذب", "الكاذبين", "يكذبون", "كاذبين"], []),
    ("الصلاة", ["صلاة", "الصلوات", "الصلاه"], ["أقيموا", "اقيموا", "أقم"]),
    ("الزكاة", ["زكاة", "الزكاه", "زكوات"], ["آتوا", "اتوا"]),
    ("الصيام", ["صيام", "الصائمين", "صائمين"], ["صوموا"]),
    ("الحج", ["حج", "الحج", "حجا"], ["حج"]),
    ("الجهاد", ["جهاد", "جاهدوا", "المجاهدين", "جاهد"], ["جاهدوا", "جاهد"]),
    ("الهجرة", ["هجرة", "هاجروا", "المهاجرين"], []),
    ("الدعاء", ["دعاء", "ادعوا", "الداع", "يدعون", "دعوة"], ["ادعوا", "ادع", "ادعوني"]),
    ("الذكر", ["يذكرون", "اذكروا", "الذاكرين", "الاذكار"], ["اذكروا", "اذكر"]),
    ("القرآن", ["قرآن", "القران", "الكتاب"], []),
    ("التوحيد", ["توحيد", "يوحد", "يوحدون"], []),
    ("الإسراف", ["إسراف", "مسرفين", "أسرفوا"], []),
    ("البخل", ["بخل", "الباخلين", "يبخلون", "بخلا"], []),
    ("الكرم", ["كرم", "كريم", "الكرم"], []),
    ("الحسد", ["حسد", "يحسدون", "حسدا"], []),
    ("الغضب", ["غضب", "يغضبون", "غاضبون", "غضبوا"], []),
    ("الحلم", ["حلم", "حليم", "الحلم"], []),
    ("العفو", ["عفو", "يعفون", "عفا"], ["اعف", "واعف"]),
    ("الصفح", ["صفح", "الصافحين", "فاصفح"], ["فاصفح", "اصفح"]),
    ("الوفاء", ["وفاء", "يوفون", "أوفوا"], ["أوفوا", "اوفوا"]),
    ("العهد", ["عهد", "بعهدهم", "العهود", "عهودهم"], []),
    ("الصدقة", ["صدقة", "الصدقات", "تصدقوا", "صدقات"], ["تصدقوا"]),
    ("الإنفاق", ["إنفاق", "ينفقون", "أنفقوا", "انفاق"], ["أنفقوا", "انفقوا"]),
    ("الربا", ["ربا", "الربا"], []),
    ("الشورى", ["شورى", "شاورهم"], ["شاور", "وشاورهم"]),
    ("العداوة", ["عداوة", "أعداء", "عدو", "عدوا"], []),
    ("الصلح", ["صلح", "أصلحوا", "الصلح"], ["أصلحوا", "اصلحوا"]),
    ("الإصلاح", ["إصلاح", "المصلحين", "أصلح", "اصلاح"], []),
    ("الفساد", ["فساد", "المفسدين", "تفسدوا", "مفسدين"], []),
    ("الطاعة", ["طاعة", "أطيعوا", "يطيعون"], ["أطيعوا", "اطيعوا"]),
    ("المعصية", ["معصية", "عصى", "يعصون", "عصيت", "عصوا"], []),
    ("الذنب", ["ذنب", "ذنوب", "ذنوبهم", "ذنبا"], []),
    ("الكفر", ["كفر", "الكافرين", "كفروا", "كافرين"], []),
    ("النفس", ["نفس", "أنفسهم", "الأنفس", "نفوسكم"], []),
    ("الهوى", ["هوى", "أهواء", "أهوائهم", "هواه"], []),
    ("العقل", ["عقل", "يعقلون", "تعقلون", "عقولهم"], []),
    ("القلب", ["قلب", "القلوب", "قلوبهم", "بقلوبهم"], []),
    ("اللسان", ["لسان", "ألسنتهم", "اللسان", "لسانك"], []),
    ("السمع", ["سمع", "السمع", "أسماعهم", "اسمع"], []),
    ("البصر", ["بصر", "الأبصار", "أبصارهم", "بصيرا"], []),
    ("الرجاء", ["رجاء", "يرجون", "يرجو", "ترجون"], []),
    ("الخوف", ["خوف", "يخافون", "خافوا", "تخافون"], ["خافوا", "واخشوا"]),
    ("الحزن", ["حزن", "يحزنون", "حزنا", "تحزن"], ["لا تحزن", "لاتحزن"]),
    ("الفرح", ["فرح", "يفرحون", "فرحوا", "تفرح"], []),
    ("الطمأنينة", ["طمأنينة", "تطمئن", "مطمئنة", "طمانينة"], []),
    ("السكينة", ["سكينة", "السكينة"], []),
    ("الأمن", ["أمن", "آمنين", "أمنا", "امن"], []),
    ("الخير", ["خير", "الخيرات", "خيرا", "الخير"], []),
    ("الشر", ["شر", "الشر", "شرا"], []),
    ("الدنيا", ["الدنيا", "الحياة الدنيا", "دنيا"], []),
    ("الآخرة", ["الآخرة", "الدار الآخرة", "الاخرة"], []),
    ("البعث", ["بعث", "يبعث", "البعث", "بعثنا"], []),
    ("الحساب", ["حساب", "يحاسب", "الحساب", "حسابهم"], []),
    ("الجزاء", ["جزاء", "يجزي", "الجزاء", "جزاءهم"], []),
    ("الثواب", ["ثواب", "الثواب", "ثوابا"], []),
    ("العقاب", ["عقاب", "يعاقب", "العقاب", "عقابا"], []),
    ("الجنة", ["جنة", "الجنات", "جنتين", "جنات"], []),
    ("النار", ["نار", "جهنم", "النار", "النيران"], []),
    ("المعروف", ["معروف", "بالمعروف", "المعروف"], []),
    ("المنكر", ["منكر", "المنكر", "ينكرون", "منكرا"], []),
    ("الشهادة", ["شهادة", "شهداء", "يشهدون", "شهيدا"], []),
    ("الولاية", ["ولاية", "ولي", "أولياء", "وليهم"], []),
    ("البركة", ["بركة", "مبارك", "باركنا", "مباركا"], []),
    ("الشفاء", ["شفاء", "يشف", "شفاءا"], []),
    ("الفتنة", ["فتنة", "فتن", "يفتنون", "فتنتهم"], []),
    ("الصلاح", ["صلاح", "صالحين", "الصالحات", "صالحا"], []),
    ("الموت", ["موت", "يموتون", "الموت", "ميتا"], []),
    ("القيامة", ["قيامة", "القيامة", "القيامه"], []),
    ("التسبيح", ["تسبيح", "سبحان", "يسبحون", "سبح"], ["سبح", "سبحوا"]),
    ("الإيثار", ["إيثار", "يؤثرون", "أثر"], []),
]

# كتب غريب القرآن: بنفضّل اللي لفظه أقرب للتعريف المباشر.
BOOK_PRIORITY = {1424: 0, 491: 1, 208: 2, 327: 3}

ATTRIBUTION = (
    "الموضوعات ومواضع الآيات وغريب الألفاظ مأخوذة من تفريغات «الموسوعة "
    "القرآنية» quranpedia.net (مركز أصول)، وهي مرخَّصة للاستعمال داخل "
    "التطبيقات؛ الملف ده مش نسخة قابلة للتنزيل من بياناتهم، وبيتحدَّث مع "
    "كل نسخة جديدة من تفريغاتهم."
)


def load_json(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


DEF_MARKERS = ("هو ", "هي ", "الذي ", "التي ", "المراد", "معنى ", "معناه", "اسم ",
               "مصدر", "جمعه", "جمع ", "مفرد", "مأخوذ", "مشتق", "أصله", "اصله")
CONTEXT_CUES = ("في هذه", "هنا", "الآية", "المعنى المراد", "أي في")


def looks_like_definition(meaning):
    """هل اللفظ اللي في كتاب الغريب تعريف عام للكلمة، ولا معناها في الموضع بس؟

    كتب الغريب بتفسّر الكلمة في الآية اللي هي فيها، وده مش تعريف عام: «عدلٌ»
    في 2:48 معناها الفدية، ومش معنى العدل. عشان كده بنقبل بس اللفظ اللي
    بيبدأ بصيغة تعريف، وبنرفض أي حاجة شكلها شرح موضعي.
    """
    text = (meaning or "").strip()
    if not text or len(text) > 140:
        return False
    if any(cue in text for cue in CONTEXT_CUES):
        return False
    return text.startswith(DEF_MARKERS)


def find_definition(name, glosses, tafsir):
    """تعريف من مصدر: لفظ غريب بصيغة تعريف، أو جملة تفسير بتقول المعنى صريح.

    بيرجع (definition, unreviewed_glosses). مفيش أي نص من عندنا.
    """
    keys = {norm(name), bare(name)}
    exact = []
    for key in keys:
        exact.extend(glosses.get(key, []))
    exact.sort(key=lambda r: (BOOK_PRIORITY.get(r["book_id"], 9), len(r["meaning"])))
    for row in exact:
        if not looks_like_definition(row["meaning"]):
            continue
        return {
            "kind": "gloss",
            "text": row["meaning"].strip(),
            "phrase": row["phrase"],
            "source": {
                "book_id": row["book_id"],
                "book": row["book"],
                "author": row["author"],
                "locator": "%d:%d" % tuple(row["ref"]),
            },
        }, exact

    # جملة تفسير بتقول المعنى صريح: «التقوى: …» وبعدها صيغة تعريف.
    for ref, text in sorted(tafsir.items()):
        flat, idx = norm_index(text)
        for form in keys:
            m = re.search(r"(?<![\w])%s\s*[:：]\s*" % re.escape(form), flat)
            if not m:
                continue
            start = idx[m.end()] if m.end() < len(idx) else idx[m.start()]
            tail = text[start:start + 200]
            clause = re.split(r"(?<=[.؟!])\s", tail)[0].strip()
            if not (12 <= len(clause) <= 180) or clause not in text:
                continue
            if clause.startswith("يا") or not clause.startswith(DEF_MARKERS):
                continue
            return {
                "kind": "tafsir_context",
                "text": clause,
                "source": {"book_id": None, "book": "التفسير الميسر",
                           "author": None, "locator": "%d:%d" % ref},
            }, exact
    return None, exact


def norm_index(text):
    """تطبيع مع خريطة رجوع لمكان الحرف في النص الأصلي، عشان الاقتباس يفضل حرفي."""
    out = []
    idx = []
    for i, ch in enumerate(text or ""):
        if DIAC.match(ch):
            continue
        if ch == "ٱ":
            ch = "ا"
        elif ch in "إأآ":
            ch = "ا"
        elif ch == "ى":
            ch = "ي"
        elif ch == "ة":
            ch = "ه"
        out.append(ch)
        idx.append(i)
    return "".join(out), idx


def norm_keep(text):
    """نفس التطبيع بس محافظ على المسافات وعلامات الترقيم للمطابقة بالموقع."""
    s = DIAC.sub("", text or "").replace("ٱ", "ا")
    s = re.sub(r"[إأآا]", "ا", s)
    return s.replace("ى", "ي").replace("ة", "ه")


def apply_review(cid, auto, candidates, review):
    """التعريف مايتنشرش غير بعد مراجعة مسجّلة، ومختوم ببصمة.

    المراجع بيسجّل في data/concept_review.json رقم المرشّح اللي اختاره، واسمه،
    والتاريخ. النص نفسه بيتسحب من المرشّح الأصلي وقت البناء (مش من ملف
    المراجعة)، والبصمة بتتختم على النص + رقم المرشّح، والرد بيرفض أي تعريف
    بصمته مش مطابقة. يعني ملف مراجعة بنص حر مايقدرش يتخطى فحص الإسناد.
    """
    entry = (review or {}).get(cid)
    if not isinstance(entry, dict):
        return None
    reviewer = (entry.get("reviewer") or "").strip()
    date = (entry.get("date") or "").strip()
    if not reviewer or not re.match(r"^\d{4}-\d{2}-\d{2}$", date):
        print("concept_review_ignored id=%s reason=no_reviewer_or_date" % cid)
        return None
    pool = []
    if auto:
        pool.append({"kind": auto["kind"], "text": auto["text"],
                     "phrase": auto.get("phrase"), "source": auto["source"]})
    for row in candidates:
        pool.append({"kind": "gloss", "text": row["meaning"].strip(),
                     "phrase": row["phrase"],
                     "source": {"book_id": row["book_id"], "book": row["book"],
                                "author": row["author"],
                                "locator": "%d:%d" % tuple(row["ref"])}})
    idx = entry.get("candidate")
    if not isinstance(idx, int) or isinstance(idx, bool) or not (0 <= idx < len(pool)):
        print("concept_review_ignored id=%s reason=bad_candidate" % cid)
        return None
    chosen = dict(pool[idx])
    src = chosen.get("source") or {}
    if not (chosen.get("text") or "").strip() or not src.get("book") or not src.get("locator"):
        print("concept_review_ignored id=%s reason=no_source" % cid)
        return None
    chosen["reviewed_by"] = reviewer
    chosen["reviewed_on"] = date
    chosen["candidate"] = idx
    chosen["fingerprint"] = fingerprint(chosen["text"], idx)
    return chosen


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qp", default=os.environ.get("QP_DIR", "/tmp/qp"))
    ap.add_argument("--out", default=os.path.join(HERE, "data", "concepts.json"))
    args = ap.parse_args()

    quran = load_json(os.path.join(HERE, "quran.json"))
    tafsir_rows = load_json(os.path.join(HERE, "tafsir_muyassar.json"))
    tafsir = {(r["surah"], r["ayah"]): r.get("text") or "" for r in tafsir_rows}

    review_path = os.path.join(HERE, "data", "concept_review.json")
    review = {}
    if os.path.exists(review_path):
        review = load_json(review_path).get("concepts") or {}

    topics_index = load_json(os.path.join(args.qp, "topics-index.json.gz"))
    meanings = load_json(os.path.join(args.qp, "meanings.json.gz"))

    topics = topics_index["data"]
    topic_by_name = {}
    for t in topics:
        topic_by_name.setdefault(norm(t["name"]), []).append(t)

    # فهرس الآيات: كلمة مطبَّعة -> [(سورة، آية)]
    verse_index = {}
    verse_text = {}
    verse_raw = {}
    for s in quran:
        for i, text in enumerate(s["a"], 1):
            verse_text[(s["n"], i)] = text
            verse_raw[(s["n"], i)] = {DIAC.sub("", w.replace("\u0670", "")) for w in tokens(text)}
            for tok in {norm_tok(w) for w in tokens(text)}:
                verse_index.setdefault(tok, []).append((s["n"], i))

    # فهرس غريب القرآن: اللفظ المطبَّع -> صفوف فيها الكتاب والموضع والمعنى
    glosses = {}
    books_used = {}
    for row in meanings["data"]:
        for m in row.get("meanings") or []:
            info = m.get("book_info") or {}
            for wd in m.get("words") or []:
                meaning = (wd.get("meaning") or "").strip()
                if not meaning:
                    continue
                key = norm(wd.get("text") or "")
                glosses.setdefault(key, []).append({
                    "book_id": info.get("id"),
                    "book": info.get("name"),
                    "author": info.get("author"),
                    "phrase": wd.get("text"),
                    "meaning": meaning,
                    "ref": (row["surah"], row["ayah"]),
                })
                if info.get("id"):
                    books_used[info["id"]] = {"book": info.get("name"),
                                              "author": info.get("author")}

    out = []
    stats = {"total": 0, "level1": 0, "level2": 0, "level3": 0,
             "gloss": 0, "tafsir_context": 0,
             "relations": {}, "with_verses": 0}
    for name, aliases, imperatives in CONCEPTS:
        keys = [name] + list(aliases)
        norm_keys = {norm(name), bare(name)} | {norm(a) for a in aliases}
        imp = {norm(i) for i in imperatives}

        # آيات: نص القرآن اللي بنشحنه هو اللي بيقرر إن للكلمة مواضع، بصيغ
        # الكلمة (بادئة/لاحقة/رسم عثماني). فهرس الموضوعات إثراء بس: بيضيف
        # مواضع علاقتها موضوعية، ومايقررش لوحده إن المفهوم مالوش آيات.
        text_refs = set()
        excluded = set(EXCLUDE_TOKENS.get(name) or ())
        for key in norm_keys:
            for form in word_forms(key):
                for pos in verse_index.get(form, ()):
                    if excluded and (verse_raw.get(pos) or set()) & excluded:
                        continue
                    text_refs.add(pos)
        refs = {pos: "mentioned" for pos in sorted(text_refs)}
        for t in topic_by_name.get(norm(name), []):
            for pos in (t.get("ayahs") or "").split(","):
                pos = pos.strip()
                if ":" in pos:
                    s, a = pos.split(":", 1)
                    if s.isdigit() and a.isdigit():
                        refs.setdefault((int(s), int(a)), "thematic")
        # مواضع النص الأول، وبعدها مواضع الفهرس، وفي الآخر ترتيب المصحف.
        ordered = sorted(refs, key=lambda pos: (refs[pos] != "mentioned", pos))[:15]
        ordered = sorted(ordered)

        auto, candidates = find_definition(name, glosses, tafsir)
        definition = apply_review(norm(name).replace(" ", "_"), auto, candidates, review)

        verses = []
        for pos in ordered:
            text = verse_text.get(pos, "")
            toks = set(tokens(text))
            # العلاقة «موضوعية» بس لحد ما حد يراجعها. جرّبنا نستنتج «أمر» من
            # صيغة الفعل، وطلع غلط في حوالي خُمس الحالات: «اتَّقُوا» أمر
            # و«اتَّقَوْا» ماضي، و«أَحْسِنُوا» ماضي و«أَحْسِنُوا» أمر، ونفس
            # الحروف بعد شيل التشكيل. العلاقة الغلط ادعاء غلط، فبنفضل
            # «thematic» ونسيب التصنيف لمراجعة.
            relation = refs.get(pos) or "thematic"
            if definition and definition["source"].get("locator") == "%d:%d" % pos:
                relation = "defines"
            verses.append({"ref": "%d:%d" % pos, "relation": relation})
            stats["relations"][relation] = stats["relations"].get(relation, 0) + 1

        # خريطة التفسير: جملة حرفية من التفسير على آية من آيات المفهوم نفسها.
        # مش أول آية في المصحف فيها الكلمة: التفسير بيشرح الآية اللي بنعرضها،
        # وإلا يبقى بيشرح سياق تاني.
        own_refs = {"%d:%d" % pos for pos in ordered}
        tafsir_map = []
        for (s, a), text in sorted(tafsir.items()):
            if len(tafsir_map) >= 3:
                break
            ref = "%d:%d" % (s, a)
            if ref not in own_refs:
                continue
            nt = norm_keep(text)
            for key in norm_keys:
                if re.search(r"(?<![\w])%s(?![\w])" % re.escape(key), nt):
                    sentence = re.split(r"(?<=[.؟!])\s", text)
                    hit = next((x for x in sentence if key in norm_keep(x)), text)
                    tafsir_map.append({"ref": ref, "span": hit.strip()[:300]})
                    break

        if candidates:
            stats["with_candidates"] = stats.get("with_candidates", 0) + 1
        if definition:
            level = 1
            stats["level1"] += 1
            stats[definition["kind"]] = stats.get(definition["kind"], 0) + 1
        elif verses or tafsir_map:
            level = 2
            stats["level2"] += 1
        else:
            level = 3
            stats["level3"] += 1
        if verses:
            stats["with_verses"] += 1
        if tafsir_map:
            stats["with_span"] = stats.get("with_span", 0) + 1
        if text_refs:
            stats["with_text_verses"] = stats.get("with_text_verses", 0) + 1

        out.append({
            "id": norm(name).replace(" ", "_"),
            "name": name,
            "aliases": aliases,
            "scope": "تعريف لفظي من مصدر، وليس حكمًا شرعيًا.",
            "level": level,
            "definition": definition,
            "definition_candidates": [
                {"phrase": r["phrase"], "meaning": r["meaning"],
                 "book": r["book"], "author": r["author"],
                 "book_id": r["book_id"],
                 "locator": "%d:%d" % tuple(r["ref"])}
                for r in candidates[:5]],
            "verses": verses,
            "tafsir_map": tafsir_map,
        })
        stats["total"] += 1

    doc = {
        "license": {
            "attribution": ATTRIBUTION,
            "source": "https://quranpedia.net",
            "dumps": {
                "topics-index": topics_index["license"].get("version"),
                "meanings": meanings["license"].get("version"),
            },
            "books": books_used,
            "note": "أرقام الكتب مسجّلة عشان أي قائمة سحب من الموسوعة تتنفّذ عندنا.",
            "verses": {
                "source": "quran.json (نص القرآن اللي بنشحنه)",
                "rule": "وجود الكلمة بصيغها (بادئة/لاحقة/رسم عثماني)، "
                        "وفهرس موضوعات الموسوعة إثراء للعلاقة الموضوعية بس",
            },
            "tafsir": {"book": "التفسير الميسر", "provenance": "unverified"},
        },
        "schema": "concepts/v1",
        "concepts": out,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    print("wrote", args.out, "concepts", len(out))


if __name__ == "__main__":
    sys.exit(main())
