from dataclasses import dataclass

from platinum.cfg import CfgError, cfg_enabled, normalize_cfg_options
from platinum.diagnostics import Diagnostic
from platinum.lexer import Token, TokenKind, Lexer, LexerResult, Source
from platinum.macros import MacroRegistry, default_macro_registry
from platinum.parser import ast


@dataclass
class ParserResult:
    node: ast.Node | None = None
    error: str | None = None
    line: int = 0
    column: int = 0
    diagnostic: Diagnostic | None = None


_ASSIGNMENT_OPERATORS = {
    "=": ast.AssignmentOperator.ASSIGN,
    "+=": ast.AssignmentOperator.ADD_ASSIGN,
    "-=": ast.AssignmentOperator.SUBTRACT_ASSIGN,
    "*=": ast.AssignmentOperator.MULTIPLY_ASSIGN,
    "/=": ast.AssignmentOperator.DIVIDE_ASSIGN,
    "%=": ast.AssignmentOperator.REMAINDER_ASSIGN,
    "&=": ast.AssignmentOperator.BITWISE_AND_ASSIGN,
    "|=": ast.AssignmentOperator.BITWISE_OR_ASSIGN,
    "^=": ast.AssignmentOperator.BITWISE_XOR_ASSIGN,
    "<<=": ast.AssignmentOperator.SHIFT_LEFT_ASSIGN,
    ">>=": ast.AssignmentOperator.SHIFT_RIGHT_ASSIGN,
    ">>>=": ast.AssignmentOperator.SHIFT_RIGHT_UNSIGNED_ASSIGN,
}


class Parser:
    current_token: Token
    program: ast.ModuleStatement
    source_path: str

    def __init__(
        self,
        source: Source,
        module: bool,
        macros: MacroRegistry | None = None,
        imported_macros: dict | None = None,
        cfg_options: frozenset[str] | None = None,
    ) -> None:
        self.source_path = source.source_path
        self.lexer = Lexer(source)
        self.module = module
        self.macro_registry = macros if macros is not None else default_macro_registry()
        self.imported_macros = imported_macros or {}
        self.cfg_options = (
            normalize_cfg_options() if cfg_options is None else cfg_options
        )
        self.macro_expansion_depth = 0
        self.lexer_errors: list[LexerResult] = []
        self.current_token: Token = Token(TokenKind.EOF)
        self._advance()

    def _advance(self) -> LexerResult:
        """Advance to the next token. Returns the LexerResult."""
        result = next(self.lexer)
        if result.error is not None:
            self.lexer_errors.append(result)
        if result.token is not None:
            self.current_token = result.token
        return result

    def _failure(
        self,
        message: str,
        line: int | None = None,
        column: int | None = None,
        diagnostic: Diagnostic | None = None,
    ) -> ParserResult:
        line_value = self.current_token.line if line is None else line
        column_value = self.current_token.column if column is None else column
        if diagnostic is None:
            token_value = self.current_token.value
            token_width = (
                len(token_value)
                if isinstance(token_value, str) and token_value
                else 1
            )
            diagnostic = Diagnostic(
                message,
                source_path=self.source_path,
                line=line_value or None,
                column=column_value or None,
                end_line=line_value or None,
                end_column=(column_value + token_width) if column_value else None,
                code="E0002",
            )
        return ParserResult(
            None,
            message,
            line_value,
            column_value,
            diagnostic,
        )

    def _mark_span(self, node: ast.Node | None, start_token: Token) -> ast.Node | None:
        """Attach the current source span to an AST node."""
        if node is None:
            return None
        node.line = start_token.line
        node.column = start_token.column
        node.end_line = self.current_token.line
        node.end_column = self.current_token.column
        return node

    def parse(self) -> ParserResult:
        """Parse the entire source and return a ModuleStatement."""
        imports: list[ast.ImportStatement] = []
        statements: list[ast.Statement] = []

        # Parse the whole module, skipping whitespace/comments between tokens
        while not self.current_token.is_kind(TokenKind.EOF):
            self._skip_trivia()
            if self.current_token.is_kind(TokenKind.EOF):
                break
            if self.lexer_errors:
                first = self.lexer_errors[0]
                return self._failure(
                    f"Lexical error: {first.error}",
                    first.line,
                    first.column,
                    first.diagnostic,
                )

            statement = self.parse_statement()
            if statement is None:
                if self.lexer_errors:
                    first = self.lexer_errors[0]
                    return self._failure(
                        f"Lexical error: {first.error}",
                        first.line,
                        first.column,
                        first.diagnostic,
                    )
                return self._failure(
                    f"Unexpected token: {self.current_token.kind.name} = {self.current_token.value!r}",
                )
            if isinstance(statement, ast.ImportStatement):
                imports.append(statement)
                try:
                    if cfg_enabled(statement.attributes, self.cfg_options):
                        self._register_imported_macros(statement)
                except CfgError:
                    pass
            else:
                statements.append(statement)

        if self.lexer_errors:
            first = self.lexer_errors[0]
            return self._failure(
                f"Lexical error: {first.error}",
                first.line,
                first.column,
                first.diagnostic,
            )

        # Create block statement from all statements
        block = ast.BlockStatement(statements)
        module_stmt = ast.ModuleStatement(self.source_path, block)
        module_stmt.imports = imports
        return ParserResult(module_stmt)

    def _parse_visibility(self) -> str:
        """Consume an optional visibility keyword (pub/priv/prot). Defaults to 'pub'."""
        if (
            self.current_token.is_kind(TokenKind.KEYWORD)
            and self.current_token.value in ("pub", "public", "priv", "private", "prot", "protected")
        ):
            value = self.current_token.value
            self._advance()
            self._skip_trivia()
            return {"public": "pub", "private": "priv", "protected": "prot"}.get(value, value)
        return "pub"

    def _parse_attributes(self) -> list[ast.Attribute]:
        """Parse attributes: @name or @name(args...). Examples: @inline, @tag(name)."""
        attributes: list[ast.Attribute] = []
        while (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "@"
        ):
            attribute_start = self.current_token
            self._advance()  # consume '@'
            self._skip_trivia()
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return attributes
            parts = [self.current_token.value]
            self._advance()
            while (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == "::"
            ):
                self._advance()  # consume '::'
                self._skip_trivia()
                if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                    return attributes
                parts.append(self.current_token.value)
                self._advance()
            self._skip_trivia()
            arguments: list[ast.Expression] = []
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "("
            ):
                self._advance()  # consume '('
                self._skip_trivia()
                if not (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ")"
                ):
                    while True:
                        arg = self.parse_expression()
                        if arg is None:
                            return attributes
                        arguments.append(arg)
                        self._skip_trivia()
                        if (
                            self.current_token.is_kind(TokenKind.PUNCTUATION)
                            and self.current_token.value == ","
                        ):
                            self._advance()
                            self._skip_trivia()
                            continue
                        break
                if not (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ")"
                ):
                    return attributes
                self._advance()  # consume ')'
            attribute = ast.Attribute(ast.NamePath(tuple(parts)), arguments)
            attributes.append(self._mark_span(attribute, attribute_start))
            self._skip_trivia()
        return attributes

    def _parse_label(self) -> str | None:
        """Parse an optional loop label: 'name (LABEL token) before a loop keyword."""
        if self.current_token.is_kind(TokenKind.LABEL):
            label = self.current_token.value
            saved_pos = self.lexer.position
            saved_eof = self.lexer.eof
            saved_token = self.current_token
            self._advance()
            self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.KEYWORD)
                and self.current_token.value in ("while", "for", "loop", "do")
            ):
                return label
            # not a label: rewind
            self.lexer.position = saved_pos
            self.lexer.eof = saved_eof
            self.current_token = saved_token
        return None

    def _apply_modifiers(self, statement: ast.Statement, visibility: str, attributes: list[ast.Attribute]) -> ast.Statement:
        statement.visibility = visibility
        statement.attributes = attributes
        return statement

    def parse_statement(self) -> ast.Statement | None:
        """Parse a statement and attach its source span."""
        start_token = self.current_token
        statement = self._parse_statement_inner()
        return self._mark_span(statement, start_token)

    def _parse_statement_inner(self) -> ast.Statement | None:
        """Parse a single statement, including optional visibility and @attributes."""
        # Skip whitespace and comments
        while (
            self.current_token.is_kind(TokenKind.WHITESPACE)
            or self.current_token.is_kind(TokenKind.COMMENT)
        ):
            self._advance()
            if self.current_token.is_kind(TokenKind.EOF):
                return None

        attributes = self._parse_attributes()
        visibility = self._parse_visibility()

        # A label may prefix a loop: 'outer while ... / 'outer loop ...
        if (
            self.current_token.is_kind(TokenKind.LABEL)
        ):
            saved_pos = self.lexer.position
            saved_eof = self.lexer.eof
            saved_token = self.current_token
            label = self.current_token.value
            self._advance()
            self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.KEYWORD)
                and self.current_token.value in ("while", "for", "loop", "do")
            ):
                loop = self.parse_statement()
                if loop is None:
                    return None
                loop.label = label
                return self._apply_modifiers(loop, visibility, attributes)
            self.lexer.position = saved_pos
            self.lexer.eof = saved_eof
            self.current_token = saved_token

        statement: ast.Statement | None = None
        if self.current_token.is_kind(TokenKind.KEYWORD):
            match self.current_token.value:
                case "func":
                    statement = self.parse_function_statement()
                case "let" | "const" | "mut":
                    statement = self.parse_variable_declaration()
                case "if":
                    statement = self.parse_if_statement()
                case "while":
                    statement = self.parse_while_statement()
                case "for":
                    statement = self.parse_for_statement()
                case "loop":
                    statement = self.parse_loop_statement()
                case "return":
                    statement = self.parse_return_statement()
                case "break":
                    statement = self.parse_break_statement()
                case "continue":
                    statement = self.parse_continue_statement()
                case "import" | "from":
                    statement = self.parse_import_statement()
                case "class":
                    statement = self.parse_class_statement()
                case "struct":
                    statement = self.parse_struct_statement()
                case "enum":
                    statement = self.parse_enum_statement()
                case "interface":
                    statement = self.parse_interface_statement()
                case "type":
                    statement = self.parse_type_alias_statement()
                case "do":
                    statement = self.parse_do_while_statement()
                case "macro":
                    statement = self.parse_macro_declaration()
                case _:
                    statement = None
        elif self.current_token.is_kind(TokenKind.IDENTIFIER):
            # Could be an expression statement or assignment
            statement = self.parse_expression_statement()
        elif (
            self.current_token.is_kind(TokenKind.INTEGER)
            or self.current_token.is_kind(TokenKind.FLOAT)
            or self.current_token.is_kind(TokenKind.STRING)
            or self.current_token.is_kind(TokenKind.CHAR)
            or self.current_token.is_kind(TokenKind.BYTE)
            or self.current_token.is_kind(TokenKind.BOOLEAN)
            or self.current_token.is_kind(TokenKind.NULL)
            or (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "("
            )
            or (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value in ("-", "+", "!", "~", "*", "&", "$")
            )
        ):
            statement = self.parse_expression_statement()
        if statement is not None:
            statement = self._apply_modifiers(statement, visibility, attributes)
            if isinstance(statement, ast.MacroDeclarationStatement):
                try:
                    if cfg_enabled(statement.attributes, self.cfg_options):
                        self.macro_registry.register_user(statement)
                except CfgError:
                    pass
            return statement
        return None

    def _register_imported_macros(self, imp) -> None:
        """Bind imported macro names (and aliases) into the local registry."""
        if not self.imported_macros or not imp.names:
            return
        for imported_name in imp.names:
            declaration = self.imported_macros.get(imported_name)
            if declaration is not None:
                bound = imp.aliases.get(imported_name, imported_name)
                self.macro_registry.register_user_alias(bound, declaration)

    def parse_import_statement(self) -> ast.ImportStatement | None:
        """Parse: import std::io [as io]; or from std::io import print, read;"""
        if self.current_token.value == "from":
            return self.parse_from_import_statement()
        self._advance()  # consume 'import'
        self._skip_trivia()

        # Parse module path (e.g., std::io)
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None

        parts = [self.current_token.value]
        self._advance()
        while (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "::"
        ):
            self._advance()  # consume '::'
            self._skip_trivia()
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return None
            parts.append(self.current_token.value)
            self._advance()
        self._skip_trivia()

        module_path = ast.NamePath(tuple(parts))
        alias: str | None = None

        # Check for 'as' alias
        self._skip_trivia()
        if (
            self.current_token.is_kind(TokenKind.KEYWORD)
            and self.current_token.value == "as"
        ):
            self._advance()
            self._skip_trivia()
            if self.current_token.is_kind(TokenKind.IDENTIFIER):
                alias = self.current_token.value
                self._advance()

        # Expect semicolon
        self._skip_trivia()
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            return None
        self._advance()

        return ast.ImportStatement(module_path, alias)

    def parse_from_import_statement(self) -> ast.ImportStatement | None:
        """Parse: from std::io import print, read;"""
        self._advance()  # consume 'from'
        self._skip_trivia()

        # Parse module path (e.g., std::io)
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None
        parts = [self.current_token.value]
        self._advance()
        while (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "::"
        ):
            self._advance()  # consume '::'
            self._skip_trivia()
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return None
            parts.append(self.current_token.value)
            self._advance()

        self._skip_trivia()
        if not (
            self.current_token.is_kind(TokenKind.KEYWORD)
            and self.current_token.value == "import"
        ):
            return None
        self._advance()  # consume 'import'
        self._skip_trivia()

        names: list[str] = []
        aliases: dict[str, str] = {}
        while True:
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return None
            imported_name = self.current_token.value
            names.append(imported_name)
            self._advance()
            self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.KEYWORD)
                and self.current_token.value == "as"
            ):
                self._advance()
                self._skip_trivia()
                if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                    return None
                alias_name = self.current_token.value
                if alias_name in aliases.values() or alias_name in names[:-1]:
                    return None
                aliases[imported_name] = alias_name
                self._advance()
                self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ","
            ):
                self._advance()
                self._skip_trivia()
                continue
            break

        self._skip_trivia()
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            return None
        self._advance()

        return ast.ImportStatement(
            ast.NamePath(tuple(parts)),
            names=tuple(names),
            aliases=aliases,
        )

    def _parse_function_header(self) -> tuple[str, ast.FuncParams, ast.Type | None, tuple[str, ...]] | None:
        """Parse 'func name<T>? (params) -> type' (current token is 'func')."""
        self._advance()  # consume 'func'
        self._skip_trivia()

        # Function name is optional (lambdas)
        name = ""
        if self.current_token.is_kind(TokenKind.IDENTIFIER):
            name = self.current_token.value
            self._advance()
        self._skip_trivia()

        type_parameters = self._parse_type_parameters()
        if type_parameters is None:
            return None

        # Parse parameters (optional)
        params: ast.FuncParams
        if (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "("
        ):
            params_result = self.parse_function_parameters()
            if params_result is None:
                return None
            params = params_result
        else:
            params = ast.FuncParams([], [])
        self._skip_trivia()

        # Parse return type (optional)
        return_type: ast.Type | None = None
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "->"
        ):
            self._advance()
            self._skip_trivia()
            return_type = self.parse_type()
            if return_type is None:
                return None

        return name, params, return_type, type_parameters

    def parse_function_statement(self) -> ast.DeclareFunctionStatement | None:
        """Parse a function definition or an external declaration ending in ';'."""
        header = self._parse_function_header()
        if header is None:
            return None
        name, params, return_type, type_parameters = header

        self._skip_trivia()

        body = self.parse_block_statement()
        if body is None and (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            self._advance()
            return ast.DeclareFunctionStatement(
                name,
                params,
                return_type,
                body=None,
                type_parameters=type_parameters,
            )
        if body is None:
            return None

        return ast.DeclareFunctionStatement(name, params, return_type, body, type_parameters)

    def parse_function_parameters(self) -> ast.FuncParams | None:
        """Parse function parameters: (param1: type, param2: type = default)"""
        # Skip whitespace/comments
        self._skip_trivia()

        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "("
        ):
            return None

        self._advance()  # consume '('

        positional: list[ast.PositionalArgument] = []
        default: list[ast.DefaultArgument] = []

        # Skip whitespace/comments
        self._skip_trivia()

        while not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ")"
        ):
            # Parse parameter name
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return None
            param_name = self.current_token.value
            self._advance()

            # Skip whitespace/comments
            self._skip_trivia()

            # Parse type annotation
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == ":"
            ):
                return None
            self._advance()  # consume ':'
            self._skip_trivia()

            param_type = self.parse_type()
            if param_type is None:
                return None

            # Skip whitespace/comments
            self._skip_trivia()

            # Check for default value
            if (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == "="
            ):
                self._advance()  # consume '='
                self._skip_trivia()
                default_value = self.parse_expression()
                if default_value is None:
                    return None
                default.append(ast.DefaultArgument(param_name, param_type, default_value))
            else:
                positional.append(ast.PositionalArgument(param_name, param_type))

            # Skip whitespace/comments
            self._skip_trivia()

            # Check for comma or closing paren
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ","
            ):
                self._advance()
                self._skip_trivia()
            elif not (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ")"
            ):
                return None

        self._advance()  # consume ')'
        return ast.FuncParams(positional, default)

    def parse_type(self) -> ast.Type | None:
        """Parse a type and attach its source span."""
        start_token = self.current_token
        result = self._parse_type_inner()
        return self._mark_span(result, start_token)

    def _parse_type_inner(self) -> ast.Type | None:
        """Parse a type, including union types: ``A | B | C``.

        Union binds loosest: ``*A | B`` is ``(*A) | B``, not ``*(A | B)``.
        """
        first = self._parse_type_primary()
        if first is None:
            return None
        self._skip_trivia()
        if not (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "|"
        ):
            return first
        alternatives: list[ast.Type] = [first]
        while (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "|"
        ):
            self._advance()  # consume '|'
            self._skip_trivia()
            alternative = self._parse_type_primary()
            if alternative is None:
                return None
            alternatives.append(alternative)
            self._skip_trivia()
        return ast.UnionType(tuple(alternatives))

    def _parse_type_primary(self) -> ast.Type | None:
        """Parse one non-union type: array, pointer, reference, tuple, func, path, enum subset."""
        self._skip_trivia()
        # Array type: [T] or [T; N]
        if (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "["
        ):
            self._advance()  # consume '['
            self._skip_trivia()
            element = self.parse_type()
            if element is None:
                return None
            size: ast.Expression | None = None
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ";"
            ):
                self._advance()  # consume ';'
                size = self.parse_expression()
                if size is None:
                    return None
                self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "]"
            ):
                return None
            self._advance()  # consume ']'
            return ast.ArrayType(element, size)

        # Pointer type: *T (binds tighter than union)
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "*"
        ):
            self._advance()  # consume '*'
            self._skip_trivia()
            inner = self._parse_type_primary()
            if inner is None:
                return None
            return ast.PointerType(inner)

        # Reference type: &T
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "&"
        ):
            self._advance()  # consume '&'
            self._skip_trivia()
            inner = self._parse_type_primary()
            if inner is None:
                return None
            return ast.ReferenceType(inner)

        # Tuple type: (T, U, ...)
        if (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "("
        ):
            self._advance()  # consume '('
            self._skip_trivia()
            elements: list[ast.Type] = []
            if not (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ")"
            ):
                while True:
                    element = self.parse_type()
                    if element is None:
                        return None
                    elements.append(element)
                    self._skip_trivia()
                    if (
                        self.current_token.is_kind(TokenKind.PUNCTUATION)
                        and self.current_token.value == ","
                    ):
                        self._advance()
                        self._skip_trivia()
                        if (
                            self.current_token.is_kind(TokenKind.PUNCTUATION)
                            and self.current_token.value == ")"
                        ):
                            break
                        continue
                    break
            if not (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ")"
            ):
                return None
            self._advance()  # consume ')'
            return ast.TupleType(tuple(elements))

        # Function type: func(T, U) -> R
        if (
            self.current_token.is_kind(TokenKind.KEYWORD)
            and self.current_token.value == "func"
        ):
            self._advance()  # consume 'func'
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "("
            ):
                return None
            self._advance()  # consume '('
            self._skip_trivia()
            params: list[ast.Type] = []
            if not (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ")"
            ):
                while True:
                    param = self.parse_type()
                    if param is None:
                        return None
                    params.append(param)
                    self._skip_trivia()
                    if (
                        self.current_token.is_kind(TokenKind.PUNCTUATION)
                        and self.current_token.value == ","
                    ):
                        self._advance()
                        self._skip_trivia()
                        continue
                    break
            if not (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ")"
            ):
                return None
            self._advance()  # consume ')'
            self._skip_trivia()
            return_type: ast.Type | None = None
            if (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == "->"
            ):
                self._advance()
                self._skip_trivia()
                return_type = self.parse_type()
                if return_type is None:
                    return None
            return ast.FuncType(tuple(params), return_type)

        # Built-in literal types usable in unions: null, true, false
        if self.current_token.is_kind(TokenKind.NULL):
            token = self.current_token
            self._advance()
            return ast.Type(ast.NamePath(("null",)))
        if self.current_token.is_kind(TokenKind.BOOLEAN):
            token = self.current_token
            self._advance()
            return ast.Type(ast.NamePath((token.value,)))

        # Path with :: segments, optional enum subset ::{A, B}, optional generics <...>
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None

        parts = [self.current_token.value]
        self._advance()

        while (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "::"
        ):
            self._advance()  # consume '::'
            self._skip_trivia()
            # Enum subset: Color::{Red, Green}
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "{"
            ):
                self._advance()  # consume '{'
                variants: list[str] = []
                self._skip_trivia()
                if (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == "}"
                ):
                    return None  # empty subset C::{} is invalid
                while True:
                    self._skip_trivia()
                    if self.current_token.is_kind(TokenKind.EOF):
                        return None
                    if (
                        self.current_token.is_kind(TokenKind.PUNCTUATION)
                        and self.current_token.value == "}"
                    ):
                        self._advance()  # consume '}'
                        break
                    if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                        return None
                    variants.append(self.current_token.value)
                    self._advance()
                    self._skip_trivia()
                    if (
                        self.current_token.is_kind(TokenKind.PUNCTUATION)
                        and self.current_token.value == ","
                    ):
                        self._advance()
                        continue
                    if (
                        self.current_token.is_kind(TokenKind.PUNCTUATION)
                        and self.current_token.value == "}"
                    ):
                        self._advance()  # consume '}'
                        break
                    return None
                return ast.EnumSubsetType(ast.NamePath(tuple(parts)), tuple(variants))
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return None
            parts.append(self.current_token.value)
            self._advance()

        self._skip_trivia()
        arguments: tuple[ast.Type, ...] = ()
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "<"
        ):
            self._advance()  # consume '<'
            self._skip_trivia()
            args: list[ast.Type] = []
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value is not None
                and set(self.current_token.value) == {">"}
            ):
                while True:
                    arg = self.parse_type()
                    if arg is None:
                        return None
                    args.append(arg)
                    self._skip_trivia()
                    if (
                        self.current_token.is_kind(TokenKind.PUNCTUATION)
                        and self.current_token.value == ","
                    ):
                        self._advance()
                        self._skip_trivia()
                        continue
                    break
            # Close one '<'; nested generics leave extra '>' chars, possibly
            # merged by the lexer into '>>' / '>>>' tokens.
            if not self._consume_generic_closers(1):
                return None
            arguments = tuple(args)

        return ast.Type(ast.NamePath(tuple(parts)), arguments)
    def parse_block_statement(self) -> ast.BlockStatement | None:
        """Parse a block statement: { statement; statement; }"""
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "{"
        ):
            return None

        self._advance()  # consume '{'

        statements: list[ast.Statement] = []

        while not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "}"
        ):
            # Skip whitespace and comments
            if (
                self.current_token.is_kind(TokenKind.WHITESPACE)
                or self.current_token.is_kind(TokenKind.COMMENT)
            ):
                self._advance()
                continue

            if self.current_token.is_kind(TokenKind.EOF):
                return None

            statement = self.parse_statement()
            if statement is None:
                return None
            statements.append(statement)

        self._advance()  # consume '}'
        return ast.BlockStatement(statements)

    def parse_variable_declaration(self) -> ast.Statement | None:
        """Parse variable declaration: let/const/mut name: type = value;"""
        keyword = self.current_token.value  # let, const, or mut
        self._advance()  # consume keyword
        self._skip_trivia()

        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None
        name = self.current_token.value
        self._advance()
        self._skip_trivia()

        # Parse type annotation (optional)
        var_type: ast.Type | None = None
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == ":"
        ):
            self._advance()  # consume ':'
            self._skip_trivia()
            var_type = self.parse_type()
            if var_type is None:
                return None
            self._skip_trivia()

        # Parse initializer (optional for const, required for let/mut without type)
        initializer: ast.Expression | None = None
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "="
        ):
            self._advance()  # consume '='
            self._skip_trivia()
            initializer = self.parse_expression()
            if initializer is None:
                return None
            self._skip_trivia()

        # Const declarations always require an initializer.
        # let/mut declarations are allowed to omit an initializer only when
        # an explicit type annotation is present.
        if keyword == "const" and initializer is None:
            return None
        if var_type is None and keyword in ("let", "mut") and initializer is None:
            return None

        # Expect semicolon
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            return None
        self._advance()

        return ast.VariableDeclarationStatement(keyword, name, var_type, initializer)

    def _parse_branch(self) -> ast.Statement | None:
        """Parse a branch that is either a block { ... } or a single statement."""
        if (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "{"
        ):
            return self.parse_block_statement()
        return self.parse_statement()

    def parse_if_statement(self) -> ast.Statement | None:
        """Parse if statement: if cond { .. } / single-statement branches, optional else."""
        self._advance()  # consume 'if'
        self._skip_trivia()

        condition = self.parse_expression()
        if condition is None:
            return None
        self._skip_trivia()

        then_branch = self._parse_branch()
        if then_branch is None:
            return None
        self._skip_trivia()

        else_branch: ast.Statement | None = None
        if (
            self.current_token.is_kind(TokenKind.KEYWORD)
            and self.current_token.value == "else"
        ):
            self._advance()  # consume 'else'
            self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.KEYWORD)
                and self.current_token.value == "if"
            ):
                # else if
                else_branch = self.parse_if_statement()
            else:
                else_branch = self._parse_branch()

        return ast.IfStatement(condition, then_branch, else_branch)

    def parse_while_statement(self) -> ast.Statement | None:
        """Parse while statement: ['label] while condition (block | single statement)"""
        label = self._parse_label()
        self._advance()  # consume 'while'
        self._skip_trivia()

        condition = self.parse_expression()
        if condition is None:
            return None
        self._skip_trivia()

        body = self._parse_branch()
        if body is None:
            return None

        return ast.WhileStatement(condition, body, label)

    def parse_for_statement(self) -> ast.Statement | None:
        """Parse C-style for: ['label] for (init; condition; step) (block | single statement)"""
        label = self._parse_label()
        self._advance()  # consume 'for'
        self._skip_trivia()

        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "("
        ):
            return None
        self._advance()  # consume '('
        self._skip_trivia()

        # Init clause (optional): variable declaration or expression statement
        init: ast.Statement | None = None
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            if self.current_token.is_kind(TokenKind.KEYWORD) and self.current_token.value in (
                "let",
                "const",
                "mut",
            ):
                init = self.parse_variable_declaration()
            else:
                init = self.parse_expression_statement()
            if init is None:
                return None
        else:
            # Empty init clause: consume its separating semicolon here.
            self._advance()
            self._skip_trivia()
        self._skip_trivia()

        # Condition clause (optional)
        condition: ast.Expression | None = None
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            condition = self.parse_expression()
            if condition is None:
                return None
        self._skip_trivia()
        if (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            self._advance()  # consume ';'
        self._skip_trivia()

        # Step clause (optional)
        step: ast.Expression | None = None
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ")"
        ):
            step = self.parse_expression()
            if step is None:
                return None
        self._skip_trivia()
        if (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ")"
        ):
            self._advance()  # consume ')'
        else:
            return None
        self._skip_trivia()

        body = self._parse_branch()
        if body is None:
            return None

        return ast.ForStatement(body, init, condition, step, label)

    def parse_loop_statement(self) -> ast.Statement | None:
        """Parse loop: ['label] loop (block | single statement)"""
        label = self._parse_label()
        self._advance()  # consume 'loop'
        self._skip_trivia()

        body = self._parse_branch()
        if body is None:
            return None

        return ast.LoopStatement(body, label)

    def parse_return_statement(self) -> ast.Statement | None:
        """Parse return statement: return expression;"""
        self._advance()  # consume 'return'
        self._skip_trivia()

        # Return value is optional
        value: ast.Expression | None = None
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            value = self.parse_expression()
            if value is None:
                return None
            self._skip_trivia()

        # Expect semicolon
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            return None
        self._advance()

        return ast.ReturnStatement(value)

    def parse_break_statement(self) -> ast.Statement | None:
        """Parse break: break; or break 'label;"""
        self._advance()  # consume 'break'
        self._skip_trivia()

        label: str | None = None
        if self.current_token.is_kind(TokenKind.LABEL):
            label = self.current_token.value
            self._advance()
            self._skip_trivia()

        # Expect semicolon
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            return None
        self._advance()

        return ast.BreakStatement(label)

    def parse_continue_statement(self) -> ast.Statement | None:
        """Parse continue: continue; or continue 'label;"""
        self._advance()  # consume 'continue'
        self._skip_trivia()

        label: str | None = None
        if self.current_token.is_kind(TokenKind.LABEL):
            label = self.current_token.value
            self._advance()
            self._skip_trivia()

        # Expect semicolon
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            return None
        self._advance()

        return ast.ContinueStatement(label)

    def _push_back_token(self, token: Token, consumed_length: int) -> None:
        """Rewind the lexer so that `token` becomes the current token again."""
        self.lexer.position -= consumed_length
        self.current_token = token

    def _consume_generic_closers(self, count: int) -> bool:
        """Consume `count` '>' characters, splitting merged '>>' / '>>>' tokens.

        The lexer merges runs of '>' into one token (``>>``, ``>>>``), so a
        single logical closer may span several characters of one token. Any
        leftover '>' characters stay as a synthetic current token for the
        enclosing generic level to consume.
        """
        while count > 0:
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value is not None
                and self.current_token.value[0] == ">"
            ):
                return False
            value = self.current_token.value
            rest = value[1:]
            if rest:
                self.current_token = Token(TokenKind.OPERATOR, rest)
            else:
                self._advance()
            count -= 1
        self._skip_trivia()
        return True

    def _parse_type_parameters(self) -> tuple[str, ...] | None:
        """Parse optional generic parameter list: <T, U, ...>"""
        if not (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "<"
        ):
            return ()
        self._advance()  # consume '<'
        self._skip_trivia()
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == ">"
        ):
            return None
        params: list[str] = []
        depth = 1
        while True:
            if self.current_token.is_kind(TokenKind.EOF):
                return ()
            if self.current_token.is_kind(TokenKind.IDENTIFIER):
                params.append(self.current_token.value)
                self._advance()
                self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ","
            ):
                self._advance()
                self._skip_trivia()
                continue
            if (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value is not None
                and set(self.current_token.value) == {">"}
            ):
                if not self._consume_generic_closers(depth):
                    return ()
                return tuple(params)
            return ()

    def parse_class_statement(self) -> ast.ClassStatement | None:
        """Parse: class Name<T> : Base { members with visibility/attributes }"""
        self._advance()  # consume 'class'
        self._skip_trivia()
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None
        name = self.current_token.value
        self._advance()
        self._skip_trivia()

        type_parameters = self._parse_type_parameters()
        if type_parameters is None:
            return None

        bases: list[tuple[ast.NamePath, tuple[ast.Type, ...]]] = []
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == ":"
        ):
            self._advance()  # consume ':'
            self._skip_trivia()
            while True:
                if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                    return None
                base_path = self._parse_name_path()
                if base_path is None:
                    return None
                self._skip_trivia()
                base_arguments: tuple[ast.Type, ...] = ()
                if (
                    self.current_token.is_kind(TokenKind.OPERATOR)
                    and self.current_token.value == "<"
                ):
                    self._advance()
                    self._skip_trivia()
                    args: list[ast.Type] = []
                    while True:
                        arg = self.parse_type()
                        if arg is None:
                            return None
                        args.append(arg)
                        self._skip_trivia()
                        if (
                            self.current_token.is_kind(TokenKind.PUNCTUATION)
                            and self.current_token.value == ","
                        ):
                            self._advance()
                            self._skip_trivia()
                            continue
                        break
                    if not self._consume_generic_closers(1):
                        return None
                    base_arguments = tuple(args)
                bases.append((base_path, base_arguments))
                self._skip_trivia()
                if (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ","
                ):
                    self._advance()
                    self._skip_trivia()
                    continue
                break
            base = bases[0][0] if bases else None
            base_arguments = bases[0][1] if bases else ()
        else:
            base = None
            base_arguments = ()

        body = self.parse_block_statement()
        if body is None:
            return None
        return ast.ClassStatement(
            name,
            body,
            base,
            type_parameters,
            base_arguments,
            bases,
        )

    def parse_struct_statement(self) -> ast.StructStatement | None:
        """Parse: struct Name { field: Type, ... }"""
        self._advance()  # consume 'struct'
        self._skip_trivia()
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None
        name = self.current_token.value
        self._advance()
        self._skip_trivia()

        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "{"
        ):
            return None
        self._advance()  # consume '{'

        fields: list[ast.Field] = []
        while True:
            self._skip_trivia()
            if self.current_token.is_kind(TokenKind.EOF):
                return None
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "}"
            ):
                self._advance()  # consume '}'
                break
            mutable = False
            if (
                self.current_token.is_kind(TokenKind.KEYWORD)
                and self.current_token.value in ("mut", "let", "const")
            ):
                mutable = self.current_token.value in ("mut",)
                self._advance()
                self._skip_trivia()
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return None
            field_name = self.current_token.value
            self._advance()
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == ":"
            ):
                return None
            self._advance()  # consume ':'
            self._skip_trivia()
            field_type = self.parse_type()
            if field_type is None:
                return None
            fields.append(ast.Field(field_name, field_type, mutable))
            self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ","
            ):
                self._advance()
                continue
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "}"
            ):
                self._advance()  # consume '}'
                break
            return None

        return ast.StructStatement(name, fields)

    def _parse_name_path(self) -> ast.NamePath | None:
        """Parse a ::-separated path (e.g. std::io) at the current position."""
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None
        parts = [self.current_token.value]
        self._advance()
        while (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "::"
        ):
            self._advance()  # consume '::'
            self._skip_trivia()
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return None
            parts.append(self.current_token.value)
            self._advance()
        return ast.NamePath(tuple(parts))

    def parse_enum_statement(self) -> ast.EnumStatement | None:
        """Parse enum: enum path::Name<T> { Variant, Variant(T, ...), Variant = expr }"""
        self._advance()  # consume 'enum'
        self._skip_trivia()
        path = self._parse_name_path()
        if path is None:
            return None
        self._skip_trivia()

        type_parameters = self._parse_type_parameters()
        if type_parameters is None:
            return None
        name = str(path)

        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "{"
        ):
            return None
        self._advance()  # consume '{'

        variants: list[ast.EnumVariant] = []
        while True:
            self._skip_trivia()
            if self.current_token.is_kind(TokenKind.EOF):
                return None
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "}"
            ):
                self._advance()  # consume '}'
                break
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return None
            variant_name = self.current_token.value
            self._advance()
            self._skip_trivia()

            # Payload: Variant(T, U, ...)
            fields: list[ast.Type] = []
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "("
            ):
                self._advance()  # consume '('
                self._skip_trivia()
                if not (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ")"
                ):
                    while True:
                        field_type = self.parse_type()
                        if field_type is None:
                            return None
                        fields.append(field_type)
                        self._skip_trivia()
                        if (
                            self.current_token.is_kind(TokenKind.PUNCTUATION)
                            and self.current_token.value == ","
                        ):
                            self._advance()
                            self._skip_trivia()
                            continue
                        break
                if not (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ")"
                ):
                    return None
                self._advance()  # consume ')'
                self._skip_trivia()

            # Discriminant: Variant = expr
            value: ast.Expression | None = None
            if (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == "="
            ):
                self._advance()  # consume '='
                self._skip_trivia()
                value = self.parse_expression()
                if value is None:
                    return None
                self._skip_trivia()

            variants.append(ast.EnumVariant(variant_name, fields, value))

            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ","
            ):
                self._advance()
                continue
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "}"
            ):
                self._advance()  # consume '}'
                break
            return None

        enum_stmt = ast.EnumStatement(name, variants, path)
        enum_stmt.type_parameters = type_parameters
        return enum_stmt

    def parse_interface_statement(self) -> ast.InterfaceStatement | None:
        """Parse: interface Name { func f(...) -> t; ... }"""
        self._advance()  # consume 'interface'
        self._skip_trivia()
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None
        name = self.current_token.value
        self._advance()
        self._skip_trivia()

        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "{"
        ):
            return None
        self._advance()  # consume '{'

        methods: list[ast.DeclareFunctionStatement] = []
        while True:
            self._skip_trivia()
            if self.current_token.is_kind(TokenKind.EOF):
                return None
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "}"
            ):
                self._advance()  # consume '}'
                break
            if not (
                self.current_token.is_kind(TokenKind.KEYWORD)
                and self.current_token.value == "func"
            ):
                return None
            header = self._parse_function_header()
            if header is None:
                return None
            method_name, params, return_type, method_type_params = header
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ";"
            ):
                return None
            self._advance()  # consume ';'
            methods.append(
                ast.DeclareFunctionStatement(method_name, params, return_type, None, method_type_params)
            )

        return ast.InterfaceStatement(name, methods)

    def parse_type_alias_statement(self) -> ast.TypeAliasStatement | None:
        """Parse: type Name = Some::Type;"""
        self._advance()  # consume 'type'
        self._skip_trivia()
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None
        name = self.current_token.value
        self._advance()
        self._skip_trivia()

        if not (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "="
        ):
            return None
        self._advance()  # consume '='
        self._skip_trivia()

        aliased_type = self.parse_type()
        if aliased_type is None:
            return None
        self._skip_trivia()

        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            return None
        self._advance()

        return ast.TypeAliasStatement(name, aliased_type)

    def parse_do_while_statement(self) -> ast.Statement | None:
        """Parse: ['label] do (block | single statement) while condition;"""
        label = self._parse_label()
        self._advance()  # consume 'do'
        self._skip_trivia()

        body = self._parse_branch()
        if body is None:
            return None
        self._skip_trivia()

        if not (
            self.current_token.is_kind(TokenKind.KEYWORD)
            and self.current_token.value == "while"
        ):
            return None
        self._advance()  # consume 'while'
        self._skip_trivia()

        condition = self.parse_expression()
        if condition is None:
            return None
        self._skip_trivia()

        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            return None
        self._advance()

        return ast.DoWhileStatement(body, condition, label)

    def parse_macro_declaration(self) -> ast.Statement | None:
        """Parse: macro name($($x:expr),*) { expansion }"""
        self._advance()  # consume 'macro'
        self._skip_trivia()
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None
        name = self.current_token.value
        self._advance()
        self._skip_trivia()
        if not (self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == "("):
            return None
        self._advance()
        self._skip_trivia()
        pattern: list = []
        while not (self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == ")"):
            if self.current_token.is_kind(TokenKind.OPERATOR) and self.current_token.value == "$":
                self._advance()
                self._skip_trivia()
                if self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == "(":
                    self._advance()
                    self._skip_trivia()
                    inner: list = []
                    while not (self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == ")"):
                        if self.current_token.is_kind(TokenKind.OPERATOR) and self.current_token.value == "$":
                            self._advance()
                            self._skip_trivia()
                            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                                return None
                            capture_name = self.current_token.value
                            self._advance()
                            self._skip_trivia()
                            fragment = "expr"
                            if self.current_token.is_kind(TokenKind.OPERATOR) and self.current_token.value == ":":
                                self._advance()
                                self._skip_trivia()
                                if self.current_token.is_kind(TokenKind.IDENTIFIER):
                                    fragment = self.current_token.value
                                    self._advance()
                                    self._skip_trivia()
                            inner.append(ast.MacroCapture(capture_name, fragment))
                        if self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == ",":
                            self._advance()
                            self._skip_trivia()
                            continue
                        break
                    if not (self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == ")"):
                        return None
                    self._advance()
                    self._skip_trivia()
                    separator = None
                    operator = "*"
                    if self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value in (",", ";"):
                        separator = self.current_token.value
                        self._advance()
                        self._skip_trivia()
                    if self.current_token.is_kind(TokenKind.OPERATOR) and self.current_token.value in ("*", "+", "?"):
                        operator = self.current_token.value
                        self._advance()
                        self._skip_trivia()
                    pattern.append(ast.MacroPatternRepetition(inner, separator, operator))
                else:
                    if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                        return None
                    capture_name = self.current_token.value
                    self._advance()
                    self._skip_trivia()
                    fragment = "expr"
                    if self.current_token.is_kind(TokenKind.OPERATOR) and self.current_token.value == ":":
                        self._advance()
                        self._skip_trivia()
                        if self.current_token.is_kind(TokenKind.IDENTIFIER):
                            fragment = self.current_token.value
                            self._advance()
                            self._skip_trivia()
                    pattern.append(ast.MacroCapture(capture_name, fragment))
            elif self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == ",":
                self._advance()
                self._skip_trivia()
                continue
            else:
                return None
        self._advance()  # consume ')'
        self._skip_trivia()
        if not (self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == "{"):
            return None
        self.macro_expansion_depth += 1
        body = self.parse_block_statement()
        self.macro_expansion_depth -= 1
        if body is None:
            return None
        declaration = ast.MacroDeclarationStatement(name, [ast.MacroRule(pattern, body)])
        return declaration

    def parse_expression_statement(self) -> ast.ExpressionStatement | None:
        """Parse an expression statement: expression;"""
        expr = self.parse_expression()
        if expr is None:
            return None

        # Skip whitespace/comments
        self._skip_trivia()

        # Semicolon is required
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ";"
        ):
            return None
        self._advance()

        return ast.ExpressionStatement(expr)

    def parse_expression(self) -> ast.Expression | None:
        """Parse an expression and attach its source span."""
        start_token = self.current_token
        result = self._parse_expression_inner()
        return self._mark_span(result, start_token)

    def _parse_expression_inner(self) -> ast.Expression | None:
        """Parse an expression (entry point for expression parsing)."""
        return self.parse_assignment()

    def parse_assignment(self) -> ast.Expression | None:
        """Parse assignment: target = value. Right-associative, lowest precedence."""
        left = self.parse_ternary()
        if left is None:
            return None

        self._skip_trivia()
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value in _ASSIGNMENT_OPERATORS
        ):
            if not (
                isinstance(left, ast.NameExpression)
                or isinstance(left, ast.MemberExpression)
                or isinstance(left, ast.IndexExpression)
                or (
                    isinstance(left, ast.UnaryExpression)
                    and left.operator is ast.UnaryOperator.POINTER_DEREFERENCE
                )
            ):
                return None
            operator = _ASSIGNMENT_OPERATORS[self.current_token.value]
            self._advance()  # consume assignment operator
            self._skip_trivia()
            value = self.parse_assignment()
            if value is None:
                return None
            return ast.AssignmentExpression(left, operator, value)

        return left

    def parse_ternary(self) -> ast.Expression | None:
        """Parse ternary expression: condition ? true_expr : false_expr"""
        left = self.parse_logical_or()
        if left is None:
            return None
        self._skip_trivia()
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "?"
        ):
            self._advance()  # consume '?'
            self._skip_trivia()
            true_expr = self.parse_expression()
            if true_expr is None:
                return None

            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == ":"
            ):
                return None
            self._advance()  # consume ':'
            self._skip_trivia()
            false_expr = self.parse_expression()
            if false_expr is None:
                return None
            return ast.TernaryExpression(left, true_expr, false_expr)

        return left

    def parse_logical_or(self) -> ast.Expression | None:
        """Parse logical OR: left || right"""
        left = self.parse_logical_and()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == "||"
            ):
                break
            self._advance()  # consume '||'
            right = self.parse_logical_and()
            if right is None:
                return None
            left = ast.BinaryExpression(left, right, ast.BinaryOperator.LOGIC_OR)

        return left

    def parse_logical_and(self) -> ast.Expression | None:
        """Parse logical AND: left && right"""
        left = self.parse_bitwise_or()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == "&&"
            ):
                break
            self._advance()  # consume '&&'
            right = self.parse_bitwise_or()
            if right is None:
                return None
            left = ast.BinaryExpression(left, right, ast.BinaryOperator.LOGIC_AND)

        return left

    def parse_bitwise_or(self) -> ast.Expression | None:
        """Parse bitwise OR: left | right"""
        left = self.parse_bitwise_xor()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == "|"
            ):
                break
            self._advance()  # consume '|'
            right = self.parse_bitwise_xor()
            if right is None:
                return None
            left = ast.BinaryExpression(left, right, ast.BinaryOperator.BITWISE_OR)

        return left

    def parse_bitwise_xor(self) -> ast.Expression | None:
        """Parse bitwise XOR: left ^ right"""
        left = self.parse_bitwise_and()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == "^"
            ):
                break
            self._advance()  # consume '^'
            right = self.parse_bitwise_and()
            if right is None:
                return None
            left = ast.BinaryExpression(left, right, ast.BinaryOperator.BITWISE_XOR)

        return left

    def parse_bitwise_and(self) -> ast.Expression | None:
        """Parse bitwise AND: left & right"""
        left = self.parse_equality()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value == "&"
            ):
                break
            self._advance()  # consume '&'
            right = self.parse_equality()
            if right is None:
                return None
            left = ast.BinaryExpression(left, right, ast.BinaryOperator.BITWISE_AND)

        return left

    def parse_equality(self) -> ast.Expression | None:
        """Parse equality: left == right, left != right"""
        left = self.parse_comparison()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value in ("==", "!=")
            ):
                break
            op_value = self.current_token.value
            self._advance()
            right = self.parse_comparison()
            if right is None:
                return None
            op_map = {
                "==": ast.BinaryOperator.EQUAL,
                "!=": ast.BinaryOperator.NOT_EQUAL,
            }
            left = ast.BinaryExpression(left, right, op_map[op_value])

        return left

    def parse_comparison(self) -> ast.Expression | None:
        """Parse comparison: left < right, left > right, left <= right, left >= right"""
        left = self.parse_shift()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value in ("<", ">", "<=", ">=")
            ):
                break
            op_value = self.current_token.value
            self._advance()
            right = self.parse_shift()
            if right is None:
                return None
            op_map = {
                "<": ast.BinaryOperator.LESS,
                ">": ast.BinaryOperator.GREATER,
                "<=": ast.BinaryOperator.LESS_EQUAL,
                ">=": ast.BinaryOperator.GREATER_EQUAL,
            }
            left = ast.BinaryExpression(left, right, op_map[op_value])

        return left

    def parse_shift(self) -> ast.Expression | None:
        """Parse shift: left << right, left >> right, left >>> right"""
        left = self.parse_term()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value in ("<<", ">>", ">>>")
            ):
                break
            op_value = self.current_token.value
            self._advance()
            right = self.parse_term()
            if right is None:
                return None
            op_map = {
                "<<": ast.BinaryOperator.SHIFT_LEFT,
                ">>": ast.BinaryOperator.SHIFT_RIGHT,
                ">>>": ast.BinaryOperator.SHIFT_RIGHT_UNSIGNED,
            }
            left = ast.BinaryExpression(left, right, op_map[op_value])

        return left

    def parse_term(self) -> ast.Expression | None:
        """Parse term: left + right, left - right"""
        left = self.parse_factor()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value in ("+", "-")
            ):
                break
            op_value = self.current_token.value
            self._advance()
            right = self.parse_factor()
            if right is None:
                return None
            op_map = {
                "+": ast.BinaryOperator.ADDITION,
                "-": ast.BinaryOperator.SUBTRACTION,
            }
            left = ast.BinaryExpression(left, right, op_map[op_value])

        return left

    def parse_factor(self) -> ast.Expression | None:
        """Parse factor: left * right, left / right, left % right"""
        left = self.parse_unary()
        if left is None:
            return None

        while True:
            self._skip_trivia()
            if not (
                self.current_token.is_kind(TokenKind.OPERATOR)
                and self.current_token.value in ("*", "/", "%")
            ):
                break
            op_value = self.current_token.value
            self._advance()
            right = self.parse_unary()
            if right is None:
                return None
            op_map = {
                "*": ast.BinaryOperator.MULTIPLICATION,
                "/": ast.BinaryOperator.DIVISION,
                "%": ast.BinaryOperator.REMAINDER,
            }
            left = ast.BinaryExpression(left, right, op_map[op_value])

        return left

    def parse_unary(self) -> ast.Expression | None:
        """Parse unary: -expr, !expr, ~expr, *expr, &expr"""
        self._skip_trivia()
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value in ("-", "+", "!", "~", "*", "&")
        ):
            op_value = self.current_token.value
            self._advance()
            operand = self.parse_unary()
            if operand is None:
                return None
            op_map = {
                "-": ast.UnaryOperator.NEGATION,
                "+": ast.UnaryOperator.POSITIVE,
                "!": ast.UnaryOperator.LOGIC_NOT,
                "~": ast.UnaryOperator.BITWISE_NOT,
                "*": ast.UnaryOperator.POINTER_DEREFERENCE,
                "&": ast.UnaryOperator.POINTER_ADDRESS,
            }
            return ast.UnaryExpression(operand, op_map[op_value])

        return self.parse_primary()

    def _parse_macro_invocation(self) -> ast.Expression | None:
        """Parse `$name(args...)`, or `$x` / `$(...),*` inside macro bodies."""
        self._advance()  # consume '$'
        self._skip_trivia()
        if self.macro_expansion_depth > 0:
            if self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == "(":
                self._advance()
                self._skip_trivia()
                elements: list[ast.Expression] = []
                while not (self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == ")"):
                    if self.current_token.is_kind(TokenKind.OPERATOR) and self.current_token.value == "$":
                        self._advance()
                        self._skip_trivia()
                        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                            return None
                        elements.append(ast.MacroVariableExpression(self.current_token.value))
                        self._advance()
                        self._skip_trivia()
                    if self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == ",":
                        self._advance()
                        self._skip_trivia()
                        continue
                    break
                if not (self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == ")"):
                    return None
                self._advance()
                self._skip_trivia()
                separator = None
                operator = "*"
                if self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value in (",", ";"):
                    separator = self.current_token.value
                    self._advance()
                    self._skip_trivia()
                if self.current_token.is_kind(TokenKind.OPERATOR) and self.current_token.value in ("*", "+", "?"):
                    operator = self.current_token.value
                    self._advance()
                    self._skip_trivia()
                return ast.MacroRepetitionExpression(elements, separator, operator)
            if self.current_token.is_kind(TokenKind.IDENTIFIER):
                name = self.current_token.value
                saved_pos = self.lexer.position
                saved_eof = self.lexer.eof
                saved_token = self.current_token
                self._advance()
                self._skip_trivia()
                if not (self.current_token.is_kind(TokenKind.PUNCTUATION) and self.current_token.value == "("):
                    return ast.MacroVariableExpression(name)
                self.lexer.position = saved_pos
                self.lexer.eof = saved_eof
                self.current_token = saved_token
        if not self.current_token.is_kind(TokenKind.IDENTIFIER):
            return None
        parts = [self.current_token.value]
        self._advance()
        while (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "::"
        ):
            self._advance()
            self._skip_trivia()
            if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                return None
            parts.append(self.current_token.value)
            self._advance()
        self._skip_trivia()
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "("
        ):
            return None
        self._advance()  # consume '('
        arguments: list[ast.Expression] = []
        self._skip_trivia()
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ")"
        ):
            while True:
                argument = self.parse_expression()
                if argument is None:
                    return None
                arguments.append(argument)
                self._skip_trivia()
                if (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ","
                ):
                    self._advance()
                    self._skip_trivia()
                    continue
                break
        self._skip_trivia()
        if not (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == ")"
        ):
            return None
        self._advance()  # consume ')'
        invocation = ast.MacroInvocationExpression(ast.NamePath(tuple(parts)), arguments)
        invocation.expansion = self.macro_registry.expand(invocation)
        return self.parse_postfix(invocation)

    def parse_primary(self) -> ast.Expression | None:
        """Parse primary: literals, identifiers, calls, parens, lambdas, macros."""
        # Macro invocation: $name(args...)
        if (
            self.current_token.is_kind(TokenKind.OPERATOR)
            and self.current_token.value == "$"
        ):
            return self._parse_macro_invocation()

        # Lambda (function value): func name?(params) -> type { body }
        if (
            self.current_token.is_kind(TokenKind.KEYWORD)
            and self.current_token.value == "func"
        ):
            header = self._parse_function_header()
            if header is None:
                return None
            name, params, return_type, _type_params = header
            self._skip_trivia()
            body = self.parse_block_statement()
            if body is None:
                return None
            return ast.LambdaExpression(params, return_type, body, name)

        # Literals
        if self.current_token.is_kind(TokenKind.INTEGER):
            token = self.current_token
            self._advance()
            return ast.LiteralExpression(token)

        if self.current_token.is_kind(TokenKind.FLOAT):
            token = self.current_token
            self._advance()
            return ast.LiteralExpression(token)

        if self.current_token.is_kind(TokenKind.STRING):
            token = self.current_token
            self._advance()
            return ast.LiteralExpression(token)

        if self.current_token.is_kind(TokenKind.CHAR):
            token = self.current_token
            self._advance()
            return ast.LiteralExpression(token)

        if self.current_token.is_kind(TokenKind.BYTE):
            token = self.current_token
            self._advance()
            return ast.LiteralExpression(token)

        if self.current_token.is_kind(TokenKind.BOOLEAN):
            token = self.current_token
            self._advance()
            return ast.LiteralExpression(token)

        if self.current_token.is_kind(TokenKind.NULL):
            token = self.current_token
            self._advance()
            return ast.LiteralExpression(token)

        # Identifiers (variables, function calls, paths)
        if self.current_token.is_kind(TokenKind.IDENTIFIER):
            name = self.current_token.value
            self._advance()
            self._skip_trivia()

            # Check for path (::)
            parts = [name]
            while True:
                self._skip_trivia()
                if not (
                    self.current_token.is_kind(TokenKind.OPERATOR)
                    and self.current_token.value == "::"
                ):
                    break
                self._advance()
                self._skip_trivia()
                if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                    return None
                parts.append(self.current_token.value)
                self._advance()
                self._skip_trivia()

            path = ast.NamePath(tuple(parts))

            # Check for function call
            self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "("
            ):
                self._advance()  # consume '('
                self._skip_trivia()

                arguments: list[ast.Expression] = []
                self._skip_trivia()
                if not (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ")"
                ):
                    while True:
                        self._skip_trivia()
                        arg = self.parse_expression()
                        if arg is None:
                            return None
                        arguments.append(arg)
                        self._skip_trivia()
                        if (
                            self.current_token.is_kind(TokenKind.PUNCTUATION)
                            and self.current_token.value == ","
                        ):
                            self._advance()
                            continue
                        break
                self._skip_trivia()
                if not (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ")"
                ):
                    return None
                self._advance()  # consume ')'

                expr = ast.CallExpression(path, arguments)
                return self.parse_postfix(expr)

            expr = ast.NameExpression(path)
            return self.parse_postfix(expr)

        # Parenthesized expression
        if (
            self.current_token.is_kind(TokenKind.PUNCTUATION)
            and self.current_token.value == "("
        ):
            self._advance()  # consume '('
            self._skip_trivia()
            expr = self.parse_expression()
            if expr is None:
                return None
            self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == ")"
            ):
                self._advance()  # consume ')'
                return self.parse_postfix(expr)
            return None

        return None

    def parse_postfix(self, expr: ast.Expression) -> ast.Expression | None:
        """Parse postfix call/member/index: f(), object.member, array[index]."""
        while True:
            self._skip_trivia()
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "("
            ):
                self._advance()
                self._skip_trivia()
                arguments: list[ast.Expression] = []
                if not (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ")"
                ):
                    while True:
                        argument = self.parse_expression()
                        if argument is None:
                            return None
                        arguments.append(argument)
                        self._skip_trivia()
                        if (
                            self.current_token.is_kind(TokenKind.PUNCTUATION)
                            and self.current_token.value == ","
                        ):
                            self._advance()
                            self._skip_trivia()
                            continue
                        break
                if not (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == ")"
                ):
                    return None
                self._advance()
                expr = ast.CallExpression(expr, arguments)
                continue
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "."
            ):
                self._advance()
                self._skip_trivia()
                if not self.current_token.is_kind(TokenKind.IDENTIFIER):
                    return None
                member = self.current_token.value
                self._advance()
                expr = ast.MemberExpression(expr, member)
                continue
            if (
                self.current_token.is_kind(TokenKind.PUNCTUATION)
                and self.current_token.value == "["
            ):
                self._advance()
                self._skip_trivia()
                index = self.parse_expression()
                if index is None:
                    return None
                self._skip_trivia()
                if not (
                    self.current_token.is_kind(TokenKind.PUNCTUATION)
                    and self.current_token.value == "]"
                ):
                    return None
                self._advance()
                expr = ast.IndexExpression(expr, index)
                continue
            return expr

    def _skip_trivia(self) -> None:
        """Skip whitespace and comment tokens."""
        while (
            self.current_token.is_kind(TokenKind.WHITESPACE)
            or self.current_token.is_kind(TokenKind.COMMENT)
        ):
            self._advance()
