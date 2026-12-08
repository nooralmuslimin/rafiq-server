"""أسماء السور بالحروف اللاتينية اللي الناس بتكتبها على كيبورد إنجليزي.

`normalize()` بيشيل الحروف اللاتينية كلها، فسؤال زي «tafsir surat al-ikhlas»
كان بيوصل للسيرفر مطبَّع فاضي، والسورة ما بتتعرفش، والرد يبقى «مش واضح لي أي
سورة تقصد». الطبقة دي بتملا الفجوة من غير شبكة ومن غير موديل ومن غير أي
مكتبة جديدة.

إزاي بنطابق:
- المطابقة على حدود الكلمات بس، بعد تحويل النص لحروف صغيرة وشيل التشكيل
  اللاتيني: «nas» جوه «nasty» مش بتطابق حاجة، لأن «nasty» كلمة واحدة.
- كل اسم سورة عنده أشكاله الشائعة (ال التعريف موجودة أو مش موجودة، الحرف
  المضاعف، dh/kh/th، q/k، الهاء الأخيرة، الهمزة اللي بتتكتب ' أو تتشال).
- الاسم لازم يبقى هو كل النص اللاتيني في السؤال (سؤال زي «al-ikhlas» لوحده)،
  أو يبقى معاه كلمة دالة (surah / surat / tafsir / explain / meaning ...).
  غير كده السؤال بيتسيب للمسار العادي: «I love you» مش سورة.
- أسماء بتتصادم مع كلمات إنجليزي شائعة (sad, tin, nas, nun, rum, rad, ala)
  مش بتتقبل لوحدها من غير «ال» ولا كلمة دالة، عشان «I feel sad» مايبقاش
  تفسير سورة ص.
"""
import re
import unicodedata

# كل سورة بأشكال كتابتها الشائعة. الترتيب هو ترتيب المصحف: أول ١١٤ عنصر.
BASE = (
    ("al-fatiha", "fatiha", "fatihah", "al-fatihah", "fateha"),
    ("al-baqara", "baqara", "baqarah", "al-baqarah", "bakara", "baqra"),
    ("al-imran", "aal-imran", "imran", "al-imraan", "aal imran", "al imran"),
    ("an-nisa", "nisa", "nisaa", "an-nisaa", "al-nisa"),
    ("al-maida", "maida", "maidah", "al-maidah", "ma'idah"),
    ("al-anam", "anam", "al-an'am", "an'am"),
    ("al-araf", "araf", "al-a'raf", "a'raf"),
    ("al-anfal", "anfal", "anfaal"),
    ("at-tawba", "tawba", "tawbah", "at-tawbah", "al-tawba", "baraah", "baraa"),
    ("yunus", "younus", "younis"),
    ("hud",),
    ("yusuf", "yousuf", "youssef", "yousef", "yousif"),
    ("ar-rad", "rad", "raad", "ar-raad"),
    ("ibrahim", "ebrahim", "ibraheem"),
    ("al-hijr", "hijr"),
    ("an-nahl", "nahl", "al-nahl"),
    ("al-isra", "isra", "al-israa", "israa", "bani-israel", "bani-israil"),
    ("al-kahf", "kahf", "alkahf", "al-kahaf"),
    ("maryam", "mariam", "maryem", "marium"),
    ("ta-ha", "taha", "ta ha", "taa-ha"),
    ("al-anbiya", "anbiya", "ambiya", "al-anbiyaa", "anbiyaa"),
    ("al-hajj", "hajj", "al-haj"),
    ("al-muminun", "muminun", "muminoon", "al-muminoon", "mu'minun"),
    ("an-nur", "nur", "noor", "al-nur"),
    ("al-furqan", "furqan", "al-furqaan"),
    ("ash-shuara", "shuara", "shu'ara", "shuaraa", "ash-shu'ara"),
    ("an-naml", "naml"),
    ("al-qasas", "qasas"),
    ("al-ankabut", "ankabut", "ankaboot"),
    ("ar-rum", "rum"),
    ("luqman", "lukman", "lokman"),
    ("as-sajda", "sajda", "sajdah", "as-sajdah", "al-sajda"),
    ("al-ahzab", "ahzab", "ahzaab"),
    ("saba", "sabaa", "saba'"),
    ("fatir", "faatir", "fater"),
    ("yasin", "ya-sin", "yaseen", "yaaseen", "ya seen"),
    ("as-saffat", "saffat", "saffaat"),
    ("sad", "saad", "suad"),
    ("az-zumar", "zumar"),
    ("ghafir", "ghaafir", "gafir"),
    ("fussilat", "fussilet", "fusilat"),
    ("ash-shura", "shura", "shuraa", "al-shura"),
    ("az-zukhruf", "zukhruf"),
    ("ad-dukhan", "dukhan", "dukhaan"),
    ("al-jathiya", "jathiya", "jathiyah", "al-jathiyah"),
    ("al-ahqaf", "ahqaf", "ahqaaf"),
    ("muhammad", "mohammad", "mohammed", "muhammed", "mohamed"),
    ("al-fath", "fath"),
    ("al-hujurat", "hujurat", "hujraat"),
    ("qaf", "qaaf"),
    ("adh-dhariyat", "dhariyat", "zariyat", "dhariyaat"),
    ("at-tur", "tur"),
    ("an-najm", "najm", "najam"),
    ("al-qamar", "qamar", "qamr"),
    ("ar-rahman", "rahman", "rahmaan", "al-rahman"),
    ("al-waqia", "waqia", "waqi'ah", "al-waqiah", "waqiah", "waqea"),
    ("al-hadid", "hadid", "hadeed"),
    ("al-mujadila", "mujadila", "mujadilah", "mujadala"),
    ("al-hashr", "hashr", "hashar"),
    ("al-mumtahana", "mumtahana", "mumtahanah", "mumtahina"),
    ("as-saff", "saff", "saf"),
    ("al-jumua", "jumua", "jumuah", "jum'ah", "al-jumuah", "juma"),
    ("al-munafiqun", "munafiqun", "munafiqoon", "munafiqeen"),
    ("at-taghabun", "taghabun", "taghaabun"),
    ("at-talaq", "talaq", "talaaq", "talak"),
    ("at-tahrim", "tahrim", "tahreem"),
    ("al-mulk", "mulk", "tabarak", "tabaaruk"),
    ("al-qalam", "qalam", "qalm", "nun"),
    ("al-haqqa", "haqqa", "haqqah", "al-haqqah", "hakka"),
    ("al-maarij", "maarij", "ma'arij", "al-ma'arij"),
    ("nuh", "nooh"),
    ("al-jinn", "jinn", "jinns"),
    ("al-muzzammil", "muzzammil", "muzammil"),
    ("al-muddaththir", "muddaththir", "mudathir", "al-mudathir", "mudaththir"),
    ("al-qiyama", "qiyama", "qiyamah", "al-qiyamah", "qiyaama"),
    ("al-insan", "insan", "insaan", "ad-dahr", "dahr"),
    ("al-mursalat", "mursalat", "mursalaat"),
    ("an-naba", "naba", "an-nabaa", "naba'", "amma"),
    ("an-naziat", "naziat", "nazi'at", "naziaat"),
    ("abasa", "abas", "abassa"),
    ("at-takwir", "takwir", "takweer"),
    ("al-infitar", "infitar", "infitaar"),
    ("al-mutaffifin", "mutaffifin", "mutafifeen", "mutaffifeen"),
    ("al-inshiqaq", "inshiqaq", "inshiqaaq"),
    ("al-buruj", "buruj", "burooj"),
    ("at-tariq", "tariq", "taariq", "tareq"),
    ("al-ala", "ala", "a'la", "al-a'la", "alaa"),
    ("al-ghashiya", "ghashiya", "ghashiyah", "ghashia"),
    ("al-fajr", "fajr", "fajar"),
    ("al-balad", "balad"),
    ("ash-shams", "shams"),
    ("al-layl", "layl", "lail", "al-lail"),
    ("ad-duha", "duha", "duhaa", "ad-dhuha", "dhuha"),
    ("ash-sharh", "sharh", "inshirah", "al-inshirah"),
    ("at-tin", "tin"),
    ("al-alaq", "alaq"),
    ("al-qadr", "qadr", "qadar"),
    ("al-bayyina", "bayyina", "bayyinah", "bayyena"),
    ("az-zalzala", "zalzala", "zalzalah", "zilzal", "az-zalzalah"),
    ("al-adiyat", "adiyat", "aadiyat", "adiyaat"),
    ("al-qaria", "qaria", "qari'ah", "al-qariah", "qariah", "qareaa"),
    ("at-takathur", "takathur", "takasur", "takaathur"),
    ("al-asr", "asr"),
    ("al-humaza", "humaza", "humazah"),
    ("al-fil", "fil"),
    ("quraysh", "quraish", "kuraish", "qureish"),
    ("al-maun", "maun", "ma'un", "al-ma'un"),
    ("al-kawthar", "kawthar", "kausar", "kauther"),
    ("al-kafirun", "kafirun", "kafiroon", "kafireen"),
    ("an-nasr", "nasr"),
    ("al-masad", "masad", "lahab", "al-lahab", "tabbat", "tabat"),
    ("al-ikhlas", "ikhlas", "ikhlaas", "al-ikhlaas", "tawhid", "tawheed",
     "towhid", "al-tawhid", "iklas"),
    ("al-falaq", "falaq"),
    ("an-nas", "nas", "naas", "annas"),
)

# أدوات التعريف بكل صورها. بنستخدمها في توليد الشكل بالـ«ال» وفي عزل
# الاسم المجرد وقت الحماية من الكلمات الإنجليزية.
ARTICLES = ("ash", "ath", "adh", "ass", "al", "el", "an", "en", "ar", "er",
            "as", "es", "at", "et", "az", "ad")

# بديل كل أداة تعريف: الناس بتكتب «el-ikhlas» و«al-ikhlas»، و«an-nas»
# و«en-nas». بنولّد الاتنين من بعض.
ARTICLE_PAIRS = {"al": "el", "el": "al", "an": "en", "en": "an",
                 "ar": "er", "er": "ar", "as": "es", "es": "as",
                 "at": "et", "et": "at", "ath": "eth", "adh": "edh",
                 "ash": "esh", "ass": "ess", "az": "ez", "ad": "ed"}

# كلمات دالة: لو موجودة في السؤال يبقى الاسم جزء من سؤال عن سورة/تفسير، مش
# كلمة عابرة جوه جملة إنجليزي.
LATIN_CUES = frozenset("""
surah sura surat surahs suras surats soorat soorah sourat sourate soura
chapter chapters tafsir tafseer tafser interpretation explain explanation
explainer meaning meanings translate translation english quran koran quraan
verses verse ayah ayahs aya ayat read reading recite recitation story stories
about info information
""".split())

# كلمات دالة قوية: بتسمّي المصحف أو السورة نفسها. الأسماء الملتبسة (sad, tin,
# nas ...) محتاجة واحدة من دول، مش فعل عام زي «read»، عشان «i read that nas is
# a word» ما يتحولش لتفسير سورة الناس.
STRONG_CUES = frozenset("""
surah sura surat surahs suras surats soorat soorah sourat sourate soura
chapter chapters tafsir tafseer tafser quran koran quraan verses verse ayah
ayahs aya ayat
""".split())

# أسماء سورة بتتصادم مع كلمات إنجليزي عادية. لو الاسم جاي لوحده من غير «ال»
# ومن غير كلمة دالة، مش بنعتبره سورة: «I feel sad» مش طلب تفسير سورة ص.
AMBIGUOUS_BARE = frozenset({"sad", "tin", "nas", "nun", "rum", "rad", "ala"})

_MIN_KEY = 3          # مفيش مطابقة لأقل من ٣ حروف: «ص» و«ق» مش أسماء نطابقها
_MAX_SPAN = 3         # أطول اسم = ٣ كلمات («bani israel»، «ash shuara»)


def _fold_marks(text):
    """حروف صغيرة ومن غير تشكيل لاتيني: Fâtiha -> fatiha."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


def tokens(text):
    """كلمات لاتينية صغيرة بس. العربي والأرقام مش بتدخل هنا."""
    folded = _fold_marks(text)
    # «yasin's virtue» -> «yasin virtue»: الملكية ما تمنعش المطابقة.
    folded = folded.replace("'s", " ").replace("\u2019s", " ")
    return re.findall(r"[a-z]+", folded)


def _plain(raw):
    return re.sub(r"[^a-z]", "", _fold_marks(raw))


# أقل طول لشكل تهجئة مولَّد. الأشكال القصيرة اللي بنكتبها بإيدينا في BASE
# مسموحة بأي طول، لكن التوليد الآلي تحت ٥ حروف بينتج كلام مالوش لازمة
# («fath» -> «fat»، «sharh» -> «shar»، «ash-shura» -> «sura») وده بيتصادم
# مع كلمات إنجليزي عادية.
_MIN_GENERATED = 5


def _variants(key):
    """صور التهجئة المولَّدة لمفتاح واحد (المفتاح نفسه دايمًا موجود)."""
    out = set()
    no_vowel_double = re.sub(r"([aeiou])\1+", r"\1", key)
    out.add(no_vowel_double)
    out.add(re.sub(r"([b-df-hj-np-tv-z])\1+", r"\1", key))
    folded = key
    for a, b in (("dh", "d"), ("kh", "k"), ("th", "t"), ("gh", "g")):
        folded = folded.replace(a, b)
    out.add(folded)
    out.add(re.sub(r"([aeiou])\1+", r"\1", folded))
    out.add(re.sub(r"([b-df-hj-np-tv-z])\1+", r"\1", folded))
    # الهاء الأخيرة: fatihah -> fatiha، baqarah -> baqara
    for item in list(out):
        if item.endswith("h"):
            out.add(item[:-1])
    out.discard(key)
    return {k for k in out if len(k) >= _MIN_GENERATED}


def _build():
    """يبني جدول المفاتيح. بيرجّع (index, dropped).

    المفاتيح اللي بتطابق أكتر من سورة بتتشال خالص: اسم غامض بين سورتين
    أسوأ من إننا نسأل المستخدم يوضّح.
    """
    index = {}
    dropped = {}
    for surah, spellings in enumerate(BASE, 1):
        for raw in spellings:
            key = _plain(raw)
            if not key:
                continue
            keys = {key} | _variants(key)
            # صور الـ«ال»: al-ikhlas / el-ikhlas / alikhlas
            for item in list(keys):
                art = next((a for a in ARTICLES
                            if item.startswith(a) and len(item) > len(a) + 2), None)
                if art:
                    other = ARTICLE_PAIRS.get(art)
                    if other:
                        keys.add(other + item[len(art):])
                else:
                    for lead in ("al", "el"):
                        keys.add(lead + item)
            for item in keys:
                if len(item) < _MIN_KEY:
                    continue
                prev = index.get(item)
                if prev is None:
                    index[item] = surah
                elif prev != surah:
                    dropped.setdefault(item, {prev})
                    dropped[item].add(surah)
    for item in dropped:
        index.pop(item, None)
    return index, dropped


INDEX, DROPPED = _build()


def _core(key):
    """الاسم من غير «ال» لو الشكل من غير «ال» معروف لوحده."""
    for art in ARTICLES:
        if key.startswith(art) and len(key) > len(art) + 2:
            rest = key[len(art):]
            if rest in INDEX:
                return rest
    return key


def _accepted(toks, start, size):
    """هل نقبل المطابقة دي كسورة؟"""
    span = "".join(toks[start:start + size])
    bare = size == len(toks)
    core = _core(span)
    if core in AMBIGUOUS_BARE and core == span:
        # اسم ملتبس مع كلمة إنجليزي، ومفيش «ال» تحدد إنه اسم سورة: محتاج
        # كلمة دالة قوية.
        return any(t in STRONG_CUES for t in toks)
    if bare:
        return True
    return any(t in LATIN_CUES for t in toks)


def find(query):
    """يرجّع (surah, [سور إضافية], None) أو None. نفس شكل SurahIndex.find."""
    toks = tokens(query)
    if not toks:
        return None
    hits = {}
    for start in range(len(toks)):
        # الطول محدود بالكلمات الباقية فعلاً: من غير الحد ده آخر كلمة في
        # السؤال بتتحسب كأنها كلمتين أو تلاتة، فـ«who was muhammad» تبقى
        # مطابقة كاملة لسورة محمد.
        for size in range(1, min(_MAX_SPAN, len(toks) - start) + 1):
            span = "".join(toks[start:start + size])
            if len(span) < _MIN_KEY:
                continue
            surah = INDEX.get(span)
            if surah is None:
                continue
            hits.setdefault(size, []).append((start, surah))
    if not hits:
        return None
    for size in sorted(hits, reverse=True):
        found = hits[size]
        surahs = {s for _start, s in found}
        if len(surahs) > 1:
            # أكتر من سورة في نفس السؤال بنفس الطول: مش بنخمّن.
            return None
        start = found[0][0]
        if not _accepted(toks, start, size):
            continue
        return found[0][1], [], None
    return None
