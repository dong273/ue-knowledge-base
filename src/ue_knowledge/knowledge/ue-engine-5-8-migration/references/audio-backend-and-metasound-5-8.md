# Audio backend and MetaSound changes in UE 5.8

Evidence: Epic 5.8 release notes, Audio section (provenance `epic_docs`).
Concept-level guidance; verify call sites in a 5.8 project before shipping.

## WASAPI is the Windows default backend

5.8 switches the default Windows audio mixer backend from XAudio2 to WASAPI.
XAudio2 is deprecated on Windows (and Xbox) and will eventually be removed.
Audio behaviour differences on Windows machines should first be triaged as
possible backend differences, not as project bugs.

## Opt out explicitly when a machine must stay on XAudio2

The opt-out is a project config value, not a code switch:

```ini config
; Config/Windows/WindowsEngine.ini
[Audio]
AudioMixerModuleName=AudioMixerXAudio2
```

Use it as a temporary compatibility fallback and report upstream issues to
Epic, since the deprecated path has an end-of-life trajectory.

## QueueSubtitle is replaced by QueueSingleSubtitle

The Blueprint/C++ subtitle queue function is superseded by
`QueueSingleSubtitle`; the old function is deprecated. Migration action:
grep for `QueueSubtitle` in Blueprints and C++ and move call sites to the
single-subtitle variant.

## MetaSound interface API reshape

Two source-level changes affect MetaSound C++ integrations:

- `FNodeClassMetadata::DefaultInterface` now accepts `FClassInterface`
  directly, replacing the previous `FVertexInterface` parameter.
- Deprecated input/output node creation helpers were removed from
  `IDataTypeRegistry`; code using them no longer compiles.

Migration action: compile the affected modules early in the upgrade; these
are compile-visible breaks, so they surface immediately rather than as
runtime surprises.

## Experimental MetaSound additions (do not depend on them yet)

MetaSound Templates and Channel-Agnostic Types (CAT) are experimental in
5.8, alongside node configuration improvements. Sequencer Control Bus tracks
are available for audio sequencing workflows. Treat experimental features as
evaluation candidates, not production dependencies.
