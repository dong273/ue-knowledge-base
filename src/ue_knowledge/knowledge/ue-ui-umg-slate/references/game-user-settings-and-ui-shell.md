# Custom GameUserSettings and C++ UI shell patterns

Observed on UE 5.7.4. This page collects durable patterns and failure modes encountered when building a C++-owned settings page, menu shell, and persistent configuration class backed by `UGameUserSettings`.

## Custom `UGameUserSettings` subclass with draft/baseline rollback

Annotate the subclass with `UCLASS(config=GameUserSettings, ConfigDoNotCheckDefaults)` and register it as `GameUserSettingsClassName` in `DefaultEngine.ini`.

- Separate non-display preferences (audio buses, text scale, reduced motion) from engine display properties (`FullscreenMode`, `ScreenResolution`, scalability level, VSync, frame rate limit) inside a `USTRUCT(BlueprintType)` snapshot.
- Keep an applied **baseline** snapshot in the controller and bind UI controls to a mutable **draft**. Discarding edits restores only changes since the last successful apply.
- On `LoadSettings(bool)` and `ApplyAudioSettings()`, clamp float gains to `[0, 1]` and snap discrete text scale percentages (for example `100 / 125 / 150 / 200`) to supported steps.
- Settings load during engine init before the main audio device exists; treat a null `GEngine->GetMainAudioDeviceRaw()` as a safe no-op and re-apply once the map starts.
- Broadcast a multicast delegate (`OnUserSettingsChanged`) after saving so live listeners such as a music director update immediately without polling.

## Display mode confirmation timeout

When the player changes resolution, fullscreen/windowed mode, VSync, or scalability:

- Save the previous applied settings before switching.
- Apply the new video mode and start a real-time confirmation countdown (for example 15 seconds) via a core ticker rather than a world timer (so pausing gameplay does not freeze the revert countdown).
- On timeout or cancel, revert to the baseline using `RevertVideoMode()` and `ApplyResolutionSettings()` so an unsupported fullscreen resolution cannot lock out the user.

## Three common UMG/C++ runtime pitfalls

1. **`UOverlay` collapses slots to content size by default.**
   Nested `UOverlay` root, safe-area, and page containers shrink to their children's desired size unless every slot explicitly sets `HAlign_Fill` and `VAlign_Fill`. Symptom: background posters fail to cover the viewport and centered menus drift toward the top-left corner even though the texture asset itself imports correctly.
2. **`AddDynamic` rejects function-pointer variables.**
   Passing a variable holding a member-function pointer triggers a runtime assertion (`'Handler' does not look like a member function`). Always pass the explicit `&ClassName::MethodName` literal at the `AddDynamic` call site.
3. **`SetWidgetToFocus` requires a focusable page widget.**
   In `UIOnly` input mode, calling `SetWidgetToFocus` on a root `UUserWidget` whose `bIsFocusable` flag is false emits a `Non-Focusable widget` warning and breaks keyboard `Escape` handling before a child button gains focus. Mark menu page widgets focusable so cancel/back works both before and after child focus changes.

## Accessibility and scaling note

Text scale multipliers applied only to font sizes do not automatically scale layout padding or fixed boxes. Test large presets such as `200%` explicitly for clipping and overflow at the smallest supported resolution (for example `1280x720`).
