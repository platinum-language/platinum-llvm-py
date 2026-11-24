from dataclasses import dataclass
from enum import Enum


class Severity(str, Enum):
    """Diagnostic severity."""

    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class SemanticDiagnostic:
    """A semantic analysis finding tied to source text."""

    message: str
    severity: Severity = Severity.ERROR
    source_path: str = "<unknown>"
    line: int | None = None
    column: int | None = None
    end_line: int | None = None
    end_column: int | None = None

    @property
    def span(self) -> tuple[int, int, int, int] | None:
        if self.line is None:
            return None
        return (self.line, self.column or 0, self.end_line or self.line, self.end_column or self.column or 0)

    def __str__(self) -> str:
        location = self.source_path
        if self.line is not None:
            location += f":{self.line}"
            if self.column is not None:
                location += f":{self.column}"
            if self.end_line is not None and self.end_line != self.line:
                location += f"-{self.end_line}:{self.end_column or 0}"
        return f"{location}: {self.severity.value}: {self.message}"
