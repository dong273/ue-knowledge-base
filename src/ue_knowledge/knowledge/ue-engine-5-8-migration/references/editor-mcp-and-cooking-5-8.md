# Editor MCP, Sandboxes and cooking changes in UE 5.8

Evidence: Epic 5.8 release notes, Editor and Developer Iteration sections
(provenance `epic_docs`). Concept/workflow-level guidance.

## MCP Server in the editor (experimental)

5.8 ships an experimental MCP server inside the editor: agentic AI systems
can connect to the running editor, understand the project and help build
assets. This is an official counterpart to the community MCP servers that
existed for 5.7. Notes for agent-driven workflows:

- It is editor-side tooling: it executes and inspects; a retrieval source
  (this knowledge base) still grounds which approach to apply.
- Experimental status: expect API churn between engine releases; do not
  hard-code tool behaviour in long-lived automation without version guards.

## Sandboxes: isolated editor workspaces

Sandboxes provide isolated workspaces where you persist only the changes you
want to keep. Useful for experiments and agent-driven edit sessions: run in
a sandbox, keep the intentional subset, discard the rest.

## Unified gizmo system and editor UX

A new gizmo system (Maya/Blender-inspired, with presets, precision/nudge
modes and snapping indicators), a refreshed Shortcut Manager, unified
Editor Preferences / Project Settings styling, and orthographic viewport
improvements land in 5.8. Training material and muscle memory built on 5.7
gizmo behaviour may need a short adjustment pass.

## Incremental Cooking (beta)

Incremental Cooking reaches beta. Cook times for iterative change loops
should be re-measured after upgrade — the 5.7 full-cook assumptions baked
into CI timeouts may be safely reducible, but beta behaviour should be
pinned and watched.

## Zenserver is the default cooked output store — config rename

Zenserver as the Cooked Output Store is now the default. Two config notes
from the release notes:

- `AllowRemoteNetworkService` is renamed to `RemoteNetworkService`, with
  new values (None / Unsecured / GeneratedStaticKey).
- Professional setups should set `LimitProcessLifetime=false`.
- Projects that had the Zen store explicitly disabled must manually
  re-enable it after upgrading.

Migration action: audit DDC/zen configuration in build scripts before the
first 5.8 cook; a silent config-name mismatch looks like a cold cache.
