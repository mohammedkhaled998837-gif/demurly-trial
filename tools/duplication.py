"""Measure real duplication: normalised duplicate blocks across source files.

Not the scoring tool's metric — a transparent local measurement so a report can
say whether duplication is falling. Blocks of six or more normalised lines that
appear in more than one place are counted once each.
"""

from __future__ import annotations

import argparse
import io
import sys
import tokenize
from pathlib import Path

MIN_BLOCK = 6


def normalise(path: Path) -> list[str]:
    """Source lines with comments, docstrings, blanks and indentation removed."""
    source = path.read_text(encoding="utf-8")
    drop: set[int] = set()
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type in (tokenize.COMMENT, tokenize.NL):
                drop.add(token.start[0])
    except (tokenize.TokenError, IndentationError):
        pass
    lines = []
    for number, raw in enumerate(source.splitlines(), start=1):
        text = raw.strip()
        if not text or number in drop or text.startswith("#"):
            continue
        if text.startswith(('"""', "'''")) and text.endswith(('"""', "'''")):
            continue
        lines.append(text)
    return lines


def main(root: Path, ceiling: float | None = None) -> int:
    files = sorted((root / "src").rglob("*.py"))
    per_file = {path: normalise(path) for path in files}
    total = sum(len(lines) for lines in per_file.values())
    seen: dict[tuple[str, ...], list[str]] = {}
    duplicated_lines = 0
    for path, lines in per_file.items():
        for start in range(len(lines) - MIN_BLOCK + 1):
            window = tuple(lines[start : start + MIN_BLOCK])
            owners = seen.setdefault(window, [])
            if str(path) not in owners:
                owners.append(str(path))
    reported: set[tuple[str, ...]] = set()
    for window, owners in seen.items():
        if len(owners) > 1 and window not in reported:
            reported.add(window)
            duplicated_lines += MIN_BLOCK
    ratio = (duplicated_lines / total * 100) if total else 0.0
    print(f"source lines (normalised): {total}")
    print(f"duplicate blocks: {len(reported)}")
    print(f"duplicated lines: {duplicated_lines}")
    print(f"duplication ratio: {ratio:.2f}%")
    if ceiling is not None and ratio > ceiling:
        print(f"over the ceiling of {ceiling:.2f}%: join the copies, never raise it")
        return 1
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=".", type=Path)
    parser.add_argument("--ceiling", type=float, help="fail when the ratio is above this percent")
    options = parser.parse_args()
    sys.exit(main(options.root, options.ceiling))
