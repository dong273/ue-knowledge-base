# MetaSound single-clock adaptive music director

Observed on UE 5.7.4. Switching between separate looping audio tracks for gameplay states often causes phase drift, audible seams, or playback restarts. Driving one multi-layer MetaSound graph from a dedicated director actor avoids those issues.

## Single graph clock with gain parameters

- Build one looping MetaSound asset containing all adaptive stems (for example base, light, and heavy layers) routed through exposed float gain inputs (`BaseGain`, `LightGain`, `HeavyGain`).
- Spawn a single `UAudioComponent` per level in a director actor (`BeginPlay`), logging an error if more than one director exists in the world so music cannot accidentally stack.
- Set `bAllowSpatialization = false` and `bAutoDestroy = false`, call `Play(0.f)` once, and modulate the exposed float parameters each frame during blends.
- Keep gain-profile blending pure and static (`ComputeGains(Weight, OutBase, OutLight, OutHeavy)`) using cosine easing (`0.5 - 0.5 * cos(pi * u)`) so automated tests can assert exact layer weights at any blend point.
- Subscribe to the gameplay pawn's real state-change delegate (rather than raw key input) so rapid or rejected input does not oscillate the mix.

## Handling `CreateSound2D` during game pause

`UGameplayStatics::CreateSound2D` creates a 2D audio component that continues playing through standard game pause (like a UI sound). If the client shell expects music to pause or duck when opening the pause menu:

- Expose an explicit `SetUIPaused(bool bPaused)` method on the director that pauses/resumes the same `UAudioComponent` rather than stopping and restarting it, preserving the exact play position.
- Bind the director to the custom `UGameUserSettings::OnUserSettingsChanged` multicast delegate so user music-volume slider changes apply live via `SetVolumeMultiplier(MasterVolume * UserVolume)`.
- Remove the settings delegate handle and stop both adaptive and finale components in `EndPlay()`.

## Crossfading to a one-shot finale cue

For an ending or boss-reveal transition that replaces the adaptive mix:

- Keep an optional `USoundBase* FinaleCue` property on the director; when unset, existing maps remain on the pure adaptive loop with zero extra setup.
- When triggered, smoothly interpolate a `FinaleFade` scalar down to zero over `FinaleBlendSeconds` in `Tick()` even if no gameplay weight blend is currently active, and push the scaled gains into the MetaSound.
- Stop or fade out the finale component cleanly before returning to the frontend map or end screen.

## Packaging checklist

Ensure loudness-matching constants are applied once (either baked into the source audio or inside `ComputeGains`), never twice. Confirm the MetaSound asset and finale cue are included in cooked directories when referenced dynamically.
