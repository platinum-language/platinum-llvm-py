"""Compiler-wide diagnostics and source-code rendering."""

from __future__ import annotations

import os
import sys
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import Enum
from typing import TextIO


class Severity(str, Enum):
    """Diagnostic severity."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class SourceSpan:
    """A 1-based range in a source file."""

    source_path: str
    start_line: int
    start_column: int
    end_line: int | None = None
    end_column: int | None = None


@dataclass(frozen=True)
class DiagnosticLabel:
    """A labeled source range attached to a diagnostic."""

    span: SourceSpan
    message: str = ""
    primary: bool = False


@dataclass(frozen=True)
class Diagnostic:
    """One compiler finding, independent of the phase that produced it."""

    message: str
    severity: Severity = Severity.ERROR
    source_path: str = "<unknown>"
    line: int | None = None
    column: int | None = None
    end_line: int | None = None
    end_column: int | None = None
    code: str | None = None
    labels: tuple[DiagnosticLabel, ...] = ()
    notes: tuple[str, ...] = ()
    helps: tuple[str, ...] = ()

    @property
    def span(self) -> tuple[int, int, int, int] | None:
        """Return the legacy tuple form of the primary span."""
        if self.line is None:
            return None
        return (
            self.line,
            self.column or 0,
            self.end_line or self.line,
            self.end_column or self.column or 0,
        )

    @property
    def primary_span(self) -> SourceSpan | None:
        """Return the primary source range, if this diagnostic has one."""
        for label in self.labels:
            if label.primary:
                return label.span
        if self.line is None:
            return None
        column = self.column or 1
        return SourceSpan(
            self.source_path,
            self.line,
            column,
            self.end_line or self.line,
            self.end_column or column + 1,
        )

    def __str__(self) -> str:
        """Preserve the previous compact semantic-diagnostic representation."""
        location = self.source_path
        if self.line is not None:
            location += f":{self.line}"
            if self.column is not None:
                location += f":{self.column}"
            if self.end_line is not None and self.end_line != self.line:
                location += f"-{self.end_line}:{self.end_column or 0}"
        return f"{location}: {self.severity.value}: {self.message}"


class DiagnosticRenderer:
    """Render diagnostics with source snippets, labels, notes, and optional ANSI."""

    _SEVERITY_COLORS = {
        Severity.ERROR: "\x1b[1;31m",
        Severity.WARNING: "\x1b[1;33m",
    }
    _RESET = "\x1b[0m"
    _LOCATION_COLOR = "\x1b[1;36m"
    _PRIMARY_COLOR = "\x1b[1;31m"
    _SECONDARY_COLOR = "\x1b[1;34m"

    def __init__(
        self,
        color: bool | None = None,
        *,
        stream: TextIO | None = None,
        tab_width: int = 4,
    ) -> None:
        if tab_width < 1:
            raise ValueError("tab_width must be positive")
        self.stream = stream if stream is not None else sys.stderr
        self.tab_width = tab_width
        if color is None:
            self.color = (
                "NO_COLOR" not in os.environ
                and os.environ.get("TERM") != "dumb"
                and bool(getattr(self.stream, "isatty", lambda: False)())
            )
        else:
            self.color = color

    def render(
        self,
        diagnostic: Diagnostic,
        sources: Mapping[str, str] | None = None,
    ) -> str:
        """Render a single diagnostic. ``sources`` maps source paths to text."""
        severity = diagnostic.severity.value
        heading = f"{severity}[{diagnostic.code}]" if diagnostic.code else severity
        lines = [
            f"{self._paint(heading, self._SEVERITY_COLORS[diagnostic.severity])}: "
            f"{diagnostic.message}"
        ]
        labels = list(diagnostic.labels)
        if not any(label.primary for label in labels):
            primary_span = diagnostic.primary_span
            if primary_span is not None:
                labels.insert(0, DiagnosticLabel(primary_span, primary=True))

        source_texts = sources or {}
        for label in labels:
            span = label.span
            location = (
                f"{span.source_path}:{span.start_line}:{span.start_column}"
            )
            lines.append(f"  --> {self._paint(location, self._LOCATION_COLOR)}")
            source = source_texts.get(span.source_path)
            if source is not None:
                lines.extend(self._render_label(label, source))
        if not labels and diagnostic.source_path != "<unknown>":
            lines.append(
                f"  --> {self._paint(diagnostic.source_path, self._LOCATION_COLOR)}"
            )

        for note in diagnostic.notes:
            lines.extend(self._render_annotation("note", note))
        for help_text in diagnostic.helps:
            lines.extend(self._render_annotation("help", help_text))
        return "\n".join(lines)

    def render_many(
        self,
        diagnostics: Iterable[Diagnostic],
        sources: Mapping[str, str] | None = None,
    ) -> str:
        """Render several diagnostics separated by a blank line."""
        return "\n\n".join(
            self.render(diagnostic, sources) for diagnostic in diagnostics
        )

    def _render_label(self, label: DiagnosticLabel, source: str) -> list[str]:
        span = label.span
        source_lines = source.splitlines()
        if not source_lines or source.endswith(("\n", "\r")):
            source_lines.append("")
        start = max(span.start_line, 1)
        end = max(span.end_line or start, start)
        visible = list(range(start, min(end, start + 3) + 1))
        if end > start + 3:
            visible.extend(range(max(start + 4, end - 1), end + 1))

        gutter_width = len(str(max(visible, default=start)))
        lines = ["   |"]
        previous_line = 0
        for line_number in visible:
            if previous_line and line_number > previous_line + 1:
                lines.append(f"   | {'...':>{gutter_width}}")
            source_line = (
                source_lines[line_number - 1]
                if line_number <= len(source_lines)
                else ""
            ).rstrip("\r")
            lines.append(
                f" {line_number:>{gutter_width}} | "
                f"{source_line.expandtabs(self.tab_width)}"
            )
            if line_number == start:
                start_index = max(span.start_column - 1, 0)
                start_width = self._display_width(source_line[:start_index])
                if span.end_line in (None, start) and span.end_column is not None:
                    end_index = max(span.end_column - 1, start_index + 1)
                    end_width = self._display_width(source_line[:end_index])
                    marker_width = max(end_width - start_width, 1)
                elif span.end_line is not None and span.end_line > start:
                    marker_width = max(
                        self._display_width(source_line) - start_width,
                        1,
                    )
                else:
                    marker_width = 1
                marker = "^" * marker_width
                marker_color = (
                    self._PRIMARY_COLOR if label.primary else self._SECONDARY_COLOR
                )
                annotation = f" {label.message}" if label.message else ""
                lines.append(
                    f"   | {' ' * start_width}"
                    f"{self._paint(marker, marker_color)}{annotation}"
                )
            previous_line = line_number
        lines.append("   |")
        return lines

    def _display_width(self, text: str) -> int:
        width = 0
        for character in text:
            if character == "\t":
                width += self.tab_width - width % self.tab_width
            elif unicodedata.combining(character):
                continue
            elif unicodedata.east_asian_width(character) in ("W", "F"):
                width += 2
            else:
                width += 1
        return width

    @staticmethod
    def _render_annotation(kind: str, text: str) -> list[str]:
        continuation = text.splitlines() or [""]
        return [
            f"  = {kind}: {continuation[0]}",
            *(f"    {line}" for line in continuation[1:]),
        ]

    def _paint(self, text: str, color: str) -> str:
        if not self.color:
            return text
        return f"{color}{text}{self._RESET}"


def render_diagnostic(
    diagnostic: Diagnostic,
    sources: Mapping[str, str] | None = None,
    *,
    color: bool | None = None,
    stream: TextIO | None = None,
) -> str:
    """Convenience wrapper for rendering one diagnostic."""
    return DiagnosticRenderer(color=color, stream=stream).render(diagnostic, sources)
