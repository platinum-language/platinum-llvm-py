from pathlib import Path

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
from platinum.project import ProjectLoader, LoadedModule, ProjectResult
from platinum.macros import BUILTIN_MACROS, BuiltinMacro, DEBUG_PRINTER, DebugPrinter, MacroRegistry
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
    """Load examples/demo.platinum when available, else the embedded snippet."""
    example = Path(__file__).resolve().parent.parent / "examples" / "demo.platinum"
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

def main() -> None:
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
    args = parser.parse_args()

    if args.source_file:
        source = Source.new(args.source_file)
    else:
        source = _demo_source()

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
        reporter.print_lexer(lexer_results, lexer_elapsed)

    parser_started = perf_counter()
    parser_result = Parser(source, module=True).parse()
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
        reporter.print_parser(parser_result.node, parser_result.error, parser_elapsed)

    if parser_result.error is None:
        semantic_started = perf_counter()
        semantic_result = SemanticAnalyzer().analyze(parser_result.node)
        semantic_elapsed = (perf_counter() - semantic_started) * 1000
        semantic_errors = [str(diagnostic) for diagnostic in semantic_result.errors]
        _, semantic_phase = reporter.start_phase("Semantic")
        reporter.finish_phase(
            semantic_started,
            semantic_phase,
            items=len(parser_result.node.statements.statements),
            errors=semantic_errors,
        )
        if args.debug:
            reporter.print_semantic(semantic_result, semantic_elapsed)
        else:
            if semantic_result.errors:
                for diagnostic in semantic_result.errors:
                    print(diagnostic)
            else:
                print(f"AST: {parser_result.node}")
    else:
        location = parser_result.error
        if parser_result.line or parser_result.column:
            location = f"{parser_result.line}:{parser_result.column}: {parser_result.error}"
        print(f"Parse Error: {location}")
        return

    if args.debug:
        reporter.print_summary()

