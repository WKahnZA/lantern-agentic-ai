"""Offline tests for unit 18 (16 Oct 2026): the inscriptions on a live "Ask the assistants" - the Foundry agent takes the photograph.
Before: the hosted run took text only, so the live route (the agents' host, FOLIO_AGENT_NAME set) dropped the photograph and the
inscription stayed a gap. Now, with FOLIO_AGENT_PHOTOGRAPH on, the first Responses call carries the photograph as an input_image part
(a base64 data URL, detail high) beside the notice's data and the request; a refusal goes on text only, on the same conversation, and
nothing is then taken from the photograph. Off by default: exactly as before.
The project client is a fake (no network, no Azure, no agent framework). Run: python src/agents/tests/test_folio_agent_photo.py
"""
import asyncio, base64, contextlib, io, json, os, socket, sys, types

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS); sys.path.insert(0, os.path.join(REPO, "data"))

failures, passed = [], []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    (passed if cond else failures).append(name)

_SOCK = []
_real_connect = socket.socket.connect
def _no_connect(self, addr, *a, **k):
    _SOCK.append(addr); raise OSError("network blocked in this test")
socket.socket.connect = _no_connect
_real_socketpair = socket.socketpair
def _socketpair(*a, **k):  # on Windows, asyncio's event loop makes a loopback socket pair (127.0.0.1) - not the network; let it through
    socket.socket.connect = _real_connect
    try:
        return _real_socketpair(*a, **k)
    finally:
        socket.socket.connect = _no_connect
socket.socketpair = _socketpair


class _Obj:
    def __init__(self, **kw): self.__dict__.update(kw)

class FakeOpenAI:
    """The project's OpenAI-compatible client: conversations and responses; may refuse a call that carries a picture."""
    def __init__(self, replies, refuse_picture=False):
        self.replies, self.created, self.convs, self.refuse_picture = list(replies), [], [], refuse_picture
        outer = self
        class Conv:
            def create(self): c = _Obj(id=f"conv_{len(outer.convs) + 1}"); outer.convs.append(c.id); return c
        class Resp:
            def create(self, **kw):
                outer.created.append(kw)
                if outer.refuse_picture and isinstance(kw.get("input"), list) and any(
                        isinstance(m, dict) and any(p.get("type") == "input_image" for p in m.get("content") or []) for m in kw["input"]):
                    raise ValueError("Invalid content type. image_url is only supported by certain models.")
                return outer.replies.pop(0)
        self.conversations, self.responses = Conv(), Resp()

CLIENT = {"now": None}
for name in ("azure", "azure.identity", "azure.search", "azure.search.documents", "azure.ai"):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.modules["azure.identity"].DefaultAzureCredential = lambda **kw: object()
_proj = types.ModuleType("azure.ai.projects")
class _AIProjectClient:
    def __init__(self, endpoint=None, credential=None): self.endpoint = endpoint
    def get_openai_client(self): return CLIENT["now"]
_proj.AIProjectClient = _AIProjectClient
sys.modules["azure.ai.projects"] = _proj
ts = types.ModuleType("trace_sources"); ts.SOURCES = {}; sys.modules["trace_sources"] = ts
os.environ["AUTHORITIES_FILE"] = os.path.join(HERE, "no-such-authorities-file.json")
for k in ("FOLIO_WITHHOLD", "FOLIO_REASONING_EFFORT", "FOLIO_MODEL_TOOLS", "FOLIO_AGENT_ID", "FOLIO_AGENT_PHOTOGRAPH", "APIM_GATEWAY_URL"):
    os.environ.pop(k, None)
os.environ["FOLIO_AGENT_NAME"] = "Folio"                      # the live route: the agent registered in Foundry, by name
sys.modules.pop("folio_tools", None); sys.modules.pop("folio_core", None); sys.modules.pop("folio_agent", None)
import folio_core as fv
import folio_agent as fa
fv.tools._load_authorities = lambda path=None: []
fv.tools.find_similar_objects = lambda q, top=5: {"query": q, "results": []}
fv.tools.search_national_catalogue = lambda *a, **k: {"title": a[0] if a else "", "consulted": [], "match": None}

PICTURE = b"\xff\xd8\xff\xe0" + b"jpeg-bytes-of-the-painting" * 40
NOTICE = fv.notice_from({"inventory": "MNAR 2026.18.1", "title": "Portrait de Mademoiselle Athénaïs d'Albenas", "author": "BOILLY Louis Léopold",
                         "date": "1807", "technique": "peinture à l'huile, toile", "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True}, "MNAR-2026.18.1")
def S(value, src, conf=0.9, **kw):
    return {"value": value, "confidence": conf, "rationale": "Source.", "rationale_en": "Source.", "source_fields": src, **kw}
INSCRIPTION = {"value": "signé et daté en bas à gauche : L.Boilly 1807", "value_en": "signed and dated lower left: L.Boilly 1807", "confidence": 0.85,
               "rationale": "Lu sur la photographie.", "rationale_en": "Read on the photograph.", "source_fields": ["photograph"],
               "readings": [{"kind": ["signature", "date"], "text": "L.Boilly 1807", "place_fr": "en bas à gauche", "place_en": "lower left", "certain": True}]}
ANSWER = json.dumps({"proposal": {"title_display": S("Portrait de Mademoiselle Athénaïs d'Albenas", ["title"]), "inscription": INSCRIPTION},
                     "data_quality_flags": [], "image_seen": {"fr": "Une fillette en robe blanche.", "en": "A girl in a white dress."}}, ensure_ascii=False)

def replies():
    return [_Obj(output=[_Obj(type="message")], output_text=ANSWER)]

def run_live(client, image=PICTURE):
    CLIENT["now"] = client
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        data, raw, prompt = asyncio.run(fv.propose(dict(NOTICE), None, image))
    return data, buf.getvalue()

def picture_parts(call):
    inp = call.get("input")
    if not isinstance(inp, list):
        return []
    return [p for m in inp if isinstance(m, dict) for p in (m.get("content") or []) if p.get("type") == "input_image"]

# ---------------------------------------------------------------- 1 off by default: exactly as before (text only, the inscription a gap)
check('(note)', fa.photograph_on() is False and fa.AGENT_VERSION.startswith("folio-agent-v0.6")
      and '# v0.5 line kept: AGENT_VERSION = "folio-agent-v0.5-2026-10-16"' in open(fa.__file__, encoding="utf-8").read())
c1 = FakeOpenAI(replies())
d1, log1 = run_live(c1)
check("off: the hosted run takes text only, as before - the picture message is refused and the run goes on with the text",
      fa.hosted() is True and all(not picture_parts(c) for c in c1.created) and isinstance(c1.created[0]["input"], str)
      and "did not accept the picture message" in log1 and d1["runtime"] == "foundry-agent:Folio")
check("off: nothing is taken from the photograph - the inscription stays a gap and no 'what the photograph shows'",
      d1["proposal"]["inscription"].get("gap") is True and d1["image_seen"] is None)

# ---------------------------------------------------------------- 2 on: the photograph travels with the first message
os.environ["FOLIO_AGENT_PHOTOGRAPH"] = "1"
c2 = FakeOpenAI(replies())
d2, log2 = run_live(c2)
pp = picture_parts(c2.created[0])
first_text = [p for m in c2.created[0]["input"] for p in m["content"] if p["type"] == "input_text"][0]["text"] if pp else ""
check("on: one Responses call on one conversation, by the agent's name; the first message carries the notice's data, the request and the photograph",
      len(c2.created) == 1 and c2.created[0]["conversation"] == "conv_1" and c2.created[0]["extra_body"] == {"agent_reference": {"name": "Folio", "type": "agent_reference"}}
      and len(pp) == 1 and "DONNÉES DE CETTE NOTICE" in first_text and "MNAR-2026.18.1" in first_text and "photographie de l'objet est jointe" in first_text)
check("on: the photograph is the object's own bytes, as a base64 data URL, detail high (small writing)",
      pp and pp[0]["image_url"] == "data:image/jpeg;base64," + base64.b64encode(PICTURE).decode("ascii") and pp[0]["detail"] == "high")
pi = d2["proposal"]["inscription"]
check("on: the inscription read on the photograph is kept - as the national catalogue writes it, from the photograph, to be confirmed by a person",
      not pi.get("gap") and pi["value"] == "signé et daté en bas à gauche : L.Boilly 1807" and pi["source_fields"] == ["photograph"] and pi.get("read_from") == "photograph"
      and pi.get("to_confirm") is True and d2["image_seen"] == {"fr": "Une fillette en robe blanche.", "en": "A girl in a white dress."})
check("on: the log says the photograph went to the Foundry agent; no 'text only' line", "with the request and the photograph" in log2 and "text only" not in log2)

# ---------------------------------------------------------------- 3 a refusal: text only on the same conversation, nothing from the photograph
c3 = FakeOpenAI(replies(), refuse_picture=True)
d3, log3 = run_live(c3)
check("refused: said in one line, then the same first message as text - the notice's data included, on the same conversation",
      "the Foundry agent did not accept the picture message" in log3 and len(c3.created) == 2 and picture_parts(c3.created[0])
      and isinstance(c3.created[1]["input"], str) and "DONNÉES DE CETTE NOTICE" in c3.created[1]["input"] and c3.created[1]["conversation"] == "conv_1" and c3.convs == ["conv_1"])
check("refused: nothing is taken from the photograph - the inscription becomes a gap and 'what the photograph shows' is dropped",
      d3["proposal"]["inscription"].get("gap") is True and d3["image_seen"] is None)

# ---------------------------------------------------------------- 4 the run's later calls: tools and the JSON retry, without repeating data or picture
c4 = FakeOpenAI([_Obj(output=[_Obj(type="function_call", name="normalise_date", arguments=json.dumps({"text": "1807"}), call_id="call_1")], output_text=""),
                 _Obj(output=[_Obj(type="message")], output_text="pas du JSON"), _Obj(output=[], output_text=ANSWER)])
d4, log4 = run_live(c4)
check("a tool the model calls is answered here on the same conversation; the JSON retry follows - neither repeats the data nor the photograph",
      len(c4.created) == 3 and picture_parts(c4.created[0]) and c4.created[1]["input"][0]["type"] == "function_call_output"
      and c4.created[2]["input"] == "Ta réponse n'était pas un JSON valide. Renvoie UNIQUEMENT l'objet JSON demandé, rien d'autre."
      and all(c["conversation"] == "conv_1" for c in c4.created) and not d4["proposal"]["inscription"].get("gap"))
c5 = FakeOpenAI(replies())
d5, _ = run_live(c5, image=None)
check("on, but no photograph for this object: text only, as before", len(c5.created) == 1 and isinstance(c5.created[0]["input"], str) and d5["proposal"]["inscription"].get("gap") is True)
os.environ.pop("FOLIO_AGENT_PHOTOGRAPH", None)

check(f"hermetic: no socket was opened by any check ({len(_SOCK)} attempt(s))", _SOCK == [])
socket.socket.connect = _real_connect
socket.socketpair = _real_socketpair
print(f"\n{len(passed)} ok, {len(failures)} failed")
sys.exit(1 if failures else 0)
