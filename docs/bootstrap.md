# Bootstrap readiness

## Verified status

Platinum is not self-hosted. The installed `platinum` command resolves to the
Python function `platinum:main`; the package requires Python 3.15 or newer and
`llvmlite`. Platinum sources are organized under `compiler/stage1/`,
`examples/`, and the bundled `std` modules. Stage1 currently contains a lexer
and limited syntax checker, not a complete compiler: it does not build an AST,
perform semantic analysis, or emit code.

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

- `std::io::read_file` and `std::io::write_file` provide source-file input and
  output. Native `main(argc: i32, argv: **u8)` receives operating-system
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
  `.pl` paths. `ProjectLoader` and import-path resolution remain in
  Python; stage1 must implement the source reading and module traversal it
  needs using these runtime APIs.
- The stage1 sources in `compiler/stage1` include an executable lexer and a
  syntax-checking parser, both built by stage0. The parser accepts the syntax
  subset used by the stage1 sources and reports the failing token index; it
  does not build an AST. Semantic analysis, structured source locations,
  complete grammar coverage, IR emission, and code generation remain to be
  implemented in Platinum.

The public standard-library API is already wrapped in Platinum, but the
`std::string` representation and `List`/`Map` storage still use built-in/native
runtime support. A later standard-library milestone is to move those
implementations into Platinum while retaining only the minimal native
allocation and operating-system boundary needed by the language.

The planned stage1 route is textual LLVM IR followed by `clang` for native
compilation/linking. The current stage1 prototype cannot emit IR yet. Once the
compiler reaches that stage, the build step will invoke `clang` explicitly, so
Platinum itself will not need a process-launch API. Remaining runtime-facing
work includes any additional diagnostic-formatting primitives required by the
bootstrap tests.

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
