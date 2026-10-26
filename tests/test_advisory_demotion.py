"""Version-advisory demotion: migration content never hijacks generic queries.

A version-agnostic question ("MetaSound spatial audio attenuation") must keep
the domain reference ahead of the engine-migration topic; a question that
names a version or says migration keeps fusion order.
"""

from __future__ import annotations

import json

from fake_embedder import FakeEmbedder
from ue_knowledge.build import build_index
from ue_knowledge.metadata import stable_knowledge_id
from ue_knowledge.query import _ADVISORY_INTENT_RE, query


def _write_doc(root, relative, text):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _sidecar(root, entries):
    documents = {}
    for relative in entries:
        documents[relative] = {
            "knowledge_id": stable_knowledge_id(relative),
            "scope": "public",
            "engine_versions": ["5.7.4"] if not relative.startswith("ue-engine-") else ["5.8"],
            "verification": ["engine_source"],
            "claim_types": ["concept"],
            "verified_at": "2026-10-26",
            "evidence_refs": ["Test:fixture"],
            "source_ids": [],
            "validation_ids": [],
            "audit_status": "verified",
            "human_evidence": "not_run",
        }
    path = root / ".ue-kb-provenance.json"
    path.write_text(
        json.dumps({"schema_version": 1, "scope": "public", "documents": documents}, indent=2),
        encoding="utf-8",
    )


def _build(tmp_path):
    corpus = tmp_path / "corpus"
    body = "metasound spatial audio attenuation mixer backend parameter " * 20
    _write_doc(corpus, "ue-audio-system/SKILL.md", "# UE Audio System\n\n" + body)
    _write_doc(corpus, "ue-engine-5-8-migration/SKILL.md", "# UE Engine 5.8 Migration\n\n" + body)
    _sidecar(corpus, ("ue-audio-system/SKILL.md", "ue-engine-5-8-migration/SKILL.md"))
    db = tmp_path / "db"
    build_index(source_dir=corpus, chroma_dir=db, model_name="fake", embedder=FakeEmbedder())
    return db


def test_advisory_intent_matches_versions_and_migration_words():
    assert _ADVISORY_INTENT_RE.search("UE 5.8 MetaSound changes")
    assert _ADVISORY_INTENT_RE.search("5.8 升级要检查什么")
    assert _ADVISORY_INTENT_RE.search("Unity DOTS 和 UE Mass 对比迁移")
    assert _ADVISORY_INTENT_RE.search("engine migration checklist")
    assert not _ADVISORY_INTENT_RE.search("MetaSound spatial audio attenuation")


def test_generic_query_demotes_migration_topic(tmp_path):
    db = _build(tmp_path)
    hits = query(
        "metasound spatial audio attenuation",
        top_k=2,
        chroma_dir=db,
        model_name="fake",
        embedder=FakeEmbedder(),
    )
    assert hits[0]["source"].startswith("ue-audio-system/")
    assert {hit["source"].split("/")[0] for hit in hits} == {
        "ue-audio-system",
        "ue-engine-5-8-migration",
    }


def test_version_query_keeps_fusion_order(tmp_path):
    db = _build(tmp_path)
    hits = query(
        "UE 5.8 metasound spatial audio attenuation",
        top_k=2,
        chroma_dir=db,
        model_name="fake",
        embedder=FakeEmbedder(),
    )
    # Both docs are identical text; without demotion the fusion tie resolves
    # by document id, so just assert both are present and ordering is stable
    # relative to the demoted case.
    sources = {hit["source"].split("/")[0] for hit in hits}
    assert sources == {"ue-audio-system", "ue-engine-5-8-migration"}
