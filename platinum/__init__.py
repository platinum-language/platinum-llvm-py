from collections.abc import Sequence
from pathlib import Path
import sys

from platinum.diagnostics import (
    Diagnostic,
    DiagnosticLabel,
    DiagnosticRenderer,
    Severity,
    SourceSpan,
    render_diagnostic,
)
from platinum.lexer import Lexer, LexerResult, Token, TokenKind, Source
from platinum.parser import Parser, ParserResult
from platinum.parser import ast
from platinum.semantic import (
    SemanticAnalyzer,
    SemanticDiagnostic,
    SemanticResult,
    SemanticType,
    BUILTIN_TYPES,
)
from platinum.debug import DebugReporter
from platinum.cfg import normalize_cfg_options, parse_cfg_option
from platinum.project import ProjectLoader, LoadedModule, ProjectResult
from platinum.macros import BUILTIN_MACROS, BuiltinMacro, DEBUG_PRINTER, DebugPrinter, MacroRegistry
from platinum.ir import (
    IrModule,
    IrFunction,
    IrBlock,
    IrInstruction,
    IrValue,
    IrType,
    IrPhiIncoming,
    IrLoweringError,
    lower_module,
    lower_project,
    LLVMBackendError,
    NativeLinkError,
    JitError,
    emit_llvm_ir,
    emit_object,
    link_executable,
    run_module,
    verify_llvm_ir,
    print_ir,
)
from platinum.parser.ast import (
    NamePath,
    Type,
    TupleType,
    FuncType,
    UnionType,
    EnumSubsetType,
    PointerType,
    ReferenceType,
    ArrayType,
    Attribute,
    LambdaExpression,
    Node,
    Statement,
    ExpressionStatement,
    BlockStatement,
    ImportStatement,
    ModuleStatement,
    DeclareFunctionStatement,
    FuncParams,
    PositionalArgument,
    DefaultArgument,
    VariableDeclarationStatement,
    IfStatement,
    WhileStatement,
    ForStatement,
    LoopStatement,
    ReturnStatement,
    BreakStatement,
    ContinueStatement,
    ClassStatement,
    StructStatement,
    Field,
    EnumStatement,
    EnumVariant,
    InterfaceStatement,
    TypeAliasStatement,
    DoWhileStatement,
    Expression,
    LiteralExpression,
    NameExpression,
    MemberExpression,
    IndexExpression,
    AssignmentExpression,
    AssignmentOperator,
    UnaryExpression,
    UnaryOperator,
    BinaryExpression,
    BinaryOperator,
    TernaryExpression,
    CallExpression,
    MacroInvocationExpression,
)

__all__ = [
    "Diagnostic", "DiagnosticLabel", "DiagnosticRenderer", "Severity",
    "SourceSpan", "render_diagnostic",
    "Lexer", "LexerResult", "Token", "TokenKind", "Source",
    "Parser", "ParserResult",
    "NamePath", "Type", "TupleType", "FuncType", "UnionType", "EnumSubsetType",
    "PointerType", "ReferenceType", "ArrayType", "Attribute", "LambdaExpression", "Node", "Statement",
    "ExpressionStatement", "BlockStatement", "ImportStatement", "ModuleStatement",
    "DeclareFunctionStatement", "FuncParams", "PositionalArgument", "DefaultArgument",
    "VariableDeclarationStatement", "IfStatement", "WhileStatement", "ForStatement",
    "LoopStatement", "ReturnStatement", "BreakStatement", "ContinueStatement",
    "ClassStatement", "StructStatement", "Field", "EnumStatement", "EnumVariant",
    "InterfaceStatement", "TypeAliasStatement", "DoWhileStatement",
    "Expression", "LiteralExpression", "NameExpression",
    "MemberExpression", "IndexExpression",
    "AssignmentExpression", "AssignmentOperator",
    "UnaryExpression", "UnaryOperator",
    "BinaryExpression", "BinaryOperator", "TernaryExpression", "CallExpression",
    "ast",
    "SemanticAnalyzer", "SemanticDiagnostic", "SemanticResult",
    "SemanticType", "BUILTIN_TYPES",
    "DebugReporter",
    "ProjectLoader", "LoadedModule", "ProjectResult",
    "MacroInvocationExpression",
    "BUILTIN_MACROS", "BuiltinMacro", "DEBUG_PRINTER", "DebugPrinter", "MacroRegistry",
    "IrModule", "IrFunction", "IrBlock", "IrInstruction", "IrValue", "IrType", "IrPhiIncoming",
    "IrLoweringError", "lower_module", "LLVMBackendError", "emit_llvm_ir", "emit_object",
    "lower_project", "verify_llvm_ir", "print_ir", "JitError", "run_module",
    "NativeLinkError", "link_executable",
]
code = r"""
import std;

# Sample Platinum LLVM code to be lexed and tested
# This is the first version

#*
    Hello
*#

#*
syntax:
func func_name func_args -> return_type statement

func_name is optional if no it is lambda
func_args is optional if no it has no arguments
return_type is optional if no it returns nothing
statement should return something if it has return_type
*#

func main -> i32 {
    # You are supposed to write the types it's not automatical now
    let x: i32 = 42;
    let y: f64 = 1.0f64;
    std::print("Hello, world!");
    return 0;
}
"""

def _demo_source() -> Source:
    """Load examples/demo.pl when available, else the embedded snippet."""
    example = Path(__file__).resolve().parent.parent / "examples" / "demo.pl"
    if example.is_file():
        return Source.new(str(example))
    return Source(source_path="<embedded>", source_code=code)


def test_run() -> None:
    source = _demo_source()
    print(f"Hello from platinum-llvm! Source: {source.source_path}")
    print("=" * 50)
    print("Lexer:")
    lexer = Lexer(source)
    for result in lexer:
        if result.error:
            print(f"Error: {result.error}")
            break
        else:
            print(f"Token: {result.token}")

    print("=" * 50)
    print("Parser:")
    parser = Parser(source, module=True)
    result = parser.parse()
    if result.error:
        print(f"Parse Error: {result.error}")
    else:
        print(f"AST: {result.node}")


class _SourceProjectError(ValueError):
    """Raised when a source path cannot be loaded as a project entry."""


def _renderer_for_color(color: str) -> DiagnosticRenderer:
    enabled = True if color == "always" else False if color == "never" else None
    return DiagnosticRenderer(color=enabled, stream=sys.stderr)


def _exception_diagnostic(
    error: Exception,
    code: str,
    source_path: str | None = None,
) -> Diagnostic:
    diagnostic = getattr(error, "diagnostic", None)
    if isinstance(diagnostic, Diagnostic):
        if diagnostic.source_path != "<unknown>" or source_path is None:
            return diagnostic
        return Diagnostic(
            diagnostic.message,
            severity=diagnostic.severity,
            source_path=source_path,
            line=diagnostic.line,
            column=diagnostic.column,
            end_line=diagnostic.end_line,
            end_column=diagnostic.end_column,
            code=diagnostic.code or code,
            labels=diagnostic.labels,
            notes=diagnostic.notes,
            helps=diagnostic.helps,
        )
    return Diagnostic(
        str(error),
        source_path=source_path or "<unknown>",
        code=code,
    )


def _project_for_source(
    source_file: str,
    project_root: str | None,
    cfg_options: Sequence[str] = (),
) -> ProjectResult:
    source_path = Path(source_file).resolve()
    root = Path(project_root).resolve() if project_root else source_path.parent
    if not source_path.is_file():
        raise _SourceProjectError(f"source file '{source_path}' does not exist.")
    try:
        entry = source_path.relative_to(root)
    except ValueError as error:
        raise _SourceProjectError(
            f"source file '{source_path}' is outside project root '{root}'."
        ) from error
    return ProjectLoader(root, cfg_options).load(entry)


def _run_source_file(
    source_file: str,
    project_root: str | None,
    entry_point: str,
    color: str = "auto",
    libraries: Sequence[str] = (),
    library_paths: Sequence[str] = (),
    program_arguments: Sequence[str] = (),
    cfg_options: Sequence[str] = (),
) -> int:
    import sys

    renderer = _renderer_for_color(color)
    try:
        project = _project_for_source(source_file, project_root, cfg_options)
    except _SourceProjectError as error:
        diagnostic = Diagnostic(
            str(error),
            source_path=source_file,
            code="E0003",
        )
        print(renderer.render(diagnostic), file=sys.stderr)
        return 1

    if not project.ok:
        print(
            renderer.render_many(project.errors, project.source_map),
            file=sys.stderr,
        )
        return 1

    try:
        result = run_module(
            lower_project(project),
            entry_point=entry_point,
            program_arguments=(source_file, *program_arguments),
            libraries=libraries,
            library_paths=library_paths,
        )
    except (IrLoweringError, LLVMBackendError, JitError) as error:
        code = (
            "E2000"
            if isinstance(error, IrLoweringError)
            else "E3000"
            if isinstance(error, LLVMBackendError)
            else "E5000"
        )
        diagnostic = _exception_diagnostic(error, code, source_file)
        print(renderer.render(diagnostic, project.source_map), file=sys.stderr)
        return 1
    return result if isinstance(result, int) else 0


def _compile_source_file(
    source_file: str,
    project_root: str | None,
    output: str | None,
    emit: str,
    color: str = "auto",
    libraries: Sequence[str] = (),
    static_libraries: Sequence[str] = (),
    library_paths: Sequence[str] = (),
    cfg_options: Sequence[str] = (),
) -> int:
    import os
    import sys

    renderer = _renderer_for_color(color)
    try:
        project = _project_for_source(source_file, project_root, cfg_options)
    except _SourceProjectError as error:
        diagnostic = Diagnostic(
            str(error),
            source_path=source_file,
            code="E0003",
        )
        print(renderer.render(diagnostic), file=sys.stderr)
        return 1
    if not project.ok:
        print(
            renderer.render_many(project.errors, project.source_map),
            file=sys.stderr,
        )
        return 1

    source_path = Path(source_file).resolve()
    suffixes = {
        "llvm-ir": ".ll",
        "object": ".obj" if os.name == "nt" else ".o",
        "exe": ".exe" if os.name == "nt" else "",
    }
    output_path = (
        Path(output).resolve()
        if output
        else source_path.with_suffix(suffixes[emit])
    )
    if output_path == source_path:
        diagnostic = Diagnostic(
            "output path must not overwrite the source file",
            source_path=str(source_path),
            code="E0003",
        )
        print(renderer.render(diagnostic), file=sys.stderr)
        return 1
    if emit != "exe" and (libraries or static_libraries or library_paths):
        diagnostic = Diagnostic(
            "library options are only supported with --emit exe",
            source_path=str(source_path),
            code="E0003",
        )
        print(renderer.render(diagnostic), file=sys.stderr)
        return 1

    try:
        module = lower_project(project)
        if emit == "llvm-ir":
            output_path.write_text(emit_llvm_ir(module), encoding="utf-8")
        elif emit == "object":
            output_path.write_bytes(emit_object(module))
        else:
            link_executable(
                module,
                output_path,
                libraries=libraries,
                static_libraries=static_libraries,
                library_paths=library_paths,
            )
    except (IrLoweringError, LLVMBackendError, NativeLinkError, OSError) as error:
        code = (
            "E2000"
            if isinstance(error, IrLoweringError)
            else "E3000"
            if isinstance(error, LLVMBackendError)
            else "E4000"
            if isinstance(error, NativeLinkError)
            else "E0003"
        )
        diagnostic = _exception_diagnostic(error, code, str(source_path))
        print(renderer.render(diagnostic, project.source_map), file=sys.stderr)
        return 1

    print(f"Compiled {source_path} to {output_path} ({emit}).")
    return 0


def main() -> int | None:
    import argparse
    import sys
    from time import perf_counter

    parser = argparse.ArgumentParser(prog="platinum")
    parser.add_argument(
        "-d",
        "--debug",
        action="store_true",
        help="Print lexer, parser, semantic analyzer, AST, and timing details.",
    )
    parser.add_argument(
        "-f",
        "--file",
        dest="source_file",
        help="Platinum source file to analyze.",
    )
    parser.add_argument(
        "--project-root",
        help="Project root used to resolve local and bundled module imports.",
    )
    parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="Color diagnostics (default: auto; respects NO_COLOR).",
    )
    parser.add_argument(
        "--cfg",
        action="append",
        default=[],
        type=parse_cfg_option,
        metavar="NAME[=VALUE]",
        help="Add a conditional-compilation option (repeatable).",
    )
    parser.add_argument("--no-files", action="store_true", help="Hide project file statistics.")
    parser.add_argument("--no-lexer", action="store_true", help="Hide lexer statistics.")
    parser.add_argument("--no-tokens", action="store_true", help="Hide the lexer token stream.")
    parser.add_argument("--no-parser", action="store_true", help="Hide parser statistics.")
    parser.add_argument("--no-ast", action="store_true", help="Hide the parser AST.")
    parser.add_argument("--no-semantic", action="store_true", help="Hide semantic analyzer diagnostics.")
    parser.add_argument("--no-summary", action="store_true", help="Hide the phase summary.")
    parser.add_argument(
        "--log",
        nargs="?",
        const=".debug/platinum.log",
        default=None,
        metavar="PATH",
        help="Write debug output to a log file (.debug/platinum.log by default).",
    )
    subparsers = parser.add_subparsers(dest="command")
    run_parser = subparsers.add_parser(
        "run",
        help="Compile and run a Platinum source file through MCJIT.",
    )
    run_parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default=argparse.SUPPRESS,
        help="Color diagnostics (default: auto; respects NO_COLOR).",
    )
    run_parser.add_argument(
        "--cfg",
        action="append",
        default=argparse.SUPPRESS,
        type=parse_cfg_option,
        metavar="NAME[=VALUE]",
        help="Add a conditional-compilation option (repeatable).",
    )
    run_parser.add_argument(
        "run_source_file",
        help="Platinum source file to execute.",
    )
    run_parser.add_argument(
        "--project-root",
        dest="run_project_root",
        help="Project root used to resolve local and bundled module imports.",
    )
    run_parser.add_argument(
        "--entry-point",
        default="main",
        help="IR function to execute (default: main).",
    )
    run_parser.add_argument(
        "--program-arg",
        action="append",
        default=[],
        metavar="ARG",
        help="Argument passed to main after argv[0] (repeatable).",
    )
    run_parser.add_argument(
        "--link-lib",
        action="append",
        default=[],
        metavar="NAME",
        help="Load a shared library for external C ABI functions (repeatable).",
    )
    run_parser.add_argument(
        "-L",
        "--library-path",
        action="append",
        default=[],
        metavar="DIR",
        help="Search directory for shared libraries (repeatable).",
    )
    compile_parser = subparsers.add_parser(
        "compile",
        help=(
            "Compile a Platinum source file to LLVM IR, an object file, "
            "or an executable."
        ),
    )
    compile_parser.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default=argparse.SUPPRESS,
        help="Color diagnostics (default: auto; respects NO_COLOR).",
    )
    compile_parser.add_argument(
        "--cfg",
        action="append",
        default=argparse.SUPPRESS,
        type=parse_cfg_option,
        metavar="NAME[=VALUE]",
        help="Add a conditional-compilation option (repeatable).",
    )
    compile_parser.add_argument(
        "compile_source_file",
        help="Platinum source file to compile.",
    )
    compile_parser.add_argument(
        "--project-root",
        dest="compile_project_root",
        help="Project root used to resolve local and bundled module imports.",
    )
    compile_parser.add_argument(
        "--emit",
        choices=("llvm-ir", "object", "exe"),
        default="exe",
        help="Output format (default: exe).",
    )
    compile_parser.add_argument(
        "-o",
        "--output",
        dest="compile_output",
        help="Output path (defaults to the source file with the format's extension).",
    )
    compile_parser.add_argument(
        "--link-lib",
        action="append",
        default=[],
        metavar="NAME",
        help="Link a shared library (repeatable).",
    )
    compile_parser.add_argument(
        "--link-static",
        action="append",
        default=[],
        metavar="NAME",
        help="Link a static library archive (repeatable).",
    )
    compile_parser.add_argument(
        "-L",
        "--library-path",
        action="append",
        default=[],
        metavar="DIR",
        help="Search directory for libraries (repeatable).",
    )
    args = parser.parse_args()

    if args.command == "run":
        return _run_source_file(
            args.run_source_file,
            args.run_project_root or args.project_root,
            args.entry_point,
            args.color,
            libraries=args.link_lib,
            library_paths=args.library_path,
            program_arguments=args.program_arg,
            cfg_options=args.cfg,
        )
    if args.command == "compile":
        return _compile_source_file(
            args.compile_source_file,
            args.compile_project_root or args.project_root,
            args.compile_output,
            args.emit,
            args.color,
            libraries=args.link_lib,
            static_libraries=args.link_static,
            library_paths=args.library_path,
            cfg_options=args.cfg,
        )

    renderer = _renderer_for_color(args.color)
    try:
        source = Source.new(args.source_file) if args.source_file else _demo_source()
    except OSError as error:
        diagnostic = Diagnostic(
            f"cannot read source file: {error}",
            source_path=args.source_file,
            code="E0003",
        )
        print(renderer.render(diagnostic), file=sys.stderr)
        return 1

    log_file = args.log
    if args.log is not None and args.log == "":
        log_file = ".debug/platinum.log"
    reporter = DebugReporter(
        enabled=args.debug,
        show_files=not args.no_files,
        show_lexer=not args.no_lexer,
        show_tokens=not args.no_tokens,
        show_parser=not args.no_parser,
        show_ast=not args.no_ast,
        show_semantic=not args.no_semantic,
        show_summary=not args.no_summary,
        log_file=log_file,
    )
    source_map = {source.source_path: source.source_code}
    if args.debug:
        reporter.print_header()
        reporter.print_files(Path(__file__).resolve().parent.parent)
        reporter.emit("[SOURCE]")
        reporter.emit(f"  path: {source.source_path}")
        reporter.emit(f"  bytes: {len(source.source_code.encode('utf-8'))}")
        reporter.emit(f"  chars: {len(source.source_code)}")

    lexer_started = perf_counter()
    lexer_results = list(Lexer(source))
    lexer_elapsed = (perf_counter() - lexer_started) * 1000
    lexer_errors = [r.error for r in lexer_results if r.error]
    _, lexer_phase = reporter.start_phase("Lexer")
    reporter.finish_phase(
        lexer_started,
        lexer_phase,
        items=len(lexer_results),
        errors=[error for error in lexer_errors if error],
    )
    if args.debug:
        reporter.print_lexer(lexer_results, lexer_elapsed, source_map)

    parser_started = perf_counter()
    parser_result = Parser(
        source,
        module=True,
        cfg_options=normalize_cfg_options(args.cfg),
    ).parse()
    parser_elapsed = (perf_counter() - parser_started) * 1000
    parser_errors = [] if parser_result.error is None else [parser_result.error]
    _, parser_phase = reporter.start_phase("Parser")
    reporter.finish_phase(
        parser_started,
        parser_phase,
        items=1,
        errors=parser_errors,
    )
    if args.debug:
        reporter.print_parser(
            parser_result.node,
            parser_result.error,
            parser_elapsed,
            parser_result.diagnostic,
            source_map,
        )

    if parser_result.error is None:
        semantic_started = perf_counter()
        source_path = Path(source.source_path)
        if source_path.is_file():
            resolved_source = source_path.resolve()
            project_root = (
                Path(args.project_root).resolve()
                if args.project_root
                else resolved_source.parent
            )
            try:
                entry_path = resolved_source.relative_to(project_root)
            except ValueError:
                diagnostic = Diagnostic(
                    f"source file '{resolved_source}' is outside project root "
                    f"'{project_root}'",
                    source_path=str(resolved_source),
                    code="E0003",
                )
                print(renderer.render(diagnostic), file=sys.stderr)
                return 1
            project_result = ProjectLoader(
                project_root,
                args.cfg,
            ).load(entry_path)
            source_map = project_result.source_map
            semantic_result = SemanticResult(
                ok=project_result.ok,
                diagnostics=project_result.diagnostics,
            )
            semantic_items = sum(
                len(module.node.statements.statements)
                for module in project_result.modules.values()
                if module.node is not None
            )
        else:
            semantic_result = SemanticAnalyzer().analyze(parser_result.node)
            semantic_items = len(parser_result.node.statements.statements)
        semantic_elapsed = (perf_counter() - semantic_started) * 1000
        semantic_errors = [str(diagnostic) for diagnostic in semantic_result.errors]
        _, semantic_phase = reporter.start_phase("Semantic")
        reporter.finish_phase(
            semantic_started,
            semantic_phase,
            items=semantic_items,
            errors=semantic_errors,
        )
        if args.debug:
            reporter.print_semantic(
                semantic_result,
                semantic_elapsed,
                source_map,
            )
        else:
            if semantic_result.errors:
                print(
                    renderer.render_many(semantic_result.errors, source_map),
                    file=sys.stderr,
                )
                return 1
            else:
                print(f"AST: {parser_result.node}")
    else:
        if parser_result.diagnostic is not None:
            diagnostic = parser_result.diagnostic
        else:
            diagnostic = Diagnostic(
                parser_result.error or "failed to parse source",
                source_path=source.source_path,
                line=parser_result.line or None,
                column=parser_result.column or None,
                code="E0002",
            )
        print(
            renderer.render(
                diagnostic,
                {source.source_path: source.source_code},
            ),
            file=sys.stderr,
        )
        return 1

    if args.debug:
        reporter.print_summary()
        return 1 if parser_result.error is not None else 0
    return 0

