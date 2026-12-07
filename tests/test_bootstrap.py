from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import uuid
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
            "let leading_dot: f64 = .5;\n"
            "let trailing_dot: f64 = 1.;\n"
            "\v\f"
            "let after_vertical_whitespace: i32 = 2;\n"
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
            "let", "leading_dot", ":", "f64", "=", ".5", ";",
            "let", "trailing_dot", ":", "f64", "=", "1.", ";",
            "let", "after_vertical_whitespace", ":", "i32", "=", "2", ";",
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
            "usage: platinum-stage1 <source>\n"
            "       platinum-stage1 --parse <source>\n"
            "       platinum-stage1 --emit-llvm <source>\n",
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
                compiler_root / "stage1" / "ast.pl",
                compiler_root / "stage1" / "llvm_parser.pl",
                compiler_root / "stage1" / "semantic.pl",
                compiler_root / "stage1" / "emitter.pl",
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

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required to build and validate Stage1 LLVM output",
    )
    def test_stage1_emits_and_type_checks_scalar_llvm_programs(self):
        repository_root = Path(__file__).resolve().parents[1]
        compiler_root = repository_root / "compiler"
        stage1_source = compiler_root / "stage1" / "main.pl"

        with TemporaryDirectory() as directory:
            output_root = Path(directory)
            stage1_executable = output_root / (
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
                        str(stage1_executable),
                    ],
                ),
                redirect_stdout(stdout),
                redirect_stderr(stderr),
            ):
                status = main()

            self.assertEqual(status, 0, stderr.getvalue())
            import_root = output_root / "import-project"
            library_directory = import_root / "lib"
            library_directory.mkdir(parents=True)
            (library_directory / "base.pl").write_text(
                "pub func base_value() -> i32 { return 40; }\n",
                encoding="utf-8",
            )
            (library_directory / "math.pl").write_text(
                "from lib::base import base_value;\n"
                "func internal_value() -> i32 { return base_value() + 2; }\n"
                "pub func final_value() -> i32 { return internal_value(); }\n"
                "pub func other_value() -> i32 { return 7; }\n",
                encoding="utf-8",
            )
            import_entry = import_root / "main.pl"
            import_entry.write_text(
                "from lib::math import final_value, other_value;\n"
                "func main() -> i32 { return final_value(); }\n",
                encoding="utf-8",
            )
            import_ir_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(import_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            self.assertEqual(import_ir_result.returncode, 0, import_ir_result.stderr)
            import_ir_path = output_root / "import-sample.ll"
            import_executable = output_root / (
                "import-sample.exe" if os.name == "nt" else "import-sample"
            )
            import_ir_path.write_text(import_ir_result.stdout, encoding="utf-8")
            import_compile = subprocess.run(
                ["clang", str(import_ir_path), "-o", str(import_executable)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(import_compile.returncode, 0, import_compile.stderr)
            import_run = subprocess.run(
                [str(import_executable)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )

            missing_import = import_root / "missing-import.pl"
            missing_import.write_text(
                "from lib::missing import absent;\n"
                "func main() -> i32 { return 0; }\n",
                encoding="utf-8",
            )
            missing_import_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(missing_import),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            invalid_import_cases = []
            for name, import_source, expected_error in (
                (
                    "missing-function",
                    "from lib::math import absent;\n",
                    "module 'lib::math' does not export import 'absent'\n",
                ),
                (
                    "private-function",
                    "from lib::private import hidden;\n",
                    "module 'lib::private' does not export import 'hidden'\n",
                ),
                (
                    "private-type-alias",
                    "from lib::private_type import HiddenAmount;\n",
                    "module 'lib::private_type' does not export import "
                    "'HiddenAmount'\n",
                ),
                (
                    "unimported-public-function",
                    "from lib::math import final_value;\n",
                    "unresolved function 'other_value'\n",
                ),
                (
                    "private-function-leak",
                    "from lib::private import visible;\n",
                    "unresolved function 'hidden'\n",
                ),
                (
                    "duplicate-imported-function",
                    "from lib::left import clash;\n"
                    "from lib::right import clash;\n",
                    "duplicate imported function 'clash'\n",
                ),
                (
                    "module-import",
                    "import lib::math;\n",
                    "Stage1 requires an alias for module imports\n",
                ),
            ):
                if name == "private-function":
                    (library_directory / "private.pl").write_text(
                        "func hidden() -> i32 { return 1; }\n"
                        "pub func visible() -> i32 { return hidden(); }\n",
                        encoding="utf-8",
                    )
                if name == "private-type-alias":
                    (library_directory / "private_type.pl").write_text(
                        "type HiddenAmount = i32;\n",
                        encoding="utf-8",
                    )
                if name == "duplicate-imported-function":
                    (library_directory / "left.pl").write_text(
                        "pub func clash() -> i32 { return 1; }\n",
                        encoding="utf-8",
                    )
                    (library_directory / "right.pl").write_text(
                        "pub func clash() -> i32 { return 2; }\n",
                        encoding="utf-8",
                    )
                case_path = import_root / f"{name}.pl"
                case_path.write_text(
                    import_source
                    + (
                        "func main() -> i32 { return other_value(); }\n"
                        if name == "unimported-public-function"
                        else "func main() -> i32 { return hidden(); }\n"
                        if name == "private-function-leak"
                        else "func main() -> i32 { return 0; }\n"
                    ),
                    encoding="utf-8",
                )
                invalid_import_cases.append(
                    (
                        name,
                        subprocess.run(
                            [
                                str(stage1_executable),
                                "--emit-llvm",
                                str(case_path),
                            ],
                            capture_output=True,
                            text=True,
                            check=False,
                            cwd=output_root,
                        ),
                        expected_error,
                    )
                )
            (library_directory / "cycle_a.pl").write_text(
                "from lib::cycle_b import cycle_b;\n"
                "pub func cycle_a() -> i32 { return 13; }\n",
                encoding="utf-8",
            )
            (library_directory / "cycle_b.pl").write_text(
                "from lib::cycle_a import cycle_a;\n"
                "pub func cycle_b() -> i32 { return 1; }\n",
                encoding="utf-8",
            )
            (library_directory / "left.pl").write_text(
                "pub func clash() -> i32 { return 1; }\n",
                encoding="utf-8",
            )
            (library_directory / "right.pl").write_text(
                "pub func clash() -> i32 { return 2; }\n",
                encoding="utf-8",
            )
            cycle_entry = import_root / "cycle-entry.pl"
            cycle_entry.write_text(
                "from lib::cycle_a import cycle_a;\n"
                "func main() -> i32 { return cycle_a(); }\n",
                encoding="utf-8",
            )
            cycle_import_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(cycle_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            cycle_ir_path = output_root / "cycle-import.ll"
            cycle_executable = output_root / (
                "cycle-import.exe" if os.name == "nt" else "cycle-import"
            )
            cycle_ir_path.write_text(cycle_import_result.stdout, encoding="utf-8")
            cycle_compile_result = subprocess.run(
                ["clang", str(cycle_ir_path), "-o", str(cycle_executable)],
                capture_output=True,
                text=True,
                check=False,
            )
            cycle_run_result = subprocess.run(
                [str(cycle_executable)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            (library_directory / "helper_left.pl").write_text(
                "func helper() -> i32 { return 11; }\n"
                "pub func left_value() -> i32 { return helper(); }\n",
                encoding="utf-8",
            )
            (library_directory / "helper_right.pl").write_text(
                "func helper() -> i32 { return 31; }\n"
                "pub func right_value() -> i32 { return helper(); }\n",
                encoding="utf-8",
            )
            mangled_entry = import_root / "mangled-entry.pl"
            mangled_entry.write_text(
                "from lib::helper_left import left_value;\n"
                "from lib::helper_right import right_value;\n"
                "func main() -> i32 { return left_value() + right_value(); }\n",
                encoding="utf-8",
            )
            mangled_ir_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(mangled_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            mangled_ir_path = output_root / "mangled-import.ll"
            mangled_executable = output_root / (
                "mangled-import.exe" if os.name == "nt" else "mangled-import"
            )
            mangled_ir_path.write_text(mangled_ir_result.stdout, encoding="utf-8")
            mangled_compile_result = subprocess.run(
                ["clang", str(mangled_ir_path), "-o", str(mangled_executable)],
                capture_output=True,
                text=True,
                check=False,
            )
            mangled_run_result = subprocess.run(
                [str(mangled_executable)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            alias_entry = import_root / "alias-entry.pl"
            alias_entry.write_text(
                "from lib::helper_left import left_value as calculate;\n"
                "func main() -> i32 { return calculate(); }\n",
                encoding="utf-8",
            )
            alias_ir_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(alias_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            alias_ir_path = output_root / "alias-import.ll"
            alias_executable = output_root / (
                "alias-import.exe" if os.name == "nt" else "alias-import"
            )
            alias_ir_path.write_text(alias_ir_result.stdout, encoding="utf-8")
            alias_compile_result = subprocess.run(
                ["clang", str(alias_ir_path), "-o", str(alias_executable)],
                capture_output=True,
                text=True,
                check=False,
            )
            alias_run_result = subprocess.run(
                [str(alias_executable)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            module_alias_entry = import_root / "module-alias-entry.pl"
            module_alias_entry.write_text(
                "import lib::helper_left as functions;\n"
                "func main() -> i32 { return functions::left_value(); }\n",
                encoding="utf-8",
            )
            module_alias_ir_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(module_alias_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            module_alias_ir_path = output_root / "module-alias-import.ll"
            module_alias_executable = output_root / (
                "module-alias-import.exe"
                if os.name == "nt"
                else "module-alias-import"
            )
            module_alias_ir_path.write_text(
                module_alias_ir_result.stdout,
                encoding="utf-8",
            )
            module_alias_compile_result = subprocess.run(
                [
                    "clang",
                    str(module_alias_ir_path),
                    "-o",
                    str(module_alias_executable),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            module_alias_run_result = subprocess.run(
                [str(module_alias_executable)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            (library_directory / "types.pl").write_text(
                "pub type Amount = SignedAmount;\n"
                "type SignedAmount = BaseAmount;\n"
                "type BaseAmount = i32;\n"
                "pub func make_amount(value: Amount) -> Amount {\n"
                "    return value;\n"
                "}\n",
                encoding="utf-8",
            )
            type_alias_entry = import_root / "type-alias-entry.pl"
            type_alias_entry.write_text(
                "from lib::types import Amount as Count, make_amount;\n"
                "func identity(value: Count) -> Count { return value; }\n"
                "func main() -> i32 { return identity(make_amount(41)); }\n",
                encoding="utf-8",
            )
            type_alias_ir_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(type_alias_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            self.assertEqual(
                type_alias_ir_result.returncode,
                0,
                type_alias_ir_result.stderr,
            )
            type_alias_ir_path = output_root / "type-alias-import.ll"
            type_alias_executable = output_root / (
                "type-alias-import.exe"
                if os.name == "nt"
                else "type-alias-import"
            )
            type_alias_ir_path.write_text(
                type_alias_ir_result.stdout,
                encoding="utf-8",
            )
            type_alias_compile_result = subprocess.run(
                [
                    "clang",
                    str(type_alias_ir_path),
                    "-o",
                    str(type_alias_executable),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                type_alias_compile_result.returncode,
                0,
                type_alias_compile_result.stderr,
            )
            type_alias_run_result = subprocess.run(
                [str(type_alias_executable)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            (library_directory / "pointer_types.pl").write_text(
                "pub type BytePtr = RawBytePtr;\n"
                "type RawBytePtr = *u8;\n"
                "pub type ArgumentVector = **u8;\n",
                encoding="utf-8",
            )
            pointer_alias_entry = import_root / "pointer-alias-entry.pl"
            pointer_alias_entry.write_text(
                "from lib::pointer_types import "
                "BytePtr as Text, ArgumentVector as Args;\n"
                "func read_first(value: Text) -> u8 { return value[0]; }\n"
                "func first_argument(value: Args) -> *u8 {\n"
                "    return value[0];\n"
                "}\n"
                "func main() -> i32 { return 0; }\n",
                encoding="utf-8",
            )
            pointer_alias_ir_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(pointer_alias_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            self.assertEqual(
                pointer_alias_ir_result.returncode,
                0,
                pointer_alias_ir_result.stderr,
            )
            pointer_alias_ir_path = output_root / "pointer-alias-import.ll"
            pointer_alias_executable = output_root / (
                "pointer-alias-import.exe"
                if os.name == "nt"
                else "pointer-alias-import"
            )
            pointer_alias_ir_path.write_text(
                pointer_alias_ir_result.stdout,
                encoding="utf-8",
            )
            pointer_alias_compile_result = subprocess.run(
                [
                    "clang",
                    str(pointer_alias_ir_path),
                    "-o",
                    str(pointer_alias_executable),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                pointer_alias_compile_result.returncode,
                0,
                pointer_alias_compile_result.stderr,
            )
            pointer_alias_run_result = subprocess.run(
                [str(pointer_alias_executable)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            pointer_entry = import_root / "pointer-signatures.pl"
            pointer_entry.write_text(
                "func pointer_identity(value: *u8) -> *u8 {\n"
                "    return value;\n"
                "}\n"
                "func nested_pointer_identity(value: **u8) -> **u8 {\n"
                "    return value;\n"
                "}\n"
                "func byte_identity(value: u8) -> u8 {\n"
                "    return value;\n"
                "}\n"
                "func read_byte(value: *u8, index: usize) -> u8 {\n"
                "    return value[index];\n"
                "}\n"
                "func read_argument(args: **u8, index: usize) -> *u8 {\n"
                "    return args[index];\n"
                "}\n"
                "func dereference(value: *i32) -> i32 {\n"
                "    return *value;\n"
                "}\n"
                "func dereference_pointer(value: **u8) -> *u8 {\n"
                "    return *value;\n"
                "}\n"
                "func write_byte(value: *u8, index: usize, item: u8) {\n"
                "    value[index] = item;\n"
                "}\n"
                "func write_through_pointer(value: *i32, item: i32) {\n"
                "    *value = item;\n"
                "}\n"
                "func u8_divide(value: u8) -> u8 { return value / 2; }\n"
                "func u8_greater_than_127(value: u8) -> bool {\n"
                "    return value > 127;\n"
                "}\n"
                "func u8_add(left: u8, right: u8) -> u8 {\n"
                "    return left + right;\n"
                "}\n"
                "func u8_literal_left(value: u8) -> bool {\n"
                "    return 127 < value;\n"
                "}\n"
                "func main() -> i32 {\n"
                "    if u8_divide(255) == 127\n"
                "        && u8_greater_than_127(255)\n"
                "        && u8_add(255, 1) == 0\n"
                "        && u8_literal_left(255) {\n"
                "        return 0;\n"
                "    }\n"
                "    return 1;\n"
                "}\n",
                encoding="utf-8",
            )
            pointer_ir_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(pointer_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            pointer_ir_path = output_root / "pointer-signatures.ll"
            pointer_executable = output_root / (
                "pointer-signatures.exe"
                if os.name == "nt"
                else "pointer-signatures"
            )
            pointer_ir_path.write_text(
                pointer_ir_result.stdout,
                encoding="utf-8",
            )
            pointer_compile_result = subprocess.run(
                [
                    "clang",
                    str(pointer_ir_path),
                    "-o",
                    str(pointer_executable),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            pointer_run_result = subprocess.run(
                [str(pointer_executable)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )
            invalid_pointer_entry = import_root / "invalid-pointer-index.pl"
            invalid_pointer_entry.write_text(
                "func invalid_index(value: i32) -> i32 {\n"
                "    return value[0];\n"
                "}\n"
                "func main() -> i32 { return 0; }\n",
                encoding="utf-8",
            )
            invalid_pointer_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(invalid_pointer_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            invalid_u8_index_entry = import_root / "invalid-u8-pointer-index.pl"
            invalid_u8_index_entry.write_text(
                "func invalid_index(value: *i32, index: u8) -> i32 {\n"
                "    return value[index];\n"
                "}\n"
                "func main() -> i32 { return 0; }\n",
                encoding="utf-8",
            )
            invalid_u8_index_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(invalid_u8_index_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            invalid_dereference_entry = import_root / "invalid-dereference.pl"
            invalid_dereference_entry.write_text(
                "func invalid_dereference(value: i32) -> i32 {\n"
                "    return *value;\n"
                "}\n"
                "func main() -> i32 { return 0; }\n",
                encoding="utf-8",
            )
            invalid_dereference_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(invalid_dereference_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            invalid_pointer_assignment_entry = (
                import_root / "invalid-pointer-assignment.pl"
            )
            invalid_pointer_assignment_entry.write_text(
                "func invalid_assignment(value: *i32) {\n"
                "    *value = true;\n"
                "}\n"
                "func main() -> i32 { return 0; }\n",
                encoding="utf-8",
            )
            invalid_pointer_assignment_result = subprocess.run(
                [
                    str(stage1_executable),
                    "--emit-llvm",
                    str(invalid_pointer_assignment_entry),
                ],
                capture_output=True,
                text=True,
                check=False,
                cwd=output_root,
            )
            stdlib_module_name = "stage1_import_" + uuid.uuid4().hex
            stdlib_module_path = (
                repository_root
                / "platinum"
                / "stdlib"
                / "std"
                / f"{stdlib_module_name}.pl"
            )
            try:
                stdlib_module_path.write_text(
                    "pub func bundled_value() -> i32 { return 17; }\n",
                    encoding="utf-8",
                )
                with TemporaryDirectory(
                    dir=repository_root,
                    prefix="stage1-stdlib-import-",
                ) as stdlib_project:
                    stdlib_entry = Path(stdlib_project) / "main.pl"
                    stdlib_entry.write_text(
                        f"from std::{stdlib_module_name} import bundled_value;\n"
                        "func main() -> i32 { return bundled_value(); }\n",
                        encoding="utf-8",
                    )
                    stdlib_import_result = subprocess.run(
                        [
                            str(stage1_executable),
                            "--emit-llvm",
                            str(stdlib_entry),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                        cwd=output_root,
                    )
                    stdlib_ir_path = output_root / "stdlib-import.ll"
                    stdlib_executable = output_root / (
                        "stdlib-import.exe"
                        if os.name == "nt"
                        else "stdlib-import"
                    )
                    stdlib_ir_path.write_text(
                        stdlib_import_result.stdout,
                        encoding="utf-8",
                    )
                    stdlib_compile_result = subprocess.run(
                        [
                            "clang",
                            str(stdlib_ir_path),
                            "-o",
                            str(stdlib_executable),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    stdlib_run_result = subprocess.run(
                        [str(stdlib_executable)],
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=5,
                    )
            finally:
                if stdlib_module_path.exists():
                    stdlib_module_path.unlink()

            sample_path = output_root / "sample.pl"
            pointer_bits = 64 if sys.maxsize > 2**32 else 32
            usize_signed_max = (1 << (pointer_bits - 1)) - 1
            usize_max = (1 << pointer_bits) - 1
            usize_half_high_bit = 1 << (pointer_bits - 2)
            usize_high_bit_index = pointer_bits - 1
            sample_path.write_text(
                "func add(left: i32, right: i32) -> i32 {\n"
                "    return left + right;\n"
                "}\n"
                "func positive(value: i32) -> bool {\n"
                "    return value > 0;\n"
                "}\n"
                "func spin() -> bool {\n"
                "    return spin();\n"
                "}\n"
                "func increment(value: i32) -> i32 {\n"
                "    mut current: i32 = value;\n"
                "    current = current + 1;\n"
                "    return current;\n"
                "}\n"
                "func flip(value: bool) -> bool {\n"
                "    mut current: bool = value;\n"
                "    current = !current;\n"
                "    return current;\n"
                "}\n"
                "func update_branch(condition: bool) -> i32 {\n"
                "    mut current: i32 = 1;\n"
                "    if condition { current = 42; }\n"
                "    return current;\n"
                "}\n"
                "func delayed_initialization(condition: bool) -> i32 {\n"
                "    mut value: i32;\n"
                "    if condition { value = 41; } else { value = 42; }\n"
                "    return value;\n"
                "}\n"
                "func initialize_or_return(condition: bool) -> i32 {\n"
                "    mut value: i32;\n"
                "    if condition { value = 43; } else { return 0; }\n"
                "    return value;\n"
                "}\n"
                "func for_delayed_initialization() -> i32 {\n"
                "    for (mut index: i32; false; ) { index = 1; }\n"
                "    return 0;\n"
                "}\n"
                "func constant_value() -> i32 {\n"
                "    const base: i32 = 40;\n"
                "    const answer = base + 2;\n"
                "    return answer;\n"
                "}\n"
                "func bitwise_value() -> i32 {\n"
                "    return ((1 | 2) << 3) ^ (16 >> 2);\n"
                "}\n"
                "func integer_radices() -> i32 {\n"
                "    return 0x2a + 0b1_010 + 0o12;\n"
                "}\n"
                "func integer_separators() -> i32 {\n"
                "    return 1_000;\n"
                "}\n"
                "func integer_i32_boundary() -> i32 {\n"
                "    return 0xffffffff;\n"
                "}\n"
                "func wide_identity(value: i64) -> i64 {\n"
                "    return value;\n"
                "}\n"
                "func wide_value() -> i64 {\n"
                "    return wide_identity(42);\n"
                "}\n"
                "func wide_arithmetic() -> i64 {\n"
                "    let value: i64 = wide_value();\n"
                "    return value + 1;\n"
                "}\n"
                "func wide_complement(value: i64) -> i64 {\n"
                "    return ~value;\n"
                "}\n"
                "func wide_negative() -> i64 {\n"
                "    let zero: i64 = 0;\n"
                "    return -zero - 43;\n"
                "}\n"
                "func wide_greater_than_zero(value: i64) -> bool {\n"
                "    return value > 0;\n"
                "}\n"
                "func wide_check() -> bool {\n"
                "    return wide_arithmetic() == 43\n"
                "        && wide_complement(42) == wide_negative()\n"
                "        && wide_greater_than_zero(wide_value());\n"
                "}\n"
                "func usize_high_bit() -> usize {\n"
                "    let maximum: usize = " + str(usize_signed_max) + ";\n"
                "    return maximum + 1;\n"
                "}\n"
                "func usize_full_width() -> usize {\n"
                "    return " + str(usize_max) + ";\n"
                "}\n"
                "func usize_checks() -> bool {\n"
                "    let high: usize = usize_high_bit();\n"
                "    return high > " + str(usize_signed_max) + "\n"
                "        && high / 2 == " + str(usize_half_high_bit) + "\n"
                "        && (high >> " + str(usize_high_bit_index) + ") == 1\n"
                "        && usize_full_width() % 3 == 0\n"
                "        && usize_full_width() > " + str(usize_signed_max) + ";\n"
                "}\n"
                "func isize_negative(value: isize) -> isize {\n"
                "    return -value;\n"
                "}\n"
                "func isize_checks() -> bool {\n"
                "    return isize_negative(1) < 0\n"
                "        && isize_negative(isize_negative(1)) > 0\n"
                "        && isize_negative(4) / 2 == isize_negative(2);\n"
                "}\n"
                "func u32_high_bit() -> u32 {\n"
                "    let maximum: u32 = 2147483647;\n"
                "    return maximum + 1;\n"
                "}\n"
                "func u32_full_width() -> u32 {\n"
                "    return 4294967295;\n"
                "}\n"
                "func u32_checks() -> bool {\n"
                "    let high: u32 = u32_high_bit();\n"
                "    return high > 2147483647\n"
                "        && high / 2 == 1073741824\n"
                "        && (high >> 31) == 1\n"
                "        && u32_full_width() % 3 == 0\n"
                "        && u32_full_width() > 2147483647;\n"
                "}\n"
                "func bitwise_precedence() -> i32 {\n"
                "    return 1 | 2 ^ 3 & 7;\n"
                "}\n"
                "func unsigned_shift() -> i32 {\n"
                "    return -1 >>> 31;\n"
                "}\n"
                "func bitwise_mutation() -> i32 {\n"
                "    mut value: i32 = 7;\n"
                "    value &= 3;\n"
                "    value |= 8;\n"
                "    value ^= 3;\n"
                "    value <<= 1;\n"
                "    value >>= 2;\n"
                "    value >>>= 1;\n"
                "    return value;\n"
                "}\n"
                "func const_for() -> i32 {\n"
                "    for (const bound: i32 = 1; bound > 0; ) { break; }\n"
                "    return 17;\n"
                "}\n"
                "func explicit_void() { return; }\n"
                "func implicit_void() {}\n"
                "func conditional_void(flag: bool) {\n"
                "    if flag { return; }\n"
                "}\n"
                "func sum_to(limit: i32) -> i32 {\n"
                "    mut index: i32 = 0;\n"
                "    mut total: i32 = 0;\n"
                "    while index < limit {\n"
                "        total = total + index;\n"
                "        index = index + 1;\n"
                "    }\n"
                "    return total;\n"
                "}\n"
                "func loop_control(limit: i32) -> i32 {\n"
                "    mut index: i32 = 0;\n"
                "    mut total: i32 = 0;\n"
                "    while index < limit {\n"
                "        index = index + 1;\n"
                "        if index == 2 { continue; }\n"
                "        if index == 5 { break; }\n"
                "        total = total + index;\n"
                "    }\n"
                "    return total;\n"
                "}\n"
                "func nested_loops() -> i32 {\n"
                "    mut outer: i32 = 0;\n"
                "    mut inner: i32 = 0;\n"
                "    mut total: i32 = 0;\n"
                "    while outer < 3 {\n"
                "        inner = 0;\n"
                "        while inner < 3 {\n"
                "            inner = inner + 1;\n"
                "            if inner == 2 { continue; }\n"
                "            total = total + 1;\n"
                "            if outer == 1 { break; }\n"
                "        }\n"
                "        outer = outer + 1;\n"
                "    }\n"
                "    return total;\n"
                "}\n"
                "func labeled_continue() -> i32 {\n"
                "    mut outer: i32 = 0;\n"
                "    mut inner: i32 = 0;\n"
                "    mut total: i32 = 0;\n"
                "    'outer while outer < 3 {\n"
                "        outer = outer + 1;\n"
                "        inner = 0;\n"
                "        while inner < 3 {\n"
                "            inner = inner + 1;\n"
                "            if inner == 2 { continue 'outer; }\n"
                "            total = total + 1;\n"
                "        }\n"
                "    }\n"
                "    return total;\n"
                "}\n"
                "func labeled_break() -> i32 {\n"
                "    mut outer: i32 = 0;\n"
                "    mut inner: i32 = 0;\n"
                "    mut total: i32 = 0;\n"
                "    'outer while outer < 3 {\n"
                "        inner = 0;\n"
                "        while inner < 3 {\n"
                "            inner = inner + 1;\n"
                "            if outer == 1 { break 'outer; }\n"
                "            total = total + 1;\n"
                "        }\n"
                "        outer = outer + 1;\n"
                "    }\n"
                "    return total;\n"
                "}\n"
                "func for_sum(limit: i32) -> i32 {\n"
                "    mut total: i32 = 0;\n"
                "    for (mut index: i32 = 0; index < limit; index += 1) {\n"
                "        total = total + index;\n"
                "    }\n"
                "    return total;\n"
                "}\n"
                "func for_control() -> i32 {\n"
                "    mut total: i32 = 0;\n"
                "    'outer for (mut outer: i32 = 0; outer < 4; outer += 1) {\n"
                "        for (mut inner: i32 = 0; inner < 4; inner += 1) {\n"
                "            if inner == 1 { continue 'outer; }\n"
                "            if outer == 2 { break 'outer; }\n"
                "            total = total + 1;\n"
                "        }\n"
                "    }\n"
                "    return total;\n"
                "}\n"
                "func do_count() -> i32 {\n"
                "    mut count: i32 = 0;\n"
                "    'body do {\n"
                "        count = count + 1;\n"
                "        if count == 2 { continue 'body; }\n"
                "    } while count < 3;\n"
                "    return count;\n"
                "}\n"
                "func do_break() -> i32 {\n"
                "    mut count: i32 = 0;\n"
                "    do {\n"
                "        count += 1;\n"
                "        if count == 2 { break; }\n"
                "    } while true;\n"
                "    return count;\n"
                "}\n"
                "func loop_count() -> i32 {\n"
                "    mut count: i32 = 0;\n"
                "    'repeat loop {\n"
                "        count = count + 1;\n"
                "        if count < 3 { continue 'repeat; }\n"
                "        break 'repeat;\n"
                "    }\n"
                "    return count;\n"
                "}\n"
                "func empty_for() -> i32 {\n"
                "    mut count: i32 = 0;\n"
                "    for (;;) { count = count + 1; break; }\n"
                "    return count;\n"
                "}\n"
                "func infinite_loop() -> i32 {\n"
                "    'outer loop { for (;;) { break; } }\n"
                "}\n"
                "func while_forever() -> i32 {\n"
                "    while true { continue; }\n"
                "}\n"
                "func for_forever() -> i32 {\n"
                "    for (; true; ) { continue; }\n"
                "}\n"
                "func do_forever() -> i32 {\n"
                "    do { continue; } while true;\n"
                "}\n"
                "func do_returns() -> i32 {\n"
                "    do { return 7; } while false;\n"
                "}\n"
                "func guarded() -> bool {\n"
                "    return false && spin();\n"
                "}\n"
                "func choose(value: i32) -> i32 {\n"
                "    if value > 0 {\n"
                "        if value == 42 { return 0; } else { return 1; }\n"
                "    } else {\n"
                "        return 2;\n"
                "    }\n"
                "}\n"
                "func passthrough(value: i32) -> i32 {\n"
                "    if value > 0 { let keep: i32 = value; } else {\n"
                "        let fallback: i32 = 0;\n"
                "    }\n"
                "    return value;\n"
                "}\n"
                "func main() -> i32 {\n"
                "    explicit_void();\n"
                "    implicit_void();\n"
                "    conditional_void(false);\n"
                "    if bitwise_value() != 28 { return 18; }\n"
                "    if integer_radices() != 62 { return 29; }\n"
                "    if integer_separators() != 1000 { return 30; }\n"
                "    if integer_i32_boundary() != -1 { return 31; }\n"
                "    if !wide_check() { return 32; }\n"
                "    if usize_high_bit() <= " + str(usize_signed_max)
                + " { return 33; }\n"
                "    if usize_high_bit() / 2 != " + str(usize_half_high_bit)
                + " { return 34; }\n"
                "    if (usize_high_bit() >> " + str(usize_high_bit_index)
                + ") != 1 { return 35; }\n"
                "    if usize_full_width() % 3 != 0 { return 36; }\n"
                "    if usize_full_width() <= " + str(usize_signed_max)
                + " { return 37; }\n"
                "    if !usize_checks() { return 38; }\n"
                "    if !isize_checks() { return 39; }\n"
                "    if !u32_checks() { return 40; }\n"
                "    if bitwise_precedence() != 1 { return 19; }\n"
                "    if unsigned_shift() != 1 { return 20; }\n"
                "    if bitwise_mutation() != 2 { return 21; }\n"
                "    if ~0 != -1 { return 22; }\n"
                "    let value: i32 = increment(passthrough(add(20, 21)));\n"
                "    if flip(true) { return 3; }\n"
                "    if update_branch(false) != 1 { return 4; }\n"
                "    if delayed_initialization(true) != 41 { return 24; }\n"
                "    if delayed_initialization(false) != 42 { return 25; }\n"
                "    if for_delayed_initialization() != 0 { return 26; }\n"
                "    if initialize_or_return(true) != 43 { return 27; }\n"
                "    if initialize_or_return(false) != 0 { return 28; }\n"
                "    if constant_value() != 42 { return 16; }\n"
                "    if const_for() != 17 { return 17; }\n"
                "    if sum_to(6) != 15 { return 5; }\n"
                "    if loop_control(10) != 8 { return 6; }\n"
                "    if nested_loops() != 5 { return 7; }\n"
                "    if labeled_continue() != 3 { return 8; }\n"
                "    if labeled_break() != 3 { return 9; }\n"
                "    if for_sum(6) != 15 { return 10; }\n"
                "    if for_control() != 2 { return 11; }\n"
                "    if do_count() != 3 { return 12; }\n"
                "    if do_break() != 2 { return 13; }\n"
                "    if loop_count() != 3 { return 14; }\n"
                "    if empty_for() != 1 { return 15; }\n"
                "    if do_returns() != 7 { return 23; }\n"
                "    if guarded() return 2;\n"
                "    if positive(value) && value == 42 {\n"
                "        return choose(value);\n"
                "    } else {\n"
                "        return 1;\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            ir_result = subprocess.run(
                [str(stage1_executable), "--emit-llvm", str(sample_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ir_result.returncode, 0, ir_result.stderr)
            expected_usize_llvm_type = f"i{pointer_bits}"
            self.assertIn(
                f"define {expected_usize_llvm_type} @usize_high_bit()",
                ir_result.stdout,
            )
            self.assertIn(
                f"icmp ugt {expected_usize_llvm_type}",
                ir_result.stdout,
            )
            self.assertIn(
                f"define {expected_usize_llvm_type} @isize_negative",
                ir_result.stdout,
            )
            self.assertIn(
                f"icmp slt {expected_usize_llvm_type}",
                ir_result.stdout,
            )
            self.assertIn("define i32 @u32_high_bit()", ir_result.stdout)
            self.assertIn("icmp ugt i32", ir_result.stdout)
            self.assertIn("phi i1", ir_result.stdout)
            self.assertIn("call void @explicit_void()", ir_result.stdout)
            self.assertIn("call void @implicit_void()", ir_result.stdout)

            ir_path = output_root / "sample.ll"
            executable_path = output_root / (
                "sample.exe" if os.name == "nt" else "sample"
            )
            ir_path.write_text(ir_result.stdout, encoding="utf-8")
            clang_result = subprocess.run(
                ["clang", str(ir_path), "-o", str(executable_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(clang_result.returncode, 0, clang_result.stderr)
            run_result = subprocess.run(
                [str(executable_path)],
                capture_output=True,
                text=True,
                check=False,
                timeout=5,
            )

            invalid_path = output_root / "invalid-type.pl"
            invalid_path.write_text(
                "func main() -> i32 { return true; }\n",
                encoding="utf-8",
            )
            invalid_result = subprocess.run(
                [str(stage1_executable), "--emit-llvm", str(invalid_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            invalid_programs = [
                (
                    "unknown-local",
                    "func main() -> i32 { return missing; }\n",
                    "unknown local 'missing'\n",
                ),
                (
                    "argument-count",
                    "func identity(value: i32) -> i32 { return value; }\n"
                    "func main() -> i32 { return identity(); }\n",
                    "argument count mismatch in call to 'identity'\n",
                ),
                (
                    "condition-type",
                    "func main() -> i32 { if 1 { return 0; } return 1; }\n",
                    "if condition must be bool\n",
                ),
                (
                    "duplicate-local",
                    "func main() -> i32 { let item: i32 = 1; "
                    "let item: i32 = 2; return item; }\n",
                    "duplicate local 'item'\n",
                ),
                (
                    "immutable-assignment",
                    "func main() -> i32 { let item: i32 = 1; "
                    "item = 2; return item; }\n",
                    "cannot assign to immutable local 'item'\n",
                ),
                (
                    "const-assignment",
                    "func main() -> i32 { const item: i32 = 1; "
                    "item = 2; return item; }\n",
                    "cannot assign to immutable local 'item'\n",
                ),
                (
                    "assignment-type-mismatch",
                    "func main() -> i32 { mut item: i32 = 1; "
                    "item = true; return item; }\n",
                    "assignment type mismatch for local 'item'\n",
                ),
                (
                    "mixed-integer-widths",
                    "func helper(left: i64, right: i32) -> i64 {\n"
                    "    return left + right;\n"
                    "}\n"
                    "func main() -> i32 { return 0; }\n",
                    "invalid operands for '+'\n",
                ),
                (
                    "unsigned-negation",
                    "func helper(value: usize) -> usize { return -value; }\n"
                    "func main() -> i32 { return 0; }\n",
                    "invalid unary operand type\n",
                ),
                (
                    "mixed-usize-and-i64",
                    "func helper(left: usize, right: i64) -> usize {\n"
                    "    return left + right;\n"
                    "}\n"
                    "func main() -> i32 { return 0; }\n",
                    "invalid operands for '+'\n",
                ),
                (
                    "mixed-isize-and-usize",
                    "func helper(left: isize, right: usize) -> isize {\n"
                    "    return left + right;\n"
                    "}\n"
                    "func main() -> i32 { return 0; }\n",
                    "invalid operands for '+'\n",
                ),
                (
                    "mixed-u32-and-i32",
                    "func helper(left: u32, right: i32) -> u32 {\n"
                    "    return left + right;\n"
                    "}\n"
                    "func main() -> i32 { return 0; }\n",
                    "invalid operands for '+'\n",
                ),
                (
                    "read-before-initialization",
                    "func main() -> i32 { mut item: i32; return item; }\n",
                    "variable 'item' is used before it is initialized\n",
                ),
                (
                    "branch-only-initialization",
                    "func helper(flag: bool) -> i32 { mut item: i32; "
                    "if flag { item = 1; } return item; }\n"
                    "func main() -> i32 { return helper(true); }\n",
                    "variable 'item' is used before it is initialized\n",
                ),
                (
                    "loop-only-initialization",
                    "func helper(flag: bool) -> i32 { mut item: i32; "
                    "while flag { item = 1; } return item; }\n"
                    "func main() -> i32 { return helper(true); }\n",
                    "variable 'item' is used before it is initialized\n",
                ),
                (
                    "compound-read-before-initialization",
                    "func main() -> i32 { mut item: i32; item += 1; "
                    "return item; }\n",
                    "variable 'item' is used before it is initialized\n",
                ),
                (
                    "unknown-assignment",
                    "func main() -> i32 { missing = 1; return 0; }\n",
                    "unknown local 'missing'\n",
                ),
                (
                    "break-outside-loop",
                    "func main() -> i32 { break; return 0; }\n",
                    "break outside loop\n",
                ),
                (
                    "continue-outside-loop",
                    "func main() -> i32 { continue; return 0; }\n",
                    "continue outside loop\n",
                ),
                (
                    "while-condition-type",
                    "func main() -> i32 { while 1 { break; } return 0; }\n",
                    "while condition must be bool\n",
                ),
                (
                    "unknown-break-label",
                    "func main() -> i32 { while true { break 'missing; } "
                    "return 0; }\n",
                    "unknown loop label 'missing'\n",
                ),
                (
                    "unknown-continue-label",
                    "func main() -> i32 { while true { continue 'missing; } "
                    "return 0; }\n",
                    "unknown loop label 'missing'\n",
                ),
                (
                    "for-condition-type",
                    "func main() -> i32 { for (; 1; ) { break; } return 0; }\n",
                    "for condition must be bool\n",
                ),
                (
                    "do-while-condition-type",
                    "func main() -> i32 { do { break; } while 1; return 0; }\n",
                    "do-while condition must be bool\n",
                ),
                (
                    "bitwise-operand-type",
                    "func main() -> i32 { if true & false { return 1; } "
                    "return 0; }\n",
                    "invalid operands for '&'\n",
                ),
                (
                    "for-initializer-scope",
                    "func main() -> i32 { for (let index: i32 = 0; "
                    "index < 1; ) { break; } return index; }\n",
                    "unknown local 'index'\n",
                ),
                (
                    "void-return-value",
                    "func helper() { return 1; }\n"
                    "func main() -> i32 { return 0; }\n",
                    "void function cannot return a value\n",
                ),
                (
                    "missing-nonvoid-return-value",
                    "func helper() -> i32 { return; }\n"
                    "func main() -> i32 { return 0; }\n",
                    "non-void function must return a value\n",
                ),
                (
                    "conditional-loop-may-fall-through",
                    "func helper(flag: bool) -> i32 { "
                    "while flag { return 1; } }\n"
                    "func main() -> i32 { return 0; }\n",
                    "function 'helper' may not return a value\n",
                ),
            ]
            invalid_results = []
            for name, source, expected_error in invalid_programs:
                invalid_path = output_root / f"{name}.pl"
                invalid_path.write_text(source, encoding="utf-8")
                result = subprocess.run(
                    [str(stage1_executable), "--emit-llvm", str(invalid_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                invalid_results.append((name, result, expected_error))
            syntax_results = []
            for name, source in (
                (
                    "invalid-expression",
                    "func main() -> i32 { return 1 + ; }\n",
                ),
                (
                    "const-without-initializer",
                    "func main() -> i32 { const bound: i32; return 0; }\n",
                ),
            ):
                syntax_path = output_root / f"{name}.pl"
                syntax_path.write_text(source, encoding="utf-8")
                syntax_results.append(
                    subprocess.run(
                        [
                            str(stage1_executable),
                            "--emit-llvm",
                            str(syntax_path),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                )

        self.assertEqual(run_result.returncode, 0, run_result.stderr)
        self.assertEqual(import_run.returncode, 42, import_run.stderr)
        self.assertEqual(missing_import_result.returncode, 1)
        self.assertEqual(missing_import_result.stderr, "unknown module 'lib::missing'\n")
        self.assertEqual(missing_import_result.stdout, "")
        for name, result, expected_error in invalid_import_cases:
            with self.subTest(import_case=name):
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stderr, expected_error)
                self.assertEqual(result.stdout, "")
        self.assertEqual(cycle_import_result.returncode, 0, cycle_import_result.stderr)
        self.assertEqual(cycle_compile_result.returncode, 0, cycle_compile_result.stderr)
        self.assertEqual(cycle_run_result.returncode, 13, cycle_run_result.stderr)
        self.assertEqual(mangled_ir_result.returncode, 0, mangled_ir_result.stderr)
        self.assertEqual(mangled_compile_result.returncode, 0, mangled_compile_result.stderr)
        self.assertEqual(mangled_run_result.returncode, 42, mangled_run_result.stderr)
        self.assertEqual(alias_ir_result.returncode, 0, alias_ir_result.stderr)
        self.assertEqual(alias_compile_result.returncode, 0, alias_compile_result.stderr)
        self.assertEqual(alias_run_result.returncode, 11, alias_run_result.stderr)
        self.assertEqual(
            module_alias_ir_result.returncode,
            0,
            module_alias_ir_result.stderr,
        )
        self.assertEqual(
            module_alias_compile_result.returncode,
            0,
            module_alias_compile_result.stderr,
        )
        self.assertEqual(
            module_alias_run_result.returncode,
            11,
            module_alias_run_result.stderr,
        )
        self.assertEqual(
            type_alias_ir_result.returncode,
            0,
            type_alias_ir_result.stderr,
        )
        self.assertIn("define i32 @identity(i32 %arg0)", type_alias_ir_result.stdout)
        self.assertEqual(
            type_alias_compile_result.returncode,
            0,
            type_alias_compile_result.stderr,
        )
        self.assertEqual(type_alias_run_result.returncode, 41, type_alias_run_result.stderr)
        self.assertIn(
            "define i8 @read_first(ptr %arg0)",
            pointer_alias_ir_result.stdout,
        )
        self.assertIn(
            "define ptr @first_argument(ptr %arg0)",
            pointer_alias_ir_result.stdout,
        )
        self.assertEqual(
            pointer_alias_run_result.returncode,
            0,
            pointer_alias_run_result.stderr,
        )
        self.assertEqual(pointer_ir_result.returncode, 0, pointer_ir_result.stderr)
        self.assertIn(
            "define ptr @pointer_identity(ptr %arg0)",
            pointer_ir_result.stdout,
        )
        self.assertIn(
            "define ptr @nested_pointer_identity(ptr %arg0)",
            pointer_ir_result.stdout,
        )
        self.assertIn("define i8 @byte_identity(i8 %arg0)", pointer_ir_result.stdout)
        self.assertIn("getelementptr i8, ptr", pointer_ir_result.stdout)
        self.assertIn("load i8, ptr", pointer_ir_result.stdout)
        self.assertIn("getelementptr ptr, ptr", pointer_ir_result.stdout)
        self.assertIn("load ptr, ptr", pointer_ir_result.stdout)
        self.assertIn("load i32, ptr", pointer_ir_result.stdout)
        self.assertIn("store i8", pointer_ir_result.stdout)
        self.assertIn("store i32", pointer_ir_result.stdout)
        self.assertIn("udiv i8", pointer_ir_result.stdout)
        self.assertIn("icmp ugt i8", pointer_ir_result.stdout)
        self.assertIn("icmp ult i8", pointer_ir_result.stdout)
        self.assertEqual(
            pointer_compile_result.returncode,
            0,
            pointer_compile_result.stderr,
        )
        self.assertEqual(pointer_run_result.returncode, 0, pointer_run_result.stderr)
        self.assertEqual(invalid_pointer_result.returncode, 1)
        self.assertIn(
            "indexing requires a pointer and an integer index",
            invalid_pointer_result.stderr,
        )
        self.assertEqual(invalid_u8_index_result.returncode, 1)
        self.assertIn(
            "indexing requires a pointer and an integer index",
            invalid_u8_index_result.stderr,
        )
        self.assertEqual(invalid_dereference_result.returncode, 1)
        self.assertIn(
            "dereference requires a pointer operand",
            invalid_dereference_result.stderr,
        )
        self.assertEqual(invalid_pointer_assignment_result.returncode, 1)
        self.assertIn(
            "pointer assignment type mismatch",
            invalid_pointer_assignment_result.stderr,
        )
        self.assertEqual(
            stdlib_import_result.returncode,
            0,
            stdlib_import_result.stderr,
        )
        self.assertEqual(
            stdlib_compile_result.returncode,
            0,
            stdlib_compile_result.stderr,
        )
        self.assertEqual(stdlib_run_result.returncode, 17, stdlib_run_result.stderr)
        self.assertEqual(invalid_result.returncode, 1)
        self.assertEqual(invalid_result.stderr, "return type mismatch\n")
        self.assertEqual(invalid_result.stdout, "")
        for name, result, expected_error in invalid_results:
            with self.subTest(invalid_program=name):
                self.assertEqual(result.returncode, 1, expected_error)
                self.assertEqual(result.stderr, expected_error)
                self.assertEqual(result.stdout, "")
        for result in syntax_results:
            self.assertEqual(result.returncode, 1)
            self.assertRegex(result.stderr, r"^syntax error at token \d+\n$")
            self.assertEqual(result.stdout, "")
