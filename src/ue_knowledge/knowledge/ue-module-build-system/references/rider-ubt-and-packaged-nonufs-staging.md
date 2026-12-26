# Rider, UBT builds, Live Coding locks, and NonUFS staging

Observed on UE 5.7.4 on Windows. This reference documents the standard C++ compile-verification loop and two recurring packaging surprises: locked DLLs from active editor/Live Coding sessions, and missing raw non-asset startup files.

## Rider and UBT compile verification loop

After modifying any file under `Source/`, a plugin's `Source/`, `Build.cs`, `Target.cs`, or `.uproject`/`.uplugin` descriptors:

1. Open the `.uproject` directly in Rider so the IDE inspects the exact same UnrealBuildTool project model.
2. Select `Development Editor | Win64` and build the editor target (`<Project>Editor`).
3. Wait for Rider's Build output to report success and record the UBT summary. Fix compilation errors and rebuild the same target before moving on to PIE or asset edits.
4. Distinguish IDE-triggered UBT builds from standalone CLI UBT runs in verification logs; neither replaces runtime Unreal Editor/PIE verification of levels, materials, or editor Python scripts.

## Live Coding and editor DLL lock recovery

When an open Unreal Editor or active Live Coding session holds locks on compiled module DLLs:

- Do **not** force-kill the editor or delete DLLs blindly.
- Save or intentionally discard unsaved editor assets first.
- Shut down the running editor/Live Coding session cleanly, then re-run the `Development Editor | Win64` build.
- Restart the editor cold after structural header, `Build.cs`, or `PreLoadingScreen` module changes so reflection metadata and startup registration run fresh.

## Packaging raw startup files (`NonUFS`) and dynamic maps/dirs

Assets loaded by C++ or runtime paths outside standard hard Blueprint references can vanish from packaged builds:

- **Maps & asset directories loaded by string path**: add them explicitly to `MapsToCook` and `DirectoriesToAlwaysCook` under `[/Script/UnrealEd.ProjectPackagingSettings]` in `DefaultGame.ini` (for example frontend maps, continuous sublevels, dynamic UI textures, and animation sequences referenced only by path).
- **Raw files read from disk** (such as PNG graphics loaded by a `PreLoadingScreen` Slate module via `FPaths::ProjectDir()`): `.uasset` cooking does **not** copy raw PNGs. Add the directory as a `NonUFS` additional staging directory in packaging settings and verify those files appear in the staged `Windows/<Project>/` folder and manifest (`Manifest_NonUFSFiles_Win64.txt`) after packaging.
- Always run a cold launch of the packaged `.exe` to verify preload rendering, font fallback, `GameDefaultMap` handoff, and physical keyboard/mouse input.
