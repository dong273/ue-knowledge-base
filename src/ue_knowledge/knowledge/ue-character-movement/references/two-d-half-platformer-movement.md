# 2.5D side-scroller movement with a state-switching character

Observed patterns from a 2.5D platformer prototype on UE 5.7.4
(C++ gameplay, CharacterMovementComponent). Use this when a side-view
platformer reuses one character class and switches movement "modes" instead
of swapping pawns.

## Lock the plane, keep the character

2.5D movement is plane-constraint plus a fixed camera, not a bespoke
locomotion system:

```cpp fragment
// In the character constructor or BeginPlay:
GetCharacterMovement()->SetPlaneConstraintEnabled(true);
GetCharacterMovement()->SetPlaneConstraintNormal(FVector::YAxisVector);
```

The plane constraint keeps gravity and jumping intact while removing lateral
drift. Movement input remains the standard AddMovementInput path, so Enhanced
Input, nav walking and animation notifies keep working.

## Movement states are parameter sets, not classes

Switching between "light" and "heavy" feels (or sprint/walk, low-grav/high-
grav) is best implemented as swapping CharacterMovement parameters on the
same component:

- `GravityScale`
- `MaxWalkSpeed` / `MaxAcceleration`
- `FallingLateralFriction`
- terminal falling speed (custom clamp)
- air control

Keep one authoritative `ApplyMovementState(state)` function that sets every
parameter for that state; never mutate individual parameters ad hoc from
gameplay code, or the states drift apart.

## Smooth the terminal velocity

When a falling speed cap is applied, converge with `FInterpTo` toward the cap
rather than hard clamping:

```cpp fragment
const float Capped = FMath::Min(Velocity.Z, -TerminalSpeed);
Velocity.Z = FMath::FInterpTo(Velocity.Z, Capped, DeltaTime, TerminalInterpSpeed);
```

Hard clamps make state switches (which change the cap) produce visible
velocity pops; interpolation preserves the feel across switches.

## Jump feel: buffer, coyote time, max hold

Three timers cover most "the jump feels unresponsive" complaints:

- **jump buffer** — record a jump press for a short window before landing,
  consume it on `Landed`;
- **coyote time** — allow a jump for a short window after walking off an
  edge;
- **max hold time** — route through `JumpMaxHoldTime` so tap and hold differ.

All three should feed the same jump entry point, otherwise the modes
contradict each other.

## Derive level dimensions from the jump envelope

Level gaps and ledge heights follow from the movement parameters, not from
art-pixel measurements:

- apex height: `v^2 / (2g)`
- airtime: `2v / g`
- horizontal reach: `speed * 2v / g`

Measure the actual envelope once per state with a scripted jump (or read it
from the parameters), then size gaps and platforms against it with a safety
margin. This keeps a blockout solvable after any tuning change — re-run the
envelope test whenever movement parameters change.

## Camera

A spring arm with absolute rotation gives the stable side view; add a small
velocity-based look-ahead and return to the baseline when grounded and idle.
Keep the arm length and FOV in one config so a level artist can reason about
screen-space size, and verify the camera does not clip through geometry in
narrow corridors.
