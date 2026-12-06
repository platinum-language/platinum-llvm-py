import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from platinum.debug import DebugReporter
from platinum.lexer import Lexer, Source
from platinum.parser import Parser
from platinum.semantic import SemanticAnalyzer


class DebugReporterTests(unittest.TestCase):
    def test_disabled_reporter_does_not_print(self):
        reporter = DebugReporter(enabled=False)
        reporter.print_header()
        reporter.print_summary()

    def test_phase_timing_recorded(self):
        reporter = DebugReporter(enabled=False)
        started, phase = reporter.start_phase("Lexer")
        reporter.finish_phase(started, phase, items=10)
        self.assertEqual(reporter.phases[0].items, 10)
        self.assertGreaterEqual(reporter.phases[0].elapsed_ms, 0)

    def test_file_count_reported(self):
        reporter = DebugReporter(enabled=False)
        total, sources, source_bytes = reporter.scan_files(".")
        self.assertGreaterEqual(total, 1)
        self.assertGreaterEqual(sources, 0)
        self.assertGreaterEqual(source_bytes, 0)

    def test_lexer_debug_result(self):
        source = Source("<test>", "let x:i32=1;")
        results = list(Lexer(source))
        reporter = DebugReporter(enabled=False)
        reporter.print_lexer(results, 0.1)

    def test_parser_debug_result(self):
        source = Source("<test>", "func f { return 0; }")
        result = Parser(source, module=True).parse()
        reporter = DebugReporter(enabled=False)
        reporter.print_parser(result.node, result.error, 0.1)

    def test_semantic_debug_result(self):
        source = Source("<test>", "func f { loop { break; } }")
        parsed = Parser(source, module=True).parse()
        result = SemanticAnalyzer().analyze(parsed.node)
        reporter = DebugReporter(enabled=False)
        reporter.print_semantic(result, 0.1)
        self.assertTrue(result.ok)

    def test_semantic_debug_error_renders_source_context(self):
        path = "sample.pl"
        source_code = "func main -> i32 { return unknown_value; }"
        source = Source(path, source_code)
        parsed = Parser(source, module=True).parse()
        result = SemanticAnalyzer().analyze(parsed.node)
        reporter = DebugReporter(enabled=True)
        output = StringIO()

        with redirect_stdout(output):
            reporter.print_semantic(
                result,
                0.1,
                {path: source_code},
            )

        self.assertIn("error[E1000]", output.getvalue())
        self.assertIn("return unknown_value;", output.getvalue())
        self.assertIn("^", output.getvalue())

    def test_ast_formatting(self):
        source = Source("<test>", "func f { return 1; }")
        parsed = Parser(source, module=True).parse()
        reporter = DebugReporter(enabled=False)
        rendered = reporter._format_ast(parsed.node)
        self.assertIn("ModuleStatement", rendered)
        self.assertIn("statements", rendered)

    def test_show_tokens_flag(self):
        reporter = DebugReporter(enabled=True, show_tokens=False)
        results = list(Lexer(Source("<test>", "let x:i32=1;")))
        reporter.print_lexer(results, 0.1)
        self.assertFalse(reporter.show_tokens)

    def test_show_ast_flag(self):
        reporter = DebugReporter(enabled=True, show_ast=False)
        source = Source("<test>", "func f { return 1; }")
        parsed = Parser(source, module=True).parse()
        reporter.print_parser(parsed.node, parsed.error, 0.1)
        self.assertFalse(reporter.show_ast)

    def test_show_files_flag(self):
        reporter = DebugReporter(enabled=True, show_files=False)
        reporter.print_files(".")
        self.assertFalse(reporter.show_files)

    def test_show_semantic_flag(self):
        reporter = DebugReporter(enabled=True, show_semantic=False)
        source = Source("<test>", "func f { return 1; }")
        parsed = Parser(source, module=True).parse()
        result = SemanticAnalyzer().analyze(parsed.node)
        reporter.print_semantic(result, 0.1)
        self.assertFalse(reporter.show_semantic)

    def test_log_file_is_created(self):
        with TemporaryDirectory() as directory:
            log_file = Path(directory) / ".debug" / "platinum.log"
            reporter = DebugReporter(enabled=True, log_file=log_file)
            reporter.emit("[TEST]")
            reporter.emit("hello")
            self.assertTrue(log_file.is_file())
            content = log_file.read_text(encoding="utf-8")
            self.assertIn("[TEST]", content)
            self.assertIn("hello", content)

    def test_default_log_directory_can_be_created(self):
        log_file = Path(".debug/platinum.log")
        reporter = DebugReporter(enabled=True, log_file=log_file)
        reporter.emit("[TEST]")
        self.assertTrue(log_file.is_file())


if __name__ == "__main__":
    unittest.main()
