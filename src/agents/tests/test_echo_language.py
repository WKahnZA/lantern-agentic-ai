"""Offline checks for the guide's answer language when a visitor types a French title as the label writes it (unit 85, 23 Nov 2026).
No Azure, no model: detect_language is pure. Run: python src/agents/tests/test_echo_language.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
os.environ.pop("CONTENT_SAFETY_ENDPOINT", None); os.environ.pop("COSMOS_ENDPOINT", None)
for _k in [k for k in os.environ if k.startswith("ECHO_")] + ["APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY"]:
    os.environ.pop(_k, None)
import echo_v0 as E  # noqa: E402

ok = fail = 0
def check(name, cond):
    global ok, fail
    ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)

def wrong(cases):
    """The cases whose language is not the one expected: (question, browser language, expected, got)."""
    return [(q, b, want, E.detect_language(q, None, b)) for q, b, want in cases if E.detect_language(q, None, b) != want]

def named(name, cases):
    bad = wrong(cases)
    check(name + (f" [wrong: {bad}]" if bad else ""), not bad)

# 1 - the demo recording of 23 Nov: the question typed, answered in French; the browser in English
named("85 (1) the recording's question - a Spanish question with the French title as the label writes it - is answered in Spanish", [
    ("cuéntame sobre Le Lavement des pieds", "en", "es")])
named("85 (2) the same with other Spanish openings, with or without the ¿", [
    ("¿Me puede hablar de Le Lavement des pieds?", "en", "es"), ("Me puede hablar de Le Lavement des pieds?", "en", "es"),
    ("qué es Le Lavement des pieds", "en", "es"), ("información sobre Soleil couchant sur la Seine à Lavacourt, effet d'hiver", "en", "es")])
named("85 (3) Spanish questions that were already right stay Spanish", [
    ("¿Dónde está Femme vêtue, marchant?", "en", "es"), ("¿Me puede hablar de La Liseuse?", "en", "es"), ("háblame de La Joconde", "en", "es")])
named("85 (4) the demonstration's question is Spanish with or without its ¿ (without it, it was read as Portuguese)", [
    ("¿Me puede hablar de esta obra?", "en", "es"), ("Me puede hablar de esta obra?", "en", "es"), ("me puede hablar de esta obra", "en", "es")])
named("85 (5) Italian, Portuguese, German, Dutch and English with a French title keep the visitor's language", [
    ("parlami di Le Lavement des pieds", "en", "it"), ("Mi può parlare di La Liseuse?", "en", "it"),
    ("fale-me sobre Le Lavement des pieds", "en", "pt"), ("Pode me falar sobre La Liseuse?", "en", "pt"),
    ("erzähl mir von Le Lavement des pieds", "en", "de"), ("Was können Sie mir über Le Lavement des pieds erzählen?", "en", "de"),
    ("Wat kunt u me vertellen over Le Lavement des pieds?", "en", "nl"),
    ("Tell me about Le Lavement des pieds", "en", "en"), ("Where can I see Le Lavement des pieds?", "es", "en")])
named("85 (6) Portuguese and Spanish stay apart on their shared words (esta, obra, sobre, algo)", [
    ("Pode me dizer onde fica esta obra?", "en", "pt"), ("Pode me contar algo sobre esta obra?", "en", "pt"),
    ("¿Me puede contar algo sobre esta obra?", "en", "es")])
named("85 (7) French stays French, with or without a title, under an English or a Spanish browser", [
    ("Où est La Joconde ?", "en", "fr"), ("Où se trouve Le Radeau de la Méduse ?", "en", "fr"),
    ("Où se trouve Le Radeau de la Méduse ?", "es", "fr"), ("Je voudrais voir Le Lavement des pieds", "en", "fr"),
    ("Parlez-moi de La Liseuse", "en", "fr"), ("Le Lavement des pieds, c'est quoi ?", "en", "fr")])
named("85 (8) capitals that are not titles change nothing: English names of languages, a painter's name, German nouns and Sie", [
    ("Is there a guided tour in English?", "es", "en"), ("Do you have an English audio guide?", "fr", "en"), ("a Monet painting?", "en", "en"),
    ("Können Sie mir sagen, wo der Ausgang ist?", "en", "de"), ("Haben Sie einen Aufzug?", "en", "de"),
    ("Gibt es eine Führung auf Englisch?", "en", "de"), ("Ist das Museum am Montag geöffnet?", "en", "de")])
named("85 (9) nothing but a title is still the browser's language (v0.1.21)", [
    ("UN BUVEUR", "nl", "nl"), ("Hugo Grotius?", "de", "de"), ("UN BUVEUR", "en", "en")])
check("85 (10) the page's language menu still wins: English chosen, the recording's question is answered in English",
      E.detect_language("cuéntame sobre Le Lavement des pieds", "en", "es") == "en" and E.detect_language("¿Me puede hablar de esta obra?", "fr") == "fr")
_t = E._without_title_runs("cuéntame sobre Le Lavement des pieds")
_u = E._without_title_runs("¿Me puede hablar de Le Lavement des pieds? Gracias")
_v = E._without_title_runs("Hi, I'd like to see Le Lavement des pieds, please")
check("85 (11) the title run: from a capitalised word that opens neither the question nor a sentence, to the next punctuation mark; "
      f"punctuation kept ({_t!r}, {_u!r}, {_v!r})",
      _t == "cuéntame sobre" and _u == "¿ Me puede hablar de ? Gracias" and _v == "Hi , I'd like to see , please")
check("85 (12) the lists hold the new small words, and the Spanish list does not take « me » (an English or Dutch « me » on a Spanish "
      "phone would tie to Spanish)",
      {"esta", "hablar", "contar", "algo"} <= E._WORDS["es"] and "me" not in E._WORDS["es"] and {"fale", "falar", "sobre", "algo"} <= E._WORDS["pt"]
      and {"parlami", "dimmi"} <= E._WORDS["it"] and {"erzähl", "von"} <= E._WORDS["de"] and {"parlez", "racontez"} <= E._WORDS["fr"])

print(f"\n{ok} ok, {fail} failed"); sys.exit(1 if fail else 0)
