"""probe_framework.py - v2 (5 Oct 2026). Prints how THIS agent_framework build builds a text + picture message. Run 1 showed the
unified types `Message` and `Content` in agent_framework._types (no ChatMessage / TextContent / DataContent). This run prints
their constructors, the `Content.from_*` factories and the content types, so Folio v0.4.2 can build the picture message exactly.
Dev box:   python src\\agents\\probe_framework.py      - read-only, paste the output.
"""
import inspect

import agent_framework as af
from agent_framework import _types as T

print("agent_framework version:", getattr(af, "__version__", "?"))
for name in ("Message", "Content", "Role", "ContentType"):
    obj = getattr(T, name, None)
    if obj is None:
        print(f"- {name}: not in _types"); continue
    try:
        sig = str(inspect.signature(obj))
    except Exception:
        sig = "(no signature)"
    print(f"- {name}: {sig[:400]}")
    doc = (inspect.getdoc(obj) or "").replace("\n", " ")
    print(f"    doc: {doc[:500]}")
Content = getattr(T, "Content", None)
if Content:
    facts = [n for n in dir(Content) if n.startswith("from_") or n in ("text", "data", "uri", "media_type", "type")]
    print("Content factories/fields:", facts)
    for n in facts:
        a = getattr(Content, n, None)
        if callable(a):
            try: print(f"    Content.{n}{str(inspect.signature(a))[:200]}")
            except Exception: pass
    print("Content.type values:", getattr(T, "ContentType", None) and (getattr(T.ContentType, "__args__", None) or [m for m in dir(T.ContentType) if m.isupper()]))
Message = getattr(T, "Message", None)
if Message:
    print("Message fields/methods:", [n for n in dir(Message) if not n.startswith("_")][:40])
# try to build the picture message the way the names suggest, and report what works (no model call)
import base64
b64 = base64.b64encode(b"\xff\xd8\xff").decode("ascii"); uri = "data:image/jpeg;base64," + b64
attempts = []
for label, fn in (
    ("Content.from_text(text=)", lambda: Content.from_text(text="hello")),
    ("Content.from_text('hello')", lambda: Content.from_text("hello")),
    ("Content.from_uri(uri=, media_type=)", lambda: Content.from_uri(uri=uri, media_type="image/jpeg")),
    ("Content.from_data(data=, media_type=)", lambda: Content.from_data(data=b"\xff\xd8\xff", media_type="image/jpeg")),
    ("Content(type='text', text=)", lambda: Content(type="text", text="hello")),
    ("Content(type='uri', uri=, media_type=)", lambda: Content(type="uri", uri=uri, media_type="image/jpeg")),
    ("Content(type='data', uri=, media_type=)", lambda: Content(type="data", uri=uri, media_type="image/jpeg")),
):
    try:
        v = fn(); attempts.append((label, "OK", type(v).__name__, getattr(v, "type", "?")))
    except Exception as ex:
        attempts.append((label, "FAIL", type(ex).__name__, str(ex)[:120]))
for a in attempts: print("  ", a)
try:
    t = Content.from_text(text="hello") if hasattr(Content, "from_text") else Content(type="text", text="hello")
    for label, fn in (("Message(role='user', contents=[t])", lambda: Message(role="user", contents=[t])),
                      ("Message('user', [t])", lambda: Message("user", [t])),
                      ("Message(role='user', text='hello')", lambda: Message(role="user", text="hello"))):
        try:
            m = fn(); print("  ", label, "OK", "contents:", len(getattr(m, "contents", [])), "text:", repr(getattr(m, "text", None))[:40])
        except Exception as ex:
            print("  ", label, "FAIL", type(ex).__name__, str(ex)[:120])
except Exception as ex:
    print("Message build skipped:", ex)
