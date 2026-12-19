"""
FastAPI server exposing ATENA's Agentic RAG chat and synthesis persistence endpoints.
"""

from __future__ import annotations

import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from atena.adapters.chroma_cluster_index import ChromaClusterIndex
from atena.adapters.gemini_llm import GeminiLLMAdapter
from atena.adapters.llm_reranker import LLMRerankerAdapter
from atena.adapters.logger import get_logger
from atena.adapters.obsidian_vault_storage import ObsidianVaultStorage
from atena.adapters.ollama_embeddings import OllamaEmbeddingProvider
from atena.adapters.ollama_lifecycle import is_ollama_running, start_ollama, stop_ollama
from atena.config import load_config
from atena.services.chat_service import ChatService
from atena.services.chunking_service import ChunkingService

logger = get_logger(__name__)

app_state: dict = {}


def ensure_ollama_running() -> tuple[object | None, int | None]:
    """Start local Ollama in background only if not already listening."""
    if is_ollama_running():
        return None, None
    logger.info("Ollama is offline; starting in background with 16 GB memory limits...")
    proc, job = start_ollama(timeout_seconds=30.0)
    if proc:
        logger.info("Ollama started successfully.")
        return proc, job
    logger.error("Timed out or failed while starting Ollama.")
    return None, None


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing ATENA FastAPI server...")
    config = load_config()

    if not os.getenv("GEMINI_API_KEY"):
        logger.error("GEMINI_API_KEY is missing in .env")

    ollama_proc, ollama_job = ensure_ollama_running()
    app_state["ollama_proc"] = ollama_proc
    app_state["ollama_job"] = ollama_job

    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    llm = GeminiLLMAdapter(model_name=model_name)
    reranker = LLMRerankerAdapter(llm=llm)
    emb_provider = OllamaEmbeddingProvider(
        model=config.get("embedding_model", "bge-m3"),
        keep_alive=config.get("ollama_keep_alive", "5m"),
    )
    chroma_dir = config.get("chroma_dir", "data/chroma_v2")
    cluster_index = ChromaClusterIndex(
        db_path=chroma_dir,
        collection_name=config.get("chroma_collection", "ucm_chunks"),
    )
    vault_storage = ObsidianVaultStorage(vault_dir=config.get("vault_dir", ""))
    chunker = ChunkingService(
        max_words=int(config.get("chunk_max_words", 350)),
        overlap_words=int(config.get("chunk_overlap_words", 50)),
    )

    app_state["chat_service"] = ChatService(
        llm=llm,
        embedding_provider=emb_provider,
        cluster_index=cluster_index,
        vault_storage=vault_storage,
        reranker=reranker,
        chunker=chunker,
        enable_hyde=bool(config.get("enable_hyde", True)),
        enable_rerank=bool(config.get("enable_rerank", True)),
        bm25_cache_path=Path(chroma_dir).parent / "bm25_cache.json",
    )
    logger.info("ATENA Server Ready.")
    yield
    logger.info("Shutting down ATENA Server.")
    if app_state.get("ollama_proc") is not None or app_state.get("ollama_job") is not None:
        stop_ollama(app_state.get("ollama_proc"), app_state.get("ollama_job"))
    app_state.clear()


app = FastAPI(title="ATENA API", lifespan=lifespan)

_STATIC_DIR = Path(__file__).resolve().parent / "static"
os.makedirs(_STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=10000)


class ChatResponse(BaseModel):
    reply: str


class SaveNoteRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=100000)
    categories: list[str] | None = None


class SaveNoteResponse(BaseModel):
    success: bool
    filename: str
    message: str


@app.get("/")
async def serve_index():
    return FileResponse(str(_STATIC_DIR / "index.html"))


@app.post("/api/chat", response_model=ChatResponse)
def chat_endpoint(request: ChatRequest):
    """Synchronous endpoint executed by FastAPI in a worker threadpool."""
    chat_service: ChatService | None = app_state.get("chat_service")
    if not chat_service:
        raise HTTPException(status_code=503, detail="ChatService is not initialized.")
    try:
        reply = chat_service.chat(request.message)
        return ChatResponse(reply=reply)
    except Exception as exc:
        logger.error("Chat endpoint failed: %s", exc)
        raise HTTPException(status_code=500, detail="System error while processing the request.") from exc


@app.post("/api/save_note", response_model=SaveNoteResponse)
def save_note_endpoint(request: SaveNoteRequest):
    """Persist an AI synthesis into the Obsidian Vault with path sanitization."""
    chat_service: ChatService | None = app_state.get("chat_service")
    if not chat_service:
        raise HTTPException(status_code=503, detail="ChatService is not initialized.")
    try:
        safe_title = re.sub(r'[\\/*?:"<>|]', "", request.title).strip().replace("..", "")
        safe_categories = []
        if request.categories:
            for c in request.categories:
                clean_c = re.sub(r'[\\/*?:"<>|]', "", str(c)).strip().replace("..", "")
                if clean_c:
                    safe_categories.append(clean_c)

        filename = chat_service.save_synthesis(
            title=safe_title or "ATENA_Synthesis",
            content=request.content,
            categories=safe_categories or None,
        )
        return SaveNoteResponse(
            success=True,
            filename=filename,
            message=f"Note saved in Vault as '{filename}.md'",
        )
    except Exception as exc:
        logger.error("Failed saving synthesis: %s", exc)
        raise HTTPException(status_code=500, detail="Failed to save note in Vault.") from exc
