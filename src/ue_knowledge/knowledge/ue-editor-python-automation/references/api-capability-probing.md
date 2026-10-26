# Probing the editor Python API before automating

Observed on UE 5.7.4. Re-run the probe after every engine upgrade: the
`unreal` module exposes a large but version-dependent surface, and names
change without deprecation shims that Python callers can see.

## Existence is not capability

`hasattr` answers "the attribute exists". It does not answer "calling it with
these arguments works" or "it returns what I think". Probe in three layers:

```python fragment
import unreal

# 1) Type exists
cls = getattr(unreal, "EditorActorSubsystem", None)
assert cls is not None, "missing type"

# 2) Method exists and is callable
method = getattr(unreal.EditorActorSubsystem, "get_actor_bounds", None)
assert method is not None and callable(method), "missing or non-callable method"

# 3) Signature behaves as expected — call it on a scratch object and inspect
#    the return type, not just for exceptions.
```

Record the probe result as JSON (name, exists, callable, result type) so a
failed automation can be diagnosed after the editor session is gone.

## Enum and naming differences between builds

Enum member naming drifts between engine versions (for example trigger-event
or collision-channel enums). Instead of hard-coding one spelling, resolve by
an ordered candidate list and fail loudly when none match:

```python fragment
def resolve_enum(enum_type, *candidates):
    for name in candidates:
        member = getattr(enum_type, name, None)
        if member is not None:
            return member
    raise AttributeError(f"none of {candidates} exist on {enum_type}")
```

## Known 5.7.4 observations (re-probe, do not copy blindly)

- `PlayerController.set_view_target` does not exist in this build; the
  authoritative call is `set_view_target_with_blend` (which needs a blend
  time argument).
- `GameplayStatics.break_hit_result` was not exposed to Python in this build;
  read the hit-result fields individually instead.
- `EditorActorSubsystem.get_actor_bounds` was not available; use the actor's
  `get_actor_bounds` or the component-level bounds access instead.

These are observations, not a compatibility table: the same names may differ
on the next engine release, and a missing convenience wrapper does not mean
the underlying C++ API is absent.

## Mutation smoke loop

Before running a large automation, prove the write path end to end on a
throwaway asset or actor in a scratch map:

1. Create with `save=False`.
2. Read the new object back and assert its identifying fields.
3. Compile (for Blueprints) and assert the compile result.
4. Save, then verify the asset exists on disk.
5. Reload (or reopen) and re-assert the fields.
6. Delete the scratch object and confirm no references remain.

Only after this loop passes should the same code path touch production
assets. Keep the failed ("red") evidence from earlier attempts: a probe that
fails today documents why the code takes the shape it does.
