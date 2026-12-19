"""
Centralized configuration loader for ATENA.
Resolution priority: environment variables (.env) > config.yaml > built-in defaults.
"""

from __future__ import annotations

import os
import warnings
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

_ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(_ROOT_DIR / ".env")


def _parse_bool(val: str | bool | None, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return default
    return str(val).strip().lower() in ("1", "true", "yes", "on")


def load_config() -> dict[str, Any]:
    """Load runtime configuration with environment overrides taking precedence over YAML defaults."""
    config: dict[str, Any] = {
        "vault_dir": os.getenv("VAULT_DIR", "./vault"),
        "chroma_dir": os.getenv("CHROMA_DIR", "./data/chroma_v2"),
        "chroma_collection": os.getenv("CHROMA_COLLECTION", "ucm_chunks"),
        "embedding_model": os.getenv("EMBEDDING_MODEL", "bge-m3"),
        "max_related": int(os.getenv("MAX_RELATED", "3")),
        "min_similarity_score": float(os.getenv("MIN_SIMILARITY_SCORE", "0.58")),
        "enable_hyde": _parse_bool(os.getenv("ENABLE_HYDE"), True),
        "enable_rerank": _parse_bool(os.getenv("ENABLE_RERANK"), True),
        "chunk_max_words": int(os.getenv("CHUNK_MAX_WORDS", "350")),
        "chunk_overlap_words": int(os.getenv("CHUNK_OVERLAP_WORDS", "50")),
        "retention_inactivity_days": int(os.getenv("RETENTION_INACTIVITY_DAYS", "90")),
        "weight_decay_factor": float(os.getenv("WEIGHT_DECAY_FACTOR", "0.3")),
        "ollama_num_parallel": int(os.getenv("OLLAMA_NUM_PARALLEL", "1")),
        "ollama_keep_alive": os.getenv("OLLAMA_KEEP_ALIVE", "5m"),
    }

    config_yaml_path = _ROOT_DIR / "config.yaml"
    if config_yaml_path.exists():
        try:
            yaml_data = yaml.safe_load(config_yaml_path.read_text(encoding="utf-8"))
            if isinstance(yaml_data, dict):
                for k, v in yaml_data.items():
                    if k.upper() not in os.environ and k not in os.environ:
                        config[k] = v
        except Exception as exc:
            warnings.warn(f"Ignoring malformed config.yaml: {exc}", RuntimeWarning, stacklevel=2)

    # Propagate Ollama memory/concurrency limits to child processes if unset
    if "OLLAMA_NUM_PARALLEL" not in os.environ:
        os.environ["OLLAMA_NUM_PARALLEL"] = str(config.get("ollama_num_parallel", 1))
    if "OLLAMA_KEEP_ALIVE" not in os.environ:
        os.environ["OLLAMA_KEEP_ALIVE"] = str(config.get("ollama_keep_alive", "5m"))

    return config
