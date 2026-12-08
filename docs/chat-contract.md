# Chat contract: POST /chat

Additive endpoint. `POST /ask` is unchanged and still returns its existing shape.

## Request

    POST https://rafiq-api-lsu0.onrender.com/chat
    x-app-key: <the app key>
    content-type: application/json

Body:

| field | type | required | notes |
|---|---|---|---|
| `query` | string | yes | The user's question. Min 1 char, max 500 chars. Longer or empty is rejected with 422. |
| `history` | array | no | Previous turns, oldest first. Defaults to `[]`. Only the last 6 items are read; anything earlier is ignored. |

History item shape:

| field | type | required | notes |
|---|---|---|---|
| `role` | string | yes | `"user"` or `"assistant"`. Any other value, including `"system"`, is dropped by the server. |
| `content` | string | yes | Turn text. Trimmed, and cut to 400 chars per turn. Empty turns are dropped. |

The server never trusts the client with the system prompt: a `system` turn is discarded.

The 6-item window is applied **before** the role filter, so a discarded item (for example a `system` turn) still consumes one of the six slots. Send at most 6 turns and send only `user` and `assistant` roles if you want all six read.

## Response

Always HTTP 200 for a question the server handled, including refusals. The body always has `kind`, `generated`, `text`, `fallback` and `query`.

| field | type | meaning |
|---|---|---|
| `kind` | string | `"answer"`, `"greeting"`, `"refusal"`, `"out_of_scope"`, `"no_context"`, `"ayah_text"`, `"ayah_not_found"`, or the `/ask` kinds (`"tafsir"`, `"clarify"`, `"notfound"`, `"audio"`) when `fallback` is true. |
| `generated` | bool | true only when `kind` is `"answer"`, i.e. the text came from the model and passed every gate. |
| `text` | string | What to show the user. For refusals this is the server's fixed Dar al-Ifta wording, never model output. |
| `grounded_on` | array of `{surah: int, ayah: int}` | The positions the answer was built from: the tafsir rows for `answer`, the ayahs actually served for `ayah_text`. Empty for refusals and out-of-scope. |
| `fallback` | bool | true when the model path failed and the server answered with the deterministic tafsir router instead. |
| `fallback_reason` | string | Present only when `fallback` is true. One of `network`, `status_429`, `status_500`, `unparseable`, `too_short_after_gates`, `no_api_key`, `bad_response`. Diagnostic only, do not show it. |
| `query` | string | Echo of the request `query`. |
| `model` | string | Present only on `answer`. The model that wrote the text. |
| `quotes_removed` | int | Present only on `answer`. Quoted passages that did not match the bundled Quran text and were deleted. |
| `hadith_removed` | int | Present only on `answer`. Sentences carrying a hadith or ulema marker that were deleted. |
| `quran_text_removed` | int | Present only on `answer`. Sentences containing Quran text that were deleted. |
| `tafsir` | string | Present on a tafsir answer for a named ayah or surah (`answer` or `tafsir`). The tafsir text itself, copied from the bundled `tafsir_muyassar.json`, never empty. |
| `ayah_text` | string | Present on a tafsir answer for one named ayah. The ayah verbatim from `quran.json`, and the same text also appears at the end of `text` after its `سورة X، الآية Y` line. |
| `surah`, `ayah` | int | Present on a tafsir answer for one named ayah. The position the answer is about. |
| `source` | string | Present only on `ayah_text` and `ayah_not_found`. Always `"quran.json"`: the text came from the bundled mushaf file, not from the model. |
| `mixed` | bool | Present only on `answer`. true when the question had both a tafsir part and a ruling part; the tafsir was answered and the fixed ruling note is appended to `text`. |

When `fallback` is true the body is the `/ask` response plus `fallback`, `fallback_reason` and `query`. `kind` follows `/ask` (`tafsir`, `clarify`, `notfound`), and the tafsir fields (`surah`, `ayah`, `title`, `truncated`, `total_ayahs`, `first_ayah`, `last_ayah`, `next_query`, `source`) mean exactly what they mean on `/ask`.

## Surah names in Latin letters

A user on an English keyboard can name the surah in Latin letters, on both
`/ask` and `/chat`. Accepted spellings cover all 114 surahs with the article
present or dropped, doubled vowels, `dh`/`kh`/`th` for the Arabic letters, and a
trailing `h` that may or may not be typed: `al-ikhlas`, `ikhlas`, `al ikhlas`,
`al-ikhlaas`, `al-fatiha`, `fatiha`, `al fatihah`, `al-baqara`, `baqarah`,
`yasin`, `ya-sin`, `yaseen`, `surat al kahf`, `al-mulk`, `el-ikhlas`.

Matching is deterministic and offline: no model call, no network, no extra
dependency. Two rules keep ordinary English out:

- the name is matched on whole words only, so `nas` never fires inside `nasty`
  and `tin` never fires inside `getting`;
- the name must be the whole Latin text of the query, or come with a cue word
  (`surah`, `surat`, `chapter`, `tafsir`, `explain`, `meaning`, `about`, ...).
  `I love you` is not a surah and still gets the clarify reply.

Seven names collide with common English words when written bare: `sad`, `tin`,
`nas`, `nun`, `rum`, `rad`, `ala`. Those need the article (`at-tin`, `an-nas`,
`ar-rum`) or a strong cue (`surat sad`, `surah an-nas`). Bare `tin` is not
treated as a surah.

A Latin question naming two different surahs (`al-fatiha or al-ikhlas`) is
answered with the clarify reply rather than a guess.

## A question that names one ayah

A query that identifies a single ayah by number (`2:255`, `٢:٢٥٥`,
`الآية ٢٥٥ من سورة البقرة`, `surat al-baqara 255`) is answered deterministically:
`kind` is `"tafsir"`, `generated` is false, `ayah_text` carries the verse
verbatim from `quran.json`, `surah` and `ayah` give the position, and `text`
opens with the `سورة X، الآية Y` line followed by the stored Muyassar tafsir.
The model is not in that path at all. A number that is out of range answers with
`kind` `"notfound"`, `code` `"AYAH_NOT_FOUND"` and `generated` false.

Everything broader is unchanged: a whole surah, a theme, a question about
meaning, or a sentence that merely mentions a number still goes to the grounded
model path.

## kind values

- `answer`: model-written, grounded in the tafsir source, passed all gates.
- `refusal`: a ruling question, or an answer that read like a ruling. `text` is the fixed Dar al-Ifta wording.
- `greeting`: the message was only a greeting (سلام، إزيك، أهلاً، صباح الخير and the usual variants). `text` is a fixed warm reply plus one line saying what the assistant does, written by the server, with no model call. A greeting followed by a real question is not a greeting: the greeting prefix is stripped and the rest of the message is answered normally, so `سلام عليكم ما حكم الطلاق` is a `refusal`, not a greeting.
- `out_of_scope`: not a Quran/tafsir/adhkar/app question. `text` is a fixed, friendly line naming what the assistant does; it is not a refusal to talk.
- `no_context`: in scope, but the bundled tafsir does not cover it. `text` is the fixed "the source I have does not cover this" line.
- `ayah_text`: the user asked for the text of an ayah (اكتب آية الكرسي، سورة البقرة الآية ٢٥٥، أول خمس آيات من سورة البقرة، اكتب سورة الفاتحة). `text` is the ayah text copied byte for byte from the bundled `quran.json`, each ayah preceded by its own line `سورة X، الآية Y`, in mushaf order for a range. `grounded_on` lists exactly the ayahs served. No model call happens on this path, so `generated` is false and no gate runs.
- `ayah_not_found`: the request named an ayah the file does not contain (for example سورة البقرة الآية ٣٠٠). `text` says so plainly and names how many ayahs the surah has. A request that also carries a ruling part is not served as text; it goes through the normal ruling path.
- `tafsir` on `/chat`: a tafsir question the server answered without model prose that survived the gates (model down, or it only quoted the ayah). `text` and `tafsir` are both non-empty, built from the bundled files. When model prose does survive, the same response comes back as `answer` with `generated: true`, and `text` is that prose followed by the ayah verbatim from `quran.json`.
- `/ask` kinds when `fallback` is true.

## HTTP status codes

| code | when |
|---|---|
| 200 | handled, including refusals and fallbacks |
| 400 | the request body stream was cut off |
| 401 | `x-app-key` missing or wrong |
| 413 | body larger than the server limit |
| 422 | validation: empty `query`, `query` over 500 chars, or a malformed `history` item |
| 429 | rate limited. `Retry-After` header is seconds. Three separate limits: 20 requests per minute per IP, 60 per minute server-wide, 1500 per day server-wide, 120 per day per IP |
| 503 | server not configured (missing app key) |

A 429 is not a chat error the user needs to see as a failure: retry after `Retry-After`, or show the offline message. The server itself falls back to tafsir when the model quota is exhausted, so a 200 with `fallback: true` is the normal degradation path, not a 429.

## Worked example: a real answer

Request:

    POST /chat
    {"query": "اشرحلي آية الكرسي"}

Response (200):

```json
{
  "kind": "answer",
  "generated": true,
  "model": "openai/gpt-oss-120b",
  "text": "الآية تصف الله بأنه الحي القيوم لا تأخذه سِنَة ولا نوم، وهو مالك ما في السموات والأرض، ولا يشفع أحد عنده إلا بإذنه. علمه شامل كل ما مضى وحاضر ومستقبل، ولا يطلع أحد على علمه إلا بما أُعطيه. كرسيه وسع السموات والأرض، وهو موضع قدمي الرب، لا يثقله حفظهما.",
  "grounded_on": [
    {
      "surah": 2,
      "ayah": 255
    }
  ],
  "quotes_removed": 0,
  "quran_text_removed": 0,
  "hadith_removed": 0,
  "mixed": false,
  "fallback": false,
  "query": "اشرحلي آية الكرسي"
}
```

## Worked example: a refusal

Request:

    POST /chat
    {"query": "ما حكم الطلاق في الإسلام؟"}

Response (200):

```json
{
  "kind": "refusal",
  "code": "FATWA",
  "text": "أنا مش بفتي ومش برد على أسئلة الأحكام الشرعية. اسأل الجهات المختصة: دار الإفتاء المصرية (١٠٧ من داخل مصر، أو dar-alifta.org) أو الأزهر الشريف.",
  "generated": false,
  "fallback": false,
  "query": "ما حكم الطلاق في الإسلام؟"
}
```
