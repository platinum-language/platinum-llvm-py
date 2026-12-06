from enum import Enum

class TokenKind(str, Enum):
    IDENTIFIER = "IDENTIFIER"
    KEYWORD = "KEYWORD"
    BOOLEAN = "BOOLEAN"
    NULL = "NULL"
    INTEGER = "INTEGER"
    FLOAT = "FLOAT"
    STRING = "STRING"
    CHAR = "CHAR"
    BYTE = "BYTE"
    OPERATOR = "OPERATOR"
    PUNCTUATION = "PUNCTUATION"
    COMMENT = "COMMENT"
    WHITESPACE = "WHITESPACE"
    LABEL = "LABEL"
    EOF = "EOF"
    
    
OPERATORS = [
    "+", "-", "*", "/", "=", "<", ">", "!", "&", "|", "%", "^", "~", "@", "$",
    "==", "!=", "<=", ">=", "&&", "||",
    "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=",
    ">>", ">>=", "<<", "<<=", ">>>", ">>>=", "->", "?", ":", "::",
]

KEYWORDS = [
    "if", "else",
    "while", "for", "loop", "do",
    "return", "break", "continue",
    "func", "class", "enum", "interface", "struct", "type",
    "let", "const", "mut",
    "macro",
    "import", "from", "as",
    "pub", "priv", "prot", "public", "private", "protected",
]

class Token:
    def __init__(
        self,
        kind: TokenKind,
        value: str | None = None,
        line: int = 0,
        column: int = 0,
    ) -> None:
        self.kind = kind
        self.value = value
        self.line = line
        self.column = column

    def __repr__(self) -> str:
        return f"Token(kind={self.kind}, value={self.value!r})"
    
    def __str__(self) -> str:
        return self.value if self.value is not None else self.kind.value

    def is_kind(self, kind: TokenKind) -> bool:
        return self.kind == kind
