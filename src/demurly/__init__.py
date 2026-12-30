"""Demurly prices the time container equipment spends outside its free period.

The package is layered: ``specs`` declares the vocabulary and storage schema,
``store`` owns persistence, ``domain`` holds the rules, and ``cli`` only parses,
calls and formats. Nothing outside ``cli`` prints.
"""

from demurly.specs.version import __version__

__all__ = ["__version__"]
