
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

from app.rag.retrieval_service import RetrievalService
from app.observability.events import log_event
from app.observability.tracing import get_tracer


# ============================================================
# ENVIRONMENT CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BASE_DIR / ".env"

load_dotenv(dotenv_path=ENV_PATH)

print(
    "GOOGLE_API_KEY loaded:",
    bool(os.environ.get("GOOGLE_API_KEY"))
)


# ============================================================
# SERVER CONFIGURATION
# ============================================================

tracer = get_tracer()

mcp = FastMCP(
    "policy-server",
    stateless_http=True,
    json_response=True,
)


# ============================================================
# POLICY SEARCH
# ============================================================

def search_approved_policies(
    query: str,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """
    Search approved banking policies using the existing
    RetrievalService.

    Searches both Public and Internal access levels,
    removes duplicate chunks, ranks results, and returns
    normalized policy evidence with flattened metadata.
    """

    # --------------------------------------------------------
    # Validate inputs
    # --------------------------------------------------------

    if not isinstance(query, str) or not query.strip():
        raise ValueError("Policy search query cannot be empty.")

    if not isinstance(top_k, int) or isinstance(top_k, bool):
        raise ValueError("top_k must be an integer.")

    if top_k < 1 or top_k > 20:
        raise ValueError("top_k must be between 1 and 20.")

    query = query.strip()

    log_event(
        "mcp.policy.search_started",
        query=query,
        top_k=top_k,
    )

    # --------------------------------------------------------
    # Initialize retrieval service
    # --------------------------------------------------------

    retrieval = RetrievalService()

    
    combined: list[dict[str, Any]] = []

    # Retrieve a larger candidate pool so relevant documents
    # have a better chance of reaching the final results.
    candidate_k = min(top_k * 3, 20)

    for access_label in ("Public", "Internal"):
        results = retrieval.retrieve(
            query=query,
            top_k=candidate_k,
            access_label=access_label,
            rerank=True,
        )

        if not isinstance(results, list):
            continue

        for item in results:
            if isinstance(item, dict):
                combined.append(item)

    # Remove duplicate chunks.
    unique_chunks: list[dict[str, Any]] = []
    seen_chunks: set[tuple[Any, Any, Any]] = set()

    for item in combined:
        metadata = item.get("metadata", {})

        if not isinstance(metadata, dict):
            metadata = {}

        dedup_key = (
            metadata.get("source_id"),
            metadata.get("chunk_index"),
            item.get("text", ""),
        )

        if dedup_key in seen_chunks:
            continue

        seen_chunks.add(dedup_key)
        unique_chunks.append(item)

    # Sort by reranker score.
    def get_sort_score(item: dict[str, Any]) -> float:
        rerank_score = item.get("rerank_score")

        if rerank_score is not None:
            return float(rerank_score)

        return float(item.get("score") or 0.0)

    unique_chunks.sort(
        key=get_sort_score,
        reverse=True,
    )

    # Prioritize one result per source document.
    # This prevents several chunks from one document
    # from dominating the final evidence list.
    selected_chunks: list[dict[str, Any]] = []
    seen_sources: set[str] = set()

    for item in unique_chunks:
        metadata = item.get("metadata", {})

        if not isinstance(metadata, dict):
            metadata = {}

        source_id = metadata.get("source_id")

        if not source_id or source_id in seen_sources:
            continue

        seen_sources.add(source_id)
        selected_chunks.append(item)

        if len(selected_chunks) >= top_k:
            break

    # --------------------------------------------------------
    # Retrieve policies from both access levels
    # --------------------------------------------------------

    for access_label in ("Public", "Internal"):

        results = retrieval.retrieve(
            query=query,
            top_k=top_k,
            access_label=access_label,
            rerank=True,
        )

        if not isinstance(results, list):
            continue

        for item in results:
            if isinstance(item, dict):
                combined.append(item)

    # --------------------------------------------------------
    # Debug: inspect original retrieval results
    # --------------------------------------------------------

    print("\n========== POLICY RETRIEVAL DEBUG ==========")
    print(f"Query: {query}")
    print(f"Retrieved chunks before deduplication: {len(combined)}")

    for index, item in enumerate(combined, start=1):
        print(f"\nRAW POLICY RESULT {index}:")
        print(repr(item))

    # --------------------------------------------------------
    # Deduplicate results
    # --------------------------------------------------------

    unique_results: list[dict[str, Any]] = []
    seen: set[tuple[Any, Any, Any]] = set()

    for item in combined:

        # Metadata is nested inside the retrieval result.
        metadata = item.get("metadata", {})

        if not isinstance(metadata, dict):
            metadata = {}

        source_id = metadata.get("source_id")
        chunk_index = metadata.get("chunk_index")
        content = item.get("text", "")

        dedup_key = (
            source_id,
            chunk_index,
            content,
        )

        if dedup_key in seen:
            continue

        seen.add(dedup_key)
        unique_results.append(item)

    # --------------------------------------------------------
    # Sort results
    # --------------------------------------------------------

    def get_sort_score(item: dict[str, Any]) -> float:
        """
        Prefer reranker score when available.
        Fall back to the original retrieval score.
        """

        rerank_score = item.get("rerank_score")

        if rerank_score is not None:
            return float(rerank_score)

        score = item.get("score")

        if score is not None:
            return float(score)

        return 0.0

    unique_results.sort(
        key=get_sort_score,
        reverse=True,
    )

    # --------------------------------------------------------
    # Normalize results and flatten metadata
    # --------------------------------------------------------

    selected: list[dict[str, Any]] = []

    for item in selected_chunks:

        metadata = item.get("metadata", {})

        if not isinstance(metadata, dict):
            metadata = {}

        normalized_result = {
            "text": item.get("text", ""),
            "score": item.get("score"),
            "original_score": item.get("original_score"),
            "rerank_score": item.get("rerank_score"),

            # Extract fields from nested metadata.
            "source_id": metadata.get("source_id"),
            "title": metadata.get("title"),
            "section": metadata.get("section_title"),
            "chunk_index": metadata.get("chunk_index"),
            "version": metadata.get("version"),
            "status": metadata.get("status"),
            "access_label": metadata.get("access_label"),
            "document_type": metadata.get("document_type"),
            "effective_date": metadata.get("effective_date"),
        }

        selected.append(normalized_result)

    # --------------------------------------------------------
    # Debug: inspect normalized results
    # --------------------------------------------------------

    print("\n---------- NORMALIZED POLICY RESULTS ----------")

    for index, item in enumerate(selected, start=1):
        print(f"\nPOLICY RESULT {index}:")
        print({
            "source_id": item.get("source_id"),
            "title": item.get("title"),
            "section": item.get("section"),
            "chunk_index": item.get("chunk_index"),
            "status": item.get("status"),
            "access_label": item.get("access_label"),
            "score": item.get("score"),
            "rerank_score": item.get("rerank_score"),
        })

    print("\n==============================================\n")

    # --------------------------------------------------------
    # Validate policy identifiers
    # --------------------------------------------------------

    missing_source_ids = [
        item
        for item in selected
        if not item.get("source_id")
    ]

    if missing_source_ids:
        log_event(
            "mcp.policy.search_warning",
            query=query,
            warning="One or more policy results are missing source identifiers.",
            missing_count=len(missing_source_ids),
        )

    # --------------------------------------------------------
    # Log completion
    # --------------------------------------------------------

    log_event(
        "mcp.policy.search_completed",
        query=query,
        result_count=len(selected),
    )

    return selected


# ============================================================
# MCP TOOL REGISTRATION
# ============================================================


def create_mcp_server() -> FastMCP:
    server = FastMCP(
        "policy-server",
        stateless_http=True,
        json_response=True,
    )

    server.add_tool(search_approved_policies)

    return server