"""Vector and bilingual hybrid retrieval against a schema-v3 index."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import config
from .build import _embedding_dimension, _model_revision
from .index_store import IndexSchemaMismatch, load_current, read_manifest
from .metadata import decode_metadata
from .retrieval import (
    bm25_search,
    bm25_terms,
    corpus_vocabulary,
    expand_query,
    ground_query_terms,
    load_chunks_store,
    rrf,
    terms,
)


@lru_cache(maxsize=2)
def _cached_model(model_name: str, offline: bool):
    """Load the SentenceTransformer once per (model, offline) per process.

    The Python API path calls query() repeatedly; without the cache every
    call pays the full model load. CLI one-shot processes are unaffected,
    and callers that pass their own ``embedder`` bypass this entirely.
    Location resolution and offline enforcement live in config.load_model.
    """
    return config.load_model(model_name, offline=offline)


def _model(model_name: str, offline: bool, embedder):
    if embedder is not None:
        return embedder
    return _cached_model(model_name, offline)


def _check_identity(manifest: dict, model_name: str, model) -> None:
    expected = manifest["embedding"]
    actual_dimension = _embedding_dimension(model)
    actual_revision = _model_revision(model)
    identity = config.model_identity(model_name)
    # A local model directory carries no Hub commit hash, so the revision is
    # only comparable when the loaded model actually exposes one.
    revision_mismatch = (
        bool(expected.get("revision"))
        and actual_revision is not None
        and expected.get("revision") != actual_revision
    )
    if (
        expected.get("model") != identity
        or expected.get("dimension") != actual_dimension
        or revision_mismatch
    ):
        raise IndexSchemaMismatch(
            "索引与当前 embedding 配置不匹配: "
            f"index={expected.get('model')}:{expected.get('dimension')}, "
            f"runtime={identity}:{actual_dimension}:{actual_revision}"
        )


def _vector_results(collection, model, text: str, count: int) -> list[dict]:
    with_embeddings = model.encode([text], normalize_embeddings=True)[0]
    raw = collection.query(
        query_embeddings=[with_embeddings.tolist()],
        n_results=count,
        include=["documents", "metadatas", "distances"],
    )
    ids = raw.get("ids") or [[]]
    documents = raw.get("documents") or [[]]
    metadata = raw.get("metadatas") or [[]]
    distances = raw.get("distances") or [[]]
    return [
        {
            "id": identifier,
            **decode_metadata(meta),
            "score": max(0.0, min(1.0, 1.0 - float(distance))),
            "vector_score": max(0.0, min(1.0, 1.0 - float(distance))),
            "lexical_match": None,
            "text": document,
        }
        for identifier, document, meta, distance in zip(
            ids[0], documents[0], metadata[0], distances[0]
        )
    ]


def _query_terms(text: str) -> set[str]:
    """Keep meaningful lexical terms; single CJK characters are noise."""
    return {term for term in terms(text) if len(term) > 1}


def _attach_lexical_evidence(
    hit: dict[str, Any],
    query_terms: set[str],
    *,
    use_bm25_terms: bool = False,
) -> None:
    tokenize = bm25_terms if use_bm25_terms else terms
    document_terms = set(
        tokenize(" ".join(str(hit.get(key, "")) for key in ("source", "heading", "text")))
    )
    matched = sorted(query_terms & document_terms)
    hit["lexical_terms"] = matched
    hit["lexical_overlap"] = len(matched)
    hit["query_term_count"] = len(query_terms)


_EXPLICIT_IDENTIFIER = re.compile(r"\b[A-Z][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*\b")
# A query mentioning a version or migration intent is asking for advisory
# content; only version-agnostic questions demote it.
_ADVISORY_INTENT_RE = re.compile(
    r"\b(?:ue\s*)?5\.\d+\b|\bengine\s+5\.\d+|迁移|升级|\bmigration\b|\bupgrade\b",
    re.IGNORECASE,
)
# Topics whose content is version-advisory: useful answers, but they should
# not displace the domain reference for a version-agnostic question.
_ADVISORY_TOPIC_PREFIXES = ("ue-engine-",)


def _topic_of(hit: dict[str, Any]) -> str:
    source = str(hit.get("source", "")).replace("\\", "/")
    return source.split("/", 1)[0]


def _rerank_exact_identifiers(
    fused: list[tuple[str, float]],
    hits: dict[str, dict[str, Any]],
    query_text: str,
    k: int = 60,
) -> list[tuple[str, float]]:
    """Reward chunks that ground every explicit UE identifier in the query.

    Rank-only RRF can let a broadly similar vector hit outrank a decisive
    lexical hit.  The bounded bonus equals one first-place RRF contribution
    and applies only when the chunk itself (not topic expansion or its source
    path) contains every CamelCase/all-caps identifier from the original
    query.
    """
    identifiers = tuple(dict.fromkeys(_EXPLICIT_IDENTIFIER.findall(query_text)))
    if not identifiers:
        return fused

    def grounds_all_identifiers(document_id: str) -> bool:
        hit = hits.get(document_id, {})
        document = " ".join(str(hit.get(key, "")) for key in ("heading", "text"))
        return all(
            re.search(
                rf"(?<![A-Za-z0-9_]){re.escape(identifier)}(?![A-Za-z0-9_])",
                document,
                flags=re.IGNORECASE,
            )
            for identifier in identifiers
        )

    bonus = 1.0 / (k + 1)
    reranked = [
        (document_id, score + bonus if grounds_all_identifiers(document_id) else score)
        for document_id, score in fused
    ]
    return sorted(reranked, key=lambda item: (-item[1], item[0]))


def _query_lexical(
    query_text: str,
    *,
    top_k: int,
    root: Path,
    generation: Path,
    manifest: dict,
    demote_frontmatter: bool,
    include_metadata: bool,
    engine_version: str | None,
) -> list[dict]:
    chunks_path = generation / "chunks.json"
    if not chunks_path.is_file():
        raise FileNotFoundError(
            f"lexical chunk store missing: {chunks_path} (rebuild with: ue-kb build --force)"
        )
    scope = manifest.get("scope", "public")
    chunks = load_chunks_store(chunks_path)
    expanded = expand_query(query_text)
    search_text = f"{query_text} {expanded}" if scope == "project" else expanded
    lexical = bm25_search(generation / "bm25.json", search_text, limit=30)
    if not lexical:
        return []

    use_bm25_overlap = scope == "project"
    query_terms = (
        {term for term in bm25_terms(query_text) if len(term) > 1}
        if use_bm25_overlap
        else _query_terms(expanded)
    )
    by_id: dict[str, dict[str, Any]] = {}
    scored: list[tuple[str, float]] = []
    for rank, (identifier, bm25_score) in enumerate(lexical, 1):
        chunk = chunks.get(identifier)
        if chunk is None:
            continue
        meta = chunk.get("metadata") or {}
        hit = {
            "id": identifier,
            "source": chunk.get("source", "?"),
            "heading": chunk.get("heading", "?"),
            "type": chunk.get("type", "content"),
            "score": 0.0,
            "vector_score": 0.0,
            "lexical_match": True,
            "bm25_score": float(bm25_score),
            "text": chunk.get("text", ""),
            **decode_metadata(meta),
        }
        _attach_lexical_evidence(hit, query_terms, use_bm25_terms=use_bm25_overlap)
        by_id[identifier] = hit
        # Map BM25 rank into the same calibrated range as RRF so coverage thresholds stay aligned.
        calibrated = (2.0 / (60 + rank)) * min(1.0, float(bm25_score) / 8.0)
        scored.append((identifier, calibrated))

    if not scored:
        return []
    fused = _rerank_exact_identifiers(scored, by_id, query_text)
    if not _ADVISORY_INTENT_RE.search(query_text):
        fused = sorted(
            fused,
            key=lambda item: _topic_of(by_id.get(item[0], {})).startswith(_ADVISORY_TOPIC_PREFIXES),
        )
    if demote_frontmatter:
        fused = sorted(
            fused,
            key=lambda item: by_id.get(item[0], {}).get("type") == "frontmatter",
        )
    maximum = fused[0][1] if fused else 1.0
    output: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for identifier, fused_score in fused:
        hit = by_id[identifier]
        key = (hit["source"], hit["heading"])
        if key in seen:
            continue
        seen.add(key)
        result = {
            "source": hit["source"],
            "heading": hit["heading"],
            "type": hit.get("type", "content"),
            "score": round(fused_score / maximum, 4) if maximum else 0.0,
            "raw_score": round(fused_score, 4),
            "rank": len(output) + 1,
            "text": hit["text"],
        }
        if include_metadata:
            result.update(_metadata_output(hit, engine_version))
        output.append(result)
        if len(output) == top_k:
            break
    return output


def query(
    query_text: str,
    top_k: int = 5,
    chroma_dir: Path | None = None,
    model_name: str | None = None,
    offline: bool = True,
    embedder=None,
    profile: str = "hybrid",
    demote_frontmatter: bool = False,
    include_metadata: bool = False,
    engine_version: str | None = None,
) -> list[dict]:
    """Search the knowledge base and preserve the 0.4 result structure."""
    if profile not in {"hybrid", "vector", "lexical"}:
        raise ValueError("profile must be 'hybrid', 'vector', or 'lexical'")
    if top_k <= 0:
        return []
    root = Path(chroma_dir) if chroma_dir is not None else config.chroma_dir()
    config.check_ascii_path(root, "索引")
    generation = load_current(root)
    manifest = read_manifest(generation)

    if profile == "lexical":
        return _query_lexical(
            query_text,
            top_k=top_k,
            root=root,
            generation=generation,
            manifest=manifest,
            demote_frontmatter=demote_frontmatter,
            include_metadata=include_metadata,
            engine_version=engine_version,
        )

    selected_model = config.resolve_model(model_name)
    model = _model(selected_model, offline, embedder)
    _check_identity(manifest, selected_model, model)

    import chromadb

    client = chromadb.PersistentClient(
        path=str(generation / "chroma"), settings=config.chroma_settings()
    )
    collection = client.get_collection(config.COLLECTION_NAME)
    candidate_count = min(30 if profile == "hybrid" else top_k, collection.count())
    if not candidate_count:
        return []

    vector_text = expand_query(query_text) if profile == "hybrid" else query_text
    query_terms = _query_terms(vector_text)
    vector = _vector_results(collection, model, vector_text, candidate_count)
    for hit in vector:
        _attach_lexical_evidence(hit, query_terms)
    if profile == "vector":
        results = []
        for index, hit in enumerate(vector[:top_k]):
            result = {
                "source": hit["source"],
                "heading": hit["heading"],
                "type": hit.get("type", "content"),
                "score": hit["score"],
                "raw_score": hit["score"],
                "rank": index + 1,
                "text": hit["text"],
            }
            if include_metadata:
                result.update(_metadata_output(hit, engine_version))
            results.append(result)
        return results

    lexical = bm25_search(generation / "bm25.json", vector_text, limit=30)
    lexical_ids = {identifier for identifier, _ in lexical}
    for hit in vector:
        hit["lexical_match"] = hit["id"] in lexical_ids
    fused = rrf([hit["id"] for hit in vector], [identifier for identifier, _ in lexical])
    by_id = {hit["id"]: hit for hit in vector}
    missing = [identifier for identifier, _ in fused if identifier not in by_id]
    if missing:
        stored = collection.get(ids=missing, include=["documents", "metadatas"])
        for identifier, document, meta in zip(
            stored["ids"], stored["documents"], stored["metadatas"]
        ):
            by_id[identifier] = {
                "id": identifier,
                "source": meta.get("source", "?"),
                "heading": meta.get("heading", "?"),
                "type": meta.get("type") or "content",
                "score": 0.0,
                "vector_score": 0.0,
                "lexical_match": True,
                "text": document,
                **decode_metadata(meta),
            }
            _attach_lexical_evidence(by_id[identifier], query_terms)
    fused = _rerank_exact_identifiers(fused, by_id, query_text)
    # Advisory (version-migration) content must not outrank the domain
    # reference for a version-agnostic question: "MetaSound attenuation" is
    # about audio, not about migrating to 5.8. A query that names a version
    # or says migration/升级 keeps fusion order; the sort is stable.
    if not _ADVISORY_INTENT_RE.search(query_text):
        fused = sorted(
            fused,
            key=lambda item: _topic_of(by_id.get(item[0], {})).startswith(_ADVISORY_TOPIC_PREFIXES),
        )
    if demote_frontmatter:
        # Presentation-level only: fusion scores stay untouched, but content
        # chunks are listed before topic-summary (frontmatter) chunks. The
        # sort is stable, so fused order survives within each group.
        fused = sorted(
            fused,
            key=lambda item: by_id.get(item[0], {}).get("type") == "frontmatter",
        )
    maximum = fused[0][1] if fused else 1.0
    output: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for identifier, fused_score in fused:
        hit = by_id.get(identifier)
        if hit is None:
            continue
        key = (hit["source"], hit["heading"])
        if key in seen:
            continue
        seen.add(key)
        result = {
            "source": hit["source"],
            "heading": hit["heading"],
            "type": hit.get("type", "content"),
            # score is display-relative: the top hit of this query is
            # always 1.0. raw_score is the RRF fusion value, comparable
            # ACROSS queries — use it for coverage/confidence decisions
            # (see docs/agent-integration.md for calibrated ranges).
            "score": round(fused_score / maximum, 4),
            "raw_score": round(fused_score, 4),
            "rank": len(output) + 1,
            "text": hit["text"],
        }
        if include_metadata:
            result.update(_metadata_output(hit, engine_version))
        output.append(result)
        if len(output) == top_k:
            break
    return output


def _version_matches(entry: str, requested: str) -> bool:
    """Prefix-aware engine version comparison: 5.7 covers 5.7.4 and vice versa."""
    left = str(entry).strip().lower().lstrip("v")
    right = str(requested).strip().lower().lstrip("v")
    if not left or not right:
        return False
    return left == right or left.startswith(f"{right}.") or right.startswith(f"{left}.")


def _metadata_output(hit: dict[str, Any], engine_version: str | None = None) -> dict[str, Any]:
    """Expose provenance only through the opt-in envelope/federation paths."""
    output = {
        "knowledge_id": hit.get("knowledge_id"),
        "scope": hit.get("scope", "public"),
        "engine_versions": list(hit.get("engine_versions", [])),
        "verification": list(hit.get("verification", [])),
        "claim_types": list(hit.get("claim_types", [])),
        "verified_at": hit.get("verified_at"),
        "evidence_refs": list(hit.get("evidence_refs", [])),
        "source_ids": list(hit.get("source_ids", [])),
        "validation_ids": list(hit.get("validation_ids", [])),
        "audit_status": hit.get("audit_status", "pending"),
        "human_evidence": hit.get("human_evidence", "not_run"),
        "vector_score": round(float(hit.get("vector_score", 0.0)), 4),
        "lexical_match": hit.get("lexical_match"),
        "lexical_terms": list(hit.get("lexical_terms", [])),
        "lexical_overlap": int(hit.get("lexical_overlap", 0)),
        "query_term_count": int(hit.get("query_term_count", 0)),
    }
    if engine_version is not None:
        # Never let an older version's verification pose as evidence for a
        # newer one: the agent must re-check unverified APIs itself.
        output["engine_version_status"] = (
            "verified"
            if any(
                _version_matches(version, engine_version)
                for version in hit.get("engine_versions", [])
            )
            else "unverified_for_requested"
        )
    return output


_PROJECT_PRIVATE_RE = re.compile(
    r"我的(?:项目|工程|关卡|地图|存档|仓库)"
    r"|我们的(?:项目|工程|关卡|存档)"
    r"|本项目|本工程"
    r"|my\s+(?:project|game|level|map|save|repo)"
    r"|our\s+(?:project|game|level|map|save|repo)",
    re.IGNORECASE,
)

# Calibration: see tests/data/coverage_queries.json (tune split) — the
# thresholds keep every natural spoken-Chinese golden query retrievable while
# refusing fully unrecognised questions. Held-out results live in
# tests/data/coverage_heldout.json and were labelled before evaluation.
_OUT_OF_CORPUS_OOV_RATIO = 0.5
_OUT_OF_CORPUS_MIN_CJK_CHARS = 8


def _out_of_corpus(grounding: dict[str, Any]) -> bool:
    """Generic out-of-corpus signal; never keyed to specific queries."""
    ratio = grounding.get("ascii_oov_ratio")
    ascii_oov_terms = bool(grounding.get("ascii_oov_terms"))
    unrecognized_cjk = (
        grounding.get("ascii_terms", 0) == 0
        and grounding.get("cjk_chars", 0) >= _OUT_OF_CORPUS_MIN_CJK_CHARS
        and not grounding.get("zh_matches")
    )
    return (ratio is not None and ratio >= _OUT_OF_CORPUS_OOV_RATIO and ascii_oov_terms) or unrecognized_cjk


def coverage_for_hits(
    hits: list[dict[str, Any]],
    query_text: str | None = None,
    scope: str = "public",
    grounding: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Classify coverage without treating display-relative ``score`` as confidence.

    Refusals come from generic signals, never from specific queries:

    - ``project_private_question`` — possessive framing around a project
      artifact (my project / our save file / the same phrasing in any language)
      answer by construction.
    - ``out_of_corpus_terms`` — the query's own salient terms are mostly
      absent from the corpus vocabulary (grounding from
      ``retrieval.ground_query_terms``), or a long pure-CJK question where
      not a single spoken-Chinese phrase is recognised.

    Both only apply to ``scope="public"``: a project index may legitimately
    hold the very facts a public index must refuse.
    """
    raw_scores = [float(hit.get("raw_score", 0.0)) for hit in hits]
    maximum = max(raw_scores, default=0.0)
    lexical_match = any(hit.get("lexical_match") is True for hit in hits)
    max_overlap = max((int(hit.get("lexical_overlap", 0)) for hit in hits), default=0)
    query_term_count = max((int(hit.get("query_term_count", 0)) for hit in hits), default=0)
    project_private = bool(
        query_text and scope == "public" and _PROJECT_PRIVATE_RE.search(query_text)
    )
    out_of_corpus = scope == "public" and grounding is not None and _out_of_corpus(grounding)
    weak_lexical_grounding = query_term_count > 0 and max_overlap < min(2, query_term_count)
    if project_private:
        status = "none"
        reason = "project_private_question"
    elif out_of_corpus:
        status = "none"
        reason = "out_of_corpus_terms"
    elif (
        not hits
        or maximum < 0.012
        or (not lexical_match and maximum < 0.025)
        or (weak_lexical_grounding and maximum < 0.032)
    ):
        status = "none"
        reason = "insufficient_grounding"
    elif maximum < 0.025 or not lexical_match or weak_lexical_grounding:
        status = "weak"
        reason = "weak_grounding"
    else:
        status = "supported"
        reason = "lexically_grounded"
    coverage = {
        "status": status,
        "reason": reason,
        "max_raw_score": round(maximum, 4),
        "max_lexical_overlap": max_overlap,
        "query_term_count": query_term_count,
    }
    if grounding is not None:
        coverage["grounding"] = {
            "ascii_terms": grounding["ascii_terms"],
            "ascii_oov_terms": grounding["ascii_oov_terms"],
            "ascii_oov_ratio": grounding["ascii_oov_ratio"],
            "cjk_chars": grounding["cjk_chars"],
            "zh_matches": grounding["zh_matches"],
        }
    return coverage


def query_envelope(
    query_text: str,
    top_k: int = 5,
    chroma_dir: Path | None = None,
    model_name: str | None = None,
    offline: bool = True,
    embedder=None,
    profile: str = "hybrid",
    demote_frontmatter: bool = False,
    engine_version: str | None = None,
) -> dict[str, Any]:
    """Return a versioned, provenance-aware query response."""
    hits = query(
        query_text,
        top_k=top_k,
        chroma_dir=chroma_dir,
        model_name=model_name,
        offline=offline,
        embedder=embedder,
        profile=profile,
        demote_frontmatter=demote_frontmatter,
        include_metadata=True,
        engine_version=engine_version,
    )
    root = Path(chroma_dir) if chroma_dir is not None else config.chroma_dir()
    scope = hits[0].get("scope", "public") if hits else "public"
    grounding = None
    try:
        generation = load_current(root)
        scope = read_manifest(generation).get("scope", scope)
        grounding = ground_query_terms(
            query_text, corpus_vocabulary(generation / "bm25.json")
        )
    except (FileNotFoundError, IndexSchemaMismatch):
        pass
    coverage = coverage_for_hits(hits, query_text=query_text, scope=scope, grounding=grounding)
    # A no-coverage envelope is an explicit refusal.  The legacy query API
    # remains unchanged, but the opt-in envelope must not hand an agent a
    # plausible-looking fallback answer after declaring the corpus unsupported.
    visible_hits = [] if coverage["status"] == "none" else hits
    envelope: dict[str, Any] = {
        "schema_version": 1,
        "query": query_text,
        "scope": scope,
        "coverage": coverage,
        "hits": visible_hits,
    }
    if engine_version:
        verified = sum(
            hit.get("engine_version_status") == "verified" for hit in visible_hits
        )
        envelope["engine_version"] = {
            "requested": engine_version,
            "verified_hits": verified,
            "total_hits": len(visible_hits),
        }
        if visible_hits and verified == 0:
            # Do not silently let a corpus verified on 5.7.4 pose as evidence
            # for 5.8: say it out loud so the agent re-checks before relying.
            envelope["engine_version"]["warning"] = (
                f"No retrieved knowledge is verified for UE {engine_version}; "
                "hits were verified on other engine versions. Re-check the "
                "APIs against the requested version before implementing."
            )
    return envelope


def format_results(results: list[dict], query_text: str) -> str:
    if not results:
        return "没有找到相关结果。"
    lines = [f"🔍 UE 知识库检索：{query_text}", ""]
    for index, result in enumerate(results, 1):
        lines.append(
            f"[{index}] {result['source']} › {result['heading']} "
            f"(匹配度: {result['score']:.1%})"
        )
        lines.append(f"    {result['text'][:200].replace(chr(10), ' ')}...")
        lines.append("")
    return "\n".join(lines)
