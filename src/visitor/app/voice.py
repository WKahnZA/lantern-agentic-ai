"""voice.py - the guide's voice (unit 69, visitor page v0.7.0, 26 Oct 2026; Alex 10:58: "this will enable a visitor to talk to the visitor
agent and then get a voice reponse, obviously in the 12 languages").

The visitor speaks a question and hears the answer. Voice is only the way in and the way out: the words the visitor said go into the
question box, the visitor may correct them, and the question then takes the SAME path as a typed one (POST /ask: the origin lock, the
rate limit, Prompt Shields, the records only, the citations, the refusals, the AI disclosure, the answer cache). No speech-to-speech
model and no Voice Live: they would answer outside the guide's checks, and Voice Live can process outside the resource's region.

- Speech to text: the browser records 16 kHz mono 16-bit WAV (visitor.js; iPhone and Android browsers included), at most 15 seconds,
  and posts it to the page (POST /voice/text); the page sends it to Azure Speech's short-audio recognition in the locale of the
  language the visitor chose beside the microphone (Speech's language detection cannot choose among twelve). The audio is never
  written to disk or to a log; only the text goes back to the visitor's box.
- Text to speech: one neural voice per language (voices.json, overridable per deployment with VOICE_TABLE). Speech is made only for an
  answer the guide produced: the page signs each answer's words when it shows them (an HMAC ticket, 24 hours, keyed from the
  deployment's ECHO_HASH_SALT, so any replica can check it), and POST /voice/speak reads only words whose ticket holds - never
  arbitrary text, so the page is not a free reading service. The audio is kept in memory for 24 hours with its words (AudioCache).
- Azure Speech on the existing Foundry resource (France Central in the demo): the page's server calls it with the visitor app's own
  identity (Entra; the role Cognitive Services Speech User on the resource). No key or token ever reaches the browser - an Entra
  token would reach the whole resource, the model deployments included.
- The switch: VOICE=on|off (off when unset). Off: no microphone, no Listen button, and both routes answer 404.
- Failure is quiet: a Speech failure or timeout gives the visitor the text answer and a short "voice not available" line; the page's
  events record each voice step's outcome (its type only - never audio or words) and its seconds.

v1.1 (26 Oct 2026, unit 71, visitor page v0.7.1; Alex on his phone, 14:19: "the answer voice starts reading slowly and missed the
start of the sentence"; "the voice should not say the automated guide AI part because it's on the page"; "pressing start, talking and
then pressing stop ... this is WAY too many clicks"): one tap to ask - listening ends by itself in the browser and the words heard are
sent at once (visitor.js); words with fewer than two letters or digits are not usable and come back as "nothing heard", never sent.
The answer is read in two clips, its first sentence (split_first) and the rest, so the first sound comes soon; the first clip begins
with a short silence (LEAD_MS, Speech's leading silence), so the phone's switch from recording to playback never clips the first word.
The AI disclosure is no longer read: it is written on every answer and the controls say the voice is an AI voice.

v1.2 (26 Oct 2026, unit 73, visitor page v0.7.2; Alex 18:19: "can the ask by voice have a language detection instead of asking me
to pick a language?"): the language is detected, not chosen. Recognition moves from the short-audio REST call (one locale) to Speech's
fast transcription API (POST /speechtotext/transcriptions:transcribe, api-version FAST_API_VERSION) on the same resource, with the
twelve locales of voices.json as its candidate locales: Speech identifies one main locale per recording (Learn, "Use the fast
transcription API": "Language identification on"). The detected language sets the question's language - the guide answers in it and
the answer is read in its voice; the page's language is the tie-break and the fallback (no locale named, or a language outside the
twelve). The request asks for nothing else: no diarization, no channels, no audio URL, no storage or logging option - Microsoft's
privacy page for Speech to text lists fast transcription among the features where Microsoft neither retains nor stores the data, and
Speech processes it in the resource's region. Not speaker identification: no voice is compared or kept. An HTTP failure of fast
transcription falls back to 71's short-audio recognition in the page's language, so the visitor still gets words (the event says
stt "short" and the failure's type). The token: the plain bearer form first (fast transcription's documented keyless form on the
resource's own address), the aad# form once on a 401 - the form that worked is kept, as for the other calls. The role is unchanged:
Cognitive Services Speech User grants SpeechServices/*/transcriptions/action, the fast transcription call's data action.

v1.3 (26 Oct 2026, unit 75, visitor page v0.7.3; Alex's dev box, 20:26: 3 of 15 fast transcriptions, all between 20:23 and 20:25,
took longer than their 10 s limit, and again on his phone at 20:44:41; a timeout did not fall back, so those visitors got "voice not
available" and no words): a slow moment never leaves a visitor without an answer. BOTH recognitions start together (recognise):
fast transcription with the twelve candidates (the language detected; at most FAST_TIMEOUT_S = 6 s, v1.2: 10) and 71's real-time
recognition in the visitor's most likely language - the first of the browser's languages (Accept-Language, which every request
carries) that is one of the twelve, else the page's (browser_first). Fast transcription's words are used whenever they come first, or
within FAST_WINDOW_S = 1.5 s after the real-time words; otherwise the real-time words go on in the likely language, and a fast
transcription error or timeout never stops the question. Each call is bounded by the wall clock, both token forms and the identity's
token included (_bounded: a call still running at its limit is left to end on its own socket timeout), so the visitor has words, or
the "voice not available" line, within max(FAST_TIMEOUT_S, STT_TIMEOUT_S) = 8 s. Both recognitions are billed (per hour of audio).
The events say which recognition was used and why (stt: fast, short_timeout, short_http_<code>, ...), the language and where it came
from, and each recognition's seconds - never the words. speak(fresh=True) reads a new clip past the cache (the voice check, so its
first sound is a fresh answer's); the clip is still kept for visitors.

v1.4 (27 Oct 2026, unit 76; Alex's dev box, 27 Oct, the voice check v1.3: the detection was late 5 times in 24 - Portuguese and
Arabic at 10:42 with the window at 1.5 s, Chinese, Korean and Arabic at 11:58 with it at 3.1 s - and those questions went on the
real-time words in the browser's language, misheard; the late languages change from run to run, so a slow request, not a slow
language): a slow detection is asked again. If fast transcription has not answered within FAST_HEDGE_S = 1.5 s (a detection in time
takes about 0.7 to 1.2 s: medians 0.69, 0.76 and 1.16 s in three runs), the same recording goes to fast transcription once more, with
the same twelve candidates; whichever request answers first is the detection and the other is ignored (urllib cannot cancel a request
in flight: it ends on its own, by the first request's limit). An error from one waits for the other. Never more than two detection
requests a question, and the second ends by the first's limit (FAST_TIMEOUT_S from the start), so the worst case stays
max(FAST_TIMEOUT_S, STT_TIMEOUT_S) = 8 s. The window's default is 3.1 s (VOICE_FAST_WINDOW_S, as set live on 27 Oct before the 11:58
check; v1.3: 1.5 s). The events say whether the detection was asked twice (asked_twice), which request answered (fast_by: first,
second, neither) and their seconds (fast_s, the first's; fast2_s, the second's from its sending). The second request is billed as
fast transcription (per hour of audio).

v1.5 (27 Oct 2026, unit 77; Alex's dev box, 27 Oct, the voice check v1.4, two rounds of the twelve languages: at 13:16, with v1.4's
defaults, the detection was asked twice 5 times in 24, the second request answered first 0 times and 4 of 24 fell back; at 13:24, with
no second request and the detection given the visitor's whole 8 s - VOICE_FAST_HEDGE_S=0, VOICE_FAST_TIMEOUT_S=8 and
VOICE_FAST_WINDOW_S=8, set live at about 13:20 - 22 of 24 were detected, 23 of 24 recognised, 1 of 24 fell back, and the whole loop
took 4.03 s at the median): those values are the defaults. FAST_TIMEOUT_S 8 s, FAST_WINDOW_S 8 s, FAST_HEDGE_S 0 - the second request
off; v1.4's code stays and a setting turns it on. The worst case stays max(FAST_TIMEOUT_S, STT_TIMEOUT_S) = 8 s. VOICE_FAST_TRANSCRIPTION
(on by default; the production templates set it from their regions table): off in a region that does not offer fast transcription -
the real-time recognition alone, in the page's language, nothing detected; the event says stt "short_off" and /health's recognition
line says so.

v1.6: every clip the guide reads aloud is marked
as AI-generated in its own metadata, so the mark travels with the file (mark_audio): an MP3 begins with an ID3v2.4 tag whose TXXX
frame "DigitalSourceType" holds the IPTC digital source type http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia
and whose COMM frame says so in plain words; a WAV (the voice check's) gains a LIST/INFO chunk before its data chunk, ICMT holding the
same term and ISFT the voice service. The clip is marked once, when Speech returns it, so a clip from the cache carries the same mark;
the sound is unchanged. A layout the code does not recognise is returned unmarked rather than broken (the tests cover both formats).

Settings: VOICE (on|off), SPEECH_ENDPOINT (the resource's own address, https://<name>.cognitiveservices.azure.com - required where the
resource sits behind a private endpoint, as in the production templates) or SPEECH_REGION (the regional Speech endpoints), SPEECH_RESOURCE_ID
(the resource's ARM id, for the Entra token's "aad#<id>#<token>" form), VOICE_TABLE (JSON overrides of voices.json), AZURE_CLIENT_ID
(the identity, as for the guide); VOICE_FAST_TIMEOUT_S, VOICE_FAST_WINDOW_S and VOICE_FAST_HEDGE_S (v1.4: the detection's limit, its
window and when it is asked again - v1.5: 8, 8 and 0 s by default, the second request off; v1.4: 6, 3.1 and 1.5 s);
VOICE_FAST_TRANSCRIPTION (v1.5: on, the default, or off - the real-time recognition alone, in the page's language).
"""
import base64, hashlib, hmac, json, os, queue, re, struct, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from collections import OrderedDict
from xml.sax.saxutils import escape as _xml

VERSION = "voice-v1.6-2026-10-27"      # v1.6 (unit 81): every clip read aloud carries the AI Act's machine-readable mark in its own metadata - MP3 an ID3v2.4 tag (TXXX DigitalSourceType: the IPTC term "trainedAlgorithmicMedia"; COMM a plain note), WAV a LIST/INFO chunk before its data (ICMT the same term); the sound itself unchanged
# v1.5 line kept: VERSION = "voice-v1.5-2026-10-27"      # v1.5 (unit 77): the defaults as live since 27 Oct 13:20 - the detection 8 s, the window 8 s, the second request off; VOICE_FAST_TRANSCRIPTION
# v1.4 line kept: VERSION = "voice-v1.4-2026-10-27"
# v1.3 line kept: VERSION = "voice-v1.3-2026-10-26"
# v1.2 line kept: VERSION = "voice-v1.2-2026-10-26"
# v1.1 line kept: VERSION = "voice-v1.1-2026-10-26"
# v1.0 line kept: VERSION = "voice-v1.0-2026-10-26"
HERE = os.path.dirname(os.path.abspath(__file__))
LANGS = ["fr", "en", "es", "de", "it", "pt", "nl", "zh", "ja", "ko", "ar", "ru"]
MAX_SECONDS = 15.0
RATE = 16000                             # Speech's short-audio input: audio/wav; codecs=audio/pcm; samplerate=16000
TOLERANCE_S = 0.1                        # the browser stops at 15.0 s; a header's rounding is not a refusal
MAX_AUDIO_BYTES = 44 + int(RATE * 2 * (MAX_SECONDS + 1))    # what the route reads at most (16-bit mono)
MAX_TEXT_CHARS = 2500                    # read aloud at most (an answer is shorter; the cost model counts characters)
TICKET_TTL_S = 86400                     # the spoken answer's life, the answer cache's (24 h)
STT_TIMEOUT_S = float(os.environ.get("VOICE_STT_TIMEOUT_S", "8") or 8)
FAST_API_VERSION = "2025-10-15"          # v1.2: Speech to text REST API, the latest GA version on Learn (26 Oct 2026); fast transcription needs 2024-11-15 or later
FAST_TIMEOUT_S = float(os.environ.get("VOICE_FAST_TIMEOUT_S", "8") or 8)    # v1.5: 8 s, the visitor's whole limit, as live since 27 Oct 13:20 (v1.3: 6 s; v1.2: 10)
FAST_WINDOW_S = float(os.environ.get("VOICE_FAST_WINDOW_S", "8") or 8)      # how long the real-time words wait for the detection - v1.5: 8 s, as live (v1.4: 3.1; v1.3: 1.5)
FAST_HEDGE_S = float(os.environ.get("VOICE_FAST_HEDGE_S", "0") or 0)        # v1.4: a detection not in by then is asked once more (0 or FAST_TIMEOUT_S and over: never) - v1.5: 0, off (v1.4: 1.5)
FAST_ON = os.environ.get("VOICE_FAST_TRANSCRIPTION", "on").strip().lower() not in ("off", "0", "false", "no")   # v1.5: off where the region has no fast transcription
GRACE_S = 0.25                           # v1.3: thread scheduling, beyond each call's own wall-clock limit
TTS_TIMEOUT_S = float(os.environ.get("VOICE_TTS_TIMEOUT_S", "10") or 10)
SCOPE = "https://cognitiveservices.azure.com/.default"
FORMATS = {"mp3": ("audio-24khz-48kbitrate-mono-mp3", "audio/mpeg"), "wav": ("riff-16khz-16bit-mono-pcm", "audio/wav")}
AI_SOURCE_TYPE = "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"    # v1.6: the IPTC digital source type (core.AI_MARK["iptc"])
AI_AUDIO_NOTE = "AI-generated speech: an AI voice (Azure AI Speech) reads an answer written by the museum's AI guide."
NO_SPEECH = {"NoMatch", "InitialSilenceTimeout", "BabbleTimeout"}
LEAD_MS = 400                            # v1.1: the silence the first clip begins with - the phone's audio switches from recording to playback
PARTS = ("all", "first", "rest")         # v1.1: what /voice/speak reads - the whole answer, its first sentence, the rest after it


def is_on() -> bool:
    """The switch, read on every request: VOICE=on (also 1, true, yes); anything else, or unset, is off."""
    return os.environ.get("VOICE", "off").strip().lower() in ("on", "1", "true", "yes")


# ----------------------------------------------------------------------------- the voices table
def load_table(path: str | None = None, override: str | None = None, log=print) -> dict:
    """{lang: {"locale", "voice"}} for the twelve languages: voices.json, then VOICE_TABLE's entries over it (a value it does not give
    stays). A table that is not JSON is named in the log and ignored - the file's voices are used."""
    with open(path or os.path.join(HERE, "voices.json"), encoding="utf-8") as f:
        table = {k: dict(v) for k, v in json.load(f)["languages"].items()}
    raw = os.environ.get("VOICE_TABLE", "") if override is None else override
    if raw and raw.strip():
        try:
            over = json.loads(raw)
            over = over.get("languages", over) if isinstance(over, dict) else {}
            for lang, v in over.items():
                if lang in table and isinstance(v, dict):
                    table[lang].update({k: str(v[k]).strip() for k in ("locale", "voice") if v.get(k)})
        except ValueError:
            log("voice: VOICE_TABLE is not JSON - the voices of voices.json are used")
    return table


TABLE = load_table()


# ----------------------------------------------------------------------------- the visitor's recording
def wav_info(b: bytes) -> dict | None:
    """The WAV's format and length, or None when it is not a RIFF/WAVE file with a fmt and a data chunk."""
    if not b or len(b) < 44 or b[:4] != b"RIFF" or b[8:12] != b"WAVE":
        return None
    pos, fmt, data = 12, None, None
    while pos + 8 <= len(b):
        cid, size = b[pos:pos + 4], struct.unpack("<I", b[pos + 4:pos + 8])[0]
        body = pos + 8
        if cid == b"fmt " and size >= 16:
            af, ch, rate, _, _, bits = struct.unpack("<HHIIHH", b[body:body + 16])
            fmt = {"format": af, "channels": ch, "rate": rate, "bits": bits}
        elif cid == b"data":
            data = min(size, len(b) - body)                     # a streamed WAV may give 0xFFFFFFFF: what is there
            break
        pos = body + size + (size & 1)
    if fmt is None or data is None:
        return None
    frame = max(1, fmt["channels"] * fmt["bits"] // 8)
    return {**fmt, "data_bytes": data, "seconds": round(data / frame / fmt["rate"], 3) if fmt["rate"] else 0.0}


def check_audio(b: bytes) -> tuple[bool, str, float]:
    """(ok, why, seconds): the page takes 16 kHz mono 16-bit PCM, up to 15 seconds; 'format', 'empty' or 'too_long' otherwise."""
    info = wav_info(b)
    if info is None or info["format"] != 1 or info["channels"] != 1 or info["rate"] != RATE or info["bits"] != 16:
        return False, "format", 0.0
    if info["data_bytes"] < RATE * 2 // 10:                    # under a tenth of a second: nothing was said
        return False, "empty", info["seconds"]
    if info["seconds"] > MAX_SECONDS + TOLERANCE_S:
        return False, "too_long", info["seconds"]
    return True, "", info["seconds"]


def decode_audio(field: str) -> bytes | None:
    """The form's audio field: the WAV in base64 (the URL-safe alphabet, padding optional) - None when it is not."""
    s = re.sub(r"\s+", "", field or "")
    if not s or len(s) > MAX_AUDIO_BYTES * 4 // 3 + 8 or not re.fullmatch(r"[A-Za-z0-9+/_=-]+", s):
        return None
    s = s.replace("+", "-").replace("/", "_").rstrip("=")
    try:
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except (ValueError, TypeError):
        return None


# ----------------------------------------------------------------------------- the words read aloud
_CITE = re.compile(r"\s*[\[［【〔]\s*\^?\d{1,2}(?:\s*[,，、،;；\-–—]\s*\^?\d{1,2})*\s*[\]］】〕]")
_LINK_MD = re.compile(r"\[([^\]\n]+)\]\((?:https?://|/)[^)\s]+\)")
_URL = re.compile(r"(?:https?://|www\.)\S+")
_BULLET = re.compile(r"^\s*(?:[-*•–]|\d{1,2}[.)])\s+")
_END = ".!?…。！？؟»”\"'):;"


def spoken_text(answer: str | None, lang: str = "en") -> str:
    """The answer's words only, as they are read aloud: no citation marks ([1], ［1］), no links or web addresses, no ** marks, no list
    bullets; each line a sentence (a line without its own full stop gets one, so two lines never run together), one line in all,
    at most MAX_TEXT_CHARS (cut at a sentence's end). The text the page signs and the voice reads."""
    t = unicodedata.normalize("NFC", answer or "")
    t = _LINK_MD.sub(r"\1", t)
    t = _URL.sub("", t)
    t = t.replace("**", "")
    stop = "。" if lang in ("zh", "ja") else "."
    lines = []
    for line in t.split("\n"):
        line = _CITE.sub("", _BULLET.sub("", line)).strip()
        line = re.sub(r"\s+·\s+", ", ", line)
        if not line:
            continue
        if line[-1] not in _END:
            line += stop
        lines.append(line)
    out = re.sub(r"\s+([.,;:!?。、，])", r"\1", re.sub(r"\s+", " ", " ".join(lines))).strip()
    out = re.sub(r"\(\s*\)", "", out).strip()
    if len(out) > MAX_TEXT_CHARS:
        cut = max(out.rfind(c, 0, MAX_TEXT_CHARS) for c in ".!?。！？")
        out = out[: cut + 1] if cut > MAX_TEXT_CHARS // 2 else out[:MAX_TEXT_CHARS]
    return out


def usable(text: str | None) -> bool:
    """v1.1: recognised words worth sending as a question - at least two letters or digits in any script ("?", "***" or a lone letter
    are not)."""
    return sum(1 for c in str(text or "") if c.isalnum()) >= 2


_SHORT_FORMS = {"ca", "env", "z", "vgl", "bzw", "ggf", "inkl", "approx", "cf", "vs", "p", "pp", "vol", "nr", "av"}
_ENDS = re.compile(r"(?:[.!?…؟]+[\"'»”’)\]]*\s+)|(?:[。！？]+[」』”’）]*)")


def split_first(text: str | None, lang: str = "en") -> tuple[str, str]:
    """v1.1: (the first sentence, the rest) of the words read aloud, so the first sound comes as soon as the first sentence is ready.
    A sentence ends at . ! ? … ؟ followed by a space and a word that does not begin in lower case, or at 。！？ (Chinese, Japanese).
    Not an end: a short first part (under 20 characters; 6 in Chinese and Japanese); before the full stop, a word with a full stop
    inside ("a.m.", "J.-C."), a capitalised word of one to three letters ("Dr.", "St.", "M.") or a known short form ("ca.", "z.",
    "env."); and a tail under 12 characters (it stays with the first). "18 h." ends a French sentence. No end found: ("whole text", "").
    An answer that is not split is read in one clip, as in v1.0."""
    t = " ".join(str(text or "").split())
    cjk = lang in ("zh", "ja")
    for m in _ENDS.finditer(t):
        first, rest = t[:m.end()].strip(), t[m.end():].strip()
        if not rest:
            break
        if len(first) < (6 if cjk else 20) or rest[0].islower():
            continue
        if first.endswith(".") and not cjk:
            word = first[:-1].split()[-1] if first[:-1].split() else ""
            if "." in word or (word[:1].isupper() and word.isalpha() and len(word) <= 3) or word.lower() in _SHORT_FORMS:
                continue
        if len(rest) < 12:
            break
        return first, rest
    return t, ""


# ----------------------------------------------------------------------------- the ticket: only the guide's answers are read
_key_cache: dict = {}


def _key(log=print) -> bytes:
    salt = os.environ.get("ECHO_HASH_SALT", "")
    if salt not in _key_cache:
        if salt:
            _key_cache[salt] = hmac.new(salt.encode("utf-8"), b"mnar-voice-ticket-v1", hashlib.sha256).digest()
        else:                                                    # no deployment salt (a laptop, a test): this process only
            _key_cache[salt] = os.urandom(32)
            log("voice: ECHO_HASH_SALT is not set - a spoken answer's ticket holds on this replica only")
    return _key_cache[salt]


def _sig(text: str, lang: str, exp: str) -> str:
    mac = hmac.new(_key(), f"v1|{lang}|{exp}|{text}".encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode("ascii").rstrip("=")


def ticket(text: str, lang: str, now: float | None = None) -> dict:
    exp = str(int((time.time() if now is None else now) + TICKET_TTL_S))
    return {"exp": exp, "sig": _sig(text, lang, exp)}


def ticket_ok(text: str | None, lang: str | None, exp: str | None, sig: str | None, now: float | None = None) -> bool:
    """The words are an answer this deployment showed in the last 24 hours, in that language, unchanged."""
    if not text or not sig or lang not in LANGS or not (exp or "").isdigit() or len(text) > MAX_TEXT_CHARS + 50:
        return False
    now = time.time() if now is None else now
    if not now <= int(exp) <= now + TICKET_TTL_S + 60:
        return False
    return hmac.compare_digest(_sig(text, lang, exp), sig)


def answer_context(result: dict | None, on: bool | None = None, now: float | None = None) -> dict | None:
    """The answer card's voice form (templates/answer.html): the words read aloud and their ticket - None when voice is off or the
    answer has no words. A refusal is read too. v1.1: "parts" - 2 when the words have a first sentence and a rest (read in two clips),
    else 1. The AI disclosure is never among the words: it is written on the card."""
    if not (is_on() if on is None else on) or not result:
        return None
    lang = result.get("lang") if result.get("lang") in LANGS else "en"
    text = spoken_text(result.get("answer"), lang)
    if not text:
        return None
    return {"text": text, "lang": lang, **ticket(text, lang, now), "answer_id": str(result.get("answer_id") or ""),
            "parts": 2 if split_first(text, lang)[1] else 1}


def page_context(ui: str, lang: str | None, browser: str | None, t, on: bool | None = None) -> dict | None:
    """The question box's microphone (templates/ask.html): every message visitor.js shows, in the page's language. v1.2: no language
    menu - Speech detects the language; visitor.js sends the page's language as the fallback."""
    if not (is_on() if on is None else on):
        return None
    msgs = {k: t(k) for k in ("voice_listening", "voice_working", "voice_too_long", "voice_no_speech", "voice_blocked",
                              "voice_rec_none", "voice_none", "voice_stop", "voice_speak")}   # v1.1: voice_check gone - the words are sent at once
    return {"max_s": int(MAX_SECONDS), "msgs": json.dumps(msgs, ensure_ascii=False)}


# ----------------------------------------------------------------------------- Azure Speech, with the app's own identity
class VoiceError(Exception):
    """A voice step that failed - its kind only (http_401, timeout, URLError, ...), never a message that could quote the visitor."""
    def __init__(self, kind: str):
        super().__init__(kind); self.kind = kind


def _bounded(fn, seconds: float):
    """v1.3: fn() on a thread of its own, waited for `seconds` of wall-clock time at most - a Speech call that has not answered by then
    is left to end on its own socket timeout, and the step is a timeout. What fn raises comes back raised; nothing of the audio is kept."""
    box = {}
    def run():
        try:
            box["v"] = fn()
        except BaseException as ex:      # handed back to the caller below
            box["e"] = ex
    th = threading.Thread(target=run, name="speech-call", daemon=True)
    th.start()
    th.join(max(0.0, seconds))
    if th.is_alive():
        raise VoiceError("timeout")
    if "e" in box:
        raise box["e"]
    return box["v"]


class Speech:
    """Azure Speech's REST endpoints for short audio and for text to speech, called with an Entra token of the page's identity.
    The token goes in the documented form for a resource id, "Bearer aad#<resource id>#<token>"; a 401 in that form is tried once
    in the plain form "Bearer <token>" (and the other way round), and the form that worked is kept (/health shows it)."""

    def __init__(self, endpoint: str = "", region: str = "", resource_id: str = "", credential=None, opener=None, clock=time.time):
        self.endpoint, self.region, self.resource_id = (endpoint or "").rstrip("/"), (region or "").strip(), (resource_id or "").strip()
        self.credential, self.opener, self.clock = credential, opener, clock
        self.auth = "aad" if self.resource_id else "plain"
        self.auth_fast = "plain"                                 # v1.2: fast transcription - the plain form first, aad# once on a 401
        self._tok, self._tok_exp = None, 0.0
        self._lock = threading.Lock()
        self.last_failure: dict | None = None

    @classmethod
    def from_env(cls, credential=None):
        return cls(os.environ.get("SPEECH_ENDPOINT", ""), os.environ.get("SPEECH_REGION", ""), os.environ.get("SPEECH_RESOURCE_ID", ""), credential)

    def configured(self) -> bool:
        return bool(self.endpoint or self.region)

    def stt_url(self, locale: str) -> str:
        q = urllib.parse.urlencode({"language": locale, "format": "simple", "profanity": "masked"})
        if self.endpoint:
            return f"{self.endpoint}/stt/speech/recognition/conversation/cognitiveservices/v1?{q}"
        return f"https://{self.region}.stt.speech.microsoft.com/speech/recognition/conversation/cognitiveservices/v1?{q}"

    def fast_url(self) -> str:
        """v1.2: fast transcription - the resource's own address (a custom subdomain: the Entra token's place), else the region's."""
        q = urllib.parse.urlencode({"api-version": FAST_API_VERSION})
        if self.endpoint:
            return f"{self.endpoint}/speechtotext/transcriptions:transcribe?{q}"
        return f"https://{self.region}.api.cognitive.microsoft.com/speechtotext/transcriptions:transcribe?{q}"

    def tts_url(self) -> str:
        return f"{self.endpoint}/tts/cognitiveservices/v1" if self.endpoint else f"https://{self.region}.tts.speech.microsoft.com/cognitiveservices/v1"

    def _token(self) -> str:
        with self._lock:
            if self._tok is None or self.clock() > self._tok_exp - 300:
                if self.credential is None:
                    raise VoiceError("no_identity")
                cred = self.credential() if callable(self.credential) and not hasattr(self.credential, "get_token") else self.credential
                at = cred.get_token(SCOPE)
                self._tok, self._tok_exp = at.token, float(getattr(at, "expires_on", self.clock() + 600))
            return self._tok

    def _header(self, form: str) -> str:
        tok = self._token()
        return f"Bearer aad#{self.resource_id}#{tok}" if form == "aad" and self.resource_id else f"Bearer {tok}"

    def _send(self, url: str, body: bytes, headers: dict, timeout: float) -> tuple[int, bytes]:
        req = urllib.request.Request(url, data=body, method="POST", headers=headers)
        try:
            with (self.opener or urllib.request.urlopen)(req, timeout=timeout) as r:
                return r.status if hasattr(r, "status") else r.getcode(), r.read()
        except urllib.error.HTTPError as ex:
            return ex.code, b""
        except (TimeoutError, OSError) as ex:
            if "timed out" in str(ex).lower() or isinstance(ex, TimeoutError):
                raise VoiceError("timeout")
            raise VoiceError(type(ex).__name__)

    def _post(self, url: str, body: bytes, headers: dict, timeout: float, attr: str = "auth", bounded: bool = False) -> bytes:
        """v1.2: `attr` names the call's own token form (auth: short audio and text to speech; auth_fast: fast transcription). v1.3:
        `bounded` (recognition - the visitor is waiting): the whole call, both token forms and the identity's token included, ends within
        `timeout` seconds of wall-clock time; text to speech keeps its socket timeout per try, as before."""
        if not self.configured():
            raise VoiceError("not_configured")
        end = time.monotonic() + timeout
        first = getattr(self, attr)
        forms = [first] + ([("plain" if first == "aad" else "aad")] if self.resource_id else [])
        status = 0
        for form in forms:
            if bounded:
                left = end - time.monotonic()
                if left <= 0.05:
                    raise VoiceError("timeout")
                status, data = _bounded(lambda f=form, s=left: self._send(url, body, {**headers, "Authorization": self._header(f)}, s), left)
            else:
                status, data = self._send(url, body, {**headers, "Authorization": self._header(form)}, timeout)
            if status != 401:
                if 200 <= status < 300:
                    setattr(self, attr, form)
                    return data
                break
        raise VoiceError(f"http_{status}")

    def recognise(self, wav: bytes, locale: str) -> dict:
        """{"status": RecognitionStatus, "text": DisplayText} - the short-audio API's simple result."""
        data = self._post(self.stt_url(locale), wav, {"Content-Type": f"audio/wav; codecs=audio/pcm; samplerate={RATE}", "Accept": "application/json"},
                          STT_TIMEOUT_S, bounded=True)                      # v1.3: within STT_TIMEOUT_S of wall-clock time
        try:
            j = json.loads(data.decode("utf-8"))
        except ValueError:
            raise VoiceError("bad_reply")
        return {"status": str(j.get("RecognitionStatus") or ""), "text": str(j.get("DisplayText") or "").strip()}

    @staticmethod
    def fast_body(wav: bytes, locales: list, boundary: str) -> bytes:
        """v1.2: the multipart request - the recording, and a definition that names the candidate locales and nothing else (no
        diarization, no channels, no audio URL, no storage or logging option)."""
        definition = json.dumps({"locales": list(locales)}, separators=(",", ":")).encode("utf-8")
        b = boundary.encode("ascii")
        return (b"--" + b + b'\r\nContent-Disposition: form-data; name="audio"; filename="question.wav"\r\nContent-Type: audio/wav\r\n\r\n' + wav
                + b"\r\n--" + b + b'\r\nContent-Disposition: form-data; name="definition"\r\nContent-Type: application/json\r\n\r\n' + definition
                + b"\r\n--" + b + b"--\r\n")

    def transcribe(self, wav: bytes, locales: list, limit: float | None = None) -> dict:
        """v1.2: fast transcription with language identification - {"text": the words, "phrases": [(locale, milliseconds, text)]}.
        v1.4: `limit` - the seconds left to it (a second request ends by the first's limit); FAST_TIMEOUT_S when None."""
        boundary = "mnar" + os.urandom(12).hex()
        data = self._post(self.fast_url(), self.fast_body(wav, locales, boundary),
                          {"Content-Type": f"multipart/form-data; boundary={boundary}", "Accept": "application/json"},
                          FAST_TIMEOUT_S if limit is None else limit, "auth_fast",
                          bounded=True)                                     # v1.3: within FAST_TIMEOUT_S of wall-clock time
        try:
            j = json.loads(data.decode("utf-8"))
        except ValueError:
            raise VoiceError("bad_reply")
        if not isinstance(j, dict):
            raise VoiceError("bad_reply")
        phrases = [(str(p.get("locale") or ""), int(p.get("durationMilliseconds") or 0), str(p.get("text") or "").strip())
                   for p in (j.get("phrases") or []) if isinstance(p, dict)]
        text = " ".join(str(p.get("text") or "").strip() for p in (j.get("combinedPhrases") or []) if isinstance(p, dict)).strip()
        if not text:
            text = " ".join(x for _, _, x in phrases if x).strip()
        return {"text": text, "phrases": phrases}

    lead_ok = True                                               # v1.1: Speech took the leading silence (a 400 turns it off for the process)

    @staticmethod
    def ssml(text: str, locale: str, voice: str, lead_ms: int = 0) -> str:
        """The request: the words escaped; v1.1: with lead_ms, Speech's own leading silence ("Leading-exact") before the first word."""
        lead = f"<mstts:silence type='Leading-exact' value='{int(lead_ms)}ms'/>" if lead_ms else ""
        return (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xmlns:mstts='https://www.w3.org/2001/mstts' xml:lang='{_xml(locale)}'>"
                f"<voice name='{_xml(voice)}'>{lead}{_xml(text)}</voice></speak>")

    def synthesise(self, text: str, locale: str, voice: str, fmt: str = "mp3", lead_ms: int = 0) -> bytes:
        headers = {"Content-Type": "application/ssml+xml", "X-Microsoft-OutputFormat": FORMATS[fmt][0], "User-Agent": "mnar-visitor-page"}
        lead = lead_ms if self.lead_ok else 0
        try:
            data = self._post(self.tts_url(), self.ssml(text, locale, voice, lead).encode("utf-8"), headers, TTS_TIMEOUT_S)
        except VoiceError as ex:
            if not (lead and ex.kind == "http_400"):
                raise
            self.lead_ok = False                                 # Speech refused the silence element: the words alone, from now on
            data = self._post(self.tts_url(), self.ssml(text, locale, voice, 0).encode("utf-8"), headers, TTS_TIMEOUT_S)
        if not data:
            raise VoiceError("empty_audio")
        return data

    def status(self) -> dict:
        return {"configured": self.configured(), "endpoint": "resource" if self.endpoint else ("region" if self.region else "none"), "lead_in": self.lead_ok,
                "auth": self.auth, "auth_fast": self.auth_fast, "last_failure": self.last_failure,
                "recognition": "fast transcription, the language detected" if FAST_ON else "real-time recognition alone, the page's language",   # v1.5
                "limits_s": {"fast": FAST_TIMEOUT_S, "real_time": STT_TIMEOUT_S, "window": FAST_WINDOW_S, "hedge": FAST_HEDGE_S,   # v1.4: hedge
                             "worst_case": max(FAST_TIMEOUT_S, STT_TIMEOUT_S)}}   # v1.3: both together, so the longer of the two


# ----------------------------------------------------------------------------- the spoken answers kept 24 hours, in memory
class AudioCache:
    """The spoken answers, kept with their words for the answer's 24 hours: key = the format, the voice and the words; bounded in bytes
    (the oldest go first). Memory only - nothing written to disk."""

    def __init__(self, max_bytes: int = 48 * 1024 * 1024, ttl_s: int = TICKET_TTL_S, clock=time.time):
        self.max_bytes, self.ttl_s, self.clock = max_bytes, ttl_s, clock
        self._d: OrderedDict = OrderedDict()
        self.bytes = 0
        self._lock = threading.Lock()

    @staticmethod
    def key(fmt: str, voice: str, text: str) -> str:
        return hashlib.sha256(f"{fmt}|{voice}|{text}".encode("utf-8")).hexdigest()

    def get(self, k: str) -> bytes | None:
        with self._lock:
            v = self._d.get(k)
            if v is None:
                return None
            if v[0] < self.clock():
                self._drop(k); return None
            self._d.move_to_end(k)
            return v[1]

    def put(self, k: str, audio: bytes) -> None:
        if len(audio) > self.max_bytes:
            return
        with self._lock:
            if k in self._d:
                self._drop(k)
            self._d[k] = (self.clock() + self.ttl_s, audio); self.bytes += len(audio)
            while self.bytes > self.max_bytes and self._d:
                self._drop(next(iter(self._d)))

    def _drop(self, k: str) -> None:
        v = self._d.pop(k, None)
        if v is not None:
            self.bytes -= len(v[1])

    def status(self) -> dict:
        return {"answers": len(self._d), "bytes": self.bytes}


CACHE = AudioCache()


# ----------------------------------------------------------------------------- the two voice steps, as the routes call them
def browser_first(accept_language: str | None) -> str | None:
    """v1.3: the visitor's most likely language from the browser - the first of the Accept-Language header's languages, in the order of
    their weights (q; a language at q=0 is refused, not wanted), that is one of the twelve; None when none is."""
    items = []
    for i, part in enumerate((accept_language or "").split(",")):
        bits = [x.strip() for x in part.split(";")]
        code = bits[0].split("-")[0].lower() if bits and bits[0] else ""
        q = 1.0
        for x in bits[1:]:
            if x.lower().startswith("q="):
                try:
                    q = float(x[2:])
                except ValueError:
                    q = 0.0
        if code and q > 0:
            items.append((-q, i, code))
    return next((code for _, _, code in sorted(items) if code in LANGS), None)


def candidates(table: dict | None = None) -> list:
    """v1.2: the candidate locales sent to fast transcription - the twelve of voices.json (one locale per language), in the page's order."""
    tab = table or TABLE
    return [tab[c]["locale"] for c in LANGS]


def detect(phrases: list, page_lang: str) -> tuple[str, str]:
    """v1.2: the question's language from fast transcription's phrases - (language, locale), or ("", "") when Speech named no locale
    of the twelve languages. Each phrase counts for its length (milliseconds; its characters when Speech gives no length); a locale
    counts for its language (en-US for English: Speech may name another locale of the same language); the page's language breaks a tie,
    else the earliest phrase's language does."""
    score, first, order = {}, {}, []
    for locale, ms, text in phrases:
        base = (locale or "").replace("_", "-").split("-")[0].lower()
        if base not in LANGS:
            continue
        if base not in score:
            order.append(base); first[base] = locale
        score[base] = score.get(base, 0) + max(1, ms if ms > 0 else len(text))
    if not score:
        return "", ""
    best = max(score.values())
    tied = [x for x in order if score[x] == best]
    pick = page_lang if page_lang in tied else tied[0]
    return pick, first[pick]


def _heard(r: tuple | None, fast: bool) -> str:
    """v1.3: what one recognition brought - "words", "none" (nothing heard: an empty or unusable transcript, NoMatch), "error", or ""
    while it has not answered."""
    if r is None:
        return ""
    if r[0] != "ok":
        return "error"
    v = r[1]
    if fast:
        return "words" if usable(v["text"]) else "none"
    if v["status"] == "Success":
        return "words" if usable(v["text"]) else "none"
    return "none" if v["status"] in NO_SPEECH else "error"


def _what(r: tuple | None, fast: bool) -> str:
    """v1.3: one recognition's outcome as the event names it - its error's kind, or what it heard."""
    if r is None:
        return "timeout"
    if r[0] != "ok":
        return r[1]
    v = r[1]
    if fast:
        return "empty" if not v["text"] else "unusable"
    if v["status"] == "Success":
        return "empty" if not v["text"] else "unusable"
    return v["status"] if v["status"] in NO_SPEECH else "status_" + re.sub(r"[^A-Za-z]", "", v["status"])[:24]


def recognise(field: str, lang: str, speech: Speech, table: dict | None = None, browser: str | None = None,
              window: float | None = None, hedge: float | None = None, fast: bool | None = None) -> dict:
    """The visitor's recording to words and their language: {"outcome": ok | too_long | format | empty | no_speech | error, "text",
    "lang" (the question's language), "detected" (v1.2: the locale Speech named, "" when it named none), "stt" (v1.3: which recognition
    was used and why - "fast", or "short_<why fast transcription was not>": short_timeout, short_http_503, short_empty, ...; "none"
    when neither brought words), "lang_from" (v1.3: detected, browser or page), "fast_s" and "short_s" (v1.3: each recognition's
    seconds, None when it had not answered), "fast_asked", "asked_twice", "fast_by" and "fast2_s" (v1.4: how many detection requests
    were sent - 0, 1 or 2 -, whether it was asked twice, which request answered - first, second or neither - and the second's seconds
    from its sending), "kind", "seconds" (the step's time), "audio_s" (the recording's length)}. `lang` is the page's language;
    `browser` the visitor's most likely language from the browser (browser_first).
    v1.3: both recognitions start together - fast transcription with the twelve candidates (the language detected, FAST_TIMEOUT_S at
    most) and 71's real-time recognition in the likely language (the browser's, else the page's; STT_TIMEOUT_S at most). Fast
    transcription's words are used when they come first, or within `window` (FAST_WINDOW_S) of the real-time words; otherwise the
    real-time words go on. Neither with words: "nothing heard" if either heard nothing, else an error (its kind: fast transcription's).
    v1.4: fast transcription not answered within `hedge` (FAST_HEDGE_S): the same recording goes to it once more, with the same
    candidates, its limit what is left of the first's; the first of the two to answer is the detection and the other is ignored (it
    ends on its own); an error from one waits for the other; never a third request. Nothing of the audio is kept.
    v1.5: `fast` False (FAST_ON, VOICE_FAST_TRANSCRIPTION=off: a region without fast transcription) - the real-time recognition alone,
    in the page's language; nothing detected; stt "short_off" when it brings words."""
    t0 = time.perf_counter()
    tab = table or TABLE
    page = lang if lang in LANGS else "en"
    likely = browser if browser in LANGS else page
    win = FAST_WINDOW_S if window is None else window
    hdg = FAST_HEDGE_S if hedge is None else hedge
    base = {"text": "", "lang": likely, "detected": "", "stt": "none", "lang_from": "browser" if browser in LANGS else "page", "fast_s": None, "short_s": None,
            "fast_asked": 0, "asked_twice": False, "fast_by": "neither", "fast2_s": None}
    done = lambda outcome, kind, secs, **kw: {**base, "outcome": outcome, "kind": kind, "seconds": round(time.perf_counter() - t0, 3), "audio_s": secs, **kw}
    wav = decode_audio(field)
    if wav is None:
        return done("format", "format", 0.0)
    ok, why, secs = check_audio(wav)
    if not ok:
        return done(why, why, secs)
    if not speech.configured():                                  # both calls would fail the same way: none is made
        speech.last_failure = {"step": "recognise", "kind": "not_configured", "at": int(time.time())}
        return done("error", "not_configured", secs)
    if not (FAST_ON if fast is None else fast):                  # v1.5: no fast transcription here - the real-time recognition alone
        base.update(lang=page, lang_from="page")                 # in the page's language (bounded by STT_TIMEOUT_S, as below)
        s0 = time.monotonic()
        try:
            one = ("ok", speech.recognise(wav, tab[page]["locale"]))
        except VoiceError as ex:
            one = ("err", ex.kind)
        except Exception as ex:                                  # its type only - never a message that could quote the visitor
            one = ("err", type(ex).__name__)
        wav = None                                               # the audio is not kept
        base["short_s"] = round(time.monotonic() - s0, 3)
        heard = _heard(one, False)
        if heard == "words":
            base["stt"] = "short_off"
            return done("ok", "", secs, text=one[1]["text"])
        if heard == "none":
            return done("no_speech", _what(one, False), secs)
        speech.last_failure = {"step": "recognise", "kind": one[1], "at": int(time.time())}
        return done("error", one[1], secs)
    box = queue.Queue()
    def run(name, fn):
        s0 = time.monotonic()
        try:
            out = ("ok", fn())
        except VoiceError as ex:
            out = ("err", ex.kind)
        except Exception as ex:                                  # its type only - never a message that could quote the visitor
            out = ("err", type(ex).__name__)
        box.put((name, out, round(time.monotonic() - s0, 3)))
    def call(name, fn):
        threading.Thread(target=run, args=(name, fn), name="speech-" + name, daemon=True).start()
    cands, loc = candidates(tab), tab[likely]["locale"]
    start = time.monotonic()
    fast_end = start + FAST_TIMEOUT_S                            # v1.4: both detection requests end by it - the second never extends it
    call("fast", lambda w=wav: speech.transcribe(w, cands))
    call("short", lambda w=wav: speech.recognise(w, loc))
    base["fast_asked"] = 1
    again = wav if 0 < hdg < FAST_TIMEOUT_S else None            # v1.4: held for a second request until it is sent or not needed
    wav = None                                                   # the audio is not kept (each call holds it until it ends)
    hedge_at = start + hdg
    end = {"fast": fast_end + GRACE_S, "fast2": fast_end + GRACE_S, "short": start + STT_TIMEOUT_S + GRACE_S}
    got, secs_of, order, short_at, sent2 = {"fast": None, "fast2": None, "short": None}, {}, [], None, None
    def detection():
        """v1.4: (result, by) - the first detection request to answer with a transcript; once none is left to wait for, the last
        one's error (by "neither"); (None, "") while one is still to come."""
        for n in order:
            if n != "short" and got[n][0] == "ok":
                return got[n], ("first" if n == "fast" else "second")
        asked = ["fast"] + (["fast2"] if sent2 is not None else [])
        if all(got[n] is not None for n in asked):
            return got[[n for n in order if n != "short"][-1]], "neither"
        return None, ""
    while True:
        now = time.monotonic()
        for name in ("fast", "fast2", "short"):                  # a call past its own limit (and the grace) counts as a timeout
            if got[name] is None and (name != "fast2" or sent2 is not None) and now >= end[name]:
                got[name] = ("err", "timeout"); order.append(name)
        if got["fast"] is not None:
            again = None                                         # the first has answered: no second request
        if again is not None and now >= hedge_at:                # v1.4: a slow detection asked again, once
            left = fast_end - now
            if left > 0.05:
                call("fast2", lambda w=again, s=left: speech.transcribe(w, cands, limit=s))
                sent2 = now; base.update(fast_asked=2, asked_twice=True)
            again = None
        det, by = detection()
        hf, hs = _heard(det, True), _heard(got["short"], False)
        if hf == "words" or (hs == "words" and hf in ("none", "error")) or (hs == "words" and now >= min(short_at + win, end["fast"])):
            break
        if hf and hs and hs != "words":                          # both answered, neither with words
            break
        if hs == "words":
            waits = [min(short_at + win, end["fast"])]
        else:
            waits = [end[n] for n in ("fast", "fast2", "short") if got[n] is None and (n != "fast2" or sent2 is not None)]
        if again is not None:
            waits.append(hedge_at)
        try:
            name, out, took = box.get(timeout=max(0.0, min(waits) - time.monotonic()) if waits else 0.0)
        except queue.Empty:
            continue
        if got[name] is not None:                                # already counted as a timeout: too late
            continue
        got[name], secs_of[name] = out, took
        order.append(name)
        if name == "short":
            short_at = time.monotonic()
    again = None
    base.update(fast_s=secs_of.get("fast"), short_s=secs_of.get("short"), fast2_s=secs_of.get("fast2"),
                fast_by=by if det is not None and det[0] == "ok" else "neither")
    failed = [n for n in order if n != "short" and got[n][0] != "ok"]
    if failed:                                                   # /health: the last detection request that failed
        speech.last_failure = {"step": "transcribe", "kind": got[failed[-1]][1], "at": int(time.time())}
    if hf == "words":                                            # the detection, in time
        r = det[1]
        lang_got, locale = detect(r["phrases"], page)
        base.update(stt="fast", lang=lang_got or page, detected=locale if lang_got else "", lang_from="detected" if lang_got else "page")
        return done("ok", "", secs, text=r["text"])
    if hs == "words":                                            # the real-time words, in the likely language
        base.update(stt="short_" + (_what(det, True) if det is not None else "timeout"))
        return done("ok", "", secs, text=got["short"][1]["text"])
    if "none" in (hf, hs):                                       # nothing heard (73: an empty transcript is "empty")
        return done("no_speech", _what(det, True) if hf == "none" else _what(got["short"], False), secs)
    speech.last_failure = {"step": "recognise", "kind": det[1], "at": int(time.time())}
    return done("error", det[1], secs)

def _syncsafe(n: int) -> bytes:
    """v1.6: an ID3v2.4 size - 28 bits, 7 to a byte."""
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])


def ai_id3() -> bytes:
    """v1.6: the ID3v2.4 tag that marks a clip as AI-generated - TXXX "DigitalSourceType" (UTF-8) holding the IPTC term, and a COMM
    frame (English) saying it in plain words."""
    frame = lambda fid, body: fid + _syncsafe(len(body)) + b"\x00\x00" + body
    frames = (frame(b"TXXX", b"\x03DigitalSourceType\x00" + AI_SOURCE_TYPE.encode("utf-8"))
              + frame(b"COMM", b"\x03eng\x00" + AI_AUDIO_NOTE.encode("utf-8")))
    return b"ID3\x04\x00\x00" + _syncsafe(len(frames)) + frames


def ai_riff_info() -> bytes:
    """v1.6: the LIST/INFO chunk that marks a WAV as AI-generated - ICMT (the IPTC term and the note) and ISFT (the voice service);
    each text NUL-ended and padded to an even length, as RIFF asks."""
    def sub(cid, text):
        body = text.encode("utf-8") + b"\x00"
        return cid + struct.pack("<I", len(body)) + body + (b"\x00" if len(body) % 2 else b"")
    info = b"INFO" + sub(b"ICMT", AI_SOURCE_TYPE + " - " + AI_AUDIO_NOTE) + sub(b"ISFT", "Azure AI Speech")
    return b"LIST" + struct.pack("<I", len(info)) + info


def mark_audio(audio: bytes, fmt: str) -> bytes:
    """v1.6: a clip marked as AI-generated in its own metadata (the AI Act's Article 50(2)); the sound unchanged. MP3: the ID3 tag
    first. WAV: the LIST/INFO chunk just before the data chunk (so a reader that looks for "data" still finds the samples), the RIFF
    size brought up to date. A WAV whose chunks cannot be walked comes back unmarked, never broken."""
    if not audio:
        return audio
    if fmt == "mp3":
        return ai_id3() + audio
    if fmt == "wav" and audio[:4] == b"RIFF" and audio[8:12] == b"WAVE":
        pos = 12
        while pos + 8 <= len(audio):
            cid, size = audio[pos:pos + 4], struct.unpack("<I", audio[pos + 4:pos + 8])[0]
            if cid == b"data":
                out = audio[:pos] + ai_riff_info() + audio[pos:]
                return out[:4] + struct.pack("<I", len(out) - 8) + out[8:]
            pos += 8 + size + (size & 1)
    return audio


def speak(text: str, lang: str, speech: Speech, fmt: str = "mp3", part: str = "all", table: dict | None = None,
          cache: AudioCache | None = None, fresh: bool = False) -> dict:
    """An answer's words (already checked against their ticket) to audio: {"outcome": ok | none | error, "audio", "mime", "kind",
    "seconds", "chars" (characters read - the cost model's measure), "cached"}. v1.1: `part` - the whole answer ("all"), its first
    sentence ("first") or the rest ("rest": outcome none when the answer is one sentence); "all" and "first" begin with LEAD_MS of
    silence. The words only: the AI disclosure is never read (it is written on the answer)."""
    t0 = time.perf_counter()
    fmt = fmt if fmt in FORMATS else "mp3"
    part = part if part in PARTS else "all"
    entry = (table or TABLE)[lang]
    first, rest = split_first(text, lang)
    words = {"all": text, "first": first, "rest": rest}[part]
    if not words:
        return {"outcome": "none", "audio": b"", "mime": "", "kind": "no_rest", "seconds": round(time.perf_counter() - t0, 3), "chars": 0, "cached": False}
    lead = LEAD_MS if part != "rest" else 0
    cache = CACHE if cache is None else cache
    k = cache.key(fmt, entry["voice"], f"{lead}|{words}")
    audio = None if fresh else cache.get(k)                      # v1.3: fresh - a new clip past the cache (still kept for visitors)
    if audio is not None:
        return {"outcome": "ok", "audio": audio, "mime": FORMATS[fmt][1], "kind": "", "seconds": round(time.perf_counter() - t0, 3), "chars": 0, "cached": True}
    try:
        audio = speech.synthesise(words, entry["locale"], entry["voice"], fmt, lead)
    except VoiceError as ex:
        speech.last_failure = {"step": "speak", "kind": ex.kind, "at": int(time.time())}
        return {"outcome": "error", "audio": b"", "mime": "", "kind": ex.kind, "seconds": round(time.perf_counter() - t0, 3), "chars": 0, "cached": False}
    audio = mark_audio(audio, fmt)                               # v1.6: the AI mark in the clip's own metadata (cached with it)
    cache.put(k, audio)
    return {"outcome": "ok", "audio": audio, "mime": FORMATS[fmt][1], "kind": "", "seconds": round(time.perf_counter() - t0, 3), "chars": len(words), "cached": False}


def event(kind: str, ref: str, payload: dict, actor: dict | None, version: str, now_iso) -> dict:
    """A voice step's event for the page's log or event store: its outcome's type, its seconds and counts - never audio or words."""
    allowed = {"lang", "outcome", "kind", "seconds", "audio_s", "chars", "cached", "part", "fmt",   # v1.1: "part" (no "first": no disclosure is read)
               "detected", "differed", "stt",             # v1.2: the locale Speech detected, whether it differed from the page's language, which recognition ran
               "lang_from", "fast_s", "short_s",          # v1.3: where the language came from, each recognition's seconds (stt says which was used and why)
               "asked_twice", "fast_by", "fast2_s"}       # v1.4: the detection asked again, which request answered, the second's seconds
    return {"id": f"{ref}:{kind}", "answerId": ref, "type": kind, "ts": now_iso(), "actor": actor, "writtenBy": version,
            "payload": {k: v for k, v in payload.items() if k in allowed}}


def log_line(event: dict) -> str:
    """v1.5 (unit 77): a voice step's event as one line for the page's log, when the events go to the event store (production): its type
    and the types of its outcome only - no id, no answer, no time, never audio or words. The production alert reads these lines
    (infra/bicep/modules/alerts.bicep: the voice's failures and fallbacks); in the demo the log holds the event itself."""
    p = event.get("payload") or {}
    keep = ("lang", "outcome", "kind", "stt", "lang_from", "asked_twice", "fast_by")
    return json.dumps({"type": event.get("type"), "payload": {k: p[k] for k in keep if k in p}}, ensure_ascii=False)


def status(speech: Speech | None) -> dict:
    """/health: the switch, the endpoint's kind and the token's form, the languages, the last failure (its type), the kept audio."""
    return {"on": is_on(), "version": VERSION, "languages": len(TABLE), **(speech.status() if speech is not None else {"configured": False}),
            "cache": CACHE.status()}
