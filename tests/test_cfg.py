from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from platinum import main
from platinum.cfg import normalize_cfg_options, parse_cfg_option
from platinum.ir import lower_project, run_module
from platinum.project import ProjectLoader


class CfgOptionTests(unittest.TestCase):
    def test_normalizes_flags_and_key_value_options(self):
        self.assertEqual(parse_cfg_option(" feature = \"native\" "), "feature=native")
        self.assertEqual(
            parse_cfg_option("windows"),
            "windows",
        )
        options = normalize_cfg_options(
            ("target_os=windows", "feature=native")
        )
        self.assertIn("windows", options)
        self.assertIn("target_os=windows", options)
        self.assertIn("feature=native", options)
        self.assertNotIn("linux", options)
        self.assertNotIn("unix", options)
        self.assertIn("target_family=windows", options)

    def test_rejects_empty_or_malformed_options(self):
        for value in ("", "bad-name", "feature=", "=native"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_cfg_option(value)


class CfgProjectTests(unittest.TestCase):
    def _write(self, root: Path, name: str, source: str) -> None:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    def test_cfg_filters_before_semantic_analysis_and_ir_lowering(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "main.pl",
                '@cfg(all(windows, feature = "native")) '
                "func choose() -> i32 { return 11; } "
                '@cfg(any(linux, feature = "portable")) '
                "func choose() -> i32 { return 22; } "
                "func main() -> i32 { return choose(); }",
            )

            project = ProjectLoader(
                root,
                ("target_os=windows", "feature=native"),
            ).load("main.pl")

            self.assertTrue(project.ok, "\n".join(map(str, project.errors)))
            self.assertEqual(run_module(lower_project(project)), 11)

    def test_cfg_can_disable_an_import_before_module_loading(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "main.pl",
                '@cfg(feature = "optional") import missing_module; '
                "func main() -> i32 { return 0; }",
            )

            project = ProjectLoader(root).load("main.pl")

            self.assertTrue(project.ok, "\n".join(map(str, project.errors)))
            self.assertEqual(set(project.modules), {"main"})

    def test_cfg_filters_nested_statements_before_semantic_analysis(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "main.pl",
                'func main() -> i32 { '
                '@cfg(feature = "missing") let value: Missing = null; '
                "return 0; }",
            )

            project = ProjectLoader(root).load("main.pl")

            self.assertTrue(project.ok, "\n".join(map(str, project.errors)))

    def test_cfg_removes_macro_calls_in_inactive_functions(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "main.pl",
                '@cfg(feature = "disabled") '
                "func inactive() -> i32 { return $not_defined(); } "
                "func main() -> i32 { return 0; }",
            )

            project = ProjectLoader(root).load("main.pl")

            self.assertTrue(project.ok, "\n".join(map(str, project.errors)))

    def test_invalid_cfg_condition_reports_a_diagnostic(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "main.pl",
                "@cfg(not()) func main() -> i32 { return 0; }",
            )

            project = ProjectLoader(root).load("main.pl")

            self.assertFalse(project.ok)
            self.assertTrue(
                any(
                    diagnostic.code == "E0004"
                    and "@cfg not(...) requires exactly one condition"
                    in diagnostic.message
                    for diagnostic in project.errors
                )
            )

    def test_run_command_accepts_cfg_options_after_the_subcommand(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "main.pl"
            source.write_text(
                '@cfg(feature = "selected") '
                "func main() -> i32 { return 7; } "
                '@cfg(not(feature = "selected")) '
                "func main() -> i32 { return 3; }",
                encoding="utf-8",
            )
            stdout = StringIO()
            stderr = StringIO()
            with (
                patch(
                    "sys.argv",
                    [
                        "platinum",
                        "run",
                        str(source),
                        "--cfg",
                        "feature=selected",
                    ],
                ),
                redirect_stdout(stdout),
                redirect_stderr(stderr),
            ):
                status = main()

        self.assertEqual(status, 7, stderr.getvalue())
