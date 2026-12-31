"""
Atomic JSON implementation of StateManifest.
Tracks SHA-256 content hashes for incremental vault sync using in-memory caching,
inter-process file locking, and atomic temp-file replacement.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any


@contextmanager
def _file_lock(lock_path: Path, timeout: float = 10.0):
    """Acquire a non-blocking cross-process file lock with bounded spin-wait."""
    lock_file = None
    start_time = time.time()
    while True:
        try:
            lock_file = open(lock_path, "a+b")  # noqa: SIM115
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if lock_file:
                with suppress(Exception):
                    lock_file.close()
                lock_file = None
            if time.time() - start_time >= timeout:
                break
            time.sleep(0.05)
    try:
        yield
    finally:
        if lock_file:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                lock_file.close()
            except Exception:
                pass


class JsonStateManifest:
    def __init__(self, manifest_path: str) -> None:
        self._path = Path(manifest_path)
        self._lock_path = self._path.with_suffix(".lock")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._cache: dict[str, dict[str, Any]] | None = None
        self._batch_depth: int = 0
        self._batch_dirty: int = 0
        self._batch_flush_every: int = 50
        if not self._path.exists():
            self._save({})

    def _load(self, force_reload: bool = False) -> dict[str, dict[str, Any]]:
        if self._cache is not None and not force_reload:
            return self._cache

        with _file_lock(self._lock_path):
            try:
                if self._path.exists():
                    text = self._path.read_text(encoding="utf-8")
                    self._cache = json.loads(text) if text.strip() else {}
                else:
                    self._cache = {}
            except Exception:
                self._cache = {}
        return self._cache

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        self._cache = data
        with _file_lock(self._lock_path):
            text = json.dumps(data, indent=2, ensure_ascii=False)
            temp_file = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=str(self._path.parent),
                    delete=False,
                    suffix=".tmp",
                ) as tf:
                    temp_file = Path(tf.name)
                    tf.write(text)
                    tf.flush()
                    os.fsync(tf.fileno())
                os.replace(temp_file, self._path)
            except Exception:
                self._path.write_text(text, encoding="utf-8")
            finally:
                if temp_file and temp_file.exists():
                    with suppress(Exception):
                        temp_file.unlink()

    @staticmethod
    def compute_hash(text: str) -> str:
        """Normalize CRLF/LF before hashing so cross-OS sync never triggers false re-indexing."""
        normalized = text.replace("\r\n", "\n")
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    def get_entry(self, relative_path: str) -> dict[str, Any] | None:
        data = self._load()
        return data.get(relative_path)

    def save_entry(
        self,
        relative_path: str,
        ucm_id: str,
        content_hash: str,
        modified_timestamp: str,
        status: str = "indexed",
        file_size: int | None = None,
        mtime_ns: int | None = None,
        categories: list[str] | None = None,
        body_hash: str | None = None,
    ) -> None:
        data = self._load()
        entry: dict[str, Any] = {
            "ucm_id": ucm_id,
            "content_hash": content_hash,
            "last_modified": modified_timestamp,
            "status": status,
        }
        if file_size is not None:
            entry["file_size"] = file_size
        if mtime_ns is not None:
            entry["mtime_ns"] = mtime_ns
        if categories is not None:
            entry["categories"] = categories
        if body_hash is not None:
            entry["body_hash"] = body_hash
        data[relative_path] = entry
        if self._batch_depth > 0:
            self._batch_dirty += 1
            if self._batch_flush_every > 0 and self._batch_dirty >= self._batch_flush_every:
                self.flush()
        else:
            self._save(data)

    def remove_entry(self, relative_path: str) -> None:
        data = self._load()
        if relative_path in data:
            del data[relative_path]
            if self._batch_depth > 0:
                self._batch_dirty += 1
                if self._batch_flush_every > 0 and self._batch_dirty >= self._batch_flush_every:
                    self.flush()
            else:
                self._save(data)

    def flush(self) -> None:
        """Persist buffered manifest mutations atomically to disk."""
        if self._batch_dirty > 0 and self._cache is not None:
            self._save(self._cache)
            self._batch_dirty = 0

    @contextmanager
    def batch(self, flush_every: int = 50):
        """Coalesce consecutive manifest writes into periodic atomic flushes."""
        self._batch_depth += 1
        if self._batch_depth == 1:
            self._batch_flush_every = max(0, int(flush_every))
        try:
            yield self
        finally:
            self._batch_depth = max(0, self._batch_depth - 1)
            if self._batch_depth == 0:
                self.flush()

    def list_all(self) -> dict[str, dict[str, Any]]:
        return dict(self._load())

    def invalidate_cache(self) -> None:
        self._cache = None
