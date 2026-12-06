"""Pure-Python Okapi BM25 search index with Indonesian-English GIS synonyms."""

from collections import Counter
import json
import logging
import math
import os
import re
from typing import Optional

from qgis.core import QgsApplication

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Split text into lowercase alphanumeric tokens."""
    if not text:
        return []
    return _TOKEN_RE.findall(str(text).lower())


def load_synonyms() -> dict[str, list[str]]:
    """Load the Indonesian-to-English GIS synonym dictionary."""
    path = os.path.join(os.path.dirname(__file__), "synonyms_id_en.json")
    if not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return {str(k).lower(): [str(v).lower() for v in vals] for k, vals in data.items()}


def expand_query(
    tokens: list[str], synonyms: dict[str, list[str]]
) -> list[str]:
    """Expand query tokens with mapped synonyms while preserving originals."""
    expanded: list[str] = []
    seen: set[str] = set()
    for tok in tokens:
        if tok not in seen:
            expanded.append(tok)
            seen.add(tok)
        for syn in synonyms.get(tok, ()):
            if syn not in seen:
                expanded.append(syn)
                seen.add(syn)
    return expanded


class ProcessingIndex:
    """BM25 index over QGIS Processing algorithms."""

    def __init__(
        self,
        k1: float = 1.5,
        b: float = 0.75,
        synonyms: Optional[dict[str, list[str]]] = None,
    ):
        self.k1 = k1
        self.b = b
        self._synonyms = synonyms if synonyms is not None else load_synonyms()
        self._docs: list[dict] = []
        self._tf: list[Counter] = []
        self._doc_lens: list[int] = []
        self._avg_dl: float = 1.0
        self._idf: dict[str, float] = {}
        self._uses_qgis_registry = False
        self._dirty = False
        self._signals_connected = False

    @property
    def total_docs(self) -> int:
        return len(self._docs)

    def build_from_docs(self, docs: list[dict]) -> int:
        """Build the BM25 index from a list of algorithm metadata dicts."""
        self._docs = list(docs)
        self._tf = []
        self._doc_lens = []
        df: Counter = Counter()

        for doc in self._docs:
            id_toks = tokenize(doc.get("id", ""))
            name_toks = tokenize(doc.get("name", ""))
            group_toks = tokenize(doc.get("group", ""))
            tags_raw = doc.get("tags", "")
            if isinstance(tags_raw, (list, tuple)):
                tags_str = " ".join(str(t) for t in tags_raw)
            else:
                tags_str = str(tags_raw)
            tag_toks = tokenize(tags_str)
            desc_toks = tokenize(doc.get("short_description", ""))

            weighted = (
                id_toks * 3
                + name_toks * 3
                + tag_toks * 2
                + group_toks * 2
                + desc_toks
            )
            counts = Counter(weighted)
            self._tf.append(counts)
            self._doc_lens.append(len(weighted))
            for term in counts.keys():
                df[term] += 1

        n_docs = len(self._docs)
        self._avg_dl = (
            sum(self._doc_lens) / n_docs if n_docs > 0 and sum(self._doc_lens) > 0 else 1.0
        )
        self._idf = {
            term: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }
        self._dirty = False
        return n_docs

    def build_from_qgis(self) -> int:
        """Index all algorithms currently registered in QgsApplication.processingRegistry()."""
        self._uses_qgis_registry = True
        reg = QgsApplication.processingRegistry()
        if reg is None:
            return self.build_from_docs([])

        if not self._signals_connected:
            try:
                reg.providerAdded.connect(self._mark_dirty)
                reg.providerRemoved.connect(self._mark_dirty)
                self._signals_connected = True
            except Exception as exc:
                logging.getLogger(__name__).debug("Failed connecting Processing registry signals: %s", exc)

        docs = []
        for alg in reg.algorithms():
            prov = alg.provider()
            docs.append(
                {
                    "id": alg.id(),
                    "name": alg.displayName(),
                    "group": alg.group() or "",
                    "provider": prov.id() if prov is not None else "",
                    "tags": list(alg.tags()) if hasattr(alg, "tags") else [],
                    "short_description": alg.shortDescription() or "",
                }
            )
        return self.build_from_docs(docs)

    def _mark_dirty(self, *_args) -> None:
        self._dirty = True

    def search(
        self, query: str, limit: int = 10, provider: Optional[str] = None
    ) -> list[dict]:
        """Search indexed algorithms with BM25 + ID/EN synonym expansion."""
        if self._dirty and self._uses_qgis_registry:
            self.build_from_qgis()

        tokens = expand_query(tokenize(query), self._synonyms)
        if not tokens or not self._docs:
            return []

        prov_filter = provider.strip().lower() if provider else None
        scored: list[tuple[float, dict]] = []

        for idx, doc in enumerate(self._docs):
            doc_prov = str(doc.get("provider", "")).lower()
            if prov_filter and doc_prov != prov_filter:
                continue

            tf_map = self._tf[idx]
            dl = self._doc_lens[idx]
            score = 0.0
            for term in tokens:
                freq = tf_map.get(term, 0)
                if freq <= 0:
                    continue
                idf = self._idf.get(term, 0.0)
                denom = freq + self.k1 * (1.0 - self.b + self.b * dl / self._avg_dl)
                score += idf * (freq * (self.k1 + 1.0)) / denom

            if score > 0.0:
                if doc_prov == "native":
                    score += 0.15
                scored.append((score, doc))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "id": doc["id"],
                "name": doc["name"],
                "group": doc.get("group", ""),
                "provider": doc.get("provider", ""),
                "score": round(score, 3),
                "short_description": doc.get("short_description", ""),
            }
            for score, doc in scored[: max(1, limit)]
        ]
