"""Builders shared by the tests."""

from pathlib import Path


def write_script(text: str) -> Path:
    path = Path('script.py')
    path.write_text(text)
    return path
