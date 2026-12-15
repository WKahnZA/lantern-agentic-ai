"""create_visitor_events.py - OPTIONAL, not used in the demonstration. Creates a VISITOR events container (visitor-events) in the
museum database, partition /answerId, 30-day TTL (GDPR: no account, a hashed question, kept a month for the measures then gone).
In the demonstration the guide's three events go to the app's log (Log Analytics) and the visitor identity keeps NO role on
Cosmos DB (ADR-003 - the boundary the CISO answer rests on). If the museum later wants the visitor events in a store of their
own, this container plus a data role scoped to IT ALONE is the shape; the register is never shared. Dev box (private network):
    python data\\create_visitor_events.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from azure.cosmos import PartitionKey
from load_events import get_container


def main() -> int:
    db = get_container(create=False).database_link  # noqa: F841 - the same database the register lives in
    from azure.cosmos import CosmosClient
    from azure.identity import DefaultAzureCredential
    ep = os.environ.get("COSMOS_ENDPOINT") or "https://cosmos-museum-demo-frc.documents.azure.com:443/"
    client = CosmosClient(ep, credential=DefaultAzureCredential(process_timeout=60))
    database = client.get_database_client(os.environ.get("COSMOS_DATABASE", "museum"))
    c = database.create_container_if_not_exists(id=os.environ.get("VISITOR_EVENTS_CONTAINER", "visitor-events"), partition_key=PartitionKey(path="/answerId"), default_ttl=30 * 24 * 3600)
    print(f"container {c.id} ready (partition /answerId, TTL 30 days). Next: id-visitor needs a Cosmos data role scoped to THIS container (role script v7).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
