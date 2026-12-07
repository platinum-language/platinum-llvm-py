# Docs

- [docs/syntax.ebnf](docs/syntax.ebnf) — full EBNF grammar for the language.
- [docs/language-guide.md](docs/language-guide.md) — практическое руководство по синтаксису, правилам, стандартной библиотеке и запуску программ.
- [docs/bootstrap.md](docs/bootstrap.md) — current self-hosting blockers and the stage0/stage1 gate.
- [docs/roadmap.md](docs/roadmap.md) — full project roadmap from Stage0 through self-hosting and release readiness.
- [docs/ffi.md](docs/ffi.md) — C ABI calls to shared and static foreign libraries.
- [docs/editor-extension.md](docs/editor-extension.md) — guide for building an editor extension
  (syntax highlighting, snippets, completion, and LSP).
- [Platinum VS Code extension](https://github.com/platinum-language/vscode-platinum) —
  separate repository connected here as a submodule.

# Examples

See [examples/README.md](examples/README.md) for the language showcase,
diagnostic sample, and C FFI example.

# Tests

Run the test suite with Python's built-in `unittest` runner:

```powershell
uv run python -m unittest discover -s tests -v
```

Add new test modules under `tests/` with names starting with `test_`.

# Running a program

Run a Platinum source file through the host JIT:

```powershell
uv run platinum run examples/hello.pl
```

The command resolves imports relative to the source file's directory by
default. Pass `--project-root .` when the project root is a different
directory. The integer returned by `main` becomes the process exit code.
For a `main(argc: i32, argv: **u8)` entry point, pass program arguments with
repeatable `--program-arg` options; the source path is supplied as `argv[0]`.
Native execution receives its arguments from the operating system.

Conditional compilation uses `@cfg` attributes. Host OS and architecture flags
are available by default; add feature flags with repeatable `--cfg` options:

```platinum
@cfg(all(windows, feature = "native"))
func platform_value() -> i32 { return 1; }
```

```powershell
uv run platinum run examples/hello.pl --cfg feature=native
uv run platinum compile examples/hello.pl --cfg target_os=linux
```

Conditions support names, key/value strings, and nested `all(...)`, `any(...)`,
and `not(...)`. Inactive imports and declarations are removed before module
loading and semantic analysis.

`std::io::read_file`, `write_file`, `byte_length`, `slice`, and `concat`
provide file access and byte-oriented string operations; `eprint` and
`eprintln` write diagnostics to stderr. String indexing and slice offsets count
bytes, not Unicode code points. File contents use NUL-terminated strings, so
`read_file` reports an error for embedded NUL bytes.

`std::path` provides platform-native `join`, `parent`, `filename`, and `exists`
operations, plus `module_file` for converting `std::io` into
`std/io.pl` (or the current platform's equivalent). Module names must be
identifier segments separated by `::`.

# Compiling a program

Compile a Platinum file to a native executable (on Windows, the default output
is `main.exe`):

```powershell
uv run platinum compile examples/hello.pl
```

Choose another output format and path with `--emit` and `-o`:

```powershell
uv run platinum compile examples/hello.pl --emit llvm-ir -o main.ll
uv run platinum compile examples/hello.pl --emit object -o main.obj
uv run platinum compile examples/hello.pl --emit exe -o main.exe
```

The `exe` format requires `clang` on `PATH` and either a `main() -> i32` or
`main(argc: i32, argv: **u8) -> i32` entry point. The `argv` entries are
NUL-terminated C strings, and `argc` includes the executable path. The native
runtime provides standard I/O, stderr output, file reading/writing, `$print`,
and `List`/`Map`.
`std::string` indexing returns a `u8` byte; `std::io::byte_length` and
`std::io::slice` also use byte offsets.
External C ABI functions can use `@link` metadata or the `--link-lib`,
`--link-static`, and `--library-path` options; see [docs/ffi.md](docs/ffi.md).
The `llvm-ir` and `object` formats do not link libraries or a runtime.

# Debug mode

Run the demo with a full pipeline report:

```powershell
uv run platinum --debug
```

Analyze a specific source file:

```powershell
uv run platinum --debug --file path/to/file.pl
```

Disable selected sections:

```powershell
uv run platinum --debug --no-tokens
uv run platinum --debug --no-ast
uv run platinum --debug --no-lexer --no-semantic
uv run platinum --debug --no-files --no-summary
```

Available section flags:

- `--no-files`
- `--no-lexer`
- `--no-tokens`
- `--no-parser`
- `--no-ast`
- `--no-semantic`
- `--no-summary`

Write the same debug output to a log file:

```powershell
uv run platinum --debug --log
uv run platinum --debug --log .debug/custom.log
```

Debug mode reports:

- project file/source counts
- source path, bytes, and character count
- lexer token stream, EOF count, timing, and lexical errors
- parser AST, timing, and parse errors
- semantic diagnostics, timing, and success status
- total pipeline timing and per-phase summary

# Diagnostics

The compiler uses one `Diagnostic` model across lexer, parser, project loading,
semantic analysis, IR lowering, LLVM, native linking, and JIT execution. When a
source span is available, the CLI prints the file location, source line, and
caret range; diagnostics can also include labels, notes, and help text.

Control ANSI output with `--color auto|always|never` on the normal, `run`, and
`compile` commands. `auto` is the default and respects `NO_COLOR` and
non-interactive output:

```powershell
uv run platinum run examples/hello.pl --color never
uv run platinum compile examples/hello.pl --color always
```

Current diagnostic codes are grouped by compiler phase: `E0001` lexer,
`E0002` parser, `E0003` project/input, `E1000` semantic analysis, `E2000` IR
lowering, `E3000` LLVM backend, `E4000` native linker, and `E5000` JIT.
`SemanticDiagnostic` remains an alias for the shared `Diagnostic` type for
compatibility with existing callers.

To see semantic errors with source snippets and carets, run the intentionally
invalid [examples/diagnostics_error.pl](examples/diagnostics_error.pl):

```powershell
uv run platinum run examples/diagnostics_error.pl --color never
```

It should exit with status 1 and report the incompatible string initializer
and the unknown name.

# Feature showcase

See [examples/demo.pl](examples/demo.pl) for a broad syntax and
language-feature showcase. It is parsed by `test_parse_example_file`; some
features shown there are not yet supported by the LLVM backend.

# Lexer

The lexer emits whitespace and comments as tokens, followed by one `EOF` token.
It recognizes `#` line comments and `#* ... *#` block comments. Strings use
double quotes; character literals use single quotes and contain exactly one
Unicode character. Byte literals use the `b'X'` form, produce `u8`, and must
contain one ASCII character or one escape that fits in a byte; for example,
`b'A'`, `b'\\'`, and `b'\xFF'`. Character and string literals decode `\`,
`\'`, `\"`, `\n`, `\r`, `\t`, `\0`, `\xNN`, and `\u{...}` escapes. Their token
values contain the decoded contents without the surrounding quotes.

Numeric literals support decimal integers and floats, exponent notation,
underscores between digits, `0x` hexadecimal, `0b` binary, and `0o` octal
integers. Integer suffixes such as `u32` and `isize`, and float suffixes such
as `f64`, are included in the token value. Lexical errors are returned in
`LexerResult.error` and a structured `E0001` diagnostic.

# Parser

The parser builds an AST (`ModuleStatement` at the top) from the token
stream, skipping whitespace and comment tokens. Statements require a
trailing `;` where applicable (`let`/`const`/`mut` declarations, expression
statements, `return`/`break`/`continue`).

Expression precedence, from lowest to highest: assignment (`=`, `+=`, `-=`,
`*=`, `/=`, `%=`, `&=`, `|=`, `^=`, `<<=`, `>>=`, `>>>=`, right-associative),
ternary `?:`, `||`, `&&`, `|`, `^`, `&`, `==`/`!=`, `<`/`>`/`<=`/`>=`,
`<<`/`>>`/`>>>`, `+`/`-`, `*`/`/`/`%`, unary (`-` `+` `!` `~` `*` `&`),
primary (literals, names, calls, parentheses).

Identifiers and `::`-paths parse to `NameExpression`; assignments parse to
`AssignmentExpression`; parse errors are returned in `ParserResult.error` and
`ParserResult.diagnostic` (`E0002`, or the original `E0001` for lexer errors).

Top-level declarations: `import path::to::mod [as alias];`,
`from path::to::mod import name1, name2;`, `func Name<T>(params) -> type { ... }`,
`class Name<T> : Base { ... }`, `struct Name { field: Type, ... }`,
`enum Name<T> { Variant, Variant(T, ...), Variant = expr }`,
`interface Name { func sig(...); ... }`, and `type Name = Some::Type;`.
Function parameter lists are optional; for example, `func main -> i32 { ... }`
is valid.

Classes support multiple inheritance (`: Base1, Base2`), generic parameters (`<T>`),
and per-member visibility: `pub`/`public`, `priv`/`private`,
`prot`/`protected` (default `pub`). Any statement may carry attributes:
`@tag(example)`, `@inline`, or `@export`. `@cfg(...)` conditionally removes a
statement, class member, or import before module loading and semantic analysis;
its options are supplied by the host target and repeatable CLI `--cfg` values.

Functions are first-class values: `let f = func(x: i32) -> i32 { return x + 1; };`
parses to a `LambdaExpression`, and can be passed as an argument or returned.
`func(i32, i32) -> i32` is also a valid type annotation (`FuncType`).

Types support generics (`Vec<i32>`, `Map<std::string, Vec<i32>>`, arbitrarily
nested), tuple types (`(i32, f64, bool)` — a tuple *type*, not a
Python-style tuple value), array/slice types (`[u8]`, `[u8; 256]`), built-in
pointer and reference types (`*T`, `&T`), **union types** (`i32 | f64 | null`),
and **enum subset types** (`Color::{Red, Green}` — only some variants of an
enum). Subsets and unions compose: `Color::{Red, Green} | Figure::Unit`.

`if`/`else` branches and loop bodies may be a block `{ ... }` **or** a single
statement: `if x > 0 return 1; else return 0;`

Loops accept labels: `'outer while ... { break 'outer; }` —
`break`/`continue` take an optional `'label`. Inside function bodies you can
also use `do { ... } while condition;`.

# Semantic analysis

After parsing, use `SemanticAnalyzer` to collect scope and type diagnostics:

```python
from platinum.lexer import Source
from platinum.parser import Parser
from platinum.semantic import SemanticAnalyzer

source = Source("<module>", "func main -> i32 { return 0; }")
parser_result = Parser(source, module=True).parse()

if parser_result.error is None:
    result = SemanticAnalyzer().analyze(parser_result.node)
    print(result.ok)
    for diagnostic in result.errors:
        print(diagnostic)
```

The semantic core now checks:

- duplicate module/type/variable/enum/interface declarations
- lexical scopes and undefined names
- built-in and user-facing AST types
- variable initializer compatibility
- assignment compatibility
- binary/unary/ternary expression types
- function call arity and argument types
- lambda function types
- pointer dereference
- array indexes
- struct fields and member/index expressions
- generic function type parameters and generic arity checks
- enum discriminants and enum-subset types
- class inheritance cycle/duplicate-base checks
- interface implementation and method signature checks
- private/protected member access checks
- non-void return completeness heuristic
- function, lambda, loop, break/continue and return context

AST nodes and diagnostics carry 1-based `line`/`column` and `end_line`/`end_column`
source spans when produced by the parser.

# Multi-file projects

`ProjectLoader` loads `.pl` files from a project root, resolves imports,
and analyzes modules in dependency order:

```python
from platinum import ProjectLoader

result = ProjectLoader("path/to/project").load("main.pl")
print(result.ok)
for diagnostic in result.errors:
    print(diagnostic)
```

Import path `a::b` resolves to `a/b.pl` under the project root. Only
`pub` top-level declarations are exported to importing modules. Project-local
modules take precedence over the bundled standard library.

# Bundled standard library

The package includes `std`, `std::io`, `std::path`, and
`std::collections`. For example:

```platinum
import std;
import std::io as io;
from std::collections import List, Map;

func main -> i32 {
    std::print("hello");
    mut items: List<i32> = null;
    items = items.push(40);
    items = items.push(2);
    io::println(items.len());
    mut lookup: Map<std::string, i32> = null;
    lookup = lookup.put("answer", items.get(1));
    io::println(lookup.get("answer"));
    return 0;
}
```

The source `std` module exports `string`, an alias for the built-in
`std::string` value type. Public I/O and collection APIs are written in
Platinum; private runtime functions provide host and native I/O, allocation,
and collection storage. `platinum run` / `run_module` provide host-JIT
callbacks for those runtime primitives, while `platinum compile --emit exe`
links their native implementations. `null` is an empty collection handle.
`push` and `put` mutate existing collections and return the handle.
When starting from `null`, assign that result to retain the newly allocated
collection. Lists support length, indexed read/write, and pop. Maps support
length, lookup, membership, and removal. An invalid list index or missing map
key is reported as a `JitError` in the host JIT and exits a native executable
with a runtime error.

Class methods automatically bind the receiver as `self`; it does not need to
be declared as a parameter:

```platinum
class Counter {
    pub let value: i32;
    pub func plus(amount: i32) -> i32 {
        return self.value + amount;
    }
}
```

Calling `counter.plus(2)` binds `counter` as `self`. A first parameter written
explicitly as `self: Counter` remains supported for compatibility and is not
passed at the call site. Generic methods are specialized using the receiver's
type arguments.

The host callbacks support strings, booleans, chars, integers, `f32`/`f64`,
pointers, and unit enums. `std::print` and `std::io::print` write without a
newline; `std::io::println` adds one. `format` replaces the first `{}` in its
template, or appends the value if there is no placeholder. `read_line` removes
the line ending. The host JIT owns its collection storage; `emit_object` does
not link either runtime. Native collection storage is process-lifetime and
supports the scalar and pointer element types accepted by the LLVM backend.

```python
from platinum import ProjectLoader, lower_project, run_module

project = ProjectLoader("path/to/project").load("main.pl")
if not project.ok:
    raise RuntimeError("\n".join(str(error) for error in project.errors))
run_module(lower_project(project))
```

`run_module` executes through MCJIT, provides host callbacks for the standard
runtime, and can load shared C ABI libraries using `libraries` and
`library_paths`. See [docs/ffi.md](docs/ffi.md) for the declaration and CLI
forms. `emit_object` still only emits object bytes; native library linking is
performed by `platinum compile --emit exe`.

# Built-in debug printer and macros

`$name(args...)` parses to `MacroInvocationExpression`. Known built-in macros
are expanded into `expansion` immediately, while unknown macros remain as
unexpanded wrappers for semantic diagnostics.

The built-in debug printer is currently `$print(...)`:

```platinum
func main() -> i32 {
    $print("hello", 42);
    return 0;
}
```

It expands to `debug::print(...)` and is typed as `void`. IR lowering turns it
into typed runtime calls; `run_module` and native executables print a
space-separated line, matching `platinum.macros.DEBUG_PRINTER`. Later this can
be replaced by a print written in Platinum without changing the `$print`
syntax.

User macros support fixed and variadic captures:

```platinum
macro pair($a:expr, $b:expr) {
    $print($a, $b);
}

macro log($($v:expr),*) {
    $print($($v),*);
}

func main() -> i32 {
    $pair(1, 2);
    $log(1, "x", true);
    return 0;
}
```

A variadic `$(...),*` capture accepts any number of arguments, including zero
for `*` and one or more for `+".

Macros can be imported like other public items:

```platinum
from lib import log;
from lib import log as lg;

$log(1, 2);
$lg(3);
```

`ProjectLoader` collects `macro` declarations from imported modules and binds
them under the imported name or alias before parsing the importing module.

# Float types

The source language recognizes `f8`, `f16`, `f32`, and `f64`. Suffixes are
strict: `1.0f16` has type `f16` and is not assignable to `f8`. The current LLVM
backend emits `f16`, `f32`, and `f64`; `f8` is accepted by the front end but
rejected during LLVM emission.

# LLVM backend

The experimental LLVM backend verifies generated LLVM IR and can emit a native
object file. Its current lowering subset includes scalar operations, direct and
indirect calls, generic function monomorphization, non-capturing function
values, struct and enum construction, field and array/slice/tuple reads,
fixed-array and slice index assignments, unions, and control flow.

```python
from platinum import emit_llvm_ir, emit_object, lower_module
from platinum.lexer import Source
from platinum.parser import Parser

source = Source("<example>", "func main -> i32 { return 0; }")
parsed = Parser(source, module=True).parse()
if parsed.error is not None:
    raise SyntaxError(parsed.error)

ir_module = lower_module(parsed.node)
llvm_ir = emit_llvm_ir(ir_module)  # LLVM verifier runs before this returns.
object_bytes = emit_object(ir_module)  # Native object bytes; linking is separate.
```

For a project with imported non-generic functions, use `lower_project(project_result)`;
the entry module keeps its source function names and dependency functions are
module-qualified in IR. Generic functions are instantiated for concrete call
argument types. Calls to class methods are lowered directly, including methods
of opaque generic classes.

`verify_llvm_ir(text)` verifies LLVM text supplied directly. Unsupported
language constructs or types raise `IrLoweringError` or `LLVMBackendError`
rather than being silently omitted. Remaining limitations include `f8`,
generic composite layouts, tuple literals, enum payload extraction/matching,
capturing lambdas, inheritance/dynamic dispatch, and global variables. Object-file
emission does not link a runtime; `run_module` supplies host callbacks for the
bundled I/O functions and `$print`.

# Self-hosting readiness

The compiler is **not self-hosted yet**. The `platinum` command currently
starts the Python entry point (`platinum:main`) and depends on Python and
`llvmlite`. Stage0 builds the Platinum Stage1 compiler in `compiler/stage1`;
Stage1 has a restricted AST parser, semantic checks, and a `--emit-llvm` mode
for scalar functions, calls, and `if`/`else`. It is still a limited compiler,
not yet capable of compiling the full language or rebuilding itself. The
concrete blockers and staged acceptance gate are tracked in
[docs/bootstrap.md](docs/bootstrap.md). Parser support alone is not enough:
the compiler's required language subset must also be lowered, linked, and
tested through the native runtime before a stage1 compiler can be built.
