from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from platinum import main


class Stage1FrontendTests(unittest.TestCase):
    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required to build the native stage1 lexer",
    )
    def test_stage0_builds_and_runs_the_platinum_stage1_lexer(self):
        repository_root = Path(__file__).resolve().parents[1]
        compiler_root = repository_root / "compiler"
        stage1_source = compiler_root / "stage1" / "main.pl"
        expected_suffix = ".exe" if os.name == "nt" else ""
        sample_source = (
            "func main -> i32 { return 42; }\n"
            "# line comment\n"
            "let value: i32 = 1_000 + 0x2a;\n"
            '"quoted \\"text\\""\n'
            "'x'\n"
            "'outer while false { break 'outer; }\n"
            "1.25e-3f64 >>>= 1;\n"
            r"b'A' b'\\' b'\'' b'\xFF'" "\n"
            "#* block comment *#\n"
        )
        expected_tokens = [
            "func", "main", "->", "i32", "{", "return", "42", ";", "}",
            "let", "value", ":", "i32", "=", "1_000", "+", "0x2a", ";",
            '"quoted \\"text\\""', "'x'", "'", "outer", "while", "false",
            "{", "break", "'", "outer", ";", "}", "1.25e-3f64", ">>>=", "1", ";",
            "b'A'", r"b'\\'", r"b'\''", r"b'\xFF'",
        ]

        with TemporaryDirectory() as directory:
            output_root = Path(directory)
            executable = output_root / f"platinum-stage1{expected_suffix}"
            input_path = output_root / "sample.pl"
            input_path.write_text(sample_source, encoding="utf-8")

            stdout = StringIO()
            stderr = StringIO()
            with (
                patch(
                    "sys.argv",
                    [
                        "platinum",
                        "compile",
                        str(stage1_source),
                        "--project-root",
                        str(compiler_root),
                        "--emit",
                        "exe",
                        "-o",
                        str(executable),
                    ],
                ),
                redirect_stdout(stdout),
                redirect_stderr(stderr),
            ):
                status = main()

            self.assertEqual(status, 0, stderr.getvalue())
            self.assertTrue(executable.is_file(), stdout.getvalue())
            result = subprocess.run(
                [str(executable), str(input_path)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(
            result.returncode,
            0,
            result.stderr,
        )
        self.assertEqual(result.stdout.splitlines(), expected_tokens)

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required to build the native stage1 lexer",
    )
    def test_stage1_lexer_reports_missing_input_argument(self):
        repository_root = Path(__file__).resolve().parents[1]
        compiler_root = repository_root / "compiler"
        stage1_source = compiler_root / "stage1" / "main.pl"

        with TemporaryDirectory() as directory:
            executable = Path(directory) / (
                "platinum-stage1.exe" if os.name == "nt" else "platinum-stage1"
            )
            stdout = StringIO()
            stderr = StringIO()
            with (
                patch(
                    "sys.argv",
                    [
                        "platinum",
                        "compile",
                        str(stage1_source),
                        "--project-root",
                        str(compiler_root),
                        "--emit",
                        "exe",
                        "-o",
                        str(executable),
                    ],
                ),
                redirect_stdout(stdout),
                redirect_stderr(stderr),
            ):
                status = main()

            self.assertEqual(status, 0, stderr.getvalue())
            result = subprocess.run(
                [str(executable)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 2)
        self.assertEqual(
            result.stderr,
            "usage: platinum-stage1-lex <source>\n"
            "       platinum-stage1 --parse <source>\n",
        )

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required to build the native stage1 parser",
    )
    def test_stage1_parser_accepts_its_own_sources_and_rejects_bad_syntax(self):
        repository_root = Path(__file__).resolve().parents[1]
        compiler_root = repository_root / "compiler"
        stage1_source = compiler_root / "stage1" / "main.pl"

        with TemporaryDirectory() as directory:
            output_root = Path(directory)
            executable = output_root / (
                "platinum-stage1.exe" if os.name == "nt" else "platinum-stage1"
            )
            stdout = StringIO()
            stderr = StringIO()
            with (
                patch(
                    "sys.argv",
                    [
                        "platinum",
                        "compile",
                        str(stage1_source),
                        "--project-root",
                        str(compiler_root),
                        "--emit",
                        "exe",
                        "-o",
                        str(executable),
                    ],
                ),
                redirect_stdout(stdout),
                redirect_stderr(stderr),
            ):
                status = main()

            self.assertEqual(status, 0, stderr.getvalue())
            valid_sources = [
                compiler_root / "stage1" / "lexer.pl",
                stage1_source,
                compiler_root / "stage1" / "parser.pl",
            ]
            for source_path in valid_sources:
                result = subprocess.run(
                    [str(executable), "--parse", str(source_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    f"{source_path}: {result.stderr}",
                )
                self.assertEqual(result.stdout, "syntax ok\n")

            invalid_path = output_root / "invalid.pl"
            invalid_path.write_text(
                "func broken() -> i32 { return 1 + ; }\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [str(executable), "--parse", str(invalid_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            unknown_mode = subprocess.run(
                [str(executable), "--parsex", str(stage1_source)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 1)
        self.assertRegex(result.stderr, r"^syntax error at token \d+\n$")
        self.assertEqual(unknown_mode.returncode, 2)
