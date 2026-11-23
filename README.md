# Tests

Run the test suite with Python's built-in `unittest` runner:

```powershell
uv run python -m unittest discover -s tests -v
```

Add new test modules under `tests/` with names starting with `test_`.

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

Classes support single inheritance (`: Base`), generic parameters (`<T>`),
and per-member visibility: `pub`/`public`, `priv`/`private`,
`prot`/`protected` (default `pub`). Any statement may carry Rust-style
attributes: `@derive(Debug, Clone)` or `@inline`.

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