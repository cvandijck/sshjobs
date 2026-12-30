"""Show in the terminal how far a file transfer is."""

import sys
import time
from typing import IO

FIRST_UPDATE_SECONDS = 1.0
UPDATE_SECONDS = 0.5


class TransferProgress:
    """A stream that counts the bytes going through it and shows them in one line on stderr.

    Transfers that end within a second stay silent, and so does stderr that is not a terminal.
    """

    def __init__(self, stream: IO[bytes], label: str, total: int | None = None) -> None:
        self._stream = stream
        self._label = label
        self._total = total
        self._count = 0
        self._next_update = time.monotonic() + FIRST_UPDATE_SECONDS
        self._line_width = 0

    def read(self, size: int = -1) -> bytes:
        chunk = self._stream.read(size)
        self._add_bytes(len(chunk))
        return chunk

    def write(self, chunk: bytes) -> int:
        written = self._stream.write(chunk)
        self._add_bytes(len(chunk))
        return written

    def finish(self) -> None:
        """Leave the last state on screen and start a new line."""
        if self._line_width:
            self._write_line()
            print(file=sys.stderr)

    def _add_bytes(self, count: int) -> None:
        self._count += count
        if time.monotonic() >= self._next_update and sys.stderr.isatty():
            self._write_line()
            self._next_update = time.monotonic() + UPDATE_SECONDS

    def _write_line(self) -> None:
        text = f'[sshjobs] {self._label}: {format_size(self._count)}'
        if self._total:
            # The archive around the files makes the count a little larger than their size.
            percent = min(100, 100 * self._count // self._total)
            text += f' of {format_size(self._total)} ({percent}%)'
        # Padding wipes what a longer line before this one left behind.
        print(f'\r{text:<{self._line_width}}', end='', file=sys.stderr, flush=True)
        self._line_width = len(text)


def format_size(size: float) -> str:
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1000:
            return f'{size:.0f} {unit}' if size >= 10 or unit == 'B' else f'{size:.1f} {unit}'
        size /= 1000
    return f'{size:.1f} TB'
