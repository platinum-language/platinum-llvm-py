import unittest

from platinum.lexer import Lexer, Source, TokenKind
from platinum.parser import Parser, ast


def parse(source: str):
    return Parser(Source(source_path="<edge-test>", source_code=source), module=True).parse()


class LexerEdgeCaseTests(unittest.TestCase):
    def test_empty_source(self):
        results = list(Lexer(Source("<test>", "")))
        self.assertEqual([r.token.kind for r in results], [TokenKind.EOF])

    def test_crlf_whitespace(self):
        results = list(Lexer(Source("<test>", "\r\n")))
        self.assertEqual(results[0].token.kind, TokenKind.WHITESPACE)
        self.assertEqual(results[0].token.value, "\r\n")

    def test_comment_after_code(self):
        results = list(Lexer(Source("<test>", "let x=1; # comment")))
        kinds = [r.token.kind for r in results if r.token]
        self.assertIn(TokenKind.COMMENT, kinds)
        self.assertEqual(results[-1].token.kind, TokenKind.EOF)

    def test_nested_block_comments_are_not_supported_as_nested(self):
        results = list(Lexer(Source("<test>", "#* outer #* inner *#")))
        self.assertIsNone(results[0].error)
        self.assertEqual(results[0].token.kind, TokenKind.COMMENT)

    def test_multiple_comments(self):
        results = list(Lexer(Source("<test>", "# one\r\n# two\n#* three *#")))
        comments = [r.token.value for r in results if r.token and r.token.kind is TokenKind.COMMENT]
        self.assertEqual(comments, ["# one", "# two", "#* three *#"])

    def test_simple_escape_characters(self):
        results = list(Lexer(Source("<test>", r'"\\\"\'\n\r\t\0"')))
        self.assertEqual(results[0].token.kind, TokenKind.STRING)

    def test_unicode_escape_ascii(self):
        results = list(Lexer(Source("<test>", r'"\u{41}"')))
        self.assertEqual(results[0].token.value, "A")

    def test_unicode_escape_max_valid(self):
        results = list(Lexer(Source("<test>", r'"\u{10FFFF}"')))
        self.assertEqual(results[0].token.kind, TokenKind.STRING)

    def test_unicode_escape_surrogate_rejected(self):
        results = list(Lexer(Source("<test>", r'"\u{D800}"')))
        self.assertIsNotNone(results[0].error)

    def test_hex_escape_short_rejected(self):
        results = list(Lexer(Source("<test>", r'"\xA"')))
        self.assertIsNotNone(results[0].error)

    def test_hex_escape_short_rejected_again(self):
        results = list(Lexer(Source("<test>", r'"\xGG"')))
        self.assertIsNotNone(results[0].error)

    def test_char_literal_a(self):
        results = list(Lexer(Source("<test>", "'a'")))
        self.assertEqual(results[0].token.kind, TokenKind.CHAR)
        self.assertEqual(results[0].token.value, "a")

    def test_char_literal_unicode(self):
        results = list(Lexer(Source("<test>", "'😀'")))
        self.assertEqual(results[0].token.kind, TokenKind.CHAR)
        self.assertEqual(results[0].token.value, "😀")

    def test_label_not_char_literal(self):
        results = list(Lexer(Source("<test>", "'outer")))
        self.assertEqual(results[0].token.kind, TokenKind.LABEL)
        self.assertEqual(results[0].token.value, "outer")

    def test_empty_char_rejected(self):
        results = list(Lexer(Source("<test>", "''")))
        self.assertIsNotNone(results[0].error)

    def test_multi_char_literal_rejected(self):
        results = list(Lexer(Source("<test>", "'ab'")))
        self.assertIsNotNone(results[0].error)

    def test_all_boolean_literal_spellings(self):
        results = list(Lexer(Source("<test>", "true false null")))
        values = [(r.token.kind, r.token.value) for r in results if r.token and r.token.kind is not TokenKind.WHITESPACE]
        self.assertEqual(values[:-1], [(TokenKind.BOOLEAN, "true"), (TokenKind.BOOLEAN, "false"), (TokenKind.NULL, "null")])

    def test_keyword_prefixes_are_identifiers(self):
        results = list(Lexer(Source("<test>", "ifx while_loop for2 func_name")))
        ids = [r.token.value for r in results if r.token and r.token.kind is TokenKind.IDENTIFIER]
        self.assertEqual(ids, ["ifx", "while_loop", "for2", "func_name"])

    def test_keywords_are_exact_matches(self):
        results = list(Lexer(Source("<test>", "if while loop func let return")))
        kinds = [r.token.kind for r in results if r.token and r.token.kind is not TokenKind.WHITESPACE]
        self.assertEqual(kinds.count(TokenKind.KEYWORD), 6)

    def test_decimal_integer(self):
        results = list(Lexer(Source("<test>", "123")))
        self.assertEqual(results[0].token.kind, TokenKind.INTEGER)

    def test_leading_decimal_zero(self):
        results = list(Lexer(Source("<test>", "001")))
        self.assertEqual(results[0].token.kind, TokenKind.INTEGER)

    def test_underscores_between_digits(self):
        results = list(Lexer(Source("<test>", "1_000_000")))
        self.assertEqual(results[0].token.value, "1_000_000")

    def test_double_underscore_rejected(self):
        results = list(Lexer(Source("<test>", "1__000")))
        self.assertIsNotNone(results[0].error)

    def test_trailing_underscore_rejected(self):
        results = list(Lexer(Source("<test>", "100_")))
        self.assertIsNotNone(results[0].error)

    def test_hex_uppercase(self):
        results = list(Lexer(Source("<test>", "0xDEAD_BEEF")))
        self.assertEqual(results[0].token.kind, TokenKind.INTEGER)

    def test_hex_missing_digits_rejected(self):
        results = list(Lexer(Source("<test>", "0x")))
        self.assertIsNotNone(results[0].error)

    def test_binary_missing_digits_rejected(self):
        results = list(Lexer(Source("<test>", "0b")))
        self.assertIsNotNone(results[0].error)

    def test_octal_missing_digits_rejected(self):
        results = list(Lexer(Source("<test>", "0o")))
        self.assertIsNotNone(results[0].error)

    def test_binary_invalid_digit_rejected(self):
        results = list(Lexer(Source("<test>", "0b102")))
        self.assertIsNotNone(results[0].error)

    def test_octal_invalid_digit_rejected(self):
        results = list(Lexer(Source("<test>", "0o89")))
        self.assertIsNotNone(results[0].error)

    def test_float_dot(self):
        results = list(Lexer(Source("<test>", ".5")))
        self.assertEqual(results[0].token.kind, TokenKind.FLOAT)

    def test_float_exponent_positive(self):
        results = list(Lexer(Source("<test>", "1e+20")))
        self.assertEqual(results[0].token.kind, TokenKind.FLOAT)

    def test_float_exponent_negative(self):
        results = list(Lexer(Source("<test>", "1e-20")))
        self.assertEqual(results[0].token.kind, TokenKind.FLOAT)

    def test_float_missing_exponent_rejected(self):
        results = list(Lexer(Source("<test>", "1e+")))
        self.assertIsNotNone(results[0].error)

    def test_float_suffix(self):
        results = list(Lexer(Source("<test>", "1.25f64")))
        self.assertEqual(results[0].token.kind, TokenKind.FLOAT)
        self.assertEqual(results[0].token.value, "1.25f64")

    def test_integer_suffix_u32(self):
        results = list(Lexer(Source("<test>", "42u32")))
        self.assertEqual(results[0].token.value, "42u32")

    def test_integer_suffix_usize(self):
        results = list(Lexer(Source("<test>", "42usize")))
        self.assertEqual(results[0].token.value, "42usize")

    def test_integer_suffix_isize(self):
        results = list(Lexer(Source("<test>", "42isize")))
        self.assertEqual(results[0].token.value, "42isize")

    def test_float_with_integer_suffix_rejected(self):
        results = list(Lexer(Source("<test>", "1.0u32")))
        self.assertIsNotNone(results[0].error)

    def test_numeric_suffix_with_name_rejected(self):
        results = list(Lexer(Source("<test>", "42u32name")))
        self.assertIsNotNone(results[0].error)

    def test_all_assignment_operators(self):
        results = list(Lexer(Source("<test>", "= += -= *= /= %= &= |= ^= <<= >>= >>>=")))
        values = [r.token.value for r in results if r.token and r.token.kind is TokenKind.OPERATOR]
        self.assertEqual(values, ["=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", ">>>="])

    def test_longest_shift_operator(self):
        results = list(Lexer(Source("<test>", ">>>")))
        self.assertEqual(results[0].token.value, ">>>")

    def test_unexpected_dollar_recovered(self):
        results = list(Lexer(Source("<test>", "a$b")))
        self.assertIsNotNone(results[1].error)
        self.assertEqual(results[2].token.kind, TokenKind.IDENTIFIER)

    def test_operator_before_eof(self):
        results = list(Lexer(Source("<test>", "?")))
        self.assertEqual(results[0].token.value, "?")
        self.assertEqual(results[1].token.kind, TokenKind.EOF)

    def test_punctuation_all(self):
        results = list(Lexer(Source("<test>", ".,;(){}[]")))
        self.assertTrue(all(r.token.kind is TokenKind.PUNCTUATION for r in results[:-1]))


class ParserEdgeCaseTests(unittest.TestCase):
    def test_empty_module(self):
        r = parse("")
        self.assertIsNone(r.error)
        self.assertEqual(r.node.statements.statements, [])

    def test_whitespace_only_module(self):
        r = parse(" \t\r\n")
        self.assertIsNone(r.error)
        self.assertEqual(r.node.statements.statements, [])

    def test_comment_only_module(self):
        r = parse("# only comment")
        self.assertIsNone(r.error)

    def test_block_comment_only_module(self):
        r = parse("#* only block *#")
        self.assertIsNone(r.error)

    def test_import_without_alias(self):
        r = parse("import std::io;")
        self.assertIsNone(r.error)
        self.assertIsNone(r.node.imports[0].alias)

    def test_import_with_alias(self):
        r = parse("import std::io as io;")
        self.assertIsNone(r.error)
        self.assertEqual(r.node.imports[0].alias, "io")

    def test_from_import_one(self):
        r = parse("from std::io import print;")
        self.assertIsNone(r.error)
        self.assertEqual(r.node.imports[0].names, ("print",))

    def test_from_import_many(self):
        r = parse("from std::io import print, println, read;")
        self.assertIsNone(r.error)
        self.assertEqual(r.node.imports[0].names, ("print", "println", "read"))

    def test_multiple_imports(self):
        r = parse("import a; import b::c as bc;")
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.imports), 2)

    def test_function_no_params_no_type(self):
        r = parse("func f {}")
        self.assertIsNone(r.error)
        self.assertEqual(r.node.statements.statements[0].name, "f")

    def test_function_empty_params(self):
        r = parse("func f() {}")
        self.assertIsNone(r.error)

    def test_function_positional_params(self):
        r = parse("func f(a: i32, b: f64) {}")
        self.assertIsNone(r.error)
        fn = r.node.statements.statements[0]
        self.assertEqual(len(fn.parameters.positional), 2)

    def test_function_default_param(self):
        r = parse("func f(a: i32 = 1) {}")
        self.assertIsNone(r.error)
        fn = r.node.statements.statements[0]
        self.assertEqual(len(fn.parameters.default), 1)

    def test_function_mixed_params(self):
        r = parse("func f(a: i32, b: i32 = 2) {}")
        self.assertIsNone(r.error)

    def test_function_generic(self):
        r = parse("func id<T>(x: T) -> T { return x; }")
        self.assertIsNone(r.error)
        self.assertEqual(r.node.statements.statements[0].type_parameters, ("T",))

    def test_function_pointer_param(self):
        r = parse("func f(p: *i32) {}")
        self.assertIsNone(r.error)

    def test_function_reference_param(self):
        r = parse("func f(p: &i32) {}")
        self.assertIsNone(r.error)

    def test_function_tuple_param(self):
        r = parse("func f(p: (i32, f64)) {}")
        self.assertIsNone(r.error)

    def test_function_func_type_param(self):
        r = parse("func f(cb: func(i32) -> i32) {}")
        self.assertIsNone(r.error)

    def test_function_union_param(self):
        r = parse("func f(x: i32 | f64 | null) {}")
        self.assertIsNone(r.error)

    def test_variable_let_inferred(self):
        r = parse("func f {}")
        self.assertIsNone(r.error)

    def test_variable_types_and_initializers(self):
        r = parse("func f { let a = 1; let b: i32 = 2; const c: i32 = 3; mut d: i32 = 4; }")
        self.assertIsNone(r.error)

    def test_variable_pointer_type(self):
        r = parse("func f { let p: *i32 = null; }")
        self.assertIsNone(r.error)

    def test_variable_reference_type(self):
        r = parse("func f { let p: &i32 = null; }")
        self.assertIsNone(r.error)

    def test_variable_array_slice_type(self):
        r = parse("func f { let p: [u8] = null; }")
        self.assertIsNone(r.error)

    def test_variable_fixed_array_type(self):
        r = parse("func f { let p: [u8; 256] = null; }")
        self.assertIsNone(r.error)

    def test_variable_union_type(self):
        r = parse("func f { let p: i32 | f64 | null = null; }")
        self.assertIsNone(r.error)

    def test_variable_enum_subset_type(self):
        r = parse("enum C { A, B } func f { let p: C::{A} = null; }")
        self.assertIsNone(r.error)

    def test_if_block(self):
        r = parse("func f { if true { return 1; } }")
        self.assertIsInstance(r.node.statements.statements[0].body.statements[0], ast.IfStatement)

    def test_if_single_statement(self):
        r = parse("func f { if true return 1; }")
        self.assertIsNone(r.error)

    def test_if_else_block(self):
        r = parse("func f { if true { return 1; } else { return 0; } }")
        self.assertIsNone(r.error)

    def test_if_else_single_statement(self):
        r = parse("func f { if true return 1; else return 0; }")
        self.assertIsNone(r.error)

    def test_else_if_chain(self):
        r = parse("func f { if false return 1; else if false return 2; else return 0; }")
        self.assertIsInstance(r.node.statements.statements[0].body.statements[0].else_branch, ast.IfStatement)

    def test_while_block(self):
        r = parse("func f { while true { break; } }")
        self.assertIsNone(r.error)

    def test_while_single_statement(self):
        r = parse("func f { while true break; }")
        self.assertIsNone(r.error)

    def test_for_full(self):
        r = parse("func f { for (let i: i32 = 0; i < 10; i = i + 1) { break; } }")
        self.assertIsNone(r.error)

    def test_for_empty_clauses(self):
        r = parse("func f { for (;;) { break; } }")
        self.assertIsNone(r.error)

    def test_for_expression_init(self):
        r = parse("func f { let i: i32 = 0; for (i = 0; i < 10; i = i + 1) break; }")
        self.assertIsNone(r.error)

    def test_loop_block(self):
        r = parse("func f { loop { break; } }")
        self.assertIsNone(r.error)

    def test_loop_single_statement(self):
        r = parse("func f { loop break; }")
        self.assertIsNone(r.error)

    def test_do_while_block(self):
        r = parse("func f { do { break; } while true; }")
        self.assertIsNone(r.error)

    def test_do_while_single_statement(self):
        r = parse("func f { do break; while true; }")
        self.assertIsNone(r.error)

    def test_labeled_while(self):
        r = parse("func f { 'outer while true { break 'outer; } }")
        self.assertIsNone(r.error)

    def test_labeled_for(self):
        r = parse("func f { 'outer for (;;) { continue 'outer; } }")
        self.assertIsNone(r.error)

    def test_labeled_loop(self):
        r = parse("func f { 'outer loop { break 'outer; } }")
        self.assertIsNone(r.error)

    def test_labeled_do_while(self):
        r = parse("func f { 'outer do break 'outer; while true; }")
        self.assertIsNone(r.error)

    def test_nested_loop_labels(self):
        r = parse("func f { 'a loop { 'b while true { 'c for (;;) break 'a; } } }")
        self.assertIsNone(r.error)

    def test_break_without_label(self):
        r = parse("func f { loop break; }")
        self.assertIsNone(r.error)

    def test_continue_without_label(self):
        r = parse("func f { loop continue; }")
        self.assertIsNone(r.error)

    def test_return_value(self):
        r = parse("func f -> i32 { return 42; }")
        self.assertIsInstance(r.node.statements.statements[0].body.statements[0].value, ast.LiteralExpression)

    def test_return_no_value(self):
        r = parse("func f -> void { return; }")
        self.assertIsNone(r.node.statements.statements[0].body.statements[0].value)

    def test_return_expression(self):
        r = parse("func f -> i32 { return 1 + 2 * 3; }")
        self.assertIsInstance(r.node.statements.statements[0].body.statements[0].value, ast.BinaryExpression)

    def test_lambda_as_initializer(self):
        r = parse("func f { let cb = func(x: i32) -> i32 { return x + 1; }; }")
        self.assertIsInstance(r.node.statements.statements[0].body.statements[0].initializer, ast.LambdaExpression)

    def test_lambda_as_argument(self):
        r = parse("func f { apply(func(x: i32) -> i32 { return x; }, 1); }")
        self.assertIsNone(r.error)

    def test_lambda_return_type(self):
        r = parse("func f { let cb: func(i32) -> i32 = null; }")
        self.assertIsInstance(r.node.statements.statements[0].body.statements[0].var_type, ast.FuncType)

    def test_lambda_complex_param(self):
        r = parse("func f { let cb: func((i32, f64), *i32) -> i32 | null = null; }")
        self.assertIsNone(r.error)

    def test_simple_addition_precedence(self):
        r = parse("func f -> i32 { return 1 + 2; }")
        expr = r.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.operator, ast.BinaryOperator.ADDITION)

    def test_multiplication_precedence(self):
        r = parse("func f -> i32 { return 1 + 2 * 3; }")
        expr = r.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.operator, ast.BinaryOperator.ADDITION)
        self.assertEqual(expr.right.operator, ast.BinaryOperator.MULTIPLICATION)

    def test_parentheses_precedence(self):
        r = parse("func f -> i32 { return (1 + 2) * 3; }")
        expr = r.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.operator, ast.BinaryOperator.MULTIPLICATION)
        self.assertEqual(expr.left.operator, ast.BinaryOperator.ADDITION)

    def test_shift_precedence(self):
        r = parse("func f -> i32 { return 8 >> 2 >>> 1; }")
        expr = r.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.operator, ast.BinaryOperator.SHIFT_RIGHT_UNSIGNED)

    def test_bitwise_precedence(self):
        r = parse("func f -> i32 { return 1 | 2 ^ 3 & 4; }")
        expr = r.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.operator, ast.BinaryOperator.BITWISE_OR)

    def test_comparison_then_equality(self):
        r = parse("func f -> i32 { return 1 < 2 == true; }")
        expr = r.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.operator, ast.BinaryOperator.EQUAL)

    def test_logical_and_then_or(self):
        r = parse("func f -> i32 { return true || false && true; }")
        expr = r.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.operator, ast.BinaryOperator.LOGIC_OR)

    def test_ternary_right_association(self):
        r = parse("func f -> i32 { return true ? 1 : false ? 2 : 3; }")
        expr = r.node.statements.statements[0].body.statements[0].value
        self.assertIsInstance(expr.false_expr, ast.TernaryExpression)

    def test_assignment_right_association(self):
        r = parse("func f { let a: i32 = 0; let b: i32 = 0; a = b = 1; }")
        expr = r.node.statements.statements[0].body.statements[2].expression
        self.assertIsInstance(expr.value, ast.AssignmentExpression)

    def test_all_compound_assignments_parse(self):
        for op in ("+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", ">>>="):
            with self.subTest(op=op):
                r = parse(f"func f {{ let x: i32 = 1; x {op} 1; }}")
                self.assertIsNone(r.error)

    def test_unary_negation(self):
        r = parse("func f -> i32 { return -1; }")
        self.assertIsInstance(r.node.statements.statements[0].body.statements[0].value, ast.UnaryExpression)

    def test_unary_multiple(self):
        r = parse("func f -> i32 { return !!true; }")
        self.assertIsNone(r.error)

    def test_call_no_arguments(self):
        r = parse("func f { g(); }")
        call = r.node.statements.statements[0].body.statements[0].expression
        self.assertEqual(call.arguments, [])

    def test_call_many_arguments(self):
        r = parse("func f { g(1, 2, 3); }")
        call = r.node.statements.statements[0].body.statements[0].expression
        self.assertEqual(len(call.arguments), 3)

    def test_nested_calls(self):
        r = parse("func f { g(h(1), h(2)); }")
        call = r.node.statements.statements[0].body.statements[0].expression
        self.assertIsInstance(call.arguments[0], ast.CallExpression)

    def test_name_path_expression(self):
        r = parse("func f { return std::io::value; }")
        expr = r.node.statements.statements[0].body.statements[0].value
        self.assertEqual(expr.path.parts, ("std", "io", "value"))

    def test_class_plain(self):
        r = parse("class Shape {}")
        self.assertIsNone(r.error)

    def test_class_generic(self):
        r = parse("class Box<T> {}")
        self.assertEqual(r.node.statements.statements[0].type_parameters, ("T",))

    def test_class_inheritance(self):
        r = parse("class Circle : Shape {}")
        self.assertIsNone(r.error)

    def test_class_generic_inheritance(self):
        r = parse("class Box<T> : Container<T> {}")
        cls = r.node.statements.statements[0]
        self.assertEqual(cls.base.parts, ("Container",))

    def test_class_visibility_members(self):
        r = parse("class C { pub let x: i32; priv let y: i32; prot let z: i32; }")
        members = r.node.statements.statements[0].body.statements
        self.assertEqual([m.visibility for m in members], ["pub", "priv", "prot"])

    def test_class_attributes_on_members(self):
        r = parse("class C { @inline pub func f() {} }")
        fn = r.node.statements.statements[0].body.statements[0]
        self.assertEqual(fn.visibility, "pub")
        self.assertEqual(fn.attributes[0].name.parts, ("inline",))

    def test_struct_empty(self):
        r = parse("struct Empty {}")
        self.assertIsNone(r.error)

    def test_struct_fields(self):
        r = parse("struct Point { x: f64, y: f64 }")
        st = r.node.statements.statements[0]
        self.assertEqual([f.name for f in st.fields], ["x", "y"])

    def test_struct_union_field(self):
        r = parse("struct S { x: i32 | f64 }")
        self.assertIsNone(r.error)

    def test_struct_pointer_field(self):
        r = parse("struct S { x: *i32 }")
        self.assertIsNone(r.error)

    def test_struct_array_field(self):
        r = parse("struct S { data: [u8; 256] }")
        self.assertIsNone(r.error)

    def test_enum_empty(self):
        r = parse("enum E {}")
        self.assertIsNone(r.error)

    def test_enum_plain_variants(self):
        r = parse("enum C { A, B, C }")
        en = r.node.statements.statements[0]
        self.assertEqual([v.name for v in en.variants], ["A", "B", "C"])

    def test_enum_payloads(self):
        r = parse("enum E { A(i32), B(f64, bool), C }")
        en = r.node.statements.statements[0]
        self.assertEqual(len(en.variants[0].fields), 1)
        self.assertEqual(len(en.variants[1].fields), 2)

    def test_enum_discriminants(self):
        r = parse("enum E { A = 1, B = 2 }")
        en = r.node.statements.statements[0]
        self.assertIsNotNone(en.variants[0].value)
        self.assertIsNotNone(en.variants[1].value)

    def test_enum_generic(self):
        r = parse("enum Option<T> { Some(T), None }")
        en = r.node.statements.statements[0]
        self.assertEqual(en.type_parameters, ("T",))

    def test_enum_path_name(self):
        r = parse("enum m::C { A, B }")
        self.assertIsNone(r.error)

    def test_enum_subset_plain(self):
        r = parse("enum C { A, B, C } func f { let x: C::{A, B} = null; }")
        self.assertIsNone(r.error)

    def test_enum_subset_union(self):
        r = parse("enum C { A, B } func f { let x: C::{A} | C::{B}; }")
        self.assertIsNone(r.error)

    def test_enum_subset_in_union_with_type(self):
        r = parse("enum C { A, B } func f { let x: C::{A} | i32 | null = null; }")
        self.assertIsNone(r.error)

    def test_enum_subset_nested_path(self):
        r = parse("enum m::C { A, B } func f { let x: m::C::{A} = null; }")
        self.assertIsNone(r.error)

    def test_union_plain(self):
        r = parse("func f { let x: i32 | f64 = 1; }")
        self.assertIsInstance(r.node.statements.statements[0].body.statements[0].var_type, ast.UnionType)

    def test_union_many(self):
        r = parse("func f { let x: i32 | f64 | bool | null = null; }")
        u = r.node.statements.statements[0].body.statements[0].var_type
        self.assertEqual(len(u.alternatives), 4)

    def test_union_pointer(self):
        r = parse("func f { let x: *i32 | null = null; }")
        u = r.node.statements.statements[0].body.statements[0].var_type
        self.assertIsInstance(u.alternatives[0], ast.PointerType)

    def test_union_tuple(self):
        r = parse("func f { let x: (i32, i32) | (f64, f64) = null; }")
        self.assertIsNone(r.error)

    def test_union_func_type(self):
        r = parse("func f { let x: func(i32) -> i32 | null = null; }")
        self.assertIsNone(r.error)

    def test_pointer_type(self):
        r = parse("func f { let x: *i32 = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.PointerType)

    def test_pointer_pointer_type(self):
        r = parse("func f { let x: **i32 = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.PointerType)
        self.assertIsInstance(decl.var_type.pointee, ast.PointerType)

    def test_reference_type(self):
        r = parse("func f { let x: &i32 = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.ReferenceType)

    def test_array_slice_type(self):
        r = parse("func f { let x: [i32] = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.ArrayType)
        self.assertIsNone(decl.var_type.size)

    def test_array_fixed_type(self):
        r = parse("func f { let x: [u8; 256] = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.ArrayType)
        self.assertIsNotNone(decl.var_type.size)

    def test_array_of_union_type(self):
        r = parse("func f { let x: [i32 | f64; 4] = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type.element, ast.UnionType)

    def test_generic_type(self):
        r = parse("func f { let x: Vec<i32> = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertEqual(len(decl.var_type.arguments), 1)

    def test_nested_generic_type(self):
        r = parse("func f { let x: Map<std::string, Vec<i32>> = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertEqual(decl.var_type.name_path.parts, ("Map",))

    def test_deep_generic_type(self):
        r = parse("func f { let x: A<B<C<D<i32>>>> = null; }")
        self.assertIsNone(r.error)

    def test_tuple_type_two(self):
        r = parse("func f { let x: (i32, f64) = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type, ast.TupleType)
        self.assertEqual(len(decl.var_type.elements), 2)

    def test_tuple_type_nested(self):
        r = parse("func f { let x: (i32, (f64, bool)) = null; }")
        decl = r.node.statements.statements[0].body.statements[0]
        self.assertIsInstance(decl.var_type.elements[1], ast.TupleType)

    def test_type_alias(self):
        r = parse("type UserId = u64;")
        self.assertIsInstance(r.node.statements.statements[0], ast.TypeAliasStatement)

    def test_type_alias_union(self):
        r = parse("type Number = i32 | f64;")
        self.assertIsNone(r.error)

    def test_type_alias_generic(self):
        r = parse("type ListInt = Vec<i32>;")
        self.assertIsNone(r.error)

    def test_type_alias_tuple(self):
        r = parse("type Pair = (i32, i32);")
        self.assertIsNone(r.error)

    def test_attribute_derive(self):
        r = parse("@derive(Debug, Clone) struct S { x: i32 }")
        st = r.node.statements.statements[0]
        self.assertEqual(st.attributes[0].name.parts, ("derive",))

    def test_attribute_inline(self):
        r = parse("@inline func f() {}")
        fn = r.node.statements.statements[0]
        self.assertEqual(fn.attributes[0].name.parts, ("inline",))

    def test_attribute_multiple(self):
        r = parse("@derive(Debug) @inline func f() {}")
        fn = r.node.statements.statements[0]
        self.assertEqual(len(fn.attributes), 2)

    def test_attribute_path(self):
        r = parse("@std::attr::x(1) func f() {}")
        fn = r.node.statements.statements[0]
        self.assertEqual(fn.attributes[0].name.parts, ("std", "attr", "x"))

    def test_class_public_alias_visibility(self):
        r = parse("public class C { public let x: i32; private let y: i32; protected let z: i32; }")
        cls = r.node.statements.statements[0]
        self.assertEqual(cls.visibility, "pub")
        self.assertEqual([m.visibility for m in cls.body.statements], ["pub", "priv", "prot"])

    def test_interface_methods(self):
        r = parse("interface I { func f(x: i32) -> i32; func g(); }")
        iface = r.node.statements.statements[0]
        self.assertEqual(len(iface.methods), 2)

    def test_interface_generic_method(self):
        r = parse("interface I { func id<T>(x: T) -> T; }")
        self.assertIsNone(r.error)

    def test_comments_in_block(self):
        r = parse("func f { # comment\n let x: i32 = 1; #* block *# return x; }")
        self.assertIsNone(r.error)

    def test_comments_between_return_parts(self):
        r = parse("func f -> i32 { return # comment\n 1; }")
        self.assertIsNone(r.error)

    def test_comments_between_type_path(self):
        r = parse("func f { let x: std::# comment\n io = null; }")
        self.assertIsNone(r.error)

    def test_nested_blocks(self):
        r = parse("func f { if true { while true { loop { break; } } } }")
        self.assertIsNone(r.error)

    def test_malformed_missing_semicolon_expression_statement(self):
        r = parse("func f { g(1) }")
        self.assertIsNotNone(r.error)

    def test_malformed_missing_return_semicolon(self):
        r = parse("func f -> i32 { return 1 }")
        self.assertIsNotNone(r.error)

    def test_malformed_missing_var_semicolon(self):
        r = parse("func f { let x: i32 = 1 }")
        self.assertIsNotNone(r.error)

    def test_malformed_missing_block_close(self):
        r = parse("func f {")
        self.assertIsNotNone(r.error)

    def test_malformed_missing_if_block_close(self):
        r = parse("func f { if true { return 1; }")
        self.assertIsNotNone(r.error)

    def test_malformed_missing_call_close(self):
        r = parse("func f { g(1; }")
        self.assertIsNotNone(r.error)

    def test_malformed_union_missing_rhs(self):
        r = parse("func f { let x: i32 | = null; }")
        self.assertIsNotNone(r.error)

    def test_malformed_empty_subset(self):
        r = parse("enum C { A } func f { let x: C::{} = null; }")
        self.assertIsNotNone(r.error)

    def test_malformed_unclosed_generic(self):
        r = parse("func f { let x: Vec<i32 = null; }")
        self.assertIsNotNone(r.error)

    def test_malformed_unclosed_array(self):
        r = parse("func f { let x: [i32 = null; }")
        self.assertIsNotNone(r.error)

    def test_malformed_pointer_missing_type(self):
        r = parse("func f { let x: * = null; }")
        self.assertIsNotNone(r.error)

    def test_malformed_enum_missing_name(self):
        r = parse("enum { A }")
        self.assertIsNotNone(r.error)

    def test_malformed_struct_field_missing_type(self):
        r = parse("struct S { x }")
        self.assertIsNotNone(r.error)

    def test_malformed_interface_not_signature(self):
        r = parse("interface I { let x: i32; }")
        self.assertIsNotNone(r.error)

    def test_malformed_import_number(self):
        r = parse("import 123;")
        self.assertIsNotNone(r.error)

    def test_malformed_from_import_empty_names(self):
        r = parse("from std::io import ;")
        self.assertIsNotNone(r.error)

    def test_malformed_label_break_missing_label(self):
        r = parse("func f { loop { break '; }")
        self.assertIsNotNone(r.error)

    def test_lexical_error_in_module(self):
        r = parse("func f { return 1 $ 2; }")
        self.assertIsNotNone(r.error)
        self.assertIn("Lexical error", r.error)

    def test_lexical_error_trailing_module(self):
        r = parse("func f {} $")
        self.assertIsNotNone(r.error)
        self.assertIn("Lexical error", r.error)

    def test_sample_demo_parse_integration(self):
        source = Source.new("examples/demo.platinum")
        lexer_errors = [r.error for r in Lexer(source) if r.error]
        self.assertEqual(lexer_errors, [])
        r = Parser(source, module=True).parse()
        self.assertIsNone(r.error)


if __name__ == "__main__":
    unittest.main()
