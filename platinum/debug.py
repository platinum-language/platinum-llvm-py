"""Debug reporting helpers for Lexer, Parser, and SemanticAnalyzer."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter
from collections.abc import Iterable, Mapping

from platinum.diagnostics import DiagnosticRenderer


@dataclass
class PhaseStats:
    """Timing and counter data for one compilation phase."""

    name: str
    elapsed_ms: float = 0.0
    items: int = 0
    errors: list[str] = field(default_factory=list)


class DebugReporter:
    """Collect and print/record a detailed debug report."""

    def __init__(
        self,
        enabled: bool = False,
        *,
        show_files: bool = True,
        show_lexer: bool = True,
        show_tokens: bool = True,
        show_parser: bool = True,
        show_ast: bool = True,
        show_semantic: bool = True,
        show_summary: bool = True,
        log_file: str | Path | None = None,
    ) -> None:
        self.enabled = enabled
        self.show_files = show_files
        self.show_lexer = show_lexer
        self.show_tokens = show_tokens
        self.show_parser = show_parser
        self.show_ast = show_ast
        self.show_semantic = show_semantic
        self.show_summary = show_summary
        self.log_file = Path(log_file) if log_file is not None else None
        self.phases: list[PhaseStats] = []
        self.started = perf_counter()
        self.file_count = 0
        self.source_file_count = 0
        self.source_count = 0
        if enabled and self.log_file is not None:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            self.log_file.write_text("", encoding="utf-8")

    def emit(self, text: str = "") -> None:
        if self.enabled:
            print(text)
        if self.enabled and self.log_file is not None:
            with self.log_file.open("a", encoding="utf-8") as handle:
                handle.write(text + "\n")

    def start_phase(self, name: str) -> tuple[float, PhaseStats]:
        phase = PhaseStats(name=name)
        self.phases.append(phase)
        return perf_counter(), phase

    def finish_phase(
        self,
        started: float,
        phase: PhaseStats,
        *,
        items: int = 0,
        errors: Iterable[str] = (),
    ) -> PhaseStats:
        phase.elapsed_ms = (perf_counter() - started) * 1000
        phase.items = items
        phase.errors = list(errors)
        return phase

    def scan_files(self, root: str | Path) -> tuple[int, int, int]:
        """Count project files, Platinum sources, and source bytes."""
        root_path = Path(root)
        files = [path for path in root_path.rglob("*") if path.is_file()]
        source_files = [
            path
            for path in files
            if path.suffix.lower() in (".pl", ".plt", ".pt")
        ]
        source_count = sum(path.stat().st_size for path in source_files)
        self.file_count = len(files)
        self.source_file_count = len(source_files)
        self.source_count = source_count
        return self.file_count, self.source_file_count, self.source_count

    def print_header(self, title: str = "Platinum LLVM Debug Report") -> None:
        if not self.enabled:
            return
        self.emit("=" * 72)
        self.emit(title)
        self.emit("=" * 72)

    def print_files(self, root: str | Path) -> None:
        # FILES output is temporarily disabled.
        return

    def print_lexer(
        self,
        results: list,
        elapsed_ms: float,
        sources: Mapping[str, str] | None = None,
    ) -> None:
        if not self.enabled or not self.show_lexer:
            return
        tokens = [r for r in results if r.token is not None]
        errors = [r.error for r in results if r.error]
        eof_count = sum(
            1
            for r in results
            if r.token is not None and r.token.kind.value == "EOF"
        )
        self.emit("[LEXER]")
        self.emit(f"  time: {elapsed_ms:.3f} ms")
        self.emit(f"  results: {len(results)}")
        self.emit(f"  tokens: {len(tokens)}")
        self.emit(f"  EOF tokens: {eof_count}")
        self.emit(f"  errors: {len(errors)}")
        renderer = DiagnosticRenderer(color=False)
        for index, result in enumerate((r for r in results if r.error), 1):
            if result.diagnostic is None:
                self.emit(f"    {index}. {result.error}")
                continue
            rendered = renderer.render(result.diagnostic, sources)
            for line_number, line in enumerate(rendered.splitlines()):
                prefix = f"    {index}. " if line_number == 0 else "       "
                self.emit(prefix + line)
        if not self.show_tokens:
            return
        self.emit("  token stream:")
        for index, result in enumerate(results, 1):
            if result.token is None:
                self.emit(f"    {index:4d}. ERROR {result.error}")
            else:
                value = result.token.value
                rendered = repr(value) if value is not None else "-"
                self.emit(f"    {index:4d}. {result.token.kind.value:<11} {rendered}")

    def print_parser(
        self,
        node,
        error: str | None,
        elapsed_ms: float,
        diagnostic=None,
        sources: Mapping[str, str] | None = None,
    ) -> None:
        if not self.enabled or not self.show_parser:
            return
        self.emit("[PARSER]")
        self.emit(f"  time: {elapsed_ms:.3f} ms")
        self.emit(f"  result: {'OK' if error is None else 'ERROR'}")
        if error:
            if diagnostic is None:
                self.emit(f"  error: {error}")
            else:
                renderer = DiagnosticRenderer(color=False)
                for line in renderer.render(diagnostic, sources).splitlines():
                    self.emit(f"  {line}")
            return
        if self.show_ast:
            self.emit("  AST:")
            self.emit(self._format_ast(node, indent=4))

    def print_semantic(
        self,
        result,
        elapsed_ms: float,
        sources: Mapping[str, str] | None = None,
    ) -> None:
        if not self.enabled or not self.show_semantic:
            return
        self.emit("[SEMANTIC ANALYZER]")
        self.emit(f"  time: {elapsed_ms:.3f} ms")
        self.emit(f"  result: {'OK' if result.ok else 'ERROR'}")
        self.emit(f"  diagnostics: {len(result.diagnostics)}")
        self.emit(f"  errors: {len(result.errors)}")
        renderer = DiagnosticRenderer(color=False)
        for diagnostic in result.diagnostics:
            for line in renderer.render(diagnostic, sources).splitlines():
                self.emit(f"    {line}")

    def print_summary(self) -> None:
        if not self.enabled or not self.show_summary:
            return
        total_ms = (perf_counter() - self.started) * 1000
        self.emit("[SUMMARY]")
        self.emit(f"  total time: {total_ms:.3f} ms")
        for phase in self.phases:
            status = "OK" if not phase.errors else f"{len(phase.errors)} error(s)"
            self.emit(
                f"  {phase.name:<16} {phase.elapsed_ms:>9.3f} ms "
                f"items={phase.items:<5} {status}"
            )
        self.emit("=" * 72)

    def _format_ast(self, node, indent: int = 0, depth: int = 0, seen: set[int] | None = None) -> str:
        prefix = " " * indent
        if node is None:
            return prefix + "None"
        if depth >= 12:
            return prefix + f"{type(node).__name__} ..."
        if seen is None:
            seen = set()
        node_id = id(node)
        if node_id in seen:
            return prefix + f"{type(node).__name__} (circular)"
        seen.add(node_id)
        line = f"{prefix}{type(node).__name__}"
        try:
            attributes = vars(node)
        except TypeError:
            attributes = {}
        if not attributes:
            return line
        lines = [line]
        for key, value in attributes.items():
            if isinstance(value, (str, int, float, bool)) or value is None:
                lines.append(f"{prefix}  {key}: {value!r}")
            elif isinstance(value, (list, tuple)):
                lines.append(f"{prefix}  {key}:")
                for child in value:
                    if hasattr(child, "__dict__"):
                            lines.append(self._format_ast(child, indent + 4, depth + 1, seen))
                    else:
                        lines.append(f"{' ' * (indent + 4)}{child!r}")
            elif hasattr(value, "__dict__"):
                lines.append(f"{prefix}  {key}:")
                lines.append(self._format_ast(value, indent + 4, depth + 1, seen))
            else:
                lines.append(f"{prefix}  {key}: {value!r}")
        return "\n".join(lines)
