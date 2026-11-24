# Tests

Run the test suite with Python's built-in `unittest` runner:

```powershell
uv run python -m unittest discover -s tests -v
```

Add new test modules under `tests/` with names starting with `test_`.

# Debug mode

Run the demo with a full pipeline report:

```powershell
uv run platinum --debug
```

Analyze a specific source file:

```powershell
uv run platinum --debug --file path/to/file.platinum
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

# Example

See [examples/demo.platinum](examples/demo.platinum) for a program that uses
every supported feature. It is parsed by `test_parse_example_file`, so it
always stays in sync with the parser.

# Lexer

The lexer emits whitespace and comments as tokens, followed by one `EOF` token.
It recognizes `#` line comments and `#* ... *#` block comments. Strings use
double quotes; character literals use single quotes and contain exactly one
Unicode character. Both literal types decode `\`, `\'`, `\"`, `\n`, `\r`,
`\t`, `\0`, `\xNN`, and `\u{...}` escapes. Their token values contain the
decoded contents without the surrounding quotes.

Numeric literals support decimal integers and floats, exponent notation,
underscores between digits, `0x` hexadecimal, `0b` binary, and `0o` octal
integers. Integer suffixes such as `u32` and `isize`, and float suffixes such
as `f64`, are included in the token value. Lexical errors are returned in
`LexerResult.error`.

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
`AssignmentExpression`; parse errors are returned in `ParserResult.error`.

Top-level declarations: `import path::to::mod [as alias];`,
`from path::to::mod import name1, name2;`, `func Name<T>(params) -> type { ... }`,
`class Name<T> : Base { ... }`, `struct Name { field: Type, ... }`,
`enum Name<T> { Variant, Variant(T, ...), Variant = expr }`,
`interface Name { func sig(...); ... }`, and `type Name = Some::Type;`.

Classes support multiple inheritance (`: Base1, Base2`), generic parameters (`<T>`),
and per-member visibility: `pub`/`public`, `priv`/`private`,
`prot`/`protected` (default `pub`). Any statement may carry attributes:
`@tag(example)`, `@inline`, or `@export`.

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

`ProjectLoader` loads `.platinum` files from a project root, resolves imports,
and analyzes modules in dependency order:

```python
from platinum import ProjectLoader

result = ProjectLoader("path/to/project").load("main.platinum")
print(result.ok)
for diagnostic in result.errors:
    print(diagnostic)
```

Import path `a::b` resolves to `a/b.platinum` under the project root. Only
`pub` top-level declarations are exported to importing modules.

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

It expands to `debug::print(...)`, is typed as `void`, and is implemented by
`platinum.macros.DEBUG_PRINTER`. Later this can be replaced by a print written
in Platinum without changing the `$print` syntax.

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

Supported float types include `f8`, `f16`, `f32`, and `f64`. Suffixes are
strict: `1.0f16` has type `f16` and is not assignable to `f8`.