import unittest

from platinum.lexer.lexer import Lexer, LexerResult
from platinum.lexer.source import Source
from platinum.lexer.tokens import Token, TokenKind


class LexerTests(unittest.TestCase):
    def tokenize(self, source: str) -> list[LexerResult]:
        return list(Lexer(Source(source_path="<test>", source_code=source)))

    def test_eof_is_emitted_once(self) -> None:
        self.assertEqual(
            [(result.token.kind, result.token.value) for result in self.tokenize("")],
            [(TokenKind.EOF, None)],
        )
        self.assertEqual(
            [result.token.kind for result in self.tokenize("name")],
            [TokenKind.IDENTIFIER, TokenKind.EOF],
        )

    def test_tokens_carry_line_and_column(self) -> None:
        results = self.tokenize("let x = 1\nreturn x;")
        by_value = {}
        for r in results:
            if r.token and r.token.value is not None and r.token.value not in by_value:
                by_value[r.token.value] = r.token
        self.assertEqual((by_value["let"].line, by_value["let"].column), (1, 1))
        self.assertEqual((by_value["x"].line, by_value["x"].column), (1, 5))
        self.assertEqual((by_value["return"].line, by_value["return"].column), (2, 1))
        self.assertEqual((by_value[";"].line, by_value[";"].column), (2, 9))

    def test_lexer_error_carries_position(self) -> None:
        results = self.tokenize("let x = `\n")
        error = next(r for r in results if r.error)
        self.assertEqual((error.line, error.column), (1, 9))

    def test_token_repr_escapes_whitespace(self) -> None:
        token = Token(TokenKind.WHITESPACE, "\t\n")

        self.assertEqual(
            repr(token),
            "Token(kind=TokenKind.WHITESPACE, value='\\t\\n')",
        )

    def test_tokenizes_identifiers_and_whitespace(self) -> None:
        results = self.tokenize("alpha _beta9 \t\n")

        self.assertEqual(
            [(result.token.kind, result.token.value) for result in results],
            [
                (TokenKind.IDENTIFIER, "alpha"),
                (TokenKind.WHITESPACE, " "),
                (TokenKind.IDENTIFIER, "_beta9"),
                (TokenKind.WHITESPACE, " \t\n"),
                (TokenKind.EOF, None),
            ],
        )

    def test_tokenizes_windows_whitespace(self) -> None:
        results = self.tokenize("\r\n\t\v\f")

        self.assertEqual(results[0].token.kind, TokenKind.WHITESPACE)
        self.assertEqual(results[0].token.value, "\r\n\t\v\f")

    def test_reports_unexpected_characters_and_continues(self) -> None:
        results = self.tokenize("a`b")

        self.assertEqual(results[0].token.kind, TokenKind.IDENTIFIER)
        self.assertEqual(results[0].token.value, "a")
        self.assertIsNone(results[1].token)
        self.assertEqual(results[1].error, "Unexpected character: `")
        self.assertEqual(results[2].token.kind, TokenKind.IDENTIFIER)
        self.assertEqual(results[2].token.value, "b")

    def test_decodes_string_escapes_and_strips_quotes(self) -> None:
        results = self.tokenize(r'"line\n\t\\\"\x41\u{1F600}"')

        self.assertEqual(results[0].token.kind, TokenKind.STRING)
        self.assertEqual(results[0].token.value, 'line\n\t\\"A😀')
        self.assertEqual(results[1].token.kind, TokenKind.EOF)

    def test_decodes_character_escapes(self) -> None:
        results = self.tokenize(r"'\u{1F600}' '\n' '\x41'")

        self.assertEqual(
            [(result.token.kind, result.token.value) for result in results],
            [
                (TokenKind.CHAR, "😀"),
                (TokenKind.WHITESPACE, " "),
                (TokenKind.CHAR, "\n"),
                (TokenKind.WHITESPACE, " "),
                (TokenKind.CHAR, "A"),
                (TokenKind.EOF, None),
            ],
        )

    def test_decodes_byte_literals(self) -> None:
        results = self.tokenize(r"""b'A' b'\\' b'\'' b'\xFF'""")

        self.assertEqual(
            [(result.token.kind, result.token.value) for result in results],
            [
                (TokenKind.BYTE, "A"),
                (TokenKind.WHITESPACE, " "),
                (TokenKind.BYTE, "\\"),
                (TokenKind.WHITESPACE, " "),
                (TokenKind.BYTE, "'"),
                (TokenKind.WHITESPACE, " "),
                (TokenKind.BYTE, "\xff"),
                (TokenKind.EOF, None),
            ],
        )

    def test_rejects_invalid_string_literals(self) -> None:
        for source in (
            '"unterminated',
            '"one\ntwo"',
            "''",
            r'"\q"',
            r'"\u{110000}"',
        ):
            with self.subTest(source=source):
                self.assertIsNotNone(self.tokenize(source)[0].error)

    def test_rejects_invalid_byte_literals(self) -> None:
        for source in (r"b''", "b'AB'", "b'é'", r"b'\u{100}'"):
            with self.subTest(source=source):
                self.assertIsNotNone(self.tokenize(source)[0].error)

    def test_rejects_multi_character_literal(self) -> None:
        # 'ab is now a label, not a char — but a char literal must still be exactly one char
        self.assertEqual(self.tokenize("'ab")[0].token.kind, TokenKind.LABEL)
        self.assertIsNotNone(self.tokenize("''")[0].error)

    def test_char_vs_label_disambiguation(self) -> None:
        # single-char quoted -> CHAR literal
        results = self.tokenize("'A'")
        self.assertEqual(results[0].token.kind, TokenKind.CHAR)
        self.assertEqual(results[0].token.value, "A")
        # multi-char quoted -> LABEL (loop label syntax)
        results = self.tokenize("'outer")
        self.assertEqual(results[0].token.kind, TokenKind.LABEL)
        self.assertEqual(results[0].token.value, "outer")
        # escape sequences are still CHAR literals
        results = self.tokenize(r"'\n'")
        self.assertEqual(results[0].token.kind, TokenKind.CHAR)
        self.assertEqual(results[0].token.value, "\n")

    def test_line_and_block_comments(self) -> None:
        results = self.tokenize("# comment\r\n#* block *#")

        self.assertEqual(results[0].token.kind, TokenKind.COMMENT)
        self.assertEqual(results[0].token.value, "# comment")
        self.assertEqual(results[1].token.value, "\r\n")
        self.assertEqual(results[2].token.value, "#* block *#")
        self.assertEqual(results[3].token.kind, TokenKind.EOF)
        self.assertEqual(self.tokenize("#")[0].token.value, "#")
        self.assertIn("Unterminated block", self.tokenize("#*")[0].error)

    def test_integer_and_float_formats(self) -> None:
        source = "42 1.25 .5 1. 1e-3 1_000 0x2a 0b101 0o17 42u32 1.0f64"
        results = self.tokenize(source)

        tokens = [
            result.token
            for result in results
            if result.token.kind is not TokenKind.WHITESPACE
        ]
        self.assertEqual(
            [(token.kind, token.value) for token in tokens],
            [
                (TokenKind.INTEGER, "42"),
                (TokenKind.FLOAT, "1.25"),
                (TokenKind.FLOAT, ".5"),
                (TokenKind.FLOAT, "1."),
                (TokenKind.FLOAT, "1e-3"),
                (TokenKind.INTEGER, "1_000"),
                (TokenKind.INTEGER, "0x2a"),
                (TokenKind.INTEGER, "0b101"),
                (TokenKind.INTEGER, "0o17"),
                (TokenKind.INTEGER, "42u32"),
                (TokenKind.FLOAT, "1.0f64"),
                (TokenKind.EOF, None),
            ],
        )

    def test_rejects_malformed_numeric_literals(self) -> None:
        for source in ("0x", "0b102", "1__2", "1e+", "1.0u32", "42u32name"):
            with self.subTest(source=source):
                self.assertIsNotNone(self.tokenize(source)[0].error)

    def test_operators_use_longest_match(self) -> None:
        results = self.tokenize("a::b >>>= c ?")

        self.assertEqual(
            [result.token.value for result in results if result.token.kind is TokenKind.OPERATOR],
            ["::", ">>>=", "?"],
        )

    def test_bitwise_not_operator_is_tokenized(self) -> None:
        results = self.tokenize("a ~ b")

        self.assertEqual(
            [result.token.value for result in results if result.token.kind is TokenKind.OPERATOR],
            ["~"],
        )

    def test_boolean_and_null_literals(self) -> None:
        results = self.tokenize("true false null")

        self.assertEqual(
            [
                (result.token.kind, result.token.value)
                for result in results
                if result.token.kind not in (TokenKind.WHITESPACE, TokenKind.EOF)
            ],
            [
                (TokenKind.BOOLEAN, "true"),
                (TokenKind.BOOLEAN, "false"),
                (TokenKind.NULL, "null"),
            ],
        )

    def test_keyword_prefix_is_identifier(self) -> None:
        results = self.tokenize("if ifx while_loop letx")

        self.assertEqual(
            [
                (result.token.kind, result.token.value)
                for result in results
                if result.token.kind not in (TokenKind.WHITESPACE, TokenKind.EOF)
            ],
            [
                (TokenKind.KEYWORD, "if"),
                (TokenKind.IDENTIFIER, "ifx"),
                (TokenKind.IDENTIFIER, "while_loop"),
                (TokenKind.IDENTIFIER, "letx"),
            ],
        )

    def test_escape_edge_cases_are_errors(self) -> None:
        for source in (r'"\xG0"', r'"\u{}"', r'"\u{D800}"', r'"\u{FFFFFF}"', '"abc\\'):
            with self.subTest(source=source):
                self.assertIsNotNone(self.tokenize(source)[0].error)

    def test_number_variants(self) -> None:
        source = "0xFFu8 0b1_0 0o7_7 .5e2 1_000_000 42isize 7usize"
        results = self.tokenize(source)

        tokens = [
            result.token
            for result in results
            if result.token.kind is not TokenKind.WHITESPACE
        ]
        self.assertEqual(
            [(token.kind, token.value) for token in tokens],
            [
                (TokenKind.INTEGER, "0xFFu8"),
                (TokenKind.INTEGER, "0b1_0"),
                (TokenKind.INTEGER, "0o7_7"),
                (TokenKind.FLOAT, ".5e2"),
                (TokenKind.INTEGER, "1_000_000"),
                (TokenKind.INTEGER, "42isize"),
                (TokenKind.INTEGER, "7usize"),
                (TokenKind.EOF, None),
            ],
        )

    def test_recovers_after_multiple_unexpected_characters(self) -> None:
        results = self.tokenize("a`b`c")

        self.assertEqual(results[0].token.value, "a")
        self.assertEqual(results[1].error, "Unexpected character: `")
        self.assertEqual(results[2].token.value, "b")
        self.assertEqual(results[3].error, "Unexpected character: `")
        self.assertEqual(results[4].token.value, "c")

    def test_block_comment_ends_at_first_closing_marker(self) -> None:
        results = self.tokenize("#* a *# b")

        self.assertEqual(results[0].token.kind, TokenKind.COMMENT)
        self.assertEqual(results[0].token.value, "#* a *#")
        self.assertEqual(results[2].token.value, "b")


if __name__ == "__main__":
    unittest.main()
