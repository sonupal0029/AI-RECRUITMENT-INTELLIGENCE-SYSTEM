
from __future__ import annotations

import sys
import types
from typing import Any

import numpy as np
import pytest

from app.matching.embeddings import (
    EmbeddingUnavailableError,
    LexicalEmbedder,
    SentenceTransformerEmbedder,
    build_embedder,
    calibrate,
)


def cos(e: Any, a: str, b: str) -> float:
    va, vb = e.embed([a, b])
    return float(va @ vb)


def test_lexical_vectors_are_unit_length_and_deterministic() -> None:
    e = LexicalEmbedder()
    v1, v2 = (
        e.embed(["Python and Spark pipelines"]),
        e.embed(["Python and Spark pipelines"]),
    )
    assert np.allclose(np.linalg.norm(v1, axis=1), 1.0) and np.array_equal(v1, v2)


def test_lexical_is_stable_across_processes() -> None:
    import subprocess

    code = (
        "from app.matching.embeddings import LexicalEmbedder;"
        "import numpy as np;"
        "print(round(float(LexicalEmbedder().embed(['spark kafka'])[0][:50].sum()),6))"
    )
    outs = {
        subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for _ in range(2)
    }
    assert len(outs) == 1  # PYTHONHASHSEED-independent


def test_lexical_ranks_related_text_above_unrelated() -> None:
    e = LexicalEmbedder()
    job = "Data engineer building Spark and Kafka pipelines on AWS"
    assert cos(e, job, "Built Kafka and Spark streaming pipelines on AWS") > cos(
        e, job, "Pastry chef baking sourdough bread"
    )


def test_lexical_empty_text_gives_zero_vector_not_nan() -> None:
    v = LexicalEmbedder().embed(["", "the and of"])
    assert not np.isnan(v).any() and float(np.linalg.norm(v)) == 0.0


def test_lexical_keeps_cpp_and_csharp_tokens() -> None:
    e = LexicalEmbedder()
    assert cos(e, "c++ developer", "c++ engineer") > cos(
        e, "c++ developer", "c# engineer"
    )


@pytest.mark.parametrize(
    "raw,expected",
    [
        (0.0, 0.0),
        (0.15, 0.0),
        (0.40, 0.5),
        (0.65, 1.0),
        (0.9, 1.0),
        (-0.3, 0.0),
    ],
)
def test_calibrate_clamps_and_scales(raw: float, expected: float) -> None:
    assert calibrate(raw, (0.15, 0.65)) == pytest.approx(expected)


class FakeModel:
    """Stands in for a SentenceTransformer: returns UNnormalised vectors to prove we normalise."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], int, bool]] = []

    def encode(
        self,
        texts: list[str],
        batch_size: int,
        normalize_embeddings: bool,
        convert_to_numpy: bool,
    ) -> np.ndarray[Any, Any]:
        self.calls.append((list(texts), batch_size, normalize_embeddings))
        return np.array(
            [[3.0, 4.0] if "a" in t else [0.0, 5.0] for t in texts],
            dtype=np.float32,
        )


def test_sentence_transformer_wrapper_normalises_and_batches() -> None:
    fm = FakeModel()
    e = SentenceTransformerEmbedder("fake/model", batch_size=7, model=fm)
    out = e.embed(["a", "b"])
    assert np.allclose(np.linalg.norm(out, axis=1), 1.0) and out.shape == (2, 2)
    assert fm.calls[0][1] == 7 and fm.calls[0][2] is True
    assert e.name == "sentence-transformers:fake/model"
    assert e.embed([]).shape[0] == 0


def test_sentence_transformer_bad_shape_is_an_error() -> None:
    class Bad(FakeModel):
        def encode(self, *a: Any, **k: Any) -> np.ndarray[Any, Any]:
            return np.zeros((1, 2), dtype=np.float32)

    with pytest.raises(EmbeddingUnavailableError):
        SentenceTransformerEmbedder("x", model=Bad()).embed(["a", "b"])


def test_missing_dependency_gives_actionable_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)
    with pytest.raises(EmbeddingUnavailableError, match="requirements-ml.txt"):
        SentenceTransformerEmbedder("x").embed(["a"])


def test_model_load_failure_gives_actionable_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(*a: Any, **k: Any) -> Any:
        raise OSError("offline")

    monkeypatch.setitem(
        sys.modules,
        "sentence_transformers",
        types.SimpleNamespace(SentenceTransformer=boom),
    )
    with pytest.raises(EmbeddingUnavailableError, match="Hugging Face"):
        SentenceTransformerEmbedder("x").embed(["a"])


def test_build_embedder() -> None:
    assert isinstance(build_embedder("lexical", "ignored"), LexicalEmbedder)
    assert isinstance(
        build_embedder("sentence-transformers", "m"),
        SentenceTransformerEmbedder,
    )  # lazy: no download
    with pytest.raises(ValueError):
        build_embedder("magic", "m")
