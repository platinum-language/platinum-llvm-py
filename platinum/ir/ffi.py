"""C ABI validation and shared-library loading helpers."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
from collections.abc import Sequence
from pathlib import Path

from platinum.ir.module import IrFunction, IrModule, IrType
from platinum.ir.runtime_symbols import (
    referenced_external_functions,
    runtime_function_kind,
)


class ForeignFunctionError(ValueError):
    """Raised when an external function or library cannot use the C ABI."""


def external_symbol(function: IrFunction) -> str:
    """Return the C symbol used by an external IR declaration."""

    return function.external_name or function.name


def referenced_foreign_functions(
    module: IrModule,
) -> list[tuple[str, IrFunction]]:
    """Return referenced external functions that are not built-in runtime calls."""

    functions: list[tuple[str, IrFunction]] = []
    for name in sorted(referenced_external_functions(module)):
        function = module.functions.get(name)
        if (
            function is None
            or function.blocks
            or runtime_function_kind(name) is not None
        ):
            continue
        functions.append((name, function))
    return functions


def validate_library_search_paths(
    paths: Sequence[str | Path],
) -> tuple[Path, ...]:
    """Resolve and validate user-supplied library directories."""

    resolved: list[Path] = []
    for raw_path in paths:
        path = Path(raw_path).expanduser()
        if not path.is_dir():
            raise ForeignFunctionError(
                f"library search path '{path}' is not an existing directory"
            )
        resolved_path = path.resolve()
        if resolved_path not in resolved:
            resolved.append(resolved_path)
    return tuple(resolved)


def validate_c_abi_function(function: IrFunction, module: IrModule) -> None:
    """Reject signatures whose representation is not covered by the C ABI contract."""

    if function.is_generic_external:
        raise ForeignFunctionError(
            f"generic external function '{external_symbol(function)}' cannot use "
            "the C ABI"
        )
    for parameter in function.params:
        if not _is_c_abi_type(parameter.type, module):
            raise ForeignFunctionError(
                f"external function '{external_symbol(function)}' has unsupported "
                f"C ABI parameter '{parameter.name}' of type '{parameter.type}'"
            )
    if not _is_c_abi_type(function.return_type, module, allow_void=True):
        raise ForeignFunctionError(
            f"external function '{external_symbol(function)}' has unsupported "
            f"C ABI return type '{function.return_type}'"
        )


def _is_c_abi_type(
    type_: IrType,
    module: IrModule,
    *,
    allow_void: bool = False,
) -> bool:
    resolved = _resolve_alias(type_, module)
    if resolved.kind == "ptr":
        return True
    if resolved.kind == "void":
        return allow_void
    if resolved.kind != "named" or resolved.arguments:
        return False
    return resolved.name in {
        "i8",
        "i16",
        "i32",
        "i64",
        "u8",
        "u16",
        "u32",
        "u64",
        "usize",
        "isize",
        "bool",
        "f32",
        "f64",
    }


def _resolve_alias(type_: IrType, module: IrModule) -> IrType:
    resolved = type_
    seen: set[str] = set()
    while resolved.kind == "named" and not resolved.arguments:
        if resolved.name in seen:
            return resolved
        seen.add(resolved.name)
        target = module.types.get(resolved.name)
        if (
            target is None
            or target.kind in ("struct", "enum")
            or target == resolved
        ):
            return resolved
        resolved = target
    return resolved


def load_shared_library(
    name: str,
    search_paths: Sequence[Path],
) -> ctypes.CDLL:
    """Load a platform shared library by path or base name."""

    if _is_static_library(name):
        raise ForeignFunctionError(
            f"'{name}' is a static library; static archives cannot be loaded by the JIT"
        )

    candidates = _shared_library_candidates(name, search_paths)
    errors: list[str] = []
    for candidate in candidates:
        try:
            return ctypes.CDLL(candidate)
        except OSError as error:
            errors.append(f"{candidate}: {error}")
    detail = "; ".join(errors) if errors else "no candidate paths were generated"
    raise ForeignFunctionError(
        f"could not load shared library '{name}'; attempted {detail}"
    )


def _is_static_library(name: str) -> bool:
    lower_name = name.lower()
    if os.name == "nt":
        return lower_name.endswith((".lib", ".a"))
    return lower_name.endswith((".a", ".lib"))


def _shared_library_candidates(
    name: str,
    search_paths: Sequence[Path],
) -> tuple[str, ...]:
    path = Path(name).expanduser()
    has_directory = path.is_absolute() or os.sep in name or (
        os.altsep is not None and os.altsep in name
    )
    if has_directory:
        return (str(path.resolve()),)

    lower_name = name.lower()
    if os.name == "nt":
        filenames = (name,) if lower_name.endswith(".dll") else (f"{name}.dll",)
    elif ".so" in lower_name or lower_name.endswith(".dylib"):
        filenames = (name,)
    else:
        unprefixed = name[3:] if lower_name.startswith("lib") else name
        system_name = ctypes.util.find_library(unprefixed)
        filenames = tuple(
            candidate
            for candidate in (
                name,
                f"lib{unprefixed}.so",
                f"{unprefixed}.so",
                system_name,
            )
            if candidate
        )

    candidates: list[str] = []
    for directory in search_paths:
        for filename in filenames:
            candidate = str(directory / filename)
            if candidate not in candidates:
                candidates.append(candidate)
    for filename in filenames:
        if filename not in candidates:
            candidates.append(filename)
    return tuple(candidates)
