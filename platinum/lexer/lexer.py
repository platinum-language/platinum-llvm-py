"""Tokenize Platinum source text while preserving whitespace and comments.

The lexer emits one ``EOF`` token at the end of each input. String and
character token values contain decoded contents without their quotes.
"""

from dataclasses import dataclass
import re

from platinum.diagnostics import Diagnostic
from platinum.lexer.tokens import KEYWORDS, Token, TokenKind, OPERATORS
from platinum.lexer.source import Source


WHITESPACE_CHARS = " \t\r\n\v\f"
OPERATOR_CHARS = "+-*/=<>!&|%^:?~@$"
PUNCTUATION_CHARS = ".,;(){}[]"

_DIGITS = r"[0-9](?:_?[0-9])*"
# Numeric patterns allow underscores only between digits.
_DECIMAL_NUMBER = re.compile(
    rf"(?:{_DIGITS}(?:\.{_DIGITS}|\.?)?|\.{_DIGITS})(?:[eE][+-]?{_DIGITS})?"
)
_INTEGER_SUFFIX = re.compile(r"[iu](?:[0-9]+|size)", re.IGNORECASE)
_FLOAT_SUFFIX = re.compile(r"[fF][0-9]+")
_HEX_DIGITS = re.compile(r"[0-9a-fA-F](?:_?[0-9a-fA-F])*")
_BINARY_DIGITS = re.compile(r"[01](?:_?[01])*")
_OCTAL_DIGITS = re.compile(r"[0-7](?:_?[0-7])*")


def _is_identifier_start(character: str) -> bool:
    """Check whether a character may start an identifier.

    Args:
        character: One character to check.

    Returns:
        ``True`` for a Unicode alphabetic character or underscore.

    Example:
        >>> _is_identifier_start("_")
        True
        >>> _is_identifier_start("7")
        False
    """
    return character.isalpha() or character == "_"


def _is_identifier_part(character: str) -> bool:
    """Check whether a character may continue an identifier.

    Args:
        character: One character to check.

    Returns:
        ``True`` for a Unicode alphanumeric character or underscore.

    Example:
        >>> _is_identifier_part("7")
        True
        >>> _is_identifier_part("-")
        False
    """
    return character.isalnum() or character == "_"


@dataclass
class LexerResult:
    """Represent a token or a recoverable lexical error.

    Attributes:
        token: The recognized token, or ``None`` when scanning failed.
        error: An error message, or ``None`` when a token was produced.

    Example:
        >>> result = LexerResult(Token(TokenKind.IDENTIFIER, "name"))
        >>> result.token.value
        'name'
    """

    token: Token | None = None
    error: str | None = None
    line: int = 0
    column: int = 0
    diagnostic: Diagnostic | None = None


class Lexer:
    """Iterate over tokens and lexical errors found in a source string.

    Whitespace and comments are emitted as tokens. After the source is
    consumed, iteration yields one EOF token and then stops.

    Args:
        source: Source code to tokenize.

    Example:
        >>> results = list(Lexer("let x = 1"))
        >>> [result.token.kind.value for result in results]
        ['KEYWORD', 'WHITESPACE', 'IDENTIFIER', 'WHITESPACE', 'OPERATOR', 'WHITESPACE', 'INTEGER', 'EOF']
    """

    def __init__(self, source: Source) -> None:
        """Create a lexer positioned at the start of ``source``.

        Args:
            source: Source code to tokenize.

        Returns:
            ``None``. The lexer is initialized in place.

        Example:
            >>> lexer = Lexer("name")
            >>> lexer.position
            0
        """
        self.source = source
        self.position = 0
        self.eof = False

    def __iter__(self) -> "Lexer":
        """Return this lexer as its stateful iterator.

        Returns:
            This same ``Lexer`` instance.

        Example:
            >>> lexer = Lexer("")
            >>> iter(lexer) is lexer
            True
        """
        return self

    def _location_at(self, position: int) -> tuple[int, int]:
        """Return 1-based (line, column) for a source offset."""
        text = self.source.source_code
        line = text.count("\n", 0, position) + 1
        last_newline = text.rfind("\n", 0, position)
        column = position - last_newline
        return line, column

    def __next__(self) -> LexerResult:
        """Scan, return, and annotate the next token/error with source position."""
        start = self.position
        result = self._scan_next()
        line, column = self._location_at(start)
        result.line = line
        result.column = column
        if result.token is not None:
            result.token.line = line
            result.token.column = column
        if result.error is not None:
            end_line, end_column = self._location_at(self.position)
            result.diagnostic = Diagnostic(
                result.error,
                source_path=self.source.source_path,
                line=line,
                column=column,
                end_line=end_line,
                end_column=end_column,
                code="E0001",
            )
        return result

    def _scan_next(self) -> LexerResult:
        """Scan and return the next token or lexical error.

        Returns:
            The next ``LexerResult``. An EOF token is returned once after the
            source is consumed.

        Raises:
            StopIteration: After the EOF result has already been returned.

        Example:
            >>> next(Lexer("name")).token.value
            'name'
        """
        if self.position >= len(self.source.source_code):
            if self.eof:
                raise StopIteration
            self.eof = True
            return LexerResult(Token(TokenKind.EOF), None)

        character = self.source.source_code[self.position]
        if character in WHITESPACE_CHARS:
            return self.__parse_whitespace()
        if (
            character == "b"
            and self.position + 1 < len(self.source.source_code)
            and self.source.source_code[self.position + 1] == "'"
        ):
            self.position += 1
            return self.__parse_quoted("'", TokenKind.BYTE)
        if _is_identifier_start(character):
            return self.__parse_identifier()
        if character.isdigit() or (
            character == "."
            and self.position + 1 < len(self.source.source_code)
            and self.source.source_code[self.position + 1].isdigit()
        ):
            return self.__parse_number()
        if character in OPERATOR_CHARS:
            return self.__parse_operator()
        if character in PUNCTUATION_CHARS:
            self.position += 1
            return LexerResult(Token(TokenKind.PUNCTUATION, character))
        if character == "#":
            return self.__parse_comment()
        if character == '"':
            return self.__parse_quoted('"', TokenKind.STRING)
        if character == "'":
            # A closing apostrophe makes this a char literal and is parsed as
            # exactly one character.  Without a closing apostrophe, the
            # identifier after it is a loop label ('name).
            if (
                self.position + 1 < len(self.source.source_code)
                and _is_identifier_start(self.source.source_code[self.position + 1])
            ):
                end = self.position + 1
                while (
                    end < len(self.source.source_code)
                    and _is_identifier_part(self.source.source_code[end])
                ):
                    end += 1
                if end < len(self.source.source_code) and self.source.source_code[end] == "'":
                    return self.__parse_quoted("'", TokenKind.CHAR)
                start = self.position
                self.position = end
                return LexerResult(Token(TokenKind.LABEL, self.source.source_code[start + 1:self.position]))
            return self.__parse_quoted("'", TokenKind.CHAR)

        self.position += 1
        return LexerResult(error=f"Unexpected character: {character}")

    def __parse_whitespace(self) -> LexerResult:
        """Consume a contiguous run of recognized whitespace characters.

        Returns:
            A result containing one ``WHITESPACE`` token.

        Example:
            At the start of ``" \\tname"``, returns a token whose value is
            ``" \\t"`` and leaves the lexer positioned at ``"name"``.
        """
        start = self.position
        while (
            self.position < len(self.source.source_code)
            and self.source.source_code[self.position] in WHITESPACE_CHARS
        ):
            self.position += 1
        return LexerResult(Token(TokenKind.WHITESPACE, self.source.source_code[start:self.position]))

    def __parse_identifier(self) -> LexerResult:
        """Consume an identifier and classify reserved words as keywords.

        Returns:
            An ``IDENTIFIER`` or ``KEYWORD`` token with the source spelling.

        Example:
            ``"while"`` produces ``KEYWORD``; ``"while_loop"`` produces
            ``IDENTIFIER``.
        """
        start = self.position
        self.position += 1
        while (
            self.position < len(self.source.source_code)
            and _is_identifier_part(self.source.source_code[self.position])
        ):
            self.position += 1
        value = self.source.source_code[start:self.position]
        if value in ("true", "false"):
            return LexerResult(Token(TokenKind.BOOLEAN, value))
        elif value == "null":
            return LexerResult(Token(TokenKind.NULL, value))
        kind = TokenKind.KEYWORD if value in KEYWORDS else TokenKind.IDENTIFIER
        return LexerResult(Token(kind, value))

    def __consume_malformed_number(self) -> str:
        """Consume the identifier-like tail of a malformed numeric literal.

        Returns:
            The consumed source text, which is useful when forming an error.

        Example:
            In ``"12cats"``, when positioned at ``"cats"``, returns ``"cats"``.
        """
        start = self.position
        while (
            self.position < len(self.source.source_code)
            and _is_identifier_part(self.source.source_code[self.position])
        ):
            self.position += 1
        return self.source.source_code[start:self.position]

    def __parse_number(self) -> LexerResult:
        """Parse a decimal or prefixed integer, including supported suffixes.

        Returns:
            An ``INTEGER`` or ``FLOAT`` token with its original spelling, or
            an error result for malformed digits, separators, exponents, or
            suffix combinations.

        Examples:
            ``"0xffu32"`` produces an ``INTEGER`` token.
            ``"1.5e-2f64"`` produces a ``FLOAT`` token.
            ``"0b102"`` produces an error result instead of separate tokens.
        """
        start = self.position
        base_match = re.match(r"0([xXbBoO])", self.source.source_code[start:])
        if base_match:
            prefix = base_match.group(1).lower()
            self.position += 2
            base = {"x": 16, "b": 2, "o": 8}[prefix]
            digit_pattern = {
                "x": _HEX_DIGITS,
                "b": _BINARY_DIGITS,
                "o": _OCTAL_DIGITS,
            }[prefix]
            digits_match = digit_pattern.match(self.source.source_code, self.position)
            if digits_match is None:
                self.__consume_malformed_number()
                return LexerResult(
                    error=f"Invalid base-{base} integer literal: "
                    f"{self.source.source_code[start:self.position]}"
                )
            self.position = digits_match.end()
            suffix_match = _INTEGER_SUFFIX.match(self.source.source_code, self.position)
            if suffix_match:
                self.position = suffix_match.end()
            if self.position < len(self.source.source_code) and _is_identifier_part(
                self.source.source_code[self.position]
            ):
                self.__consume_malformed_number()
                return LexerResult(
                    error=f"Invalid integer literal: {self.source.source_code[start:self.position]}"
                )
            return LexerResult(Token(TokenKind.INTEGER, self.source.source_code[start:self.position]))

        number_match = _DECIMAL_NUMBER.match(self.source.source_code, start)
        if number_match is None:
            self.position += 1
            return LexerResult(error=f"Invalid number: {self.source.source_code[start:self.position]}")

        self.position = number_match.end()
        if (
            self.position < len(self.source.source_code)
            and self.source.source_code[self.position] == "."
        ):
            malformed = self.source.source_code[start:]
            while (
                self.position < len(self.source.source_code)
                and (_is_identifier_part(self.source.source_code[self.position]) or self.source.source_code[self.position] == ".")
            ):
                self.position += 1
            return LexerResult(error=f"Invalid number: {self.source.source_code[start:self.position]}")
        if (
            self.position < len(self.source.source_code)
            and self.source.source_code[self.position] == "."
        ):
            malformed = self.source.source_code[start:]
            self.position = len(self.source.source_code)
            return LexerResult(error=f"Invalid number: {malformed}")
        is_float = "." in number_match.group() or "e" in number_match.group().lower()

        suffix_match = _FLOAT_SUFFIX.match(self.source.source_code, self.position)
        if suffix_match:
            self.position = suffix_match.end()
            is_float = True
        else:
            suffix_match = _INTEGER_SUFFIX.match(self.source.source_code, self.position)
            if suffix_match:
                if is_float:
                    self.position = suffix_match.end()
                    return LexerResult(
                        error=f"Integer suffix on floating-point literal: "
                        f"{self.source.source_code[start:self.position]}"
                    )
                self.position = suffix_match.end()
        if self.position < len(self.source.source_code) and _is_identifier_part(
            self.source.source_code[self.position]
        ):
            self.__consume_malformed_number()
            return LexerResult(
                error=f"Invalid numeric literal: {self.source.source_code[start:self.position]}"
            )

        kind = TokenKind.FLOAT if is_float else TokenKind.INTEGER
        return LexerResult(Token(kind, self.source.source_code[start:self.position]))

    def __parse_operator(self) -> LexerResult:
        """Consume the longest valid operator beginning at the current offset.

        Returns:
            An ``OPERATOR`` token, or an error result for an unsupported
            operator character.

        Example:
            At ``">>>=value"``, produces one ``">>>="`` operator token.
        """
        operator = next(
            (
                candidate
                for candidate in sorted(OPERATORS, key=len, reverse=True)
                if self.source.source_code.startswith(candidate, self.position)
            ),
            None,
        )
        if operator is None:
            character = self.source.source_code[self.position]
            self.position += 1
            return LexerResult(error=f"Invalid operator: {character}")
        self.position += len(operator)
        return LexerResult(Token(TokenKind.OPERATOR, operator))

    def __parse_quoted(self, quote: str, kind: TokenKind) -> LexerResult:
        """Parse a quoted literal and return its decoded, unquoted contents.

        Character literals must decode to one Unicode code point. Byte
        literals must decode to one value in the range 0..255; raw non-ASCII
        characters must use an escape such as ``\\xFF``.

        Args:
            quote: Delimiter that opened the literal (single or double quote).
            kind: Token kind to produce: ``CHAR``, ``BYTE``, or ``STRING``.

        Returns:
            A token with decoded contents, or an error result if the literal
            is malformed.

        Example:
            A source literal ``"line\\n"`` produces a ``STRING`` whose value
            contains a line-feed character, without its quote characters.
        """
        self.position += 1
        value: list[str] = []
        while self.position < len(self.source.source_code):
            character = self.source.source_code[self.position]
            if character == quote:
                self.position += 1
                if kind is TokenKind.CHAR and len(value) != 1:
                    return LexerResult(error="Character literal must contain one character")
                if kind is TokenKind.BYTE:
                    if len(value) != 1 or ord(value[0]) > 0xFF:
                        return LexerResult(error="Byte literal must contain exactly one byte")
                return LexerResult(Token(kind, "".join(value)))
            if character in "\r\n":
                return LexerResult(error="Unterminated string or character literal")
            if character != "\\":
                if kind is TokenKind.BYTE and ord(character) > 0x7F:
                    self.__recover_quoted(quote)
                    return LexerResult(
                        error="Byte literals require ASCII characters or byte escapes"
                    )
                value.append(character)
                self.position += 1
                continue

            decoded, error = self.__parse_escape()
            if error:
                self.__recover_quoted(quote)
                return LexerResult(error=error)
            if kind is TokenKind.BYTE and ord(decoded) > 0xFF:
                self.__recover_quoted(quote)
                return LexerResult(error="Byte literal escape must fit in one byte")
            value.append(decoded)

        return LexerResult(error="Unterminated string or character literal")

    def __parse_escape(self) -> tuple[str, str | None]:
        """Decode one supported escape at the current backslash.

        Supports simple escapes, two-digit hexadecimal escapes, and braced
        Unicode code points. On success, advances past the full escape.

        Returns:
            A pair ``(decoded_character, error)``. On success, ``error`` is
            ``None``; on failure, the first item is empty and the second is
            an explanatory message.

        Examples:
            ``\\n`` returns a line-feed character and no error.
            ``\\u{41}`` returns ``"A"`` and no error.
            ``\\xG0`` returns an error message.
        """
        self.position += 1
        if self.position >= len(self.source.source_code):
            return "", "Incomplete escape sequence"

        escape = self.source.source_code[self.position]
        simple_escapes = {
            "\\": "\\",
            "'": "'",
            '"': '"',
            "n": "\n",
            "r": "\r",
            "t": "\t",
            "0": "\0",
        }
        if escape in simple_escapes:
            self.position += 1
            return simple_escapes[escape], None

        if escape == "x":
            digits = self.source.source_code[self.position + 1:self.position + 3]
            is_hex = all(character in "0123456789abcdefABCDEF" for character in digits)
            if len(digits) == 2 and is_hex:
                self.position += 3
                return chr(int(digits, 16)), None
            self.position += 1
            return "", "Invalid hexadecimal escape; expected \\xNN"

        is_unicode_escape = (
            escape == "u"
            and self.position + 1 < len(self.source.source_code)
            and self.source.source_code[self.position + 1] == "{"
        )
        if is_unicode_escape:
            end = self.source.source_code.find("}", self.position + 2)
            digits = self.source.source_code[self.position + 2:end] if end != -1 else ""
            if (
                end != -1
                and digits
                and len(digits) <= 6
                and all(character in "0123456789abcdefABCDEF" for character in digits)
            ):
                codepoint = int(digits, 16)
                if codepoint <= 0x10FFFF and not 0xD800 <= codepoint <= 0xDFFF:
                    self.position = end + 1
                    return chr(codepoint), None
            self.position += 1
            return (
                "",
                "Invalid Unicode escape; expected \\u{...} with a valid code point",
            )

        if escape not in "\r\n":
            self.position += 1
        return "", f"Invalid escape sequence: \\{escape}"

    def __recover_quoted(self, quote: str) -> None:
        """Skip a malformed literal through its closing quote or line end.

        Args:
            quote: The delimiter used by the malformed literal.

        Returns:
            ``None``. Advances ``position`` to the closing delimiter, line
            ending, or end of source.

        Example:
            For ``'"bad\\\\q" next'``, recovery stops just after the closing
            double quote, leaving ``" next"`` for subsequent scanning.
        """
        while self.position < len(self.source.source_code):
            character = self.source.source_code[self.position]
            if character in "\r\n":
                return
            self.position += 1
            if character == quote:
                return
            if character == "\\" and self.position < len(self.source.source_code):
                self.position += 1

    def __parse_comment(self) -> LexerResult:
        """Consume a line comment or a ``#* ... *#`` block comment.

        Returns:
            A ``COMMENT`` token preserving its source text, or an error result
            if a block comment has no closing ``*#``.

        Examples:
            ``"# note"`` produces a line-comment token.
            ``"#* note *#"`` produces a block-comment token.
            ``"#*"`` produces an unterminated-block-comment error.
        """
        start = self.position
        if self.source.source_code.startswith("#*", start):
            end = self.source.source_code.find("*#", start + 2)
            if end == -1:
                self.position = len(self.source.source_code)
                return LexerResult(error="Unterminated block comment")
            self.position = end + 2
            return LexerResult(Token(TokenKind.COMMENT, self.source.source_code[start:self.position]))

        end = self.position
        while end < len(self.source.source_code) and self.source.source_code[end] not in "\r\n":
            end += 1
        self.position = end
        return LexerResult(Token(TokenKind.COMMENT, self.source.source_code[start:end]))

