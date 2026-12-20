"""Light, structure-preserving normalisation before parsing.

Unlike the legacy cleaner this does NOT lowercase or strip punctuation: ``C++``, ``C#``, ``.NET``,
``Node.js`` and e-mail addresses must survive, and line breaks are needed for section detection.
(A lowercased / punctuation-free copy for embeddings is produced separately in Phase 6.)
"""

from __future__ import annotations

import re
import unicodedata


def normalize_for_parsing(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    text = re.sub(r"(?<=\w)-\n(?=[a-z])", "", text)  # re-join words hyphenated across lines
    text = text.replace("\t", " ")
    text = re.sub(r"[ ]{2,}", " ", text)
    text = re.sub(r"[ ]*\n[ ]*", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
