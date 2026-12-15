"""test_voice_check.py - unit 69 (26 Oct 2026): the voice check (eval/run_voice_check.py), offline. The page is played by a stand-in that
answers the three routes the check calls as the real page does: the answer card is the real template (src/visitor/app/templates, with
voice.py's ticket), the recording is checked by the page's own voice.check_audio. No network, no Speech, no model.
Unit 71 (26 Oct 2026, the check's v1.1): the first sound (the page reads the first sentence first: part=first, cut by the page's own
voice.split_first), the pace drawn from the page's limits (a stand-in that enforces them, on a virtual clock) and a 429 waited out and
retried once. The run check (4) and the version check are rewritten on purpose: the line gains the first sentence and the first sound.
Unit 73 (the check's v1.2): the recording goes back with no language hint; the stand-in page detects the language of the answer it
last read (as Speech would), or falls back to its own for a language it is told not to detect; "heard as <locale>" on each line and
"detected n of 12" beside 26 Oct's recognition time. The run check (4) and the version check are rewritten on purpose again.
Unit 75 (the check's v1.3): fresh by default - every question goes with X-Echo-Cache: bypass and every clip with X-Voice-Cache: bypass
(the stand-in page records the headers; --use-cache sends neither); a recognition the page fell back on (its X-Voice-Stt: short_<why>) is named
on its line and counted, never as detected. The run check (4) (one more summary line) and the version check are rewritten on purpose.
Unit 76 (the check's v1.4): the stand-in page says when it asked the detection twice and which request answered (X-Voice-Asked,
X-Voice-Detect); the line names it, the summary counts asked twice, answered by the second and fell back; --rounds runs the languages
N times with one summary. The run check (4) (one more summary line) and the version check are rewritten on purpose.
"""
import base64, io, json, math, os, re, struct, sys, tempfile, urllib.error, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); REPO = os.path.dirname(EVAL)
APP = os.path.join(REPO, "src", "visitor", "app")
sys.path.insert(0, EVAL); sys.path.insert(0, APP); sys.path.insert(0, os.path.join(REPO, "src", "agents"))
for _k in [k for k in os.environ if k.startswith(("ECHO_", "SPEECH_", "VOICE"))] + ["CONTENT_SAFETY_ENDPOINT", "COSMOS_ENDPOINT", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY"]:
    os.environ.pop(_k, None)
os.environ["ECHO_HASH_SALT"] = "test-salt-69"; os.environ["VISITOR_PAGE"] = "https://page.test"
import run_voice_check as R
import voice
import core
from jinja2 import Environment, FileSystemLoader

results = []
def check(name, ok):
    results.append((name, bool(ok))); print(("ok   " if ok else "FAIL ") + name, flush=True)

env = Environment(loader=FileSystemLoader(os.path.join(APP, "templates")), autoescape=True)
ANSWERS = {"fr": "Le musée est ouvert aujourd'hui de 10 h à 18 h [1]. La dernière entrée est à 17 h 15, et les salles ferment à 17 h 45.",
           "zh": "博物馆今天10点至18点开放［1］。", "en": "The museum is open today from 10:00 to 18:00 [1]."}   # v1.1: fr in two sentences
ONE = {"fr": "Le musée est ouvert aujourd'hui de 10 h à 18 h [1].", "zh": ANSWERS["zh"], "en": ANSWERS["en"]}
for _L in voice.LANGS:                                                      # v1.1: every language, for the pace check (one sentence)
    ANSWERS.setdefault(_L, ANSWERS["en"])

def tone(seconds):
    n = int(16000 * seconds)
    pcm = b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * 330 * i / 16000))) for i in range(n))
    return b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE" + b"fmt " + struct.pack("<I", 16) + struct.pack("<HHIIHH", 1, 1, 16000, 32000, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm

class Page:
    """The live page, as the check sees it: POST /ask (the real answer card), POST /voice/speak (the ticket checked as the page checks it),
    POST /voice/text (the recording checked by voice.check_audio; the words 'recognised' are the answer's, with one word changed)."""
    def __init__(self, voice_on=True, seconds=20.0, clock=None, limits=None, undetected=(), fallback=None, twice=None):
        self.voice_on, self.seconds, self.urls, self.recordings = voice_on, seconds, [], []
        self.twice = dict(twice or {})                         # v1.4: the languages whose detection the page asks twice (which answered)
        self.fallback, self.sent = dict(fallback or {}), []    # v1.3: the languages the page falls back on (why), the headers each request carried
        self.undetected, self.spoken, self.hints = set(undetected), "", []   # v1.2: the language of the last answer read, the hints sent
        self.clock, self.limits, self.hits, self.parts, self.refused, self.lead_in = clock, limits or {}, {}, [], [], True
    def _limited(self, path):
        """v1.1: the page's own limit, as main._allowed keeps it (a minute, a visit), on the test's clock; the Retry-After as the page sends it."""
        if path not in self.limits:
            return None
        now = self.clock(); hist = [x for x in self.hits.get(path, []) if now - x < 60]; self.hits[path] = hist
        if len(hist) >= self.limits[path]:
            self.refused.append((path, now)); return str(max(1, int(60 - (now - hist[0])) + 1))
        hist.append(now); return None
    def open(self, req, timeout=None):
        url = req.full_url; self.urls.append(url)
        form = dict(urllib.parse.parse_qsl((req.data or b"").decode("utf-8"), keep_blank_values=True))
        path = urllib.parse.urlparse(url).path
        self.sent.append((path, {k.lower(): v for k, v in req.header_items()}))
        status, headers, body = 200, {}, b""
        wait = self._limited(path)
        if path == "/health" and req.data is None:                         # v1.1: read once, after the run
            body = json.dumps({"ok": True, "voice": {"on": self.voice_on, "lead_in": self.lead_in}}).encode()
        elif path == "/ask" and wait:
            body = env.get_template("ask.html").render(dict(core.build_context(form["lang"], form["lang"], None, form["q"], None, None, None,
                                                                               core.t(form["lang"], "too_many")))).encode("utf-8")   # the page: 200, its notice
        elif wait:
            status, headers = 429, {"Retry-After": wait}
        elif path == "/ask":
            lang = form["lang"]
            result = {"outcome": "answered", "reason": None, "answer": ANSWERS[lang], "answer_id": "c0ffee000001", "lang": lang,
                      "disclosure": core.t(lang, "title"), "sources": [], "shield": "clear"}
            ctx = core.build_context(lang, lang, result, form["q"], None, None, None, None)
            ctx["voice_answer"] = voice.answer_context(result, on=self.voice_on)
            body = env.get_template("answer.html").render(ctx).encode("utf-8")
        elif path == "/voice/speak":
            part = form.get("part", "all"); self.parts.append((form.get("lang"), part, form.get("fmt")))
            if form.get("fmt") == "wav": self.spoken = form.get("lang", "")
            first, rest = voice.split_first(form.get("text", ""), form.get("lang", "en"))     # v1.1: as the page cuts it
            words = {"first": first, "rest": rest}.get(part, form.get("text", ""))
            if not voice.ticket_ok(form.get("text"), form.get("lang"), form.get("exp"), form.get("sig")):
                status = 403
            elif "first" in form:
                status = 400                                                  # v1.1: the check never asks for the old disclosure field
            elif not words:
                status = 204
            elif form.get("fmt") == "wav":
                body = tone(self.seconds); headers = {"X-Voice-Chars": str(len(words))}
            else:
                body = b"ID3" + b"\x00" * (30000 if part != "first" else 9000); headers = {"X-Voice-Chars": str(len(words)), "X-Voice-Cached": "0"}
        elif path == "/voice/text":
            wav = base64.urlsafe_b64decode(form["audio"] + "=" * (-len(form["audio"]) % 4)); self.recordings.append(wav)
            ok, why, secs = voice.check_audio(wav)
            self.hints.append(form.get("lang"))                       # v1.2: the check sends no hint; the page detects the language
            L = self.spoken
            said = voice.spoken_text(ANSWERS[L], L).replace("musée", "musé").replace("museum", "museums")
            heard = ("fr", "") if L in self.undetected or L in self.fallback else (L, voice.TABLE[L]["locale"])   # not detected: the page's own language, no locale
            if L in self.fallback:
                headers = {"X-Voice-Stt": "short_" + self.fallback[L]}     # v1.3: the page used the real-time words (why), in its own language here
            headers = dict(headers, **({"X-Voice-Asked": "2", "X-Voice-Detect": self.twice[L]} if L in self.twice
                                       else {"X-Voice-Asked": "1", "X-Voice-Detect": "neither" if L in self.fallback else "first"}))   # v1.4
            body = json.dumps({"ok": True, "text": said, "lang": heard[0], "detected": heard[1]} if ok else {"ok": False, "reason": why}).encode()
        else:
            status = 404
        class Resp:
            def __init__(s): s.status, s.headers = status, H(headers)
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s): return body
        if status >= 400:
            raise urllib.error.HTTPError(url, status, "x", H(headers), None)
        return Resp()
class H(dict):
    def items(self): return list(dict.items(self))
class Clock:
    """v1.1: the test's clock - the check's pace and the page's limits run on it; sleeping moves it on (no real waiting)."""
    def __init__(self): self.t, self.slept = 0.0, []
    def __call__(self): return self.t
    def sleep(self, s): self.slept.append(round(s, 2)); self.t += max(0.0, s)

# 1 the answer card, read as the page writes it
_card = env.get_template("answer.html").render(dict(core.build_context("en", "en", {"outcome": "answered", "reason": None, "answer": ANSWERS["en"],
                                                                                    "answer_id": "c0ffee000002", "lang": "en", "disclosure": "x",
                                                                                    "sources": [], "shield": "clear"}, "q", None, None, None, None),
                                                    voice_answer=voice.answer_context({"answer": ANSWERS["en"], "lang": "en", "answer_id": "c0ffee000002"}, on=True)))
_f = R.voice_form(_card)
check("the check reads the answer card's voice form as the page writes it (the real template): the words read aloud, their language and "
      "ticket, the answer's id - and none on a card without voice (VOICE off)",
      _f is not None and _f["text"] == "The museum is open today from 10:00 to 18:00." and _f["lang"] == "en" and _f["answer_id"] == "c0ffee000002"
      and voice.ticket_ok(_f["text"], "en", _f["exp"], _f["sig"]) and R.voice_form(_card.replace('class="voice"', 'class="other"')) is None)
# 2 the recording sent back
_w = tone(20.0); _cut = R.first_seconds(_w)
check("a spoken answer longer than 15 s: its first 15 s are sent back, as a complete 16 kHz mono WAV the page accepts (voice.check_audio); "
      "a shorter one is sent whole",
      R.wav_seconds(_w) == 20.0 and R.wav_seconds(_cut) == 15.0 and voice.check_audio(_cut) == (True, "", 15.0)
      and R.first_seconds(tone(4.0)) == tone(4.0))
# 3 the words that match
check("words matching: the recognised words that are the answer's (case aside, each counted as often as the answer has it); Chinese and "
      "Japanese compared character by character",
      R.match("The museum is OPEN today", "the museum is open today from 10:00", "en") == {"recognised": 5, "matched": 5, "pct": 100.0}
      and R.match("the the museums", "the museum", "en") == {"recognised": 3, "matched": 1, "pct": 33.3}
      and R.match("博物馆今天开放", "博物馆今天10点至18点开放。", "zh") == {"recognised": 7, "matched": 7, "pct": 100.0}
      and R.match("", "x", "fr")["pct"] == 0.0)
# 4 a run, as on the dev box
_out = io.StringIO(); _p = Page(); _tmp = os.path.join(tempfile.mkdtemp(), "voice_check_test.json")
_code = R.main(["--langs", "fr,zh", "--pause", "0", "--out", _tmp], opener=_p, out_print=lambda s: _out.write(s + "\n"))
_lines = _out.getvalue().splitlines(); _doc = json.load(open(_tmp, encoding="utf-8"))
_ff, _fr = voice.split_first(voice.spoken_text(ANSWERS["fr"], "fr"), "fr")
check("a run on the page: per language the answer, its first sentence's speech, its whole speech (bytes, seconds, characters), its first 15 s recognised back (words matching), the language heard, the first sound and the whole loop's seconds; a summary line for all, one for the first sound and one for the language; every figure in the file; only the page's three routes are called",
      _code == 0 and len(_lines) == 9 and _lines[7] == "detection (v1.4): asked twice 0 of 2, answered by the second 0; fell back 0 of 2" and _lines[6] == "fresh (v1.3): questions past the answer cache, speech past the voice cache (0 with speech from the cache); fell back 0 of 2 (0 after a timeout)" and "| heard as fr-FR | first sound " in _lines[0] and "| heard as zh-CN | first sound " in _lines[1]
      and _lines[5].startswith("language (v1.2): detected 2 of 2 with no hint; recognition, median ") and _lines[5].endswith(" s (26 Oct, the language given: 2.31 s)") and _lines[0].startswith("fr  answered  ask ") and "| first sentence " in _lines[0] and f" s, {len(_ff)} chars | speech " in _lines[0]
      and " chars, 29 KB MP3, 20.0 s of audio | back " in _lines[0] and "(its first 15 s): " in _lines[0] and " words match (" in _lines[0]
      and "| first sound " in _lines[0] and ", loop " in _lines[0] and "| one sentence, read whole | " in _lines[1] and " chars match (" in _lines[1]
      and _lines[2].startswith("all 2: 2 spoke and were recognised; ") and _lines[3].startswith("first sound (v1.1): the first sentence's speech ")
      and "1 of 2 answers read in two parts" in _lines[3] and "paced 0.0 s a language; 0 retried" in _lines[3]
      and _doc["summary"]["spoke_and_recognised"] == 2 and _doc["results"][0]["chars"] == len(voice.spoken_text(ANSWERS["fr"], "fr"))
      and _doc["results"][0]["words_recognised"] > 0 and _doc["results"][0]["words_matched"] == _doc["results"][0]["words_recognised"] - 1
      and all(u.startswith("https://page.test/") for u in _p.urls) and {u.split("page.test")[1] for u in _p.urls} == {"/ask", "/voice/speak", "/voice/text", "/health"}
      and all(R.wav_seconds(w) <= 15.0 for w in _p.recordings))
_r0, _r1 = _doc["results"]
_p2 = Page(); _p2.lead_in = False; _out4b = io.StringIO()
R.main(["--langs", "en", "--pause", "0", "--out", _tmp], opener=_p2, out_print=lambda s: _out4b.write(s + "\n"))
check("after the run the page's /health says whether Speech took the 0.4 s silent lead-in (on), or refused it and the page reads without it",
      _lines[4] == "the page's /health: voice on, the silent lead-in on - Speech took the 0.4 s silence"
      and "the silent lead-in OFF - Speech refused the silence element; answers are read without it" in _out4b.getvalue()
      and [u.split("page.test")[1] for u in _p.urls].count("/health") == 1)
check("the first sound (v1.1): a two-sentence answer's first sentence is asked for first (part=first, cut as the page cuts it) and timed; "
      "then the whole answer, MP3 and WAV; a one-sentence answer is read whole (part=all), its first sound the whole speech; the first "
      "sound after the question is the recognition, the answer and the first sentence; the old disclosure field is never sent",
      _p.parts == [("fr", "first", "mp3"), ("fr", "all", "mp3"), ("fr", "all", "wav"), ("zh", "all", "mp3"), ("zh", "all", "wav")]
      and _r0["parts"] == 2 and _r0["first_chars"] == len(_ff) and _fr and _r0["chars_read"] == len(_ff) + 1 + len(_fr)
      and _r0["first_sound_s"] == round(_r0["recognise_s"] + _r0["ask_s"] + _r0["first_s"], 2)
      and _r1["parts"] == 1 and _r1["first_s"] == _r1["speak_s"] and _doc["summary"]["two_part_answers"] == 1
      and _doc["summary"]["first_s_max"] == max(_r0["first_s"], _r1["first_s"]) and _doc["pause_s"] == 0.0)
_out2 = io.StringIO()
_code2 = R.main(["--langs", "en", "--pause", "0", "--out", _tmp], opener=Page(voice_on=False), out_print=lambda s: _out2.write(s + "\n"))
_R_PAGE = R.PAGE; R.PAGE = ""
_code3 = R.main(["--langs", "en"], opener=Page(), out_print=lambda s: None); R.PAGE = _R_PAGE
check("the page's voice off: the check stops at once and says so (exit 2); no page address set: it does not start (exit 2)",
      _code2 == 2 and "NOT STARTED: the answer has no voice form" in _out2.getvalue() and _code3 == 2)
check('the questions: one per language, the twelve of the page (v1.4, the v1.3, v1.2, v1.1 and v1.0 lines kept)',
      set(R.QUESTIONS) == set(R.LANGS) == set(voice.LANGS) and R.VERSION.startswith("voice-check-v1.4-")
      and "# voice-check-v1.3-2026-10-26 (unit 75)" in open(R.__file__, encoding="utf-8").read()
      and "# voice-check-v1.2-2026-10-26 (unit 73)" in open(R.__file__, encoding="utf-8").read()
      and "# voice-check-v1.1-2026-10-26 (unit 71)" in open(R.__file__, encoding="utf-8").read()
      and "# voice-check-v1.0-2026-10-26 (unit 69)" in open(R.__file__, encoding="utf-8").read())
# 5 the page's limits and the pace (v1.1; the brief's item 6, revised 14:26: Alex's run at 14:24 met the limit at the sixth language)
_main = open(os.path.join(APP, "main.py"), encoding="utf-8").read()
_lim = {"/ask": core.RATE_PER_MINUTE, "/voice/text": core.RATE_PER_MINUTE,
        "/voice/speak": int(re.search(r"^VOICE_SPEAK_PER_MINUTE = (\d+) \* core\.RATE_PER_MINUTE", _main, re.M).group(1)) * core.RATE_PER_MINUTE}
check("the pace comes from the page's own limits, read from its code (10 questions, 10 recordings and 30 read-alouds a minute a visit) "
      "and a language's calls (1, 1 and 3): 10 languages a minute, one every 6 s - the default is 7 s from one start to the next",
      R.PAGE_LIMITS == _lim == {"/ask": 10, "/voice/text": 10, "/voice/speak": 30} and R.CALLS_PER_LANG == {"/ask": 1, "/voice/text": 1, "/voice/speak": 3}
      and R.LANGS_PER_MINUTE == 10 and R.PACE_S == 7.0 and R.main.__defaults__ is not None)
_ck = Clock(); _pp = Page(seconds=4.0, clock=_ck, limits=dict(_lim)); _out5 = io.StringIO()
_code5 = R.main(["--out", _tmp], opener=_pp, out_print=lambda s: _out5.write(s + "\n"), sleep=_ck.sleep, clock=_ck)
_asks = [u for u in _pp.urls if u.endswith("/ask")]
check("one run of the 12 at the default pace never meets the page's limits - a stand-in page that enforces them, answering instantly "
      "(the worst case): no 429, nothing retried, the languages 7 s apart (77 s from the first to the last)",
      _code5 == 0 and _pp.refused == [] and len(_asks) == 12 and _ck.t == 77.0 and "12 spoke and were recognised" in _out5.getvalue()
      and "paced 7.0 s a language; 0 retried" in _out5.getvalue() and json.load(open(_tmp, encoding="utf-8"))["page_limits"] == _lim)
_ck = Clock(); _pp = Page(seconds=4.0, clock=_ck, limits=dict(_lim)); _out6 = io.StringIO()
_code6 = R.main(["--pause", "4", "--out", _tmp], opener=_pp, out_print=lambda s: _out6.write(s + "\n"), sleep=_ck.sleep, clock=_ck)
_l6 = _out6.getvalue().splitlines(); _d6 = json.load(open(_tmp, encoding="utf-8"))
_ret = [r for r in _d6["results"] if r.get("retried")]
check("a 429 is waited out and that language run once more, its line saying so: at --pause 4 (faster than the page allows) the eleventh "
      "question meets the limit - the page's notice in place of an answer - and the check waits the minute, then the language answers",
      _code6 == 0 and len(_ret) >= 1 and _ret[0]["retried"]["after"] == "the page's notice" and _ret[0]["retried"]["waited_s"] == 60.0
      and _ret[0]["voice"] == "ok" and any("| retried once after the page's notice (waited 60 s)" in x for x in _l6)
      and "12 spoke and were recognised" in _out6.getvalue() and f"{len(_ret)} retried after the page's limit" in _out6.getvalue())
_ck = Clock(); _pp = Page(seconds=4.0, clock=_ck, limits={"/voice/speak": 2}); _out7 = io.StringIO()
_code7 = R.main(["--langs", "en,de", "--out", _tmp], opener=_pp, out_print=lambda s: _out7.write(s + "\n"), sleep=_ck.sleep, clock=_ck)
_d7 = json.load(open(_tmp, encoding="utf-8"))["results"]
check("a read-aloud refused with 429: the page's Retry-After is waited (not the whole minute) and the language run once more; a second "
      "refusal is reported as it is, never hidden",
      _code7 == 0 and _d7[1]["retried"] == {"after": "HTTP 429", "waited_s": 54.0} and _d7[1]["voice"] == "ok" and 54.0 in _ck.slept
      and "de  answered  ask " in _out7.getvalue() and "| retried once after HTTP 429 (waited 54 s)" in _out7.getvalue())
_ck = Clock(); _pp = Page(seconds=4.0, clock=_ck, limits={"/voice/speak": 1}); _out8 = io.StringIO()
_code8 = R.main(["--langs", "en", "--out", _tmp], opener=_pp, out_print=lambda s: _out8.write(s + "\n"), sleep=_ck.sleep, clock=_ck)
check("a language still refused after its one retry: its line says so (no WAV, HTTP 429, retried once) and the run exits 1",
      _code8 == 1 and "en  answered  no WAV (HTTP 429) | retried once after HTTP 429 (waited 61 s)" in _out8.getvalue())

# 6 v1.2 (unit 73): the language detected with no hint
_ck = Clock(); _p9 = Page(seconds=4.0, clock=_ck); _out9 = io.StringIO()
_code9 = R.main(["--out", _tmp], opener=_p9, out_print=lambda s: _out9.write(s + "\n"), sleep=_ck.sleep, clock=_ck)
_d9 = json.load(open(_tmp, encoding="utf-8"))
check("v1.2: every recording goes back with no language hint (lang empty) - the page detects it; each of the twelve lines says the locale "
      "heard, and the summary 'detected 12 of 12', with the recognition's median beside 26 Oct's 2.31 s (the language given); every figure in the file",
      _code9 == 0 and _p9.hints == [""] * 12 and all(f"| heard as {voice.TABLE[L]['locale']} |" in _out9.getvalue() for L in voice.LANGS)
      and "language (v1.2): detected 12 of 12 with no hint; recognition, median " in _out9.getvalue() and _d9["summary"]["detected"] == 12
      and _d9["summary"]["recognise_s_26oct"] == 2.31 and all(r["detected"] and r["heard_locale"] == voice.TABLE[r["lang"]]["locale"] for r in _d9["results"]))
_ck = Clock(); _p10 = Page(seconds=4.0, clock=_ck, undetected={"zh", "nl"}); _out10 = io.StringIO()
_code10 = R.main(["--langs", "fr,nl,zh", "--out", _tmp], opener=_p10, out_print=lambda s: _out10.write(s + "\n"), sleep=_ck.sleep, clock=_ck)
check("a language the page did not detect (it fell back to its own) is never counted: its line says 'language NOT detected (the page's "
      "fallback: fr)', the summary 'detected 1 of 3', and the run exits 1 - even French, heard as the fallback, would not count without a locale",
      _code10 == 1 and "language NOT detected (the page's fallback: fr)" in _out10.getvalue().split("\n")[1]
      and "language NOT detected (the page's fallback: fr)" in _out10.getvalue().split("\n")[2] and "| heard as fr-FR |" in _out10.getvalue().split("\n")[0]
      and "detected 1 of 3 with no hint" in _out10.getvalue() and "3 spoke and were recognised" in _out10.getvalue())

# 7 v1.3 (unit 75): fresh by default; a fallback named and counted
_p11 = Page(seconds=4.0); _out11 = io.StringIO()
_code11 = R.main(["--langs", "fr,en", "--pause", "0", "--out", _tmp], opener=_p11, out_print=lambda s: _out11.write(s + "\n"))
_asks11 = [h for p, h in _p11.sent if p == "/ask"]; _speaks11 = [h for p, h in _p11.sent if p == "/voice/speak"]
_p12 = Page(seconds=4.0); _out12 = io.StringIO()
_code12 = R.main(["--langs", "fr,en", "--pause", "0", "--use-cache", "--out", _tmp], opener=_p12, out_print=lambda s: _out12.write(s + "\n"))
_d12 = json.load(open(_tmp, encoding="utf-8"))
check("v1.3: fresh by default - every question goes past the answer cache (X-Echo-Cache: bypass, as the question runner sends) and every "
      "clip past the voice cache (X-Voice-Cache: bypass); --use-cache sends neither and says so; the file says which",
      _code11 == 0 and len(_asks11) == 2 and all(h.get("x-echo-cache") == "bypass" for h in _asks11) and len(_speaks11) == 5
      and all(h.get("x-voice-cache") == "bypass" for h in _speaks11) and "fresh (v1.3): questions past the answer cache, speech past the voice cache" in _out11.getvalue()
      and _code12 == 0 and not any("x-echo-cache" in h or "x-voice-cache" in h for _p, h in _p12.sent)
      and "cached (v1.3, --use-cache): the answer and voice caches kept" in _out12.getvalue() and _d12["fresh"] is False)
_ck = Clock(); _p13 = Page(seconds=4.0, clock=_ck, fallback={"pt": "timeout", "ko": "http_503"}); _out13 = io.StringIO()
_code13 = R.main(["--langs", "fr,pt,ko", "--out", _tmp], opener=_p13, out_print=lambda s: _out13.write(s + "\n"), sleep=_ck.sleep, clock=_ck)
_l13 = _out13.getvalue().splitlines(); _d13 = json.load(open(_tmp, encoding="utf-8"))
check("v1.3: a recognition the page fell back on is named on its line - 'fell back after a timeout, heard in fr', 'fell back after HTTP "
      "503, heard in fr' - never counted as detected; the summary counts the fallbacks (2 of 3, 1 after a timeout) and the run exits 1",
      _code13 == 1 and "| heard as fr-FR |" in _l13[0] and "| fell back after a timeout, heard in fr |" in _l13[1] and "| fell back after HTTP 503, heard in fr |" in _l13[2]
      and "detected 1 of 3 with no hint" in _out13.getvalue() and "fell back 2 of 3 (1 after a timeout)" in _out13.getvalue()
      and _d13["summary"]["fell_back"] == 2 and _d13["summary"]["fell_back_timeout"] == 1 and _d13["summary"]["detected"] == 1
      and [r.get("fell_back") for r in _d13["results"]] == ["", "timeout", "http_503"])

# 8 v1.4 (unit 76): asked twice named and counted; --rounds
_ck = Clock(); _p14 = Page(seconds=4.0, clock=_ck, fallback={"pt": "timeout"}, twice={"fr": "second", "pt": "neither", "ko": "first"}); _out14 = io.StringIO()
_code14 = R.main(["--langs", "fr,pt,ko,en", "--out", _tmp], opener=_p14, out_print=lambda s: _out14.write(s + "\n"), sleep=_ck.sleep, clock=_ck)
_l14 = _out14.getvalue().splitlines(); _d14 = json.load(open(_tmp, encoding="utf-8"))
check("v1.4: a line says when the page asked the detection twice and which request answered - 'heard as fr-FR (asked twice: the second "
      "answered)', a fallback's '(asked twice: neither answered)' - and nothing when it was asked once; a summary line counts asked twice, "
      "answered by the second and fell back (3, 1 and 1 of 4); every figure in the file",
      _code14 == 1 and "| heard as fr-FR (asked twice: the second answered) |" in _l14[0]
      and "| fell back after a timeout, heard in fr (asked twice: neither answered) |" in _l14[1]
      and "| heard as ko-KR (asked twice: the first answered) |" in _l14[2] and "| heard as en-GB |" in _l14[3]
      and "detection (v1.4): asked twice 3 of 4, answered by the second 1; fell back 1 of 4" in _l14
      and (_d14["summary"]["asked_twice"], _d14["summary"]["answered_by_second"], _d14["summary"]["fell_back"]) == (3, 1, 1)
      and [(r["asked_twice"], r["detect_by"]) for r in _d14["results"]] == [(True, "second"), (True, "neither"), (True, "first"), (False, "first")])
_ck = Clock(); _p15 = Page(seconds=4.0, twice={"zh": "second"}); _out15 = io.StringIO()
_code15 = R.main(["--langs", "fr,zh", "--rounds", "2", "--pause", "7", "--out", _tmp], opener=_p15, out_print=lambda s: _out15.write(s + "\n"), sleep=_ck.sleep, clock=_ck)
_l15 = _out15.getvalue().splitlines(); _d15 = json.load(open(_tmp, encoding="utf-8"))
check("v1.4: --rounds 2 runs the languages twice - each line says its round - with one summary across both rounds (the earlier summary "
      "lines kept, their counts over all four questions), paced between every question, rounds and every question's round in the file",
      _code15 == 0 and len(_l15) == 11 and [x.split(" ")[:3] for x in _l15[:4]] == [["round", "1:", "fr"], ["round", "1:", "zh"], ["round", "2:", "fr"], ["round", "2:", "zh"]]
      and _l15[4].startswith("all 4: 4 spoke and were recognised; ") and "detected 4 of 4 with no hint" in _out15.getvalue()
      and "detection (v1.4): asked twice 2 of 4, answered by the second 2; fell back 0 of 4 | 2 rounds of 2" in _l15
      and _ck.slept == [7.0, 7.0, 7.0] and _d15["rounds"] == 2 and [r["round"] for r in _d15["results"]] == [1, 1, 2, 2]
      and _d15["summary"]["languages"] == 4 and _l15[-1].startswith("written "))

bad = [n for n, ok in results if not ok]
print(f"{len(results) - len(bad)} ok, {len(bad)} failed")
sys.exit(1 if bad else 0)
