# Bootstrap readiness

## Verified status

Platinum is not self-hosted. The installed `platinum` command resolves to the
Python function `platinum:main`; the package requires Python 3.15 or newer and
`llvmlite`. Platinum sources are organized under `compiler/stage1/`,
`examples/`, and the bundled `std` modules. Stage1 now includes a restricted
AST parser, semantic checks, and textual LLVM IR emission, but it does not yet
compile the full language or rebuild itself.

## Compiler source matrix

This matrix records the seven checked-in Stage1 compiler sources. Status values
describe the current emission slice, not broad parser acceptance.

| Source | Required dependencies | Lexer/parser | Semantic/IR | LLVM/runtime status | Regression coverage |
|---|---|---|---|---|---|
| `lexer.pl` | `std::io`, `std::collections::List`, pointer/byte operations | Supported | Supported for scalar/pointer subset | Native IR and runtime execution covered | `test_bootstrap.Stage1FrontendTests.test_stage0_builds_and_runs_the_platinum_stage1_lexer` |
| `parser.pl` | `std::io`, `std::collections::List`, attributes, structs/enums/classes/macros | Broad syntax coverage | Struct/enum/class/macro declarations remain unlowered | Parser fixture only; aggregate emission is a blocker | `test_bootstrap.Stage1FrontendTests.test_stage1_parser_accepts_its_own_sources_and_rejects_bad_syntax` |
| `llvm_parser.pl` | `std::io`, `std::collections::List`, `ast.pl`, enums, pointer handles | Supported frontend subset | AST and scalar/control-flow lowering supported | Emits and verifies scalar fixtures; aggregate AST operations remain blocked | `test_bootstrap.Stage1FrontendTests.test_stage1_emits_and_type_checks_scalar_llvm_programs` |
| `semantic.pl` | `std::io`, `std::collections::List`, `ast.pl`, parallel tables, structs/enums | Supported frontend subset | Implemented for the scalar/pointer AST slice | Native execution is covered only by integration fixtures | `test_bootstrap.Stage1FrontendTests.test_stage1_emits_and_type_checks_scalar_llvm_programs` |
| `emitter.pl` | `std::io`, `std::collections::List`, `ast.pl`, `semantic.pl`, class state, macro | Supported frontend subset | Scalar/pointer/control-flow lowering implemented | Textual LLVM, LLVM verification, and clang/native integration covered | `test_bootstrap.Stage1FrontendTests.test_stage1_emits_and_type_checks_scalar_llvm_programs` |
| `ast.pl` | `std::io`, `std::collections::List`, enums, structs, typed ID wrappers | Struct/enum declarations and methods are not yet in Stage1 lowering | Parallel primitive/string tables are the chosen representation | Aggregate layouts are blocked; table accessors are the implemented runtime model | `test_bootstrap.Stage1FrontendTests.test_stage1_parser_accepts_its_own_sources_and_rejects_bad_syntax` |
| `main.pl` | `std::io`, `std::collections::List`, `std::path`, all Stage1 sibling modules | Module/import parser coverage is broader than emitter support | Function-only module flattening and scalar/pointer aliases are supported | Native driver and composite module/type graph remain blocked | `test_bootstrap`, project import, and CLI integration tests |

The import graph is acyclic in the current source tree:

```text
main.pl
  -> lexer.pl
  -> parser.pl
  -> llvm_parser.pl
  -> semantic.pl
  -> emitter.pl
  -> ast.pl
  -> std::collections::List
  -> std::io
  -> std::path

lexer.pl -> std::io -> std::collections::List
parser.pl -> std::io -> std::collections::List
llvm_parser.pl -> std::io -> std::collections::List -> ast.pl
semantic.pl -> std::io -> std::collections::List -> ast.pl
emitter.pl -> std::io -> std::collections::List -> ast.pl -> semantic.pl
ast.pl -> std::io -> std::collections::List
```

Local modules resolve under `stage1::*`; `std::*` modules resolve through the
bundled standard-library tree. Current module loading supports function and
scalar/pointer type-alias imports, but not composite or generic type declarations.

| Construct/import category | Parse | Semantic | IR lowering | LLVM/runtime | Classification |
|---|---|---|---|---|---|
| Functions, parameters, returns | Covered | Covered for scalar/pointer slice | Covered | Verified and native-tested | Stage1 self-host subset |
| `let`, `const`, `mut` locals | Covered | Initialization and mutation covered | Covered | Verified and native-tested | Stage1 self-host subset |
| `if`, `while`, `for`, `loop`, `do while`, labeled break/continue | Covered | Covered | Covered | Verified and native-tested | Stage1 self-host subset |
| Integer/boolean literals and scalar operators | Covered | Covered | Covered | Verified and native-tested | Stage1 self-host subset |
| Pointer types, dereference, indexing, and writes | Covered | Covered for supported widths | Covered | Verified and native-tested | Stage1 self-host subset |
| `std::string` and byte operations | Lexer/parser has string literals | Partial; backend string representation is runtime-backed | Partial | I/O and byte operations are native-tested | Stage1 blocker only for compiler-used operations |
| `std::collections::List<T>` and methods | Generic syntax parses | Generic declarations/imports are not represented | Not lowered | Runtime collection callbacks exist | Direct BOOT-04/BOOT-05 blocker |
| Struct and enum declarations | Parsed in `parser.pl` | AST declarations not emitted/checked by Stage1 backend | Not lowered | Aggregate layout is unsupported | Direct BOOT-05 blocker |
| Class declarations and methods | Parsed | Not represented in Stage1 AST/semantic model | Not lowered | Direct calls exist in Stage0, but Stage1 compiler support is missing | Direct BOOT-05/BOOT-06 blocker |
| Attributes and macros | Parsed broadly | Not modeled by Stage1 semantic analysis | Not lowered | Macro expansion is not in Stage1 emission | Direct BOOT-06 blocker |
| Function values and indirect calls | Parsed | Partial Stage0 support; no complete Stage1 subset | Partial or unsupported | Not part of verified Stage1 compiler integration | Direct BOOT-06/BOOT-07 blocker |
| Tuple literals/types | Grammar coverage exists for types | Type literals are not Stage1-supported | Not lowered | Not runtime-integrated | Deferred unless compiler audit identifies a use |
| Enum payload matching | Parsed/declared in Stage0 | Not represented by Stage1 | Not lowered | Unsupported | Deferred language parity |
| Capturing lambdas, globals, inheritance, dynamic dispatch | Parsed or implemented partially in Stage0 | Not represented by Stage1 compiler subset | Not lowered | Unsupported by Stage1 | Deferred language parity |
| `std::io` file/error operations | Imports and calls parse | Import resolution is function-only | Supported functions in Stage0/runtime; Stage1 emission incomplete | Native/runtime parity is partial | Direct BOOT-08 blocker |
| `std::path` operations | Imports parse | Function-only resolution exists | Supported by Stage0/native runtime | Stage1 integration must be tested | Direct BOOT-08 blocker |

The Stage1 AST representation is intentionally not LLVM aggregate-based:
AST nodes are addressed by nominal IDs backed by parallel indexed tables.
Strings, enum tags, and scalar indices use separate tables; each table reserves
index zero for a typed "none" sentinel. This keeps raw indices out of compiler
logic and avoids a premature generic struct-layout implementation.

The remaining direct self-hosting blockers are aggregate layouts and generic
collection operations, composite/generic type imports, the compiler-used
frontend declarations and methods, and the Stage1 native driver. Class
inheritance, payload enums, tuple literals, capturing lambdas, globals, `f8`,
and cross-target selection are not blockers unless a later compiler-source audit
adds a dependency on them.

## Verified baseline

The clean baseline command is:

```powershell
uv run python -m unittest discover -s tests -v
```

The current baseline passes 989 tests. Syntax-only examples and parser fixtures
are not counted as backend support unless a test also verifies semantic
analysis, LLVM, native execution, or runtime behavior.

The LLVM backend can emit native executables for its supported subset, but the
README documents unfinished lowering for `f8`, generic composite layouts,
tuple literals, enum payload extraction/matching, capturing lambdas, class
inheritance/dynamic dispatch, and globals. Direct class method calls, including
methods on opaque generic handles, are supported. Self-hosting does not require
implementing every language feature first; it does require identifying the
subset the compiler itself needs and ensuring that subset works end to end.

## Stage1 subset audit

The current end-to-end path covers functions and generic-function
monomorphization, local variables, control flow, non-capturing function values,
non-generic structs, unit enums, scalar operations, arrays/slices, and
list/map-backed runtime collections. The new C ABI path covers integer and
floating scalars, `bool`, opaque pointers, shared libraries for JIT/native
execution, and static libraries for native executables.

The first self-host compiler can defer class inheritance/dynamic dispatch,
generic composite layouts, tuple value literals (the grammar currently has
tuple types but no tuple literal), enum payload extraction/matching, capturing
lambdas, globals, and `f8`. These are real end-to-end gaps, but are not
prerequisites unless the compiler source itself uses them.

The first runtime foundation is now in place:

- `std::io::read_file`, `read_file_path`, and `write_file` provide source-file
  input and output for C-string and Platinum-string paths. Native
  `main(argc: i32, argv: **u8)` receives operating-system
  arguments; `platinum run` forwards repeatable `--program-arg` values through
  the JIT. `std::path` provides path manipulation; process launching is not
  implemented.
- `std::io::eprint` and `eprintln` provide stderr output; stage1 still needs to
  implement its own structured diagnostic messages and source locations.
- `std::string` supports byte indexing and the runtime provides byte length,
  slicing, and concatenation. These operations work on UTF-8 bytes, not
  Unicode code points. The C ABI still excludes `std::string`; file I/O is
  provided by the built-in runtime instead.
- Native collections store the scalar and pointer types supported by the
  backend, not arbitrary struct values. A first compiler can represent its
  syntax tree with indexed primitive/pointer lists rather than generic
  composite layouts.
- `std::path` now provides platform-native path joining, parent/filename
  extraction, existence checks, and conversion from `::` module names to
  `.pl` paths. Stage1 recursively loads local `import` and
  `from ... import ...` modules and flattens their tokens before compilation.
  This initial loader supports function-only modules, validates requested
  imports against public functions, supports `from` aliases and module
  aliases, and restricts calls to local or imported functions. Module imports
  require an explicit alias. Local modules resolve from the entry source
  directory and its parent; `std::*` resolves from the bundled
  `platinum/stdlib` tree found among the entry file's ancestors. Imported
  functions and their internal calls receive deterministic module-local
  symbols; private/unselected functions remain in the emitted program, while
  duplicate imported bindings are diagnosed.
- Stage0 builds the Stage1 executable from `compiler/stage1/main.pl`. Its
  `--parse` mode remains a broad syntax checker that reports the failing token
  index. Its `--emit-llvm` mode implements the first compiler slice: `i32`,
  `u32`, `u8`, `i64`, target-sized `usize`/`isize` (`i32` on 32-bit and `i64` on
  64-bit), `bool`, and `void` functions, parameters, `return;`, `let`/`const` immutable
  locals, and
  `mut` mutable locals, including explicitly typed declarations without an
  initializer. Semantic analysis rejects reads before assignment, merges
  initialization across continuing `if`/`else` paths, and does not assume a
  loop runs.
  It also supports decimal, hexadecimal, binary, and octal integer literals
  with digit separators and contextual typing, boolean literals, unsigned
  `u8`/`u32`/`usize` comparisons, division, and right shifts, plus integer
  arithmetic, bitwise and shift operators (including compound assignments),
  direct calls, nested `if`/`else` branches, and `while`, C-style `for`,
  `loop`, and `do`/`while` loops. `break` and `continue` support optional
  labels, including targets in enclosing loops. It type-checks
  names, calls, conditions, and returns before emitting textual LLVM IR. The
  `usize` width follows the native target the Stage1 executable was built for;
  Stage1 does not yet provide cross-target selection. The
  Stage1 implementation is split into `ast.pl`, `llvm_parser.pl`, `semantic.pl`,
  `emitter.pl`, and the CLI/orchestration in `main.pl`. The AST uses typed ID
  wrappers and enum expression/statement tags over parallel primitive/string
  lists; raw indices are confined to table accessors. The emitter state is a
  Platinum class and emission helpers use Platinum attributes and a user macro.
  `u8` and opaque pointer types such as `*u8`/`**u8` are supported in function
  signatures and map to LLVM `i8`/`ptr`; `u8` arithmetic wraps at 8 bits.
  Pointer indexing for reads and writes accepts `i32`, `i64`, `u32`, `usize`,
  or `isize` indexes; unary pointer dereferencing is supported. Aggregate
  layouts are not.
  Structured source locations,
  imported aggregate/generic types, and full grammar coverage also remain
  unsupported in this Stage1 emission mode.

The public standard-library API is already wrapped in Platinum, but the
`std::string` representation and `List`/`Map` storage still use built-in/native
runtime support. A later standard-library milestone is to move those
implementations into Platinum while retaining only the minimal native
allocation and operating-system boundary needed by the language.

The Stage1 route is textual LLVM IR followed by `clang` for native
compilation/linking. `--emit-llvm <source>` writes IR to stdout; Stage1 does not
launch `clang` itself:

```powershell
platinum-stage1 --emit-llvm program.pl > program.ll
clang program.ll -o program
```

The current implementation is only the scalar/conditional slice described
above. The module loader resolves local function imports and bundled `std`
function modules, including public visibility, aliases, and module-qualified
calls. Named imports of aliases to supported scalar or pointer types are
transparent and rewrite to their underlying type. Composite/generic type
imports, structured diagnostics, aggregate layouts, and the rest of the
compiler-used language still need to be added before self-hosting.

## Compiler source dependency audit

The checked-in Stage1 compiler is split across seven Platinum source files.
Those files import `std::io`, `std::collections::List`, and six sibling
`stage1::*` modules. The compiler source itself uses:

- generic `List<T>` values and collection methods;
- enums and structs in the AST and semantic model, plus a class for emitter
  state;
- a user macro and attributes;
- pointer types and pointer indexing for process arguments and source bytes;
- string operations, file input, formatted output, and standard error;
- functions, local mutation, conditionals, all supported loop forms, and
  labeled loop control.

The syntax-only Stage1 mode accepting these files is not evidence that the
emission frontend can compile them. Stage1 can now load function-only local
modules, bundled standard-library function modules, and scalar/pointer type
aliases, including alias chains that resolve to those types, but it cannot yet
represent the compiler's aggregate layouts or import composite/generic type
declarations such as `List`. The existing compiler source
therefore cannot yet be used as Stage1 input. These are direct self-hosting
blockers, not hypothetical language completeness work. The implementation
order is broader project/module loading, then the compiler-used types and
operations, then a Platinum driver and Stage2 rebuild.

## Work required

1. **Freeze the compiler subset.** The stage1 backend route is textual LLVM IR
   plus `clang`. List the language constructs, standard-library APIs,
   filesystem access, and diagnostics needed by the compiler. Track
   unsupported constructs used by that source as blockers, rather than
   assuming that parser acceptance means backend support.
2. **Complete that subset end to end.** Implement the needed AST-to-IR
   lowering, LLVM emission, native runtime support, and focused regression
   tests. Keep the existing Python compiler as stage0 during this work.
3. **Write the compiler in Platinum.** Add a compiler source tree and make the
   current stage0 compile it into a runnable stage1 compiler. Stage1 must not
   invoke the Python compiler; any external linker or LLVM tools must be
   explicit, documented, and available to the build.
4. **Build stage2 with stage1.** Have stage1 compile the same compiler source
   again. Exercise both compilers on the demo and a fixed suite covering
   imports, diagnostics, IR/object/executable output, and representative
   language constructs.
5. **Compare stages and make the check repeatable.** Compare stage1 and stage2
   behavior and normalized compiler output (for example, LLVM IR and
   diagnostics); avoid requiring byte-identical executables unless the build
   is made deterministic. Run the existing `unittest` suite and the bootstrap
   suite from a clean output directory.
6. **Gate changes in CI.** Preserve stage0, stage1, and stage2 logs/artifacts
   on failure, and fail the gate if a stage cannot rebuild the compiler or
   produces different tested behavior.

## Acceptance gate

Do not call the project self-hosted until all of these are true:

- Stage0 builds a runnable stage1 from the checked-in Platinum compiler source.
- Stage1 rebuilds that source into stage2 without invoking the Python compiler.
- Stage1 and stage2 pass the same compiler smoke and regression suite.
- The runtime/toolchain dependencies for building and running each stage are
  documented and reproducible from a clean checkout.
