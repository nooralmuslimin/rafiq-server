"""نوع السؤال -> قنوات الاسترجاع بترتيبها.

كل مصدر قناة لوحده: المصحف (نص حرفي)، التفسير الميسر (مرساة أو بحث)، الأذكار،
دليل التطبيق. الترتيب بيتبع نية السؤال، مش ترتيب ثابت، عشان مجموعة كبيرة
ما تاخدش كل المقاعد في كل سؤال.
"""

RULING = "ruling"
FIND_VERSE = "find_verse"
DHIKR = "dhikr"
AYAH_MEANING = "ayah_meaning"
TAFSIR_STATEMENT = "tafsir_statement"
SURAH_TOPIC = "surah_topic"
APP_HELP = "app_help"
GENERAL = "general"
CONVERSATION = "conversation"

CHANNELS = {
    FIND_VERSE: ("quran",),
    DHIKR: ("adhkar",),
    AYAH_MEANING: ("tafsir_anchor", "tafsir_search"),
    # سؤال عن سورة كاملة: المرساة بس، عشان ما نخلطش تفسير آيات من سور تانية.
    SURAH_TOPIC: ("tafsir_anchor",),
    TAFSIR_STATEMENT: ("tafsir_search", "tafsir_anchor"),
    APP_HELP: ("app",),
    RULING: ("fatwa_gate",),
    GENERAL: ("tafsir_search", "tafsir_anchor"),
    CONVERSATION: (),
}

# كل قناة ليها سقفها، فمصدر كبيرش ما يزحمش مصدر تاني.
BUDGETS = {"tafsir_anchor": 4, "tafsir_search": 4, "quran": 2, "adhkar": 2, "app": 1}


def classify(norm, has_ayah_target=False, surah_level=False, asks_tafsir=False,
             app_like=False, ruling=False, conversation=False):
    if conversation:
        return CONVERSATION
    if ruling:
        return RULING
    if app_like and not asks_tafsir:
        return APP_HELP
    if has_ayah_target and asks_tafsir:
        return AYAH_MEANING
    if surah_level:
        return SURAH_TOPIC
    if asks_tafsir:
        return TAFSIR_STATEMENT
    return GENERAL
