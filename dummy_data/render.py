"""Drawing a realistic policy document (PDF): letterhead, the schedule with the policyholder,
the policy facts, the insured risk, a cover table and the premium with its tax, then the
exclusions, special conditions, terms and the small print, a signature, and a footer with
page numbers on every page. Two or three A4 pages, like an insurer's policy.

The text comes from dummy_data/policies.py (in the insurer's language); this module only
draws. Built-in Helvetica (Latin-1), so Danish and Swedish letters print as they are.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import Any, Callable

import pymupdf


@dataclass(frozen=True)
class PageStyle:
    width: float = 595  # A4 in points
    height: float = 842
    left: float = 50
    right: float = 545
    top: float = 110  # first line under the letterhead (page 2+)
    bottom: float = 770  # last line above the footer
    grey: tuple[float, float, float] = (0.40, 0.43, 0.48)
    dark: tuple[float, float, float] = (0.11, 0.13, 0.16)
    rule: tuple[float, float, float] = (0.80, 0.82, 0.85)
    shade: float = 0.08  # how much of the insurer's colour tints a box


@cache
def font(bold: bool) -> Any:
    return pymupdf.Font("hebo" if bold else "helv")


def text_width(text: str, size: float, bold: bool = False) -> float:
    """The printed width. The font's own metrics: pymupdf.get_text_length measures
    letters such as æ, ä and ö too narrow, so lines with them ran past the margin."""
    return font(bold).text_length(text, fontsize=size)


def wrap(text: str, width: float, size: float, bold: bool = False) -> list[str]:
    """The text split into lines no wider than width."""
    lines, line = [], ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if line and text_width(candidate, size, bold) > width:
            lines.append(line)
            line = word
        else:
            line = candidate
    return lines + ([line] if line else [])


class Writer:
    """Writes top to bottom over as many pages as needed; footers are added at the end."""

    def __init__(self, doc: Any, style: PageStyle, color: tuple[float, float, float], running_head: str):
        self.doc, self.s, self.c, self.running_head = doc, style, color, running_head
        self.light = tuple(1 - (1 - v) * style.shade for v in color)
        self.page: Any = None
        self.y = 0.0

    # ---- primitives ----
    def text(self, x, y, text, size=9.0, bold=False, color=None, align="left"):
        if align == "right":
            x -= text_width(text, size, bold)
        self.page.insert_text((x, y), text, fontname="hebo" if bold else "helv", fontsize=size,
                              color=self.s.dark if color is None else color)

    def rect(self, x0, y0, x1, y1, fill, radius=None):
        self.page.draw_rect(pymupdf.Rect(x0, y0, x1, y1), color=None, fill=fill, width=0, radius=radius)

    def line(self, y, x0=None, x1=None, color=None, width=0.6):
        self.page.draw_line((x0 or self.s.left, y), (x1 or self.s.right, y), color=color or self.s.rule, width=width)

    # ---- pages ----
    def new_page(self) -> None:
        self.page = self.doc.new_page(width=self.s.width, height=self.s.height)
        self.rect(0, 0, self.s.width, 6, self.c)
        if self.doc.page_count > 1:  # a running head on the following pages
            self.text(self.s.left, 40, self.running_head, 8, True, self.s.grey)
            self.line(48)
            self.y = 76
        else:
            self.y = self.s.top

    def need(self, height: float) -> None:
        if self.y + height > self.s.bottom:
            self.new_page()

    # ---- blocks ----
    def heading(self, title: str) -> None:
        self.need(80)  # never a heading alone at the bottom of a page
        self.y += 14
        self.rect(self.s.left, self.y - 11, self.s.right, self.y + 5, self.light)
        self.rect(self.s.left, self.y - 11, self.s.left + 3, self.y + 5, self.c)
        self.text(self.s.left + 10, self.y + 1, title.upper(), 8.5, True, self.c)
        self.y += 20

    def paragraph(self, text: str, size=8.5, color=None, indent=0.0, bold=False, gap=4.0, keep: float = 0) -> None:
        """keep: room to keep free below the paragraph's first line (a heading with its text)."""
        lines = wrap(text, self.s.right - self.s.left - indent, size, bold)
        self.need(min(len(lines), 2) * (size + 3.5) + keep)
        for line in lines:
            self.need(size + 4)
            self.text(self.s.left + indent, self.y, line, size, bold, color)
            self.y += size + 3.5
        self.y += gap

    def bullets(self, items: list[str], size=8.8) -> None:
        for item in items:
            lines = wrap(item, self.s.right - self.s.left - 14, size)
            self.need(len(lines) * (size + 3.5))
            self.text(self.s.left + 4, self.y, "-", size, color=self.c)
            for line in lines:
                self.text(self.s.left + 14, self.y, line, size)
                self.y += size + 3.5
        self.y += 4

    def facts(self, rows: list[tuple[str, str]], label_width=150.0, size=8.8) -> None:
        """Label / value pairs, the value wrapped."""
        for label, value in rows:
            lines = wrap(value, self.s.right - self.s.left - label_width, size)
            self.need(len(lines) * (size + 3.5) + 3)
            self.text(self.s.left, self.y, label, size, color=self.s.grey)
            for line in lines:
                self.text(self.s.left + label_width, self.y, line, size)
                self.y += size + 3.5
            self.y += 2.5
        self.y += 2

    def table(self, header: list[str], rows: list[list[str]], widths: list[float], right: set[int],
              bold_last: bool = False, size=8.6) -> None:
        """A table with a coloured header row and shaded alternate rows; columns in `right`
        are right aligned. Cells wrap in the first column only."""
        x = [self.s.left]
        for w in widths[:-1]:
            x.append(x[-1] + w)
        self.need(40)
        self.rect(self.s.left, self.y - 11, self.s.right, self.y + 5, self.c)
        for i, h in enumerate(header):
            if i in right:
                self.text(x[i] + widths[i] - 6, self.y, h, 7.8, True, (1, 1, 1), "right")
            else:
                self.text(x[i] + 6, self.y, h, 7.8, True, (1, 1, 1))
        self.y += 18
        for n, row in enumerate(rows):
            first = wrap(row[0], widths[0] - 12, size)
            height = len(first) * (size + 3) + 5
            self.need(height)
            last = bold_last and n == len(rows) - 1
            if n % 2 == 1 or last:
                self.rect(self.s.left, self.y - 11, self.s.right, self.y - 11 + height, self.light)
            for k, line in enumerate(first):
                self.text(x[0] + 6, self.y + k * (size + 3), line, size, last)
            for i, cell in enumerate(row[1:], start=1):
                if i in right:
                    self.text(x[i] + widths[i] - 6, self.y, cell, size, last, align="right")
                else:
                    self.text(x[i] + 6, self.y, cell, size, last)
            self.y += height
        self.line(self.y - 9)
        self.y += 6

    def footers(self, left: str, center: Callable[[int, int], str], right: str) -> None:
        total = self.doc.page_count
        for n, page in enumerate(self.doc, start=1):
            self.page = page
            self.line(self.s.bottom + 22)
            self.text(self.s.left, self.s.bottom + 34, left, 6.8, color=self.s.grey)
            self.text(self.s.right, self.s.bottom + 34, center(n, total), 6.8, True, self.s.grey, "right")
            self.text(self.s.left, self.s.bottom + 44, right, 6.3, color=self.s.grey)


def letterhead(w: Writer, insurer: str, address_lines: list[str], title: str, subtitle: str) -> None:
    """Page 1: logo (initials), the insurer, the document's title."""
    s = w.s
    initials = "".join(word[0] for word in insurer.replace("&", "").split()[:2]).upper()
    w.rect(s.left, 26, s.left + 40, 66, w.c, radius=0.18)
    w.text(s.left + 20 - text_width(initials, 15, True) / 2, 51, initials, 15, True, (1, 1, 1))
    w.text(s.left + 52, 40, insurer, 13.5, True)
    for i, line in enumerate(address_lines):
        w.text(s.left + 52, 52 + i * 9.5, line, 7.5, color=s.grey)
    w.text(s.right, 44, title, 17, True, w.c, "right")
    w.text(s.right, 58, subtitle, 9, color=s.grey, align="right")


def address_and_facts(w: Writer, label: str, holder: list[str], facts: list[tuple[str, str]]) -> None:
    """Page 1: the policyholder's address (left) and a shaded box of policy facts (right)."""
    s = w.s
    y0 = w.y
    w.text(s.left, y0, label.upper(), 7, True, s.grey)
    for i, line in enumerate(holder):
        w.text(s.left, y0 + 14 + i * 12, line, 9.2, bold=(i == 0))
    box_x, box_w = 300.0, s.right - 300.0
    height = 14 + len(facts) * 13.5
    w.rect(box_x, y0 - 11, s.right, y0 - 11 + height, w.light)
    for i, (k, v) in enumerate(facts):
        y = y0 + 3 + i * 13.5
        w.text(box_x + 8, y, k, 7.8, color=s.grey)
        size = 8.6
        while text_width(v, size, i == 0) > box_w - 120 and size > 6:
            size -= 0.3
        w.text(s.right - 8, y, v, size, bold=(i == 0), align="right")
    w.y = y0 + max(14 + len(holder) * 12, height) + 6


def signature(w: Writer, greeting: str, insurer: str, unit: str, signer: str) -> None:
    w.need(70)
    w.y += 8
    w.text(w.s.left, w.y, greeting, 8.8)
    w.text(w.s.left, w.y + 14, insurer, 8.8, True)
    w.page.draw_bezier((w.s.left + 2, w.y + 40), (w.s.left + 30, w.y + 22), (w.s.left + 60, w.y + 46),
                       (w.s.left + 96, w.y + 28), color=w.c, width=1.1)
    w.text(w.s.left, w.y + 58, f"{signer}, {unit}", 8, color=w.s.grey)
    w.y += 72
