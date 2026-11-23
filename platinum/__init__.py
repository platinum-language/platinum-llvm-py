from pathlib import Path

from platinum.lexer import Lexer, LexerResult, Token, TokenKind, Source
from platinum.parser import Parser, ParserResult
from platinum.parser import ast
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
    AssignmentExpression,
    AssignmentOperator,
    UnaryExpression,
    UnaryOperator,
    BinaryExpression,
    BinaryOperator,
    TernaryExpression,
    CallExpression,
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
    "AssignmentExpression", "AssignmentOperator",
    "UnaryExpression", "UnaryOperator",
    "BinaryExpression", "BinaryOperator", "TernaryExpression", "CallExpression",
    "ast",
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
    test_run()

