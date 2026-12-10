"""Embeds saved resolution drafts into a collection separate from policies.

Drafts are AI output, not approved policy, so they must never be stored in the
policy collection that the Investigator's retrieval searches.
"""
from __future__ import annotations
import os
from pathlib import Path

from app.mcp_servers import storage

DRAFT_COLLECTION = "resolution_drafts"
EMBEDDING_MODEL = "nomic-embed-text"
CHROMA_DIR = Path(os.getenv(
    "DRAFT_CHROMA_DIR",
    str(Path(__file__).resolve().parents[1] / "rag" / "data" / "chroma_db"),
))


def _default_embedder(text: str) -> list[float]:
    import httpx

    base = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    model = os.getenv("OLLAMA_EMBED_MODEL", EMBEDDING_MODEL)
    response = httpx.post(
        f"{base}/api/embed",
        json={"model": model, "input": text},
        timeout=60,
    )
    response.raise_for_status()
    return response.json()["embeddings"][0]


def _default_collection():
    import chromadb

    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return client.get_or_create_collection(name=DRAFT_COLLECTION)


def embed_draft(draft_id: str, embedder=None, collection=None) -> dict:
    draft = storage.get_draft(draft_id)
    embedder = embedder or _default_embedder
    collection = collection if collection is not None else _default_collection()
    collection.upsert(
        ids=[draft_id],
        embeddings=[embedder(draft["recommendation"])],
        documents=[draft["recommendation"]],
        metadatas=[{
            "complaint_id": draft["complaint_id"],
            "status": draft["status"],
            "source_type": "ai_draft",
        }],
    )
    storage.record_event(
        draft["complaint_id"], draft_id, "DRAFT_EMBEDDED",
        "write_agent", "agent",
    )
    return {"draft_id": draft_id, "embedded": True,
            "collection": DRAFT_COLLECTION}
