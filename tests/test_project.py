import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from platinum.lexer import Source
from platinum.parser import Parser, ast
from platinum.project import ProjectLoader
from platinum.semantic import SemanticAnalyzer


class SourceSpanTests(unittest.TestCase):
    def test_ast_nodes_have_spans(self):
        parsed = Parser(Source("<span>", "func f() -> i32 {\n  return missing;\n}"), module=True).parse()
        self.assertIsNone(parsed.error)
        func = parsed.node.statements.statements[0]
        self.assertEqual((func.line, func.column), (1, 1))
        ret = func.body.statements[0]
        self.assertEqual((ret.line, ret.column), (2, 3))
        self.assertGreaterEqual(ret.end_line, ret.line)

    def test_semantic_diagnostic_uses_ast_span(self):
        parsed = Parser(Source("<span-diag>", "func f() -> i32 {\n  return missing;\n}"), module=True).parse()
        result = SemanticAnalyzer().analyze(parsed.node)
        self.assertFalse(result.ok)
        diagnostic = next(d for d in result.errors if "unknown name" in d.message)
        self.assertIsNotNone(diagnostic.line)
        self.assertIsNotNone(diagnostic.column)
        self.assertIsNotNone(diagnostic.span)
        self.assertEqual(diagnostic.line, 2)


class ProjectLoaderTests(unittest.TestCase):
    def _write(self, root: Path, name: str, text: str) -> Path:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_load_project_resolves_public_import(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.pl", "pub func helper(x:i32) -> i32 { return x; }")
            self._write(root, "main.pl", "from lib import helper as h;\nfunc main() -> i32 { return h(2); }")
            result = ProjectLoader(root).load("main.pl")
            self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))
            self.assertIn("lib", result.modules)
            self.assertIn("helper", result.modules["lib"].exports)

    def test_nested_module_path_resolution(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "std/io.pl", "pub func read() -> i32 { return 1; }")
            self._write(root, "main.pl", "import std::io as io;\nfunc main() -> i32 { return io::read(); }")
            result = ProjectLoader(root).load("main.pl")
            self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))
            self.assertIn("std::io", result.modules)

    def test_module_alias_uses_exported_generic_function_signature(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "lib/io.pl",
                "pub func format<T>(template: std::string, value: T) -> std::string;",
            )
            self._write(
                root,
                "main.pl",
                "import lib::io as io; "
                "func main -> std::string { return io::format(42, \"wrong\"); }",
            )

            result = ProjectLoader(root).load("main.pl")

            self.assertFalse(result.ok)
            self.assertTrue(
                any("argument 1: expected 'std::string', got 'i32'" in d.message
                    for d in result.errors),
                "\n".join(str(d) for d in result.errors),
            )

    def test_module_alias_rejects_private_exports(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.pl", "priv func hidden() -> i32;")
            self._write(
                root,
                "main.pl",
                "import lib as l; func main -> i32 { return l::hidden(); }",
            )

            result = ProjectLoader(root).load("main.pl")

            self.assertFalse(result.ok)
            self.assertTrue(
                any("no public export 'hidden'" in d.message for d in result.errors),
                "\n".join(str(d) for d in result.errors),
            )

    def test_project_local_std_module_shadows_bundled_module(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "std.pl", "pub func local() -> i32;")
            self._write(
                root,
                "main.pl",
                "import std; func main -> i32 { return std::local(); }",
            )

            result = ProjectLoader(root).load("main.pl")

            self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))
            self.assertEqual(result.modules["std"].path, root / "std.pl")

    def test_bundled_stdlib_resolves_the_full_demo(self):
        repository = Path(__file__).resolve().parent.parent
        result = ProjectLoader(repository / "examples").load("demo.pl")

        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))
        self.assertTrue(
            {"std", "std::io", "std::collections"}.issubset(result.modules)
        )
        collections_exports = result.modules["std::collections"].exports
        self.assertIn("List", collections_exports)
        self.assertIn("Map", collections_exports)
        self.assertNotIn("list_push", collections_exports)
        self.assertNotIn("map_put", collections_exports)
        self.assertIsInstance(
            result.modules["std"].exports["string"].node,
            ast.TypeAliasStatement,
        )
        for module_id in ("std", "std::io"):
            module_node = result.modules[module_id].node
            assert module_node is not None
            for statement in module_node.statements.statements:
                if (
                    isinstance(statement, ast.DeclareFunctionStatement)
                    and getattr(statement, "visibility", "pub") == "pub"
                ):
                    self.assertIsNotNone(statement.body, f"{module_id}::{statement.name}")
        for class_name in ("List", "Map"):
            class_node = collections_exports[class_name].node
            self.assertIsInstance(class_node, ast.ClassStatement)
            assert isinstance(class_node, ast.ClassStatement)
            for member in class_node.body.statements:
                if (
                    isinstance(member, ast.DeclareFunctionStatement)
                    and getattr(member, "visibility", "pub") == "pub"
                ):
                    self.assertIsNotNone(member.body, f"{class_name}::{member.name}")
                    self.assertFalse(
                        member.parameters.positional
                        and member.parameters.positional[0].name == "self",
                        f"{class_name}::{member.name} declares the implicit receiver",
                    )

    def test_unknown_module_is_error(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "main.pl", "import missing::lib;\nfunc main() -> i32 { return 0; }")
            result = ProjectLoader(root).load("main.pl")
            self.assertFalse(result.ok)
            self.assertTrue(any("unknown module 'missing::lib'" in d.message for d in result.errors))

    def test_missing_public_export_is_error(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.pl", "pub func present() -> i32 { return 1; }")
            self._write(root, "main.pl", "from lib import missing;\nfunc main() -> i32 { return 0; }")
            result = ProjectLoader(root).load("main.pl")
            self.assertFalse(result.ok)
            self.assertTrue(any("no public export 'missing'" in d.message for d in result.errors))

    def test_import_user_macro(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.pl", "pub macro log($($v:expr),*) { $print($($v),*); }")
            self._write(root, "main.pl", "from lib import log;\nfunc main() -> i32 { $log(1, \"x\", true); return 0; }")
            result = ProjectLoader(root).load("main.pl")
            self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))
            main = result.modules["main"]
            invocation = main.node.statements.statements[-1].body.statements[0].expression
            self.assertIsNotNone(invocation.expansion)
            self.assertEqual(invocation.expansion.callee.parts, ("debug", "print"))
            self.assertEqual(len(invocation.expansion.arguments), 3)

    def test_import_user_macro_with_alias(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.pl", "pub macro log($($v:expr),*) { $print($($v),*); }")
            self._write(root, "main.pl", "from lib import log as lg;\nfunc main() -> i32 { $lg(1, 2); return 0; }")
            result = ProjectLoader(root).load("main.pl")
            self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))

    def test_private_export_is_not_visible(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.pl", "priv func secret() -> i32 { return 1; }")
            self._write(root, "main.pl", "from lib import secret;\nfunc main() -> i32 { return 0; }")
            result = ProjectLoader(root).load("main.pl")
            self.assertFalse(result.ok)

    def test_std_runtime_primitives_and_old_collection_functions_are_private(self):
        imports = (
            "from std::io import __runtime_print;",
            "from std::collections import __runtime_list_push;",
            "from std::collections import list_push;",
            "from std::collections import map_put;",
        )
        for import_statement in imports:
            with self.subTest(import_statement=import_statement):
                with TemporaryDirectory() as directory:
                    root = Path(directory)
                    self._write(
                        root,
                        "main.pl",
                        import_statement + " func main -> i32 { return 0; }",
                    )

                    result = ProjectLoader(root).load("main.pl")

                    self.assertFalse(result.ok)
                    self.assertTrue(
                        any("no public export" in error.message for error in result.errors)
                    )


if __name__ == "__main__":
    unittest.main()
