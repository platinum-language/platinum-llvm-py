import unittest

from platinum.lexer import Lexer, Source, TokenKind
from platinum.parser import Parser, ast


def parse(source: str):
    return Parser(Source(source_path="<stress-test>", source_code=source), module=True).parse()


class LexerStressTests(unittest.TestCase):
    def test_many_identifier_lengths(self):
        for length in range(1, 65):
            with self.subTest(length=length):
                name = "x" * length
                results = list(Lexer(Source("<test>", name)))
                self.assertEqual(results[0].token.kind, TokenKind.IDENTIFIER)
                self.assertEqual(results[0].token.value, name)
                self.assertEqual(results[-1].token.kind, TokenKind.EOF)

    def test_unicode_identifier_samples(self):
        for name in ("имя", "变量", "変数", "_private", "A2", "éclair"):
            with self.subTest(name=name):
                results = list(Lexer(Source("<test>", name)))
                self.assertEqual(results[0].token.kind, TokenKind.IDENTIFIER)
                self.assertEqual(results[0].token.value, name)

    def test_number_decimal_matrix(self):
        values = ("0", "1", "9", "10", "999", "1_0", "123_456_789")
        for value in values:
            with self.subTest(value=value):
                results = list(Lexer(Source("<test>", value)))
                self.assertEqual(results[0].token.kind, TokenKind.INTEGER)
                self.assertEqual(results[0].token.value, value)

    def test_number_base_matrix(self):
        values = (
            ("0x0", TokenKind.INTEGER),
            ("0xFF", TokenKind.INTEGER),
            ("0xFFu32", TokenKind.INTEGER),
            ("0b0", TokenKind.INTEGER),
            ("0b101_010", TokenKind.INTEGER),
            ("0o0", TokenKind.INTEGER),
            ("0o777", TokenKind.INTEGER),
            ("1.0", TokenKind.FLOAT),
            (".25", TokenKind.FLOAT),
            ("1e3", TokenKind.FLOAT),
            ("1.2e-3f32", TokenKind.FLOAT),
        )
        for value, kind in values:
            with self.subTest(value=value):
                results = list(Lexer(Source("<test>", value)))
                self.assertEqual(results[0].token.kind, kind)

    def test_malformed_number_matrix(self):
        values = ("0x", "0b", "0o", "0b102", "0o89", "1__0", "1_", "1e", "1e+", "1.0u32")
        for value in values:
            with self.subTest(value=value):
                results = list(Lexer(Source("<test>", value)))
                self.assertIsNotNone(results[0].error)

    def test_char_matrix(self):
        values = ("'a'", "'Z'", "'0'", "'_'", "'\\n'", "'😀'")
        for value in values:
            with self.subTest(value=value):
                results = list(Lexer(Source("<test>", value)))
                self.assertIsNone(results[0].error)
                self.assertEqual(results[0].token.kind, TokenKind.CHAR)

    def test_char_vs_label_matrix(self):
        char_values = ("'a'", "'b'", "'Q'")
        labels = ("'outer", "'inner", "'scan")
        for value in char_values:
            with self.subTest(char=value):
                results = list(Lexer(Source("<test>", value)))
                self.assertEqual(results[0].token.kind, TokenKind.CHAR)
        for value in labels:
            with self.subTest(label=value):
                results = list(Lexer(Source("<test>", value)))
                self.assertEqual(results[0].token.kind, TokenKind.LABEL)

    def test_string_escape_matrix(self):
        values = (r'"\n"', r'"\r"', r'"\t"', r'"\0"', r'"\x41"', r'"\u{41}"', r'"\u{1F600}"')
        for value in values:
            with self.subTest(value=value):
                results = list(Lexer(Source("<test>", value)))
                self.assertIsNone(results[0].error)
                self.assertEqual(results[0].token.kind, TokenKind.STRING)

    def test_invalid_escape_matrix(self):
        values = (r'"\q"', r'"\xA"', r'"\xGG"', r'"\u{}"', r'"\u{D800}"', r'"\u{110000}"')
        for value in values:
            with self.subTest(value=value):
                results = list(Lexer(Source("<test>", value)))
                self.assertIsNotNone(results[0].error)

    def test_operator_matrix(self):
        operators = (
            "+", "-", "*", "/", "%", "=", "==", "!=", "<", "<=", ">", ">=", "&&", "||",
            "&", "|", "^", "~", "<<", ">>", ">>>", "+=", "-=", "*=", "/=", "%=",
            "&=", "|=", "^=", "<<=", ">>=", ">>>=", "->", "?", ":", "::",
        )
        for operator in operators:
            with self.subTest(operator=operator):
                results = list(Lexer(Source("<test>", operator)))
                self.assertEqual(results[0].token.kind, TokenKind.OPERATOR)
                self.assertEqual(results[0].token.value, operator)

    def test_comment_and_eof_matrix(self):
        for value in ("#", "# note", "#\r\n", "#* block *#", "#*unterminated"):
            with self.subTest(value=value):
                results = list(Lexer(Source("<test>", value)))
                if value == "#*unterminated":
                    self.assertIsNotNone(results[0].error)
                else:
                    self.assertIn(results[0].token.kind, (TokenKind.COMMENT, TokenKind.EOF))

    def test_recovery_matrix(self):
        for value in ("a$b", "a$b", "a\\b", "`a`"):
            with self.subTest(value=value):
                results = list(Lexer(Source("<test>", value)))
                self.assertTrue(any(r.error for r in results))


class ParserExpressionMatrixTests(unittest.TestCase):
    def test_literal_expression_statements(self):
        expressions = ("42;", '"text";', "true;", "null;", "-1;", "(1 + 2);")
        for expression in expressions:
            with self.subTest(expression=expression):
                r = parse(f"func f {{ {expression} }}")
                self.assertIsNone(r.error)

    def test_float_expression_statement(self):
        r = parse("func f { 1.25f64; }")
        self.assertIsNone(r.error)

    def test_invalid_assignment_targets(self):
        targets = ("1", '"x"', "(a + b)")
        for target in targets:
            with self.subTest(target=target):
                r = parse(f"func f {{ let a: i32 = 1; {target} = 2; }}")
                self.assertIsNotNone(r.error)

    def test_valid_dereference_assignment(self):
        r = parse("func f { let p: *i32 = null; *p = 2; }")
        self.assertIsNone(r.error)

    def test_arithmetic_matrix(self):
        cases = (
            ("1+2", ast.BinaryOperator.ADDITION),
            ("1-2", ast.BinaryOperator.SUBTRACTION),
            ("2*3", ast.BinaryOperator.MULTIPLICATION),
            ("6/3", ast.BinaryOperator.DIVISION),
            ("7%4", ast.BinaryOperator.REMAINDER),
            ("1<<2", ast.BinaryOperator.SHIFT_LEFT),
            ("8>>2", ast.BinaryOperator.SHIFT_RIGHT),
            ("8>>>2", ast.BinaryOperator.SHIFT_RIGHT_UNSIGNED),
            ("1&3", ast.BinaryOperator.BITWISE_AND),
            ("1|2", ast.BinaryOperator.BITWISE_OR),
            ("1^3", ast.BinaryOperator.BITWISE_XOR),
        )
        for expression, operator in cases:
            with self.subTest(expression=expression):
                r = parse(f"func f -> i32 {{ return {expression}; }}")
                self.assertIsNone(r.error)
                expr = r.node.statements.statements[0].body.statements[0].value
                self.assertIsInstance(expr, ast.BinaryExpression)
                self.assertEqual(expr.operator, operator)

    def test_comparison_matrix(self):
        cases = (
            ("1<2", ast.BinaryOperator.LESS),
            ("1>2", ast.BinaryOperator.GREATER),
            ("1<=2", ast.BinaryOperator.LESS_EQUAL),
            ("1>=2", ast.BinaryOperator.GREATER_EQUAL),
            ("1==2", ast.BinaryOperator.EQUAL),
            ("1!=2", ast.BinaryOperator.NOT_EQUAL),
        )
        for expression, operator in cases:
            with self.subTest(expression=expression):
                r = parse(f"func f -> i32 {{ return {expression}; }}")
                self.assertIsNone(r.error)
                expr = r.node.statements.statements[0].body.statements[0].value
                self.assertEqual(expr.operator, operator)

    def test_logical_matrix(self):
        for expression, operator in (
            ("true&&false", ast.BinaryOperator.LOGIC_AND),
            ("true||false", ast.BinaryOperator.LOGIC_OR),
        ):
            with self.subTest(expression=expression):
                r = parse(f"func f -> i32 {{ return {expression}; }}")
                self.assertIsNone(r.error)
                expr = r.node.statements.statements[0].body.statements[0].value
                self.assertEqual(expr.operator, operator)

    def test_unary_matrix(self):
        cases = (
            ("-1", ast.UnaryOperator.NEGATION),
            ("+1", ast.UnaryOperator.POSITIVE),
            ("!true", ast.UnaryOperator.LOGIC_NOT),
            ("~1", ast.UnaryOperator.BITWISE_NOT),
            ("&x", ast.UnaryOperator.POINTER_ADDRESS),
            ("*p", ast.UnaryOperator.POINTER_DEREFERENCE),
        )
        for expression, operator in cases:
            with self.subTest(expression=expression):
                r = parse(f"func f {{ let x: i32 = 1; let p: *i32 = null; return {expression}; }}")
                self.assertIsNone(r.error)
                expr = r.node.statements.statements[0].body.statements[-1].value
                self.assertIsInstance(expr, ast.UnaryExpression)
                self.assertEqual(expr.operator, operator)

    def test_ternary_matrix(self):
        expressions = (
            "true ? 1 : 0",
            "false ? 1 : 0",
            "true ? false ? 1 : 2 : 3",
            "1 < 2 ? \"yes\" : \"no\"",
        )
        for expression in expressions:
            with self.subTest(expression=expression):
                r = parse(f"func f {{ return {expression}; }}")
                self.assertIsNone(r.error)

    def test_assignment_matrix(self):
        operators = ("=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", ">>>=")
        for operator in operators:
            with self.subTest(operator=operator):
                r = parse(f"func f {{ let x: i32 = 1; x {operator} 2; }}")
                self.assertIsNone(r.error)
                expr = r.node.statements.statements[0].body.statements[1].expression
                self.assertIsInstance(expr, ast.AssignmentExpression)

    def test_call_argument_matrix(self):
        expressions = ("f()", "f(1)", "f(1,2)", "std::f(1, true)", "g(h(1), h(2))")
        for expression in expressions:
            with self.subTest(expression=expression):
                r = parse(f"func f {{ {expression}; }}")
                self.assertIsNone(r.error)

    def test_literal_matrix(self):
        literals = ("0", "42u32", "1.25f64", '"text"', "'A'", "true", "false", "null")
        for literal in literals:
            with self.subTest(literal=literal):
                r = parse(f"func f {{ return {literal}; }}")
                self.assertIsNone(r.error)


class ParserStatementMatrixTests(unittest.TestCase):
    def test_initializer_rules_matrix(self):
        valid = (
            "let x: i32;",
            "let x: i32 = 1;",
            "let x = 1;",
            "mut x: i32;",
            "mut x = 1;",
            "const x: i32 = 1;",
        )
        invalid = ("let x;", "mut x;", "const x;", "const x: i32;")
        for source in valid:
            with self.subTest(valid=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)
        for source in invalid:
            with self.subTest(invalid=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNotNone(r.error)

    def test_if_branch_matrix(self):
        cases = (
            "if true { return 1; }",
            "if true return 1;",
            "if true { return 1; } else { return 0; }",
            "if true return 1; else return 0;",
            "if false return 1; else if true return 2; else return 0;",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f -> i32 {{ {source} }}")
                self.assertIsNone(r.error)

    def test_loop_body_matrix(self):
        cases = (
            "while true { break; }",
            "while true break;",
            "for (;;) { break; }",
            "for (let i: i32=0;i<3;i=i+1) continue;",
            "loop { break; }",
            "loop break;",
            "do { break; } while true;",
            "do break; while true;",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_label_loop_matrix(self):
        cases = (
            "'outer while true { break 'outer; }",
            "'outer loop { continue 'outer; }",
            "'outer do break 'outer; while true;",
            "'outer for (;;) { break 'outer; }",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_variable_modifier_matrix(self):
        cases = (
            "let x: i32 = 1;",
            "const x: i32 = 1;",
            "mut x: i32 = 1;",
            "let x = 1;",
            "let x: i32;",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_nested_statement_matrix(self):
        cases = (
            "if true { while true { break; } }",
            "while true { for (;;) { break; } }",
            "for (;;) { if true { loop { break; } } }",
            "loop { if true continue; else break; }",
            "do { if true break; } while false;",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)


class ParserTypeMatrixTests(unittest.TestCase):
    def test_builtin_type_matrix(self):
        types = ("i32", "u64", "usize", "isize", "f32", "f64", "bool", "char", "void", "std::string")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f(x: {type_name}) -> {type_name} {{ return null; }}")
                self.assertIsNone(r.error)

    def test_generic_type_matrix(self):
        types = ("Vec<i32>", "Map<std::string, i32>", "Option<i32>", "A<B<C<i32>>>", "Vec<Vec<i32>>")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_tuple_type_matrix(self):
        types = ("(i32,)", "(i32, f64)", "(i32, (f64, bool))", "(Vec<i32>, i32)")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_pointer_reference_array_matrix(self):
        types = ("*i32", "**i32", "&i32", "[i32]", "[u8; 16]", "[i32 | f64; 4]")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_union_type_matrix(self):
        types = ("i32 | f64", "i32 | f64 | bool", "*i32 | null", "(i32, i32) | (f64, f64)", "func(i32) -> i32 | null")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_enum_subset_matrix(self):
        types = ("C::{A}", "C::{A, B}", "C::{A, B, C}", "C::{A} | i32", "C::{A} | C::{B}")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"enum C {{ A, B, C }} func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_func_type_matrix(self):
        types = ("func()", "func(i32)", "func(i32, f64)", "func(i32) -> i32", "func(func(i32) -> i32) -> i32")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)


class ASTAndDeclarationMatrixTests(unittest.TestCase):
    def test_declaration_matrix(self):
        cases = (
            ("class C {}", ast.ClassStatement),
            ("struct S { x: i32 }", ast.StructStatement),
            ("enum E { A, B }", ast.EnumStatement),
            ("interface I { func f(); }", ast.InterfaceStatement),
            ("type Id = i32;", ast.TypeAliasStatement),
            ("import std;", ast.ImportStatement),
            ("from std::io import print, println;", ast.ImportStatement),
        )
        for source, node_type in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNone(r.error)
                if issubclass(node_type, ast.Statement):
                    if node_type is ast.ImportStatement:
                        self.assertEqual(len(r.node.imports), 1)
                        self.assertIsInstance(r.node.imports[0], node_type)
                    else:
                        self.assertIsInstance(r.node.statements.statements[0], node_type)

    def test_attribute_matrix(self):
        cases = (
            "@inline func f() {}",
            "@derive(Debug) struct S { x: i32 }",
            "@std::attr::name(1, true) func f() {}",
            "@a @b @c func f() {}",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNone(r.error)
                self.assertGreaterEqual(len(r.node.statements.statements[0].attributes), 1)

    def test_visibility_matrix(self):
        cases = ("pub", "public", "priv", "private", "prot", "protected")
        for visibility in cases:
            with self.subTest(visibility=visibility):
                r = parse(f"class C {{ {visibility} let x: i32; }}")
                self.assertIsNone(r.error)

    def test_ast_to_string_matrix(self):
        cases = (
            "return 1;",
            "break;",
            "continue;",
            "let x: i32 = 1;",
            "if true return 1; else return 0;",
            "while true break;",
            "loop break;",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)
                rendered = str(r.node)
                self.assertIsInstance(rendered, str)
                self.assertIn("ModuleStatement", rendered)


class ErrorRecoveryMatrixTests(unittest.TestCase):
    def test_missing_semicolon_matrix(self):
        cases = (
            "func f { let x: i32 = 1 }",
            "func f -> i32 { return 1 }",
            "func f { g(1) }",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_missing_delimiter_matrix(self):
        cases = (
            "func f {",
            "func f { if true { return 1; }",
            "func f { g(1; }",
            "func f { let x: (i32, f64 = null; }",
            "func f { let x: [i32 = null; }",
            "struct S { x: i32",
            "enum E { A, B",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_missing_type_matrix(self):
        cases = (
            "func f { let x: = 1; }",
            "func f { let x: * = null; }",
            "func f(x:) {}",
            "func f() -> {}",
            "struct S { x }",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_invalid_union_matrix(self):
        cases = (
            "func f { let x: i32 | = null; }",
            "func f { let x: | i32 = null; }",
            "type T = i32 |;",
            "enum C { A } func f { let x: C::{} = null; }",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_invalid_generic_matrix(self):
        cases = (
            "func f { let x: Vec< = null; }",
            "func f { let x: Vec<i32 = null; }",
            "func f { let x: Map<, i32> = null; }",
            "class C<> {}",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_invalid_import_matrix(self):
        cases = (
            "import 123;",
            "from import print;",
            "from std::io import ;",
            "import std::;",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_lexical_error_matrix(self):
        cases = ("func f { return 1 $ 2; }", "func f {} @", "func f { let x = '\\u{110000}'; }")
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)


if __name__ == "__main__":
    unittest.main()
