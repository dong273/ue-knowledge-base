"""Agent skill packaging: bundled template, install targets, client config, verify."""

from __future__ import annotations

import json

from ue_knowledge.cli import main
from ue_knowledge.skill_install import (
    client_config,
    install_skill,
    load_manifest,
    preflight,
    read_skill,
    verify,
    write_client_config,
)


def test_bundled_skill_and_manifest_ship_with_the_package():
    manifest = load_manifest()
    skill = read_skill()
    assert manifest["name"] == "ue-knowledge-base"
    assert manifest["skill_version"]
    assert manifest["checks"].keys() == {"install", "mcp", "agent_call"}
    assert "ue_kb_query" in manifest["tools"]
    assert skill.startswith("---\nname: ue-knowledge-base\n")
    assert "ue-kb skill verify" in skill


def test_preflight_reports_the_install_state():
    state = preflight()
    assert state["ok"] is True
    assert state["python_ok"] is True
    assert state["manifest_ok"] is True
    assert state["skill_readable"] is True
    assert state["package"]


def test_install_skill_writes_codex_project_layout(tmp_path):
    result = install_skill("codex", scope="project", root=tmp_path)
    assert result["status"] == "written"
    target = tmp_path / ".agents/skills/ue-knowledge-base/SKILL.md"
    assert target.is_file()
    assert target.read_text(encoding="utf-8") == read_skill()
    assert (target.parent / "manifest.json").is_file()
    # Second run is a no-op, not a rewrite.
    again = install_skill("codex", scope="project", root=tmp_path)
    assert again["status"] == "unchanged"


def test_install_skill_writes_claude_project_layout(tmp_path):
    result = install_skill("claude-code", scope="project", root=tmp_path)
    assert result["status"] == "written"
    assert (tmp_path / ".claude/skills/ue-knowledge-base/SKILL.md").is_file()


def test_install_refuses_to_overwrite_and_honours_force(tmp_path):
    target = tmp_path / "skills"
    install_skill("generic", directory=str(target))
    (target / "SKILL.md").write_text("custom", encoding="utf-8")
    refused = install_skill("generic", directory=str(target))
    assert refused["status"] == "refused"
    assert (target / "SKILL.md").read_text(encoding="utf-8") == "custom"
    forced = install_skill("generic", directory=str(target), force=True)
    assert forced["status"] == "written"


def test_client_config_json_is_merge_safe(tmp_path):
    described = client_config("claude-code", root=tmp_path)
    assert described["format"] == "json"
    assert described["desired"] == {"command": "ue-kb", "args": ["serve"]}
    dry = write_client_config("claude-code", root=tmp_path, wire=False)
    assert dry["status"] == "dry_run_missing"
    assert not (tmp_path / ".mcp.json").exists()

    written = write_client_config("claude-code", root=tmp_path, wire=True)
    assert written["status"] == "written"
    payload = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    assert payload["mcpServers"]["ue_kb"] == {"command": "ue-kb", "args": ["serve"]}

    again = write_client_config("claude-code", root=tmp_path, wire=True)
    assert again["status"] == "written"
    assert again["previous_status"] == "unchanged"


def test_client_config_preserves_other_keys_and_detects_conflict(tmp_path):
    path = tmp_path / ".cursor/mcp.json"
    path.parent.mkdir(parents=True)
    original = {
        "mcpServers": {
            "other": {"command": "other-server", "args": []},
            "ue_kb": {"command": "somewhere-else", "args": ["serve"]},
        },
        "unrelated": True,
    }
    path.write_text(json.dumps(original), encoding="utf-8")

    conflict = write_client_config("cursor", root=tmp_path, wire=True)
    assert conflict["status"] == "conflict"
    assert json.loads(path.read_text(encoding="utf-8")) == original

    forced = write_client_config("cursor", root=tmp_path, wire=True, force=True)
    assert forced["status"] == "written"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["unrelated"] is True
    assert payload["mcpServers"]["other"] == original["mcpServers"]["other"]
    assert payload["mcpServers"]["ue_kb"] == {"command": "ue-kb", "args": ["serve"]}


def test_client_config_toml_is_merge_safe(tmp_path):
    path = tmp_path / ".codex/config.toml"
    path.parent.mkdir(parents=True)
    path.write_text('[mcp_servers.other]\ncommand = "x"\n', encoding="utf-8")

    written = write_client_config("codex", root=tmp_path, wire=True)
    assert written["status"] == "written"
    text = path.read_text(encoding="utf-8")
    assert "[mcp_servers.other]" in text
    assert "[mcp_servers.ue_kb]" in text
    assert 'command = "ue-kb"' in text

    again = write_client_config("codex", root=tmp_path, wire=True)
    assert again["previous_status"] == "unchanged"
    assert text.count("[mcp_servers.ue_kb]") == 1

    path.write_text(
        text.replace('command = "ue-kb"', 'command = "custom"'), encoding="utf-8"
    )
    conflict = write_client_config("codex", root=tmp_path, wire=True)
    assert conflict["status"] == "conflict"
    forced = write_client_config("codex", root=tmp_path, wire=True, force=True)
    assert forced["status"] == "written"
    assert 'command = "ue-kb"' in path.read_text(encoding="utf-8")


def test_verify_reports_three_states_without_subprocesses():
    state = verify(run_mcp=False, run_agent_call=False)
    assert state["install"]["ok"] is True
    assert state["mcp"] == {"ok": None, "skipped": True}
    assert state["agent_call"] == {"ok": None, "skipped": True}
    assert state["ok"] is True
    assert "honouring the skill" in state["notes"]["agent_call"]


def test_cli_skill_show_and_install_json(tmp_path, capsys):
    assert main(["skill", "show", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["manifest"]["name"] == "ue-knowledge-base"

    assert main(["skill", "install", "--target", "codex", "--root", str(tmp_path), "--json"]) == 0
    installed = json.loads(capsys.readouterr().out)
    assert installed["status"] == "written"
    assert (tmp_path / ".agents/skills/ue-knowledge-base/SKILL.md").is_file()


def test_cli_skill_config_and_verify_json(tmp_path, capsys):
    assert main([
        "skill", "config", "--client", "codex", "--root", str(tmp_path), "--write", "--json",
    ]) == 0
    config = json.loads(capsys.readouterr().out)
    assert config["status"] == "written"
    assert (tmp_path / ".codex/config.toml").is_file()

    assert main(["skill", "verify", "--skip-mcp", "--skip-agent-call", "--json"]) == 0
    state = json.loads(capsys.readouterr().out)
    assert state["ok"] is True
    assert state["install"]["skill_readable"] is True
