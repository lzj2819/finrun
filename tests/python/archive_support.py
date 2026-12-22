"""Explicit prerequisites for the historical experiments kept out of Git."""
import os
from pathlib import Path
import unittest


def require_archive(directory: Path) -> None:
    """Only a missing experiment directory is optional, never a file inside it."""
    try:
        directory.stat()
    except FileNotFoundError:
        if os.environ.get("FINRUN_REQUIRE_ARCHIVES") == "1":
            raise
        raise unittest.SkipTest(f"local archive unavailable: {directory.name}") from None
    if not directory.is_dir():
        raise NotADirectoryError(directory)
