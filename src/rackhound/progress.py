"""Build progress reporting.

The build is a long sequence of paginated requests, so it reports where it is,
how fast it is going and how long the current phase should take. Output goes to
stderr: stdout stays clean for command output. When stderr is not a terminal
(the snap build), lines are emitted at a fixed interval instead of redrawing.
"""

from __future__ import annotations

import shutil
import sys
import time
from dataclasses import dataclass, field
from typing import TextIO


def _clock(seconds: float) -> str:
    if seconds < 0 or seconds != seconds:  # negative or NaN
        return "--:--"
    seconds = int(seconds + 0.5)
    if seconds >= 3600:
        return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


@dataclass
class _Phase:
    name: str
    total: int | None = None
    count: int = 0
    started: float = field(default_factory=time.monotonic)

    @property
    def elapsed(self) -> float:
        return max(1e-9, time.monotonic() - self.started)

    @property
    def rate(self) -> float:
        return self.count / self.elapsed

    def eta(self) -> float | None:
        if not self.total or self.rate <= 0:
            return None
        return max(0.0, (self.total - self.count) / self.rate)


class Progress:
    """A single-line, phase-oriented progress reporter."""

    def __init__(
        self,
        mode: str = "auto",
        stream: TextIO | None = None,
        interval: float = 0.2,
        log_interval: float = 5.0,
    ) -> None:
        self.stream = stream or sys.stderr
        if mode == "auto":
            self.enabled = self.stream.isatty()
            self.tty = self.enabled
        elif mode == "plain":
            self.enabled = True
            self.tty = False
        elif mode == "none":
            self.enabled = False
            self.tty = False
        else:
            raise ValueError(f"unknown progress mode {mode!r}")
        self.interval = interval
        self.log_interval = log_interval
        self.phase: _Phase | None = None
        self.steps = 0
        self.step = 0
        self._last_draw = 0.0
        self._dirty = False
        self.started = time.monotonic()

    # -- lifecycle ----------------------------------------------------------

    def set_steps(self, steps: int) -> None:
        """Declare how many phases the build will run, for a step counter."""

        self.steps = steps

    def start(self, name: str, total: int | None = None) -> None:
        # Do not draw yet: a line at zero is noise, and it makes the phase look
        # like work when the first request has not even returned.
        self._finish_line()
        self.step += 1
        self.phase = _Phase(name, total)

    def advance(self, amount: int = 1) -> None:
        if self.phase is None:
            return
        self.phase.count += amount
        self._draw()

    def set_total(self, total: int | None) -> None:
        if self.phase is not None:
            self.phase.total = total

    def finish(self) -> None:
        if self.phase is None:
            return
        self._draw(force=True)
        self._finish_line()
        self.phase = None

    def note(self, message: str) -> None:
        """Print a line without disturbing the current phase."""

        self._finish_line()
        if self.enabled:
            print(message, file=self.stream, flush=True)

    # -- rendering ----------------------------------------------------------

    def _line(self) -> str:
        assert self.phase is not None
        phase = self.phase
        prefix = f"[{self.step}/{self.steps}] " if self.steps else ""
        parts = [f"{prefix}{phase.name:<26}"]
        if phase.total:
            fraction = min(1.0, phase.count / phase.total)
            parts.append(f"{phase.count:>6}/{phase.total:<6} {fraction * 100:5.1f}%")
        else:
            parts.append(f"{phase.count:>6}        ")
        parts.append(f"{phase.rate:7.1f}/s")
        eta = phase.eta()
        parts.append(f"eta {_clock(eta if eta is not None else -1)}")
        parts.append(f"elapsed {_clock(time.monotonic() - self.started)}")
        return "  ".join(parts)

    def _draw(self, force: bool = False) -> None:
        if not self.enabled or self.phase is None:
            return
        now = time.monotonic()
        wait = self.interval if self.tty else self.log_interval
        if not force and now - self._last_draw < wait:
            return
        self._last_draw = now
        line = self._line()
        if self.tty:
            width = shutil.get_terminal_size((80, 24)).columns
            self.stream.write("\r" + line[: width - 1].ljust(width - 1))
            self.stream.flush()
            self._dirty = True
        else:
            print(line, file=self.stream, flush=True)

    def _finish_line(self) -> None:
        if self.tty and self._dirty:
            self.stream.write("\n")
            self.stream.flush()
            self._dirty = False

    def __enter__(self) -> Progress:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.finish()
