"""Engine-version-aware retrieval: per-hit verification status and warnings."""

from __future__ import annotations

import json

from fake_embedder import FakeEmbedder
from ue_knowledge.build import build_index
from ue_knowledge.metadata import stable_knowledge_id
from ue_knowledge.query import _version_matches, query_envelope


def _write_doc(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sidecar(root, relative, engine_versions):
    entry = {
        "knowledge_id": stable_knowledge_id(relative),
        "scope": "public",
        "engine_versions": engine_versions,
        "verification": ["engine_source"],
        "claim_types": ["concept"],
        "verified_at": "2026-08-23",
        "evidence_refs": ["EngineSource:validated-symbol"],
        "source_ids": [],
        "validation_ids": [],
        "audit_status": "verified",
        "human_evidence": "not_run",
    }
    path = root / ".ue-kb-provenance.json"
    path.write_text(
        json.dumps(
            {"schema_version": 1, "scope": "public", "documents": {relative: entry}},
            indent=2,
        ),
        encoding="utf-8",
    )


def _build(tmp_path, engine_versions):
    corpus = tmp_path / "corpus"
    relative = "ue-topic/doc.md"
    _write_doc(corpus, relative, "# Topic\n\n" + ("engine source pattern " * 30))
    _sidecar(corpus, relative, engine_versions)
    db = tmp_path / "db"
    build_index(
        source_dir=corpus, chroma_dir=db, model_name="fake", embedder=FakeEmbedder()
    )
    return db


def test_version_matches_prefix_semantics():
    assert _version_matches("5.7.4", "5.7")
    assert _version_matches("5.7", "5.7.4")
    assert _version_matches("5.7.4", "5.7.4")
    assert not _version_matches("5.7.4", "5.8")
    assert not _version_matches("5.7.4", "57")


def test_hits_marked_verified_for_requested_version(tmp_path):
    db = _build(tmp_path, ["5.7.4"])
    envelope = query_envelope(
        "engine source pattern",
        chroma_dir=db,
        model_name="fake",
        embedder=FakeEmbedder(),
        engine_version="5.7",
    )
    assert envelope["coverage"]["status"] == "supported"
    assert all(
        hit["engine_version_status"] == "verified" for hit in envelope["hits"]
    )
    assert envelope["engine_version"]["verified_hits"] == len(envelope["hits"])
    assert "warning" not in envelope["engine_version"]


def test_hits_marked_unverified_and_warned_for_other_version(tmp_path):
    db = _build(tmp_path, ["5.7.4"])
    envelope = query_envelope(
        "engine source pattern",
        chroma_dir=db,
        model_name="fake",
        embedder=FakeEmbedder(),
        engine_version="5.8",
    )
    assert envelope["coverage"]["status"] == "supported"
    assert all(
        hit["engine_version_status"] == "unverified_for_requested"
        for hit in envelope["hits"]
    )
    block = envelope["engine_version"]
    assert block["verified_hits"] == 0
    assert block["total_hits"] == len(envelope["hits"])
    assert "UE 5.8" in block["warning"]
    assert "Re-check" in block["warning"]


def test_no_engine_version_leaves_schema_unchanged(tmp_path):
    db = _build(tmp_path, ["5.7.4"])
    envelope = query_envelope(
        "engine source pattern",
        chroma_dir=db,
        model_name="fake",
        embedder=FakeEmbedder(),
    )
    assert "engine_version" not in envelope
    assert all("engine_version_status" not in hit for hit in envelope["hits"])
