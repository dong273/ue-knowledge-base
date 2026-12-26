# Engine startup preload screen module

Observed on UE 5.7.4 on Windows desktop builds. Standard UMG widgets cannot render during engine boot because the `UObject` world and asset registry are not initialized yet. An early Slate preload screen module fills that gap so users see branding or motion immediately until the frontend map takes over.

## Module loading phase and minimal dependencies

Declare a dedicated runtime module in the `.uproject` file with `LoadingPhase` set to `PreLoadingScreen`:

- Keep `Build.cs` strictly free of gameplay or heavy `Engine` dependencies.
- Depend only on low-level modules that are ready before the world stack: `Core`, `CoreUObject`, `Slate`, `SlateCore`, `InputCore`, `PreLoadScreen`, `RenderCore`, `RHI`, `ApplicationCore`, and `Projects`.
- Implement `IModuleInterface` and register a `TSharedPtr<FPreLoadScreenBase>` instance with `FPreLoadScreenManager::Get()->RegisterPreLoadScreen(...)` in `StartupModule()`, then unregister and reset it in `ShutdownModule()`.

Override `GetPreLoadScreenType()` to return `EPreLoadScreenTypes::EngineLoadingScreen` so the screen covers the boot period until the engine signals loading is finished.

## Drawing images and fonts without UObjects

Because `/Game/` textures and `UFont` assets are not available yet:

- Load PNG files directly from a raw directory under `FPaths::ProjectDir()` using `FSlateDynamicImageBrush` constructed from an absolute file path and desired size.
- Guard each brush with `FPaths::FileExists(...)` and tolerate missing files by falling back to a flat background brush plus text so boot never stalls or crashes on a missing image.
- Use engine-bundled Slate fonts under `FPaths::Combine(FPaths::EngineContentDir(), TEXT("Slate/Fonts"))` (for example `Roboto-Medium.ttf` for Latin and `DroidSansFallback.ttf` for CJK glyphs).
- Render centered text and rotating graphics in `SCompoundWidget::OnPaint()` using `FSlateDrawElement::MakeBox`, `MakeText`, and `FSlateRenderTransform(FQuat2D(AngleRadians))` scaled against a reference viewport size.

## Reading user accessibility settings before engine init

`UGameUserSettings::GetGameUserSettings()` is not reliable at preload time. When supporting a reduced-motion preference on the startup screen:

- Read the boolean directly from `GGameUserSettingsIni` via `GConfig->GetBool(...)` using the custom settings class section name.
- Default to standard motion when the ini file or key does not exist yet.
- Freeze animation time in `Tick()` when reduced motion is enabled so the widget displays a static frame.

## Hand-off and verification caveats

- Match the preload screen background color to the first frame of the frontend map (for example a lightweight placeholder loading widget shown for one tick before swapping to the main menu) to avoid a single-frame black flash during handover.
- Confirm in a packaged build — not only in `-game` — that raw PNG files are staged (NonUFS) and actually visible on a cold launch. In editor `-game` launches, fast local loads can finish in a few seconds and make external screenshot polling miss the preload frame entirely.
