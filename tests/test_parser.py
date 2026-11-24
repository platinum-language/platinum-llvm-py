import unittest
from pathlib import Path

from platinum.lexer import Lexer, Source, TokenKind
from platinum.parser import Parser, ParserResult
from platinum.parser import ast


class ParserTests(unittest.TestCase):
    def parse(self, source: str) -> ParserResult:
        parser = Parser(Source(source_path="<test>", source_code=source), module=True)
        return parser.parse()

    def test_parse_error_carries_position(self) -> None:
        result = self.parse("func f {\n  return 1 $\n}")
        self.assertIsNotNone(result.error)
        self.assertEqual(result.line, 2)
        self.assertEqual(result.column, 12)

    def test_parse_empty_module(self) -> None:
        result = self.parse("")
        self.assertIsNone(result.error)
        self.assertIsInstance(result.node, ast.ModuleStatement)
        self.assertEqual(result.node.statements.statements, [])

    def test_parse_import_statement(self) -> None:
        result = self.parse("import std::io;")
        self.assertIsNone(result.error)
        module = result.node
        self.assertEqual(len(module.imports), 1)
        self.assertEqual(module.imports[0].module_path.parts, ("std", "io"))
        self.assertIsNone(module.imports[0].alias)

    def test_parse_import_with_alias(self) -> None:
        result = self.parse("import std::io as io;")
        self.assertIsNone(result.error)
        module = result.node
        self.assertEqual(len(module.imports), 1)
        self.assertEqual(module.imports[0].module_path.parts, ("std", "io"))
        self.assertEqual(module.imports[0].alias, "io")

    def test_parse_function_statement(self) -> None:
        source = 'func main -> i32 { return 0; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        self.assertEqual(len(module.statements.statements), 1)
        func = module.statements.statements[0]
        self.assertIsInstance(func, ast.DeclareFunctionStatement)
        self.assertEqual(func.name, "main")
        self.assertIsNotNone(func.return_type)
        self.assertEqual(func.return_type.name_path.parts, ("i32",))

    def test_parse_function_with_params(self) -> None:
        source = 'func add(a: i32, b: i32) -> i32 { return 0; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        self.assertEqual(len(func.parameters.positional), 2)
        self.assertEqual(func.parameters.positional[0].name, "a")
        self.assertEqual(func.parameters.positional[0].type.name_path.parts, ("i32",))
        self.assertEqual(func.parameters.positional[1].name, "b")
        self.assertEqual(func.parameters.positional[1].type.name_path.parts, ("i32",))

    def test_parse_variable_declaration(self) -> None:
        source = 'func main -> i32 { let x: i32 = 42; return 0; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        self.assertEqual(len(body.statements), 2)
        decl = body.statements[0]
        self.assertIsInstance(decl, ast.VariableDeclarationStatement)
        self.assertEqual(decl.keyword, "let")
        self.assertEqual(decl.name, "x")
        self.assertIsNotNone(decl.var_type)
        self.assertEqual(decl.var_type.name_path.parts, ("i32",))
        self.assertIsNotNone(decl.initializer)

    def test_parse_if_statement(self) -> None:
        source = 'func main -> i32 { if true { return 1; } else { return 0; } }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        self.assertEqual(len(body.statements), 1)
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.IfStatement)
        self.assertIsNotNone(stmt.else_branch)

    def test_parse_while_statement(self) -> None:
        source = 'func main -> i32 { while true { break; } return 0; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        self.assertEqual(len(body.statements), 2)
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.WhileStatement)

    def test_parse_for_statement(self) -> None:
        source = 'func main -> i32 { for (let i: i32 = 0; i < 10; i) { continue; } return 0; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        self.assertEqual(len(body.statements), 2)
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.ForStatement)
        self.assertIsNotNone(stmt.init)
        self.assertIsNotNone(stmt.condition)
        self.assertIsNotNone(stmt.step)

    def test_parse_loop_statement(self) -> None:
        source = 'func main -> i32 { loop { break; } return 0; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        self.assertEqual(len(body.statements), 2)
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.LoopStatement)

    def test_parse_return_statement(self) -> None:
        source = 'func main -> i32 { return 42; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        self.assertEqual(len(body.statements), 1)
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.ReturnStatement)
        self.assertIsNotNone(stmt.value)

    def test_parse_return_statement_no_value(self) -> None:
        source = 'func main -> void { return; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.ReturnStatement)
        self.assertIsNone(stmt.value)

    def test_parse_return_statement_no_value2(self) -> None:
        source = 'func main { return; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.ReturnStatement)
        self.assertIsNone(stmt.value)

    def test_parse_break_statement(self) -> None:
        source = 'func main -> i32 { break; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.BreakStatement)

    def test_parse_continue_statement(self) -> None:
        source = 'func main -> i32 { continue; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.ContinueStatement)

    def test_parse_binary_expression(self) -> None:
        source = 'func main -> i32 { return 1 + 2; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.ReturnStatement)
        expr = stmt.value
        self.assertIsInstance(expr, ast.BinaryExpression)
        self.assertEqual(expr.operator, ast.BinaryOperator.ADDITION)

    def test_parse_unary_expression(self) -> None:
        source = 'func main -> i32 { return -42; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.ReturnStatement)
        expr = stmt.value
        self.assertIsInstance(expr, ast.UnaryExpression)
        self.assertEqual(expr.operator, ast.UnaryOperator.NEGATION)

    def test_parse_ternary_expression(self) -> None:
        source = 'func main -> i32 { return true ? 1 : 0; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.ReturnStatement)
        expr = stmt.value
        self.assertIsInstance(expr, ast.TernaryExpression)

    def test_parse_logical_or(self) -> None:
        source = 'func main -> i32 { return true || false; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        expr = stmt.value
        self.assertIsInstance(expr, ast.BinaryExpression)
        self.assertEqual(expr.operator, ast.BinaryOperator.LOGIC_OR)

    def test_parse_logical_and(self) -> None:
        source = 'func main -> i32 { return true && false; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        expr = stmt.value
        self.assertIsInstance(expr, ast.BinaryExpression)
        self.assertEqual(expr.operator, ast.BinaryOperator.LOGIC_AND)

    def test_parse_equality(self) -> None:
        source = 'func main -> i32 { return 1 == 2; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        expr = stmt.value
        self.assertIsInstance(expr, ast.BinaryExpression)
        self.assertEqual(expr.operator, ast.BinaryOperator.EQUAL)

    def test_parse_comparison(self) -> None:
        source = 'func main -> i32 { return 1 < 2; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        expr = stmt.value
        self.assertIsInstance(expr, ast.BinaryExpression)
        self.assertEqual(expr.operator, ast.BinaryOperator.LESS)

    def test_parse_function_call(self) -> None:
        source = 'func main -> i32 { return std::print("hello"); }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        expr = stmt.value
        self.assertIsInstance(expr, ast.CallExpression)
        self.assertEqual(expr.callee.parts, ("std", "print"))
        self.assertEqual(len(expr.arguments), 1)

    def test_parse_else_if(self) -> None:
        source = 'func main -> i32 { if false { return 1; } else if true { return 2; } else { return 0; } }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        func = module.statements.statements[0]
        body = func.body
        stmt = body.statements[0]
        self.assertIsInstance(stmt, ast.IfStatement)
        self.assertIsInstance(stmt.else_branch, ast.IfStatement)

    def test_parse_operator_precedence(self) -> None:
        # true == 1 < 2 must parse as true == (1 < 2)
        source = 'func main -> i32 { return true == 1 < 2; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        expr = result.node.statements.statements[0].body.statements[0].value
        self.assertIsInstance(expr, ast.BinaryExpression)
        self.assertEqual(expr.operator, ast.BinaryOperator.EQUAL)
        self.assertIsInstance(expr.right, ast.BinaryExpression)
        self.assertEqual(expr.right.operator, ast.BinaryOperator.LESS)

    def test_parse_bitwise_operators(self) -> None:
        for op_text, op in (
            ("&", ast.BinaryOperator.BITWISE_AND),
            ("|", ast.BinaryOperator.BITWISE_OR),
            ("^", ast.BinaryOperator.BITWISE_XOR),
        ):
            with self.subTest(op=op_text):
                source = f'func main -> i32 {{ return 1 {op_text} 2; }}'
                result = self.parse(source)
                self.assertIsNone(result.error)
                expr = result.node.statements.statements[0].body.statements[0].value
                self.assertIsInstance(expr, ast.BinaryExpression)
                self.assertEqual(expr.operator, op)

    def test_parse_shift_operators(self) -> None:
        for op_text, op in (
            ("<<", ast.BinaryOperator.SHIFT_LEFT),
            (">>", ast.BinaryOperator.SHIFT_RIGHT),
            (">>>", ast.BinaryOperator.SHIFT_RIGHT_UNSIGNED),
        ):
            with self.subTest(op=op_text):
                source = f'func main -> i32 {{ return 1 {op_text} 2; }}'
                result = self.parse(source)
                self.assertIsNone(result.error)
                expr = result.node.statements.statements[0].body.statements[0].value
                self.assertIsInstance(expr, ast.BinaryExpression)
                self.assertEqual(expr.operator, op)

    def test_parse_for_without_space_after_init_semicolon(self) -> None:
        source = 'func main -> i32 { for (let i: i32 = 0;i < 10;i) { break; } return 0; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        stmt = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(stmt, ast.ForStatement)
        self.assertIsNotNone(stmt.condition)
        self.assertIsNotNone(stmt.step)

    def test_parse_ternary_missing_colon_is_error(self) -> None:
        result = self.parse('func main -> i32 { return true ? 1; }')
        self.assertIsNotNone(result.error)

    def test_parse_expression_statement_requires_semicolon(self) -> None:
        result = self.parse('func main -> i32 { foo bar; return 0; }')
        self.assertIsNotNone(result.error)

    def test_parse_assignment_statement(self) -> None:
        source = 'func main -> i32 { let x: i32 = 0; x = 5; return x; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        body = result.node.statements.statements[0].body
        stmt = body.statements[1]
        self.assertIsInstance(stmt, ast.ExpressionStatement)
        expr = stmt.expression
        self.assertIsInstance(expr, ast.AssignmentExpression)
        self.assertEqual(expr.operator, ast.AssignmentOperator.ASSIGN)
        self.assertIsInstance(expr.target, ast.NameExpression)
        self.assertEqual(expr.target.path.parts, ("x",))

    def test_parse_compound_assignment(self) -> None:
        result = self.parse('func main -> i32 { let x: i32 = 0; x += 1; return x; }')
        self.assertIsNone(result.error)
        expr = result.node.statements.statements[0].body.statements[1].expression
        self.assertIsInstance(expr, ast.AssignmentExpression)
        self.assertEqual(expr.operator, ast.AssignmentOperator.ADD_ASSIGN)

    def test_parse_chained_assignment_is_right_associative(self) -> None:
        source = 'func main -> i32 { let a: i32 = 0; let b: i32 = 0; a = b = 1; return a; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        expr = result.node.statements.statements[0].body.statements[2].expression
        self.assertIsInstance(expr, ast.AssignmentExpression)
        self.assertIsInstance(expr.value, ast.AssignmentExpression)

    def test_parse_identifier_is_name_expression(self) -> None:
        result = self.parse('func main -> i32 { let x: i32 = 1; return x; }')
        self.assertIsNone(result.error)
        value = result.node.statements.statements[0].body.statements[1].value
        self.assertIsInstance(value, ast.NameExpression)
        self.assertEqual(value.path.parts, ("x",))

    def test_parse_path_identifier_is_name_expression(self) -> None:
        result = self.parse('func main -> i32 { return std::io::x; }')
        self.assertIsNone(result.error)
        value = result.node.statements.statements[0].body.statements[0].value
        self.assertIsInstance(value, ast.NameExpression)
        self.assertEqual(value.path.parts, ("std", "io", "x"))

    def test_parse_for_with_assignment_step(self) -> None:
        source = 'func main -> i32 { for (let i: i32 = 0; i < 10; i = i + 1) { break; } return 0; }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        stmt = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(stmt, ast.ForStatement)
        self.assertIsInstance(stmt.step, ast.AssignmentExpression)

    def test_parse_surfaces_lexical_error_inside_statement(self) -> None:
        result = self.parse('func main -> i32 { return 1 ` 2; }')
        self.assertIsNotNone(result.error)
        self.assertIn("Lexical error", result.error)

    def test_parse_surfaces_trailing_lexical_error(self) -> None:
        result = self.parse('func main -> i32 { return 0; } `')
        self.assertIsNotNone(result.error)
        self.assertIn("Lexical error", result.error)

    def test_sample_code(self) -> None:
        source = r"""
import std;

func main -> i32 {
    let x: i32 = 42;
    let y: f64 = 1.0f64;
    std::print("Hello, world!");
    return 0;
}
"""
        result = self.parse(source)
        self.assertIsNone(result.error)
        module = result.node
        self.assertEqual(len(module.imports), 1)
        self.assertEqual(len(module.statements.statements), 1)


    def test_parse_from_import(self) -> None:
        result = self.parse("from std::io import print, read;")
        self.assertIsNone(result.error)
        module = result.node
        self.assertEqual(len(module.imports), 1)
        imp = module.imports[0]
        self.assertEqual(imp.module_path.parts, ("std", "io"))
        self.assertEqual(imp.names, ("print", "read"))
        self.assertIsNone(imp.alias)

    def test_parse_from_import_item_aliases(self) -> None:
        result = self.parse("from lib import a as A, b as B;")
        self.assertIsNone(result.error)
        imp = result.node.imports[0]
        self.assertEqual(imp.names, ("a", "b"))
        self.assertEqual(imp.aliases, {"a": "A", "b": "B"})

    def test_parse_from_import_mixed_aliases(self) -> None:
        result = self.parse("from lib import a, b as B, c;")
        self.assertIsNone(result.error)
        imp = result.node.imports[0]
        self.assertEqual(imp.names, ("a", "b", "c"))
        self.assertEqual(imp.aliases, {"b": "B"})

    def test_parse_from_import_alias_missing_name(self) -> None:
        result = self.parse("from lib import a as ;")
        self.assertIsNotNone(result.error)

    def test_parse_from_import_duplicate_alias(self) -> None:
        result = self.parse("from lib import a as X, b as X;")
        self.assertIsNotNone(result.error)

    def test_parse_class_statement(self) -> None:
        source = 'class Circle { let radius: f64; func area() -> f64 { return 1.0f64; } }'
        result = self.parse(source)
        self.assertIsNone(result.error)
        cls = result.node.statements.statements[0]
        self.assertIsInstance(cls, ast.ClassStatement)
        self.assertEqual(cls.name, "Circle")
        self.assertEqual(len(cls.body.statements), 2)
        self.assertIsInstance(cls.body.statements[0], ast.VariableDeclarationStatement)
        self.assertIsInstance(cls.body.statements[1], ast.DeclareFunctionStatement)

    def test_parse_struct_statement(self) -> None:
        result = self.parse("struct Point { x: f64, y: f64 }")
        self.assertIsNone(result.error)
        st = result.node.statements.statements[0]
        self.assertIsInstance(st, ast.StructStatement)
        self.assertEqual(st.name, "Point")
        self.assertEqual([f.name for f in st.fields], ["x", "y"])
        self.assertEqual(st.fields[0].type.name_path.parts, ("f64",))

    def test_parse_empty_struct(self) -> None:
        result = self.parse("struct Empty {}")
        self.assertIsNone(result.error)
        st = result.node.statements.statements[0]
        self.assertIsInstance(st, ast.StructStatement)
        self.assertEqual(st.fields, [])

    def test_parse_enum_statement(self) -> None:
        result = self.parse("enum Color { Red, Green, Blue }")
        self.assertIsNone(result.error)
        en = result.node.statements.statements[0]
        self.assertIsInstance(en, ast.EnumStatement)
        self.assertEqual(en.name, "Color")
        self.assertEqual([v.name for v in en.variants], ["Red", "Green", "Blue"])
        self.assertTrue(all(v.fields == [] and v.value is None for v in en.variants))

    def test_parse_interface_statement(self) -> None:
        source = "interface Shape { func area() -> f64; func describe() -> std::string; }"
        result = self.parse(source)
        self.assertIsNone(result.error)
        iface = result.node.statements.statements[0]
        self.assertIsInstance(iface, ast.InterfaceStatement)
        self.assertEqual(iface.name, "Shape")
        self.assertEqual(len(iface.methods), 2)
        self.assertIsNone(iface.methods[0].body)
        self.assertEqual(iface.methods[1].return_type.name_path.parts, ("std", "string"))

    def test_parse_type_alias_statement(self) -> None:
        result = self.parse("type UserId = u64;")
        self.assertIsNone(result.error)
        alias = result.node.statements.statements[0]
        self.assertIsInstance(alias, ast.TypeAliasStatement)
        self.assertEqual(alias.name, "UserId")
        self.assertEqual(alias.aliased_type.name_path.parts, ("u64",))

    def test_parse_do_while_statement(self) -> None:
        source = "func main -> i32 { do { break; } while true; return 0; }"
        result = self.parse(source)
        self.assertIsNone(result.error)
        stmt = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(stmt, ast.DoWhileStatement)
        self.assertIsInstance(stmt.body, ast.BlockStatement)
        self.assertIsNotNone(stmt.condition)

    def test_parse_literal_kinds_in_expressions(self) -> None:
        cases = [
            ('"hi"', "STRING"),
            ("true", "BOOLEAN"),
            ("null", "NULL"),
            ("0x1F", "INTEGER"),
            ("1.5f32", "FLOAT"),
        ]
        for value, kind in cases:
            with self.subTest(value=value):
                result = self.parse(f"func main -> i32 {{ return {value}; }}")
                self.assertIsNone(result.error)
                lit = result.node.statements.statements[0].body.statements[0].value
                self.assertIsInstance(lit, ast.LiteralExpression)
                self.assertEqual(lit.token.kind.name, kind)

    def test_parse_variable_declaration_variants(self) -> None:
        source = "func main -> i32 { let a = 5; let b: i32; const c: i32 = 1; mut d: i32 = 2; return 0; }"
        result = self.parse(source)
        self.assertIsNone(result.error)
        body = result.node.statements.statements[0].body
        a, b, c, d = body.statements[:4]
        self.assertIsNone(a.var_type)
        self.assertIsNotNone(a.initializer)
        self.assertIsNotNone(b.var_type)
        self.assertIsNone(b.initializer)
        self.assertEqual(c.keyword, "const")
        self.assertEqual(d.keyword, "mut")

    def test_parse_default_parameter(self) -> None:
        source = "func add(a: i32, b: i32 = 10) -> i32 { return a + b; }"
        result = self.parse(source)
        self.assertIsNone(result.error)
        func = result.node.statements.statements[0]
        self.assertEqual(len(func.parameters.positional), 1)
        self.assertEqual(len(func.parameters.default), 1)
        self.assertEqual(func.parameters.default[0].name, "b")

    def test_parse_empty_function_body(self) -> None:
        result = self.parse("func f {}")
        self.assertIsNone(result.error)
        func = result.node.statements.statements[0]
        self.assertEqual(func.body.statements, [])

    def test_parse_nested_calls(self) -> None:
        result = self.parse("func main -> i32 { return f(g(1), 2); }")
        self.assertIsNone(result.error)
        call = result.node.statements.statements[0].body.statements[0].value
        self.assertIsInstance(call, ast.CallExpression)
        self.assertEqual(call.callee.parts, ("f",))
        self.assertEqual(len(call.arguments), 2)
        self.assertIsInstance(call.arguments[0], ast.CallExpression)

    def test_parse_parenthesized_precedence(self) -> None:
        result = self.parse("func main -> i32 { return (1 + 2) * 3; }")
        self.assertIsNone(result.error)
        expr = result.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.operator, ast.BinaryOperator.MULTIPLICATION)
        self.assertEqual(expr.left.operator, ast.BinaryOperator.ADDITION)

    def test_parse_multiplication_binds_tighter(self) -> None:
        result = self.parse("func main -> i32 { return 1 + 2 * 3; }")
        self.assertIsNone(result.error)
        expr = result.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.operator, ast.BinaryOperator.ADDITION)
        self.assertEqual(expr.right.operator, ast.BinaryOperator.MULTIPLICATION)

    def test_parse_unary_operators(self) -> None:
        for op_text, op in (
            ("!", ast.UnaryOperator.LOGIC_NOT),
            ("~", ast.UnaryOperator.BITWISE_NOT),
            ("+", ast.UnaryOperator.POSITIVE),
            ("-", ast.UnaryOperator.NEGATION),
            ("&", ast.UnaryOperator.POINTER_ADDRESS),
            ("*", ast.UnaryOperator.POINTER_DEREFERENCE),
        ):
            with self.subTest(op=op_text):
                result = self.parse(f"func main -> i32 {{ let x: i32 = 1; return {op_text}x; }}")
                self.assertIsNone(result.error)
                expr = result.node.statements.statements[0].body.statements[1].value
                self.assertIsInstance(expr, ast.UnaryExpression)
                self.assertEqual(expr.operator, op)

    def test_parse_chained_ternary_is_right_associative(self) -> None:
        result = self.parse("func main -> i32 { return true ? 1 : false ? 2 : 3; }")
        self.assertIsNone(result.error)
        expr = result.node.statements.statements[0].body.statements[0].value
        self.assertIsInstance(expr, ast.TernaryExpression)
        self.assertIsInstance(expr.false_expr, ast.TernaryExpression)

    def test_parse_comments_between_tokens(self) -> None:
        source = "func main -> i32 { # line comment\n let x: i32 = 1; #* block *# return x; }"
        result = self.parse(source)
        self.assertIsNone(result.error)
        body = result.node.statements.statements[0].body
        self.assertEqual(len(body.statements), 2)

    def test_parse_nested_blocks(self) -> None:
        source = "func main -> i32 { while true { for (let i: i32 = 0; i < 3; i = i + 1) { if i == 1 { break; } } } return 0; }"
        result = self.parse(source)
        self.assertIsNone(result.error)
        while_stmt = result.node.statements.statements[0].body.statements[0]
        for_stmt = while_stmt.body.statements[0]
        if_stmt = for_stmt.body.statements[0]
        self.assertIsInstance(while_stmt, ast.WhileStatement)
        self.assertIsInstance(for_stmt, ast.ForStatement)
        self.assertIsInstance(if_stmt, ast.IfStatement)

    # --- Error cases ---

    def test_error_top_level_semicolon(self) -> None:
        result = self.parse(";")
        self.assertIsNotNone(result.error)

    def test_error_unterminated_block(self) -> None:
        result = self.parse("func main -> i32 {")
        self.assertIsNotNone(result.error)

    def test_if_single_statement_branch_is_valid(self) -> None:
        result = self.parse("func main -> i32 { if true return 1; else return 0; }")
        self.assertIsNone(result.error)
        stmt = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(stmt, ast.IfStatement)
        self.assertIsInstance(stmt.then_branch, ast.ReturnStatement)
        self.assertIsInstance(stmt.else_branch, ast.ReturnStatement)

    def test_error_let_without_name(self) -> None:
        result = self.parse("func main -> i32 { let = 1; }")
        self.assertIsNotNone(result.error)

    def test_error_call_missing_closing_paren(self) -> None:
        result = self.parse("func main -> i32 { return g(1; }")
        self.assertIsNotNone(result.error)

    def test_error_missing_type_after_colon(self) -> None:
        result = self.parse("func main -> i32 { let x: ; }")
        self.assertIsNotNone(result.error)

    def test_error_invalid_import(self) -> None:
        result = self.parse("import 123;")
        self.assertIsNotNone(result.error)

    def test_error_from_import_without_names(self) -> None:
        result = self.parse("from std::io import ;")
        self.assertIsNotNone(result.error)

    def test_error_struct_field_without_type(self) -> None:
        result = self.parse("struct S { x }")
        self.assertIsNotNone(result.error)

    def test_error_interface_requires_func_signatures(self) -> None:
        result = self.parse("interface I { let x: i32; }")
        self.assertIsNotNone(result.error)

    # --- New language features ---

    def test_parse_lambda_as_value(self) -> None:
        result = self.parse(
            "func main -> i32 { let f = func(x: i32) -> i32 { return x + 1; }; return f(1); }"
        )
        self.assertIsNone(result.error)
        body = result.node.statements.statements[0].body
        decl = body.statements[0]
        self.assertIsInstance(decl.initializer, ast.LambdaExpression)
        ret = body.statements[1].value
        self.assertIsInstance(ret, ast.CallExpression)

    def test_parse_lambda_as_argument(self) -> None:
        result = self.parse(
            "func main -> i32 { return apply(func(x: i32) -> i32 { return x * 2; }, 21); }"
        )
        self.assertIsNone(result.error)
        call = result.node.statements.statements[0].body.statements[0].value
        self.assertIsInstance(call.arguments[0], ast.LambdaExpression)

    def test_parse_func_type_annotation(self) -> None:
        result = self.parse(
            "func main -> i32 { let cb: func(i32, i32) -> i32 = null; return 0; }"
        )
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.FuncType)
        self.assertEqual(len(decl.var_type.params), 2)
        self.assertEqual(decl.var_type.return_type.name_path.parts, ("i32",))

    def test_parse_class_with_inheritance_and_visibility(self) -> None:
        source = (
            "class Circle : Shape {"
            " pub let r: f64;"
            " priv let hidden: i32;"
            " prot func mid() { }"
            " pub func area() -> f64 { return 0.0f64; }"
            " }"
        )
        result = self.parse(source)
        self.assertIsNone(result.error)
        cls = result.node.statements.statements[0]
        self.assertIsInstance(cls, ast.ClassStatement)
        self.assertEqual(cls.base.parts, ("Shape",))
        visibilities = [member.visibility for member in cls.body.statements]
        self.assertEqual(visibilities, ["pub", "priv", "prot", "pub"])

    def test_parse_class_generic(self) -> None:
        result = self.parse("class Box<T> { pub let value: T; }")
        self.assertIsNone(result.error)
        cls = result.node.statements.statements[0]
        self.assertEqual(cls.type_parameters, ("T",))

    def test_parse_class_multiple_bases(self) -> None:
        result = self.parse("class Circle : Shape, ShapeContract {}")
        self.assertIsNone(result.error)
        cls = result.node.statements.statements[0]
        self.assertEqual([str(path) for path, _ in cls.bases], ["Shape", "ShapeContract"])
        self.assertEqual(cls.base.parts, ("Shape",))

    def test_parse_class_multiple_generic_bases(self) -> None:
        result = self.parse("class Box<T> : Container<T>, ShapeContract {}")
        self.assertIsNone(result.error)
        cls = result.node.statements.statements[0]
        self.assertEqual([str(path) for path, _ in cls.bases], ["Container", "ShapeContract"])
        self.assertEqual([str(arg) for arg in cls.bases[0][1]], ["T"])

    def test_parse_long_visibility_names(self) -> None:
        result = self.parse("class A { public let a: i32; private let b: i32; protected let c: i32; }")
        self.assertIsNone(result.error)
        cls = result.node.statements.statements[0]
        vis = [m.visibility for m in cls.body.statements]
        self.assertEqual(vis, ["pub", "priv", "prot"])

    def test_parse_attribute_tag(self) -> None:
        result = self.parse("@tag(Debug, Clone)\nstruct P { x: i32 }")
        self.assertIsNone(result.error)
        st = result.node.statements.statements[0]
        self.assertEqual(len(st.attributes), 1)
        attr = st.attributes[0]
        self.assertEqual(attr.name.parts, ("tag",))
        self.assertEqual(len(attr.arguments), 2)

    def test_parse_attribute_on_function(self) -> None:
        result = self.parse("@inline\nfunc f() { }")
        self.assertIsNone(result.error)
        fn = result.node.statements.statements[0]
        self.assertEqual(str(fn.attributes[0]), "@inline")

    def test_parse_enum_with_payload(self) -> None:
        result = self.parse("enum Figure { Circle(f64), Rect(f64, f64), Unit }")
        self.assertIsNone(result.error)
        en = result.node.statements.statements[0]
        self.assertEqual([v.name for v in en.variants], ["Circle", "Rect", "Unit"])
        self.assertEqual([str(f) for f in en.variants[0].fields], ["f64"])
        self.assertEqual([str(f) for f in en.variants[1].fields], ["f64", "f64"])
        self.assertEqual(en.variants[2].fields, [])

    def test_parse_enum_with_discriminant(self) -> None:
        result = self.parse("enum Port { Http = 80, Https = 443 }")
        self.assertIsNone(result.error)
        en = result.node.statements.statements[0]
        self.assertEqual([v.name for v in en.variants], ["Http", "Https"])
        self.assertEqual(str(en.variants[0].value), "80")
        self.assertEqual(str(en.variants[1].value), "443")

    def test_parse_generic_enum(self) -> None:
        result = self.parse("enum Option<T> { Some(T), None }")
        self.assertIsNone(result.error)
        en = result.node.statements.statements[0]
        self.assertEqual(en.type_parameters, ("T",))
        self.assertEqual(en.variants[0].fields[0].name_path.parts, ("T",))

    def test_parse_if_single_statement_branches(self) -> None:
        result = self.parse("func main -> i32 { let x: i32 = 1; if x > 0 return 1; else return 0; }")
        self.assertIsNone(result.error)
        stmt = result.node.statements.statements[0].body.statements[1]
        self.assertIsInstance(stmt.then_branch, ast.ReturnStatement)
        self.assertIsInstance(stmt.else_branch, ast.ReturnStatement)

    def test_parse_while_single_statement_body(self) -> None:
        result = self.parse("func main -> i32 { let x: i32 = 3; while x > 0 x = x - 1; return x; }")
        self.assertIsNone(result.error)
        w = result.node.statements.statements[0].body.statements[1]
        self.assertIsInstance(w, ast.WhileStatement)
        self.assertIsInstance(w.body, ast.ExpressionStatement)

    def test_parse_labeled_loop_with_labeled_break(self) -> None:
        result = self.parse("func main -> i32 { 'outer loop { break 'outer; } return 0; }")
        self.assertIsNone(result.error)
        loop = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(loop, ast.LoopStatement)
        self.assertEqual(loop.label, "outer")
        self.assertEqual(loop.body.statements[0].label, "outer")

    def test_parse_labeled_while_with_labeled_continue(self) -> None:
        result = self.parse("func main -> i32 { 'w while true { continue 'w; } return 0; }")
        self.assertIsNone(result.error)
        w = result.node.statements.statements[0].body.statements[0]
        self.assertEqual(w.label, "w")
        self.assertEqual(w.body.statements[0].label, "w")

    def test_parse_labeled_for(self) -> None:
        source = "func main -> i32 { 'f for (let i: i32 = 0; i < 3; i = i + 1) break 'f; return 0; }"
        result = self.parse(source)
        self.assertIsNone(result.error)
        f = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(f, ast.ForStatement)
        self.assertEqual(f.label, "f")
        self.assertEqual(f.body.label, "f")

    def test_parse_generic_type(self) -> None:
        result = self.parse("func main -> i32 { let v: Vec<i32> = null; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertEqual(decl.var_type.name_path.parts, ("Vec",))
        self.assertEqual(len(decl.var_type.arguments), 1)
        self.assertEqual(decl.var_type.arguments[0].name_path.parts, ("i32",))

    def test_parse_tuple_type(self) -> None:
        result = self.parse("func main -> i32 { let t: (i32, f64, bool) = null; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.TupleType)
        self.assertEqual([str(e) for e in decl.var_type.elements], ["i32", "f64", "bool"])

    def test_parse_generic_function(self) -> None:
        result = self.parse("func id<T>(x: T) -> T { return x; }")
        self.assertIsNone(result.error)
        fn = result.node.statements.statements[0]
        self.assertEqual(fn.type_parameters, ("T",))

    def test_parse_nested_generic_types(self) -> None:
        result = self.parse("func main -> i32 { let m: Map<std::string, Vec<i32>> = null; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertEqual(decl.var_type.name_path.parts, ("Map",))
        args = decl.var_type.arguments
        self.assertEqual(args[0].name_path.parts, ("std", "string"))
        self.assertEqual(args[1].name_path.parts, ("Vec",))
        self.assertEqual(args[1].arguments[0].name_path.parts, ("i32",))

    def test_parse_deeply_nested_generic_type(self) -> None:
        result = self.parse("func main -> i32 { let x: A<B<C<D<i32>>>> = null; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertEqual(str(decl.var_type), "A<B<C<D<i32>>>>")

    def test_parse_generic_class_with_generic_base(self) -> None:
        result = self.parse("class Box<T> : Container<Vec<T>> { pub let value: T; }")
        self.assertIsNone(result.error)
        cls = result.node.statements.statements[0]
        self.assertEqual(cls.type_parameters, ("T",))
        self.assertEqual(cls.base.parts, ("Container",))
        self.assertEqual(str(cls.base_arguments[0]), "Vec<T>")

    def test_shift_operators_not_confused_with_generic_close(self) -> None:
        result = self.parse("func main -> i32 { let x: i32 = 8; return x >> 2 >>> 1; }")
        self.assertIsNone(result.error)
        ret = result.node.statements.statements[0].body.statements[1].value
        self.assertIsInstance(ret, ast.BinaryExpression)
        self.assertEqual(ret.operator, ast.BinaryOperator.SHIFT_RIGHT_UNSIGNED)

    def test_parse_union_type(self) -> None:
        result = self.parse("func main -> i32 { let x: i32 | f64 = 42; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.UnionType)
        self.assertEqual([str(a) for a in decl.var_type.alternatives], ["i32", "f64"])

    def test_parse_union_type_three_way_with_null(self) -> None:
        result = self.parse("func main -> i32 { let x: i32 | f64 | null = null; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.UnionType)
        self.assertEqual([str(a) for a in decl.var_type.alternatives], ["i32", "f64", "null"])

    def test_parse_enum_subset_type(self) -> None:
        result = self.parse(
            "enum Color { Red, Green, Blue } func main -> i32 { let x: Color::{Red, Green} = null; return 0; }"
        )
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[1].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.EnumSubsetType)
        self.assertEqual(decl.var_type.enum_path.parts, ("Color",))
        self.assertEqual(decl.var_type.variants, ("Red", "Green"))

    def test_parse_enum_subset_in_union(self) -> None:
        result = self.parse(
            "enum Color { Red, Green, Blue } func main -> i32 { let x: Color::{Red, Green} | A = null; return 0; }"
        )
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[1].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.UnionType)
        self.assertIsInstance(decl.var_type.alternatives[0], ast.EnumSubsetType)
        self.assertEqual(str(decl.var_type.alternatives[1]), "A")

    def test_parse_pointer_type(self) -> None:
        result = self.parse("func main -> i32 { let x: *i32 = null; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.PointerType)
        self.assertEqual(decl.var_type.pointee.name_path.parts, ("i32",))

    def test_parse_reference_type(self) -> None:
        result = self.parse("func main -> i32 { let x: &i32 = null; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.ReferenceType)
        self.assertEqual(decl.var_type.referenced.name_path.parts, ("i32",))

    def test_parse_array_types(self) -> None:
        result = self.parse("func main -> i32 { let a: [i32] = null; let b: [u8; 256] = null; return 0; }")
        self.assertIsNone(result.error)
        body = result.node.statements.statements[0].body
        slice_type = body.statements[0].var_type
        array_type = body.statements[1].var_type
        self.assertIsInstance(slice_type, ast.ArrayType)
        self.assertIsNone(slice_type.size)
        self.assertIsInstance(array_type, ast.ArrayType)
        self.assertIsNotNone(array_type.size)
        self.assertEqual(str(array_type.size), "256")

    def test_parse_pointer_binds_tighter_than_union(self) -> None:
        result = self.parse("func main -> i32 { let x: *i32 | f64 = null; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.UnionType)
        self.assertIsInstance(decl.var_type.alternatives[0], ast.PointerType)
        self.assertEqual(str(decl.var_type.alternatives[1]), "f64")

    def test_parse_char_literal_plain(self) -> None:
        result = self.parse("func main -> i32 { let c: char = 'A'; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertEqual(decl.initializer.token.kind, TokenKind.CHAR)
        self.assertEqual(decl.initializer.token.value, "A")

    def test_parse_array_of_union_type(self) -> None:
        result = self.parse("func main -> i32 { let x: [i32 | f64; 4] = null; return 0; }")
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.ArrayType)
        self.assertIsInstance(decl.var_type.element, ast.UnionType)

    def test_parse_enum_with_path_name(self) -> None:
        result = self.parse("enum m::C { A, B }")
        self.assertIsNone(result.error)
        en = result.node.statements.statements[0]
        self.assertIsInstance(en, ast.EnumStatement)
        self.assertEqual(en.name, "m::C")

    def test_parse_enum_subset_with_path(self) -> None:
        result = self.parse(
            "enum m::C { A, B } func main -> i32 { let x: m::C::{A} = null; return 0; }"
        )
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[1].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.EnumSubsetType)
        self.assertEqual(decl.var_type.enum_path.parts, ("m", "C"))
        self.assertEqual(decl.var_type.variants, ("A",))

    def test_error_empty_enum_subset(self) -> None:
        result = self.parse("enum C { A } func main -> i32 { let x: C::{} = null; return 0; }")
        self.assertIsNotNone(result.error)

    def test_parse_member_expression_and_assignment(self) -> None:
        r = self.parse("func f { obj.field = 1; }")
        self.assertIsNone(r.error)
        expr = r.node.statements.statements[0].body.statements[0].expression
        self.assertIsInstance(expr, ast.AssignmentExpression)
        self.assertIsInstance(expr.target, ast.MemberExpression)
        self.assertEqual(expr.target.member, "field")

    def test_parse_index_expression_and_assignment(self) -> None:
        r = self.parse("func f { arr[3] = 1; }")
        self.assertIsNone(r.error)
        expr = r.node.statements.statements[0].body.statements[0].expression
        self.assertIsInstance(expr, ast.AssignmentExpression)
        self.assertIsInstance(expr.target, ast.IndexExpression)

    def test_parse_nested_member_index(self) -> None:
        r = self.parse("func f { obj.items[0].value = 7; }")
        self.assertIsNone(r.error)
        expr = r.node.statements.statements[0].body.statements[0].expression
        self.assertIsInstance(expr.target, ast.MemberExpression)
        self.assertIsInstance(expr.target.object, ast.IndexExpression)

    def test_parse_member_call_expression(self) -> None:
        r = self.parse("func f { obj.method(1, 2); }")
        self.assertIsNone(r.error)
        expr = r.node.statements.statements[0].body.statements[0].expression
        self.assertIsInstance(expr, ast.CallExpression)
        self.assertIsInstance(expr.callee, ast.MemberExpression)

    def test_parse_index_call_expression(self) -> None:
        r = self.parse("func f { callbacks[0](1); }")
        self.assertIsNone(r.error)
        expr = r.node.statements.statements[0].body.statements[0].expression
        self.assertIsInstance(expr, ast.CallExpression)
        self.assertIsInstance(expr.callee, ast.IndexExpression)

    def test_parse_lambda_immediate_call_expression(self) -> None:
        r = self.parse("func f { (func(x: i32) -> i32 { return x; })(1); }")
        self.assertIsNone(r.error)
        expr = r.node.statements.statements[0].body.statements[0].expression
        self.assertIsInstance(expr, ast.CallExpression)

    def test_import_requires_semicolon(self) -> None:
        r = self.parse("import std")
        self.assertIsNotNone(r.error)

    def test_from_import_requires_semicolon(self) -> None:
        r = self.parse("from std::io import print")
        self.assertIsNotNone(r.error)

    def test_break_requires_semicolon(self) -> None:
        r = self.parse("func f { loop break }")
        self.assertIsNotNone(r.error)

    def test_continue_requires_semicolon(self) -> None:
        r = self.parse("func f { loop continue }")
        self.assertIsNotNone(r.error)

    def test_type_alias_requires_semicolon(self) -> None:
        r = self.parse("type Id = i32")
        self.assertIsNotNone(r.error)

    def test_do_while_requires_semicolon(self) -> None:
        r = self.parse("func f { do break; while true }")
        self.assertIsNotNone(r.error)

    def test_enum_name_path_preserves_path(self) -> None:
        r = self.parse("enum m::C { A, B }")
        self.assertIsNone(r.error)
        en = r.node.statements.statements[0]
        self.assertEqual(en.path.parts, ("m", "C"))
        self.assertEqual(en.name, "m::C")

    def test_parse_example_file(self) -> None:
        example = Path(__file__).resolve().parent.parent / "examples" / "demo.platinum"
        source = Source.new(str(example))

        lexer_errors = [r.error for r in Lexer(source) if r.error]
        self.assertEqual(lexer_errors, [])

        result = Parser(source, module=True).parse()
        self.assertIsNone(result.error)
        module = result.node
        self.assertEqual(len(module.imports), 3)
        kinds = {type(s).__name__ for s in module.statements.statements}
        for expected in (
            "TypeAliasStatement",
            "EnumStatement",
            "StructStatement",
            "InterfaceStatement",
            "ClassStatement",
            "DeclareFunctionStatement",
        ):
            self.assertIn(expected, kinds)


if __name__ == "__main__":
    unittest.main()
