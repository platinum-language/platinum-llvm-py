import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from platinum.lexer import Source
from platinum.parser import Parser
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
            self._write(root, "lib.platinum", "pub func helper(x:i32) -> i32 { return x; }")
            self._write(root, "main.platinum", "from lib import helper as h;\nfunc main() -> i32 { return h(2); }")
            result = ProjectLoader(root).load("main.platinum")
            self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))
            self.assertIn("lib", result.modules)
            self.assertIn("helper", result.modules["lib"].exports)

    def test_nested_module_path_resolution(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "std/io.platinum", "pub func read() -> i32 { return 1; }")
            self._write(root, "main.platinum", "import std::io as io;\nfunc main() -> i32 { return io::read(); }")
            result = ProjectLoader(root).load("main.platinum")
            self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))
            self.assertIn("std::io", result.modules)

    def test_unknown_module_is_error(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "main.platinum", "import missing::lib;\nfunc main() -> i32 { return 0; }")
            result = ProjectLoader(root).load("main.platinum")
            self.assertFalse(result.ok)
            self.assertTrue(any("unknown module 'missing::lib'" in d.message for d in result.errors))

    def test_missing_public_export_is_error(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.platinum", "pub func present() -> i32 { return 1; }")
            self._write(root, "main.platinum", "from lib import missing;\nfunc main() -> i32 { return 0; }")
            result = ProjectLoader(root).load("main.platinum")
            self.assertFalse(result.ok)
            self.assertTrue(any("no public export 'missing'" in d.message for d in result.errors))

    def test_import_user_macro(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.platinum", "pub macro log($($v:expr),*) { $print($($v),*); }")
            self._write(root, "main.platinum", "from lib import log;\nfunc main() -> i32 { $log(1, \"x\", true); return 0; }")
            result = ProjectLoader(root).load("main.platinum")
            self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))
            main = result.modules["main"]
            invocation = main.node.statements.statements[-1].body.statements[0].expression
            self.assertIsNotNone(invocation.expansion)
            self.assertEqual(invocation.expansion.callee.parts, ("debug", "print"))
            self.assertEqual(len(invocation.expansion.arguments), 3)

    def test_import_user_macro_with_alias(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.platinum", "pub macro log($($v:expr),*) { $print($($v),*); }")
            self._write(root, "main.platinum", "from lib import log as lg;\nfunc main() -> i32 { $lg(1, 2); return 0; }")
            result = ProjectLoader(root).load("main.platinum")
            self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))

    def test_private_export_is_not_visible(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(root, "lib.platinum", "priv func secret() -> i32 { return 1; }")
            self._write(root, "main.platinum", "from lib import secret;\nfunc main() -> i32 { return 0; }")
            result = ProjectLoader(root).load("main.platinum")
            self.assertFalse(result.ok)


if __name__ == "__main__":
    unittest.main()
