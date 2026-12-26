# PIE MovieSceneCapture recording and CVar debug label subsystem

Observed on UE 5.7.4. Two lightweight C++ utilities make automated visual playtesting and clean-camera reviews much more reliable than ad-hoc console commands or manual actor toggling.

## Editor-only `MovieSceneCapture` helper for active PIE viewports

During active PIE, the console command `StartMovieCapture` is rejected, and repeated high-resolution screenshot calls stall the game thread. Wrapping `UMovieSceneCapture` in a `#if WITH_EDITOR` `UBlueprintFunctionLibrary` records the real PIE viewport smoothly:

- Guard startup on `GEditor`, `GEditor->PlayWorld`, no existing `IMovieSceneCaptureModule::Get().GetFirstActiveMovieSceneCapture()`, and a valid `FSceneViewport*` from `GEditor->GetPIEViewport()`.
- Allocate `UMovieSceneCapture` on `GetTransientPackage()`, configure output directory, resolution, `bUseCustomFrameRate`, `CustomFrameRate`, `ZeroPadFrameNumbers`, and `bOverwriteExisting`.
- **Keep gameplay and simulated input active**: explicitly set `bCinematicMode = false`, `bCinematicEngineScalability = false`, `bShowHUD = true`, `bShowPlayer = true`, `bAllowMovement = true`, and `bAllowTurning = true`. Default cinematic mode hides HUD/player and can swallow QA input.
- Use `UImageSequenceProtocol_JPG` instead of raw AVI for lower I/O overhead, then encode the image sequence offline (for example with `ffmpeg`).
- Initialize with a **non-owning** `TSharedPtr<FSceneViewport>(SceneViewport, [](FSceneViewport*) {})` because the PIE session owns the viewport lifetime; call `Close()` on the active interface to stop.
- Provide no-op `#else` stubs for non-editor targets so runtime/packaged builds compile cleanly.

## Runtime debug label toggle with `UWorldSubsystem` and `IConsoleVariable`

Whitebox and QA levels often contain tagged `TextRenderActor` signposts or state labels that must be hidden in formal captures without mutating the level asset. A `UWorldSubsystem` bound to a console variable handles this cleanly:

- Override `DoesSupportWorldType()` to enable the subsystem only for `EWorldType::Game` and `EWorldType::PIE`.
- Declare a `TAutoConsoleVariable<int32>` (default `0`). In `Initialize()`, subscribe to `Var->OnChangedDelegate().AddUObject(this, &ThisClass::HandleCVarChanged)` and store the `FDelegateHandle`; unsubscribe and reset the handle in `Deinitialize()`.
- On `OnWorldBeginPlay()`, apply the current CVar value immediately so labels start in the expected state even when toggled before entering PIE.
- Iterate actors via `TActorIterator<AActor>` matching a fixed `FName` actor tag, find `UTextRenderComponent` instances with `GetComponents`, and toggle `SetHiddenInGame(!bVisible)`.
- Expose `BlueprintCallable` / `BlueprintPure` getter and setter helpers so automated tests and QA widgets can toggle labels through the same path as the console variable.
