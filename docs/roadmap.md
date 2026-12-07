# Platinum Project Development Roadmap

## Purpose and current status

This roadmap covers the project from the Python-hosted compiler through
Stage1/Stage2 self-hosting and onward to language/backend parity and
reproducible releases. Planned capabilities below are not claims that those
features already work.

Current architecture:

- [x] The user-facing `platinum` command starts the Python implementation and
  depends on Python 3.15+ and `llvmlite`.
- [x] The Python frontend and LLVM backend cover a broad subset, including
  generic functions, non-generic structs, unit enums, arrays/slices, and
  runtime-backed collections. Known backend gaps include `f8`, generic composite layouts,
  tuple literals, enum payload extraction/matching, capturing lambdas,
  inheritance/dynamic dispatch, and globals.
- [x] `compiler/stage1/` contains seven Platinum files for a restricted lexer,
  parser, semantic checker, module loader, and textual LLVM emitter. Stage0 can
  build Stage1, but Stage1 cannot yet compile its own compiler sources.
- [x] Stage1 supports a limited scalar/control-flow subset, pointers, selected
  imports, and scalar/pointer alias chains. Its compiler source still requires
  aggregate/generic types, collections, and other unsupported constructs.
- [x] [bootstrap.md](./bootstrap.md) tracks the detailed Stage0→Stage1→Stage2
  blockers and acceptance gate. CI currently has a focused FFI platform
  workflow rather than a complete bootstrap gate.

The checked items above record facts verified in the repository; they do not
mean that the corresponding development stage is complete. A phase checkbox
stays unchecked until every phase exit criterion is met. Use `[x]` for a task
only after its implementation and relevant validation are present; leave work
that is merely planned, partially implemented, or not revalidated as `[ ]`.

The compiler source requirements control the first self-hosting milestone.
Full language parity is intentionally later: unsupported features should not
block Stage2 unless the compiler implementation or its standard library
actually needs them.

## Progress overview

| Stage | Status | Depends on | Outcome |
|---|---|---|---|
| 0. Baseline inventory | [ ] In progress | Current repository | End-to-end capability matrix and reproducible baseline |
| 1. Stage0 stability | [ ] In progress | Stage 0 | Reliable Python reference compiler and shared contracts |
| 2. Stage1 subset | [ ] In progress | Stages 0–1 | Stage0 emits a runnable compiler from checked-in Platinum sources |
| 3. Native driver | [ ] Not started | Stage 2 | Stage1 is a usable standalone compiler |
| 4. Stage2 bootstrap | [ ] Not started | Stage 3 | Stage1 rebuilds itself and matches the Stage1 behavior suite |
| 5. Language/backend parity | [ ] Not started | Stage0 contracts; independent unless required by bootstrap | Close explicitly accepted language gaps |
| 6. Stdlib independence | [ ] Not started | Stable Stage0 runtime/ABI contracts | Move general-purpose behavior into Platinum |
| 7. Release readiness | [ ] In progress | Bootstrap plus accepted parity/stdlib scope | Reproducible installation, CI, and release process |
| 8. Platinum test framework | [ ] Not started | Shared project loader and execution pipeline | Rust-inspired `@test` discovery, assertions, and test runner |
| 9. LLVM generation library | [ ] Not started | Typed IR and LLVM verifier | Stable programmatic builder for verified LLVM modules |

## Ordered execution plan

This is the short, ordered queue for implementation. The detailed stage
sections below define the full task inventory and tests. Do not start a later
critical-path milestone until its listed prerequisite has passed.

### Critical path: achieve Stage2 self-hosting

| ID | Status | Prerequisite | Exact output and completion test |
|---|---|---|---|
| BOOT-00. Map compiler requirements | [x] | None | Add a source-by-source matrix of every import/type/construct and its parse→semantic→LLVM→runtime status. Done when all seven Stage1 files have no unclassified dependencies. |
| BOOT-01. Freeze Stage0 baseline | [x] | BOOT-00 | Record a clean checkout test command and passing result. Done when the full test suite runs without stale generated outputs. |
| BOOT-02. Preserve current Stage1 slice | [x] | Existing work | Keep scalar/control-flow emission, bounded module imports, pointer operations, and scalar/pointer alias-chain tests passing. Re-run `uv run python -m unittest tests.test_bootstrap -v` after Stage1 changes. |
| BOOT-03. Choose Stage1 data representation | [x] | BOOT-00 | Compare indexed primitive/pointer tables, opaque handles, and LLVM aggregates against actual AST/semantic source needs. Record chosen representation, ownership, and layout rules before implementing composite values. |
| BOOT-04. Load compiler module/type graph | [ ] | BOOT-03 | Resolve every compiler-local/std import and required type declaration; test visibility, renamed bindings, duplicates, cycles, and missing modules. |
| BOOT-05. Compile compiler AST/semantic data | [ ] | BOOT-03, BOOT-04 | Parse and represent every compiler-used struct, enum, class, and generic collection operation; test construction/access/update and invalid types. |
| BOOT-06. Complete compiler-used frontend | [ ] | BOOT-05 | Add the remaining compiler-used syntax, attributes/macros, methods, function values, and semantic checks. Done when each Stage1 source construct passes parser and semantic tests. |
| BOOT-07. Lower and emit compiler subset | [ ] | BOOT-05, BOOT-06 | Implement and verify LLVM lowering for every compiler-used construct; no parser-only or silently skipped construct counts as complete. |
| BOOT-08. Complete Stage1 runtime requirements | [ ] | BOOT-05, BOOT-06 | Provide tested source I/O, string, collection, formatting, and error-output operations used by compiler sources; verify failure paths and runtime parity. |
| BOOT-09. Compile the compiler with Stage0 | [ ] | BOOT-07, BOOT-08 | Stage0 emits and links a native compiler from all checked-in Platinum compiler sources; executable compiles valid and invalid fixture programs without Python. |
| BOOT-10. Implement native Stage1 driver | [ ] | BOOT-09 | Stage1 handles CLI, files, module roots, diagnostics, output modes, and exit status; test subprocess behavior and prove no Python runtime dependency. |
| BOOT-11. Rebuild Stage2 | [ ] | BOOT-10 | Stage1 compiles the identical source tree into Stage2 in a clean directory, without invoking Python. |
| BOOT-12. Enforce bootstrap parity | [ ] | BOOT-11 | Stage1 and Stage2 pass the same fixture manifest; CI compares behavior/normalized output and retains artifacts on failure. |

### After bootstrap: parity and project quality

| ID | Status | Prerequisite | Exact output and completion test |
|---|---|---|---|
| LANG-00. Re-audit supported language surface | [ ] | BOOT-01 | For every grammar feature, record parser, semantic, IR, backend, JIT, native, and test status. |
| LANG-01. Resolve feature semantics | [ ] | LANG-00 | Record decisions for macro invocation versus attributes, member visibility, generic composite identity/layout, tuple representation, enum payload matching, closure captures, globals, and `f8`. |
| LANG-02. Implement accepted backend features | [ ] | LANG-01 | Complete each selected feature with positive/negative semantic tests, LLVM verification, runtime tests, and docs; defer any feature without an agreed design. |
| STD-00. Define runtime/stdlib ABI | [ ] | Stage0 runtime contracts | Specify string/collection layout, ownership, allocation failure, mutation, and the minimal OS/memory boundary. |
| STD-01. Move general-purpose stdlib behavior | [ ] | STD-00 | Implement `std::string`, `List`, and `Map` in Platinum where practical; pass JIT/native tests before removing callbacks. |
| REL-00. Define support matrix | [ ] | BOOT-01 | Publish supported OS, architecture, Python, clang/LLVM, and output modes based on runnable CI jobs. |
| REL-01. Complete clean-checkout CI | [ ] | BOOT-12, REL-00 | Run full tests, bootstrap, examples, packaging checks, and supported-platform jobs from clean environments; preserve failure logs. |
| REL-02. Release and contributor docs | [ ] | REL-01 | Verify installation/build/test commands and runnable examples from a fresh environment; release notes match actual support. |

### Independent developer-library tracks

These tracks improve the experience of Platinum users and compiler
contributors. They are not Stage2 prerequisites unless the compiler-source
audit identifies a direct dependency.

| ID | Status | Prerequisite | Exact output and completion test |
|---|---|---|---|
| TEST-00. Define language test contract | [ ] | Existing attributes, project loader, and runtime | Decide test function signature, failure isolation, discovery scope, filtering, and output before adding syntax/API. |
| TEST-01. Add `std::test` assertions | [ ] | TEST-00 | Add the public module (candidate: `platinum/stdlib/std/test.pl`) with `assert`, equality/inequality assertions, explicit failure, and source-located messages; test success and failure output. |
| TEST-02. Discover and run tests | [ ] | TEST-00, TEST-01 | Add `platinum test` (runner integrated with the CLI) to find `@test` functions without requiring `main`; list/filter tests and return nonzero if any fail. |
| TEST-03. Integrate test modes | [ ] | TEST-02 | Run language tests through the project pipeline; add JIT unit tests and native integration tests with consistent results. |
| TEST-04. Port test framework support to Stage1/2 | [ ] | BOOT-12, TEST-02 | Stage1/Stage2 discover/run the shared language-test corpus, or document an explicit temporary bootstrap limitation. |
| IRGEN-00. Set public API boundary | [ ] | Existing `platinum.ir` typed model | Decide what is supported from Python and whether/when a Platinum-facing `std::llvm` façade is needed; do not expose `llvmlite` internals as the contract. |
| IRGEN-01. Stabilize typed builder | [ ] | IRGEN-00 | Add a builder module (candidate: `platinum/ir/builder.py`) and expose module/type/function/block/value/instruction builders over the canonical IR; reject invalid operand/type/terminator combinations. |
| IRGEN-02. Verify and emit | [ ] | IRGEN-01 | Support verified LLVM text and object output through the existing backend; add target/data-layout configuration only with explicit tests. |
| IRGEN-03. Add language-facing API if justified | [ ] | BOOT-12, IRGEN-01 | Expose a narrow Platinum API or bindings only after a concrete compiler/plugin use case and ABI/lifetime design exist. |
| IRGEN-04. Publish examples and compatibility policy | [ ] | IRGEN-02 | Document stable API, supported operations, diagnostics, output formats, and version compatibility; include runnable builder examples. |

**Status rule:** The `[x]` on BOOT-02 means only that the bounded Stage1
features listed there already exist with integration coverage. It does not
mean Stage1 can compile itself. BOOT-09 through BOOT-12 are the measurable
self-hosting gate; do not describe Platinum as self-hosted before all four pass.

## Development stages

### Stage 0 — Baseline and compiler-subset inventory

**Goal:** Keep the existing Python compiler trustworthy and make the required
Stage1 subset measurable.

**Status:** [ ] In progress  
**Dependencies:** Repository baseline  
**Deliverable:** A source-to-runtime capability matrix, current test baseline,
and prioritized blocker list.

Tasks:

- [x] Record the `platinum` entry point, Python requirement, and `llvmlite`
  dependency in the README and package metadata.
- [x] Document major Stage0 frontend/backend areas and known backend feature
  gaps.
- [x] Inventory the checked-in Stage1 modules and identify major compiler
  source dependencies: generic collections, AST aggregates, macros/attributes,
  pointers, strings, file I/O, and control flow.
- [x] Build a table for every Stage1 source construct with separate columns
  for lexer, parser, semantic analysis, IR lowering, LLVM verification,
  runtime execution, and regression-test location.
- [x] Build an import graph for the compiler source and `std`; identify cyclic
  dependencies, visibility assumptions, alias chains, and module search roots.
- [ ] Audit the declared language surface against implementation for function
  values/indirect calls, generic functions and types, default arguments,
  structs/classes and member visibility, inheritance, macros/attributes,
  unit/payload enums, single-statement/block branches, labeled loops, tuples,
  arrays/slices, pointers/references, numeric widths, strings, and FFI.
- [ ] Label each missing item as a Stage1 blocker, later language/backend
  parity, standard-library work, tooling, or deferred scope.
- [ ] Establish clean-checkout commands and a passing test baseline. Keep
  syntax-only parsing separate from backend support.
- [ ] Separate examples that only parse from examples verified to compile and
  execute; keep the showcase support status visible.

Exit criteria:

- [ ] Every construct and import needed by the checked-in Platinum compiler
  has an explicit end-to-end status and either a regression test or blocker.
- [ ] A clean-checkout baseline command passes and does not depend on stale
  generated files.
- [ ] Stage1 self-host blockers are separated from features that can be
  deferred until after Stage2.

Suggested validation:

- Run `python -m unittest discover -s tests -v`.
- Run focused bootstrap, IR, and CLI test modules when changing a specific
  compiler layer.
- Build Stage1 into a fresh output directory instead of relying on a
  previously built executable.

### Stage 1 — Stabilize Stage0 and shared compiler contracts

**Goal:** Make the Python implementation a reliable reference compiler while
Stage1 grows.

**Status:** [ ] In progress  
**Dependencies:** Stage 0 inventory  
**Deliverable:** A tested Python compiler that remains an independent
behavioral oracle for Stage1 and Stage2.

Tasks:

- [x] Use the shared `Diagnostic` model across compiler phases while retaining
  the `SemanticDiagnostic` compatibility alias.
- [x] Preserve phase-specific diagnostic codes and source snippets/carets
  where source spans are available.
- [ ] Audit error propagation from lexing through project loading, semantic
  analysis, IR lowering, LLVM verification, linking, and JIT callbacks.
- [ ] Add regression tests for correctness defects found by the baseline,
  covering valid neighboring cases as well as invalid input where practical.
- [ ] Keep project/module loading deterministic and test root selection,
  duplicate declarations, aliases, and cyclic dependencies.
- [ ] Define and test cross-phase contracts for type identity, generic
  substitution, function signatures, external ABI declarations, and runtime
  callback errors.
- [ ] Keep unsupported constructs explicit; do not silently omit declarations
  or substitute a different type.
- [ ] Preserve the Python compiler as a standalone Stage0 command throughout
  bootstrap work.

Exit criteria:

- [ ] Existing unit, CLI, lexer/parser, IR, and bootstrap suites pass from a
  clean test/build state.
- [ ] Unsupported syntax and types produce a clear diagnostic and nonzero
  result rather than valid-looking partial output.
- [ ] Stage0 compiles the agreed compiler-subset fixtures and serves as the
  reference for the same Stage1/Stage2 fixtures.

Suggested validation:

- Run `python -m unittest discover -s tests -v`.
- Run LLVM verifier tests for IR changes; JIT and native tests for runtime/ABI
  changes.
- Keep target-specific FFI checks separate from general Stage0 correctness.

### Stage 2 — Stage1 language and runtime foundations

**Goal:** Implement the minimum Platinum subset required to compile the
compiler's own sources end to end.

**Status:** [ ] In progress  
**Dependencies:** Stages 0 and 1  
**Deliverable:** Stage0 builds a native executable from the checked-in
Platinum compiler source and that executable can compile representative
programs.

Completed and tested Stage1 slices:

- [x] Build Stage1 with Stage0 and run its lexer, syntax parser, and restricted
  textual LLVM emitter.
- [x] Parse, type-check, and emit scalar functions, locals, calls, arithmetic,
  branches, loops, and labeled loop control; verify emitted IR and execute
  integration programs.
- [x] Support pointer signatures, pointer indexing and writes, dereference,
  and pointer type checking; raw-pointer bounds remain unchecked.
- [x] Support `u8` unsigned comparisons/division and wrapping arithmetic;
  reject `u8` as a pointer index.
- [x] Load supported local and bundled-stdlib function modules with aliases,
  visibility validation, deterministic imported names, and cyclic-import
  coverage.
- [x] Import scalar and pointer type aliases, including alias chains, and test
  execution plus invalid/private imports.

Remaining implementation work, driven by the compiler-source audit:

- [ ] Re-run the compiler-source inventory whenever Stage1 grows; add a
  concrete source fixture for every newly required construct.
- [ ] Extend the module representation from function-only imports to the
  specific type declarations required by the Stage1 source.
- [ ] Represent compiler AST and semantic records. Compare indexed
  primitive/pointer tables, opaque runtime handles, and LLVM aggregate layouts;
  choose the least complex design that meets compiler-source needs.
- [ ] Add generic collection handles and the exact `List<T>`/`Map` operations
  used by compiler source; test empty, one-item, growth, mutation, and failures.
- [ ] Add only the required structs, enums, class state, and type aliases;
  define layout/identity rules before emitting aggregate values.
- [ ] Add compiler-used methods, function values, attributes, and macro
  expansion only after recording source call sites and required semantics.
- [ ] Implement source loading and string operations required by the compiler:
  byte indexing, lengths/slices, concatenation, formatting, file input, and
  error output.
- [ ] Add semantic checks for declarations, names, imports, calls, type
  compatibility, initialization, visibility, and invalid control flow before
  LLVM emission.
- [ ] Keep LLVM emission valid for every supported type/control-flow case;
  verify all generated IR before treating it as compiler output.
- [ ] Add native integration tests for each construct and negative tests for
  invalid type/import/visibility/control-flow cases.
- [ ] Compare Stage1 runtime callbacks with Stage0 behavior on identical
  inputs; do not remove reference callbacks during this phase.

Exit criteria:

- [ ] Stage0 compiles every checked-in Platinum compiler source file and its
  imports into verifiable LLVM IR.
- [ ] The emitted compiler executable runs representative input programs
  without invoking the Python compiler.
- [ ] Every compiler-used type and operation has positive and relevant
  negative tests; LLVM verification and native execution cover the critical
  path.
- [ ] Stage1 runtime dependencies and required `clang`/LLVM tools are explicit
  and reproducible from a clean checkout.

Suggested validation:

- Run the focused bootstrap suite with `python -m unittest tests.test_bootstrap
  -v`.
- For each emitted-program fixture: Stage0 build → Stage1 emit LLVM → LLVM
  verification/`clang` compile → execute and assert output/status.
- Run `git diff --check` after each coherent implementation batch.

### Stage 3 — Platinum compiler driver and Stage1 usability

**Goal:** Make the compiler usable as a standalone native tool, not just as
emitted IR.

**Status:** [ ] Not started  
**Dependencies:** Stage 2  
**Deliverable:** A documented native Stage1 command with stable CLI and
project-loading behavior.

Scope summary:

- Implement the Platinum driver path for arguments, source-file loading,
  project/module roots, diagnostics, and requested output modes.
- Keep orchestration and code generation in Platinum. External linker tools
  may remain dependencies but must be invoked and documented explicitly.
- Support documented smoke paths for IR, object, and executable output as far
  as the native Stage1 toolchain permits.
- Test file errors, malformed arguments, imported projects, stderr
  diagnostics, and process exit codes.

Detailed checklist:

- [ ] Define command syntax, required/optional flags, defaults, and exit-code
  contract; align the planned interface with Stage0 where feasible.
- [ ] Reject unknown, missing, or conflicting options with actionable
  diagnostics.
- [ ] Resolve entry files, project roots, imported modules, and bundled
  standard-library files deterministically.
- [ ] Preserve source-file identity for diagnostics and report unreadable
  input without crashing.
- [ ] Keep stdout/stderr and output-file behavior deterministic for `--parse`
  and `--emit-llvm`.
- [ ] Implement object/executable production only if the supported LLVM/clang
  route can do so reliably; otherwise document the exact external invocation.
- [ ] Ensure native Stage1 does not start/import the Python compiler.
- [ ] Test malformed command lines, missing files, bad imports, multiple input
  files, diagnostics, output paths, and process exit codes.

Exit criteria:

- [ ] A clean checkout can build and run Stage1 using Stage0 plus documented
  external tools.
- [ ] Stage1 compiles a representative project and reports failures with stable
  nonzero status and useful diagnostics.
- [ ] A test confirms that the Stage1 executable operates without Python in
  its runtime path.

Suggested validation:

- Exercise each CLI mode from a clean output directory.
- Use subprocess tests to assert stdout, stderr, output-file contents, and
  process status separately.

### Stage 4 — Stage2 rebuild and bootstrap gate

**Goal:** Prove self-hosting: Stage1 builds the same compiler source into
Stage2, and Stage2 behaves like Stage1 on a fixed suite.

**Status:** [ ] Not started  
**Dependencies:** Stage 3  
**Deliverable:** A repeatable Stage0→Stage1→Stage2 bootstrap and behavioral
parity gate.

Scope summary:

- Build Stage1 from the checked-in compiler source with Stage0.
- Build Stage2 from that same source using Stage1, without importing or
  launching the Python compiler.
- Run the same smoke/regression corpus under Stage1 and Stage2, including
  imports, errors, LLVM verification, and executable behavior.
- Compare normalized LLVM IR and diagnostics where stable. Compare observable
  execution rather than requiring nondeterministic binaries to be byte-equal.
- Run from clean stage output directories and retain logs/artifacts on failure.
- Add CI jobs for Stage0→Stage1, Stage1→Stage2, and behavioral comparison;
  fail the job if any stage fails.

Detailed checklist:

- [ ] Script Stage0→Stage1 using documented prerequisites and a clean stage
  output directory.
- [ ] Build Stage2 from the identical checked-in sources using Stage1; assert
  that Python is not launched/imported by Stage1.
- [ ] Define a versioned fixture corpus for valid programs, diagnostics,
  imports, scalar/pointer operations, and CLI modes.
- [ ] Run the same fixtures through Stage1 and Stage2 and compare exit status,
  observable output, emitted LLVM, and diagnostics.
- [ ] Normalize only known nondeterministic details; do not mask semantic
  differences or require byte-identical executables without deterministic
  builds.
- [ ] Make every failed stage stop the pipeline and report its command/stage.
- [ ] Preserve compiler binaries, logs, IR, and diagnostic output on CI failure.
- [ ] Run the bootstrap from a clean checkout, not a developer's existing
  Stage1 binary.

Exit criteria:

- [ ] Stage0 builds Stage1; Stage1 rebuilds Stage2 without invoking Python.
- [ ] Stage1 and Stage2 pass the same fixed smoke/regression suite.
- [ ] Toolchain prerequisites and clean-checkout reproduction steps are
  documented.
- [ ] Failed stages retain enough artifacts to reproduce and diagnose errors.

Suggested validation:

- Run both build legs in separate empty directories.
- Run a shared fixture manifest against both compilers.
- Inject a failing fixture in a local harness test to confirm the gate fails
  and saves logs.

### Stage 5 — Language and backend parity

**Goal:** Close documented Python backend gaps according to language priority,
without making them implicit prerequisites for self-hosting.

**Status:** [ ] Not started  
**Dependencies:** Stage0 contracts; can proceed independently of initial
bootstrap unless the compiler-source audit proves a dependency.  
**Deliverable:** A prioritized feature matrix where each supported syntax
construct works across frontend, IR, backend, and runtime.

Candidate feature backlog; each selected feature requires design notes and
focused tests:

- [x] Preserve current implemented baseline: generic functions, non-capturing
  function values, non-generic structs, unit enums, arrays/slices, direct class
  method calls, implicit `self`, default arguments, `@cfg`, and labeled loop
  control. Existing behavior must not regress while the gaps below are closed.
- [ ] Audit the public grammar against parser, semantic, and backend support;
  document where a construct parses but cannot yet compile or execute.
- [ ] Specify macro syntax and its distinction from `@` attributes. Confirm
  whether macro invocation remains `$name!(...)`/`$name(...)` or should use
  `@`; update grammar, diagnostics, expansion, examples, and tests consistently.
- [ ] Complete class member visibility and access checking for public/private/
  protected members; test access within a class, same module, and importing
  modules.
- [ ] Specify and test `if`/`else` with both block branches and a single
  statement, including dangling-else parsing and definite initialization.
- [ ] Preserve and extend loop-label behavior for nested loops; reject unknown
  or duplicate labels and test `break`/`continue` to inner and outer loops.
- [ ] Generic composite layouts and generic struct/class values: define
  monomorphization, recursive layout, field access, ABI, and error behavior.
- [ ] Tuple value construction and tuple field/index lowering; distinguish
  tuples from arrays and test nested tuple values.
- [ ] Enum payload extraction and pattern/match lowering; define exhaustiveness,
  discriminants, payload layout, and invalid-pattern diagnostics.
- [ ] Capturing lambdas: define environment representation, capture-by-value
  versus reference behavior, mutation, and lifetime semantics.
- [ ] Inheritance and dynamic dispatch: agree on object model, method lookup,
  receiver layout, virtual dispatch, and ABI before implementation.
- [ ] Globals and initialization: define initialization order, mutability,
  imported globals, and behavior on initialization failure.
- [ ] `f8`: decide whether it is supported; implement a real backend
  representation or report a targeted unsupported diagnostic.
- [ ] Review all declared numeric types, suffixes, casts, overflow/wrapping
  rules, signed/unsigned comparisons, and target-sized `usize`/`isize`; either
  implement each through every backend or document a targeted exclusion.
- [ ] Review references, raw pointers, pointer indexing, nullability, and
  bounds/lifetime guarantees; make unsafe or unchecked behavior explicit.
- [ ] Define source-language string/character/byte semantics, including UTF-8
  versus byte indexing, NUL handling, and source escape behavior.
- [ ] Review C FFI types, symbol linking, shared/static libraries, and
  platform-specific behavior; keep the ABI contract in sync with tests and
  [ffi.md](./ffi.md).
- [ ] For each accepted feature, align lexer/parser, semantic checking, IR
  lowering, LLVM, JIT/native runtimes, and documentation.
- [ ] Maintain a feature matrix with syntax, supported type combinations,
  limitations, and tests for each implementation layer.

Exit criteria:

- [ ] Each accepted feature has parser, semantic, IR-verifier, and runtime or
  executable tests where applicable.
- [ ] Unsupported combinations remain explicit and diagnostics/documentation
  agree with actual behavior.
- [ ] No feature is claimed as complete based only on parser acceptance or
  unverified textual LLVM.

Suggested validation:

- Begin each feature with one positive fixture and one meaningful negative
  fixture; add edge cases for layout, control flow, and runtime ownership.
- Verify generated LLVM and run equivalent JIT/native tests where both modes
  are supported.

### Stage 6 — Standard library independence

**Goal:** Move general-purpose language behavior into Platinum while retaining
only the minimal native OS, allocation, and ABI boundary.

**Status:** [ ] Not started  
**Dependencies:** Stable Stage0 runtime and ABI contracts  
**Deliverable:** Platinum implementations of general-purpose strings and
collections, backed only by narrow native primitives.

Tasks:

- [ ] Define collection/string representation and lifetime contracts, including
  allocation failures and ownership rules.
- [ ] Implement `std::string`, `List`, and `Map` in Platinum where practical; keep
  only required native allocation and OS functions behind narrow APIs.
- [ ] Test empty values, growth, nested values, aliases/imports, mutation, and
  runtime errors through both JIT and native execution.
- [ ] Remove obsolete callbacks only after repository call sites and both runtime
  modes are verified.
- [ ] Specify and test allocation failure behavior, capacity growth, ownership,
  and whether values may contain user-defined aggregates.
- [ ] Audit every runtime callback and classify it as required OS/ABI support,
  temporary compatibility support, or removable implementation detail.

Exit criteria:

- [ ] Standard-library behavior is primarily implemented in Platinum and works in
  JIT/native modes.
- [ ] Native support is documented and limited to the agreed ABI boundary.
- [ ] Collection/string tests cover failure reporting and do not silently
  return malformed success values.

Suggested validation:

- Run collection and string tests in JIT and native executable modes.
- Test boundary conditions: empty, one element, growth, nested/aliased types,
  invalid inputs, and simulated allocation/runtime failures.

### Stage 7 — Release quality and ecosystem readiness

**Goal:** Make development, installation, and supported-platform behavior
reproducible for contributors and users.

**Status:** [ ] In progress  
**Dependencies:** Bootstrap gate and accepted parity/stdlib release scope  
**Deliverable:** A clean-checkout workflow, CI acceptance gate, and accurate
user-facing support matrix.

- [x] Maintain a focused FFI platform workflow.
- [ ] Add CI coverage for the full Python suite, bootstrap gate, and supported
  platform/toolchain matrix.
- [ ] Document installation, compiler/linker requirements, supported targets,
  limitations, examples, and troubleshooting.
- [ ] Keep the feature showcase runnable for supported constructs and separate
  parser-only demonstrations from executable examples.
- [ ] Align package metadata/versioning and release checks with actual Python and
  native toolchain requirements.
- [ ] Track the separate VS Code extension/LSP integration as an ecosystem
  dependency; do not claim its features are delivered by this repository.
- [ ] Define a supported OS/architecture/Python/clang matrix and decide what
  is required versus best-effort.
- [ ] Add release checks for package contents, installed CLI startup, example
  execution, and reproducible bootstrap artifacts.
- [ ] Preserve CI logs and compiler outputs for failures in lexer, semantic,
  LLVM verification, native linking, and Stage1/Stage2 bootstrap.

Exit criteria:

- [ ] A clean contributor environment can reproduce tests and bootstrap stages
  using documented commands.
- [ ] Release checks validate package metadata, docs/examples, supported
  platforms, and Stage2 behavior wherever self-hosting is claimed.
- [ ] The public support matrix matches platforms actually tested in CI.

Suggested validation:

- Validate setup commands from a fresh environment without relying on the
  repository's `.venv`.
- Check examples advertised as runnable by compiling/executing them in CI.

### Stage 8 — Rust-inspired Platinum test framework

**Goal:** Let Platinum users write and run tests in Platinum source instead of
using Python `unittest` as their only test authoring interface.

**Current state:** The repository's compiler tests use Python `unittest`
(`uv run python -m unittest discover -s tests -v`). There is no first-class
`platinum test` command or language-level test runner yet. Keep Python
`unittest` for testing the compiler implementation; the new framework is for
testing Platinum programs and libraries.

**Status:** [ ] Not started  
**Dependencies:** Existing parser/semantic/project loading and common JIT/native
execution paths; this work can start before Stage2.  
**Deliverable:** A `std::test` library plus a test-discovery/runner command
that returns useful per-test results and process status.

#### Proposed first-version contract

- Tests are top-level Platinum functions marked with the existing attribute
  syntax, initially proposed as `@test`.
- A test takes no parameters and returns `void`; fixtures and parameterized
  tests are deferred until the basic runner is stable.
- `std::test` supplies assertions such as `assert`, equality/inequality checks,
  and explicit failure. Assertion output includes the test name, source
  location where available, and expected/actual values where printable.
- `platinum test <path>` discovers tests in the selected project without
  requiring a `main` function, runs them deterministically, prints a summary,
  and returns nonzero if compilation or any test fails.
- First-version commands should include listing tests and filtering by name.
  Parallel execution, snapshots, property testing, fixtures, ignored tests,
  and expected-panic tests are follow-up decisions, not assumed initial scope.
- Assertion failures must be distinguishable from compiler errors and runtime
  crashes. Decide whether the runner isolates each test or uses a structured
  failure result before promising that later tests continue after one fails.

Illustrative syntax only; this is a target API sketch, not currently supported:

```platinum
@test
func addition_works() {
    std::test::assert_eq(add(2, 3), 5);
}
```

The corresponding proposed invocation is:

```powershell
uv run platinum test path\to\project
uv run platinum test path\to\project --filter addition
uv run platinum test path\to\project --list
```

The first release should report each discovered test as passed/failed, include
the failing assertion location and summary counts, and use a nonzero process
status when a test fails. Exact wording and whether a failed test stops only
that test or the entire run are part of TEST-00.

Tasks:

- [ ] Define discovery scope: current file, project modules, imported modules,
  and whether visibility or configuration attributes affect test discovery.
- [ ] Define failure semantics that work with Platinum's current runtime;
  do not assume Rust-style panic unwinding exists.
- [ ] Implement `std::test` assertion primitives and useful failure messages;
  decide how generic values are formatted without coupling to unsupported
  traits or layouts.
- [ ] Add semantic validation for test functions: allowed signature, duplicate
  names, invalid attributes, and test-only declaration constraints.
- [ ] Implement `platinum test` argument parsing, discovery, deterministic
  ordering, optional name filter, listing mode, and exit status.
- [ ] Reuse the normal project loader, semantic checks, IR lowering, and
  execution path; do not make test mode silently skip compile errors.
- [ ] Capture each test's pass/fail/skip state and report failures separately
  from compiler diagnostics and runtime faults.
- [ ] Add tests for passing assertions, failed assertions, equality formatting,
  empty test projects, duplicate tests, filtered tests, compile failures, and
  runtime crashes.
- [ ] Add tests for imported test modules and `@cfg`-inactive test functions.
- [ ] Add Platinum examples that use `std::test`; keep the compiler's Python
  `unittest` suite separate and document both commands.
- [ ] When Stage1/Stage2 support the required attributes/runtime behavior,
  run the same Platinum test corpus with each compiler.

Exit criteria:

- [ ] A Platinum library author can add a test function and run it without
  writing a `main` function or Python test harness.
- [ ] Test discovery, filtering, listing, failure reporting, and process exit
  status have regression tests.
- [ ] A failing test cannot be reported as a successful suite; compiler
  diagnostics and test failures are distinguishable.
- [ ] Documented behavior is consistent between JIT and native runs wherever
  both modes are supported.

Suggested validation:

- `uv run python -m unittest discover -s tests -v` continues to validate the
  compiler itself.
- `uv run platinum test <test-project>` validates the user-facing test runner.
- Run the same language tests through JIT and a native executable at milestone
  boundaries and compare names, outcomes, diagnostics, and exit status.

### Stage 9 — Reusable LLVM generation library

**Goal:** Provide a stable, typed API for compiler authors and tools to build
LLVM modules without manually concatenating LLVM text.

**Current foundation:** `platinum.ir` already contains typed IR records for
types, values, instructions, blocks, functions, and modules. The backend
exports LLVM text/object emission and verification. These are compiler
foundations, not yet a fully specified, compatibility-stable builder library.

**Status:** [ ] Not started  
**Dependencies:** Stabilize the typed IR/backend contracts; this library can
start independently of Stage2.  
**Deliverable:** A documented builder API that constructs the canonical
Platinum IR, verifies it, and emits LLVM text/object output.

#### API boundary and implementation strategy

- First make the existing `platinum.ir` typed model the single canonical
  builder/backend path; do not introduce a second incompatible IR.
- Keep `llvmlite` and LLVM implementation objects behind the backend boundary.
  Public callers should work with Platinum types/values/builders and explicit
  diagnostics, not depend on third-party object internals.
- Stabilize the Python-facing builder first because the current compiler
  backend is implemented in Python and already consumes this IR.
- After Stage2, evaluate a Platinum-facing `std::llvm` API separately. Decide
  whether it calls the LLVM C API, serializes the canonical textual IR, or
  exposes compiler internals; document toolchain/runtime costs before
  selecting one.
- Keep native compilation/linking separate from IR construction. IR text,
  object emission, target selection, and executable linking are distinct
  operations with explicit errors.

Conceptual Python-shaped pseudocode; these names/signatures are not currently
implemented:

```python
module = llvm.Module("example")
function = module.function("sum", params=[i32, i32], returns=i32)
entry = function.block("entry")
builder = llvm.Builder(entry)
result = builder.add(function.params[0], function.params[1])
builder.ret(result)

llvm.verify(module)
text = llvm.emit_llvm(module)
object_bytes = llvm.emit_object(module)
```

The public builder should make it difficult to create malformed IR: operations
consume typed values, blocks have one terminator, branch targets belong to the
same function, and emission verifies the finished module. The exact API can
differ from this sketch, but these invariants and outputs are acceptance
requirements.

Tasks:

- [ ] Publish the public use cases and compatibility policy: compiler plugins,
  programmatic module construction, transformation passes, or all three.
- [ ] Define stable public types for module, type, function, basic block,
  value, instruction, target, and diagnostic.
- [ ] Add a builder that creates functions/blocks and appends typed
  instructions without requiring callers to mutate internal dictionaries or
  raw opcode strings.
- [ ] Cover core operations in a deliberate order: constants, integer/float
  arithmetic, comparisons, casts, calls, return, branches, phi nodes, memory
  operations, pointers/GEP, and external declarations.
- [ ] Validate operand types, function signatures, block ownership, terminator
  placement, and branch targets before emission; return precise diagnostics.
- [ ] Define how the API represents structs, enums, arrays, globals, generic
  specializations, and ABI attributes; defer unsupported layouts explicitly.
- [ ] Route builder output through the existing LLVM emitter and verifier;
  avoid duplicate LLVM text-generation implementations.
- [ ] Support stable textual IR and object output first. Add bitcode, target
  machine options, optimization passes, or link helpers only with concrete
  users and tests.
- [ ] Add unit tests for each builder operation and negative tests for invalid
  types, malformed control flow, missing terminators, and duplicate symbols.
- [ ] Add end-to-end examples that build a module, verify it, emit LLVM, compile
  with clang, and execute it.
- [ ] Version and document the public API; keep internal IR changes from
  silently breaking external callers.
- [ ] Decide whether a Platinum-native facade is needed; if yes, define its
  ownership, memory, target configuration, and LLVM-library dependency before
  implementing bindings.

Exit criteria:

- [ ] A caller can programmatically build a supported module without using
  raw LLVM strings or private backend helpers.
- [ ] Invalid IR is rejected with a structured error before object emission.
- [ ] Generated LLVM passes verification, object emission, and executable
  behavior tests.
- [ ] Public API and supported-operation matrix are documented and versioned.
- [ ] Any Platinum-facing interface has a separately documented ABI and does
  not make the Python/llvmlite runtime an implicit native dependency.

Suggested validation:

- Unit tests for constructors/builders and invalid-operation diagnostics.
- LLVM verification for every generated fixture.
- End-to-end `emit_llvm_ir` → `verify_llvm_ir` → `emit_object`/clang → execute
  tests for representative scalar, control-flow, call, and pointer modules.

## Completion protocol

Use the roadmap as a status tracker, not as a list of intentions:

1. Before starting a task, confirm its prerequisite rows are complete and the
   target behavior is described by a testable example.
2. Implement the smallest end-to-end slice; keep a feature incomplete if it
   only parses or only emits unverified LLVM.
3. Add or update positive tests, negative tests, and runtime tests according
   to the validation matrix above.
4. Run narrow tests for the changed layer, then the relevant integration suite.
   Run the full suite at milestone boundaries.
5. Update user documentation and the support matrix when observable behavior
   or prerequisites change.
6. Change a task to `[x]` only after implementation, tests, and required
   documentation are complete. If a test is skipped or a platform is untested,
   state that limitation and do not claim matrix coverage.
7. Change a phase status to complete only after every phase exit criterion
   passes. A partially complete phase remains `[ ] In progress`.
8. If blocked, record the blocking decision/dependency under Open design
   decisions and keep downstream work unchecked.

## Cross-stage engineering rules

- Keep Stage0 available as a known-good reference until the Stage2 gate is
  reliable.
- Implement only what the compiler-source audit or an accepted language
  milestone requires; avoid broad rewrites that delay bootstrap.
- Add focused tests with each behavior change. Use LLVM verification and
  executable behavior where relevant, not parser acceptance alone.
- Preserve unrelated worktree edits. Never describe a stage as complete until
  its exit criteria have been run and passed.
- Update this roadmap, [bootstrap.md](./bootstrap.md), and the README when
  verified capabilities or dependencies change.

## Suggested execution order

Stage 0 → Stage 1 → Stage 2 → Stage 3 → Stage 4 is the critical path to
self-hosting. Stages 5 and 6 can proceed after Stage0 contracts stabilize, but
must not delay Stage4 unless the compiler-source audit proves a dependency.
Stage 7 begins early for bootstrap CI and is completed as release readiness.

## Cross-layer validation matrix

Every feature change should have a test at the lowest layer that can express
the behavior, then at the highest layer that delivers it to users. Mark a row
complete only when the actual relevant layers pass.

| Layer | Required checks |
|---|---|
| Lexer | [ ] Valid tokens, boundaries/escapes, malformed input, and stable diagnostics |
| Parser/AST | [ ] Valid grammar, precedence/associativity, recovery/failure cases, AST shape |
| Semantic analysis | [ ] Valid programs plus unknown names, invalid types, arity, visibility, flow |
| Project loader | [ ] Local/std roots, aliases, visibility, duplicates, cycles, missing modules |
| IR lowering | [ ] Correct types/control flow, no invalid fallthrough, explicit unsupported cases |
| LLVM backend | [ ] LLVM verifier, ABI/signatures, target-specific layout and codegen |
| JIT runtime | [ ] Callbacks, runtime errors, output, and cleanup/lifetime behavior |
| Native runtime | [ ] Compile/link/run, exit status, stderr/stdout, and OS differences |
| CLI | [ ] Argument validation, output selection, project roots, diagnostics, exit codes |
| Platinum test framework | [ ] Discovery, filtering, assertion failures, summaries, and failure exit status |
| LLVM builder library | [ ] Type/CFG validation, LLVM verifier, object emission, and executable result |
| Bootstrap | [ ] Fresh Stage0→Stage1→Stage2 builds and same-fixture parity |
| Documentation/examples | [ ] Commands work as written; parser-only examples are labeled |

Recommended test cases to maintain in the shared fixture set:

- [ ] Smallest valid program and one program exercising every accepted
  declaration/expression category.
- [ ] Invalid token, malformed declaration, precedence-sensitive expression,
  and missing delimiter.
- [ ] Type mismatch, unknown name, wrong arity, read-before-initialization,
  invalid return, and unreachable/fallthrough edge cases.
- [ ] Duplicate and private imports, import aliases, module aliases, nested
  imports, cycles, and missing modules.
- [ ] Integer boundaries and signed/unsigned comparisons; pointer arithmetic
  boundaries; null and invalid pointer use where supported.
- [ ] Nested generic/container values, empty collection/string, growth,
  mutation, runtime error, and callback failure as each feature becomes
  supported.
- [ ] Native link failure, missing library/symbol, malformed CLI options, and
  file-system errors.
- [ ] Test discovery with no tests, filtered tests, duplicate names, inactive
  `@cfg` tests, assertion failure, runtime crash, and compilation failure.
- [ ] LLVM builder valid modules and invalid operand types, bad branch targets,
  duplicate symbols, missing terminators, and duplicate terminators.
- [ ] Stage1/Stage2 output and diagnostics for the same valid and invalid
  fixture, with only justified normalization.

## Dependency and sequencing notes

- [ ] Complete the compiler-source audit before selecting aggregate/generic
  representation work.
- [ ] Keep Stage0 stability work active while Stage1 grows; Stage0 is the
  reference implementation until Stage2 parity passes.
- [ ] Complete the Stage1 compiler-required subset before investing in
  standalone driver behavior.
- [ ] Complete the native Stage1 driver before trying the Stage1→Stage2 build.
- [ ] Start the CI bootstrap gate as soon as the build scripts exist; make
  Stage0→Stage1 and Stage1→Stage2 separate visible jobs before combining them.
- [ ] Schedule Stage5 and Stage6 by user impact and concrete dependencies; do
  not treat their entire backlog as a prerequisite for self-hosting.
- [ ] Add release matrix legs only for platforms/toolchains the project intends
  to support and can actually keep testing.

## Open design decisions

- Choose Stage1's first aggregate strategy from actual compiler source needs:
  indexed primitive/pointer tables, opaque runtime handles, or real LLVM
  aggregate layouts. Do not commit to general generic aggregate semantics
  before measuring the required subset.
- Decide ownership, allocation failure, and string/collection ABI contracts
  before removing native callbacks.
- Cross-compilation and inheritance/dynamic dispatch require explicit scope
  decisions; neither is an unstated self-hosting acceptance condition.
