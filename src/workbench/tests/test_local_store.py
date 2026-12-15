"""test_local_store.py - the local event store and blob folders used to try Lantern on a laptop (EVENT_STORE=local).
Offline, standard library only. Run: python src/workbench/tests/test_local_store.py"""
import os, sys, tempfile, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app"))
TMP = tempfile.mkdtemp()
os.environ["LOCAL_DATA_DIR"] = TMP
import local_store as LS

results = []
def check(name, ok):
    results.append(ok)
    print(("ok  " if ok else "FAIL") + "  " + name)

c = LS.container("events")
ev = lambda o, s, t, **p: {"id": f"{o}:{s:04d}", "objectId": o, "seq": s, "type": t, "ts": f"2026-01-01T00:00:{s:02d}Z", "payload": p}
for e in (ev("A", 1, "ObjectRegistered", inventory="INV-1", batch="b1", source="bulk-intake"), ev("A", 2, "MetadataProposed"),
          ev("B", 1, "ObjectRegistered", inventory="INV-2"), ev("B", 2, "InvoiceIssued", invoice_seq=7), ev("A", 3, "AssistantsRequested", reason="check")):
    c.create_item(e)

q = lambda sql, **p: list(c.query_items(sql, parameters=[{"name": k, "value": v} for k, v in p.items()], enable_cross_partition_query=True))
check("SELECT * returns every event", len(q("SELECT * FROM c")) == 5)
check("WHERE c.objectId = @o", [r["seq"] for r in q("SELECT * FROM c WHERE c.objectId = @o", **{"@o": "A"})] == [1, 2, 3])
check("VALUE MAX(c.seq) for one object", q("SELECT VALUE MAX(c.seq) FROM c WHERE c.objectId = @o", **{"@o": "A"}) == [3])
check("VALUE MAX(c.seq) for an unknown object is [None]", q("SELECT VALUE MAX(c.seq) FROM c WHERE c.objectId = @o", **{"@o": "Z"}) == [None])
check("projection names a nested path by its last part",
      q("SELECT c.objectId, c.payload.inventory, c.payload.batch FROM c WHERE c.type = 'ObjectRegistered'") ==
      [{"objectId": "A", "inventory": "INV-1", "batch": "b1"}, {"objectId": "B", "inventory": "INV-2"}])
check("AS gives the alias", q("SELECT c.payload.invoice_seq AS s FROM c WHERE c.type = 'InvoiceIssued'") == [{"s": 7}])
check("IN (...) and AND", len(q("SELECT c.objectId, c.seq FROM c WHERE c.type IN ('MetadataProposed', 'AssistantsRequested')")) == 2
      and q("SELECT c.objectId, c.ts, c.payload.batch FROM c WHERE c.type = 'ObjectRegistered' AND c.payload.source = 'bulk-intake'")
      == [{"objectId": "A", "ts": "2026-01-01T00:00:01Z", "batch": "b1"}])
check("partition_key keeps one object's events", len(list(c.query_items("SELECT c.seq FROM c WHERE c.objectId = @o",
      parameters=[{"name": "@o", "value": "B"}], partition_key="B"))) == 2)
try:
    c.create_item(ev("A", 1, "ObjectRegistered"))
    check("a second create with the same id is a conflict", False)
except Exception as ex:
    check("a second create with the same id is a conflict (the Workbench retries on 'Conflict')", "Conflict" in type(ex).__name__ + str(ex))
check("read_item finds an event by id", c.read_item(item="B:0002", partition_key="B")["payload"]["invoice_seq"] == 7)
try:
    c.read_item(item="nope", partition_key="A"); check("read_item of an unknown id raises", False)
except Exception:
    check("read_item of an unknown id raises", True)
fresh = LS.LocalContainer(os.path.join(TMP, "events.jsonl"))
check("the events survive a restart (JSON Lines file)", len(list(fresh.query_items("SELECT * FROM c"))) == 5)
try:
    q("SELECT TOP 5 * FROM c"); check("an unsupported query is refused, not guessed", False)
except ValueError:
    check("an unsupported query is refused, not guessed", True)

b = LS.blobs("images")
b.upload_blob("A/thumb.jpg", b"\xff\xd8jpeg")
check("a blob round-trips", b.get_blob_client("A/thumb.jpg").download_blob().readall() == b"\xff\xd8jpeg")
check("exists() and list_blobs()", b.get_blob_client("A/thumb.jpg").exists() and not b.get_blob_client("B/thumb.jpg").exists()
      and [x.name for x in b.list_blobs()] == ["A/thumb.jpg"])
try:
    b.upload_blob("A/thumb.jpg", b"x"); check("overwrite=False refuses an existing blob", False)
except Exception as ex:
    check("overwrite=False refuses an existing blob", "Conflict" in type(ex).__name__)
class CS:
    content_type = "application/pdf"; content_md5 = bytearray(b"\x01\x02")
b.upload_blob("doc.pdf", b"%PDF", content_settings=CS())
p = b.get_blob_client("doc.pdf").get_blob_properties()
check("properties keep the size, type and MD5", p.size == 4 and p.content_settings.content_type == "application/pdf"
      and bytes(p.content_settings.content_md5) == b"\x01\x02")
try:
    b.get_blob_client("missing").download_blob(); check("a missing blob raises", False)
except Exception:
    check("a missing blob raises", True)

failed = results.count(False)
print(f"{len(results) - failed} ok, {failed} failed")
sys.exit(1 if failed else 0)
