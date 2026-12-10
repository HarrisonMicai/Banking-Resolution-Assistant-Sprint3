from __future__ import annotations
from mcp.server.fastmcp import FastMCP

from app.rag.retrieval_service import RetrievalService
from app.observability.events import log_event
from app.observability.tracing import get_tracer

tracer = get_tracer()


def search_approved_policies(query: str, top_k: int = 5) -> list[dict]:
    """Search only approved banking policy chunks using the existing Sprint 2 RAG retrieval service."""
    if not query.strip():
        log_event("mcp.policy_search.invalid_input", reason="empty_query")
        raise ValueError("query must not be empty")
    if top_k < 1 or top_k > 10:
        log_event("mcp.policy_search.invalid_input", reason="invalid_top_k")
        raise ValueError("top_k must be between 1 and 10")
    with tracer.start_as_current_span("mcp.search_approved_policies"):
        retrieval = RetrievalService()
        combined = []
        seen = set()
        # Agent tools are scoped to Public + Internal. Restricted evidence is
        # not exposed to the agent tool loop by this default MCP identity.
        for label in ("Public", "Internal"):
            for item in retrieval.retrieve(
                query=query, top_k=top_k, access_label=label, rerank=True
            ):
                meta = item.get("metadata", {})
                key = (meta.get("source_id"), meta.get("chunk_index"), item.get("text"))
                if key not in seen:
                    seen.add(key)
                    combined.append(item)
        combined.sort(
            key=lambda item: item.get("rerank_score") or item.get("score") or 0,
            reverse=True,
        )
        evidence = []
        for item in combined[:top_k]:
            metadata = item.get("metadata", {})
            evidence.append({
                "text": item.get("text", ""),
                "score": item.get("score"),
                "source_id": metadata.get("source_id"),
                "title": metadata.get("title"),
                "section": metadata.get("section_title") or metadata.get("section"),
                "version": metadata.get("version"),
                "status": metadata.get("status"),
                "access_label": metadata.get("access_label"),
            })
        log_event("mcp.policy_search", result_count=len(evidence))
        return evidence


def create_mcp_server() -> FastMCP:
    server = FastMCP("Approved Banking Policy Retrieval Server", stateless_http=True, json_response=True)
    server.add_tool(search_approved_policies)
    return server


mcp = create_mcp_server()
