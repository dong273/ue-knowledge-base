# TextRender and CJK glyph fallbacks

Observed on UE 5.7.4 in blockout signage. Applies to world-space TextRender
actors used for labels, direction hints, and debug readouts.

## Default font has no CJK glyphs

TextRender's default font is a Latin-only engine font. Chinese, Japanese and
Korean characters render as empty boxes (tofu) with no warning in the log.
The same applies to some Unicode punctuation and symbols (arrows, long
dashes) that are not in the default glyph set.

Options, in order of robustness:

1. **ASCII-only labels** for blockout and debug signage — fastest, zero
   asset dependencies, and perfectly readable for internal playtests.
2. **Offline font subset** — build a subset font containing exactly the
   glyphs the level needs and assign it to the TextRender actor; this keeps
   the runtime package free of a full CJK font (which costs tens of MB).
3. For UI (UMG/Slate) use the UI text pipeline with a font composite and a
   fallback font, not TextRender.

Whichever option, verify by rendering the actual string in PIE and
inspecting pixels — a TextRender actor with missing glyphs still counts as
"spawned successfully".

## ArrowComponent is debug-only

`ArrowComponent` is an editor/debug visualization primitive. Do not use it
for in-game direction hints: its appearance is not guaranteed in packaged
builds and it carries no styling. For gameplay hints use a real mesh or a
material-driven arrow, and keep ArrowComponent for authoring-time clarity.

## Practical checklist

- keep a manifest of every in-world string and the font that covers it;
- fail the content pass when a string contains characters outside the
  chosen font's glyph set (a simple codepoint check in the build script);
- prefer ASCII for anything that must render without extra assets;
- record the visual check (screenshot with readable labels) as human
  evidence, not as a spawn success.
