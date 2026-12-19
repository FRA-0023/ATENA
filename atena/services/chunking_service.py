"""
Hierarchical Parent-Child Markdown splitter for ATENA.
Splits notes along H2/H3 boundaries so vector embeddings capture localized
semantics while synthesis receives the broader parent section.
"""

from __future__ import annotations

import re
from typing import Any

from atena.domain.entities import ChunkRecord


class ChunkingService:
    """Decomposes Markdown notes into overlapping child chunks linked to their parent section."""

    def __init__(self, max_words: int = 350, overlap_words: int = 50) -> None:
        self._max_words = max(50, max_words)
        self._overlap_words = min(overlap_words, self._max_words // 2)

    def split_note(
        self,
        ucm_id: str,
        title: str,
        markdown_content: str,
        metadata: dict[str, Any] | None = None,
    ) -> list[ChunkRecord]:
        """Split a Markdown document into Parent-Child ChunkRecords."""
        clean_text = markdown_content.strip()
        if not clean_text:
            return []

        base_meta = dict(metadata or {})
        sections = self._split_by_headings(clean_text, default_heading=title)
        chunks: list[ChunkRecord] = []
        chunk_idx = 0

        for heading, section_body in sections:
            section_text = f"## {heading}\n{section_body}".strip() if heading else section_body.strip()
            words = section_text.split()

            if len(words) <= self._max_words:
                chunks.append(
                    ChunkRecord(
                        chunk_id=f"{ucm_id}::chunk_{chunk_idx}",
                        ucm_id=ucm_id,
                        parent_heading=heading or title,
                        content=section_text,
                        parent_content=section_text,
                        metadata=base_meta,
                    )
                )
                chunk_idx += 1
                continue

            # Sliding window with word overlap preserves context across split boundaries
            step = max(1, self._max_words - self._overlap_words)
            for start in range(0, len(words), step):
                window = " ".join(words[start : start + self._max_words])
                chunks.append(
                    ChunkRecord(
                        chunk_id=f"{ucm_id}::chunk_{chunk_idx}",
                        ucm_id=ucm_id,
                        parent_heading=heading or title,
                        content=window,
                        parent_content=section_text[:4000],
                        metadata=base_meta,
                    )
                )
                chunk_idx += 1
                if start + self._max_words >= len(words):
                    break

        return chunks

    @staticmethod
    def _split_by_headings(text: str, default_heading: str) -> list[tuple[str, str]]:
        """Group text under H2/H3 headings while keeping preamble attached to the document title."""
        heading_pattern = re.compile(r"^(#{2,3})\s+(.+)$", re.MULTILINE)
        matches = list(heading_pattern.finditer(text))
        if not matches:
            return [(default_heading, text)]

        sections: list[tuple[str, str]] = []
        if matches[0].start() > 0:
            preamble = text[: matches[0].start()].strip()
            if preamble:
                sections.append((default_heading, preamble))

        for i, match in enumerate(matches):
            heading = match.group(2).strip()
            start = match.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            if body:
                sections.append((heading, body))

        return sections or [(default_heading, text)]
