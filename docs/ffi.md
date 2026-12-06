# C ABI foreign functions

Platinum can call functions exported with the platform's C ABI from a shared
library in `platinum run` or from a shared/static library in a native
executable. Windows and Linux host builds are supported; cross-compilation is
not supported.
Rust and C++ libraries work when they expose C-compatible functions, for
example Rust `extern "C"` functions with an unmangled export or C++
`extern "C"` functions.

## Declarations and types

Use an external function declaration ending in `;`:

```platinum
@link("platinum_math")
@link_name("platinum_add")
pub func add(left: i32, right: i32) -> i32;
```

`@link("name")` selects a shared library. The C symbol defaults to the
Platinum declaration name; `@link_name("symbol")` overrides it. The library
kind can be made explicit with `@link("name", "shared")`. For a static archive
used by a native executable, write `@link("name", "static")`.

The initial C ABI subset supports integer scalar types (`i8` through `i64`,
`u8` through `u64`, `isize`, and `usize`), `bool`, `f32`, `f64`, opaque
pointers (`*T`), and `void` return types. Pointer values are passed as
addresses; Platinum does not take ownership of pointed-to memory. Strings,
structs/enums passed by value, generic foreign functions, and callbacks are
not yet supported. `*u8` can be used for a caller-managed byte buffer.

See [examples/ffi/main.pl](../examples/ffi/main.pl) and
[examples/ffi/math.c](../examples/ffi/math.c) for a runnable example.

## JIT and shared libraries

Build a shared library, then run the example:

```powershell
# Linux
clang -shared -fPIC examples/ffi/math.c -o examples/ffi/libplatinum_math.so

# Windows (creates both the DLL and its import library)
clang -shared -o examples/ffi/platinum_math.dll examples/ffi/math.c `
  -Wl,/implib:examples/ffi/platinum_math.lib

uv run platinum run examples/ffi/main.pl -L examples/ffi
```

`-L` / `--library-path` is repeatable. A bare library name resolves to
`libNAME.so` on Linux or `NAME.dll` on Windows for JIT execution. You can also
pass shared library names globally with repeatable `--link-lib NAME`; a
declaration-level `@link` selects its own library. The JIT keeps loaded library
handles alive for the process lifetime because its symbol registrations are
process-global.

## Native executables and static archives

The same shared library can be linked into a native executable:

```powershell
uv run platinum compile examples/ffi/main.pl --emit exe `
  --library-path examples/ffi
```

Linux links `-lNAME` and records each supplied library path as an executable
runtime search path. Windows links the DLL's import `.lib`; at runtime, the DLL
must be beside the executable or discoverable through `PATH`. `--library-path`
is a link-time search path and does not change Windows `PATH`.

Static archives are available only for native executables. Build one and
select it explicitly:

```powershell
# Linux
clang -c examples/ffi/math.c -o examples/ffi/math.o
llvm-ar rcs examples/ffi/libplatinum_math.a examples/ffi/math.o

# Windows
clang -c examples/ffi/math.c -o examples/ffi/math.obj
llvm-ar rcs examples/ffi/platinum_math.lib examples/ffi/math.obj
```

Change the declaration to `@link("platinum_math", "static")`, then compile with
`--library-path examples/ffi`. Repeatable `--link-static NAME` can also add a
static archive globally. `platinum run` rejects a referenced function marked
static because JIT cannot load an archive.

Per-function `@link` metadata adds that library automatically. CLI
`--link-lib` and `--link-static` options add global dependencies for
unannotated external declarations. Repeating the same library with the same
kind is harmless; specifying it as both shared and static is an error. When a
function has explicit `@link` metadata, global libraries do not override it.

Missing libraries, symbols, and unsupported C ABI signatures are reported as
compiler diagnostics. `emit_object` and `--emit object` only emit an object;
they do not perform library linking.
