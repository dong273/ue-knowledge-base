# Sequencer, retargeting and rendering changes in UE 5.8

Evidence: Epic 5.8 release notes, Character and Animation / Rendering /
Production Rendering Pipeline sections (provenance `epic_docs`).

## Sequencer: Simple View, AutoBaking, Animation Mixing

- Simple View: a collapsed timeline with hotkeys for common editing.
- AutoBaking automates bake-out of constraints/controls where previously
  manual bake steps were needed.
- Animation Mixing (experimental): layer and mask animation without separate
  Anim Blueprints.

Existing sequences are untouched; these are workflow additions. Re-check
editor tooling and training docs that assume the full timeline layout.

## Retargeting stack operations split apart

Blend to Source, Scale Goals and Offset Goals are now separate operations in
the retarget stack. The 5.7 RigMapper workflow is preserved via a user data
op, so 5.7-era rigs keep functioning — but new work should target the split
operations, and migrated rigs should be re-validated after the equivalent
rewrite.

## Movie Render Queue presets work, but new features are graph-only

Movie Render Graph is production-ready. Preset-based Movie Render Queue
configurations continue to work in 5.8, but new features will be
implemented in the graph system only. Migration action: treat preset-based
render pipelines as maintenance mode; move new shot-postprocessing needs
(per-render-layer light modifiers, accumulation depth of field) to the
graph.

## MegaLights is production-ready

MegaLights reaches production status in 5.8, with reduced noise, a 60fps
performance focus, transmission/translucency support, IES volumetrics and
cloud shadows, plus debug tools (light finder, ray visualizer, shadow-caster
views). Lighting setups that avoided many-light configurations for
performance reasons can be re-evaluated.

## Lumen Lite (beta)

A medium-quality global illumination setting built on Irradiance Fields
with Probe Occlusion, positioned as roughly twice as fast as high-quality
Lumen and targeting 60fps on console/handheld profiles. Performance-bound
projects should benchmark Lumen Lite rather than disabling GI wholesale.

## Experimental shading features

Substrate NPR/toon shading (ramp control, hatching, anisotropic specular)
and Fog Screen Space Scattering are experimental. Animation-adjacent
additions include Modular Control Rig improvements, Control Rig Physics
(beta), a lightweight Control Rig Dynamics solver (~5x faster runtime for
hair/clothing/accessories), Direct Mesh Controls (experimental) and
production-ready Mutable.
