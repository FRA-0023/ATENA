"""
ChromaDB implementation of ClusterIndex.
Supports both Parent-Child chunk indexing (collection `ucm_chunks`) and
document-level similarity aggregation for graph link calculation.
"""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from typing import Any

import chromadb

from atena.adapters.logger import get_logger
from atena.domain.entities import ChunkRecord, ClusterProposal

logger = get_logger(__name__)


class ChromaClusterIndex:
    def __init__(self, db_path: str, collection_name: str = "ucm_chunks") -> None:
        client = chromadb.PersistentClient(path=db_path)
        self._collection: Any = client.get_or_create_collection(
            collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def propose_clusters(self, embedding: list[float], top_k: int = 3) -> list[ClusterProposal]:
        total = self._collection.count()
        if total == 0 or top_k <= 0:
            return []

        results = self._collection.query(
            query_embeddings=[embedding],
            n_results=min(top_k, total),
        )
        distances = (results.get("distances") or [[]])[0]
        metadatas = (results.get("metadatas") or [[]])[0]
        proposals: list[ClusterProposal] = []
        for distance, meta in zip(distances, metadatas, strict=False):
            meta_dict = meta or {}
            # Chunk records store `domain` while legacy document records store `cluster`.
            label = str(meta_dict.get("cluster") or meta_dict.get("domain") or "")
            proposals.append(
                ClusterProposal(cluster=label, score=round(1.0 - float(distance), 3))
            )
        return proposals

    def register(
        self,
        ucm_id: str,
        embedding: list[float],
        clusters: list[str],
        cognitive_weight: float = 1.0,
        lifecycle_state: str = "attiva",
    ) -> None:
        self._collection.upsert(
            ids=[ucm_id],
            embeddings=[embedding],
            metadatas=[
                {
                    "ucm_id": ucm_id,
                    "is_chunk": False,
                    "cluster": ",".join(clusters),
                    "peso": float(cognitive_weight),
                    "stato_vita": str(lifecycle_state),
                }
            ],
        )

    def update(
        self,
        ucm_id: str,
        embedding: list[float],
        clusters: list[str],
        cognitive_weight: float = 1.0,
        lifecycle_state: str = "attiva",
    ) -> None:
        try:
            self.register(ucm_id, embedding, clusters, cognitive_weight, lifecycle_state)
        except Exception as exc:
            logger.error("Failed updating ChromaDB document %s: %s", ucm_id, exc)

    def register_chunks(
        self,
        chunks: list[ChunkRecord],
        embeddings: list[list[float]],
    ) -> None:
        """Upsert child chunks with parent context metadata so retrieval stays decoupled from synthesis."""
        if not chunks or len(chunks) != len(embeddings):
            return
        ids = [c.chunk_id for c in chunks]
        documents = [c.content for c in chunks]
        metadatas = []
        for c in chunks:
            meta = dict(c.metadata)
            meta.update(
                {
                    "ucm_id": c.ucm_id,
                    "is_chunk": True,
                    "parent_heading": c.parent_heading,
                    "parent_content": c.parent_content[:4000],
                }
            )
            metadatas.append(meta)

        self._collection.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )

    def update_metadata(self, ucm_id: str, metadatas: dict[str, Any]) -> None:
        try:
            self._collection.update(ids=[ucm_id], metadatas=[metadatas])
        except Exception as exc:
            logger.warning("Failed updating metadata for %s: %s", ucm_id, exc)

    def get_embedding(self, ucm_id: str) -> list[float] | None:
        """Return the document-level embedding, or fall back to the first chunk embedding."""
        try:
            # Query by ucm_id metadata first so chunked notes resolve in a single round-trip.
            chunk_res = self._collection.get(where={"ucm_id": ucm_id}, limit=1, include=["embeddings"])
            if chunk_res and chunk_res.get("embeddings") is not None and len(chunk_res["embeddings"]) > 0:
                emb = chunk_res["embeddings"][0]
                if emb is not None and len(emb) > 0:
                    return list(emb)
            res = self._collection.get(ids=[ucm_id], include=["embeddings"])
            if res and res.get("embeddings") is not None and len(res["embeddings"]) > 0:
                emb = res["embeddings"][0]
                if emb is not None and len(emb) > 0:
                    return list(emb)
        except Exception:
            pass
        return None

    def remove(self, ucm_id: str) -> None:
        with contextlib.suppress(Exception):
            self._collection.delete(ids=[ucm_id])

    def remove_by_ucm(self, ucm_id: str) -> None:
        """Delete both the document-level vector and all child chunks belonging to a UCM."""
        self.remove(ucm_id)
        with contextlib.suppress(Exception):
            self._collection.delete(where={"ucm_id": ucm_id})

    @staticmethod
    def _format_query_hits(
        ids: Sequence[str],
        distances: Sequence[float],
        metadatas: Sequence[dict[str, Any] | None],
        documents: Sequence[str | None],
    ) -> list[dict[str, Any]]:
        chunks_out: list[dict[str, Any]] = []
        for cid, dist, meta, doc in zip(ids, distances, metadatas, documents, strict=False):
            meta = meta or {}
            ucm_id = str(meta.get("ucm_id") or cid)
            chunks_out.append(
                {
                    "chunk_id": cid,
                    "ucm_id": ucm_id,
                    "score": round(1.0 - float(dist), 4),
                    "parent_heading": meta.get("parent_heading", ""),
                    "content": doc or "",
                    "parent_content": meta.get("parent_content", doc or ""),
                    "metadata": meta,
                }
            )
        return chunks_out

    def find_similar_chunks(self, embedding: list[float], top_k: int = 20) -> list[dict[str, Any]]:
        """Query top-K matching child chunks with their parent context and cosine similarity."""
        total = self._collection.count()
        if total == 0 or top_k <= 0:
            return []

        results = self._collection.query(
            query_embeddings=[embedding],
            n_results=min(top_k, total),
            include=["metadatas", "documents", "distances"],
        )
        return self._format_query_hits(
            results.get("ids", [[]])[0],
            results.get("distances", [[]])[0],
            results.get("metadatas", [[]])[0],
            results.get("documents", [[]])[0],
        )

    def find_similar_chunks_batch(
        self, embeddings: list[list[float]], top_k: int = 20
    ) -> list[list[dict[str, Any]]]:
        """Query multiple embeddings in a single ChromaDB HNSW call to avoid per-query round-trips."""
        if not embeddings:
            return []
        total = self._collection.count()
        if total == 0 or top_k <= 0:
            return [[] for _ in embeddings]

        results = self._collection.query(
            query_embeddings=embeddings,
            n_results=min(top_k, total),
            include=["metadatas", "documents", "distances"],
        )
        all_ids = results.get("ids", [])
        all_distances = results.get("distances", [])
        all_metadatas = results.get("metadatas", [])
        all_documents = results.get("documents", [])

        return [
            self._format_query_hits(ids, dists, metas, docs)
            for ids, dists, metas, docs in zip(all_ids, all_distances, all_metadatas, all_documents, strict=False)
        ]

    def find_similar_notes(self, embedding: list[float], top_k: int = 5) -> list[tuple[str, float]]:
        """
        Aggregate chunk-level similarities by max-pooling per ucm_id.
        Max-pooling prevents long multi-topic notes from diluting high-confidence local matches.
        """
        total = self._collection.count()
        if total == 0 or top_k <= 0:
            return []

        # Request only metadatas and distances to avoid fetching large chunk document bodies.
        results = self._collection.query(
            query_embeddings=[embedding],
            n_results=min(top_k * 4, total),
            include=["metadatas", "distances"],
        )
        ids = results.get("ids", [[]])[0]
        distances = results.get("distances", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]

        best_by_ucm: dict[str, float] = {}
        for cid, dist, meta in zip(ids, distances, metadatas, strict=False):
            meta_dict = meta or {}
            uid = str(meta_dict.get("ucm_id") or cid)
            score = round(1.0 - float(dist), 4)
            if uid not in best_by_ucm or score > best_by_ucm[uid]:
                best_by_ucm[uid] = score

        ranked = sorted(best_by_ucm.items(), key=lambda x: x[1], reverse=True)
        return ranked[:top_k]
