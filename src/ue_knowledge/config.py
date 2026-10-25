"""Shared configuration: paths, embedding model location and the model loader."""

import os
import sys
from contextlib import contextmanager
from pathlib import Path

# Default model — English-first corpus (81/86 docs are English), small and
# runs on CPU. Chinese speakers can override with --model BAAI/bge-small-zh-v1.5
# and rebuild for better Chinese retrieval precision.
MODEL_NAME = "BAAI/bge-small-en-v1.5"

# Overrides where the embedding model is loaded from: a Hub repo id or a local
# directory. See resolve_model() / load_model().
MODEL_ENV = "UE_KB_MODEL"


def resolve_model(explicit: str | None = None, default: str = MODEL_NAME) -> str:
    """Resolve the embedding-model location: --model > UE_KB_MODEL > default.

    ``UE_KB_MODEL`` may be a Hub repo id ("BAAI/bge-small-en-v1.5") or a local
    directory — a cached snapshot, a copied model directory, or a fully
    network-isolated install. Keeping this resolution in one place is what
    lets query, build, the MCP server and the scripts agree on which model a
    run uses.
    """
    value = explicit or os.environ.get(MODEL_ENV) or default
    return os.path.expanduser(str(value))


def is_local_model(target: str) -> bool:
    """True when ``target`` is an existing local model directory."""
    return Path(target).expanduser().is_dir()


def model_identity(target: str) -> str:
    """Canonical id used to compare an index against a load location.

    A Hub repo id is returned unchanged; a local cache snapshot
    (``.../models--org--name/snapshots/<revision>``) maps back to
    ``org/name``, so an index built from the Hub still matches when queried
    from a local snapshot path; any other directory falls back to its name.
    """
    path = Path(target).expanduser()
    if not path.is_dir():
        return target
    for part in reversed(path.parts):
        if part.startswith("models--"):
            organization, _, name = part[len("models--"):].partition("--")
            if organization and name:
                return f"{organization}/{name}"
    return path.name

# The corpus ships INSIDE the package as package data, so the default source
# dir resolves identically for source checkouts, wheels and sdists — no
# repo-root path guessing (which broke after `pip install` because the
# installed package has no repo root).
DEFAULT_SOURCE_DIR = Path(__file__).resolve().parent / "knowledge"


def _default_chroma_dir() -> Path:
    """User-writable data directory for the vector store.

    Never inside site-packages: a wheel install must not try to write into
    Python's Lib/ or site-packages (read-only for normal users).
    """
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "ue-knowledge-base" / "chroma_db"


# Default vector store location (user data dir).
DEFAULT_CHROMA_DIR = _default_chroma_dir()

# ChromaDB collection name.
COLLECTION_NAME = "ue_knowledge"


def source_dir(override: str | None = None) -> Path:
    """Resolve the markdown corpus directory (CLI flag > env > default)."""
    if override:
        return Path(override)
    env = os.environ.get("UE_KB_SOURCE")
    return Path(env) if env else DEFAULT_SOURCE_DIR


def chroma_dir(override: str | None = None) -> Path:
    """Resolve the ChromaDB store directory (CLI flag > env > default)."""
    if override:
        return Path(override)
    env = os.environ.get("UE_KB_CHROMA_DIR")
    return Path(env) if env else _default_chroma_dir()


@contextmanager
def offline_huggingface(enabled: bool = True):
    """Temporarily force Hugging Face offline without polluting the process."""
    key = "HF_HUB_OFFLINE"
    previous = os.environ.get(key)
    if enabled:
        os.environ[key] = "1"
    try:
        yield
    finally:
        if enabled:
            if previous is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous


def force_offline() -> None:
    """Make an already-imported HF stack honour offline mode.

    ``HF_HUB_OFFLINE`` / ``TRANSFORMERS_OFFLINE`` are read into module
    constants when huggingface_hub / transformers are first imported. A
    process that imported them before this point (CLI module import, an
    earlier model load, a plugin) keeps the stale values, so setting the env
    var alone still lets sentence-transformers probe the Hub for optional
    files such as ``processor_config.json``. On a cache-only or firewalled
    machine that probe fails with the misleading "couldn't connect to
    huggingface.co ... couldn't find them in the cached files" error.
    Patching the constants closes that hole; the env vars stay set for
    modules imported later in the same process.
    """
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    try:
        import huggingface_hub.constants as hub_constants
    except ImportError:
        pass
    else:
        hub_constants.HF_HUB_OFFLINE = True
    try:
        import transformers.utils.hub as transformers_hub
    except ImportError:
        pass
    else:
        transformers_hub._is_offline_mode = True


def load_model(
    target: str | None = None,
    *,
    default: str = MODEL_NAME,
    offline: bool = True,
    max_seq_length: int | None = None,
):
    """Load the embedding model — the single call site for every entry point.

    Resolves the location through :func:`resolve_model` (so ``UE_KB_MODEL``
    applies everywhere), enforces real offline behaviour through
    :func:`force_offline` before the HF stack is imported, and optionally sets
    ``max_seq_length`` for callers that need the indexed chunk window.
    """
    if offline:
        force_offline()
    from sentence_transformers import SentenceTransformer

    resolved = resolve_model(target, default)
    with offline_huggingface(offline):
        model = SentenceTransformer(resolved, local_files_only=offline)
    if max_seq_length is not None:
        model.max_seq_length = max_seq_length
    return model


class AsciiPathError(ValueError):
    """Raised when an index/corpus path contains non-ASCII characters."""


def chroma_settings():
    """ChromaDB client settings with product telemetry explicitly OFF.

    chromadb 0.6.x sends product telemetry through posthog, and the
    capture() call signature differs across posthog majors — resolvers
    routinely install posthog 7.x (pins are not enforced on already-
    installed packages), which prints a noisy stderr traceback on every
    build/query ("capture() takes 1 positional argument but 3 were
    given"). Disabling telemetry at the settings level silences this
    regardless of which posthog version is installed.
    """
    import chromadb

    return chromadb.config.Settings(anonymized_telemetry=False)


def force_utf8_streams() -> None:
    """Make output robust on non-UTF-8 consoles/pipes.

    On en-US Windows (cp1252) or other legacy code pages, printing Chinese
    messages/JSON to a pipe raises UnicodeEncodeError and the CLI dies with
    a traceback instead of returning a machine-readable payload. Reconfigure
    to UTF-8 with backslashreplace so output is always parseable. Shared by
    the CLI entry point and the MCP server entry point.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass


def check_ascii_path(p: Path, what: str) -> None:
    """Reject non-ASCII paths early.

    hnswlib on Windows cannot open its index files under non-ASCII paths
    ('Cannot open header file') — e.g. C:\\用户\\... — so fail fast with a
    clear hint instead of a cryptic crash deep inside ChromaDB.
    """
    s = str(p)
    if any(ord(c) > 127 for c in s):
        raise AsciiPathError(
            f"{what} 路径包含非 ASCII 字符（hnswlib 在 Windows 上无法打开此类路径）:\n"
            f"    {s}\n"
            f"    请改用纯英文路径，例如: C:/uekb/.chroma_db（可通过 "
            f"--db 或 UE_KB_CHROMA_DIR 覆盖）"
        )
