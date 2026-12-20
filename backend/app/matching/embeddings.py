"""Text embedders for semantic similarity.

Two backends, chosen explicitly through ``EMBEDDING_BACKEND`` (there is no silent fallback, because a
lexical score reported as "semantic" would be misleading; every MatchResult records the embedder used):

* ``sentence-transformers`` - real neural embeddings (default model all-MiniLM-L6-v2). Needs the ML
  requirements and a one-time model download.
* ``lexical`` - deterministic hashed bag-of-words. Works offline with no downloads. It measures shared
  vocabulary, NOT meaning, so it is meant for tests and air-gapped trials.

``calibration`` maps a raw cosine similarity onto 0..1 (below ``low`` = unrelated, above ``high`` = very
similar). The sentence-transformers numbers are starting values and should be re-calibrated on real,
recruiter-labelled pairs (see scripts/verify_embeddings.py).
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter
from collections.abc import Sequence
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from app.core.errors import AppError

logger = logging.getLogger(__name__)

Vectors = NDArray[np.float32]


class Embedder(Protocol):
    name: str
    calibration: tuple[float, float]

    def embed(self, texts: Sequence[str]) -> Vectors:
        """Return L2-normalised vectors, shape (len(texts), dim)."""
        ...


class EmbeddingUnavailableError(AppError):
    status_code = 503
    code = "embedding_unavailable"


# --------------------------------------------------------------------------- lexical
_STOP = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the their this to was were will with "
    "we you your our they he she i my me not but if so can may such also than then into over under about "
    "experience work worked working years year using use used strong good knowledge ability skills skill".split()
)
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9+#.]*[a-z0-9+#]|[a-z0-9]")


class LexicalEmbedder:
    """Signed feature hashing of unigrams + bigrams with sub-linear term frequency."""

    name = "lexical-hash-v1"
    calibration = (0.05, 0.45)

    def __init__(self, dim: int = 2048) -> None:
        self.dim = dim

    def _tokens(self, text: str) -> list[str]:
        return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOP]

    def _bucket(self, feature: str) -> tuple[int, float]:
        # blake2b is stable across processes (Python's hash() is salted per run).
        h = int.from_bytes(hashlib.blake2b(feature.encode(), digest_size=8).digest(), "big")
        return h % self.dim, 1.0 if (h >> 63) & 1 else -1.0

    def embed(self, texts: Sequence[str]) -> Vectors:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            toks = self._tokens(text)
            feats = Counter(toks) + Counter(f"{a} {b}" for a, b in zip(toks, toks[1:], strict=False))
            for feat, tf in feats.items():
                idx, sign = self._bucket(feat)
                out[i, idx] += sign * (1.0 + math.log(tf))
            norm = float(np.linalg.norm(out[i]))
            if norm > 0:
                out[i] /= norm
        return out


# --------------------------------------------------------------------------- sentence-transformers
class SentenceTransformerEmbedder:
    calibration = (0.15, 0.65)  # starting values for MiniLM-class models; recalibrate on real data

    def __init__(self, model_name: str, *, batch_size: int = 32, model: Any | None = None) -> None:
        self.model_name = model_name
        self.name = f"sentence-transformers:{model_name}"
        self.batch_size = batch_size
        self._model = model  # injectable for tests

    def _load(self) -> Any:
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(self.model_name, device="cpu")
            except ImportError as exc:
                raise EmbeddingUnavailableError(
                    "sentence-transformers is not installed. Run: pip install -r requirements-ml.txt "
                    "(or set EMBEDDING_BACKEND=lexical)"
                ) from exc
            except Exception as exc:
                raise EmbeddingUnavailableError(
                    f"Could not load embedding model '{self.model_name}'. It is downloaded once from Hugging Face; "
                    "check internet access or set EMBEDDING_MODEL to a local folder."
                ) from exc
        return self._model

    def embed(self, texts: Sequence[str]) -> Vectors:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        model = self._load()
        vecs = np.asarray(
            model.encode(list(texts), batch_size=self.batch_size, normalize_embeddings=True, convert_to_numpy=True),
            dtype=np.float32,
        )
        if vecs.ndim != 2 or vecs.shape[0] != len(texts):
            raise EmbeddingUnavailableError("Embedding model returned an unexpected shape")
        # Guarantee unit length even if a custom model ignores normalize_embeddings.
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        return (vecs / np.where(norms == 0, 1, norms)).astype(np.float32)


def build_embedder(backend: str, model_name: str) -> Embedder:
    if backend == "lexical":
        return LexicalEmbedder()
    if backend == "sentence-transformers":
        return SentenceTransformerEmbedder(model_name)
    raise ValueError(f"Unknown embedding backend '{backend}'")


def calibrate(cosine: float, calibration: tuple[float, float]) -> float:
    low, high = calibration
    return float(min(1.0, max(0.0, (cosine - low) / (high - low))))
