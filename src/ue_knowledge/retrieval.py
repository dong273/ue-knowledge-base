"""Query normalization, UE terminology expansion, BM25 and RRF fusion."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any

_WORD_RE = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]", re.IGNORECASE)
_BM25_RUN_RE = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+", re.IGNORECASE)
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text)
    value = _CAMEL_RE.sub(" ", value)
    value = value.replace("::", " ").replace("_", " ").replace("/", " ")
    return " ".join(value.lower().split())


def terms(text: str) -> list[str]:
    return _WORD_RE.findall(normalize(text))


def bm25_terms(text: str) -> list[str]:
    """Tokenize ASCII words and CJK adjacent 2-grams for lightweight BM25.

    Keeping ``terms()`` unchanged preserves grounding/coverage calibration
    while giving Chinese project queries phrase-level lexical recall with
    zero external tokenizer or embedding-model overhead.
    """
    output: list[str] = []
    for token in _BM25_RUN_RE.findall(normalize(text)):
        if token.isascii():
            output.append(token)
        elif len(token) == 1:
            output.append(token)
        else:
            output.extend(token[i : i + 2] for i in range(len(token) - 1))
    return output


@lru_cache(maxsize=1)
def glossary() -> tuple[dict, ...]:
    path = files("ue_knowledge").joinpath("glossary.json")
    return tuple(json.loads(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def zh_dict() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Spoken-Chinese phrase -> English concepts, grounded in corpus vocabulary."""
    path = files("ue_knowledge").joinpath("zh_dict.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    return tuple((phrase, tuple(concepts)) for phrase, concepts in data.items())


_CJK_RE = re.compile(r"[\u3400-\u9fff]")
_CJK_RUN_RE = re.compile(r"[\u3400-\u9fff]+")
MAX_EXPANSION_TERMS = 12

# English function words that carry no domain signal.  Only these are dropped
# from the grounding term set; single CJK characters are noise by the same
# rule as _query_terms in query.py.
GROUNDING_STOPWORDS = frozenset("""
a an and are as at be but by can cannot could did do does for from had has
have how i if in into is it its may me might must my no nor not of on or our
ours over should so than that the their then there these they this those to
under was we were what when where which who whom why will with would you your
again once about
""".split())


def _has_cjk(text: str) -> bool:
    return _CJK_RE.search(text) is not None


def expand_query(text: str) -> str:
    """Longest-match Chinese aliases and add canonical UE terminology.

    For CJK queries, spoken-Chinese phrases from zh_dict.json are also
    expanded into the English concepts the corpus actually uses; the total
    number of added terms is capped to avoid diluting the embedding.
    """
    normalized = normalize(text)
    additions: list[str] = []
    occupied: list[tuple[int, int]] = []
    candidates: list[tuple[str, tuple[str, ...]]] = []
    for entry in glossary():
        for alias in entry.get("aliases", []):
            candidates.append(
                (
                    normalize(alias),
                    (entry["canonical"], *entry.get("identifiers", [])),
                )
            )

    if _has_cjk(normalized):
        candidates.extend((normalize(phrase), concepts) for phrase, concepts in zh_dict())

    # Match both sources together so a long, passage-specific spoken phrase
    # wins over a shorter generic glossary alias inside the same text span.
    candidates.sort(key=lambda item: len(item[0]), reverse=True)
    for phrase, concepts in candidates:
        start = 0
        while phrase and (found := normalized.find(phrase, start)) >= 0:
            interval = (found, found + len(phrase))
            start = interval[1]
            if any(not (interval[1] <= left or interval[0] >= right) for left, right in occupied):
                continue
            occupied.append(interval)
            additions.extend(concepts)
            break

    seen: set[str] = set()
    unique: list[str] = []
    for term in additions:
        if term not in seen:
            seen.add(term)
            unique.append(term)
    return " ".join([normalized, *unique[:MAX_EXPANSION_TERMS]]).strip()


def _topic(source: str) -> str:
    topic = source.replace("\\", "/").split("/", 1)[0]
    entry = next((item for item in glossary() if item.get("topic") == topic), None)
    if entry is None:
        return topic.removeprefix("ue-")
    return " ".join(
        [topic.removeprefix("ue-"), entry["canonical"], *entry.get("aliases", []), *entry.get("identifiers", [])]
    )


def build_bm25(documents: list[dict], destination: Path) -> dict:
    """Persist a compact weighted-field BM25 index."""
    postings: dict[str, list[list[float]]] = defaultdict(list)
    records: list[dict[str, str]] = []
    lengths: list[float] = []
    for index, document in enumerate(documents):
        weighted: Counter[str] = Counter()
        weighted.update({term: count * 3 for term, count in Counter(bm25_terms(document["heading"])).items()})
        weighted.update({term: count * 2 for term, count in Counter(bm25_terms(_topic(document["source"]))).items()})
        weighted.update(Counter(bm25_terms(document["text"])))
        length = float(sum(weighted.values())) or 1.0
        lengths.append(length)
        records.append(
            {"id": document["id"], "source": document["source"], "heading": document["heading"]}
        )
        for term, frequency in weighted.items():
            postings[term].append([index, float(frequency)])
    artifact = {
        "version": 2,
        "field_weights": {"heading": 3, "topic": 2, "body": 1},
        "documents": records,
        "average_length": sum(lengths) / len(lengths) if lengths else 0.0,
        "lengths": lengths,
        "postings": postings,
    }
    destination.write_text(
        json.dumps(artifact, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return artifact


@lru_cache(maxsize=4)
def _load_bm25(path: str, modified_ns: int) -> dict:
    del modified_ns
    return json.loads(Path(path).read_text(encoding="utf-8"))


def bm25_search(path: Path, query_text: str, limit: int = 30) -> list[tuple[str, float]]:
    stat = path.stat()
    index = _load_bm25(str(path), stat.st_mtime_ns)
    query_terms = Counter(bm25_terms(query_text))
    document_count = len(index["documents"])
    average_length = index["average_length"] or 1.0
    scores: dict[int, float] = defaultdict(float)
    k1, b = 1.5, 0.75
    for term, query_frequency in query_terms.items():
        posting = index["postings"].get(term, [])
        document_frequency = len(posting)
        if not document_frequency:
            continue
        inverse_frequency = math.log(
            1.0 + (document_count - document_frequency + 0.5) / (document_frequency + 0.5)
        )
        for document_index, frequency in posting:
            document_index = int(document_index)
            length = index["lengths"][document_index]
            denominator = frequency + k1 * (1.0 - b + b * length / average_length)
            scores[document_index] += query_frequency * inverse_frequency * frequency * (k1 + 1.0) / denominator
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]
    return [(index["documents"][position]["id"], score) for position, score in ranked]


def rrf(vector_ids: list[str], lexical_ids: list[str], k: int = 60) -> list[tuple[str, float]]:
    scores: dict[str, float] = defaultdict(float)
    for ranking in (vector_ids, lexical_ids):
        for rank, document_id in enumerate(ranking, 1):
            scores[document_id] += 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def corpus_vocabulary(bm25_path: Path) -> frozenset[str]:
    """Every term any chunk of this generation was indexed under."""
    stat = bm25_path.stat()
    index = _load_bm25(str(bm25_path), stat.st_mtime_ns)
    return frozenset(index["postings"])


def write_chunks_store(documents: list[dict], destination: Path) -> None:
    """Persist chunk text and metadata for zero-model lexical retrieval."""
    payload = {
        document["id"]: {
            "id": document["id"],
            "source": document["source"],
            "heading": document["heading"],
            "type": document.get("type", "content"),
            "text": document["text"],
            "metadata": document.get("kb_metadata", {}),
        }
        for document in documents
    }
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


@lru_cache(maxsize=6)
def _load_chunks_cached(path: str, modified_ns: int) -> dict[str, dict]:
    del modified_ns
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_chunks_store(path: Path) -> dict[str, dict]:
    stat = path.stat()
    return _load_chunks_cached(str(path), stat.st_mtime_ns)


_COMPOUND_IDENTIFIER_RE = re.compile(r"\b[A-Z]{2,}[a-z]\w*")


def _concat_of_vocabulary(term: str, vocabulary: frozenset[str]) -> bool:
    """pcggraph -> pcg + graph.

    Concatenated identifiers written without a camel-case boundary arrive as
    one term even when the corpus spells the parts separately; a full
    segmentation into known vocabulary parts (each >= 3 chars, at least two
    parts) still counts as recognizable.  Only terms that appear as an
    acronym-led compound in the raw text (PCGGraph, TSoftObjectPtr) qualify:
    plain words like "perforce" must not be split into per + force.
    """
    if len(term) < 6:
        return False
    reachable = {0}
    stack = [0]
    while stack:
        position = stack.pop()
        if position == len(term):
            return True
        for end in range(len(term), position + 2, -1):
            if end == len(term) and position == 0:
                continue  # the whole term alone is not a split
            if end - position < 3:
                break  # parts must be real words, not fragments
            if term[position:end] in vocabulary and end not in reachable:
                reachable.add(end)
                stack.append(end)
    return False


def ground_query_terms(text: str, vocabulary: frozenset[str]) -> dict[str, Any]:
    """Measure how much of the *original* query the corpus could know about.

    Retrieval-side grounding (raw_score, lexical overlap) is computed on the
    expanded query, so a project-private question that happens to contain a
    UE-ish word still looks grounded.  This signal is expansion-free: the
    salient ASCII terms must exist in the corpus vocabulary (cheap plural
    fallback included), and spoken-Chinese phrases only count as recognised
    when zh_dict maps them — the same phrase list expand_query uses.

    Returns counts and ratios; interpretation lives in coverage_for_hits.
    """
    normalized = normalize(text)
    ascii_terms = [
        term
        for term in terms(normalized)
        if term.isascii() and len(term) > 1 and term not in GROUNDING_STOPWORDS
    ]
    compound_terms = {
        token.casefold() for token in _COMPOUND_IDENTIFIER_RE.findall(text)
    }
    oov_terms = [
        term
        for term in ascii_terms
        if term not in vocabulary
        and term.rstrip("s") not in vocabulary
        and not (
            term in compound_terms and _concat_of_vocabulary(term, vocabulary)
        )
    ]

    zh_matches: list[str] = []
    phrase_set: set[str] = {
        normalize(phrase)
        for phrase, _ in zh_dict()
        if len(normalize(phrase)) >= 2
    }
    for entry in glossary():
        for alias in entry.get("aliases", []):
            norm_alias = normalize(alias)
            if _has_cjk(norm_alias) and len(norm_alias) >= 2:
                phrase_set.add(norm_alias)
    phrases = sorted(phrase_set, key=len, reverse=True)
    cjk_chars = 0
    for run in _CJK_RUN_RE.findall(normalized):
        cjk_chars += len(run)
        masked = run
        for phrase in phrases:
            start = 0
            while (found := masked.find(phrase, start)) >= 0:
                zh_matches.append(phrase)
                masked = masked[:found] + " " * len(phrase) + masked[found + len(phrase):]
                start = found + len(phrase)

    return {
        "ascii_terms": len(ascii_terms),
        "ascii_oov_terms": oov_terms,
        "ascii_oov_ratio": (len(oov_terms) / len(ascii_terms)) if ascii_terms else None,
        "cjk_chars": cjk_chars,
        "zh_matches": zh_matches,
    }
