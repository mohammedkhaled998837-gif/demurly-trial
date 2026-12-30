"""Guards on the tracked tree: no notes, no caches, no secrets, no data files."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_NAMES = {
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
    "JOURNAL.md",
    "PROGRESS.md",
}
FORBIDDEN_SUFFIXES = (".log", ".pyc", ".sqlite", ".db", ".orig", ".rej", ".swp")
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "htmlcov",
    "dist",
    "build",
    "node_modules",
}
REQUIRED_IGNORE_PATTERNS = (
    ".env",
    "*.log",
    "__pycache__/",
    ".pytest_cache/",
    ".ruff_cache/",
    ".mypy_cache/",
    ".coverage",
    "htmlcov/",
    "dist/",
    "build/",
    "*.egg-info/",
    ".venv/",
    "node_modules/",
    ".DS_Store",
    "STATE.md",
    "TODO.md",
    "PLAN.md",
    "NOTES.md",
    "SCRATCH.md",
)
SECRET_MARKERS = (
    "sk-or-v1-",
    "OPENROUTER_API_KEY=",
    "BEGIN RSA PRIVATE KEY",
    "BEGIN OPENSSH PRIVATE KEY",
)


def _walk() -> list[Path]:
    files: list[Path] = []
    for path in REPO_ROOT.rglob("*"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file():
            files.append(path)
    return files


def test_no_notes_or_cache_files_in_the_tree() -> None:
    offenders = [
        str(path.relative_to(REPO_ROOT))
        for path in _walk()
        if path.name in FORBIDDEN_NAMES or path.suffix in FORBIDDEN_SUFFIXES
    ]
    assert offenders == []


def test_no_env_file_is_tracked() -> None:
    env_files = [
        str(path.relative_to(REPO_ROOT))
        for path in _walk()
        if path.name.startswith(".env") and path.name != ".env.example"
    ]
    assert env_files == []


def test_gitignore_covers_the_required_patterns() -> None:
    text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    missing = [pattern for pattern in REQUIRED_IGNORE_PATTERNS if pattern not in text]
    assert missing == []


def test_no_secret_material_in_the_tree() -> None:
    offenders: list[str] = []
    for path in _walk():
        if path.suffix in {".zip", ".png", ".jpg", ".gif", ".ico"}:
            continue
        if path.name == Path(__file__).name:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if any(marker in text for marker in SECRET_MARKERS):
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == []


def test_every_python_module_has_a_docstring() -> None:
    missing: list[str] = []
    for path in (REPO_ROOT / "src").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if not source.lstrip().startswith('"""') and "__init__" not in path.name:
            missing.append(str(path.relative_to(REPO_ROOT)))
    assert missing == []
