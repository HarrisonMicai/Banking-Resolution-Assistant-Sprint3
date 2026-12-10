from __future__ import annotations
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().with_name(".env"))


def get_chat_model():
    """Select the agent chat model independently of the RAG embedding model."""
    provider = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
    temperature = float(os.getenv("LLM_TEMPERATURE", "0"))

    if provider == "ollama":
        from langchain_ollama import ChatOllama
        return ChatOllama(
            model=os.getenv("OLLAMA_MODEL", "qwen3.5:4b"),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            temperature=temperature,
            reasoning=False,
            num_predict=int(os.getenv("OLLAMA_NUM_PREDICT", "1024")),

        )

    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(
            model=os.getenv("GEMINI_CHAT_MODEL", "gemini-2.5-flash"),
            temperature=temperature,
        )

    raise ValueError("LLM_PROVIDER must be 'ollama' or 'gemini'")


def get_workflow_model():
    if os.getenv("LLM_PROVIDER", "ollama").strip().lower() != "ollama":
        raise ValueError("The workflow requires LLM_PROVIDER=ollama")
    return get_chat_model()
