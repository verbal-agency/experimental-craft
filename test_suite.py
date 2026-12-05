"""Expose the full research suite to unittest discovery from the repository root."""
from pathlib import Path
import sys
import unittest

PROJECT = Path(__file__).resolve().parent / "gap-aware-ledger"


def load_tests(loader, tests, pattern):
    sys.path.insert(0, str(PROJECT))
    return unittest.TestLoader().discover(str(PROJECT / "tests"), pattern or "test*.py")
