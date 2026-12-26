# Procedural sight cone and camera occlusion hiding

Observed on UE 5.7.4. Patrol/stealth actors frequently need two runtime visual helpers without bloating Blueprints or permanently altering level meshes: a dynamic line-of-sight cone on the ground/air plane, and temporary hiding of actor parts that occlude the player camera.

## Lightweight `UProceduralMeshComponent` sight cone

Create the `UProceduralMeshComponent` dynamically inside `BeginPlay()` (only when a valid sight material is assigned and running in the intended net mode) rather than forcing every instance to carry editable mesh sections:

- Set `NoCollision`, `SetGenerateOverlapEvents(false)`, `SetCanEverAffectNavigation(false)`, and `SetCastShadow(false)` so the visual cone never interferes with traces, NavMesh, or shadow page budgets.
- Attach it to the actor's root capsule and add an explicit tick prerequisite (`AddTickPrerequisiteActor(Owner)`) with `TickGroup = TG_PostPhysics` so the cone tracks the guard's final post-physics transform without a one-frame lag.
- Throttle updates to a fixed interval (for example `30 Hz` via world time comparison) and hide the component completely beyond a distance cull threshold (`DistSquared > MaxDist^2`).
- Sample an angular fan (`-HalfAngle` to `+HalfAngle`) using `LineTraceSingleByChannel(..., ECC_Visibility, Query)` ignoring the guard, the helper actor, and the player pawn, then build a filled wedge plus bright outer rim strip in local component space.
- Call `CreateMeshSection` once and `UpdateMeshSection` on subsequent refreshes (vertex positions and vertex colors only when topology is fixed) to avoid reallocating render buffers every update.

## Camera-occluding part hiding with `TWeakObjectPtr`

When a tall prop or patrol guard moves between the camera and the player:

- Track hidden `UStaticMeshComponent` references in a `TArray<TWeakObjectPtr<UStaticMeshComponent>>` so destroyed or streamed-out components never cause dangling pointer crashes.
- Before hiding a new set or inside `EndPlay()` / missing-player early returns, always call a single `SetCameraOccluded(false)` helper to restore every tracked component's visibility cleanly.
- Prefer explicit `EditInstanceOnly` visual-part lists when the visual mesh lives on separate attached static-mesh actors, avoiding brittle name-matching scans on every frame.
- Use hard cuts (`PC->SetViewTarget(TempCamera)`) rather than blending when switching to a temporary lookout camera across solid walls so the camera does not clip through geometry during interpolation.
