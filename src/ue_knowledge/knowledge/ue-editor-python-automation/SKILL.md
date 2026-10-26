---
description: Use for editor Python automation: probing the Python API before touching assets, authoring Blueprint graphs and levels from scripts, transactional level rebuilds, and file-bridge execution from an external process.
---

# Editor Python Automation

Use this topic when driving the Unreal Editor through its Python API: creating
assets, authoring Blueprint graphs, building levels, and running scripted
verification. Every rule here comes from production-sized automation runs on
UE 5.7.4; treat API names as version-specific observations and re-probe after
an engine upgrade (see [api-capability-probing](references/api-capability-probing.md)).

## Execution shapes

Three ways to run editor Python, with different trust levels:

- **In-editor exec** (Output Log console or a script dragged onto the log):
  fastest for probing, but the editor state is whatever the human left behind.
- **`-ExecutePythonScript`** at editor launch: reproducible, but the script
  must finish without waiting for interactive input.
- **File bridge** (an external process drops request files that an in-editor
  tick callback polls): lets an external harness drive the editor without a
  remote-execution port. See
  [editor-file-bridge](references/editor-file-bridge.md).

For headless build machines, prefer a C++ commandlet
(unattended-editor-automation in the editor-tools topic). Python automation
assumes a live editor with a UI thread and the Slate loop running.

## Non-negotiable discipline

1. **Probe before mutating.** Assert the type, subsystem, method and engine
   version you are about to use. `hasattr` proves existence, not callability,
   and not the signature you expect.
2. **Never treat "no exception" as success.** Read back the mutated state,
   compile, save, reload, and compare. A script that silently wrote nothing
   looks identical to one that succeeded.
3. **Keep runs reproducible.** Unique run ids, evidence directories that
   refuse to overwrite, and atomic writes (`.tmp` + `os.replace`).
4. **Bound the blast radius.** Mutating a loaded asset that a human has open,
   or writing to a map that is dirty in the editor, produces changes that are
   not attributable to the run. Guard: refuse when the target already exists
   or the map is dirty.

## Windows Python runtime notes

The editor's embedded Python inherits quirks that bite automation scripts:

- `time.strftime('%f')` raises `ValueError` on Windows because the C runtime
  does not implement `%f`. Use `datetime.datetime.now().strftime('%f')` or
  `datetime.isoformat()` for microsecond timestamps.
- Console/pipe encoding defaults to the system code page (for a Chinese
  locale, `cp936`), so UTF-8 JSON written by another tool decodes as mojibake.
  Set UTF-8 explicitly in both the producer and the consumer
  (`PYTHONIOENCODING=utf-8`, and `sys.stdout.reconfigure(encoding='utf-8')`
  when that attribute exists).
- Paths containing non-ASCII characters work at the Python level but can
  break tooling on the way to `cl.exe` or packaged outputs; treat that as a
  separate build-system concern rather than a Python one.
