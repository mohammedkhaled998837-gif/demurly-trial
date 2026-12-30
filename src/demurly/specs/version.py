"""Single source of truth for the released version of the package.

``pyproject.toml`` carries the same number for packaging metadata; the release
check compares the two so a tag, a wheel and the runtime can never disagree.
"""

__version__ = "0.46.125"
