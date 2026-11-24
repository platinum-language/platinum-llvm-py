import unittest

from platinum.lexer import Lexer, Source, TokenKind
from platinum.parser import Parser


def tokenize(source: str):
    return list(Lexer(Source(source_path="<matrix>", source_code=source)))


def parse(source: str):
    return Parser(Source(source_path="<matrix>", source_code=source), module=True).parse()


class LexerLargeMatrixTests(unittest.TestCase):
    def test_integer_literals_matrix(self):
        samples = [
            "0", "1", "42", "999999", "1_0", "1_000", "123_456_789",
            "0x0", "0xA", "0xFF", "0xDEAD_BEEF", "0X10",
            "0b0", "0b1", "0b1010", "0b1010_0101",
            "0o0", "0o7", "0o17", "0o777",
            "42u8", "42u32", "42u64", "42usize", "42i32", "42isize",
        ]
        for value in samples:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIsNone(results[0].error)
                self.assertIn(results[0].token.kind, (TokenKind.INTEGER, TokenKind.FLOAT))

    def test_float_literals_matrix(self):
        samples = [
            "0.0", "1.25", ".5", "5.", "1e3", "1E-3", "1.25e+10",
            "1.25f32", "1.25f64", ".5f16", "1e3f32",
        ]
        for value in samples:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIsNone(results[0].error)
                self.assertEqual(results[0].token.kind, TokenKind.FLOAT)

    def test_malformed_numbers_matrix(self):
        samples = [
            "0x", "0b", "0o", "0b102", "0o89", "0xGG",
            "1_", "1__0", "1.0.0", "1e", "1e+", "1e-", "1.0u32",
        ]
        for value in samples:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIsNotNone(results[0].error)

    def test_identifier_matrix(self):
        samples = [
            "a", "A", "_", "_x", "x2", "ifx", "while_loop", "for2",
            "alpha_beta_gamma", "A1B2C3", "имя", "变量", "変数", "éclair",
        ]
        for value in samples:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIn(results[0].token.kind, (TokenKind.IDENTIFIER, TokenKind.KEYWORD))
                self.assertEqual(results[0].token.value, value)

    def test_keyword_matrix(self):
        samples = [
            "if", "else", "while", "for", "loop", "do", "return",
            "break", "continue", "func", "class", "enum", "interface",
            "struct", "type", "let", "const", "mut", "import", "from", "as",
        ]
        for value in samples:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertEqual(results[0].token.kind, TokenKind.KEYWORD)

    def test_literal_matrix(self):
        samples = [
            ("true", TokenKind.BOOLEAN), ("false", TokenKind.BOOLEAN),
            ("null", TokenKind.NULL), ("'A'", TokenKind.CHAR),
            ('"text"', TokenKind.STRING), (r'"\n"', TokenKind.STRING),
        ]
        for value, kind in samples:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertEqual(results[0].token.kind, kind)

    def test_escape_matrix(self):
        strings = [
            r'"\\",', r'"\'"', r'"\""', r'"\n"', r'"\r"', r'"\t"', r'"\0"',
            r'"\x41"', r'"\u{41}"', r'"\u{1F600}"',
        ]
        for value in strings:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIsNone(results[0].error)

    def test_invalid_escape_matrix(self):
        strings = [r'"\q"', r'"\xA"', r'"\xGG"', r'"\u{}"', r'"\u{D800}"', r'"\u{110000}"']
        for value in strings:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIsNotNone(results[0].error)

    def test_operator_matrix(self):
        operators = [
            "+", "-", "*", "/", "%", "^", "~", "=", "==", "!=", "<", "<=", ">", ">=",
            "&", "&&", "|", "||", "<<", ">>", ">>>", "+=", "-=", "*=", "/=", "%=",
            "&=", "|=", "^=", "<<=", ">>=", ">>>=", "->", "?", ":", "::", "@",
        ]
        for value in operators:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertEqual(results[0].token.kind, TokenKind.OPERATOR)
                self.assertEqual(results[0].token.value, value)

    def test_punctuation_matrix(self):
        punctuation = [".", ",", ";", "(", ")", "{", "}", "[", "]"]
        for value in punctuation:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertEqual(results[0].token.kind, TokenKind.PUNCTUATION)

    def test_whitespace_matrix(self):
        for value in (" ", "  ", "\t", "\r", "\n", "\r\n", "\v", "\f", " \t\r\n"):
            with self.subTest(value=repr(value)):
                results = tokenize(value)
                self.assertEqual(results[0].token.kind, TokenKind.WHITESPACE)

    def test_comment_matrix(self):
        samples = ("# comment", "# comment\r\n", "#* block *#", "#* one\nline *#", "#")
        for value in samples:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIn(results[0].token.kind, (TokenKind.COMMENT, TokenKind.EOF))

    def test_unterminated_comment_and_literal_matrix(self):
        samples = ("#* unterminated", '"unterminated', "'unterminated'")
        for value in samples:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIsNotNone(results[0].error)

    def test_eof_once_matrix(self):
        for value in ("", " ", "abc", "1", "();"):
            with self.subTest(value=value):
                results = tokenize(value)
                eof = [r for r in results if r.token and r.token.kind is TokenKind.EOF]
                self.assertEqual(len(eof), 1)

    def test_recovery_matrix(self):
        for value in ("a$b", "a\\b", "`x`", "a$b$c"):
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertTrue(any(r.error for r in results))


class ParserExpressionMatrixTests(unittest.TestCase):
    def test_binary_operators_matrix(self):
        cases = [
            ("+", ast_name("ADDITION")), ("-", ast_name("SUBTRACTION")),
            ("*", ast_name("MULTIPLICATION")), ("/", ast_name("DIVISION")),
            ("%", ast_name("REMAINDER")), ("==", ast_name("EQUAL")),
            ("!=", ast_name("NOT_EQUAL")), ("<", ast_name("LESS")),
            ("<=", ast_name("LESS_EQUAL")), (">", ast_name("GREATER")),
            (">=", ast_name("GREATER_EQUAL")), ("&&", ast_name("LOGIC_AND")),
            ("||", ast_name("LOGIC_OR")), ("&", ast_name("BITWISE_AND")),
            ("|", ast_name("BITWISE_OR")), ("^", ast_name("BITWISE_XOR")),
            ("<<", ast_name("SHIFT_LEFT")), (">>", ast_name("SHIFT_RIGHT")),
            (">>>", ast_name("SHIFT_RIGHT_UNSIGNED")),
        ]
        for operator, name in cases:
            with self.subTest(operator=operator):
                r = parse(f"func f -> i32 {{ return 1 {operator} 2; }}")
                self.assertIsNone(r.error)
                expr = r.node.statements.statements[0].body.statements[0].value
                self.assertTrue(hasattr(expr, "operator"))
                self.assertEqual(expr.operator.name, name)

    def test_unary_operators_matrix(self):
        cases = [
            ("-", "NEGATION"), ("+", "POSITIVE"), ("!", "LOGIC_NOT"),
            ("~", "BITWISE_NOT"), ("*", "POINTER_DEREFERENCE"),
            ("&", "POINTER_ADDRESS"),
        ]
        for operator, name in cases:
            with self.subTest(operator=operator):
                r = parse(f"func f {{ let x: i32 = 1; return {operator}x; }}")
                self.assertIsNone(r.error)

    def test_precedence_matrix(self):
        expressions = [
            "1+2*3", "(1+2)*3", "1<<2+3", "1<2==true",
            "true||false&&true", "1|2^3&4", "1+2-3*4/2",
        ]
        for expression in expressions:
            with self.subTest(expression=expression):
                r = parse(f"func f {{ return {expression}; }}")
                self.assertIsNone(r.error)

    def test_ternary_matrix(self):
        expressions = [
            "true ? 1 : 0",
            "false ? 1 : 0",
            "true ? false ? 1 : 2 : 3",
            "1<2 ? \"yes\" : \"no\"",
        ]
        for expression in expressions:
            with self.subTest(expression=expression):
                r = parse(f"func f {{ return {expression}; }}")
                self.assertIsNone(r.error)

    def test_assignment_matrix(self):
        operators = [
            "=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=",
            "<<=", ">>=", ">>>=",
        ]
        for operator in operators:
            with self.subTest(operator=operator):
                r = parse(f"func f {{ let x: i32 = 1; x {operator} 2; }}")
                self.assertIsNone(r.error)

    def test_literal_expression_matrix(self):
        literals = ["0", "42u32", ".5", "1.25f64", "1e3", '"text"', "'A'", "true", "false", "null"]
        for literal in literals:
            with self.subTest(literal=literal):
                r = parse(f"func f {{ let x = {literal}; }}")
                self.assertIsNone(r.error)

    def test_call_argument_matrix(self):
        calls = [
            "f()", "f(1)", "f(1,2)", "f(1,true,null)",
            "std::f(1)", "g(h(1),h(2))",
        ]
        for call in calls:
            with self.subTest(call=call):
                r = parse(f"func f {{ {call}; }}")
                self.assertIsNone(r.error)

    def test_lambda_expression_matrix(self):
        lambdas = [
            "func() {}",
            "func(x: i32) -> i32 { return x; }",
            "func(a: i32, b: f64) -> bool { return true; }",
        ]
        for lambda_expr in lambdas:
            with self.subTest(lambda_expr=lambda_expr):
                r = parse(f"func f {{ let cb = {lambda_expr}; }}")
                self.assertIsNone(r.error)


class ParserStatementMatrixTests(unittest.TestCase):
    def test_if_matrix(self):
        cases = [
            "if true { return 1; }",
            "if true return 1;",
            "if true { return 1; } else { return 0; }",
            "if true return 1; else return 0;",
            "if false return 1; else if true return 2; else return 0;",
        ]
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f -> i32 {{ {source} }}")
                self.assertIsNone(r.error)

    def test_loop_matrix(self):
        cases = [
            "while true { break; }",
            "while true break;",
            "for (;;) { break; }",
            "for (let i:i32=0;i<10;i=i+1) continue;",
            "loop { break; }",
            "loop break;",
            "do { break; } while true;",
            "do break; while true;",
        ]
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_labeled_loop_matrix(self):
        cases = [
            "'outer while true { break 'outer; }",
            "'outer loop { continue 'outer; }",
            "'outer do break 'outer; while true;",
            "'outer for (;;) { break 'outer; }",
        ]
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_nested_loop_matrix(self):
        cases = [
            "while true { for (;;) { break; } }",
            "for (;;) { if true { loop { break; } } }",
            "loop { do { break; } while true; }",
            "'a loop { 'b while true { 'c for (;;) break 'a; } }",
        ]
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_variable_matrix(self):
        cases = [
            "let x: i32;",
            "let x: i32 = 1;",
            "let x = 1;",
            "const x: i32 = 1;",
            "mut x: i32;",
            "mut x = 1;",
        ]
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_return_matrix(self):
        cases = ["return;", "return 0;", "return true;", "return f();", "return 1+2;", "return true ? 1 : 0;"]
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)


class ParserTypeMatrixTests(unittest.TestCase):
    def test_basic_type_matrix(self):
        types = ["i32", "i64", "u32", "u64", "usize", "isize", "f32", "f64", "bool", "char", "void", "std::string"]
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f(x: {type_name}) -> {type_name} {{ return null; }}")
                self.assertIsNone(r.error)

    def test_generic_type_matrix(self):
        types = ["Vec<i32>", "Vec<Vec<i32>>", "Map<std::string, i32>", "Option<i32>", "A<B<C<i32>>>"]
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_tuple_type_matrix(self):
        types = ["(i32,)", "(i32, f64)", "(i32, (f64, bool))", "(Vec<i32>, i32)"]
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_pointer_reference_array_matrix(self):
        types = ["*i32", "**i32", "&i32", "[i32]", "[u8;16]", "[i32 | f64;4]", "*[i32]", "&[u8;16]"]
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_union_type_matrix(self):
        types = [
            "i32 | f64", "i32 | f64 | bool", "i32 | null",
            "*i32 | null", "(i32,i32) | (f64,f64)",
            "func(i32) -> i32 | null",
        ]
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_enum_subset_matrix(self):
        types = ["C::{A}", "C::{A,B}", "C::{A,B,C}", "C::{A}|i32", "C::{A}|C::{B}"]
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"enum C {{ A, B, C }} func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_function_type_matrix(self):
        types = ["func()", "func(i32)", "func(i32,f64)", "func(i32)->i32", "func(func(i32)->i32)->i32"]
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)

    def test_nested_path_matrix(self):
        types = ["std::string", "std::io::Stream", "pkg::models::User", "m::C"]
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x: {type_name} = null; }}")
                self.assertIsNone(r.error)


class DeclarationAndErrorMatrixTests(unittest.TestCase):
    def test_declaration_matrix(self):
        cases = [
            "class C {}", "struct S { x:i32 }", "enum E { A, B }",
            "enum Opt<T> { Some(T), None }", "interface I { func f(); }",
            "type Id = i32;", "import std;", "from std::io import print, println;",
        ]
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNone(r.error)

    def test_attribute_matrix(self):
        cases = [
            "@inline func f() {}",
            "@tag(Debug) struct S { x:i32 }",
            "@tag(Debug,Clone) @inline func f() {}",
            "@std::attr::name(1,true) func f() {}",
        ]
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNone(r.error)

    def test_visibility_matrix(self):
        cases = ["pub", "public", "priv", "private", "prot", "protected"]
        for visibility in cases:
            with self.subTest(visibility=visibility):
                r = parse(f"class C {{ {visibility} let x:i32; }}")
                self.assertIsNone(r.error)

    def test_missing_semicolon_matrix(self):
        cases = ["func f { let x:i32=1 }", "func f -> i32 { return 1 }", "func f { g(1) }"]
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_missing_delimiter_matrix(self):
        cases = [
            "func f {", "func f { if true { return 1; }",
            "func f { g(1; }", "struct S { x:i32",
            "enum E { A,B", "func f() -> i32 {",
        ]
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_invalid_union_matrix(self):
        cases = [
            "func f { let x:i32 | =null; }",
            "func f { let x:|i32=null; }",
            "type T=i32 |;",
            "enum C { A } func f { let x:C::{}=null; }",
        ]
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_invalid_generic_matrix(self):
        cases = ["func f { let x:Vec< =null; }", "func f { let x:Vec<i32=null; }", "class C<> {}"]
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_invalid_import_matrix(self):
        cases = ["import 123;", "from import print;", "from std::io import ;", "import std::;"]
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_lexical_error_matrix(self):
        cases = ["func f { return 1 $ 2; }", "func f {} @", "func f { let x='\\u{110000}'; }"]
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNotNone(r.error)

    def test_demo_integration_matrix(self):
        source = Source.new("examples/demo.platinum")
        lexer_errors = [r.error for r in Lexer(source) if r.error]
        self.assertEqual(lexer_errors, [])
        r = Parser(source, module=True).parse()
        self.assertIsNone(r.error)


def ast_name(name: str):
    return name


if __name__ == "__main__":
    unittest.main()
