# Frontend input modes and Windows raw-input automation caveats

Observed on UE 5.7.4 on Windows desktop builds. This reference covers structuring frontend-to-gameplay input handoffs and explains why external synthetic keyboard/mouse automation often fails silently against Unreal Windows windows.

## Separating frontend and gameplay entry points

- Use a dedicated lightweight frontend map containing a Pawn-less `GameMode` subclass and the UI-aware `PlayerController`.
- Set `GameDefaultMap` to the frontend map for packaged and `-game` builds while keeping `EditorStartupMap` pointed at the active work map so editor iteration stays fast.
- On `BeginPlay()`, branch on `GetWorld()->GetAuthGameMode<AMyFrontendGameMode>() != nullptr`:
  - In the frontend, show the menu page, call `SetUIInputMode()`, and show the cursor if needed.
  - In gameplay maps, build the HUD widget, call `SetGameInputMode()`, hide the cursor, and optionally fade in from black.
- Disable any legacy debug Canvas HUD drawing behind a default-off console variable so it never overlaps the production UMG HUD.

## Pause, focus loss, and clean handoff

- Centralize the page stack, pause state, focus restoration, and input mode switching inside the `PlayerController` rather than spreading them across individual widgets.
- Hook `FSlateApplication::Get().OnApplicationActivationStateChanged()` (behind a default-on console variable such as `PauseOnFocusLoss`) to open the pause page when the player Alt-Tabs out of gameplay.
- Clean up tickers (`FTSTicker::GetCoreTicker().RemoveTicker`) and Slate activation delegate handles in `EndPlay()`.
- Before calling `OpenLevel` from a pause screen back to the frontend, unpause or reset the input mode cleanly and unbind transient UI state.

## Why external synthetic keyboard/mouse input is ignored on Windows

On Windows, Unreal Engine processes game input through raw input (`WM_INPUT`). External accessibility-driven or OS-level synthetic mouse clicks and key events sent to the window often produce zero response even when the window is focused and the resolution matches:

- The UI accessibility tree exposes only the outer OS window frame and title bar; Slate buttons inside the canvas are invisible to standard desktop UI automation trees.
- Therefore, lack of reaction to injected OS clicks/keystrokes does **not** automatically indicate a broken button or broken `UIOnly` input mode.

## Practical testing split

- **Automated logic checks**: drive the `PlayerController` page stack, settings apply/discard, pause/resume, and map-transition APIs inside PIE via editor Python or automation tests.
- **Packaged input verification**: verify real keyboard navigation (arrow keys, Enter, Escape, held movement keys across pause/resume, and Enhanced Input mapping contexts) directly with physical input or engine-internal input injection inside the packaged executable. Never report controller-API automation as proof of physical raw-input handling.
