import os
import unittest
from io import StringIO
from unittest.mock import patch

from platinum.diagnostics import (
    Diagnostic,
    DiagnosticLabel,
    DiagnosticRenderer,
    Severity,
    SourceSpan,
)
from platinum.lexer import Source
from platinum.parser import Parser
from platinum.semantic.diagnostics import SemanticDiagnostic


class DiagnosticRendererTests(unittest.TestCase):
    def test_renders_primary_source_label_and_notes_without_color(self):
        path = "sample.pl"
        source = "func main() {\n    return missing;\n}"
        diagnostic = Diagnostic(
            "unknown name `missing`",
            source_path=path,
            line=2,
            column=12,
            end_line=2,
            end_column=19,
            code="E1000",
            notes=("Names must be declared before use.",),
            helps=("Declare `missing` before this expression.",),
        )

        rendered = DiagnosticRenderer(color=False).render(
            diagnostic,
            {path: source},
        )

        self.assertIn("error[E1000]: unknown name `missing`", rendered)
        self.assertIn("--> sample.pl:2:12", rendered)
        self.assertIn("return missing;", rendered)
        self.assertIn("^" * 7, rendered)
        self.assertIn("= note: Names must be declared before use.", rendered)
        self.assertIn("= help: Declare `missing` before this expression.", rendered)
        self.assertNotIn("\x1b[", rendered)

    def test_renders_secondary_labels_and_explicit_color(self):
        path = "sample.pl"
        diagnostic = Diagnostic(
            "conflicting declaration",
            source_path=path,
            line=2,
            column=5,
            end_line=2,
            end_column=10,
            code="E1001",
            labels=(
                DiagnosticLabel(
                    SourceSpan(path, 1, 5, 1, 10),
                    "first declared here",
                ),
            ),
            severity=Severity.ERROR,
        )

        rendered = DiagnosticRenderer(color=True).render(
            diagnostic,
            {path: "let name;\nlet name;"},
        )

        self.assertIn("first declared here", rendered)
        self.assertIn("\x1b[1;31merror[E1001]", rendered)
        self.assertIn("\x1b[1;34m^^^^^", rendered)

    def test_renders_source_path_without_a_span(self):
        rendered = DiagnosticRenderer(color=False).render(
            Diagnostic(
                "native linker failed",
                source_path="main.pl",
                code="E4000",
            )
        )

        self.assertIn("--> main.pl", rendered)

    def test_auto_color_respects_no_color_environment(self):
        class TerminalStream(StringIO):
            def isatty(self):
                return True

        with patch.dict(os.environ, {"NO_COLOR": "1", "TERM": "xterm"}):
            rendered = DiagnosticRenderer(stream=TerminalStream()).render(
                Diagnostic("linker failed")
            )

        self.assertNotIn("\x1b[", rendered)

    def test_parser_preserves_lexical_diagnostic(self):
        result = Parser(
            Source("sample.pl", "func main { § }"),
            module=True,
        ).parse()

        self.assertIsNotNone(result.diagnostic)
        self.assertEqual(result.diagnostic.code, "E0001")
        self.assertEqual(result.diagnostic.source_path, "sample.pl")

    def test_semantic_diagnostic_remains_compatible(self):
        diagnostic = SemanticDiagnostic(
            "unknown name",
            source_path="test.pl",
            line=3,
            column=4,
        )

        self.assertEqual(diagnostic.span, (3, 4, 3, 4))
        self.assertEqual(
            str(diagnostic),
            "test.pl:3:4: error: unknown name",
        )


if __name__ == "__main__":
    unittest.main()
