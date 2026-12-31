"""
Pure-Python Okapi BM25 sparse lexical index and Reciprocal Rank Fusion (RRF).
Pairs with ChromaDB dense vectors to catch exact acronyms, symbols, and proper nouns
that dense embeddings tend to smooth out.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import tempfile
from collections.abc import Iterable
from pathlib import Path


def compute_corpus_fingerprint(entries: Iterable[tuple[str, str, str]]) -> str:
    """Compute a deterministic SHA-256 fingerprint over (doc_id, title, content) tuples."""
    digest = hashlib.sha256()
    for doc_id, title, content in sorted(entries, key=lambda item: item[0]):
        # Length-prefixing avoids boundary collisions when concatenating adjacent notes.
        payload = f"{len(doc_id)}:{doc_id}|{len(title)}:{title}|{len(content)}:{content}\n"
        digest.update(payload.encode("utf-8"))
    return digest.hexdigest()


def tokenize(text: str) -> list[str]:
    """Extract lowercase alphanumeric tokens of length >= 2."""
    return re.findall(r"\b[a-zA-Z0-9_\-]{2,}\b", text.lower())


class BM25Index:
    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_ids: list[str] = []
        self.doc_lengths: list[int] = []
        self.avg_doc_len: float = 0.0
        self.corpus_size: int = 0
        self.doc_freqs: dict[str, int] = {}
        self.doc_term_freqs: list[dict[str, int]] = []

    def index_documents(self, docs: dict[str, str]) -> None:
        """Index a mapping of {doc_id: text_content} for lexical scoring."""
        self.doc_ids = list(docs.keys())
        self.corpus_size = len(self.doc_ids)
        self.doc_lengths = []
        self.doc_freqs = {}
        self.doc_term_freqs = []

        total_len = 0
        for doc_id in self.doc_ids:
            tokens = tokenize(docs[doc_id])
            doc_len = len(tokens)
            self.doc_lengths.append(doc_len)
            total_len += doc_len

            term_counts: dict[str, int] = {}
            for t in tokens:
                term_counts[t] = term_counts.get(t, 0) + 1
            self.doc_term_freqs.append(term_counts)

            for t in term_counts:
                self.doc_freqs[t] = self.doc_freqs.get(t, 0) + 1

        self.avg_doc_len = (total_len / self.corpus_size) if self.corpus_size > 0 else 0.0

    def get_scores(self, query: str) -> list[tuple[str, float]]:
        """Compute BM25 scores for all documents, sorted descending."""
        if self.corpus_size == 0 or self.avg_doc_len == 0:
            return []

        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        scores: list[float] = [0.0] * self.corpus_size

        for token in query_tokens:
            if token not in self.doc_freqs:
                continue

            df = self.doc_freqs[token]
            idf = math.log(1.0 + (self.corpus_size - df + 0.5) / (df + 0.5))

            for i in range(self.corpus_size):
                tf = self.doc_term_freqs[i].get(token, 0)
                if tf == 0:
                    continue
                doc_len = self.doc_lengths[i]
                numerator = tf * (self.k1 + 1)
                denominator = tf + self.k1 * (1 - self.b + self.b * (doc_len / self.avg_doc_len))
                scores[i] += idf * (numerator / denominator)

        results = [(self.doc_ids[i], scores[i]) for i in range(self.corpus_size) if scores[i] > 0.0]
        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def save(self, path: str | Path, fingerprint: str = "") -> None:
        """Persist tokenized term frequencies atomically to skip re-tokenizing on cold queries."""
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "k1": self.k1,
            "b": self.b,
            "fingerprint": fingerprint,
            "doc_ids": self.doc_ids,
            "doc_lengths": self.doc_lengths,
            "avg_doc_len": self.avg_doc_len,
            "corpus_size": self.corpus_size,
            "doc_freqs": self.doc_freqs,
            "doc_term_freqs": self.doc_term_freqs,
        }
        temp_file: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(dest.parent),
                delete=False,
                suffix=".tmp",
            ) as tf:
                temp_file = Path(tf.name)
                json.dump(payload, tf, ensure_ascii=False)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(temp_file, dest)
        finally:
            if temp_file and temp_file.exists():
                with contextlib.suppress(OSError):
                    temp_file.unlink()

    @classmethod
    def load(cls, path: str | Path, expected_fingerprint: str = "") -> BM25Index | None:
        """Load a persisted BM25 index if present, valid, and matching the expected fingerprint."""
        src = Path(path)
        if not src.exists():
            return None
        try:
            data = json.loads(src.read_text(encoding="utf-8"))
            if expected_fingerprint and data.get("fingerprint") != expected_fingerprint:
                return None
            idx = cls(k1=float(data.get("k1", 1.5)), b=float(data.get("b", 0.75)))
            idx.doc_ids = list(data["doc_ids"])
            idx.doc_lengths = [int(x) for x in data["doc_lengths"]]
            idx.avg_doc_len = float(data["avg_doc_len"])
            idx.corpus_size = int(data["corpus_size"])
            idx.doc_freqs = {str(k): int(v) for k, v in data["doc_freqs"].items()}
            idx.doc_term_freqs = [
                {str(k): int(v) for k, v in tf_map.items()} for tf_map in data["doc_term_freqs"]
            ]
            return idx
        except Exception:
            return None


def reciprocal_rank_fusion(
    vector_results: list[tuple[str, float]],
    bm25_results: list[tuple[str, float]],
    k: int = 60,
    top_k: int = 10,
) -> list[tuple[str, float]]:
    """
    Fuse dense vector rankings and sparse BM25 rankings without score calibration.
    RRF relies purely on rank positions (1 / (k + rank)), making it invariant to scale differences.
    """
    rrf_scores: dict[str, float] = {}

    for rank, (doc_id, _) in enumerate(vector_results):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (1.0 / (k + rank + 1))

    for rank, (doc_id, _) in enumerate(bm25_results):
        rrf_scores[doc_id] = rrf_scores.get(doc_id, 0.0) + (1.0 / (k + rank + 1))

    fused = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)
    return fused[:top_k]
