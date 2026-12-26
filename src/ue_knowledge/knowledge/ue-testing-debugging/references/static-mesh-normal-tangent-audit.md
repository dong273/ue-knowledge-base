# Static mesh normal and tangent consistency audit

Observed on UE 5.7.4. Imported or procedurally generated hard-surface static meshes can appear valid in modeling tools while rendering dark seams, inverted faces, or broken specular shading in Unreal. Automating a winding, normal, and tangent check catches those defects before saving or swapping assets.

## Clockwise front-face winding convention

When reading mesh sections inside Unreal Editor Python via `GetSectionFromStaticMesh`, triangles use a **clockwise front-face winding** convention:

- Given ordered triangle vertices `(p, q, r)`, compute edge vectors `e1 = r - p` and `e2 = q - p`, then normalize `cross(e1, e2)` to obtain the geometric face normal.
- Validate that vertex and normal counts match, triangle index count is divisible by 3, and every index is within `[0, num_verts)`.
- Compare the geometric face normal against all three vertex shading normals: any triangle where `dot(face_normal, unit(shading_normal)) <= 0` indicates an inverted winding or flipped shading normal.

## Tangent orthogonality checks

When tangent data is exported or required on indexed LOD sections:

- Require tangent count to match vertex count.
- Reject near-zero tangents (`length < 0.01`).
- Check approximate orthogonality to the vertex normal (`abs(dot(unit(normal), unit(tangent))) <= 0.05`). Non-orthogonal tangents produce visible normal-map shading discontinuities on beveled hard surfaces.
- Guard all inputs against `NaN`, `Inf`, and zero-length vectors before dividing.

## Negative-scale winding reversal in world space

When evaluating placed static mesh instances in world space (for example when checking upward-facing walk surfaces or projecting overlaps):

- Transform triangle vertices by the component's scale, quaternion rotation, and translation.
- Reject singular scales (`scale.X * scale.Y * scale.Z == 0`) and non-unit quaternions.
- **If the product of the three scale components is negative**, reverse the triangle vertex order (`tri.reverse()`) before computing the face normal; otherwise mirrored props silently report inverted face directions.

## Workflow integration

Run the section audit inside Editor Python on LOD 0 immediately after importing or generating a static mesh and before committing the asset swap into a level. On failure, emit the offending section index and the first few triangle indices so the artist or generator script can repair the exact sub-surface rather than guessing visually.
