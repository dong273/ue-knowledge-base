# Interaction interfaces, unified wind mechanisms, and collision audits

Observed on UE 5.7.4. In puzzle-platformers with overlapping interactive actors and multiple physical mechanisms, ad-hoc per-class casts and un-audited decoration meshes cause mismatched HUD prompts and deceptive "solid-looking" props players walk right through.

## Dual `UInterface` pattern for interaction and priority

- Define a primary `BlueprintType` `UInterface` (for example `IInteractable` with a `BlueprintNativeEvent` `Interact(APawn* Initiator)`) implemented by levers, switches, sockets, and pickups.
- Add an optional pure-C++ companion priority interface (for example `IInteractPriority` returning `int32 GetInteractPriority() const { return 0; }`). Existing interactables remain untouched while high-priority mechanisms (such as a latch or lever) reliably outrank nearby pickups or sockets.
- Share one `FindInteractCandidate()` function between the HUD prompt widget and the interact input action so the highlighted target and the triggered target can never diverge.

## Unified wind-zone and physical mechanism coupling

- Derive zone-driven actors (wind zones, buoyancy pads, weight switches, lowering bridges, balance planks) from a common base mechanism actor for uniform activation semantics.
- Keep visual wind-flow actors strictly `NoCollision`, bound to their owning wind zone with `hide_when_zone_inactive = true`, so disabling a zone cleanly hides its visual cue without desyncing gameplay force volumes.
- Drive ribbon/column `UMaterialInstanceDynamic` flow direction from a single vector parameter (`FlowDir`) rather than maintaining separate colored material trees for every axis.
- When scaling decorative wind columns to improve readability, anchor the scaling at the base/upwind end and preserve narrow-shaft exceptions so volume boundaries stay readable at exits and platforms.

## Cross-region collision auditing workflow

Run a two-stage read-only audit after blockout or art dressing passes:

1. **Map dump (Editor Python)**: iterate every actor's `StaticMeshComponent` and export collision profile, visibility, material, world bounding box, and folder/tag metadata to JSON.
2. **Reachable-decor filter (offline Python)**: along the playable corridor (for example plane-locked `Y = 0 ± 50 cm` in 2.5D levels, or swept player route volumes), raycast downward to the highest solid floor and intersect a player-height box (`[floor, floor + 180 cm]`) against visible `NoCollision` meshes larger than a minimum threshold. Exclude thin surface trims (for example `< 12 cm` resting on solid geometry), background planes outside player reach, and pickup/VFX meshes.
3. **Art-alignment fixups**: when replacing hidden whitebox collision with art meshes on moving mechanisms (pressure plates, bounce pads, bridges), align the art top surface directly to the collision top surface and **attach** the art actor to the moving mechanism actor so moving decks never leave art behind.
