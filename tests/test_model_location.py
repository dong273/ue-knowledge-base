"""Model location resolution, identity comparison and offline enforcement.

These cover the UE_KB_MODEL override: the same index must stay usable whether
the model is loaded from the Hub cache or from a local directory, and the
offline flag must hold even when the HF stack was imported before it was set.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from fake_embedder import FakeEmbedder
from ue_knowledge import config
from ue_knowledge.build import build_index
from ue_knowledge.cli import main
from ue_knowledge.index_store import load_current


@pytest.fixture
def movement_corpus(tmp_path):
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "doc.md").write_text(
        "# Movement\n\n" + ("movement speed braking deceleration " * 30),
        encoding="utf-8",
    )
    return corpus


def test_resolve_model_precedence(monkeypatch, tmp_path):
    monkeypatch.delenv(config.MODEL_ENV, raising=False)
    assert config.resolve_model() == config.MODEL_NAME

    monkeypatch.setenv(config.MODEL_ENV, str(tmp_path))
    assert config.resolve_model() == str(tmp_path)

    explicit = str(tmp_path / "explicit")
    assert config.resolve_model(explicit) == explicit


def test_resolve_model_keeps_caller_default(monkeypatch):
    monkeypatch.delenv(config.MODEL_ENV, raising=False)
    assert config.resolve_model(default="BAAI/bge-small-zh-v1.5") == "BAAI/bge-small-zh-v1.5"


def test_model_identity_keeps_hub_id():
    assert config.model_identity("BAAI/bge-small-en-v1.5") == "BAAI/bge-small-en-v1.5"


def test_model_identity_maps_cache_snapshot_to_hub_id(tmp_path):
    snapshot = tmp_path / "models--BAAI--bge-small-en-v1.5" / "snapshots" / "deadbeef"
    snapshot.mkdir(parents=True)

    assert config.model_identity(str(snapshot)) == "BAAI/bge-small-en-v1.5"
    assert config.model_identity(str(snapshot.parents[1])) == "BAAI/bge-small-en-v1.5"


def test_model_identity_falls_back_to_directory_name(tmp_path):
    model_dir = tmp_path / "local-model"
    model_dir.mkdir()
    assert config.model_identity(str(model_dir)) == "local-model"


def test_is_local_model(tmp_path):
    assert config.is_local_model(str(tmp_path)) is True
    assert config.is_local_model(str(tmp_path / "missing")) is False
    assert config.is_local_model("BAAI/bge-small-en-v1.5") is False


def test_force_offline_patches_already_imported_constants(monkeypatch):
    hub_constants = pytest.importorskip("huggingface_hub.constants")
    transformers_hub = pytest.importorskip("transformers.utils.hub")
    # Import order, not the env var, is what freezes these flags in practice.
    monkeypatch.setattr(hub_constants, "HF_HUB_OFFLINE", False)
    monkeypatch.setattr(transformers_hub, "_is_offline_mode", False)
    monkeypatch.setenv("HF_HUB_OFFLINE", "0")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "0")

    config.force_offline()

    assert hub_constants.HF_HUB_OFFLINE is True
    assert transformers_hub._is_offline_mode is True
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert os.environ["TRANSFORMERS_OFFLINE"] == "1"


def test_build_from_local_snapshot_records_canonical_model(movement_corpus, tmp_path):
    snapshot = tmp_path / "models--BAAI--bge-small-en-v1.5" / "snapshots" / "deadbeef"
    snapshot.mkdir(parents=True)
    db = tmp_path / "db"

    build_index(
        source_dir=movement_corpus,
        chroma_dir=db,
        model_name=str(snapshot),
        embedder=FakeEmbedder(),
    )

    manifest = json.loads(
        (load_current(db) / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["embedding"]["model"] == "BAAI/bge-small-en-v1.5"


def test_info_accepts_local_snapshot_for_hub_built_index(
    movement_corpus, tmp_path, capsys
):
    db = tmp_path / "db"
    build_index(
        source_dir=movement_corpus,
        chroma_dir=db,
        model_name=config.MODEL_NAME,
        embedder=FakeEmbedder(),
    )
    snapshot = tmp_path / "models--BAAI--bge-small-en-v1.5" / "snapshots" / "deadbeef"
    snapshot.mkdir(parents=True)

    rc = main(["info", "--db", str(db), "--model", str(snapshot), "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["model_matches"] is True


def test_info_rejects_unrelated_local_directory(movement_corpus, tmp_path, capsys):
    db = tmp_path / "db"
    build_index(
        source_dir=movement_corpus,
        chroma_dir=db,
        model_name=config.MODEL_NAME,
        embedder=FakeEmbedder(),
    )
    other = tmp_path / "another-model"
    other.mkdir()

    rc = main(["info", "--db", str(db), "--model", str(other), "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["model_matches"] is False


def test_ue_kb_model_env_drives_cli_identity(movement_corpus, tmp_path, capsys, monkeypatch):
    db = tmp_path / "db"
    snapshot = tmp_path / "models--BAAI--bge-small-en-v1.5" / "snapshots" / "deadbeef"
    snapshot.mkdir(parents=True)
    build_index(
        source_dir=movement_corpus,
        chroma_dir=db,
        model_name=config.MODEL_NAME,
        embedder=FakeEmbedder(),
    )
    monkeypatch.setenv(config.MODEL_ENV, str(snapshot))

    rc = main(["info", "--db", str(db), "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert rc == 0
    assert payload["model_matches"] is True
