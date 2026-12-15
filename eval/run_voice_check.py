"""run_voice_check.py - the guide's voice, measured on the live page (unit 69, 26 Oct 2026; the brief's item 12). Dev box only.

It uses only the live visitor page, as a phone would - no Speech key, no Azure call of its own: one question per language, for each of
the twelve languages of the page:
  1. the question, asked as the page asks it (POST /ask), and the answer's voice form read from the answer card (its words and ticket);
  2. the spoken answer, made as a phone gets it (POST /voice/speak, MP3): its bytes and the seconds it took, and the characters read
     (the cost model's measure: text to speech is priced per character);
  3. the same answer as WAV (16 kHz mono) and its first 15 seconds recognised back in the same language (POST /voice/text): how many
     of the recognised words are words of the answer's text (Chinese and Japanese: characters), and the seconds it took;
  4. the whole loop's seconds - what a visitor waits for: the recognition, the answer and the speech.
A summary line per language and one for all twelve; the file (--out) keeps every figure. Reported as measured, never rounded up.

v1.1:
  - the first sound: the page (v0.7.1) reads an answer's first sentence first (POST /voice/speak part=first) and the rest after it, so
    the check times the first sentence's speech too - "first sentence" in each line - and the first sound after the question: the
    recognition, the answer and the first sentence's speech (on a phone, add the second of quiet that ends the listening and the 0.4 s
    silent lead-in; neither is measured here). A one-sentence answer is read whole (part=all): its first sound is the whole speech.
  - the page's own rate limit is never met: a visit may make 10 questions, 10 recordings and 30 read-alouds a minute (core.RATE_PER_MINUTE,
    main.VOICE_SPEAK_PER_MINUTE); a language here makes 1, 1 and 3 (2 for a one-sentence answer), so at most 10 languages a minute -
    one every 6 s. The default pace is 7 s from one language's start to the next's (6 s and 1 s for the network); a language that
    takes longer is not held back. Alex's run at 14:24 on 26 Oct (--pause 4 s after each language, against v0.7.0's 10 read-alouds a
    minute and 2 a language) met the limit at the sixth language. A 429 (or the page's "too many" notice instead of an answer) is
    waited out - the page's Retry-After, else the minute - and that language is run once more; its line says so.

v1.2 (unit 73, 26 Oct 2026; visitor page v0.7.2 - the language detected): the answer's audio goes back to POST /voice/text with NO
language hint (lang empty): the page has Speech's fast transcription detect it among the twelve, and the check counts a language as
detected only when the page names the locale it detected and it is the language spoken - never the page's fallback. Each line says
"heard as <locale>" (or "language NOT detected"); the summary says "detected n of 12" and puts the recognition's median seconds beside
26 Oct's (2.31 s, voice-check v1.0 at 14:24: the short-audio call with the language given - decisions log 26 Oct 14:26). Reported as
measured, never rounded up.

v1.3 (unit 75, 26 Oct 2026; visitor page v0.7.3 - a slow moment never leaves a visitor without an answer): fresh by default - the
questions go past the answer cache (X-Echo-Cache: bypass, as the question runner sends) and the speech past the voice cache
(X-Voice-Cache: bypass), so the answer, the first sound and the recognition are a fresh question's (Alex's run at 20:26 answered from
the cache: its questions had been asked at 18:40); --use-cache keeps the caches, and a clip that still came from one says "(cached)" on
its line. Both recognitions start together on the page; a recognition the page fell back on (fast transcription not in time or
failing, so the real-time words went on, in the browser's language, else the page's - the page says which it used and why in
X-Voice-Stt: fast, or short_timeout, short_http_503, ...) is never counted as detected: its line says "fell back after a timeout, heard
in <language>" and the summary counts the fallbacks.

v1.4 (unit 76, 27 Oct 2026; visitor page v0.7.4 - a slow language detection is asked again): the page says how many detection
requests it sent (X-Voice-Asked) and which answered (X-Voice-Detect: first, second, neither); a line says "asked twice: the second
answered" (or the first, or neither) when it was, and a summary line counts asked twice, answered by the second and fell back.
--rounds N runs the twelve N times (default 1; each line then says its round) with one summary across all rounds - the earlier
summary lines kept, their counts over every round.

    python run_voice_check.py --out voice_check_75.json                (dev box, in the eval folder, VISITOR_PAGE set to Front Door)
    python run_voice_check.py --langs fr,en --out voice_check_try.json  (two languages only)
    python run_voice_check.py --rounds 2 --out voice_check_76.json      (v1.4: the twelve twice, one summary)

Exit 0 when every language spoke, was recognised and its language detected; 1 when one did not; 2 when the page's voice is off (no voice
form on the answer).
"""
import argparse, base64, collections, html, http.cookiejar, json, os, re, statistics, struct, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request

VERSION = "voice-check-v1.4-2026-10-27"   # unit 76: asked twice named and counted; --rounds
# voice-check-v1.3-2026-10-26 (unit 75): fresh answers and speech by default (--use-cache); a fallback named and counted
# voice-check-v1.2-2026-10-26 (unit 73): no language hint - the language detected, "detected n of 12"
# voice-check-v1.1-2026-10-26 (unit 71): the first sound; the pace from the page's limits; a 429 waited out and retried once
# voice-check-v1.0-2026-10-26 (unit 69): one question per language - the answer, its speech, its first 15 s recognised back, the loop
HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.environ.get("VISITOR_PAGE", "")
LANGS = ["fr", "en", "es", "de", "it", "pt", "nl", "zh", "ja", "ko", "ar", "ru"]
QUESTIONS = {   # one per language, the same question everywhere (the opening hours: short, and answered every day)
    "fr": "Quels sont les horaires d'ouverture aujourd'hui ?", "en": "What are the opening hours today?",
    "es": "¿Cuál es el horario de apertura hoy?", "de": "Wie sind heute die Öffnungszeiten?", "it": "Qual è l'orario di apertura oggi?",
    "pt": "Qual é o horário de abertura hoje?", "nl": "Wat zijn de openingstijden vandaag?", "zh": "今天的开放时间是几点？",
    "ja": "今日の開館時間は何時ですか？", "ko": "오늘 개관 시간이 어떻게 되나요?", "ar": "ما هي ساعات العمل اليوم؟", "ru": "Какие сегодня часы работы музея?"}
CJK = {"zh", "ja"}
MAX_S = 15.0
UA = {"User-Agent": "voice-check/1.4 (Mozilla/5.0; like a phone)"}
FRESH_ASK = {"X-Echo-Cache": "bypass"}       # v1.3: the guide, not the answer cache (the question runner's header)
FRESH_SPEAK = {"X-Voice-Cache": "bypass"}    # v1.3: Speech, not the voice cache (the page keeps the new clip for visitors)
RECOGNISE_S_26OCT = 2.31    # v1.2: recognised back, median, 26 Oct 14:24 (voice-check v1.0; the short-audio call, the language given) - decisions log 26 Oct 14:26
# v1.1: the page's limits, a minute a visit (src/visitor/app: core.RATE_PER_MINUTE; main.VOICE_SPEAK_PER_MINUTE = 3 x it), and what one
# language here asks of each - the default pace comes from them (eval/tests/test_voice_check.py checks them against the page's code)
PAGE_LIMITS = {"/ask": 10, "/voice/text": 10, "/voice/speak": 30}
CALLS_PER_LANG = {"/ask": 1, "/voice/text": 1, "/voice/speak": 3}
WINDOW_S, MARGIN_S = 60.0, 1.0
LANGS_PER_MINUTE = min(PAGE_LIMITS[k] // CALLS_PER_LANG[k] for k in PAGE_LIMITS)      # 10
PACE_S = WINDOW_S / LANGS_PER_MINUTE + MARGIN_S                                        # 7.0 s from one language's start to the next's


def opener_with_cookies():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def post(opener, path: str, form: dict, timeout: float = 120.0, headers: dict | None = None) -> tuple:
    """(status, headers in lower case, body bytes, seconds) - one form post to the page, as the page's own forms send it (v1.3: with
    `headers` added - the cache bypasses)."""
    data = urllib.parse.urlencode(form).encode("utf-8")
    req = urllib.request.Request(PAGE.rstrip("/") + path, data=data, headers=dict(UA, **{"Content-Type": "application/x-www-form-urlencoded"}, **(headers or {})))
    t0 = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as r:
            body = r.read()
            status = getattr(r, "status", 200)
            headers = {k.lower(): v for k, v in (r.headers.items() if getattr(r, "headers", None) else [])}
    except urllib.error.HTTPError as ex:
        body, status = b"", ex.code
        headers = {k.lower(): v for k, v in (ex.headers.items() if getattr(ex, "headers", None) else [])}   # v1.1: a 429's Retry-After
    return status, headers, body, round(time.perf_counter() - t0, 2)


def voice_form(page: str) -> dict | None:
    """The answer card's voice form: its words and their ticket (text, lang, exp, sig, answer_id) - None when the page shows none."""
    m = re.search(r'<form class="voice"[^>]*>(.*?)</form>', page, re.S)
    if not m:
        return None
    f = {k: html.unescape(v) for k, v in re.findall(r'<input type="hidden" name="([a-z_]+)" value="([^"]*)"', m.group(1))}
    return f if f.get("text") and f.get("sig") else None


def voice_parts(page: str) -> int:
    """v1.1: how the page reads the answer - 2 (the first sentence, then the rest) or 1 (whole); a v0.7.0 page says nothing: 1."""
    m = re.search(r'<form class="voice"[^>]*\bdata-parts="(\d)"', page)
    return int(m.group(1)) if m and m.group(1) in ("1", "2") else 1


def retry_after(headers: dict) -> float | None:
    """v1.1: a 429's Retry-After in seconds (the page sends whole seconds), None when it sends none."""
    try:
        return max(1.0, float(headers.get("retry-after", "")))
    except ValueError:
        return None


def lead_in_line(opener) -> str:
    """v1.1: after the run, the page's /health says whether Speech took the 0.4 s silent lead-in (the page leaves it off after a 400)."""
    req = urllib.request.Request(PAGE.rstrip("/") + "/health", headers=UA)
    try:
        with opener.open(req, timeout=30.0) as r:
            st, body = getattr(r, "status", 200), r.read()
    except urllib.error.HTTPError as ex:
        st, body = ex.code, b""
    try:
        v = json.loads(body.decode("utf-8")).get("voice", {}) if st == 200 else {}
    except ValueError:
        v = {}
    if "lead_in" not in v:
        return f"the page's /health: no lead-in state (HTTP {st})"
    return ("the page's /health: voice " + ("on" if v.get("on") else "off") + ", the silent lead-in "
            + ("on - Speech took the 0.4 s silence" if v["lead_in"] else "OFF - Speech refused the silence element; answers are read without it"))


def wav_seconds(b: bytes) -> float:
    if len(b) < 44 or b[:4] != b"RIFF":
        return 0.0
    rate = struct.unpack("<I", b[24:28])[0]; ch = struct.unpack("<H", b[22:24])[0]; bits = struct.unpack("<H", b[34:36])[0]
    data = b.find(b"data")
    n = len(b) - (data + 8) if data > 0 else 0
    return round(n / max(1, rate * ch * bits // 8), 2)


def first_seconds(b: bytes, seconds: float = MAX_S) -> bytes:
    """The WAV's first `seconds` (the page recognises 15 s at most), as a complete 16 kHz mono 16-bit file."""
    data = b.find(b"data")
    pcm = b[data + 8:] if data > 0 else b""
    pcm = pcm[: int(16000 * 2 * seconds)]
    fmt = struct.pack("<HHIIHH", 1, 1, 16000, 32000, 2, 16)
    return b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE" + b"fmt " + struct.pack("<I", 16) + fmt + b"data" + struct.pack("<I", len(pcm)) + pcm


def units(text: str, lang: str) -> list:
    """What is compared: words (case and accents as written, case folded), or each character for Chinese and Japanese."""
    t = unicodedata.normalize("NFKC", text or "").casefold()
    if lang in CJK:
        return [c for c in t if c.isalnum()]
    return re.findall(r"\w+", t)


def match(recognised: str, answer: str, lang: str) -> dict:
    """How many of the recognised words (characters for zh, ja) are words of the answer's text - each counted as often as the answer has it."""
    r, a = collections.Counter(units(recognised, lang)), collections.Counter(units(answer, lang))
    got = sum((r & a).values()); n = sum(r.values())
    return {"recognised": n, "matched": got, "pct": round(100.0 * got / n, 1) if n else 0.0}


def why(fell: str) -> str:
    """v1.3: why the page fell back, as a line says it."""
    return "a timeout" if fell == "timeout" else (fell.replace("http_", "HTTP ") if fell.startswith("http_") else fell)


def check_one(opener, lang: str, fresh: bool = True) -> dict:
    out = {"lang": lang, "question": QUESTIONS[lang]}
    ha, hs = (FRESH_ASK, FRESH_SPEAK) if fresh else ({}, {})     # v1.3: fresh by default
    st, hd, body, s_ask = post(opener, "/ask", {"q": QUESTIONS[lang], "lang": lang, "ref": ""}, headers=ha)
    page = body.decode("utf-8", "replace")
    out["ask_s"] = s_ask
    m = re.search(r'<section id="answer" class="answer-card (answered|refused)', page)
    out["outcome"] = (m.group(1) if m else "error") if st == 200 else f"http_{st}"
    if st == 429 or (st == 200 and not m and '<p class="notice"' in page):     # v1.1: the page's limit on questions (its notice, no answer)
        out["voice"] = "no answer (the page's notice: too many questions)" if st == 200 else "no answer (HTTP 429)"
        out["limited"] = {"what": "the page's notice" if st == 200 else "HTTP 429", "retry_after": retry_after(hd)}
        return out
    form = voice_form(page) if st == 200 else None
    if form is None:
        out["voice"] = "no voice form on the answer (VOICE off?)"
        return out
    out["answer_id"], out["chars"], out["parts"] = form.get("answer_id", ""), len(form["text"]), voice_parts(page)
    # v1.1: the first sound - the first sentence, as the page asks for it first (the whole answer when it is one sentence)
    st, hd, mp3, s_first = post(opener, "/voice/speak", dict(form, part="first" if out["parts"] == 2 else "all", fmt="mp3"), headers=hs)
    if st == 429:
        out["voice"] = "no speech (HTTP 429)"; out["limited"] = {"what": "HTTP 429", "retry_after": retry_after(hd)}
        return out
    out.update({"first_status": st, "first_s": s_first, "first_chars": int(hd.get("x-voice-chars", "0") or 0), "first_cached": hd.get("x-voice-cached") == "1"})
    if st != 200:
        out["voice"] = f"no speech (HTTP {st})"
        return out
    if out["parts"] == 2:
        st, hd, mp3, s_mp3 = post(opener, "/voice/speak", dict(form, part="all", fmt="mp3"), headers=hs)
    else:
        s_mp3 = s_first
    out.update({"speak_status": st, "speak_s": s_mp3, "mp3_bytes": len(mp3), "chars_read": int(hd.get("x-voice-chars", "0") or 0),
                "cached": hd.get("x-voice-cached") == "1"})
    if st == 429:
        out["voice"] = "no speech (HTTP 429)"; out["limited"] = {"what": "HTTP 429", "retry_after": retry_after(hd)}
        return out
    if st != 200:
        out["voice"] = f"no speech (HTTP {st})"
        return out
    st, hd, wav, _ = post(opener, "/voice/speak", dict(form, part="all", fmt="wav"), headers=hs)
    if st == 429:
        out["voice"] = "no WAV (HTTP 429)"; out["limited"] = {"what": "HTTP 429", "retry_after": retry_after(hd)}
        return out
    out["audio_s"] = wav_seconds(wav) if st == 200 else 0.0
    if st != 200 or not out["audio_s"]:
        out["voice"] = f"no WAV (HTTP {st})"
        return out
    cut = first_seconds(wav)
    out["sent_back_s"] = wav_seconds(cut)
    st, hd, rb, s_rec = post(opener, "/voice/text", {"audio": base64.urlsafe_b64encode(cut).decode("ascii").rstrip("="), "lang": ""})   # v1.2: no hint
    out["recognise_s"] = s_rec
    out["stt"] = hd.get("x-voice-stt", "")                            # v1.3: which recognition the page used and why
    out["fell_back"] = out["stt"][6:] if out["stt"].startswith("short_") else ""    # the real-time words: timeout, http_503, empty, ...
    out["asked_twice"] = hd.get("x-voice-asked", "") == "2"          # v1.4: the page asked the detection a second time
    out["detect_by"] = hd.get("x-voice-detect", "")                  # v1.4: which detection request answered (first, second, neither)
    if st == 429:
        out["voice"] = "not recognised (HTTP 429)"; out["limited"] = {"what": "HTTP 429", "retry_after": retry_after(hd)}
        return out
    try:
        j = json.loads(rb.decode("utf-8")) if st == 200 else {}
    except ValueError:
        j = {}
    if not j.get("ok"):
        out["voice"] = ("not recognised (" + str(j.get("reason") or f"HTTP {st}") + ")" + (f", after falling back after {why(out['fell_back'])}" if out["fell_back"] else "")
                        + twice(out))                                # v1.4
        return out
    mm = match(j.get("text", ""), form["text"], lang)
    out.update({"recognised_chars": len(j.get("text", "")), "words_recognised": mm["recognised"], "words_matched": mm["matched"], "words_pct": mm["pct"]})
    # v1.2: the language - detected only when the page names the locale Speech detected and it is the language spoken (never the fallback)
    out.update({"heard_locale": str(j.get("detected") or ""), "heard_lang": str(j.get("lang") or "")})
    out["detected"] = bool(out["heard_locale"]) and out["heard_lang"] == lang and not out["fell_back"]   # v1.3: a fallback is never detected
    out["loop_s"] = round(out["recognise_s"] + out["ask_s"] + out["speak_s"], 2)
    out["first_sound_s"] = round(out["recognise_s"] + out["ask_s"] + out["first_s"], 2)    # v1.1: the first sound after the question
    out["voice"] = "ok"
    return out


def line(r: dict) -> str:
    rt = r.get("retried")
    again = f" | retried once after {rt['after']} (waited {rt['waited_s']:.0f} s)" if rt else ""
    if r.get("voice") != "ok":
        return f"{r['lang']:3} {r.get('outcome', '?'):9} {r.get('voice')}{again}"
    unit = "chars" if r["lang"] in CJK else "words"
    part = "" if r["sent_back_s"] >= r["audio_s"] else f" (its first {r['sent_back_s']:.0f} s)"
    cached = " (cached)" if r["cached"] else ""
    first = (f"first sentence {r['first_s']:.2f} s, {r['first_chars']} chars{' (cached)' if r['first_cached'] else ''}" if r["parts"] == 2
             else "one sentence, read whole")
    return (f"{r['lang']:3} {r['outcome']:9} ask {r['ask_s']:.2f} s | {first} | speech {r['speak_s']:.2f} s, {r['chars']} chars, "
            f"{r['mp3_bytes'] // 1024} KB MP3, {r['audio_s']:.1f} s of audio{cached} | back {r['recognise_s']:.2f} s{part}: {r['words_matched']} "
            f"of {r['words_recognised']} {unit} match ({r['words_pct']} %) | {heard(r)} | first sound {r['first_sound_s']:.2f} s, loop {r['loop_s']:.2f} s{again}")


def twice(r: dict) -> str:
    """v1.4: ' (asked twice: the second answered)' - or the first, or neither - when the page asked the detection twice, else ''."""
    if not r.get("asked_twice"):
        return ""
    by = r.get("detect_by") or "neither"
    return f" (asked twice: {'neither' if by == 'neither' else 'the ' + by} answered)"


def heard(r: dict) -> str:
    """v1.2: the language the page detected, as the line says it. v1.3: a fallback, named. v1.4: asked twice, named."""
    if r.get("fell_back"):
        return f"fell back after {why(r['fell_back'])}, heard in {r.get('heard_lang') or '?'}" + twice(r)
    if r.get("detected"):
        return f"heard as {r['heard_locale']}" + twice(r)
    if r.get("heard_locale"):
        return f"language NOT detected: heard as {r['heard_locale']} ({r['heard_lang']})" + twice(r)
    return f"language NOT detected (the page's fallback: {r.get('heard_lang') or '?'})" + twice(r)


def summary(rows: list) -> dict:
    ok = [r for r in rows if r.get("voice") == "ok"]
    med = lambda k: round(statistics.median([r[k] for r in ok]), 2) if ok else None
    return {"languages": len(rows), "spoke_and_recognised": len(ok), "chars_per_answer_median": med("chars"),
            "chars_all": sum(r.get("chars", 0) for r in ok), "speech_s_median": med("speak_s"), "recognise_s_median": med("recognise_s"),
            "loop_s_median": med("loop_s"), "loop_s_max": max((r["loop_s"] for r in ok), default=None),
            "match_pct_median": med("words_pct"), "match_pct_min": min((r["words_pct"] for r in ok), default=None),
            # v1.1: the first sound - the first sentence's speech, and after the question (recognition + answer + first sentence)
            "first_s_median": med("first_s"), "first_s_max": max((r["first_s"] for r in ok), default=None),
            "first_sound_s_median": med("first_sound_s"), "first_sound_s_max": max((r["first_sound_s"] for r in ok), default=None),
            "two_part_answers": sum(1 for r in ok if r.get("parts") == 2), "retried": sum(1 for r in rows if r.get("retried")),
            # v1.2: the language detected with no hint, and the recognition's time beside 26 Oct's (the language given)
            "detected": sum(1 for r in ok if r.get("detected")), "recognise_s_26oct": RECOGNISE_S_26OCT,
            # v1.3: the fallbacks (any language the page fell back on, recognised or not) and the speech still from the cache
            "fell_back": sum(1 for r in rows if r.get("fell_back")), "fell_back_timeout": sum(1 for r in rows if r.get("fell_back") == "timeout"),
            "speech_cached": sum(1 for r in ok if r.get("cached") or r.get("first_cached")),
            # v1.4: the detection asked twice, and answered by the second request
            "asked_twice": sum(1 for r in rows if r.get("asked_twice")),
            "answered_by_second": sum(1 for r in rows if r.get("asked_twice") and r.get("detect_by") == "second")}


def main(argv=None, opener=None, out_print=print, sleep=time.sleep, clock=time.monotonic) -> int:
    ap = argparse.ArgumentParser(description="The guide's voice, measured on the live page (one question per language).")
    ap.add_argument("--out", default=os.path.join(HERE, "voice_check.json"))
    ap.add_argument("--langs", default=",".join(LANGS))
    ap.add_argument("--use-cache", action="store_true", help="v1.3: keep the answer and voice caches (default: fresh questions and speech)")
    ap.add_argument("--rounds", type=int, default=1, help="v1.4: run the languages this many times, one summary across all (default 1)")
    ap.add_argument("--pause", type=float, default=PACE_S,
                    help=f"seconds from one language's start to the next's (default {PACE_S:.1f}: the page's limits allow "
                         f"{LANGS_PER_MINUTE} languages a minute, one every {WINDOW_S / LANGS_PER_MINUTE:.0f} s, and {MARGIN_S:.0f} s for the network)")
    a = ap.parse_args(argv)
    if not PAGE:
        out_print("NOT STARTED: set VISITOR_PAGE to the page's public address (Front Door) first")
        return 2
    langs = [x for x in a.langs.split(",") if x in LANGS]
    opener = opener or opener_with_cookies()
    rounds = max(1, a.rounds)                                                # v1.4
    rows, started = [], None
    for rnd in range(1, rounds + 1):
        for L in langs:
            if started is not None and clock() - started < a.pause:            # v1.1: the pace (never the page's limit), across rounds too
                sleep(a.pause - (clock() - started))
            started = clock()
            r = check_one(opener, L, not a.use_cache)
            if r.get("limited"):                                                 # v1.1: waited out, and that language run once more
                waited = r["limited"]["retry_after"] or WINDOW_S
                sleep(waited)
                started = clock()
                r = dict(check_one(opener, L, not a.use_cache), retried={"after": r["limited"]["what"], "waited_s": waited})
            r["round"] = rnd
            rows.append(r)
            out_print((f"round {rnd}: " if rounds > 1 else "") + line(r))
            if len(rows) == 1 and r.get("voice", "").startswith("no voice form"):
                out_print("NOT STARTED: the answer has no voice form - the page's voice is off (visitor-voice.ps1 -State on)")
                return 2
    s = summary(rows)
    out_print(f"all {s['languages']}: {s['spoke_and_recognised']} spoke and were recognised; characters read per answer, median "
              f"{s['chars_per_answer_median']} ({s['chars_all']} in all); speech {s['speech_s_median']} s, recognition {s['recognise_s_median']} s, "
              f"the whole loop {s['loop_s_median']} s (median; longest {s['loop_s_max']} s); words matching, median {s['match_pct_median']} % "
              f"(lowest {s['match_pct_min']} %) - {VERSION}")
    out_print(f"first sound (v1.1): the first sentence's speech {s['first_s_median']} s (median; longest {s['first_s_max']} s; "
              f"{s['two_part_answers']} of {s['spoke_and_recognised']} answers read in two parts); after the question {s['first_sound_s_median']} s "
              f"(median; longest {s['first_sound_s_max']} s) - recognition, answer and first sentence; on a phone add the second of quiet that "
              f"ends the listening and the 0.4 s lead-in | paced {a.pause:.1f} s a language; {s['retried']} retried after the page's limit")
    out_print(lead_in_line(opener))
    out_print(f"language (v1.2): detected {s['detected']} of {s['languages']} with no hint; recognition, median {s['recognise_s_median']} s "
              f"(26 Oct, the language given: {RECOGNISE_S_26OCT} s)")
    out_print(("fresh (v1.3): questions past the answer cache, speech past the voice cache" if not a.use_cache else "cached (v1.3, --use-cache): "
               "the answer and voice caches kept") + f" ({s['speech_cached']} with speech from the cache); fell back {s['fell_back']} of "
              f"{s['languages']} ({s['fell_back_timeout']} after a timeout)")
    out_print(f"detection (v1.4): asked twice {s['asked_twice']} of {s['languages']}, answered by the second {s['answered_by_second']}; "
              f"fell back {s['fell_back']} of {s['languages']}" + (f" | {rounds} rounds of {len(langs)}" if rounds > 1 else ""))
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"version": VERSION, "page": PAGE, "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "pause_s": a.pause, "rounds": rounds,
                   "page_limits": PAGE_LIMITS, "fresh": not a.use_cache, "summary": s, "results": rows},
                  f, ensure_ascii=False, indent=1)
    out_print(f"written {a.out}")
    return 0 if s["spoke_and_recognised"] == len(rows) and s["detected"] == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
