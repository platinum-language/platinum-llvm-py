import unittest

from platinum.lexer import Lexer, Source, TokenKind
from platinum.macros import BUILTIN_MACROS, DEBUG_PRINTER
from platinum.parser import Parser
from platinum.parser import ast
from platinum.semantic import SemanticAnalyzer


def parse(source: str):
    return Parser(Source(source_path="<macros>", source_code=source), module=True).parse()


def analyze(source: str):
    parsed = parse(source)
    if parsed.error:
        return None, parsed.error
    return SemanticAnalyzer().analyze(parsed.node), None


class MacroLexerTests(unittest.TestCase):
    def test_dollar_is_operator(self):
        results = list(Lexer(Source("<test>", "$print")))
        self.assertEqual(results[0].token.kind, TokenKind.OPERATOR)
        self.assertEqual(results[0].token.value, "$")


class MacroParserTests(unittest.TestCase):
    def test_print_macro_wrapper_and_expansion(self):
        result = parse('func f { $print("hi", 1); }')
        self.assertIsNone(result.error)
        stmt = result.node.statements.statements[0].body.statements[0]
        invocation = stmt.expression
        self.assertIsInstance(invocation, ast.MacroInvocationExpression)
        self.assertEqual(invocation.name.parts, ("print",))
        self.assertIsNotNone(invocation.expansion)
        self.assertIsInstance(invocation.expansion, ast.CallExpression)
        self.assertEqual(invocation.expansion.callee.parts, ("debug", "print"))
        self.assertEqual(len(invocation.expansion.arguments), 2)

    def test_unknown_macro_stays_unexpanded_wrapper(self):
        result = parse("func f { $unknown(1); }")
        self.assertIsNone(result.error)
        invocation = result.node.statements.statements[0].body.statements[0].expression
        self.assertIsInstance(invocation, ast.MacroInvocationExpression)
        self.assertIsNone(invocation.expansion)

    def test_macro_path(self):
        result = parse("func f { $std::dbg(1); }")
        self.assertIsNone(result.error)
        invocation = result.node.statements.statements[0].body.statements[0].expression
        self.assertEqual(invocation.name.parts, ("std", "dbg"))

    def test_macro_requires_arguments(self):
        result = parse("func f { $print; }")
        self.assertIsNotNone(result.error)


class MacroSemanticTests(unittest.TestCase):
    def test_builtin_print_is_void(self):
        result, _ = analyze('func f { $print("hi", 1); }')
        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))

    def test_unknown_macro_is_error(self):
        result, _ = analyze("func f { $unknown(1); }")
        self.assertFalse(result.ok)
        self.assertTrue(any("unknown macro '$unknown'" in d.message for d in result.errors))

    def test_direct_debug_print_call(self):
        result, _ = analyze('func f { debug::print("x"); }')
        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))


class DebugPrinterTests(unittest.TestCase):
    def test_render(self):
        self.assertEqual(DEBUG_PRINTER.render(("hi", 1, True)), "hi 1 True")

    def test_builtin_registry_has_print(self):
        self.assertIn("print", BUILTIN_MACROS.names())


class SmallFloatTypeTests(unittest.TestCase):
    def test_f8_and_f16_literals_parse_as_float(self):
        for literal in ("1.0f8", "1.0f16"):
            with self.subTest(literal=literal):
                results = list(Lexer(Source("<test>", literal)))
                self.assertEqual(results[0].token.kind, TokenKind.FLOAT)

    def test_f8_and_f16_types_resolve(self):
        for type_name in ("f8", "f16"):
            with self.subTest(type_name=type_name):
                result, _ = analyze(f"func f {{ let x:{type_name}=1.0{type_name}; }}")
                self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))

    def test_float_mismatch_rejected(self):
        result, _ = analyze("func f { let x:f16=1.0f8; }")
        self.assertFalse(result.ok)


class UserMacroDeclarationTests(unittest.TestCase):
    def test_variadic_user_macro_expands_unlimited_args(self):
        source = (
            "macro log($($v:expr),*) { $print($($v),*); }\n"
            "func f { $log(1, \"x\", true); }"
        )
        result = parse(source)
        self.assertIsNone(result.error)
        decl = result.node.statements.statements[0]
        self.assertIsInstance(decl, ast.MacroDeclarationStatement)
        invocation = result.node.statements.statements[1].body.statements[0].expression
        self.assertIsInstance(invocation, ast.MacroInvocationExpression)
        self.assertIsNotNone(invocation.expansion)
        self.assertEqual(invocation.expansion.callee.parts, ("debug", "print"))
        self.assertEqual(len(invocation.expansion.arguments), 3)

    def test_fixed_user_macro(self):
        source = "macro pair($a:expr, $b:expr) { $print($a, $b); } func f { $pair(1, 2); }"
        result = parse(source)
        self.assertIsNone(result.error)
        invocation = result.node.statements.statements[1].body.statements[0].expression
        self.assertIsNotNone(invocation.expansion)
        self.assertEqual(len(invocation.expansion.arguments), 2)

    def test_variadic_macro_semantic_ok(self):
        source = "macro log($($v:expr),*) { $print($($v),*); } func f { $log(1, 2, 3); }"
        result, _ = analyze(source)
        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))


if __name__ == "__main__":
    unittest.main()
