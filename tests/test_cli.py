import os
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from platinum import main


def _build_ffi_library(root: Path, *, static: bool) -> None:
    clang = shutil.which("clang")
    if clang is None:
        raise AssertionError("clang is required to build the C ABI fixture")

    source = root / "ffi_fixture.c"
    source.write_text(
        "#ifdef _WIN32\n"
        "#ifndef PLATINUM_STATIC\n"
        "#define FFI_EXPORT __declspec(dllexport)\n"
        "#else\n"
        "#define FFI_EXPORT\n"
        "#endif\n"
        "#else\n"
        "#define FFI_EXPORT\n"
        "#endif\n"
        "FFI_EXPORT int ffi_fixture_add(int left, int right) "
        "{ return left + right; }\n"
        "FFI_EXPORT _Bool ffi_fixture_invert(_Bool value) "
        "{ return !value; }\n"
        "FFI_EXPORT int ffi_fixture_is_null(void *value) "
        "{ return value == 0; }\n",
        encoding="utf-8",
    )
    if not static:
        if os.name == "nt":
            library = root / "ffi_fixture.dll"
            import_library = root / "ffi_fixture.lib"
            command = [
                clang,
                "-shared",
                "-o",
                str(library),
                str(source),
                f"-Wl,/implib:{import_library}",
            ]
        else:
            library = root / "libffi_fixture.so"
            command = [
                clang,
                "-shared",
                "-fPIC",
                "-o",
                str(library),
                str(source),
            ]
    else:
        archiver = shutil.which("llvm-ar") or shutil.which("ar")
        if archiver is None:
            raise AssertionError("llvm-ar or ar is required for the static C ABI fixture")
        object_file = root / ("ffi_fixture.obj" if os.name == "nt" else "ffi_fixture.o")
        library = root / (
            "ffi_fixture.lib" if os.name == "nt" else "libffi_fixture.a"
        )
        compile_result = subprocess.run(
            [
                clang,
                "-DPLATINUM_STATIC",
                "-c",
                str(source),
                "-o",
                str(object_file),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if compile_result.returncode != 0:
            raise AssertionError(compile_result.stderr or compile_result.stdout)
        command = [archiver, "rcs", str(library), str(object_file)]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(result.stderr or result.stdout)
    if not library.is_file():
        raise AssertionError(f"compiler did not produce '{library}'")


def _run_cli_process(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from platinum import main; sys.exit(main())",
            *arguments,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


class RunCommandTests(unittest.TestCase):
    def invoke(self, arguments: list[str]) -> tuple[int | None, str, str]:
        output = StringIO()
        errors = StringIO()
        with (
            patch("sys.argv", ["platinum", "run", *arguments]),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            status = main()
        return status, output.getvalue(), errors.getvalue()

    def test_runs_source_file_and_returns_main_status(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "main.pl").write_text(
                "import std::io as io; "
                "func main -> i32 { io::println(\"from file\"); return 7; }",
                encoding="utf-8",
            )
            output = StringIO()
            errors = StringIO()

            with (
                patch(
                    "sys.argv",
                    [
                        "platinum",
                        "run",
                        str(root / "main.pl"),
                        "--color",
                        "never",
                    ],
                ),
                redirect_stdout(output),
                redirect_stderr(errors),
            ):
                status = main()

        self.assertEqual(status, 7)
        self.assertEqual(output.getvalue(), "from file\n")
        self.assertEqual(errors.getvalue(), "")

    def test_run_passes_program_arguments_and_file_io(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            input_path = root / "input.txt"
            output_path = root / "output.txt"
            expected = "JIT argv and file I/O: 世界\n".encode("utf-8")
            input_path.write_bytes(expected)
            source.write_text(
                "import std::io as io; "
                "func main(argc: i32, argv: **u8) -> i32 { "
                "if argc != 3 return 1; "
                "io::write_file(argv[2], io::read_file(argv[1])); "
                "return 0; }",
                encoding="utf-8",
            )

            status, output, errors = self.invoke(
                [
                    str(source),
                    "--program-arg",
                    str(input_path),
                    "--program-arg",
                    str(output_path),
                ]
            )

            self.assertEqual(status, 0, errors)
            self.assertEqual(output, "")
            self.assertEqual(errors, "")
            self.assertEqual(output_path.read_bytes(), expected)

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required to build the C ABI fixture",
    )
    def test_runs_external_c_abi_library_with_link_attribute(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _build_ffi_library(root, static=False)
            (root / "ffi_api.pl").write_text(
                '@link("ffi_fixture") @link_name("ffi_fixture_add") '
                "pub func add(left: i32, right: i32) -> i32; "
                "pub func ffi_fixture_invert(value: bool) -> bool; "
                "pub func ffi_fixture_is_null(value: *i32) -> i32;",
                encoding="utf-8",
            )
            source = root / "main.pl"
            source.write_text(
                "import ffi_api as ffi; "
                "func main -> i32 { "
                "if !ffi::ffi_fixture_invert(false) return 1; "
                "return ffi::add(19, 22) + ffi::ffi_fixture_is_null(null); }",
                encoding="utf-8",
            )

            result = _run_cli_process(
                [
                    "run",
                    str(source),
                    "--link-lib",
                    "ffi_fixture",
                    "--library-path",
                    str(root),
                ]
            )

        self.assertEqual(result.returncode, 42, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required to build the C ABI fixture",
    )
    def test_reports_missing_foreign_library_and_symbol(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                '@link("missing_ffi_fixture") '
                "pub func missing_symbol() -> i32; "
                "func main -> i32 { return missing_symbol(); }",
                encoding="utf-8",
            )

            result = _run_cli_process(["run", str(source)])
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn(
                "could not load shared library 'missing_ffi_fixture'",
                result.stderr,
            )

            _build_ffi_library(root, static=False)
            source.write_text(
                '@link("ffi_fixture") pub func missing_symbol() -> i32; '
                "func main -> i32 { return missing_symbol(); }",
                encoding="utf-8",
            )
            result = _run_cli_process(
                ["run", str(source), "--library-path", str(root)]
            )

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("do not export C symbol 'missing_symbol'", result.stderr)

    def test_jit_rejects_static_foreign_libraries(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                '@link("ffi_fixture", "static") '
                "pub func static_value() -> i32; "
                "func main -> i32 { return static_value(); }",
                encoding="utf-8",
            )

            status, output, errors = self.invoke([str(source)])

        self.assertEqual(status, 1)
        self.assertEqual(output, "")
        self.assertIn("cannot be loaded by the JIT", errors)

    def test_reports_semantic_errors_and_returns_failure_status(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "main.pl").write_text(
                "func main -> i32 { return unknown_value; }",
                encoding="utf-8",
            )
            output = StringIO()
            errors = StringIO()

            with (
                patch("sys.argv", ["platinum", "run", str(root / "main.pl")]),
                redirect_stdout(output),
                redirect_stderr(errors),
            ):
                status = main()

        self.assertEqual(status, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("error[E1000]:", errors.getvalue())
        self.assertIn("unknown_value", errors.getvalue())
        self.assertIn("^", errors.getvalue())
        self.assertNotIn("\x1b[", errors.getvalue())

    def test_reports_parse_errors_with_source_and_explicit_color(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                "func main -> i32 { return 1 }",
                encoding="utf-8",
            )
            output = StringIO()
            errors = StringIO()

            with (
                patch(
                    "sys.argv",
                    [
                        "platinum",
                        "run",
                        str(source),
                        "--color",
                        "always",
                    ],
                ),
                redirect_stdout(output),
                redirect_stderr(errors),
            ):
                status = main()

        self.assertEqual(status, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("\x1b[1;31merror[E0002]", errors.getvalue())
        self.assertIn("return 1 }", errors.getvalue())
        self.assertIn("^", errors.getvalue())


class CompileCommandTests(unittest.TestCase):
    def invoke(self, arguments: list[str]) -> tuple[int | None, str, str]:
        output = StringIO()
        errors = StringIO()
        with (
            patch("sys.argv", ["platinum", "compile", *arguments]),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            status = main()
        return status, output.getvalue(), errors.getvalue()

    def test_emits_llvm_ir_and_object_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                "func main -> i32 { return 7; }",
                encoding="utf-8",
            )

            status, _, errors = self.invoke(
                [str(source), "--emit", "llvm-ir"]
            )
            llvm_ir = source.with_suffix(".ll")
            self.assertEqual(status, 0)
            self.assertEqual(errors, "")
            self.assertIn(
                'define i32 @"main"',
                llvm_ir.read_text(encoding="utf-8"),
            )

            status, _, errors = self.invoke(
                [str(source), "--emit", "object"]
            )
            object_path = source.with_suffix(".obj" if os.name == "nt" else ".o")
            object_code = object_path.read_bytes()
            self.assertEqual(status, 0)
            self.assertEqual(errors, "")
            self.assertTrue(object_code)
            if os.name == "nt":
                self.assertEqual(object_code[:2], b"\x64\x86")

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required for native linking",
    )
    def test_links_and_runs_native_runtime(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                "import std::io as io; "
                "from std::collections import List, Map; "
                "func main -> i32 { "
                "mut values: List<i32> = null; "
                "values = values.push(40); "
                "values = values.push(2); "
                "values.set(0, 41); "
                "if values.len() != 2 return 1; "
                "let last: i32 = values.pop(); "
                "if last != 2 return 2; "
                "mut scores: Map<std::string, i32> = null; "
                "scores = scores.put(\"answer\", values.get(0)); "
                "if scores.len() != 1 return 3; "
                "if !scores.contains(\"answer\") return 4; "
                "$print(\"native\", 7, true); "
                "io::println(io::format(\"value: {}\", scores.get(\"answer\"))); "
                "if !scores.remove(\"answer\") return 5; "
                "if scores.len() != 0 return 6; "
                "io::println(io::read_line()); "
                "return 0; }",
                encoding="utf-8",
            )

            status, _, errors = self.invoke([str(source)])

            self.assertEqual(status, 0, errors)
            executable = source.with_suffix(".exe" if os.name == "nt" else "")
            self.assertTrue(executable.is_file())
            result = subprocess.run(
                [str(executable)],
                input="from stdin\r\n",
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "native 7 True\nvalue: 41\nfrom stdin\n")

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required for native linking",
    )
    def test_native_methods_with_collection_and_string_aliases(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                "from std import string as Text; "
                "import std::collections as collections; "
                "import std::io as io; "
                "type Numbers = collections::List<i64>; "
                "func main -> i32 { "
                "mut values: Numbers = null; values = values.push(42); "
                "let text: Text = \"ok\"; "
                "if text[0] != 111u8 return 1; "
                "io::println(values.get(0)); io::println(text); return 0; }",
                encoding="utf-8",
            )

            status, _, errors = self.invoke([str(source)])

            self.assertEqual(status, 0, errors)
            executable = source.with_suffix(".exe" if os.name == "nt" else "")
            result = subprocess.run(
                [str(executable)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "42\nok\n")

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required for native linking",
    )
    def test_native_class_method_with_implicit_self(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            (root / "counter.pl").write_text(
                "pub class Counter { priv let value: i32; "
                "pub func add(amount: i32 = self.value) -> i32 { "
                "return self.value + amount; } }",
                encoding="utf-8",
            )
            source.write_text(
                "import std::io as io; from counter import Counter; "
                "func main -> i32 { "
                "let counter: Counter = Counter(21); "
                "io::println(counter.add()); return 0; }",
                encoding="utf-8",
            )

            status, _, errors = self.invoke([str(source)])

            self.assertEqual(status, 0, errors)
            executable = source.with_suffix(".exe" if os.name == "nt" else "")
            result = subprocess.run(
                [str(executable)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "42\n")

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required for native linking",
    )
    def test_native_path_runtime_helpers(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                "import std::path as path; import std::io as io; "
                "func main -> i32 { "
                "let module_file: std::string = path::module_file(\"std::io\"); "
                "if io::byte_length(path::filename(module_file)) != 5 "
                "return 1; "
                "if path::filename(module_file)[0] != 105u8 return 2; "
                "if io::byte_length(path::parent(module_file)) != 3 return 3; "
                f"if !path::exists({json.dumps(str(source))}) return 4; "
                f"if io::byte_length(path::filename({json.dumps(str(source))})) "
                "!= 7 return 5; "
                "io::println(path::parent(\"folder/file.pl\")); "
                "io::println(path::parent(\"folder/\")); "
                "return 0; }",
                encoding="utf-8",
            )

            status, _, errors = self.invoke([str(source)])

            self.assertEqual(status, 0, errors)
            executable = source.with_suffix(".exe" if os.name == "nt" else "")
            result = subprocess.run(
                [str(executable)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "folder\nfolder\n")

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required for native linking",
    )
    def test_native_main_receives_arguments_and_file_io(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            input_path = root / "input.txt"
            output_path = root / "output.txt"
            executable = root / ("program.exe" if os.name == "nt" else "program")
            expected = "native argv and file I/O: 世界\n".encode("utf-8")
            input_path.write_bytes(expected)
            source.write_text(
                "import std::io as io; "
                "func main(argc: i32, argv: **u8) -> i32 { "
                "if argc != 3 return 1; "
                "let contents: std::string = io::read_file(argv[1]); "
                "if io::byte_length(contents) == 0 return 2; "
                "if contents[0] != 110u8 return 3; "
                "let output: std::string = io::concat("
                "io::slice(contents, 0, io::byte_length(contents)), \"!\"); "
                "io::write_file(argv[2], output); "
                "io::eprintln(\"native diagnostic\"); "
                "return 0; }",
                encoding="utf-8",
            )

            status, _, errors = self.invoke(
                [
                    str(source),
                    "--emit",
                    "exe",
                    "-o",
                    str(executable),
                ]
            )
            self.assertEqual(status, 0, errors)

            result = subprocess.run(
                [str(executable), str(input_path), str(output_path)],
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
            self.assertEqual(result.stdout, b"")
            self.assertEqual(
                result.stderr,
                f"native diagnostic{os.linesep}".encode("ascii"),
            )
            self.assertEqual(output_path.read_bytes(), expected + b"!")

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required for native linking",
    )
    def test_links_and_runs_external_shared_library(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _build_ffi_library(root, static=False)
            (root / "ffi_api.pl").write_text(
                "pub func ffi_fixture_add(left: i32, right: i32) -> i32; "
                "pub func ffi_fixture_is_null(value: *i32) -> i32;",
                encoding="utf-8",
            )
            source = root / "main.pl"
            source.write_text(
                "import ffi_api as ffi; "
                "func main -> i32 { "
                "return ffi::ffi_fixture_add(19, 22) + "
                "ffi::ffi_fixture_is_null(null); }",
                encoding="utf-8",
            )
            executable = root / ("program.exe" if os.name == "nt" else "program")

            status, _, errors = self.invoke(
                [
                    str(source),
                    "--emit",
                    "exe",
                    "-o",
                    str(executable),
                    "--link-lib",
                    "ffi_fixture",
                    "--library-path",
                    str(root),
                ]
            )
            self.assertEqual(status, 0, errors)

            environment = os.environ.copy()
            if os.name == "nt":
                environment["PATH"] = (
                    str(root) + os.pathsep + environment.get("PATH", "")
                )
            result = subprocess.run(
                [str(executable)],
                capture_output=True,
                text=True,
                env=environment,
                check=False,
            )

        self.assertEqual(result.returncode, 42, result.stderr)

    @unittest.skipUnless(
        shutil.which("clang")
        and (shutil.which("llvm-ar") or shutil.which("ar")),
        "clang and an archiver are required for native linking",
    )
    def test_links_and_runs_external_static_library(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _build_ffi_library(root, static=True)
            source = root / "main.pl"
            source.write_text(
                '@link("ffi_fixture", "static") '
                "pub func ffi_fixture_add(left: i32, right: i32) -> i32; "
                "func main -> i32 { return ffi_fixture_add(20, 22); }",
                encoding="utf-8",
            )
            executable = root / ("program.exe" if os.name == "nt" else "program")

            status, _, errors = self.invoke(
                [
                    str(source),
                    "--emit",
                    "exe",
                    "-o",
                    str(executable),
                    "--link-static",
                    "ffi_fixture",
                    "--library-path",
                    str(root),
                ]
            )
            self.assertEqual(status, 0, errors)
            result = subprocess.run(
                [str(executable)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 42, result.stderr)

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required for native linking",
    )
    def test_rejects_library_configured_as_shared_and_static(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                "func main -> i32 { return 0; }",
                encoding="utf-8",
            )

            status, _, errors = self.invoke(
                [
                    str(source),
                    "--emit",
                    "exe",
                    "-o",
                    str(root / "program"),
                    "--link-lib",
                    "ffi_fixture",
                    "--link-static",
                    "ffi_fixture",
                ]
            )

        self.assertNotEqual(status, 0)
        self.assertIn("configured as both shared and static", errors)

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required for native linking",
    )
    def test_reports_unsupported_external_function(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                "pub func native_value() -> i32; "
                "func main -> i32 { return native_value(); }",
                encoding="utf-8",
            )

            status, output, errors = self.invoke([str(source)])

            self.assertEqual(status, 1)
            self.assertEqual(output, "")
            self.assertIn("no native runtime implementation", errors)
            self.assertIn("error[E4000]", errors)
            self.assertFalse(source.with_suffix(".exe").exists())

    @unittest.skipUnless(
        shutil.which("clang"),
        "clang is required for native linking",
    )
    def test_native_runtime_errors_exit_with_diagnostic(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.pl"
            source.write_text(
                "from std::collections import List; "
                "func main -> i32 { "
                "let values: List<i32> = null; "
                "return values.get(0); }",
                encoding="utf-8",
            )

            status, _, errors = self.invoke([str(source)])

            self.assertEqual(status, 0, errors)
            executable = source.with_suffix(".exe" if os.name == "nt" else "")
            result = subprocess.run(
                [str(executable)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(result.returncode, 1)
        self.assertIn("List index out of range", result.stderr)


if __name__ == "__main__":
    unittest.main()
