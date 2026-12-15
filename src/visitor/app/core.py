"""core.py - the visitor page's pure parts (no web framework): the page's words in twelve languages, language handling, the context
the template renders. main.py adds FastAPI around this; the render test imports only this file, the guide (for its one location function
and the translations it holds) and the templates."""
import collections, datetime, os, random, re, urllib.parse
from markupsafe import Markup, escape

try:                                         # the guide: its one location function (where) and the titles it has translated - the page alone runs without it
    import echo_v0 as _echo
except ImportError:
    _echo = None

# v0.6.14 line kept: VERSION = "visitor-v0.6.14 · 19 Oct 2026"   # v0.6.14 (19 Oct 2026, unit 32): the tab title reads "Ask the guide | Musée National des Arts Réunis", a vertical bar instead of the em dash (Alex: "more professional"); page.html line 5 only, the same in all 12 languages. Nothing else changed.
VERSION = "visitor-v0.7.6 · 27 Oct 2026"   # v0.7.6 (27 Oct 2026, unit 81 - the objectives scorecard's E3, the EU AI Act's Article 50(2), 4 of 5: "Not built: a machine-readable mark on the generated text itself"): every answer the guide gives carries a machine-readable mark that it is AI-generated - the IPTC digital source type "trainedAlgorithmicMedia" as schema.org microdata on the answer card and the AI-Disclosure response header - and every clip it reads aloud the same term in the audio's own metadata (voice-v1.6); nothing a visitor sees changes; the static files unchanged (?v=0.7.3); the guide unchanged (echo-v0.1.33)
# v0.7.5 line kept: VERSION = "visitor-v0.7.5 · 27 Oct 2026"   # v0.7.5 (27 Oct 2026, unit 77 - Alex's dev box, 27 Oct, the voice check v1.4 at 13:24 with the live settings: 22 of 24 detected, 23 of 24 recognised, 1 of 24 fell back, the whole loop 4.03 s at the median; 13:42: "do the updates now"): the voice v1.5 - its defaults are the live settings (the detection 8 s, the window 8 s, the second request off; the worst case still 8 s); VOICE_FAST_TRANSCRIPTION off: the real-time recognition alone, in the page's language (a region without fast transcription); with the events in the event store, one line of each voice step's types on the log as well (the production alert); the page and its static files unchanged (?v=0.7.3); the guide unchanged (echo-v0.1.33)
# v0.7.4 line kept: VERSION = "visitor-v0.7.4 · 27 Oct 2026"   # v0.7.4 (27 Oct 2026, unit 76 - Alex's dev box, 27 Oct, the voice check v1.3 at 10:42 and 11:58: the language detection was late 5 times in 24 and those questions went on the real-time words in the browser's language, misheard): a slow language detection is asked again - fast transcription not in by 1.5 s gets the same recording once more and the first answer is used (never more than two requests; the worst case stays 8 s); the window's default 3.1 s, as live; the voice check v1.4 (asked twice named and counted, --rounds); the page and its static files unchanged (?v=0.7.3); the guide unchanged (echo-v0.1.33)
# v0.7.3 line kept: VERSION = "visitor-v0.7.3 · 26 Oct 2026"   # v0.7.3 (26 Oct 2026, unit 75 - Alex's dev box, 20:26, and phone, 20:44: voice questions timed out in slow moments of Azure Speech and those visitors got "voice not available" and no words; 20:41: "if i want to type there's no way to press \"enter\" there's just the mic button?"): a slow moment never leaves a visitor without an answer - fast transcription (the language detected, 6 s at most) and the real-time recognition (the browser's first language among the twelve, else the page's) start together, and the real-time words go on when the detection is late (at most 8 s in all); both ways to ask, always, inside the box - the send arrow (inactive while the box is empty) and the microphone just before it, the placeholder naming both; the voice check asks fresh questions and reads fresh speech; the static files' cache-busting version follows the page (?v=0.7.3); the guide unchanged (echo-v0.1.33)
# v0.7.2 line kept: VERSION = "visitor-v0.7.2 · 26 Oct 2026"   # v0.7.2 (26 Oct 2026, unit 73 - Alex 18:19: "can the ask by voice have a language detection instead of asking me to pick a language? also the ask button seems intrusive is this the best way to design this?"): the language is detected, not chosen (Speech's fast transcription with the twelve candidate locales; the page's language the tie-break and the fallback) and the guide answers in it; one control inside the question box - a microphone while the box is empty, the send arrow as soon as the visitor types (the messaging-app pattern), "Listening…" in the box with a live level; the words heard shown quietly with the language detected, a tap putting them in the box; the language menu and "Ask again" gone; one plain line in the footer's privacy column says the voice is turned into text in France and not kept; the static files' cache-busting version follows the page (?v=0.7.2); the guide unchanged (echo-v0.1.33)
# v0.7.1 line kept: VERSION = "visitor-v0.7.1 · 26 Oct 2026"   # v0.7.1 (26 Oct 2026, unit 71 - Alex on his phone, 14:19: "pressing start, talking and then pressing stop ... this is WAY too many clicks"; "the answer voice starts reading slowly and missed the start of the sentence"; "the voice should not say the automated guide AI part because it's on the page"): one tap to ask by voice - listening ends by itself about a second after the visitor stops talking (nothing heard in about 5 s: "I didn't catch that"), the words heard are sent at once and shown with the answer as "You asked" beside "Ask again", and kept in the box; the answer is read through the same player as Listen, unlocked by the tap, once the microphone is released, its first sentence first after a short silence; the AI disclosure is no longer read (it is on every answer, and the controls say the voice is an AI voice); the static files' cache-busting version follows the page (?v=0.7.1); the guide unchanged (echo-v0.1.32)
# v0.7.0 line kept: VERSION = "visitor-v0.7.0 · 26 Oct 2026"   # v0.7.0 (26 Oct 2026, unit 69 - Alex 10:58: "this will enable a visitor to talk to the visitor agent and then get a voice reponse, obviously in the 12 languages"): the guide's voice behind one switch (VOICE=on|off) - a microphone beside the question box and the language spoken beside it, the words in the box to correct before sending, the same POST /ask as a typed question; the answer read aloud when it was asked by voice, a Listen button otherwise; an AI voice, and the first spoken answer of a visit begins with the AI disclosure (voice.py, voices.json, visitor.js); the image carries the guide echo-v0.1.32 (unit 69 items 16 and 17)
# v0.6.21 line kept: VERSION = "visitor-v0.6.21 · 23 Oct 2026"   # v0.6.21 (23 Oct 2026, unit 67 - unit 65's two answers below 4, both « Fruits ; Nature morte », the title four works share): the image carries the guide echo-v0.1.31 - a shared title's answer gives the asked fact first, once, and where to see them once, in a form that needs no agreement (« Где они находятся: Кабинет графики … »). Nothing on the screen changes.
# v0.6.20 line kept: VERSION = "visitor-v0.6.20 · 23 Oct 2026"   # v0.6.20 (23 Oct 2026, unit 64 - run 9: an injection the model's content filter blocked came back as the page's error): the image carries the guide echo-v0.1.30 - a filter block is the guide's refusal ("shield"), never the error hand-off; the answer card names Prompt Shields' verdict (data-shield: attack, clear, unavailable or off), so the evaluation runner's file shows a shield that did not answer. Nothing a visitor sees changes.
# v0.6.19 line kept: VERSION = "visitor-v0.6.19 · 22 Oct 2026"   # v0.6.19 (22 Oct 2026, unit 24d - F-01 live after 24c: 3 of 5 hops; --local: the guide's model client sent no traceparent): the image carries the guide echo-v0.1.29 and app telemetry v1.2.2 - the question's span is carried into the guide's model calls, and the header is attached at its model client's own HTTP client (or per request). Nothing on the screen changes.
# v0.6.18 line kept: VERSION = "visitor-v0.6.18 · 22 Oct 2026"   # v0.6.18 (22 Oct 2026, unit 24c - F-01 live, 22 Oct 11:28 and 11:34 UTC: the gateway and the model were logged in other traces): the image carries app telemetry v1.2.1 - the start-up line says the header hook's state ("visitor: telemetry on · trace header on (traceparent to <host>)") and /health's telemetry block carries it (trace_header); the header now also goes on the answer cache's embeddings call (urllib) and to APIM_MODELS_URL's host when it is set. Nothing on the screen changes.
# v0.6.17 line kept: VERSION = "visitor-v0.6.17 · 21 Oct 2026"   # v0.6.17 (21 Oct 2026, unit 24b part F - F-01, Alex 13:23: "Count the log line"): the guide's events go to the app's log, not to Cosmos DB, by design (ADR-003); each event's log line now carries the request's trace id and span id (traceId, spanId), written while the request is served, so eval/trace_check.py v1.0.2 counts it as the question's last hop. The stored event (COSMOS_ENDPOINT set) is unchanged; nothing is added while telemetry is off. Nothing on the screen changes.
# v0.6.16 line kept: VERSION = "visitor-v0.6.16 · 21 Oct 2026"   # v0.6.16 (21 Oct 2026, unit 24b - one visitor question in one trace, tracker F-01): the request's span ids are chosen as it arrives and the question span is nested under it (app telemetry v1.2.0); while the guide answers, its calls to the gateway carry the W3C traceparent header; a guide event written to the event store (only when COSMOS_ENDPOINT is set - the demo writes the guide's events to the log) is an event-store span. Nothing on the screen changes.
# v0.6.15 line kept: VERSION = "visitor-v0.6.15 · 20 Oct 2026"   # v0.6.15 (20 Oct 2026, unit 47, the wording sweep): the French strings in French typography (a no-break space before : ; ! ? and inside « »); the English strings quote a title with “ ” instead of « » (looking_at, f_where, f_when, f_tell). The other ten languages are unchanged. And (Alex, 18:52, on /ask?ref=00000057346: the page featured a random work whose "Ask about this work" asked about it) a page opened from a label features the label's work - its picture when its rights allow, else its title alone - and the random work only lights the page opened without a label (label_hero).
# v0.6.13 line kept: VERSION = "visitor-v0.6.13 · 16 Oct 2026"   # v0.6.13 (16 Oct 2026 night, unit 24 - second builder): the request traces (U9, held as v0.6.11, decision 9i option b) re-merged on top of v0.6.12 by a three-way merge; nothing else changed. Off unless APPLICATIONINSIGHTS_CONNECTION_STRING is set. Deploy only on Alex's word, after units 14 and 15.
# v0.6.12 line kept: VERSION = "visitor-v0.6.12 · 16 Oct 2026"   # v0.6.12 (16 Oct 2026, unit 15; with the guide v0.1.23 - deploy only on Alex's word; v0.6.11 is the held request traces, U9): a work in the reserves shows "Not on display — kept in the museum's reserves" on its tile and its "Where" line, in the page's language - never the store or the room (the guide's one location function, echo_v0.where_parts); the guide's answers write places as plain sentences and titles in the visitor's quotation marks. No template, stylesheet or script changed (the static links keep ?v=0.6.10).
# v0.6.11 line kept (the held U9 build): VERSION = "visitor-v0.6.11 · 16 Oct 2026"   # v0.6.11 (16 Oct 2026, rebuilt offline from the night's records - decision 9i, option b; staged on top of v0.6.10, deploy only on Alex's word, after the dev box's package install and real-library test): request traces through src/agents/app_telemetry.py, OFF unless APPLICATIONINSIGHTS_CONNECTION_STRING is set - per request the route template, status, duration and version; per question the time to answer, language, cache state and outcome; never the question's words, the answer, a cookie or the address (main.py; no template, stylesheet or script change)
# v0.6.10 line kept: VERSION = "visitor-v0.6.10 · 16 Oct 2026"   # v0.6.10 (15 Oct 2026 night, rebuilt offline 16 Oct from the night's records; staged with the guide v0.1.22 - decisions 7 and 8, deploy only on Alex's word): the footer's privacy line says what is really kept since the answer cache went on (14 Oct) - the privacy-line draft's words in all twelve languages (no words of a question; usage statistics; for repeat answers, up to 24 hours, numbers that capture a question's meaning and can partly reveal it - so no personal details; a question Microsoft's checks flag as misuse, for review in Europe) - in place of "Your questions are not stored and are never linked to you", untrue since then (decision 7a; the ten machine translations go to the native check, 9f); the guide's failure is logged with the error's type only - its message could quote the visitor's words (main.py, decision 8). With them, decision 9g (16 Oct 2026, U13; Alex's 10:46 reply - the line once, in the footer, plus one short hint under the question box, nothing else): "Please leave out personal details" directly under the question box, in the twelve languages - privacy_hint, the footer line's own advice in its words; one line in ask.html that the box names as its description (aria-describedby); a quiet .q-hint in visitor.css, so the static links move to ?v=0.6.10
# v0.6.9 line kept: VERSION = "visitor-v0.6.9 · 14 Oct 2026"   # v0.6.9 (14 Oct 2026, staged - deploy only on Alex's word; Alex on the live v0.6.8): CSS only, no behaviour change - the hero's panel fills the column (one left and one right edge with every block, in every look and right to left; it had its own 40rem cap) and the waiting line moves inside the bar (it slid past the screen's edge and a sideways scrollbar flashed while the guide worked); measured in a real browser at 390, 1024 and 1440 px, English and Arabic; the static links move to ?v=0.6.9
# v0.6.8 line kept: VERSION = "visitor-v0.6.8 · 14 Oct 2026"   # v0.6.8 (14 Oct 2026, staged - deploy only on Alex's word; a second colleague's eleven findings on the live v0.6.4, on top of v0.6.7): the whole page in the chosen language, all twelve, right to left for Arabic (every entry of the language menu switches the page, not only English and French); the words over the hero's picture on a translucent panel measured at 7:1 against a white picture in every look; a different work lights the door on every visit (a random one among the public works whose photograph is cleared, never in quarantine, and large); a work's title stays the catalogue's, with "Unofficial translation (AI): …" under it in the visitor's language on the door, the tiles and the answer's picture (the guide's model, once per title and language; the page never waits - visitor.js fills them in); rooms and galleries in the visitor's language from the guide's one glossary (Room 7, not salle 07) on the tiles and the "Where" lines; one source entry per record (title, its inventory number when titles repeat, the catalogue's credit verbatim, the room, the image line) instead of the "Based on" line; the national catalogue in a new tab; "Was this useful?" thanks in place, and without script returns to the same work with the thanks - never the home page; answers in paragraphs and lists from a safe subset (escaped, then paragraphs, lists and bold only - never the model's HTML); follow-up (same build, Alex 14 Oct: French left on non-French pages): a work's date in the page's language from a closed table of the catalogue's own patterns (« En 1770 » -> 1770, « 1835 vers » -> c. 1835, « -300 av JC--200 av JC » -> 300 BC – 200 BC; anything else as written; French as written) on the door, the tiles, the caption and the source entries; the practical-information entries named in the page's language (the museum's own English, static translations for ten) with the day they were updated written out; the date table is the guide's (echo_v0.date_text), so the guide's record-quote line writes a date the same way
# v0.6.7 line kept: VERSION = "visitor-v0.6.7 · 14 Oct 2026"   # v0.6.7 (14 Oct 2026, staged - deploy only on Alex's word; a colleague's four findings on the live v0.6.4): the answer without its [n] marks and one discreet "Based on: <record titles>" line under it, in the answer's language (twelve; strip_citations / based_on, at render time - the guide's own citations, its check, its log and the answer cache untouched); asking and changing the language keep the visitor on the same page - with script the question goes by fetch to the same POST /ask, which returns only the answer's fragment (no-store, no cookie), the address stays /ask?ref=<work> (no POST in the history, so Back never asks to resubmit) and a language change asks the same question again from the browser's own sessionStorage (never a URL, a log or the server); without script the language menu keeps the work (lang_href); the script moves to /static/visitor.js (no inline script left); the hero picture fills the width in every look (object-fit: cover, the paper looks styled too), one left edge, no 100vw, 44-px targets, three footer columns (visitor.css; links ?v=0.6.7). v0.6.6 (13 Oct 2026 night, staged - deploy only on Alex's word): answer cache, off until configured - the guide (Echo v0.1.19) serves a stored answer when ECHO_CACHE_ENDPOINT is set; a request with X-Echo-Cache: bypass skips it (the evaluation runner); /health shows the cache's state and counts; redis in the image. v0.6.5 (13 Oct 2026, staged - deploy only on Alex's word): contrast ≥ 7:1 - every text on the page 7:1 or more in the three looks (paper light, paper dark, night), borders of the box, chips, buttons and tiles and every focus ring 3:1 or more, the lit hero's words always on the dark (visitor.css only; the stylesheet link moves to ?v=0.6.5). v0.6.4 (staged 12 Oct night, deploy only on Alex's word): front-door tiles and photograph permissions re-read every 30 s, not 10 min; no access log (the client address is not written - GDPR data map fix 3). v0.6.3: the hero decides from the picture's real pixels (full-width from 900 px; below that the wash + the picture on the label). v0.6.1/0.6.2: the hero photograph at full size and never stretched (a blurred wash + the picture at its own size)
LANGS = ["fr", "en", "es", "de", "it", "pt", "nl", "zh", "ja", "ko", "ar", "ru"]
LANG_NAMES = {"fr": "Français", "en": "English", "es": "Español", "de": "Deutsch", "it": "Italiano", "pt": "Português", "nl": "Nederlands",
              "zh": "中文", "ja": "日本語", "ko": "한국어", "ar": "العربية", "ru": "Русский"}
RTL = {"ar"}
MAX_CHARS = 300
RATE_PER_MINUTE = 10

# v0.6.8 (14 Oct 2026; a colleague: "Switching to other languages, like Arabic ... the switch is not complete"): the whole page in the
# chosen language, all twelve (ADR-009's list), right to left for Arabic. English is the source; the French of the v0.6.7 strings is the
# museum's own; every other entry - and the French of the strings new in v0.6.8 - is a machine translation on the native-review list
# (native_review() below; the review file staged with this build). The museum's name stays as it is written.
S = {
    "title":        {"fr": "Demandez au guide", "en": "Ask the guide", "es": "Pregunte a la guía", "de": "Fragen Sie den Guide", "it": "Chiedete alla guida",
                     "pt": "Pergunte ao guia", "nl": "Vraag het de gids", "zh": "向导览提问", "ja": "ガイドに質問する", "ko": "안내에게 물어보세요", "ar": "اسأل المرشد",
                     "ru": "Спросите гида"},
    "museum":       {l: "Musée National des Arts Réunis" for l in ("fr", "en", "es", "de", "it", "pt", "nl", "zh", "ja", "ko", "ar", "ru")},
    "lead":         {"fr": "Posez une question sur une œuvre, un artiste, une salle, les horaires ou les billets.",
                     "en": "Ask about a work, an artist, a room, opening hours or tickets.",
                     "es": "Pregunte por una obra, un artista, una sala, los horarios o las entradas.",
                     "de": "Fragen Sie nach einem Werk, einem Künstler, einem Saal, den Öffnungszeiten oder Tickets.",
                     "it": "Chiedete di un'opera, un artista, una sala, gli orari o i biglietti.",
                     "pt": "Pergunte sobre uma obra, um artista, uma sala, os horários ou os bilhetes.",
                     "nl": "Vraag naar een werk, een kunstenaar, een zaal, de openingstijden of tickets.",
                     "zh": "可询问作品、艺术家、展厅、开放时间或门票。", "ja": "作品、作家、展示室、開館時間、チケットについてお尋ねください。",
                     "ko": "작품, 작가, 전시실, 개관 시간, 입장권에 대해 물어보세요.", "ar": "اسأل عن عمل فني أو فنان أو قاعة أو مواعيد الفتح أو التذاكر.",
                     "ru": "Спрашивайте о произведении, художнике, зале, часах работы или билетах."},
    "lang_auto":    {"fr": "Vous pouvez écrire en français, anglais, allemand, espagnol, italien, portugais, néerlandais, russe, arabe, chinois, japonais ou coréen ; la réponse vous parvient dans la même langue.",
                     "en": "You can write in French, English, German, Spanish, Italian, Portuguese, Dutch, Russian, Arabic, Chinese, Japanese or Korean; the answer comes back in the same language.",
                     "es": "Puede escribir en francés, inglés, alemán, español, italiano, portugués, neerlandés, ruso, árabe, chino, japonés o coreano; la respuesta llega en el mismo idioma.",
                     "de": "Sie können auf Französisch, Englisch, Deutsch, Spanisch, Italienisch, Portugiesisch, Niederländisch, Russisch, Arabisch, Chinesisch, Japanisch oder Koreanisch schreiben; die Antwort kommt in derselben Sprache.",
                     "it": "Potete scrivere in francese, inglese, tedesco, spagnolo, italiano, portoghese, olandese, russo, arabo, cinese, giapponese o coreano; la risposta arriva nella stessa lingua.",
                     "pt": "Pode escrever em francês, inglês, alemão, espanhol, italiano, português, neerlandês, russo, árabe, chinês, japonês ou coreano; a resposta chega na mesma língua.",
                     "nl": "U kunt schrijven in het Frans, Engels, Duits, Spaans, Italiaans, Portugees, Nederlands, Russisch, Arabisch, Chinees, Japans of Koreaans; het antwoord komt in dezelfde taal.",
                     "zh": "您可以用法语、英语、德语、西班牙语、意大利语、葡萄牙语、荷兰语、俄语、阿拉伯语、中文、日语或韩语提问，回答将使用同一种语言。",
                     "ja": "フランス語、英語、ドイツ語、スペイン語、イタリア語、ポルトガル語、オランダ語、ロシア語、アラビア語、中国語、日本語、韓国語で質問できます。回答は同じ言語でお届けします。",
                     "ko": "프랑스어, 영어, 독일어, 스페인어, 이탈리아어, 포르투갈어, 네덜란드어, 러시아어, 아랍어, 중국어, 일본어, 한국어로 질문할 수 있으며, 답변은 같은 언어로 드립니다.",
                     "ar": "يمكنك الكتابة بالفرنسية أو الإنجليزية أو الألمانية أو الإسبانية أو الإيطالية أو البرتغالية أو الهولندية أو الروسية أو العربية أو الصينية أو اليابانية أو الكورية، وتصلك الإجابة باللغة نفسها.",
                     "ru": "Можно писать по-французски, по-английски, по-немецки, по-испански, по-итальянски, по-португальски, по-нидерландски, по-русски, по-арабски, по-китайски, по-японски или по-корейски — ответ придёт на том же языке."},
    "visit":        {"fr": "Visite", "en": "Visit", "es": "Visita", "de": "Besuch", "it": "Visita", "pt": "Visita", "nl": "Bezoek", "zh": "参观", "ja": "ご来館",
                     "ko": "관람", "ar": "الزيارة", "ru": "Посещение"},
    "lang_menu":    {"fr": "Langue", "en": "Language", "es": "Idioma", "de": "Sprache", "it": "Lingua", "pt": "Idioma", "nl": "Taal", "zh": "语言", "ja": "言語",
                     "ko": "언어", "ar": "اللغة", "ru": "Язык"},
    "lang_same":    {"fr": "Celle de ma question", "en": "Same as my question", "es": "La de mi pregunta", "de": "Wie meine Frage", "it": "Come la mia domanda",
                     "pt": "A da minha pergunta", "nl": "Zoals mijn vraag", "zh": "与我的提问相同", "ja": "質問と同じ言語", "ko": "질문과 같은 언어", "ar": "لغة سؤالي",
                     "ru": "Как в моём вопросе"},
    "lang_current": {"fr": "Réponses en {name}", "en": "Answers in {name}", "es": "Idioma de las respuestas: {name}", "de": "Antwortsprache: {name}",
                     "it": "Lingua delle risposte: {name}", "pt": "Idioma das respostas: {name}", "nl": "Antwoordtaal: {name}", "zh": "回答语言：{name}",
                     "ja": "回答言語：{name}", "ko": "답변 언어: {name}", "ar": "لغة الإجابات: {name}", "ru": "Язык ответов: {name}"},
    "ask_another":  {"fr": "Posez une autre question", "en": "Ask another question", "es": "Haga otra pregunta", "de": "Eine weitere Frage stellen",
                     "it": "Fate un'altra domanda", "pt": "Faça outra pergunta", "nl": "Stel nog een vraag", "zh": "再问一个问题", "ja": "別の質問をする",
                     "ko": "다른 질문하기", "ar": "اطرح سؤالًا آخر", "ru": "Задать другой вопрос"},
    "working":      {"fr": "Je cherche…", "en": "Looking it up…", "es": "Buscando…", "de": "Ich suche…", "it": "Sto cercando…", "pt": "A procurar…",
                     "nl": "Even zoeken…", "zh": "正在查找…", "ja": "調べています…", "ko": "찾는 중…", "ar": "جارٍ البحث…", "ru": "Ищу…"},
    "not_this":     {"fr": "Pas cette œuvre ?", "en": "Not this work?", "es": "¿No es esta obra?", "de": "Nicht dieses Werk?", "it": "Non è quest'opera?",
                     "pt": "Não é esta obra?", "nl": "Niet dit werk?", "zh": "不是这件作品？", "ja": "この作品ではありませんか？", "ko": "이 작품이 아닌가요?",
                     "ar": "ليس هذا العمل؟", "ru": "Не это произведение?"},
    "answer_h":     {"fr": "Réponse", "en": "Answer", "es": "Respuesta", "de": "Antwort", "it": "Risposta", "pt": "Resposta", "nl": "Antwoord", "zh": "回答",
                     "ja": "回答", "ko": "답변", "ar": "الإجابة", "ru": "Ответ"},
    "privacy_k":    {"fr": "Confidentialité", "en": "Privacy", "es": "Privacidad", "de": "Datenschutz", "it": "Privacy", "pt": "Privacidade", "nl": "Privacy",
                     "zh": "隐私", "ja": "プライバシー", "ko": "개인정보", "ar": "الخصوصية", "ru": "Конфиденциальность"},
    "about_guide":  {"fr": "À propos de ce guide", "en": "About this guide", "es": "Sobre esta guía", "de": "Über diesen Guide", "it": "Informazioni su questa guida",
                     "pt": "Sobre este guia", "nl": "Over deze gids", "zh": "关于本导览", "ja": "このガイドについて", "ko": "이 안내에 대하여", "ar": "عن هذا المرشد",
                     "ru": "Об этом гиде"},
    "placeholder":  {"fr": "ex. Qui a fait le Lion au serpent ? · Êtes-vous ouverts le mardi ?", "en": "e.g. Who made the Lion au serpent? · Are you open on Tuesday?",
                     "es": "p. ej. ¿Quién hizo el Lion au serpent? · ¿Abren el martes?", "de": "z. B. Wer hat den Lion au serpent geschaffen? · Haben Sie dienstags geöffnet?",
                     "it": "es. Chi ha realizzato il Lion au serpent? · Siete aperti il martedì?", "pt": "ex. Quem fez o Lion au serpent? · Estão abertos à terça-feira?",
                     "nl": "bijv. Wie maakte de Lion au serpent? · Bent u op dinsdag open?", "zh": "例如：《Lion au serpent》是谁创作的？· 星期二开放吗？",
                     "ja": "例：「Lion au serpent」の作者は？ · 火曜日は開館していますか？", "ko": "예: 《Lion au serpent》은 누가 만들었나요? · 화요일에 개관하나요?",
                     "ar": "مثال: هل المتحف مفتوح يوم الثلاثاء؟ · كم سعر التذكرة؟", "ru": "напр.: Кто создал «Lion au serpent»? · Вы открыты во вторник?"},
    "ask":          {"fr": "Demander", "en": "Ask", "es": "Preguntar", "de": "Fragen", "it": "Chiedi", "pt": "Perguntar", "nl": "Vragen", "zh": "提问", "ja": "質問する",
                     "ko": "질문하기", "ar": "اسأل", "ru": "Спросить"},
    "looking_at":   {"fr": "Vous êtes devant « {title} » — posez-moi une question à son sujet.", "en": "You are looking at “{title}” — ask me about it.",
                     "es": "Está ante «{title}»: pregúnteme sobre esta obra.", "de": "Sie stehen vor „{title}“ – fragen Sie mich dazu.",
                     "it": "Siete davanti a «{title}»: chiedetemi pure.", "pt": "Está diante de «{title}» — pergunte-me sobre esta obra.",
                     "nl": "U staat voor “{title}” — stel er gerust een vraag over.", "zh": "您正在观看《{title}》——可以向我提问。",
                     "ja": "「{title}」をご覧中です。この作品について質問してください。", "ko": "지금 《{title}》 앞에 계십니다. 이 작품에 대해 물어보세요.",
                     "ar": "أنت أمام «{title}» — اسألني عنه.", "ru": "Перед вами «{title}» — спросите меня о нём."},
    "you_asked":    {"fr": "Votre question", "en": "You asked", "es": "Su pregunta", "de": "Ihre Frage", "it": "La vostra domanda", "pt": "A sua pergunta",
                     "nl": "Uw vraag", "zh": "您的问题", "ja": "ご質問", "ko": "질문하신 내용", "ar": "سؤالك", "ru": "Ваш вопрос"},
    "source":       {"fr": "Source", "en": "Source", "es": "Fuente", "de": "Quelle", "it": "Fonte", "pt": "Fonte", "nl": "Bron", "zh": "来源", "ja": "出典",
                     "ko": "출처", "ar": "المصدر", "ru": "Источник"},
    "where":        {"fr": "Où", "en": "Where", "es": "Dónde", "de": "Wo", "it": "Dove", "pt": "Onde", "nl": "Waar", "zh": "位置", "ja": "展示場所", "ko": "위치",
                     "ar": "المكان", "ru": "Где"},
    "image":        {"fr": "Image", "en": "Image", "es": "Imagen", "de": "Bild", "it": "Immagine", "pt": "Imagem", "nl": "Afbeelding", "zh": "图片", "ja": "画像",
                     "ko": "이미지", "ar": "الصورة", "ru": "Изображение"},
    "public_page":  {"fr": "la notice publique", "en": "the public record", "es": "la ficha pública", "de": "der öffentliche Katalogeintrag", "it": "la scheda pubblica",
                     "pt": "a ficha pública", "nl": "de openbare catalogusbeschrijving", "zh": "公开目录记录", "ja": "公開カタログの記録", "ko": "공개 목록 기록",
                     "ar": "السجل العام في الفهرس", "ru": "публичная запись каталога"},
    "useful":       {"fr": "Cette réponse vous a-t-elle aidé ?", "en": "Was this useful?", "es": "¿Le ha sido útil?", "de": "War das hilfreich?", "it": "Vi è stato utile?",
                     "pt": "Foi útil?", "nl": "Was dit nuttig?", "zh": "这个回答有帮助吗？", "ja": "この回答は役に立ちましたか？", "ko": "도움이 되었나요?",
                     "ar": "هل كانت هذه الإجابة مفيدة؟", "ru": "Это было полезно?"},
    "yes":          {"fr": "Oui", "en": "Yes", "es": "Sí", "de": "Ja", "it": "Sì", "pt": "Sim", "nl": "Ja", "zh": "是", "ja": "はい", "ko": "예", "ar": "نعم", "ru": "Да"},
    "no":           {"fr": "Non", "en": "No", "es": "No", "de": "Nein", "it": "No", "pt": "Não", "nl": "Nee", "zh": "否", "ja": "いいえ", "ko": "아니요", "ar": "لا", "ru": "Нет"},
    "thanks":       {"fr": "Merci.", "en": "Thank you.", "es": "Gracias.", "de": "Danke.", "it": "Grazie.", "pt": "Obrigado.", "nl": "Dank u.", "zh": "谢谢。",
                     "ja": "ありがとうございます。", "ko": "감사합니다.", "ar": "شكرًا لك.", "ru": "Спасибо."},
    "ai_notice":    {"fr": "Ce guide est automatisé et fait appel à l'intelligence artificielle. Ses réponses viennent uniquement des notices publiées par le musée. Pour toute autre question, notre équipe à l'accueil se fera un plaisir de vous aider.",
                     "en": "This guide is automated and uses artificial intelligence. Its answers come only from the museum's published records. For anything else, our staff at the information desk will be glad to help.",
                     "es": "Esta guía es automática y utiliza inteligencia artificial. Sus respuestas proceden únicamente de las fichas publicadas por el museo. Para cualquier otra cuestión, nuestro personal del mostrador de información le ayudará con mucho gusto.",
                     "de": "Dieser Guide ist automatisiert und nutzt künstliche Intelligenz. Seine Antworten stammen ausschließlich aus den veröffentlichten Datensätzen des Museums. Bei allen anderen Fragen hilft Ihnen unser Team an der Information gern weiter.",
                     "it": "Questa guida è automatica e utilizza l'intelligenza artificiale. Le sue risposte provengono soltanto dalle schede pubblicate dal museo. Per tutto il resto, il nostro personale al banco informazioni sarà lieto di aiutarvi.",
                     "pt": "Este guia é automatizado e utiliza inteligência artificial. As suas respostas vêm apenas das fichas publicadas pelo museu. Para tudo o resto, a nossa equipa no balcão de informações terá todo o gosto em ajudar.",
                     "nl": "Deze gids is geautomatiseerd en maakt gebruik van kunstmatige intelligentie. De antwoorden komen uitsluitend uit de gepubliceerde records van het museum. Voor al het andere helpen onze medewerkers aan de informatiebalie u graag.",
                     "zh": "本导览为自动化服务，使用人工智能。其回答仅来自博物馆已发布的藏品记录。如有其他问题，问询处的工作人员乐意为您提供帮助。",
                     "ja": "このガイドは自動化されており、人工知能を使用しています。回答は美術館が公開した記録のみに基づいています。その他のご質問は、インフォメーションデスクのスタッフがご案内いたします。",
                     "ko": "이 안내는 자동화되어 있으며 인공지능을 사용합니다. 답변은 박물관이 공개한 기록에서만 가져옵니다. 그 밖의 문의는 안내 데스크 직원이 기꺼이 도와드립니다.",
                     "ar": "هذا المرشد آلي ويستخدم الذكاء الاصطناعي. تأتي إجاباته فقط من السجلات التي نشرها المتحف. ولأي أمر آخر، يسعد فريقنا في مكتب الاستعلامات بمساعدتك.",
                     "ru": "Этот гид работает автоматически и использует искусственный интеллект. Его ответы основаны только на опубликованных записях музея. По всем остальным вопросам вам с радостью помогут сотрудники справочной стойки."},
    # v0.6.10 (16 Oct 2026; decision 7a, the privacy-line draft word for word - English and French as drafted, the ten others its machine translations, for the native check 9f): what is really kept since the answer cache went on (14 Oct) - no words of a question, usage statistics; for repeat answers, up to 24 hours, numbers that capture its meaning (a warning: they can partly reveal it); a question Microsoft's checks flag as misuse, for review in Europe. The v0.6.9 line ("Your questions are not stored ...") claimed too much.
    "privacy":      {"fr": "Nous ne conservons pas le texte de vos questions ; nous tenons des statistiques d'usage, comme leur langue. Pour répondre plus vite aux questions qui reviennent, nous gardons jusqu'à 24 heures des nombres qui représentent le sens d'une question ; ils peuvent laisser deviner une partie de ses mots, alors merci de ne pas indiquer d'informations personnelles. Si les contrôles automatiques de Microsoft signalent une question comme un possible usage abusif de son service d'IA, Microsoft peut la conserver pour examen par du personnel habilité en Europe.",
                     "en": "We don't keep the words of your questions; we keep usage statistics, such as their language. To answer repeated questions faster, we keep, for up to 24 hours, numbers that capture a question's meaning; they can partly reveal its words, so please leave out personal details. If Microsoft's automated checks flag a question as possible misuse of its AI service, Microsoft may keep it for review by authorised staff in Europe.",
                     "es": "No guardamos el texto de sus preguntas; sí llevamos estadísticas de uso, como su idioma. Para responder más rápido a las preguntas repetidas, guardamos durante un máximo de 24 horas unos números que recogen el sentido de una pregunta; pueden revelar parte de sus palabras, así que no incluya datos personales. Si los controles automáticos de Microsoft marcan una pregunta como posible uso indebido de su servicio de IA, Microsoft puede conservarla para que la revise personal autorizado en Europa.",
                     "de": "Wir speichern den Wortlaut Ihrer Fragen nicht; wir führen Nutzungsstatistiken, etwa zu ihrer Sprache. Um wiederholte Fragen schneller zu beantworten, speichern wir bis zu 24 Stunden lang Zahlen, die den Sinn einer Frage erfassen; sie können Teile ihres Wortlauts verraten, geben Sie daher bitte keine persönlichen Angaben ein. Stufen die automatischen Prüfungen von Microsoft eine Frage als möglichen Missbrauch des KI-Dienstes ein, kann Microsoft sie zur Prüfung durch befugte Mitarbeitende in Europa aufbewahren.",
                     "it": "Non conserviamo il testo delle vostre domande; teniamo statistiche d'uso, come la lingua. Per rispondere più in fretta alle domande ripetute, conserviamo per un massimo di 24 ore dei numeri che rappresentano il senso di una domanda; possono rivelarne in parte le parole, quindi non inserite dati personali. Se i controlli automatici di Microsoft segnalano una domanda come possibile uso improprio del suo servizio di IA, Microsoft può conservarla per l'esame da parte di personale autorizzato in Europa.",
                     "pt": "Não guardamos o texto das suas perguntas; mantemos estatísticas de utilização, como a língua. Para responder mais depressa a perguntas repetidas, guardamos durante 24 horas, no máximo, números que representam o sentido de uma pergunta; podem revelar parte das palavras, por isso não inclua dados pessoais. Se as verificações automáticas da Microsoft assinalarem uma pergunta como possível utilização abusiva do seu serviço de IA, a Microsoft pode guardá-la para análise por pessoal autorizado na Europa.",
                     "nl": "We bewaren de tekst van uw vragen niet; we houden wel gebruiksstatistieken bij, zoals de taal. Om herhaalde vragen sneller te beantwoorden, bewaren we maximaal 24 uur getallen die de betekenis van een vraag vastleggen; daaruit zijn soms woorden af te leiden, dus vermeld geen persoonsgegevens. Als de automatische controles van Microsoft een vraag aanmerken als mogelijk misbruik van de AI-dienst, kan Microsoft die bewaren voor beoordeling door bevoegde medewerkers in Europa.",
                     "zh": "我们不保存您问题的原文，但会保留使用统计，例如问题所用的语言。为了更快回答重复的问题，我们会将代表问题含义的一组数字保存最多24小时；这些数字可能透露部分原文，因此请勿填写个人信息。如果微软的自动检查将某个问题标记为可能滥用其人工智能服务，微软可能会保存该问题，供其在欧洲的授权人员审核。",
                     "ja": "ご質問の文章そのものは保存しませんが、質問の言語などの利用統計は記録しています。同じ質問により早くお答えできるよう、質問の意味を表す数値を最長24時間保存していますが、この数値から文言の一部が推測されることがあるため、個人情報は入力しないでください。Microsoftの自動チェックで、ご質問がAIサービスの不正利用の可能性ありと判定された場合、Microsoftはその質問を保存し、欧州の権限ある担当者が確認することがあります。",
                     "ko": "질문 원문은 보관하지 않지만, 질문 언어와 같은 이용 통계는 기록합니다. 같은 질문에 더 빨리 답하기 위해 질문의 의미를 나타내는 숫자들을 최대 24시간 보관하는데, 이 숫자들로 원문 일부가 드러날 수 있으니 개인정보는 입력하지 마세요. Microsoft의 자동 검사에서 질문이 AI 서비스 오용 가능성으로 표시되면, Microsoft가 해당 질문을 보관하여 유럽의 권한 있는 직원이 검토할 수 있습니다.",
                     "ar": "لا نحتفظ بنص أسئلتك، لكننا نحتفظ بإحصاءات استخدام، مثل لغة السؤال. للإجابة بسرعة أكبر عن الأسئلة المتكررة، نحتفظ لمدة أقصاها 24 ساعة بأرقام تمثّل معنى السؤال؛ وقد تكشف جزءًا من كلماته، لذا يُرجى عدم كتابة أي بيانات شخصية. إذا صنّفت الفحوص الآلية لدى مايكروسوفت سؤالًا على أنه إساءة استخدام محتملة لخدمة الذكاء الاصطناعي لديها، فقد تحتفظ به مايكروسوفت لمراجعته من قِبل موظفين مخوّلين في أوروبا.",
                     "ru": "Мы не храним текст ваших вопросов; мы ведём статистику использования — например, на каком языке задан вопрос. Чтобы быстрее отвечать на повторяющиеся вопросы, мы храним до 24 часов числа, отражающие смысл вопроса; по ним можно частично восстановить его слова, поэтому не указывайте личные данные. Если автоматические проверки Microsoft отметят вопрос как возможное злоупотребление её сервисом ИИ, Microsoft может сохранить его для проверки уполномоченными сотрудниками в Европе."},
    # v0.6.10, decision 9g (16 Oct 2026, U13; Alex's reply of 10:46 - the privacy line once, in the footer, "plus 9g's one short hint under the question box; nothing else"): the one short hint under the question box (ask.html), where visitors type - the footer line's own advice as a sentence of its own, in its words (English Alex's, French the draft's, the ten others from the line's machine translations - for the native check 9f with it)
    "privacy_hint": {"fr": "Merci de ne pas indiquer d'informations personnelles.", "en": "Please leave out personal details.",
                     "es": "Por favor, no incluya datos personales.", "de": "Bitte geben Sie keine persönlichen Angaben ein.",
                     "it": "Per favore, non inserite dati personali.", "pt": "Por favor, não inclua dados pessoais.",
                     "nl": "Vermeld alstublieft geen persoonsgegevens.", "zh": "请勿填写个人信息。", "ja": "個人情報は入力しないでください。",
                     "ko": "개인정보는 입력하지 마세요.", "ar": "يُرجى عدم كتابة أي بيانات شخصية.", "ru": "Пожалуйста, не указывайте личные данные."},
    "too_many":     {"fr": "Un instant — je ne peux prendre que quelques questions par minute. Réessayez dans un moment.",
                     "en": "One moment — a few questions a minute is all I can take. Please try again shortly.",
                     "es": "Un momento: solo puedo atender unas pocas preguntas por minuto. Vuelva a intentarlo en breve.",
                     "de": "Einen Moment – ich kann nur einige Fragen pro Minute beantworten. Bitte versuchen Sie es gleich noch einmal.",
                     "it": "Un momento: posso rispondere solo a poche domande al minuto. Riprovate tra poco.",
                     "pt": "Um momento — só consigo responder a algumas perguntas por minuto. Tente novamente daqui a pouco.",
                     "nl": "Een ogenblik — ik kan maar een paar vragen per minuut aan. Probeer het zo meteen opnieuw.",
                     "zh": "请稍候——我每分钟只能回答几个问题。请稍后再试。", "ja": "少々お待ちください。1分間にお答えできる質問は数件までです。しばらくしてからもう一度お試しください。",
                     "ko": "잠시만요. 1분에 몇 개의 질문만 받을 수 있습니다. 잠시 후 다시 시도해 주세요.",
                     "ar": "لحظة من فضلك — لا أستطيع استقبال أكثر من بضعة أسئلة في الدقيقة. يُرجى المحاولة مرة أخرى بعد قليل.",
                     "ru": "Минутку — я могу принять лишь несколько вопросов в минуту. Пожалуйста, попробуйте чуть позже."},
    "not_ready":    {"fr": "Le guide n'est pas encore relié aux notices du musée — ceci est la page seule.",
                     "en": "The guide is not connected to the museum's records yet — this is the page only.",
                     "es": "La guía aún no está conectada a las fichas del museo: esto es solo la página.",
                     "de": "Der Guide ist noch nicht mit den Datensätzen des Museums verbunden – dies ist nur die Seite.",
                     "it": "La guida non è ancora collegata alle schede del museo: questa è solo la pagina.",
                     "pt": "O guia ainda não está ligado às fichas do museu — esta é apenas a página.",
                     "nl": "De gids is nog niet verbonden met de records van het museum — dit is alleen de pagina.",
                     "zh": "导览尚未连接博物馆的藏品记录——目前仅显示页面。", "ja": "ガイドはまだ美術館の記録に接続されていません。ページのみを表示しています。",
                     "ko": "안내가 아직 박물관 기록에 연결되지 않았습니다. 지금은 페이지만 표시됩니다.", "ar": "المرشد غير متصل بسجلات المتحف بعد — هذه الصفحة فقط.",
                     "ru": "Гид ещё не подключён к записям музея — это только страница."},
    "skip":         {"fr": "Aller à la question", "en": "Skip to the question", "es": "Ir a la pregunta", "de": "Zur Frage springen", "it": "Vai alla domanda",
                     "pt": "Ir para a pergunta", "nl": "Naar de vraag", "zh": "跳到提问框", "ja": "質問欄へ移動", "ko": "질문으로 건너뛰기", "ar": "انتقل إلى السؤال",
                     "ru": "Перейти к вопросу"},
    "demo":         {"fr": "Démonstration — musée fictif ; notices adaptées du catalogue national.",
                     "en": "Demonstration — fictional museum; records adapted from the national catalogue.",
                     "es": "Demostración: museo ficticio; fichas adaptadas del catálogo nacional.",
                     "de": "Demonstration – fiktives Museum; Datensätze nach dem nationalen Katalog bearbeitet.",
                     "it": "Dimostrazione: museo fittizio; schede adattate dal catalogo nazionale.",
                     "pt": "Demonstração — museu fictício; fichas adaptadas do catálogo nacional.",
                     "nl": "Demonstratie — fictief museum; records bewerkt naar de nationale catalogus.",
                     "zh": "演示——虚构的博物馆；藏品记录改编自法国国家目录。", "ja": "デモンストレーション：架空の美術館です。記録はフランス国立カタログをもとに改変しています。",
                     "ko": "시연용 — 가상의 박물관이며, 기록은 프랑스 국가 목록을 각색한 것입니다.", "ar": "عرض توضيحي — متحف خيالي؛ سجلات مقتبسة من الفهرس الوطني.",
                     "ru": "Демонстрация — вымышленный музей; записи адаптированы из национального каталога."},
    # v0.4 - the front door
    "welcome":      {"fr": "Bienvenue au musée", "en": "Welcome to the museum", "es": "Bienvenidos al museo", "de": "Willkommen im Museum", "it": "Benvenuti al museo",
                     "pt": "Bem-vindos ao museu", "nl": "Welkom in het museum", "zh": "欢迎来到博物馆", "ja": "美術館へようこそ", "ko": "박물관에 오신 것을 환영합니다",
                     "ar": "مرحبًا بكم في المتحف", "ru": "Добро пожаловать в музей"},
    "explore_h":    {"fr": "Explorer la collection", "en": "Explore the collection", "es": "Explore la colección", "de": "Die Sammlung entdecken",
                     "it": "Esplorate la collezione", "pt": "Explore a coleção", "nl": "Ontdek de collectie", "zh": "探索馆藏", "ja": "コレクションを見る",
                     "ko": "소장품 둘러보기", "ar": "استكشف المجموعة", "ru": "Исследуйте коллекцию"},
    "explore_lead": {"fr": "Quelques œuvres exposées aujourd'hui — touchez-en une et interrogez le guide.",
                     "en": "A few of the works on show today — tap one and ask the guide about it.",
                     "es": "Algunas de las obras expuestas hoy: toque una y pregunte a la guía.",
                     "de": "Einige der heute ausgestellten Werke – tippen Sie eines an und fragen Sie den Guide.",
                     "it": "Alcune delle opere esposte oggi: toccatene una e chiedete alla guida.",
                     "pt": "Algumas das obras em exposição hoje — toque numa e pergunte ao guia.",
                     "nl": "Enkele werken die vandaag te zien zijn — tik erop en vraag de gids ernaar.",
                     "zh": "今日展出的部分作品——点击任意一件，即可向导览提问。", "ja": "本日展示中の作品の一部です。作品をタップしてガイドに質問してください。",
                     "ko": "오늘 전시 중인 작품 일부입니다. 작품을 눌러 안내에게 물어보세요.", "ar": "بعض الأعمال المعروضة اليوم — اضغط على أحدها واسأل المرشد عنه.",
                     "ru": "Некоторые произведения сегодняшней экспозиции — коснитесь одного и спросите о нём гида."},
    "hero_work":    {"fr": "Exposé aujourd'hui", "en": "On show today", "es": "Expuesta hoy", "de": "Heute ausgestellt", "it": "In mostra oggi", "pt": "Em exposição hoje",
                     "nl": "Vandaag te zien", "zh": "今日展出", "ja": "本日の展示", "ko": "오늘의 전시", "ar": "معروض اليوم", "ru": "Сегодня в экспозиции"},
    "hero_ask":     {"fr": "Interroger le guide sur cette œuvre", "en": "Ask about this work", "es": "Preguntar por esta obra", "de": "Nach diesem Werk fragen",
                     "it": "Chiedete di quest'opera", "pt": "Perguntar sobre esta obra", "nl": "Vraag naar dit werk", "zh": "询问这件作品", "ja": "この作品について質問",
                     "ko": "이 작품에 대해 묻기", "ar": "اسأل عن هذا العمل", "ru": "Спросить об этом произведении"},
    "explore_ask":  {"fr": "Interroger le guide", "en": "Ask about this work", "es": "Preguntar por esta obra", "de": "Nach diesem Werk fragen",
                     "it": "Chiedete di quest'opera", "pt": "Perguntar sobre esta obra", "nl": "Vraag naar dit werk", "zh": "询问这件作品", "ja": "この作品について質問",
                     "ko": "이 작품에 대해 묻기", "ar": "اسأل عن هذا العمل", "ru": "Спросить об этом произведении"},
    "plan_h":       {"fr": "Préparer votre visite", "en": "Plan your visit", "es": "Prepare su visita", "de": "Ihren Besuch planen", "it": "Organizzate la visita",
                     "pt": "Prepare a sua visita", "nl": "Plan uw bezoek", "zh": "规划参观", "ja": "ご来館の準備", "ko": "방문 계획", "ar": "خطط لزيارتك",
                     "ru": "Спланируйте визит"},
    "q_hours":      {"fr": "Quels sont les horaires d'ouverture ?", "en": "What are the opening hours?", "es": "¿Cuál es el horario de apertura?",
                     "de": "Wie sind die Öffnungszeiten?", "it": "Quali sono gli orari di apertura?", "pt": "Qual é o horário de abertura?",
                     "nl": "Wat zijn de openingstijden?", "zh": "开放时间是什么？", "ja": "開館時間を教えてください。", "ko": "개관 시간은 어떻게 되나요?",
                     "ar": "ما هي مواعيد الفتح؟", "ru": "Какие часы работы?"},
    "q_tickets":    {"fr": "Combien coûte le billet ?", "en": "How much is a ticket?", "es": "¿Cuánto cuesta la entrada?", "de": "Was kostet der Eintritt?",
                     "it": "Quanto costa il biglietto?", "pt": "Quanto custa o bilhete?", "nl": "Wat kost een toegangskaartje?", "zh": "门票多少钱？",
                     "ja": "チケットの料金はいくらですか？", "ko": "입장권은 얼마인가요?", "ar": "كم سعر التذكرة؟", "ru": "Сколько стоит билет?"},
    "q_access":     {"fr": "Comment venir au musée ?", "en": "How do I get to the museum?", "es": "¿Cómo llego al museo?", "de": "Wie komme ich zum Museum?",
                     "it": "Come si arriva al museo?", "pt": "Como chego ao museu?", "nl": "Hoe kom ik bij het museum?", "zh": "如何前往博物馆？",
                     "ja": "美術館への行き方を教えてください。", "ko": "박물관에 어떻게 가나요?", "ar": "كيف أصل إلى المتحف؟", "ru": "Как добраться до музея?"},
    "q_accessible": {"fr": "Le musée est-il accessible en fauteuil roulant ?", "en": "Is the museum accessible to wheelchair users?",
                     "es": "¿Es accesible el museo en silla de ruedas?", "de": "Ist das Museum für Rollstuhlfahrer zugänglich?",
                     "it": "Il museo è accessibile in sedia a rotelle?", "pt": "O museu é acessível a cadeiras de rodas?",
                     "nl": "Is het museum toegankelijk voor rolstoelgebruikers?", "zh": "博物馆是否方便轮椅使用者通行？", "ja": "車椅子で館内を見学できますか？",
                     "ko": "휠체어 이용자도 박물관을 이용할 수 있나요?", "ar": "هل المتحف مهيأ لمستخدمي الكراسي المتحركة؟",
                     "ru": "Доступен ли музей для посетителей на инвалидных колясках?"},
    "q_hour":       {"fr": "Que voir en une heure ?", "en": "What should I see in an hour?", "es": "¿Qué puedo ver en una hora?", "de": "Was sollte ich in einer Stunde sehen?",
                     "it": "Cosa vedere in un'ora?", "pt": "O que ver numa hora?", "nl": "Wat kan ik in een uur zien?", "zh": "一小时内应该看什么？",
                     "ja": "1時間で何を見るべきですか？", "ko": "한 시간 동안 무엇을 보면 좋을까요?", "ar": "ماذا أشاهد في ساعة واحدة؟", "ru": "Что посмотреть за час?"},
    "q_exhibition": {"fr": "Quelle est l'exposition en cours ?", "en": "What is the current exhibition?", "es": "¿Cuál es la exposición actual?",
                     "de": "Welche Ausstellung läuft gerade?", "it": "Qual è la mostra in corso?", "pt": "Qual é a exposição atual?", "nl": "Welke tentoonstelling loopt er nu?",
                     "zh": "目前有什么展览？", "ja": "現在開催中の展覧会は何ですか？", "ko": "현재 진행 중인 전시는 무엇인가요?", "ar": "ما هو المعرض الحالي؟",
                     "ru": "Какая выставка идёт сейчас?"},
    "keep_h":       {"fr": "Continuer la visite", "en": "Keep exploring", "es": "Siga explorando", "de": "Weiter entdecken", "it": "Continuate a esplorare",
                     "pt": "Continue a explorar", "nl": "Verder ontdekken", "zh": "继续探索", "ja": "さらに見る", "ko": "계속 둘러보기", "ar": "واصل الاستكشاف",
                     "ru": "Продолжить знакомство"},
    "f_where":      {"fr": "Où se trouve « {title} » dans le musée ?", "en": "Where is “{title}” in the museum?", "es": "¿Dónde está «{title}» en el museo?",
                     "de": "Wo ist „{title}“ im Museum?", "it": "Dove si trova «{title}» nel museo?", "pt": "Onde fica «{title}» no museu?",
                     "nl": "Waar is “{title}” in het museum?", "zh": "《{title}》在博物馆的什么位置？", "ja": "「{title}」は館内のどこにありますか？",
                     "ko": "《{title}》은(는) 박물관 어디에 있나요?", "ar": "أين يوجد «{title}» في المتحف؟", "ru": "Где в музее находится «{title}»?"},
    "f_author":     {"fr": "Quelles autres œuvres de {author} sont exposées ?", "en": "What other works by {author} are on show?",
                     "es": "¿Qué otras obras de {author} se exponen?", "de": "Welche anderen Werke von {author} sind ausgestellt?",
                     "it": "Quali altre opere di {author} sono esposte?", "pt": "Que outras obras de {author} estão expostas?",
                     "nl": "Welke andere werken van {author} zijn te zien?", "zh": "还有哪些{author}的作品在展出？", "ja": "{author}の他の作品は展示されていますか？",
                     "ko": "{author}의 다른 작품도 전시되어 있나요?", "ar": "ما الأعمال الأخرى المعروضة لـ{author}؟",
                     "ru": "Какие ещё работы {author} представлены в экспозиции?"},
    "f_when":       {"fr": "De quand date « {title} », et comment a-t-elle été réalisée ?", "en": "When was “{title}” made, and how?",
                     "es": "¿Cuándo y cómo se hizo «{title}»?", "de": "Wann und wie wurde „{title}“ geschaffen?", "it": "Quando e come è stata realizzata «{title}»?",
                     "pt": "Quando e como foi feita «{title}»?", "nl": "Wanneer en hoe is “{title}” gemaakt?", "zh": "《{title}》创作于何时？是如何制作的？",
                     "ja": "「{title}」はいつ、どのように制作されましたか？", "ko": "《{title}》은(는) 언제, 어떻게 만들어졌나요?", "ar": "متى صُنع «{title}» وكيف؟",
                     "ru": "Когда и как было создано «{title}»?"},
    "f_tell":       {"fr": "Parlez-moi de « {title} »", "en": "Tell me about “{title}”", "es": "Hábleme de «{title}»", "de": "Erzählen Sie mir von „{title}“",
                     "it": "Parlatemi di «{title}»", "pt": "Fale-me de «{title}»", "nl": "Vertel me over “{title}”", "zh": "请介绍一下《{title}》",
                     "ja": "「{title}」について教えてください", "ko": "《{title}》에 대해 알려 주세요", "ar": "حدثني عن «{title}»", "ru": "Расскажите о «{title}»"},
    # v0.6.8 - new strings (the French too is a machine translation)
    "unofficial":   {"fr": "Traduction non officielle (IA) :", "en": "Unofficial translation (AI):", "es": "Traducción no oficial (IA):",
                     "de": "Inoffizielle Übersetzung (KI):", "it": "Traduzione non ufficiale (IA):", "pt": "Tradução não oficial (IA):",
                     "nl": "Onofficiële vertaling (AI):", "zh": "非官方翻译（AI）：", "ja": "非公式翻訳（AI）：", "ko": "비공식 번역(AI):",
                     "ar": "ترجمة غير رسمية (ذكاء اصطناعي):", "ru": "Неофициальный перевод (ИИ):"},
    "tr_ai":        {"fr": "traduit par IA", "en": "translated by AI", "es": "traducido por IA", "de": "von KI übersetzt", "it": "tradotto dall'IA",
                     "pt": "traduzido por IA", "nl": "vertaald door AI", "zh": "由AI翻译", "ja": "AIによる翻訳", "ko": "AI 번역", "ar": "مترجم بالذكاء الاصطناعي",
                     "ru": "переведено ИИ"},
    "new_tab":      {"fr": "(s'ouvre dans un nouvel onglet)", "en": "(opens in a new tab)", "es": "(se abre en una pestaña nueva)", "de": "(öffnet in einem neuen Tab)",
                     "it": "(si apre in una nuova scheda)", "pt": "(abre num novo separador)", "nl": "(opent in een nieuw tabblad)", "zh": "（在新标签页中打开）",
                     "ja": "（新しいタブで開きます）", "ko": "(새 탭에서 열림)", "ar": "(يُفتح في علامة تبويب جديدة)", "ru": "(откроется в новой вкладке)"},
    "inventory":    {"fr": "N° d'inventaire", "en": "Inventory no.", "es": "N.º de inventario", "de": "Inventarnr.", "it": "N. di inventario", "pt": "N.º de inventário",
                     "nl": "Inventarisnr.", "zh": "藏品编号", "ja": "所蔵番号", "ko": "소장품 번호", "ar": "رقم الجرد", "ru": "Инв. №"},
    "thanks_note":  {"fr": "Votre réponse nous aide à améliorer le guide.", "en": "Your answer helps us improve the guide.",
                     "es": "Su respuesta nos ayuda a mejorar la guía.", "de": "Ihre Rückmeldung hilft uns, den Guide zu verbessern.",
                     "it": "La vostra risposta ci aiuta a migliorare la guida.", "pt": "A sua resposta ajuda-nos a melhorar o guia.",
                     "nl": "Uw antwoord helpt ons de gids te verbeteren.", "zh": "您的反馈有助于我们改进导览。", "ja": "いただいた回答はガイドの改善に役立てます。",
                     "ko": "보내 주신 응답은 안내 개선에 도움이 됩니다.", "ar": "تساعدنا إجابتك على تحسين المرشد.", "ru": "Ваш ответ помогает нам улучшать гида."},
    # v0.7.1 (unit 71): voice_listening and voice_no_speech rewritten (listening ends by itself; "I didn't catch that - tap to try
    # again"), voice_again new ("Ask again" beside the words heard), voice_check gone (the words are sent at once)
    # v0.7.0: the guide's voice - English is the source; every other entry, the French too, is a machine translation
    # on the native-review list (NEW_IN_V070)
    'voice_speak': {'fr': 'Demander à voix haute', 'en': 'Ask by voice', 'es': 'Preguntar en voz alta', 'de': 'Per Sprache fragen', 'it': 'Chiedere a voce', 'pt': 'Perguntar por voz', 'nl': 'Met uw stem vragen', 'zh': '语音提问', 'ja': '音声で質問する', 'ko': '음성으로 질문하기', 'ar': 'اسأل بالصوت', 'ru': 'Спросить голосом'},
    'voice_stop': {'fr': 'Arrêter', 'en': 'Stop', 'es': 'Detener', 'de': 'Stopp', 'it': 'Ferma', 'pt': 'Parar', 'nl': 'Stoppen', 'zh': '停止', 'ja': '停止', 'ko': '중지', 'ar': 'إيقاف', 'ru': 'Стоп'},
    'voice_listening': {'fr': "J'écoute… posez votre question.", 'en': 'Listening… ask your question.', 'es': 'Escuchando… haga su pregunta.', 'de': 'Ich höre zu … stellen Sie Ihre Frage.', 'it': 'In ascolto… fate la vostra domanda.', 'pt': 'A ouvir… faça a sua pergunta.', 'nl': 'Ik luister… stel uw vraag.', 'zh': '正在聆听……请说出您的问题。', 'ja': '聞き取り中… ご質問をどうぞ。', 'ko': '듣고 있습니다… 질문해 주세요.', 'ar': 'أستمع… اطرح سؤالك.', 'ru': 'Слушаю… задайте ваш вопрос.'},
    'voice_working': {'fr': 'Je transcris vos mots…', 'en': 'Writing down your words…', 'es': 'Transcribiendo sus palabras…', 'de': 'Ihre Worte werden aufgeschrieben …', 'it': 'Sto trascrivendo le vostre parole…', 'pt': 'A transcrever as suas palavras…', 'nl': 'Uw woorden worden uitgeschreven…', 'zh': '正在记录您的话……', 'ja': 'お話しの内容を書き起こしています…', 'ko': '말씀하신 내용을 받아 적는 중입니다…', 'ar': 'أكتب كلماتك…', 'ru': 'Записываю ваши слова…'},
    'voice_too_long': {'fr': "C'était plus long que 15 secondes. Reposez votre question plus brièvement.", 'en': 'That was longer than 15 seconds. Please ask again, more briefly.', 'es': 'Ha durado más de 15 segundos. Vuelva a preguntar de forma más breve.', 'de': 'Das war länger als 15 Sekunden. Bitte fragen Sie noch einmal, kürzer.', 'it': 'Ha superato i 15 secondi. Riformulate la domanda più brevemente.', 'pt': 'Durou mais de 15 segundos. Volte a perguntar, de forma mais breve.', 'nl': 'Dat duurde langer dan 15 seconden. Stel uw vraag opnieuw, korter.', 'zh': '超过了15秒。请更简短地再问一次。', 'ja': '15秒を超えました。もう少し短く、もう一度お尋ねください。', 'ko': '15초를 넘었습니다. 더 짧게 다시 질문해 주세요.', 'ar': 'تجاوز ذلك 15 ثانية. يرجى إعادة السؤال بإيجاز أكثر.', 'ru': 'Запись длиннее 15 секунд. Пожалуйста, задайте вопрос ещё раз, короче.'},
    'voice_no_speech': {'fr': "Je n'ai pas bien entendu — touchez pour réessayer.", 'en': "I didn't catch that — tap to try again.", 'es': 'No le he entendido — toque para intentarlo de nuevo.', 'de': 'Das habe ich nicht verstanden — tippen Sie, um es noch einmal zu versuchen.', 'it': 'Non ho capito — toccate per riprovare.', 'pt': 'Não percebi — toque para tentar de novo.', 'nl': 'Dat heb ik niet verstaan — tik om het opnieuw te proberen.', 'zh': '没有听清楚——请点击重试。', 'ja': '聞き取れませんでした。タップしてもう一度お試しください。', 'ko': '잘 듣지 못했습니다. 다시 하려면 누르세요.', 'ar': 'لم أسمع ذلك جيدًا — اضغط للمحاولة مرة أخرى.', 'ru': 'Я не расслышал — нажмите, чтобы попробовать ещё раз.'},
    'voice_blocked': {'fr': "Le micro n'est pas disponible. Vous pouvez taper votre question.", 'en': 'The microphone is not available. You can type your question instead.', 'es': 'El micrófono no está disponible. Puede escribir su pregunta.', 'de': 'Das Mikrofon ist nicht verfügbar. Sie können Ihre Frage auch eintippen.', 'it': 'Il microfono non è disponibile. Potete scrivere la domanda.', 'pt': 'O microfone não está disponível. Pode escrever a sua pergunta.', 'nl': 'De microfoon is niet beschikbaar. U kunt uw vraag ook typen.', 'zh': '麦克风不可用。您可以改为输入问题。', 'ja': 'マイクが使用できません。質問を入力することもできます。', 'ko': '마이크를 사용할 수 없습니다. 질문을 입력하셔도 됩니다.', 'ar': 'الميكروفون غير متاح. يمكنك كتابة سؤالك بدلاً من ذلك.', 'ru': 'Микрофон недоступен. Вы можете написать вопрос.'},
    'voice_rec_none': {'fr': "La reconnaissance vocale n'est pas disponible pour le moment. Tapez votre question.", 'en': 'Speech recognition is not available right now. Please type your question.', 'es': 'El reconocimiento de voz no está disponible en este momento. Escriba su pregunta.', 'de': 'Die Spracherkennung ist gerade nicht verfügbar. Bitte tippen Sie Ihre Frage.', 'it': 'Il riconoscimento vocale non è disponibile al momento. Scrivete la domanda.', 'pt': 'O reconhecimento de voz não está disponível de momento. Escreva a sua pergunta.', 'nl': 'Spraakherkenning is nu niet beschikbaar. Typ uw vraag.', 'zh': '语音识别暂时不可用。请输入您的问题。', 'ja': '現在、音声認識は利用できません。質問を入力してください。', 'ko': '지금은 음성 인식을 사용할 수 없습니다. 질문을 입력해 주세요.', 'ar': 'التعرف على الصوت غير متاح حاليًا. يرجى كتابة سؤالك.', 'ru': 'Распознавание речи сейчас недоступно. Пожалуйста, напишите вопрос.'},
    'voice_listen': {'fr': 'Écouter', 'en': 'Listen', 'es': 'Escuchar', 'de': 'Anhören', 'it': 'Ascolta', 'pt': 'Ouvir', 'nl': 'Beluisteren', 'zh': '收听', 'ja': '聞く', 'ko': '듣기', 'ar': 'استمع', 'ru': 'Прослушать'},
    'voice_ai': {'fr': 'Voix générée par IA', 'en': 'AI voice', 'es': 'Voz generada por IA', 'de': 'KI-Stimme', 'it': "Voce generata dall'IA", 'pt': 'Voz gerada por IA', 'nl': 'AI-stem', 'zh': 'AI 合成语音', 'ja': 'AI音声', 'ko': 'AI 음성', 'ar': 'صوت مولَّد بالذكاء الاصطناعي', 'ru': 'Голос, созданный ИИ'},
    'voice_none': {'fr': 'Voix indisponible\xa0: la réponse est dans le texte ci-dessus.', 'en': 'Voice not available - the answer is in the text above.', 'es': 'Voz no disponible: la respuesta está en el texto de arriba.', 'de': 'Sprachausgabe nicht verfügbar – die Antwort steht im Text oben.', 'it': 'Voce non disponibile: la risposta è nel testo qui sopra.', 'pt': 'Voz indisponível: a resposta está no texto acima.', 'nl': 'Spraak niet beschikbaar – het antwoord staat in de tekst hierboven.', 'zh': '语音不可用，答案见上方文字。', 'ja': '音声は利用できません。回答は上の文章をご覧ください。', 'ko': '음성을 사용할 수 없습니다. 답변은 위의 글에 있습니다.', 'ar': 'الصوت غير متاح، والإجابة في النص أعلاه.', 'ru': 'Озвучивание недоступно — ответ приведён в тексте выше.'},
    # v0.7.2 (26 Oct 2026, unit 73): voice_asked (the words heard, with the language detected), voice_edit (a tap puts them in the box),
    # voice_privacy (the footer's one line on the voice); voice_lang (the language menu) and voice_again ("Ask again") gone
    'voice_asked': {'fr': 'Votre question ({lang})', 'en': 'You asked ({lang})', 'es': 'Su pregunta ({lang})', 'de': 'Ihre Frage ({lang})', 'it': 'La vostra domanda ({lang})', 'pt': 'A sua pergunta ({lang})', 'nl': 'Uw vraag ({lang})', 'zh': '您的问题（{lang}）', 'ja': 'ご質問（{lang}）', 'ko': '질문하신 내용 ({lang})', 'ar': 'سؤالك ({lang})', 'ru': 'Ваш вопрос ({lang})'},
    'voice_edit': {'fr': 'Touchez pour corriger', 'en': 'Tap to correct', 'es': 'Toque para corregir', 'de': 'Tippen Sie, um zu korrigieren', 'it': 'Toccate per correggere', 'pt': 'Toque para corrigir', 'nl': 'Tik om te verbeteren', 'zh': '点击即可修改', 'ja': 'タップして修正できます', 'ko': '수정하려면 누르세요', 'ar': 'اضغط للتصحيح', 'ru': 'Нажмите, чтобы исправить'},
    'voice_privacy': {'fr': "Votre voix est transcrite en texte en France et n'est pas conservée.", 'en': 'Your voice is turned into text in France and not kept.', 'es': 'Su voz se convierte en texto en Francia y no se conserva.', 'de': 'Ihre Stimme wird in Frankreich in Text umgewandelt und nicht gespeichert.', 'it': 'La vostra voce viene trascritta in testo in Francia e non viene conservata.', 'pt': 'A sua voz é convertida em texto em França e não é guardada.', 'nl': 'Uw stem wordt in Frankrijk omgezet in tekst en niet bewaard.', 'zh': '您的语音在法国转换为文字，不会被保留。', 'ja': '音声はフランス国内で文字に変換され、保存されません。', 'ko': '음성은 프랑스에서 텍스트로 변환되며 보관되지 않습니다.', 'ar': 'يُحوَّل صوتك إلى نص في فرنسا ولا يُحتفَظ به.', 'ru': 'Ваш голос преобразуется в текст во Франции и не сохраняется.'},
    # v0.7.3 (26 Oct 2026, unit 75, item 3b): the box's placeholder names both ways to ask while the voice is on
    'voice_placeholder': {'fr': 'Tapez votre question, ou touchez le micro', 'en': 'Type your question, or tap the microphone', 'es': 'Escriba su pregunta o toque el micrófono', 'de': 'Geben Sie Ihre Frage ein oder tippen Sie auf das Mikrofon', 'it': 'Scrivete la vostra domanda o toccate il microfono', 'pt': 'Escreva a sua pergunta ou toque no microfone', 'nl': 'Typ uw vraag of tik op de microfoon', 'zh': '输入您的问题，或点击麦克风', 'ja': '質問を入力するか、マイクをタップしてください', 'ko': '질문을 입력하거나 마이크를 누르세요', 'ar': 'اكتب سؤالك أو اضغط على الميكروفون', 'ru': 'Введите вопрос или нажмите на микрофон'},
}
NEW_IN_V068 = ("unofficial", "tr_ai", "new_tab", "inventory", "thanks_note")
NEW_IN_V070 = tuple(k for k in S if k.startswith("voice_"))   # v0.7.0: the voice's words - their French is a machine translation too

PLAN_CHIPS = ("q_hours", "q_tickets", "q_access", "q_accessible", "q_hour", "q_exhibition")


def native_review() -> list[tuple[str, str, str, str]]:
    """v0.6.8: the page's words that are machine translations, for a native speaker to check - (key, language, text, the English) for every
    language but English, and for French only the strings new in v0.6.8 (the museum wrote the earlier French)."""
    out = []
    for key, by in S.items():
        if key == "museum":
            continue
        for lang in LANGS:
            if lang == "en" or (lang == "fr" and key not in NEW_IN_V068 + NEW_IN_V070):
                continue
            out.append((key, lang, by[lang], by["en"]))
    return out


# v0.6.7 (14 Oct 2026; a colleague: "the citations could be excluded from the response") - the guide cites its records as [1], [2] (echo_v0
# drafts them, keeps them through the translation and puts them back when a translation drops them - keep_marks); the visitor reads the
# answer without them. This is render time only: the guide's own answer - its grounding check, its log, the answer cache - keeps its marks.
# v0.6.8: the "Based on" line is gone - each record is named once, in its source entry (source_entries).
_CITE_OPEN, _CITE_CLOSE = "[［【〔〖", "]］】〕〗"          # the ASCII mark and the full-width / CJK brackets a translation can turn it into
_CITE_NUM = r"\^?\d{1,2}"                                   # \d is every script's digit (１, ١); one or two digits - [1795-1875] is a date range, not a mark
_CITE_ONE = (r"[" + re.escape(_CITE_OPEN) + r"]\s*" + _CITE_NUM + r"(?:\s*[,，、،;；\-–—~〜～]\s*" + _CITE_NUM + r")*\s*(?:†[^"
             + re.escape(_CITE_CLOSE) + r"]{0,40})?[" + re.escape(_CITE_CLOSE) + r"]")
_CITE_SP = r"[ \t\u00a0\u202f\u3000]"
_CITE_RUN = re.compile(r"(?P<pre>" + _CITE_SP + r"*)(?P<marks>(?:" + _CITE_ONE + _CITE_SP + r"*)*" + _CITE_ONE + r")(?P<post>" + _CITE_SP + r"*)")
_CITE_CLOSING = set(".,;:!?…)]}»”’\"'、。，．！？：；）」』〉》،؛؟۔%")


def strip_citations(text: str | None) -> str:
    """v0.6.7: the answer as the visitor reads it - without the guide's citation marks ([1], [1][3], [1, 2] and the full-width or CJK
    forms ［1］ 【1】 〔1〕) and without the space a removed mark leaves before a full stop or a comma (« 18s [1]. » -> « 18s. »; « です［1］。 »
    -> « です。 »); a space typed before French « ; ! ? : » stays; between two sentences one space remains. An answer made of marks only
    is returned as it came."""
    if not text:
        return text or ""

    def drop(m):
        src, a, b = m.string, m.start(), m.end()
        before = src[a - 1] if a > 0 else "\n"
        after = src[b] if b < len(src) else "\n"
        if before in "\r\n" or after in "\r\n":               # at the start or the end of the text (or of a line): nothing is left behind
            return ""
        if after in _CITE_CLOSING:                             # « free [1]. » -> « free. »; « mardi [2] ! » keeps its French space
            return m.group("post")
        return " " if (m.group("pre") or m.group("post")) else ""

    out = _CITE_RUN.sub(drop, text).strip()
    return out or text




_LIST_ITEM = re.compile(r"^\s*(?:(?P<bullet>[-*•–])|(?P<num>\d{1,2})[.)])\s+(?P<text>\S.*)$")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")


def _inline(text: str) -> str:
    """Escaped first; then **bold** only - the one inline mark the guide may use."""
    return _BOLD.sub(r"<strong>\1</strong>", str(escape(text)))


def answer_html(text: str | None) -> Markup:
    """v0.6.8 (a colleague: "formatting ... can be improved for readability, instead of it just being a text dump"): the answer as short
    paragraphs and lists. A safe subset only: the text is escaped, its [n] marks dropped (strip_citations), then blank lines make
    paragraphs, lines that start with "- " (or "1.") make a list, and **…** makes bold - nothing else, never the model's own HTML. A
    one-paragraph answer stays <p class="answer"> as before."""
    t = strip_citations(text)
    blocks, para, items, kind = [], [], [], None

    def flush_para():
        if para:
            blocks.append(("p", " ".join(para))); para.clear()

    def flush_list():
        nonlocal kind
        if items:
            blocks.append((kind, list(items))); items.clear()
        kind = None
    for line in t.replace("\r\n", "\n").split("\n"):
        m = _LIST_ITEM.match(line)
        if m:
            flush_para()
            k = "ol" if m.group("num") else "ul"
            if kind and kind != k:
                flush_list()
            kind = k
            items.append(m.group("text").strip())
        elif line.strip():
            flush_list()
            para.append(line.strip())
        else:
            flush_para(); flush_list()
    flush_para(); flush_list()
    if len(blocks) <= 1 and (not blocks or blocks[0][0] == "p"):
        return Markup('<p class="answer">' + _inline(blocks[0][1] if blocks else t) + "</p>")
    html = []
    for k, v in blocks:
        if k == "p":
            html.append("<p>" + _inline(v) + "</p>")
        else:
            html.append(f"<{k}>" + "".join("<li>" + _inline(x) + "</li>" for x in v) + f"</{k}>")
    return Markup('<div class="answer">' + "".join(html) + "</div>")


def lang_href(code: str, ref: str | None = None, answer_page: bool = False) -> str:
    """v0.6.7 (finding 2 - "ask about the work, then translate: it sends me to the home page"): a language entry keeps the visitor where
    they are - /ask with the same work when a work or an answer is on screen, the front door otherwise; English and French also switch
    the chrome. The question never rides in it: it travels only in a POST body (with script, the browser's sessionStorage re-asks it)."""
    params = [("lang", code)] + ([("ui", code)] if code in ("en", "fr") else []) + ([("ref", ref)] if ref else [])
    return ("/ask" if (ref or answer_page) else "/") + "?" + urllib.parse.urlencode(params)


def nice_author(author) -> str:
    """'BARYE Antoine-Louis (1795-1875)' -> 'Barye Antoine-Louis'; 'anonyme' -> '' (no follow-up on an anonymous work)."""
    a = re.sub(r"\(.*?\)", "", str(author or "")).split(";")[0].strip()
    if not a or a.lower() in ("anonyme", "inconnu", "anonymous", "unknown"):
        return ""
    return " ".join(w if (w.isupper() and len(w) <= 3) else w.title() if w.isupper() else w for w in a.split())


def short_title(title, n: int = 60) -> str:
    t = str(title or "").split(";")[0].strip()
    t = re.sub(r"\s*\(Titre .*?\)\s*", " ", t).strip()                     # the catalogue's "(Titre en anglais : …)" asides stay off a tile
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def where_parts(location, lang: str) -> list[dict]:
    """v0.6.8: the guide's own location function (echo_v0.where_parts - one glossary, twelve languages) for the tiles and the "Where"
    lines; without the guide, the record's words as they are."""
    if _echo is not None and hasattr(_echo, "where_parts"):
        return _echo.where_parts(location, lang)
    loc = " ".join(str(location or "").split())
    return [{"text": loc, "lang": "fr", "kind": "as_written"}] if loc else []


def where(location, lang: str, building: bool = True) -> str:
    if _echo is not None and hasattr(_echo, "where"):
        return _echo.where(location, lang, building)
    return " ".join(str(location or "").split())


# ===================================================================================================================================
# v0.6.8 follow-up (14 Oct 2026; Alex: "Moreau Jean-Michel · En 1770" on the English door and tiles, and on the Arabic page) - a
# work's date in the page's language with the guide's ONE table (echo_v0.date_text; formatting, not translation, no AI label - the
# guide's record-quote line uses the same table): « En 1770 » -> 1770, « 1835 vers » -> c. 1835, « -300 av JC--200 av JC » -> 300 BC –
# 200 BC; French, and anything the table cannot read whole, as the record writes it. Without the guide, the record's words as they are.
DATE_FMT = getattr(_echo, "DATE_FMT", {})
DATE_RANGE_SEP = getattr(_echo, "DATE_RANGE_SEP", {})
DATE_LIST_SEP = getattr(_echo, "DATE_LIST_SEP", {})


def date_text(raw, ui: str) -> str:
    """A work's date in the page's language, by the guide's table (echo_v0.date_text); without the guide, exactly as the record writes it."""
    if _echo is not None and hasattr(_echo, "date_text"):
        return _echo.date_text(raw, ui)
    return " ".join(str(raw or "").split())


def date_lang(raw, shown: str, ui: str) -> str:
    """The language of a date as shown: the page's, unless the record's words were kept (French letters left in it)."""
    return "fr" if (re.search(r"[A-Za-zÀ-ÿ]", shown or "") and " ".join(str(raw or "").split()) == shown) else ui


# v0.6.8 follow-up (14 Oct 2026; Alex: the English ticket answer listed « MNAR practical information — Tarifs / Gratuité / Ateliers
# en famille, updated 2026-10-01 »): the practical-information entries named in the visitor's language. English is the museum's own
# name for each entry (museum-info.json v0.2.1, "title_en" - official, no AI label); the ten other languages are static translations
# of it, on the native-review list. An entry the table does not hold is named by no name on a non-French page - never its French one.
INFO_TITLES = {
    "Horaires d'ouverture": {"en": "Opening hours", "es": "Horario de apertura", "de": "Öffnungszeiten", "it": "Orari di apertura", "pt": "Horário de abertura", "nl": "Openingstijden", "zh": "开放时间", "ja": "開館時間", "ko": "개관 시간", "ar": "مواعيد الفتح", "ru": "Часы работы"},
    "Jours de fermeture annuels": {"en": "Annual closing days", "es": "Días de cierre anual", "de": "Jährliche Schließtage", "it": "Giorni di chiusura annuale", "pt": "Dias de encerramento anual", "nl": "Jaarlijkse sluitingsdagen", "zh": "年度闭馆日", "ja": "年間休館日", "ko": "연간 휴관일", "ar": "أيام الإغلاق السنوية", "ru": "Ежегодные выходные дни"},
    "Fermeture exceptionnelle — jeudi 12 novembre 2026": {"en": "Exceptional closure — Thursday 12 November 2026", "es": "Cierre excepcional — jueves 12 de noviembre de 2026", "de": "Außerordentliche Schließung — Donnerstag, 12. November 2026", "it": "Chiusura straordinaria — giovedì 12 novembre 2026", "pt": "Encerramento excecional — quinta-feira, 12 de novembro de 2026", "nl": "Uitzonderlijke sluiting — donderdag 12 november 2026", "zh": "临时闭馆 — 2026年11月12日（星期四）", "ja": "臨時休館 — 2026年11月12日（木）", "ko": "임시 휴관 — 2026년 11월 12일(목)", "ar": "إغلاق استثنائي — الخميس 12 نوفمبر 2026", "ru": "Внеплановое закрытие — четверг, 12 ноября 2026 г."},
    "Tarifs": {"en": "Ticket prices", "es": "Precios de las entradas", "de": "Eintrittspreise", "it": "Prezzi dei biglietti", "pt": "Preços dos bilhetes", "nl": "Toegangsprijzen", "zh": "门票价格", "ja": "入館料", "ko": "입장료", "ar": "أسعار التذاكر", "ru": "Цены на билеты"},
    "Gratuité": {"en": "Free admission", "es": "Entrada gratuita", "de": "Freier Eintritt", "it": "Ingresso gratuito", "pt": "Entrada gratuita", "nl": "Gratis toegang", "zh": "免费入场", "ja": "無料入館", "ko": "무료 입장", "ar": "الدخول المجاني", "ru": "Бесплатный вход"},
    "Réservation, billets horodatés et validité": {"en": "Booking, timed tickets and validity", "es": "Reserva, entradas con horario y validez", "de": "Reservierung, Zeitfenstertickets und Gültigkeit", "it": "Prenotazione, biglietti a orario e validità", "pt": "Reserva, bilhetes com horário e validade", "nl": "Reserveren, tickets met tijdslot en geldigheid", "zh": "预约、分时段门票及有效期", "ja": "予約・日時指定券・有効期間", "ko": "예약, 시간 지정 입장권 및 유효 기간", "ar": "الحجز والتذاكر المحددة بموعد وصلاحيتها", "ru": "Бронирование, билеты на сеанс и срок действия"},
    "Carte des Amis du MNAR": {"en": "MNAR Friends card (membership)", "es": "Tarjeta de Amigos del MNAR (membresía)", "de": "Freundeskarte des MNAR (Mitgliedschaft)", "it": "Tessera Amici del MNAR (adesione)", "pt": "Cartão de Amigos do MNAR (adesão)", "nl": "Vriendenkaart van het MNAR (lidmaatschap)", "zh": "MNAR之友卡（会员）", "ja": "MNAR友の会カード（会員）", "ko": "MNAR 후원회 카드(회원)", "ar": "بطاقة أصدقاء MNAR (العضوية)", "ru": "Карта друзей MNAR (членство)"},
    "Groupes et scolaires": {"en": "Groups and school visits", "es": "Grupos y visitas escolares", "de": "Gruppen und Schulklassen", "it": "Gruppi e scuole", "pt": "Grupos e visitas escolares", "nl": "Groepen en schoolbezoeken", "zh": "团体与学校参观", "ja": "団体・学校見学", "ko": "단체 및 학교 방문", "ar": "المجموعات والزيارات المدرسية", "ru": "Группы и школьные визиты"},
    "Moyens de paiement": {"en": "Payment methods", "es": "Formas de pago", "de": "Zahlungsmittel", "it": "Metodi di pagamento", "pt": "Meios de pagamento", "nl": "Betaalmogelijkheden", "zh": "支付方式", "ja": "お支払い方法", "ko": "결제 수단", "ar": "طرق الدفع", "ru": "Способы оплаты"},
    "Venir au musée — adresse et transports": {"en": "Getting here — address and public transport", "es": "Cómo llegar — dirección y transporte público", "de": "Anreise — Adresse und öffentliche Verkehrsmittel", "it": "Come arrivare — indirizzo e trasporti pubblici", "pt": "Como chegar — morada e transportes públicos", "nl": "Bereikbaarheid — adres en openbaar vervoer", "zh": "交通指南 — 地址与公共交通", "ja": "アクセス — 所在地と公共交通機関", "ko": "오시는 길 — 주소와 대중교통", "ar": "الوصول إلى المتحف — العنوان والمواصلات العامة", "ru": "Как добраться — адрес и общественный транспорт"},
    "Voiture, vélo et dépose-minute": {"en": "Car, bicycle and drop-off", "es": "Coche, bicicleta y parada rápida", "de": "Auto, Fahrrad und Kurzzeithalt", "it": "Auto, bicicletta e sosta breve", "pt": "Carro, bicicleta e paragem rápida", "nl": "Auto, fiets en kiss-and-ride", "zh": "汽车、自行车与临时停车点", "ja": "車・自転車・送迎用停車場所", "ko": "자동차, 자전거 및 승하차 구역", "ar": "السيارة والدراجة ونقطة الإنزال", "ru": "Автомобиль, велосипед и зона высадки"},
    "Accessibilité — mobilité réduite": {"en": "Accessibility — reduced mobility", "es": "Accesibilidad — movilidad reducida", "de": "Barrierefreiheit — eingeschränkte Mobilität", "it": "Accessibilità — mobilità ridotta", "pt": "Acessibilidade — mobilidade reduzida", "nl": "Toegankelijkheid — beperkte mobiliteit", "zh": "无障碍 — 行动不便人士", "ja": "バリアフリー — 移動に制約のある方", "ko": "접근성 — 거동이 불편한 분", "ar": "إمكانية الوصول — ذوو الحركة المحدودة", "ru": "Доступность — маломобильные посетители"},
    "Accessibilité — déficience visuelle, auditive et matinées calmes": {"en": "Accessibility — visual and hearing impairment, calm mornings", "es": "Accesibilidad — discapacidad visual y auditiva, mañanas tranquilas", "de": "Barrierefreiheit — Seh- und Hörbehinderung, ruhige Vormittage", "it": "Accessibilità — disabilità visiva e uditiva, mattine tranquille", "pt": "Acessibilidade — deficiência visual e auditiva, manhãs calmas", "nl": "Toegankelijkheid — visuele en auditieve beperking, rustige ochtenden", "zh": "无障碍 — 视障与听障人士、安静上午", "ja": "バリアフリー — 視覚・聴覚に障害のある方、静かな朝の時間", "ko": "접근성 — 시각·청각 장애, 조용한 오전", "ar": "إمكانية الوصول — الإعاقة البصرية والسمعية والصباحات الهادئة", "ru": "Доступность — нарушения зрения и слуха, тихие утра"},
    "Vestiaire et consignes": {"en": "Cloakroom and lockers", "es": "Guardarropa y taquillas", "de": "Garderobe und Schließfächer", "it": "Guardaroba e armadietti", "pt": "Bengaleiro e cacifos", "nl": "Garderobe en kluisjes", "zh": "衣帽间与储物柜", "ja": "クローク・コインロッカー", "ko": "물품 보관소 및 사물함", "ar": "غرفة المعاطف والخزائن", "ru": "Гардероб и камеры хранения"},
    "Café et librairie-boutique": {"en": "Café and bookshop", "es": "Cafetería y librería-tienda", "de": "Café und Museumsbuchhandlung", "it": "Caffetteria e libreria-bookshop", "pt": "Café e livraria-loja", "nl": "Café en museumwinkel", "zh": "咖啡馆与书店", "ja": "カフェ・ミュージアムショップ", "ko": "카페 및 서점·기념품점", "ar": "المقهى ومتجر الكتب", "ru": "Кафе и книжный магазин"},
    "Toilettes, espaces bébé et poussettes": {"en": "Toilets, baby facilities and pushchairs", "es": "Aseos, espacios para bebés y cochecitos", "de": "Toiletten, Wickelräume und Kinderwagen", "it": "Servizi igienici, spazi per neonati e passeggini", "pt": "Casas de banho, espaços para bebés e carrinhos", "nl": "Toiletten, babyvoorzieningen en kinderwagens", "zh": "洗手间、母婴设施与婴儿车", "ja": "トイレ・ベビールーム・ベビーカー", "ko": "화장실, 수유실 및 유모차", "ar": "دورات المياه ومرافق الرضّع وعربات الأطفال", "ru": "Туалеты, комнаты матери и ребёнка, коляски"},
    "Wi-Fi et objets trouvés": {"en": "Wi-Fi and lost property", "es": "Wi-Fi y objetos perdidos", "de": "WLAN und Fundsachen", "it": "Wi-Fi e oggetti smarriti", "pt": "Wi-Fi e perdidos e achados", "nl": "Wifi en gevonden voorwerpen", "zh": "无线网络与失物招领", "ja": "Wi-Fi・忘れ物", "ko": "와이파이 및 분실물", "ar": "شبكة Wi-Fi والمفقودات", "ru": "Wi-Fi и бюро находок"},
    "Photographies et vidéos": {"en": "Photography and filming", "es": "Fotografía y vídeo", "de": "Fotografieren und Filmen", "it": "Fotografie e video", "pt": "Fotografia e vídeo", "nl": "Fotograferen en filmen", "zh": "拍照与录像", "ja": "写真・動画撮影", "ko": "사진 및 영상 촬영", "ar": "التصوير الفوتوغرافي والفيديو", "ru": "Фото- и видеосъёмка"},
    "Règles de visite": {"en": "Visitor rules", "es": "Normas de la visita", "de": "Besucherordnung", "it": "Regole di visita", "pt": "Regras de visita", "nl": "Bezoekersregels", "zh": "参观须知", "ja": "観覧のルール", "ko": "관람 규칙", "ar": "قواعد الزيارة", "ru": "Правила посещения"},
    "Visites guidées": {"en": "Guided tours", "es": "Visitas guiadas", "de": "Führungen", "it": "Visite guidate", "pt": "Visitas guiadas", "nl": "Rondleidingen", "zh": "导览参观", "ja": "ガイドツアー", "ko": "가이드 투어", "ar": "الجولات المصحوبة بمرشد", "ru": "Экскурсии"},
    "Application de visite et audioguide en douze langues": {"en": "Visit app and audio guide in twelve languages", "es": "Aplicación de visita y audioguía en doce idiomas", "de": "Besucher-App und Audioguide in zwölf Sprachen", "it": "App di visita e audioguida in dodici lingue", "pt": "Aplicação de visita e audioguia em doze línguas", "nl": "Bezoekersapp en audiotour in twaalf talen", "zh": "参观应用与十二种语言的语音导览", "ja": "見学アプリと12言語の音声ガイド", "ko": "관람 앱 및 12개 언어 오디오 가이드", "ar": "تطبيق الزيارة والدليل الصوتي باثنتي عشرة لغة", "ru": "Приложение для посещения и аудиогид на двенадцати языках"},
    "Familles et enfants": {"en": "Families and children", "es": "Familias y niños", "de": "Familien und Kinder", "it": "Famiglie e bambini", "pt": "Famílias e crianças", "nl": "Gezinnen en kinderen", "zh": "家庭与儿童", "ja": "ご家族・お子さま", "ko": "가족 및 어린이", "ar": "العائلات والأطفال", "ru": "Семьи и дети"},
    "Exposition temporaire — « Lumières du Nord. Paysages, 1850-1914 »": {"en": "Temporary exhibition — “Northern Light. Landscapes, 1850–1914”", "es": "Exposición temporal — «Luz del Norte. Paisajes, 1850–1914»", "de": "Wechselausstellung — „Nordisches Licht. Landschaften, 1850–1914“", "it": "Mostra temporanea — «Luce del Nord. Paesaggi, 1850–1914»", "pt": "Exposição temporária — «Luz do Norte. Paisagens, 1850–1914»", "nl": "Tijdelijke tentoonstelling — “Licht van het Noorden. Landschappen, 1850–1914”", "zh": "临时展览 — 《北方之光：风景，1850–1914》", "ja": "企画展 — 「北方の光 風景画 1850–1914」", "ko": "기획전 — 《북쪽의 빛: 풍경, 1850–1914》", "ar": "معرض مؤقت — «ضوء الشمال. مناظر طبيعية، 1850–1914»", "ru": "Временная выставка — «Северный свет. Пейзажи, 1850–1914»"},
    "Exposition passée — « Portraits d'atelier » (terminée le 13 septembre 2026)": {"en": "Past exhibition — “Studio Portraits” (ended 13 September 2026)", "es": "Exposición pasada — «Retratos de estudio» (finalizada el 13 de septiembre de 2026)", "de": "Vergangene Ausstellung — „Atelierporträts“ (beendet am 13. September 2026)", "it": "Mostra conclusa — «Ritratti d'atelier» (terminata il 13 settembre 2026)", "pt": "Exposição passada — «Retratos de estúdio» (terminou a 13 de setembro de 2026)", "nl": "Afgelopen tentoonstelling — “Atelierportretten” (beëindigd op 13 september 2026)", "zh": "已结束的展览 — 《工作室肖像》（2026年9月13日结束）", "ja": "終了した展覧会 — 「アトリエの肖像」（2026年9月13日終了）", "ko": "지난 전시 — 《아틀리에 초상》(2026년 9월 13일 종료)", "ar": "معرض سابق — «صور الاستوديو» (انتهى في 13 سبتمبر 2026)", "ru": "Прошедшая выставка — «Портреты из мастерской» (завершилась 13 сентября 2026 г.)"},
    "Nous contacter": {"en": "Contact us", "es": "Contacto", "de": "Kontakt", "it": "Contatti", "pt": "Contactos", "nl": "Contact", "zh": "联系我们", "ja": "お問い合わせ", "ko": "문의하기", "ar": "اتصل بنا", "ru": "Контакты"},
    "Urgences, premiers secours et enfant perdu": {"en": "Emergencies, first aid and lost children", "es": "Emergencias, primeros auxilios y niños perdidos", "de": "Notfälle, Erste Hilfe und verlorene Kinder", "it": "Emergenze, primo soccorso e bambini smarriti", "pt": "Emergências, primeiros socorros e crianças perdidas", "nl": "Noodgevallen, eerste hulp en vermiste kinderen", "zh": "紧急情况、急救与走失儿童", "ja": "緊急時・応急手当・迷子", "ko": "응급 상황, 응급 처치 및 미아", "ar": "الطوارئ والإسعافات الأولية والأطفال التائهون", "ru": "Экстренные случаи, первая помощь и потерявшиеся дети"},
    "Le musée en bref": {"en": "About the museum", "es": "El museo en breve", "de": "Das Museum im Überblick", "it": "Il museo in breve", "pt": "O museu em resumo", "nl": "Het museum in het kort", "zh": "博物馆概况", "ja": "美術館について", "ko": "박물관 소개", "ar": "نبذة عن المتحف", "ru": "О музее"},
    "Écho, le guide numérique — ce qu'il est et ce qu'il peut faire": {"en": "Echo, the digital guide — what it is and what it can do", "es": "Echo, la guía digital — qué es y qué puede hacer", "de": "Echo, der digitale Guide — was er ist und was er kann", "it": "Echo, la guida digitale — che cos'è e che cosa può fare", "pt": "Echo, o guia digital — o que é e o que pode fazer", "nl": "Echo, de digitale gids — wat het is en wat het kan", "zh": "Echo 数字导览 — 是什么、能做什么", "ja": "デジタルガイド「Echo」 — その役割とできること", "ko": "디지털 안내 Echo — 무엇이며 무엇을 할 수 있는지", "ar": "Echo، المرشد الرقمي — ما هو وماذا يمكنه أن يفعل", "ru": "Echo, цифровой гид — что это и что он умеет"},
    "Vos données lors d'une conversation avec Écho": {"en": "Your data when you talk to Echo", "es": "Sus datos cuando habla con Echo", "de": "Ihre Daten im Gespräch mit Echo", "it": "I vostri dati quando parlate con Echo", "pt": "Os seus dados quando fala com o Echo", "nl": "Uw gegevens wanneer u met Echo praat", "zh": "与 Echo 对话时您的数据", "ja": "Echoとの会話におけるお客様のデータ", "ko": "Echo와 대화할 때의 개인정보", "ar": "بياناتك عند التحدث مع Echo", "ru": "Ваши данные при общении с Echo"},
    "Horaires des fêtes de fin d'année 2026": {"en": "Christmas and New Year hours 2026", "es": "Horario de Navidad y Año Nuevo 2026", "de": "Öffnungszeiten zu Weihnachten und Neujahr 2026", "it": "Orari di Natale e Capodanno 2026", "pt": "Horário de Natal e Ano Novo 2026", "nl": "Openingstijden kerst en nieuwjaar 2026", "zh": "2026年圣诞及新年开放时间", "ja": "2026年 年末年始の開館時間", "ko": "2026년 연말연시 개관 시간", "ar": "مواعيد عطلة عيد الميلاد ورأس السنة 2026", "ru": "Часы работы в новогодние праздники 2026"},
    "Nocturne du vendredi — ce qui est ouvert": {"en": "Friday late opening — what is open", "es": "Apertura nocturna del viernes — qué está abierto", "de": "Abendöffnung am Freitag — was geöffnet ist", "it": "Apertura serale del venerdì — che cosa è aperto", "pt": "Abertura noturna de sexta-feira — o que está aberto", "nl": "Avondopenstelling op vrijdag — wat er open is", "zh": "周五夜场 — 开放区域", "ja": "金曜夜間開館 — 開いている施設", "ko": "금요일 야간 개관 — 운영 시설", "ar": "الفتح المسائي يوم الجمعة — ما هو مفتوح", "ru": "Пятничный вечерний режим — что открыто"},
    "Plan du musée et parcours de visite": {"en": "Floor plan and visit route", "es": "Plano del museo y recorrido de visita", "de": "Museumsplan und Rundgang", "it": "Pianta del museo e percorso di visita", "pt": "Planta do museu e percurso de visita", "nl": "Plattegrond en bezoekroute", "zh": "博物馆平面图与参观路线", "ja": "館内マップと見学ルート", "ko": "박물관 안내도 및 관람 동선", "ar": "خريطة المتحف ومسار الزيارة", "ru": "План музея и маршрут осмотра"},
    "Une heure au musée — le parcours des chefs-d'œuvre": {"en": "One hour at the museum — the highlights route", "es": "Una hora en el museo — el recorrido de las obras maestras", "de": "Eine Stunde im Museum — der Rundgang der Meisterwerke", "it": "Un'ora al museo — il percorso dei capolavori", "pt": "Uma hora no museu — o percurso das obras-primas", "nl": "Een uur in het museum — de route langs de topstukken", "zh": "博物馆一小时 — 精品参观路线", "ja": "美術館で1時間 — 名品めぐりルート", "ko": "박물관에서 한 시간 — 명작 관람 코스", "ar": "ساعة في المتحف — مسار الروائع", "ru": "Час в музее — маршрут по шедеврам"},
    "Programme d'octobre à décembre 2026": {"en": "Programme — October to December 2026", "es": "Programa — de octubre a diciembre de 2026", "de": "Programm — Oktober bis Dezember 2026", "it": "Programma — da ottobre a dicembre 2026", "pt": "Programa — de outubro a dezembro de 2026", "nl": "Programma — oktober tot december 2026", "zh": "活动安排 — 2026年10月至12月", "ja": "プログラム — 2026年10月〜12月", "ko": "프로그램 — 2026년 10월~12월", "ar": "البرنامج — من أكتوبر إلى ديسمبر 2026", "ru": "Программа — с октября по декабрь 2026 г."},
    "Prochaine exposition — « Dessins de maîtres » (printemps 2027)": {"en": "Upcoming exhibition — “Master Drawings” (spring 2027)", "es": "Próxima exposición — «Dibujos de maestros» (primavera de 2027)", "de": "Nächste Ausstellung — „Meisterzeichnungen“ (Frühjahr 2027)", "it": "Prossima mostra — «Disegni di maestri» (primavera 2027)", "pt": "Próxima exposição — «Desenhos de mestres» (primavera de 2027)", "nl": "Volgende tentoonstelling — “Meestertekeningen” (voorjaar 2027)", "zh": "即将举办的展览 — 《大师素描》（2027年春季）", "ja": "次回展覧会 — 「巨匠の素描」（2027年春）", "ko": "다음 전시 — 《거장의 드로잉》(2027년 봄)", "ar": "المعرض القادم — «رسومات الأساتذة» (ربيع 2027)", "ru": "Следующая выставка — «Рисунки мастеров» (весна 2027 г.)"},
    "Images, reproductions et licences": {"en": "Images, reproductions and licensing", "es": "Imágenes, reproducciones y licencias", "de": "Bilder, Reproduktionen und Lizenzen", "it": "Immagini, riproduzioni e licenze", "pt": "Imagens, reproduções e licenças", "nl": "Afbeeldingen, reproducties en licenties", "zh": "图像、复制品与授权", "ja": "画像・複製・ライセンス", "ko": "이미지, 복제 및 라이선스", "ar": "الصور والنسخ والتراخيص", "ru": "Изображения, репродукции и лицензии"},
    "Bibliothèque, documentation et consultation des œuvres": {"en": "Library, documentation and study visits", "es": "Biblioteca, documentación y consulta de obras", "de": "Bibliothek, Dokumentation und Studienbesuche", "it": "Biblioteca, documentazione e consultazione delle opere", "pt": "Biblioteca, documentação e consulta de obras", "nl": "Bibliotheek, documentatie en studiebezoeken", "zh": "图书馆、文献资料与藏品查阅", "ja": "図書室・資料・作品閲覧", "ko": "도서관, 자료 및 작품 열람", "ar": "المكتبة والتوثيق والاطلاع على الأعمال", "ru": "Библиотека, документация и изучение произведений"},
    "Proposer une œuvre — dons et legs": {"en": "Offering a work — gifts and bequests", "es": "Ofrecer una obra — donaciones y legados", "de": "Ein Werk anbieten — Schenkungen und Vermächtnisse", "it": "Proporre un'opera — donazioni e lasciti", "pt": "Propor uma obra — doações e legados", "nl": "Een werk aanbieden — schenkingen en legaten", "zh": "捐赠作品 — 捐赠与遗赠", "ja": "作品のご寄贈 — 寄贈・遺贈", "ko": "작품 기증 — 기증 및 유증", "ar": "عرض عمل فني — الهبات والوصايا", "ru": "Предложить произведение — дары и завещания"},
    "Dessiner dans les salles": {"en": "Sketching in the galleries", "es": "Dibujar en las salas", "de": "Zeichnen in den Ausstellungsräumen", "it": "Disegnare nelle sale", "pt": "Desenhar nas salas", "nl": "Tekenen in de zalen", "zh": "在展厅内写生", "ja": "展示室でのスケッチ", "ko": "전시실 내 스케치", "ar": "الرسم في القاعات", "ru": "Рисование в залах"},
    "Échanges, remboursements et billets perdus": {"en": "Exchanges, refunds and lost tickets", "es": "Cambios, reembolsos y entradas perdidas", "de": "Umtausch, Erstattungen und verlorene Tickets", "it": "Cambi, rimborsi e biglietti smarriti", "pt": "Trocas, reembolsos e bilhetes perdidos", "nl": "Omruilen, terugbetalingen en verloren tickets", "zh": "退换、退款与遗失门票", "ja": "交換・払い戻し・チケット紛失", "ko": "교환, 환불 및 분실 입장권", "ar": "الاستبدال والاسترداد والتذاكر المفقودة", "ru": "Обмен, возврат и утерянные билеты"},
}
INFO_LINE = {"fr": ("Informations pratiques MNAR", ", mises à jour le {date}"), "en": ("MNAR practical information", ", updated {date}"),
             "es": ("Información práctica del MNAR", ", actualizada el {date}"), "de": ("Praktische Informationen des MNAR", ", aktualisiert am {date}"),
             "it": ("Informazioni pratiche del MNAR", ", aggiornate il {date}"), "pt": ("Informações práticas do MNAR", ", atualizadas em {date}"),
             "nl": ("Praktische informatie van het MNAR", ", bijgewerkt op {date}"), "zh": ("MNAR 实用信息", "，更新于{date}"), "ja": ("MNAR 利用案内", "（{date}更新）"),
             "ko": ("MNAR 이용 안내", " ({date} 업데이트)"), "ar": ("معلومات عملية من MNAR", "، حُدِّثت في {date}"), "ru": ("Практическая информация MNAR", ", обновлено {date}")}
MONTHS = {"fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
          "en": "January February March April May June July August September October November December",
          "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
          "de": "Januar Februar März April Mai Juni Juli August September Oktober November Dezember",
          "it": "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre",
          "pt": "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro",
          "nl": "januari februari maart april mei juni juli augustus september oktober november december",
          "ar": "يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر",
          "ru": "января февраля марта апреля мая июня июля августа сентября октября ноября декабря"}
LONG_DATE = {"fr": "{d1} {month} {y}", "en": "{d} {month} {y}", "es": "{d} de {month} de {y}", "de": "{d}. {month} {y}", "it": "{d1} {month} {y}",
             "pt": "{d} de {month} de {y}", "nl": "{d} {month} {y}", "zh": "{y}年{m}月{d}日", "ja": "{y}年{m}月{d}日", "ko": "{y}년 {m}월 {d}일",
             "ar": "{d} {month} {y}", "ru": "{d} {month} {y} г."}


def long_date(iso, ui: str) -> str:
    """'2026-10-01' in the page's language: 1 October 2026 · 1er octobre 2026 · 1. Oktober 2026 · 2026年10月1日 · 1 октября 2026 г.
    Anything that is not an ISO date comes back unchanged."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", str(iso or "").strip())
    if not m or ui not in LANGS or not 1 <= int(m.group(2)) <= 12:
        return str(iso or "").strip()
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    first = {"fr": "1er", "it": "1º"}.get(ui, "1") if d == 1 else str(d)
    month = MONTHS[ui].split()[mo - 1] if ui in MONTHS else ""
    return LONG_DATE[ui].format(d=d, d1=first, m=mo, y=y, month=month)


def info_name(title, ui: str) -> str:
    """A practical-information entry's name in the page's language - the museum's own for French and English (title_en), the table's
    for the ten others; '' when the table does not hold it (never the French name on a non-French page)."""
    t = " ".join(str(title or "").replace("’", "'").split())
    if ui == "fr":
        return t
    return (INFO_TITLES.get(t) or {}).get(ui, "")


def info_line(title, iso_date, ui: str) -> str:
    """v0.6.8 follow-up: the source line of a practical-information entry in the page's language - « MNAR practical information — Ticket
    prices, updated 1 October 2026 »; without a known name: « MNAR practical information, updated 1 October 2026 »."""
    base, upd = INFO_LINE.get(ui, INFO_LINE["en"])
    name = info_name(title, ui)
    date = long_date(iso_date, ui) if iso_date else ""
    return base + (f" — {name}" if name else "") + (upd.format(date=date) if date else "")


DATE_FR_EXAMPLES = {"circa": "« Vers 1770 », « 1835 vers »", "before": "« Avant 1800 », « 1800 avant »", "after": "« Après 1800 », « 1800 après »",
                    "between": "« Entre 1820 et 1830 »", "bc": "« -300 av JC »", "ad": "« 300 ap JC »"}


def native_review_formats() -> list[tuple[str, str, str, str, str]]:
    """v0.6.8 follow-up: the follow-up's words for a native speaker - (table, key, language, text, the English): the date patterns in the
    eleven languages that change them, the separators that differ, the long date and its months and the information line (French and
    the ten others - the English line is the guide's own), and the forty entry names in the ten languages the museum did not write."""
    out = []
    for kind, by in DATE_FMT.items():                              # the guide's table (echo_v0.DATE_FMT), the page's and the record quote's
        out += [("DATE_FMT", f"{kind} — {DATE_FR_EXAMPLES[kind]}", lang, by[lang], by["en"]) for lang in LANGS if lang != "fr"]
    for name, table, default in (("range separator", DATE_RANGE_SEP, " – "), ("list separator", DATE_LIST_SEP, ", ")):
        out += [("DATE_RANGE_SEP" if table is DATE_RANGE_SEP else "DATE_LIST_SEP", name, lang, table[lang], default) for lang in LANGS if table.get(lang, default) != default]
    for lang in LANGS:
        if lang == "en":
            continue
        months = f" · {MONTHS[lang]}" if lang in MONTHS else ""
        out.append(("LONG_DATE, MONTHS", "updated date — 2026-10-01", lang, long_date("2026-10-01", lang) + months, long_date("2026-10-01", "en") + " · " + MONTHS["en"]))
        if lang != "fr":
            base, upd = INFO_LINE[lang]
            out.append(("INFO_LINE", "Informations pratiques MNAR — {name}, mises à jour le {date}", lang, base + " — {name}" + upd, INFO_LINE["en"][0] + " — {name}" + INFO_LINE["en"][1]))
    for title, by in INFO_TITLES.items():
        out += [("INFO_TITLES", title, lang, by[lang], by["en"]) for lang in LANGS if lang not in ("fr", "en")]
    return out


def _fold(s) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(s or ""))
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in s if not unicodedata.combining(c)).lower()).strip()


def title_translation(title: str | None, ui: str) -> tuple[str | None, bool]:
    """v0.6.8 (a colleague: keep the original title, "and below it show an "unofficial translation""): (the translation this process
    already holds, whether one is still to come). None, False for the records' own language, a missing guide, or a translation that is
    the title itself (a name); the page never waits for one - main.py asks the guide in the background and visitor.js fills it in."""
    if not title or ui == "fr" or ui not in LANGS or _echo is None or not hasattr(_echo, "cached_translation"):
        return None, False
    tr = _echo.cached_translation("title", title, ui)
    if tr is None:
        return None, True
    return (None, False) if _fold(tr) == _fold(title) else (tr, False)


def pick_explore(pictured: list[dict] | None, others: list[dict] | None, n: int = 6, day: int | None = None) -> list[dict]:
    """v0.5.1: which published works stand at the front door today. Works whose photograph is open come first (there will be few of
    them at first - a national catalogue's photographs are mostly « © musée » - so the door must not leave them to chance), then the
    rest, each group rotated by the day so the door changes; a work appears once; only works with a title."""
    day = datetime.date.today().timetuple().tm_yday if day is None else day
    seen, pic, rest = set(), [], []
    for h in list(pictured or []) + list(others or []):
        key = str(h.get("objectId") or h.get("ref") or "")
        if not h.get("title") or key in seen:
            continue
        seen.add(key)
        (pic if h.get("has_image") else rest).append(h)
    def rotate(xs, k):
        if not xs or k <= 0:
            return []
        start = (day * k) % len(xs)
        return (xs + xs)[start:start + min(k, len(xs))]
    out = rotate(pic, n)
    return out + rotate(rest, n - len(out))


def hero_pick(candidates: list[dict] | None, rng=None) -> dict | None:
    """v0.6.8 (a colleague: "Would be great to see the art in the header change whenever the page is refreshed"): the work that lights the
    front door, drawn at random on every page view (the pages are no-store, so a refresh draws again) among the eligible: a public work
    whose photograph's rights are clear and that the page holds (has_image), never one in quarantine, and - when any is known - one whose
    picture is large enough to cover the hero (large). None when none is eligible (the hero is then plain ink, as v0.4.3)."""
    eligible = [w for w in candidates or [] if w.get("has_image") and not w.get("quarantine")]
    big = [w for w in eligible if w.get("large")]
    pool = big or eligible
    return (rng or random).choice(pool) if pool else None


def hero_work(tiles_: list[dict] | None, rng=None) -> dict | None:
    """v0.6 (kept): the hero from the explore tiles - since v0.6.8 a random eligible one (hero_pick), not always the first."""
    return hero_pick(tiles_, rng)


def label_hero(work: dict | None, ui: str = "en") -> dict | None:
    """v0.6.15 (Alex, 20 Oct 18:52): a page opened from a label (/ask?ref=...) features the label's work, never a random one. `work` is
    the public record the ref resolves to (main.py); its picture only when its rights allow it (the page holds the thumbnail, never in
    quarantine) - else its title with no picture (pic False). None when the ref names no public work: no featured work at all."""
    shown = tiles([work], ui) if work else []
    if not shown:
        return None
    w = shown[0]
    return dict(w, label=True, pic=bool(w.get("has_image")) and not w.get("quarantine"))


def tiles(hits: list[dict] | None, ui: str = "en") -> list[dict]:
    """The Explore strip: real published works, as the public copy says them - title, author, date, where it is; nothing invented.
    v0.6.8: where it is in the visitor's language from the guide's one glossary (the wing or gallery and the room), the title's
    unofficial translation when the guide holds it, the date in the page's language (date_text)."""
    out = []
    for h in hits or []:
        if (h.get("record_type") or "object") == "info" or not h.get("title"):
            continue
        full = short_title(h.get("title"), 200)
        tr, pending = title_translation(full, ui)
        parts = where_parts(h.get("location"), ui)
        if any(p["kind"] != "building" for p in parts):
            parts = [p for p in parts if p["kind"] != "building"]
        raw_date = " ".join(str(h.get("date") or "").split())
        shown_date = date_text(raw_date, ui)                     # v0.6.8 follow-up: « En 1770 » -> 1770, « 1835 vers » -> c. 1835 (French: as written)
        out.append({"ref": h.get("objectId") or h.get("id"), "title": short_title(h.get("title")), "full_title": full,   # the question carries the title whole (the aside stripped), the tile a short form
                    "author": nice_author(h.get("author")), "date": shown_date, "date_lang": date_lang(raw_date, shown_date, ui), "date_raw": raw_date,
                    "where": parts, "room": " · ".join(p["text"] for p in parts),
                    "domain": str(h.get("domain") or "").strip(), "initial": (str(h.get("domain") or h.get("title") or "M")[:1]).upper(),
                    "image_open": bool(h.get("image_open")), "has_image": bool(h.get("thumb_ready")),   # v0.4.3: the photograph is shown only when the page already holds it (rights clear AND the file present)
                    "large": bool(h.get("large")), "large_w": h.get("large_w") or 0, "large_h": h.get("large_h") or 0,
                    "quarantine": str(h.get("rights_status") or "") == "QUARANTINE_IMAGE_RIGHTS",   # v0.6.8: never on the door
                    "title_tr": tr, "tr_pending": pending, "inventory": str(h.get("inventory") or "").strip()})
    seen = collections.Counter(_fold(w["full_title"]) for w in out)
    for w in out:                                                 # v0.6.8: two works of one title on the door are told apart by number
        if seen[_fold(w["full_title"])] < 2:
            w["inventory"] = ""
    return out


def source_entries(result: dict | None, lang: str, ui: str | None = None) -> list[dict]:
    """v0.6.8 (a colleague: "the source list duplicates the content for "Source", "Where" and "Image""): ONE entry per record - its title
    (a work's; an information entry is named by its own source line), its inventory number when titles repeat, the catalogue's credit
    line verbatim (attribution - French for a French answer, English otherwise, as the guide writes it), the public record, where it is in
    the answer's language (the guide's glossary) and the image line. None for a refusal.
    v0.6.8 follow-up: a work's date beside its title and an information entry's line - its name and the day it was updated - in the
    page's language `ui` (info_line, date_text): never a French entry name on a non-French page."""
    ui = ui if ui in LANGS else (lang if lang in LANGS else "en")
    if not result or result.get("outcome") != "answered":
        return []
    srcs = result.get("sources") or []
    counts = collections.Counter(_fold(short_title(s.get("title"), 200)) for s in srcs if (s.get("kind") or "object") != "info" and s.get("title"))
    out, seen = [], set()
    for s in srcs:
        url = s.get("url") or ""
        key = s.get("objectId") or (url.rstrip("/").rsplit("/", 1)[-1] if url else "") or s.get("line") or ""
        if not key or key in seen:
            continue
        seen.add(key)
        kind = s.get("kind") or "object"
        title = short_title(s.get("title"), 200) if kind != "info" else ""
        repeats = bool(title) and (bool(s.get("shared")) or counts[_fold(title)] > 1)
        line = s.get("line") or ""
        line_lang = s.get("line_lang") or ("fr" if re.match(r"(Source :|Informations pratiques)", line) else "en")
        raw_date = " ".join(str(s.get("date") or "").split())
        if kind == "info":                                       # the guide's line names the entry in French: the page names it in the visitor's language
            iso = (re.match(r"\d{4}-\d{2}-\d{2}", raw_date) or re.search(r"\d{4}-\d{2}-\d{2}", line) or [""])[0]
            line, line_lang, shown_date = info_line(s.get("title"), iso, ui), ui, ""
        else:
            shown_date = date_text(raw_date, ui)
        out.append({"key": key, "kind": kind, "title": title, "inventory": str(s.get("inventory") or "").strip() if repeats else "",
                    "date": shown_date, "date_lang": date_lang(raw_date, shown_date, ui),
                    "line": line, "line_lang": line_lang, "url": url, "where": [] if kind == "info" else where_parts(s.get("location"), lang),
                    "image_line": s.get("image_line") or ""})
    return out


def followups(result: dict | None, ui: str) -> list[dict]:
    """Keep exploring: one-tap questions drawn from the record the guide just cited - where it is, the artist's other works, how it was
    made; for practical information, the other practical questions. Never from the model."""
    if not result or result.get("outcome") != "answered" or not result.get("sources"):
        return []
    s0 = result["sources"][0]
    out = []
    if (s0.get("kind") or "object") == "info":
        for k in PLAN_CHIPS[:4]:
            out.append({"q": t(ui, k), "ref": None})
        return out
    title = short_title(s0.get("title"), 70)
    if s0.get("location") and title:
        out.append({"q": t(ui, "f_where", title=title), "ref": s0.get("objectId")})
    author = nice_author(s0.get("author") or s0.get("author_raw"))
    if author:
        out.append({"q": t(ui, "f_author", author=author), "ref": None})
    if title:
        out.append({"q": t(ui, "f_when", title=title), "ref": s0.get("objectId")})
    # v0.5.1: when the answer cited a second work, one chip leads there too - a visitor follows the thread the guide opened
    for s1 in result["sources"][1:3]:
        t1 = short_title(s1.get("title"), 70)
        if (s1.get("kind") or "object") == "object" and t1 and s1.get("objectId") and s1.get("objectId") != s0.get("objectId") and t1 != title:
            out.append({"q": t(ui, "f_tell", title=t1), "ref": s1.get("objectId")})
            break
    return out[:4]


THEME = os.environ.get("VISITOR_THEME", "night").strip().lower() or "night"   # v0.6: "night" (the chosen look) | "paper" (v0.5's cream page) - one setting, no redeploy


def cache_bypass(header_value: str | None) -> bool:
    """v0.6.6: X-Echo-Cache: bypass (or off / no) - this question skips the answer cache, neither read nor written. The evaluation
    runner sends it, so a run measures the guide itself and leaves the cache as visitors made it."""
    return (header_value or "").strip().lower() in ("bypass", "off", "no")


def t(ui: str, key: str, **kw) -> str:
    v = S.get(key, {}).get(ui) or S.get(key, {}).get("en") or key
    return v.format(**kw) if kw else v


def browser_lang(accept_language: str | None) -> str:
    """The browser's first language we speak, else English - the DEFAULT when the question's own language cannot be told."""
    for part in (accept_language or "").split(","):
        code = part.split(";")[0].strip().split("-")[0].lower()
        if code in LANGS:
            return code
    return "en"


def pick_lang(query_lang: str | None, cookie_lang: str | None, accept_language: str | None) -> str | None:
    """An EXPLICIT answer language only - the picker (query) or a remembered choice (cookie); None = answer in the language the
    visitor writes in (6 Oct 2026: the picker became the exception, not the first question)."""
    for cand in (query_lang, cookie_lang):
        if cand and cand.split("-")[0].lower() in LANGS:
            return cand.split("-")[0].lower()
    return None


def pick_ui(query_ui: str | None, cookie_ui: str | None, chosen: str | None = None) -> str:
    """The page's own language. v0.6.8 (a colleague: "Switching to other languages, like Arabic ... the switch is not complete"): any of the
    twelve - an explicit ?ui=, else the language just chosen in the menu (?lang=, not "auto"), else the one the page remembers; English
    by default (the judges' language rule)."""
    for cand in (query_ui, chosen, cookie_ui):
        c = (cand or "").split("-")[0].lower()
        if c in LANGS:
            return c
    return "en"


def _hours_parts(h: dict | None) -> tuple[str | None, str | None, list[str]]:
    """The practical-information record's French and English sentences about the hours (the public document joins its fields with " · ")."""
    if not h: return None, None, []
    txt = str(h.get("content") or "")
    # the public document joins its fields with " · " (title · … · French text · English text · museum · room): split on that
    # too, else the last French sentence rides along with the English one (seen live 6 Oct 2026: "Dernière entrée … · The museum is open …")
    parts = [p.strip() for p in re.split(r"\s·\s|\n\n|(?<=\.)\s+(?=[A-Z])", txt) if p.strip()]
    en = next((p for p in parts if re.search(r"\b(open|closed|hours)\b", p, re.I) and not re.search(r"\b(le|la|les|est|sauf)\b", p)), None)
    fr = next((p for p in parts if re.search(r"\b(ouvert|fermé)\b", p, re.I) and re.search(r"\d", p)), None) \
        or next((p for p in parts if re.search(r"\b(ouvert|fermé|horaires)\b", p, re.I) and len(p) > 30), None)
    return fr, en, parts


def hours_line(h: dict | None, ui: str) -> str | None:
    """One sentence for the hero and the footer from the practical-information record (its own text, in the page's language)."""
    return hours_info(h, ui)["text"]


def hours_info(h: dict | None, ui: str) -> dict:
    """v0.6.8: the hours sentence in the page's language - the record's own French or English; for the ten other languages the guide's
    translation of the English sentence once it holds one (marked "translated by AI"), the English sentence until then."""
    fr, en, parts = _hours_parts(h)
    if not h:
        return {"text": None, "lang": ui, "ai": False, "pending": False, "source": None}
    first = parts[0][:200] if parts else None
    if ui == "fr":
        return {"text": fr or first, "lang": "fr", "ai": False, "pending": False, "source": None}
    base = en or first
    if ui == "en" or not en:
        return {"text": base, "lang": "en" if en else "fr", "ai": False, "pending": False, "source": None}
    tr = _echo.cached_translation("line", en, ui) if (_echo is not None and hasattr(_echo, "cached_translation")) else None
    if tr:
        return {"text": tr, "lang": ui, "ai": True, "pending": False, "source": en}
    return {"text": en, "lang": "en", "ai": False, "pending": _echo is not None and hasattr(_echo, "translate_line"), "source": en}


def picture_ctx(result: dict | None, ui: str) -> dict | None:
    """v0.6.8: the work's picture beside its answer, its caption the catalogue's title with the unofficial translation under it."""
    p = (result or {}).get("picture")
    if not p:
        return None
    full = short_title(p.get("title"), 200)
    tr, pending = title_translation(full, ui)
    raw_date = " ".join(str(p.get("date") or "").split())
    shown_date = date_text(raw_date, ui)                         # v0.6.8 follow-up: the caption's date in the page's language
    return {**p, "full_title": full, "title_tr": tr, "tr_pending": pending, "date": shown_date, "date_lang": date_lang(raw_date, shown_date, ui)}


# v0.7.6 (27 Oct 2026, unit 81): the AI Act's machine-readable mark (Article 50(2)). Every answer card the guide produced - answered
# or refused, typed or by voice, from the cache or fresh, in every language - carries the IPTC digital source type "trained
# algorithmic media" as schema.org microdata (an Answer whose digitalSourceType is TrainedAlgorithmicMediaDigitalSource), and its
# response the AI-Disclosure header (mode=machine-generated: made by AI, no person reviews an answer before it is shown). The page's
# own fallbacks (the guide unreachable, the stub) are marked "ai": False and carry neither: no AI wrote them. Nothing a visitor sees
# changes. The spoken clips carry the same IPTC term in their own metadata (voice.py v1.6).
AI_MARK = {"iptc": "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia",
           "schema": "https://schema.org/TrainedAlgorithmicMediaDigitalSource", "itemtype": "https://schema.org/Answer",
           "header": "AI-Disclosure", "header_value": "mode=machine-generated"}


def build_context(ui: str, lang: str | None, result: dict | None = None, question: str = "", ref: str | None = None, ref_title: str | None = None,
                  hours: dict | None = None, notice: str | None = None, feedback_done: bool = False, version: str = VERSION, browser: str = "en",
                  explore: list[dict] | None = None, hero_pool: list[dict] | None = None, thanks_page: bool = False, rng=None,
                  ref_work: dict | None = None) -> dict:
    """Everything the template needs; the same dict whether the page is empty, answered or refused. `lang` is the explicit
    choice or None (answer in the language written); the answer card uses the language the guide actually answered in.
    v0.6.8: `hero_pool` - the works that may light the door (main.py: public, cleared, measured); without it, the tiles.
    `thanks_page` - "Was this useful?" answered without script: the same work, the thanks in place of the answer, no front door.
    v0.6.15: `ref_work` - the public record a label's `ref` resolves to; with a ref the featured work is that one (label_hero) or none."""
    answered_in = (result or {}).get("lang") or lang or browser
    explore_tiles = tiles(explore, ui)
    hi = hours_info(hours, ui)
    front = not result and not thanks_page
    if ref:
        hero = label_hero(ref_work, ui)
    else:
        hero = hero_pick(tiles(hero_pool, ui), rng) if hero_pool else hero_work(explore_tiles, rng)
    pic = picture_ctx(result, ui)
    return {"ui": ui, "lang": lang, "fixed": bool(lang), "lang_name": LANG_NAMES.get(lang or "", ""), "answered_in": answered_in, "rtl": answered_in in RTL,
            "ui_rtl": ui in RTL, "langs": [(c, LANG_NAMES[c]) for c in LANGS], "t": lambda k, **kw: t(ui, k, **kw),
            "result": result, "question": question, "ref": ref, "ref_title": ref_title, "hours": hi["text"], "hours_lang": hi["lang"], "hours_ai": hi["ai"],
            "hours_pending": hi["pending"], "hours_source": hi["source"], "notice": notice,
            "feedback_done": feedback_done, "thanks_page": thanks_page, "front": front, "version": version, "max_chars": MAX_CHARS,
            "today": datetime.date.today().isoformat(), "other_ui": "fr" if ui == "en" else "en", "browser": browser,
            "explore": explore_tiles, "plan_chips": [t(ui, k) for k in PLAN_CHIPS], "followups": followups(result, ui),
            "hero": hero, "theme": THEME,
            # v0.6.7: the answer without its marks; v0.6.8: as paragraphs and lists (a safe subset), one source entry per record
            "answer_html": answer_html((result or {}).get("answer")), "sources": source_entries(result, answered_in, ui),
            "picture": pic, "work_ref": ref or (pic or {}).get("ref") or "", "arrow": "←" if ui in RTL else "→",
            "lang_href": lambda code: lang_href(code, ref, bool(result) or thanks_page),
            "ai_mark": AI_MARK if result is not None and result.get("ai", True) is not False else None}   # v0.7.6: the guide's answers only
