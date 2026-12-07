"""Multi-file project loading and import resolution for Platinum."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from platinum.cfg import CfgError, filter_cfg_node, normalize_cfg_options
from platinum.diagnostics import Diagnostic, Severity
from platinum.lexer import Source
from platinum.parser import Parser, ParserResult
from platinum.parser.ast import MacroDeclarationStatement, ModuleStatement
from platinum.semantic import SemanticAnalyzer, SemanticResult
from platinum.semantic.symbols import Symbol, SymbolKind


@dataclass
class LoadedModule:
    """A parsed and semantically analyzed source module."""

    module_id: str
    path: Path
    source: Source
    parser_result: ParserResult
    node: ModuleStatement | None = None
    analyzer: SemanticAnalyzer | None = None
    result: SemanticResult | None = None
    exports: dict[str, Symbol] = field(default_factory=dict)
    macros: dict[str, MacroDeclarationStatement] = field(default_factory=dict)


@dataclass
class ProjectResult:
    """Aggregate result for a loaded project."""

    entry: str
    modules: dict[str, LoadedModule]
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(d.severity is Severity.ERROR for d in self.diagnostics)

    @property
    def errors(self) -> list[Diagnostic]:
        return [d for d in self.diagnostics if d.severity is Severity.ERROR]

    @property
    def source_map(self) -> dict[str, str]:
        return {
            module.source.source_path: module.source.source_code
            for module in self.modules.values()
        }


class ProjectLoader:
    """Load ``.pl`` files from a project root and resolve imports.

    Import path ``a::b`` maps to ``<root>/a/b.pl`` (or
    ``<root>/a::b.pl`` / ``<root>/a.b.pl`` fallback). Project-local
    files take precedence over the bundled ``std`` modules. Public top-level
    declarations become module exports.
    """

    def __init__(
        self,
        root: str | Path,
        cfg_options: Iterable[str] = (),
    ) -> None:
        self.root = Path(root).resolve()
        self.cfg_options = normalize_cfg_options(cfg_options)
        self.modules: dict[str, LoadedModule] = {}
        self.diagnostics: list[Diagnostic] = []
        self._loading: set[str] = set()
        self._analyzing: set[str] = set()

    def load(self, entry: str | Path) -> ProjectResult:
        entry_path = Path(entry)
        if not entry_path.is_absolute():
            entry_path = self.root / entry_path
        entry_path = entry_path.resolve()
        entry_id = self._module_id_for(entry_path)
        self._load_file(entry_path, entry_id)
        self._collect_and_reparse_macros()
        for module_id in list(self.modules):
            self._analyze_module(module_id)
        return ProjectResult(entry=entry_id, modules=dict(self.modules), diagnostics=list(self.diagnostics))

    def _module_id_for(self, path: Path) -> str:
        try:
            relative = path.relative_to(self.root)
        except ValueError:
            return path.stem
        parts = list(relative.with_suffix("").parts)
        return "::".join(parts)

    def _resolve_module_path(self, parts: tuple[str, ...]) -> Path | None:
        search_roots = [self.root]
        if parts and parts[0] == "std":
            search_roots.append(Path(__file__).resolve().parent / "stdlib")

        for search_root in search_roots:
            candidates = [
                search_root.joinpath(*parts).with_suffix(".pl"),
                search_root / ("::".join(parts) + ".pl"),
                search_root / (".".join(parts) + ".pl"),
            ]
            if len(parts) == 1:
                candidates.append(search_root / (parts[0] + ".pl"))
            for candidate in candidates:
                if candidate.is_file():
                    return candidate.resolve()
        return None

    def _load_file(self, path: Path, module_id: str) -> LoadedModule | None:
        if module_id in self.modules:
            return self.modules[module_id]
        if module_id in self._loading:
            return None
        self._loading.add(module_id)
        source = Source.new(str(path))
        parser_result = Parser(
            source,
            module=True,
            cfg_options=self.cfg_options,
        ).parse()
        module = LoadedModule(module_id=module_id, path=path, source=source, parser_result=parser_result)
        if parser_result.error is not None:
            self.diagnostics.append(
                parser_result.diagnostic
                or Diagnostic(
                    parser_result.error,
                    severity=Severity.ERROR,
                    source_path=str(path),
                    line=parser_result.line or None,
                    column=parser_result.column or None,
                    code="E0002",
                )
            )
            self.modules[module_id] = module
            self._loading.discard(module_id)
            return module
        module.node = parser_result.node
        assert parser_result.node is not None
        try:
            filter_cfg_node(module.node, self.cfg_options)
        except CfgError as error:
            self._record_cfg_error(path, error)
            self.modules[module_id] = module
            self._loading.discard(module_id)
            return module
        module.macros = {
            statement.name: statement
            for statement in parser_result.node.statements.statements
            if isinstance(statement, MacroDeclarationStatement)
        }
        for imp in parser_result.node.imports:
            target_id = "::".join(imp.module_path.parts)
            target_path = self._resolve_module_path(imp.module_path.parts)
            if target_path is None:
                self.diagnostics.append(
                    Diagnostic(
                        f"unknown module '{target_id}'",
                        severity=Severity.ERROR,
                        source_path=str(path),
                        line=imp.line or None,
                        column=imp.column or None,
                        end_line=imp.end_line or None,
                        end_column=imp.end_column or None,
                        code="E0003",
                    )
                )
            else:
                self._load_file(target_path, target_id)
        self._loading.discard(module_id)
        self.modules[module_id] = module
        return module

    def _collect_and_reparse_macros(self) -> None:
        """Collect macro declarations, then reparse modules with imported macros bound."""
        for module in self.modules.values():
            if module.node is not None:
                module.macros = {
                    statement.name: statement
                    for statement in module.node.statements.statements
                    if isinstance(statement, MacroDeclarationStatement)
                }
        for module_id, module in list(self.modules.items()):
            if module.node is None:
                continue
            imported: dict = {}
            for imp in module.node.imports:
                target = self.modules.get("::".join(imp.module_path.parts))
                if target is None:
                    continue
                for imported_name in imp.names:
                    declaration = target.macros.get(imported_name)
                    if declaration is not None:
                        imported[imported_name] = declaration
            if not imported:
                continue
            reparsed = Parser(
                module.source,
                module=True,
                imported_macros=imported,
                cfg_options=self.cfg_options,
            ).parse()
            if reparsed.error is None and reparsed.node is not None:
                try:
                    filter_cfg_node(reparsed.node, self.cfg_options)
                except CfgError as error:
                    self._record_cfg_error(module.path, error)
                    continue
                module.parser_result = reparsed
                module.node = reparsed.node
                module.result = None

    def _record_cfg_error(self, path: Path, error: CfgError) -> None:
        node = error.node
        self.diagnostics.append(
            Diagnostic(
                str(error),
                severity=Severity.ERROR,
                source_path=str(path),
                line=getattr(node, "line", None) or None,
                column=getattr(node, "column", None) or None,
                end_line=getattr(node, "end_line", None) or None,
                end_column=getattr(node, "end_column", None) or None,
                code="E0004",
            )
        )

    def _analyze_module(self, module_id: str) -> SemanticResult | None:
        module = self.modules.get(module_id)
        if module is None or module.result is not None:
            return module.result if module is not None else None
        if module_id in self._analyzing or module.node is None:
            return None
        self._analyzing.add(module_id)
        import_scopes = {}
        for imp in module.node.imports:
            target_id = "::".join(imp.module_path.parts)
            target = self.modules.get(target_id)
            if target is not None and target_id not in self._analyzing:
                self._analyze_module(target_id)
                target = self.modules.get(target_id)
            if target is not None and target.analyzer is not None and target.analyzer.root is not None:
                import_scopes[target_id] = target.analyzer.root
        analyzer = SemanticAnalyzer(modules=import_scopes)
        result = analyzer.analyze(module.node)
        module.analyzer = analyzer
        module.result = result
        if analyzer.root is not None:
            module.exports = {
                name: symbol
                for name, symbol in analyzer.root.symbols.items()
                if symbol.kind is not SymbolKind.IMPORT and symbol.visibility == "pub"
            }
        self.diagnostics.extend(result.diagnostics)
        self._analyzing.discard(module_id)
        return result
