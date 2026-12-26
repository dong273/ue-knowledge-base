# Scene lighting warmth, light leakage, and ghost material audit

Observed on UE 5.7.4. During blockout-to-art lighting passes, unintended cool fill lights, unbounded intensity units, or un-tinted translucent preview materials frequently break color cohesion and introduce apparent light leakage inside dark shells. A small dual-mode Python checker catches these issues both offline and inside Unreal Editor.

## Checking active lights for unit and warmth invariants

Skip lights that are hidden or have `intensity <= 0`. For every active visible light:

- **Functional fill lights**: enforce bounded `CANDELAS` units, a finite positive attenuation radius, and an active color temperature (`bUseTemperature = true`) below the project's warm ceiling (for example `<= 4200K`).
- **Color temperature guard**: when `bUseTemperature` is enabled, reject temperatures exceeding the allowed ceiling even if RGB looks neutral.
- **Cool RGB tint guard**: flag lights whose blue or green channel exceeds red (`b > r + 1e-3` or `g > r + 1e-3`) to catch unintended cool/cyan bounce or uncalibrated placeholder lights.
- Keep the check runnable both on an exported JSON light list (fast offline regression test) and directly on editor actor lists via Unreal Editor Python.

## Translucent preview and ghost material hygiene

Translucent guide/ghost meshes used for interaction previews often slip through with base cool/blue prototype materials:

- Reject direct assignments to deprecated cool base materials by asset path suffix.
- Inspect effective color parameters on material instances and flag cool values (`b > r + tolerance` or `g > r + 0.15`) so previews match the scene's lighting palette.

## Dark-shell isolation and direct-light screening

When verifying dark interior shells against light leakage or missing fill:

- Screen sampled surface points by recording world position, receiving channels, and nearby active lights with positive intensity and finite radius.
- Allow explicit exclusions (`void`, `shadow`, `background`, `inactive`) **only** when accompanied by evidence strings explaining why the point is out of scope.
- Return `UNKNOWN` rather than pass when a surface sample lacks position or lighting-channel metadata.
- Remember: static geometric screening narrows candidate lights and flags obvious leaks, but **final visibility, Lumen indirect bounce, ghosting, and perceived brightness still require fresh PIE screenshots**.
