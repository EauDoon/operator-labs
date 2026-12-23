"""Plain chart marks, independent of the surface that draws them.

A figure is a list of marks in a fixed coordinate space. The HTML page turns
them into inline SVG and the desktop app draws the same marks on a canvas, so
both show one picture of a report. Corridor Lab and TraceCanary ship identical
copies of this file, page.py and theme.py; a repository check keeps them equal.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

WIDTH = 440
CHARACTER_WIDTH = 7.4


@dataclass(frozen=True)
class Mark:
    """One drawing instruction: line, rect, dot, text, or path."""

    kind: str
    role: str
    points: tuple[float, ...]
    text: str = ""
    anchor: str = "start"
    width: float = 1.0
    dashed: bool = False
    title: str = ""


@dataclass
class Figure:
    title: str
    summary: str
    height: float
    width: float = WIDTH
    marks: list[Mark] = field(default_factory=list)

    def line(self, x1: float, y1: float, x2: float, y2: float, role: str = "grid", *, width: float = 1.0, dashed: bool = False) -> None:
        self.marks.append(Mark("line", role, (x1, y1, x2, y2), width=width, dashed=dashed))

    def rect(self, x: float, y: float, width: float, height: float, role: str, *, title: str = "") -> None:
        self.marks.append(Mark("rect", role, (x, y, max(width, 0.0), height), title=title))

    def dot(self, x: float, y: float, radius: float, role: str, *, title: str = "") -> None:
        self.marks.append(Mark("dot", role, (x, y, radius), title=title))

    def text(self, x: float, y: float, text: str, role: str = "muted", anchor: str = "start") -> None:
        self.marks.append(Mark("text", role, (x, y), text=text, anchor=anchor))

    def path(self, points: Iterable[tuple[float, float]], role: str) -> None:
        self.marks.append(Mark("path", role, tuple(value for point in points for value in point), width=2.0))
