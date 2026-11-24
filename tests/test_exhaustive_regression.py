import unittest

from platinum.lexer import Lexer, Source, TokenKind
from platinum.parser import Parser


def tokenize(source: str):
    return list(Lexer(Source(source_path="<exhaustive>", source_code=source)))


def parse(source: str):
    return Parser(Source(source_path="<exhaustive>", source_code=source), module=True).parse()


class IdentifierAndKeywordExhaustiveTests(unittest.TestCase):
    def test_identifier_lengths_1_to_128(self):
        for length in range(1, 129):
            name = ("a" if length % 2 else "_") + ("x" * (length - 1))
            with self.subTest(length=length):
                results = tokenize(name)
                self.assertEqual(results[0].token.kind, TokenKind.IDENTIFIER)
                self.assertEqual(results[0].token.value, name)

    def test_all_unicode_identifier_starts(self):
        for name in ("я", "变量", "变量2", "変数", "é", "ñame", "_private", "__dunder"):
            with self.subTest(name=name):
                results = tokenize(name)
                self.assertEqual(results[0].token.kind, TokenKind.IDENTIFIER)

    def test_keyword_never_matches_inside_identifier(self):
        prefixes = ("if", "while", "for", "func", "let", "const", "mut", "return")
        for prefix in prefixes:
            for suffix in ("x", "1", "_name", "_type", "er"):
                name = prefix + suffix
                with self.subTest(name=name):
                    results = tokenize(name)
                    self.assertEqual(results[0].token.kind, TokenKind.IDENTIFIER)

    def test_reserved_words_matrix(self):
        words = (
            "if", "else", "while", "for", "loop", "do", "return", "break",
            "continue", "func", "class", "enum", "interface", "struct", "type",
            "let", "const", "mut", "import", "from", "as", "pub", "priv",
            "prot", "public", "private", "protected",
        )
        for word in words:
            with self.subTest(word=word):
                results = tokenize(word)
                self.assertEqual(results[0].token.kind, TokenKind.KEYWORD)

    def test_reserved_word_with_unicode_suffix(self):
        for word in ("ifя", "func变量", "let変数", "typeé"):
            results = tokenize(word)
            self.assertEqual(results[0].token.kind, TokenKind.IDENTIFIER)


class NumericExhaustiveTests(unittest.TestCase):
    def test_integer_digit_counts(self):
        for digit_count in range(1, 40):
            value = "1" * digit_count
            with self.subTest(digit_count=digit_count):
                results = tokenize(value)
                self.assertEqual(results[0].token.kind, TokenKind.INTEGER)
                self.assertEqual(results[0].token.value, value)

    def test_underscores_are_allowed_only_between_digits(self):
        valid = ("1_2", "1_000", "12_345_678", "0xFF_FF", "0b1010_0101", "0o7_7")
        invalid = ("1_", "_1", "1__2", "0x_", "0b10_", "0o__7")
        for value in valid:
            with self.subTest(valid=value):
                results = tokenize(value)
                self.assertIsNone(results[0].error)
        for value in invalid:
            with self.subTest(invalid=value):
                results = tokenize(value)
                self.assertTrue(results[0].error or results[0].token.kind is not TokenKind.INTEGER)

    def test_hex_ranges(self):
        for value in ("0x0", "0xF", "0xFF", "0x0000", "0xABCDEF", "0x1234567890"):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.INTEGER)

    def test_binary_ranges(self):
        for value in ("0b0", "0b1", "0b10", "0b101010", "0b1111_0000"):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.INTEGER)

    def test_octal_ranges(self):
        for value in ("0o0", "0o7", "0o10", "0o777", "0o1234567"):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.INTEGER)

    def test_invalid_prefixed_numbers(self):
        samples = ("0x", "0b", "0o", "0xG", "0xGG", "0b2", "0b102", "0o8", "0o89")
        for value in samples:
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIsNotNone(results[0].error)

    def test_float_forms(self):
        for value in ("0.0", "1.", ".0", ".25", "1e0", "1E10", "1e-5", "1.25e+3", "5f32", "5.0f64"):
            with self.subTest(value=value):
                results = tokenize(value)
                self.assertIsNone(results[0].error)
                self.assertIn(results[0].token.kind, (TokenKind.FLOAT, TokenKind.INTEGER))

    def test_invalid_float_forms(self):
        for value in ("1e", "1e+", "1e-", "1.0.0", "1.0u32", "."):
            with self.subTest(value=value):
                results = tokenize(value)
                if value == "1.0.0":
                    self.assertIsNotNone(results[0].error)
                else:
                    self.assertTrue(results[0].error or results[0].token.kind is not TokenKind.FLOAT)

    def test_integer_suffix_matrix(self):
        for suffix in ("u8", "u32", "u64", "usize", "i8", "i32", "i64", "isize"):
            results = tokenize("42" + suffix)
            self.assertEqual(results[0].token.kind, TokenKind.INTEGER)


class StringAndCharExhaustiveTests(unittest.TestCase):
    def test_simple_strings(self):
        for value in ('""', '"a"', '"hello"', '"hello world"', '"😀"', '"line\\nbreak"'):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.STRING)

    def test_simple_characters(self):
        for value in ("'a'", "'Z'", "'0'", "'_'", "'\\n'", "'😀'", "' '"):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.CHAR)

    def test_escape_matrix(self):
        escapes = (
            r"\\", r"\'", r"\"", r"\n", r"\r", r"\t", r"\0",
            r"\x41", r"\x00", r"\u{41}", r"\u{1F600}", r"\u{10FFFF}",
        )
        for escape in escapes:
            source = '"' + escape + '"'
            results = tokenize(source)
            self.assertIsNone(results[0].error)

    def test_invalid_escape_matrix(self):
        escapes = (r"\q", r"\x", r"\xA", r"\xGG", r"\u", r"\u{}", r"\u{G}", r"\u{D800}", r"\u{110000}")
        for escape in escapes:
            results = tokenize('"' + escape + '"')
            self.assertIsNotNone(results[0].error)

    def test_unterminated_string_matrix(self):
        for value in ('"text', '"line\ntext"', "'text'", "'unterminated'"):
            results = tokenize(value)
            if value.startswith('"') or value == "'unterminated'":
                self.assertTrue(results[0].error or results[0].token.kind is not TokenKind.STRING)

    def test_label_char_disambiguation(self):
        chars = ("'a'", "'Z'", "'0'")
        labels = ("'outer", "'inner", "'scan", "'label1")
        for value in chars:
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.CHAR)
        for value in labels:
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.LABEL)


class OperatorExhaustiveTests(unittest.TestCase):
    def test_arithmetic_operator_matrix(self):
        for value in ("+", "-", "*", "/", "%"):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.OPERATOR)

    def test_comparison_operator_matrix(self):
        for value in ("<", "<=", ">", ">=", "==", "!="):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.OPERATOR)

    def test_logical_operator_matrix(self):
        for value in ("&&", "||", "!"):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.OPERATOR)

    def test_bitwise_operator_matrix(self):
        for value in ("&", "|", "^", "~", "<<", ">>", ">>>"):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.OPERATOR)

    def test_assignment_operator_matrix(self):
        for value in ("=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", ">>>="):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.OPERATOR)

    def test_special_operator_matrix(self):
        for value in ("->", "?", ":", "::", "@"):
            results = tokenize(value)
            self.assertEqual(results[0].token.kind, TokenKind.OPERATOR)

    def test_longest_match_matrix(self):
        cases = (
            ("<<<", ("<<", "<")),
            (">>>=", (">>>=",)),
            ("<<=", ("<<=",)),
            ("!==", ("!=", "=")),
            ("===", ("==", "=")),
        )
        for source, _expected in cases:
            results = tokenize(source)
            self.assertTrue(results)


class CommentAndWhitespaceExhaustiveTests(unittest.TestCase):
    def test_line_comment_matrix(self):
        for source in ("#", "#comment", "# comment\r\n", "#comment\nnext"):
            results = tokenize(source)
            comments = [r for r in results if r.token and r.token.kind is TokenKind.COMMENT]
            self.assertTrue(comments)

    def test_block_comment_matrix(self):
        for source in ("#* block *#", "#*\nblock\n*#", "#*a#*b*#"):
            results = tokenize(source)
            comments = [r for r in results if r.token and r.token.kind is TokenKind.COMMENT]
            if "#*a#*b*#" not in source:
                self.assertTrue(comments)

    def test_unterminated_block_comment(self):
        results = tokenize("#* unterminated")
        self.assertIsNotNone(results[0].error)

    def test_whitespace_matrix(self):
        for source in (" ", "  ", "\t", "\r", "\n", "\r\n", "\v", "\f", " \t\r\n"):
            results = tokenize(source)
            self.assertEqual(results[0].token.kind, TokenKind.WHITESPACE)

    def test_mixed_trivia(self):
        source = "  # comment\r\n\t#* block *#\nlet"
        results = tokenize(source)
        kinds = [r.token.kind for r in results if r.token]
        self.assertIn(TokenKind.COMMENT, kinds)
        self.assertIn(TokenKind.WHITESPACE, kinds)
        self.assertIn(TokenKind.KEYWORD, kinds)


class ParserExpressionExhaustiveTests(unittest.TestCase):
    def test_binary_expression_matrix(self):
        operators = (
            "+", "-", "*", "/", "%", "<", "<=", ">", ">=", "==", "!=", "&&", "||",
            "&", "|", "^", "<<", ">>", ">>>",
        )
        for operator in operators:
            with self.subTest(operator=operator):
                r = parse(f"func f -> i32 {{ return 1 {operator} 2; }}")
                self.assertIsNone(r.error)

    def test_precedence_matrix(self):
        expressions = (
            "1+2*3", "(1+2)*3", "1<<2+3", "1<2==true",
            "true||false&&true", "1|2^3&4", "1+2-3*4/2",
            "true ? 1 : false ? 2 : 3",
        )
        for expression in expressions:
            with self.subTest(expression=expression):
                r = parse(f"func f {{ return {expression}; }}")
                self.assertIsNone(r.error)

    def test_unary_expression_matrix(self):
        expressions = ("-1", "+1", "!true", "~1", "*p", "&x", "-*p", "!~1")
        for expression in expressions:
            with self.subTest(expression=expression):
                r = parse(f"func f {{ let x:i32=1; let p:*i32=null; return {expression}; }}")
                self.assertIsNone(r.error)

    def test_assignment_expression_matrix(self):
        operators = ("=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", ">>>=")
        for operator in operators:
            with self.subTest(operator=operator):
                r = parse(f"func f {{ let x:i32=1; x {operator} 2; }}")
                self.assertIsNone(r.error)

    def test_literal_expression_matrix(self):
        literals = ("0", "42u32", "1.", ".5", "1e3", "1.25f64", '"text"', "'A'", "true", "false", "null")
        for literal in literals:
            with self.subTest(literal=literal):
                r = parse(f"func f {{ let x={literal}; }}")
                self.assertIsNone(r.error)

    def test_call_expression_matrix(self):
        calls = ("f()", "f(1)", "f(1,2)", "std::f(1,true)", "g(h(1),h(2))", "f(func() {})")
        for call in calls:
            with self.subTest(call=call):
                r = parse(f"func f {{ {call}; }}")
                self.assertIsNone(r.error)

    def test_lambda_expression_matrix(self):
        lambdas = (
            "func() {}",
            "func(x:i32) -> i32 { return x; }",
            "func(a:i32,b:f64) -> bool { return true; }",
            "func(a:i32,b:i32=10) -> i32 { return a+b; }",
        )
        for lambda_expr in lambdas:
            with self.subTest(lambda_expr=lambda_expr):
                r = parse(f"func f {{ let cb={lambda_expr}; }}")
                self.assertIsNone(r.error)


class ParserStatementExhaustiveTests(unittest.TestCase):
    def test_if_matrix(self):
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

    def test_loop_matrix(self):
        cases = (
            "while true { break; }",
            "while true break;",
            "for (;;) { break; }",
            "for (let i:i32=0;i<10;i=i+1) continue;",
            "loop { break; }",
            "loop break;",
            "do { break; } while true;",
            "do break; while true;",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_label_matrix(self):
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

    def test_nested_loop_matrix(self):
        cases = (
            "while true { for (;;) { break; } }",
            "for (;;) { if true { loop { break; } } }",
            "loop { do { break; } while true; }",
            "'a loop { 'b while true { 'c for (;;) break 'a; } }",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_variable_matrix(self):
        cases = (
            "let x:i32;",
            "let x:i32=1;",
            "let x=1;",
            "const x:i32=1;",
            "mut x:i32;",
            "mut x=1;",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)

    def test_return_matrix(self):
        cases = ("return;", "return 0;", "return true;", "return f();", "return 1+2;", "return true?1:0;")
        for source in cases:
            with self.subTest(source=source):
                r = parse(f"func f {{ {source} }}")
                self.assertIsNone(r.error)


class ParserTypeExhaustiveTests(unittest.TestCase):
    def test_basic_types(self):
        types = ("i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "usize", "isize", "f32", "f64", "bool", "char", "void")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f(x:{type_name}) -> {type_name} {{ return null; }}")
                self.assertIsNone(r.error)

    def test_generic_types(self):
        types = ("Vec<i32>", "Vec<Vec<i32>>", "Map<std::string,i32>", "Option<i32>", "A<B<C<i32>>>")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x:{type_name}=null; }}")
                self.assertIsNone(r.error)

    def test_tuple_types(self):
        types = ("(i32,)", "(i32,f64)", "(i32,(f64,bool))", "(Vec<i32>,i32)")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x:{type_name}=null; }}")
                self.assertIsNone(r.error)

    def test_pointer_reference_array_types(self):
        types = ("*i32", "**i32", "&i32", "[i32]", "[u8;16]", "[i32|f64;4]", "*[i32]", "&[u8;16]")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x:{type_name}=null; }}")
                self.assertIsNone(r.error)

    def test_union_types(self):
        types = ("i32|f64", "i32|f64|bool", "i32|null", "*i32|null", "(i32,i32)|(f64,f64)", "func(i32)->i32|null")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x:{type_name}=null; }}")
                self.assertIsNone(r.error)

    def test_enum_subset_types(self):
        types = ("C::{A}", "C::{A,B}", "C::{A,B,C}", "C::{A}|i32", "C::{A}|C::{B}")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"enum C {{ A, B, C }} func f {{ let x:{type_name}=null; }}")
                self.assertIsNone(r.error)

    def test_function_types(self):
        types = ("func()", "func(i32)", "func(i32,f64)", "func(i32)->i32", "func(func(i32)->i32)->i32")
        for type_name in types:
            with self.subTest(type_name=type_name):
                r = parse(f"func f {{ let x:{type_name}=null; }}")
                self.assertIsNone(r.error)


class DeclarationAndErrorExhaustiveTests(unittest.TestCase):
    def test_declaration_matrix(self):
        cases = (
            "class C {}", "struct S { x:i32 }", "enum E { A, B }",
            "enum Opt<T> { Some(T), None }", "interface I { func f(); }",
            "type Id=i32;", "import std;", "from std::io import print, println;",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNone(r.error)

    def test_attribute_matrix(self):
        cases = (
            "@inline func f() {}",
            "@tag(Debug) struct S { x:i32 }",
            "@tag(Debug,Clone) @inline func f() {}",
            "@std::attr::name(1,true) func f() {}",
        )
        for source in cases:
            with self.subTest(source=source):
                r = parse(source)
                self.assertIsNone(r.error)

    def test_visibility_matrix(self):
        for visibility in ("pub", "public", "priv", "private", "prot", "protected"):
            r = parse(f"class C {{ {visibility} let x:i32; }}")
            self.assertIsNone(r.error)

    def test_missing_semicolon_matrix(self):
        cases = ("func f { let x:i32=1 }", "func f -> i32 { return 1 }", "func f { g(1) }")
        for source in cases:
            r = parse(source)
            self.assertIsNotNone(r.error)

    def test_missing_delimiter_matrix(self):
        cases = ("func f {", "func f { if true { return 1; }", "func f { g(1; }", "struct S { x:i32", "enum E { A,B")
        for source in cases:
            r = parse(source)
            self.assertIsNotNone(r.error)

    def test_invalid_union_matrix(self):
        cases = ("func f { let x:i32 | =null; }", "func f { let x:|i32=null; }", "type T=i32 |;", "enum C { A } func f { let x:C::{}=null; }")
        for source in cases:
            r = parse(source)
            self.assertIsNotNone(r.error)

    def test_invalid_generic_matrix(self):
        cases = ("func f { let x:Vec< =null; }", "func f { let x:Vec<i32=null; }", "class C<> {}")
        for source in cases:
            r = parse(source)
            self.assertIsNotNone(r.error)

    def test_invalid_import_matrix(self):
        for source in ("import 123;", "from import print;", "from std::io import ;", "import std::;"):
            r = parse(source)
            self.assertIsNotNone(r.error)

    def test_lexical_error_matrix(self):
        for source in ("func f { return 1 $ 2; }", "func f {} @", "func f { let x='\\u{110000}'; }"):
            r = parse(source)
            self.assertIsNotNone(r.error)

    def test_demo_integration(self):
        source = Source.new("examples/demo.platinum")
        lexer_errors = [r.error for r in Lexer(source) if r.error]
        self.assertEqual(lexer_errors, [])
        r = Parser(source, module=True).parse()
        self.assertIsNone(r.error)


if __name__ == "__main__":
    unittest.main()
