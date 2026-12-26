# Coplanar z-fighting prevention and read-only scene scan

Observed on UE 5.7.4. Coplanar surfaces and duplicate overlapping static mesh instances cause camera-dependent flickering (`z-fighting`) that often escapes static screenshots and only appears during motion or at oblique viewing angles. Combining design-time seam rules with a read-only Editor Python scan reduces defects dramatically.

## Design-time coplanar prevention rules

- **Flush joints**: abut platform inlays, floor tiles, wall panels, and bridge decks edge-to-edge so every patch of visible area has exactly one opaque surface layer.
- **Surface decoration**: use material masks, textures, or decals for flat color bands, markings, and numbering. Give physical trim, caps, treads, and cross-bracing real recess or thickness offsets, verified at both the farthest visible camera distance and grazing angles.
- **Module seam ownership**: specify explicitly which side of a modular piece generates shared end posts, caps, or supports so manual placement, batch scripts, and PCG rebuilds emit each seam exactly once.
- **Moving mechanisms**: audit the entire travel envelope (start, swept seams, and end positions) against neighboring ledges, frames, and stops before finalizing decoration offsets.

## Read-only Editor Python scan

Enable the Python Editor Script Plugin, load all co-visible sublevels/level instances in the editor world, exit PIE, and inspect visible non-editor-only `StaticMeshComponent` instances (expanding `InstancedStaticMeshComponent` / `HISM` per instance with `get_instance_transform(index, world_space=True)`):

1. **Duplicate instances**: round each instance's world origin and basis vectors to a fixed precision (for example 6 decimals) and flag identical transforms referencing the same static mesh. Record level path, actor label, component path, and ISM/HISM instance index.
2. **Same-facing near-coplanar AABB face candidates**: for world-axis-aligned instances (local axes aligned to distinct world axes within `1e-6`), sort faces pointing in the *same* direction (`min` vs `min`, `max` vs `max`) along X, Y, and Z. Flag pairs where depth gap `<= 0.25 cm`, both projected overlap edges are `>= 1.0 cm`, and projected overlap area is `>= 25.0 cm^2`. Clean end-to-end joints have opposite-facing end faces and do not trigger false positives.
3. **Exported LOD 0 horizontal face overlap**: when stricter proof is needed for road or deck surfaces, export LOD 0 triangles, filter upward-facing world triangles (`normal.Z >= 0.999999`) within `0.01 cm` of the target height, and compute exact 2D polygon intersection areas between actor pairs.

## Limits of static scanning

Bounding-box scans miss rotated/sloped faces, internal mesh self-overlaps, unloaded sublevels, and runtime-spawned actors. Chamfers, cutouts, and masked materials can create benign candidates. Always follow a static scan with formal-camera PIE inspection across the full travel range of moving parts, saving short video evidence for dynamic mechanisms.
