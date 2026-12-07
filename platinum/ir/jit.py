"""MCJIT execution with host callbacks for the bundled standard I/O API."""

from __future__ import annotations

import ctypes
import os
import sys
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Callable

from llvmlite import binding

from platinum.diagnostics import Diagnostic
from platinum.ir.ffi import (
    ForeignFunctionError,
    external_symbol,
    load_shared_library,
    referenced_foreign_functions,
    validate_c_abi_function,
    validate_library_search_paths,
)
from platinum.ir.llvm_backend import _create_target_machine, emit_llvm_ir
from platinum.ir.module import IrFunction, IrModule, IrType, IrValue
from platinum.ir.runtime_symbols import (
    debug_print_symbol,
    referenced_external_functions,
    runtime_function_kind,
)


class JitError(RuntimeError):
    """Raised when a module cannot be safely executed by the host JIT."""

    def __init__(
        self,
        message: str,
        *,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(message)
        self.diagnostic = diagnostic or Diagnostic(message, code="E5000")


_JIT_LOCK = threading.RLock()
# MCJIT's process-global symbol table retains external addresses between runs.
_JIT_FOREIGN_LIBRARY_HANDLES: list[Any] = []
_INTEGER_CTYPES: dict[str, Any] = {
    "i8": ctypes.c_int8,
    "i16": ctypes.c_int16,
    "i32": ctypes.c_int32,
    "i64": ctypes.c_int64,
    "u8": ctypes.c_uint8,
    "u16": ctypes.c_uint16,
    "u32": ctypes.c_uint32,
    "u64": ctypes.c_uint64,
}


def _resolve_runtime_type(
    type_: IrType,
    module: IrModule,
    resolving: tuple[str, ...] = (),
) -> IrType:
    if type_.kind != "named" or type_.arguments:
        return type_
    if type_.name in resolving:
        cycle = " -> ".join((*resolving, type_.name))
        raise JitError(f"recursive runtime type alias cycle: {cycle}")
    declaration = module.types.get(type_.name)
    if declaration is None:
        return type_
    if declaration.kind in ("struct", "enum") and declaration.name == type_.name:
        return declaration
    return _resolve_runtime_type(declaration, module, (*resolving, type_.name))


def _is_named_runtime_type(type_: IrType, name: str, module: IrModule) -> bool:
    resolved = _resolve_runtime_type(type_, module)
    return resolved.kind == "named" and resolved.name == name


def _is_argv_runtime_type(type_: IrType, module: IrModule) -> bool:
    resolved = _resolve_runtime_type(type_, module)
    if resolved.kind != "ptr" or len(resolved.arguments) != 1:
        return False
    string_pointer = _resolve_runtime_type(resolved.arguments[0], module)
    return (
        string_pointer.kind == "ptr"
        and len(string_pointer.arguments) == 1
        and _is_named_runtime_type(string_pointer.arguments[0], "u8", module)
    )


class _HostRuntime:
    def __init__(
        self,
        module: IrModule,
        library_paths: Sequence[str | Path] = (),
    ) -> None:
        self.module = module
        self.library_paths = validate_library_search_paths(library_paths)
        self.callbacks: dict[str, Any] = {}
        self.empty_string_buffer = ctypes.create_string_buffer(b"")
        self.buffers: list[Any] = [self.empty_string_buffer]
        self.errors: list[Exception] = []
        self._lists: dict[int, list[Any]] = {}
        self._maps: dict[int, dict[Any, Any]] = {}
        self.foreign_libraries: dict[str, ctypes.CDLL] = {}
        self.foreign_handles: list[Any] = []
        if os.name == "nt" and hasattr(os, "add_dll_directory"):
            for path in self.library_paths:
                self.foreign_handles.append(os.add_dll_directory(str(path)))

    def _empty_string_pointer(self) -> int:
        return ctypes.addressof(self.empty_string_buffer)

    def register_callbacks(self) -> None:
        for function in self.module.functions.values():
            if function.blocks:
                continue
            kind = runtime_function_kind(function.name)
            if kind is None:
                continue
            callback = self._make_callback(function, kind)
            self.callbacks[function.name] = callback
        for function in self.module.functions.values():
            for block in function.blocks:
                for instruction in block.instructions:
                    if instruction.op != "debug_print":
                        continue
                    if instruction.result is not None or not all(
                        isinstance(operand, IrValue)
                        for operand in instruction.operands
                    ):
                        raise JitError(
                            "debug_print requires typed arguments and cannot have a result"
                        )
                    argument_types = tuple(
                        operand.type
                        for operand in instruction.operands
                        if isinstance(operand, IrValue)
                    )
                    name = debug_print_symbol(argument_types)
                    if name not in self.callbacks:
                        self.callbacks[name] = self._make_debug_callback(
                            argument_types
                        )

    def resolve_foreign_symbols(
        self,
        functions: Sequence[tuple[str, IrFunction]],
        libraries: Sequence[str | Path],
    ) -> dict[str, int]:
        configured_libraries = tuple(dict.fromkeys(str(name) for name in libraries))
        for name in configured_libraries:
            self._load_foreign_library(name)

        symbols: dict[str, int] = {}
        for _, function in functions:
            symbol_name = external_symbol(function)
            if function.link_kind == "static":
                raise JitError(
                    f"external function '{symbol_name}' requests a static library, "
                    "which cannot be loaded by the JIT; use "
                    "'platinum compile --emit exe'"
                )
            if function.link_kind not in (None, "shared"):
                raise JitError(
                    f"external function '{symbol_name}' has unsupported library "
                    f"kind '{function.link_kind}'"
                )

            if function.link_library is not None:
                candidate_names = (function.link_library,)
            else:
                candidate_names = configured_libraries
            if not candidate_names:
                raise JitError(
                    f"no shared library configured for external function "
                    f"'{symbol_name}'; use @link(\"library\") or --link-lib"
                )

            matches: list[tuple[str, int]] = []
            for library_name in candidate_names:
                library = self._load_foreign_library(library_name)
                try:
                    c_function = getattr(library, symbol_name)
                except AttributeError:
                    continue
                address = ctypes.cast(c_function, ctypes.c_void_p).value
                if address is not None:
                    matches.append((library_name, address))

            unique_addresses = {address for _, address in matches}
            if not matches:
                names = ", ".join(candidate_names)
                raise JitError(
                    f"shared library(s) '{names}' do not export C symbol "
                    f"'{symbol_name}'"
                )
            if len(unique_addresses) > 1:
                names = ", ".join(name for name, _ in matches)
                raise JitError(
                    f"C symbol '{symbol_name}' is exported by multiple configured "
                    f"libraries ({names}); add a function-level @link attribute"
                )
            address = matches[0][1]
            previous = symbols.get(symbol_name)
            if previous is not None and previous != address:
                raise JitError(
                    f"C symbol '{symbol_name}' resolves to different addresses "
                    "for external declarations in the same module"
                )
            symbols[symbol_name] = address
        return symbols

    def _load_foreign_library(self, name: str) -> ctypes.CDLL:
        library = self.foreign_libraries.get(name)
        if library is not None:
            return library
        try:
            library = load_shared_library(name, self.library_paths)
        except ForeignFunctionError as error:
            raise JitError(str(error)) from error
        self.foreign_libraries[name] = library
        self.foreign_handles.append(library)
        return library

    def _make_debug_callback(self, argument_types: tuple[IrType, ...]) -> Any:
        callback_type = ctypes.CFUNCTYPE(
            None,
            *(self._ctype(type_) for type_ in argument_types),
        )

        def write_values(*raw_values: Any) -> None:
            values = []
            for raw_value, type_ in zip(raw_values, argument_types):
                value = self._decode_value(raw_value, type_)
                resolved = _resolve_runtime_type(type_, self.module)
                if resolved.kind == "named" and resolved.name == "bool":
                    values.append(str(value))
                else:
                    values.append(self._format_value(value, type_))
            sys.stdout.write(" ".join(values) + "\n")
            sys.stdout.flush()

        return callback_type(self._guard(write_values, None))

    def _collection_arguments(
        self,
        type_: IrType,
        name: str,
        arity: int,
    ) -> tuple[IrType, ...] | None:
        resolved = _resolve_runtime_type(type_, self.module)
        accepted_names = {name, f"std::collections::{name}"}
        if (
            resolved.kind != "named"
            or resolved.name not in accepted_names
            or len(resolved.arguments) != arity
        ):
            return None
        return resolved.arguments

    def _same_runtime_type(self, left: IrType, right: IrType) -> bool:
        return _resolve_runtime_type(left, self.module) == _resolve_runtime_type(
            right,
            self.module,
        )

    def _is_named_type(self, type_: IrType, name: str) -> bool:
        resolved = _resolve_runtime_type(type_, self.module)
        return resolved.kind == "named" and resolved.name == name

    def _callback_fallback(self, type_: IrType) -> Any:
        callback_type = self._ctype(type_)
        if callback_type is None:
            return None
        if callback_type in (ctypes.c_float, ctypes.c_double):
            return 0.0
        return 0

    def _store_list(self, values: list[Any]) -> int:
        handle = id(values)
        self._lists[handle] = values
        return handle

    def _list_for_handle(
        self,
        raw_handle: Any,
        *,
        create: bool = False,
    ) -> list[Any] | None:
        handle = int(raw_handle or 0)
        if not handle:
            if not create:
                return None
            values: list[Any] = []
            self._store_list(values)
            return values
        values = self._lists.get(handle)
        if values is None:
            raise JitError("invalid List handle passed to host runtime")
        return values

    def _store_map(self, values: dict[Any, Any]) -> int:
        handle = id(values)
        self._maps[handle] = values
        return handle

    def _map_for_handle(
        self,
        raw_handle: Any,
        *,
        create: bool = False,
    ) -> dict[Any, Any] | None:
        handle = int(raw_handle or 0)
        if not handle:
            if not create:
                return None
            values: dict[Any, Any] = {}
            self._store_map(values)
            return values
        values = self._maps.get(handle)
        if values is None:
            raise JitError("invalid Map handle passed to host runtime")
        return values

    def _make_collection_callback(
        self,
        function: IrFunction,
        kind: str,
    ) -> Any:
        parameter_types = tuple(parameter.type for parameter in function.params)
        if kind.startswith("list_"):
            if not parameter_types:
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            type_arguments = self._collection_arguments(
                parameter_types[0],
                "List",
                1,
            )
            if type_arguments is None:
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            list_type = parameter_types[0]
            element_type = type_arguments[0]
            list_ctype = self._ctype(list_type)
            element_ctype = self._ctype(element_type)

            if kind == "list_push":
                if (
                    len(parameter_types) != 2
                    or not self._same_runtime_type(parameter_types[1], element_type)
                    or not self._same_runtime_type(function.return_type, list_type)
                ):
                    raise JitError(
                        f"invalid standard-library signature for '{function.name}'"
                    )
                callback_type = ctypes.CFUNCTYPE(
                    list_ctype,
                    list_ctype,
                    element_ctype,
                )

                def push(raw_list: Any, raw_value: Any) -> int:
                    values = self._list_for_handle(raw_list, create=True)
                    assert values is not None
                    values.append(self._decode_value(raw_value, element_type))
                    return self._store_list(values)

                return callback_type(self._guard(push, 0))

            if kind == "list_len":
                if (
                    len(parameter_types) != 1
                    or not self._is_named_type(function.return_type, "usize")
                ):
                    raise JitError(
                        f"invalid standard-library signature for '{function.name}'"
                    )
                callback_type = ctypes.CFUNCTYPE(
                    self._ctype(function.return_type),
                    list_ctype,
                )

                def length(raw_list: Any) -> int:
                    values = self._list_for_handle(raw_list)
                    return len(values) if values is not None else 0

                return callback_type(self._guard(length, 0))

            if kind == "list_get":
                if (
                    len(parameter_types) != 2
                    or not self._is_named_type(parameter_types[1], "usize")
                    or not self._same_runtime_type(function.return_type, element_type)
                ):
                    raise JitError(
                        f"invalid standard-library signature for '{function.name}'"
                    )
                callback_type = ctypes.CFUNCTYPE(
                    element_ctype,
                    list_ctype,
                    self._ctype(parameter_types[1]),
                )

                def get(raw_list: Any, raw_index: Any) -> Any:
                    values = self._list_for_handle(raw_list)
                    if values is None:
                        raise IndexError("list index out of range")
                    value = values[int(raw_index)]
                    return self.prepare_argument(value, element_type)

                return callback_type(
                    self._guard(get, self._callback_fallback(element_type))
                )

            if kind == "list_set":
                if (
                    len(parameter_types) != 3
                    or not self._is_named_type(parameter_types[1], "usize")
                    or not self._same_runtime_type(parameter_types[2], element_type)
                    or self._ctype(function.return_type) is not None
                ):
                    raise JitError(
                        f"invalid standard-library signature for '{function.name}'"
                    )
                callback_type = ctypes.CFUNCTYPE(
                    None,
                    list_ctype,
                    self._ctype(parameter_types[1]),
                    element_ctype,
                )

                def set_item(
                    raw_list: Any,
                    raw_index: Any,
                    raw_value: Any,
                ) -> None:
                    values = self._list_for_handle(raw_list)
                    if values is None:
                        raise IndexError("list index out of range")
                    values[int(raw_index)] = self._decode_value(
                        raw_value,
                        element_type,
                    )

                return callback_type(self._guard(set_item, None))

            if kind == "list_pop":
                if (
                    len(parameter_types) != 1
                    or not self._same_runtime_type(function.return_type, element_type)
                ):
                    raise JitError(
                        f"invalid standard-library signature for '{function.name}'"
                    )
                callback_type = ctypes.CFUNCTYPE(element_ctype, list_ctype)

                def pop(raw_list: Any) -> Any:
                    values = self._list_for_handle(raw_list)
                    if not values:
                        raise IndexError("pop from empty List")
                    return self.prepare_argument(values.pop(), element_type)

                return callback_type(
                    self._guard(pop, self._callback_fallback(element_type))
                )

        if not parameter_types:
            raise JitError(
                f"invalid standard-library signature for '{function.name}'"
            )
        type_arguments = self._collection_arguments(
            parameter_types[0],
            "Map",
            2,
        )
        if type_arguments is None:
            raise JitError(
                f"invalid standard-library signature for '{function.name}'"
            )
        map_type = parameter_types[0]
        key_type, value_type = type_arguments
        map_ctype = self._ctype(map_type)
        key_ctype = self._ctype(key_type)
        value_ctype = self._ctype(value_type)

        if kind == "map_put":
            if (
                len(parameter_types) != 3
                or not self._same_runtime_type(parameter_types[1], key_type)
                or not self._same_runtime_type(parameter_types[2], value_type)
                or not self._same_runtime_type(function.return_type, map_type)
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                map_ctype,
                map_ctype,
                key_ctype,
                value_ctype,
            )

            def put(raw_map: Any, raw_key: Any, raw_value: Any) -> int:
                values = self._map_for_handle(raw_map, create=True)
                assert values is not None
                key = self._decode_value(raw_key, key_type)
                values[key] = self._decode_value(raw_value, value_type)
                return self._store_map(values)

            return callback_type(self._guard(put, 0))

        if kind == "map_len":
            if (
                len(parameter_types) != 1
                or not self._is_named_type(function.return_type, "usize")
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                self._ctype(function.return_type),
                map_ctype,
            )

            def length_map(raw_map: Any) -> int:
                values = self._map_for_handle(raw_map)
                return len(values) if values is not None else 0

            return callback_type(self._guard(length_map, 0))

        if kind in ("map_contains", "map_remove"):
            if (
                len(parameter_types) != 2
                or not self._same_runtime_type(parameter_types[1], key_type)
                or not self._is_named_type(function.return_type, "bool")
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                self._ctype(function.return_type),
                map_ctype,
                key_ctype,
            )

            def contains(raw_map: Any, raw_key: Any) -> bool:
                values = self._map_for_handle(raw_map)
                if values is None:
                    return False
                return self._decode_value(raw_key, key_type) in values

            def remove(raw_map: Any, raw_key: Any) -> bool:
                values = self._map_for_handle(raw_map)
                if values is None:
                    return False
                key = self._decode_value(raw_key, key_type)
                if key not in values:
                    return False
                del values[key]
                return True

            callback = contains if kind == "map_contains" else remove
            return callback_type(self._guard(callback, False))

        if kind == "map_get":
            if (
                len(parameter_types) != 2
                or not self._same_runtime_type(parameter_types[1], key_type)
                or not self._same_runtime_type(function.return_type, value_type)
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                value_ctype,
                map_ctype,
                key_ctype,
            )

            def get_map_value(raw_map: Any, raw_key: Any) -> Any:
                values = self._map_for_handle(raw_map)
                key = self._decode_value(raw_key, key_type)
                if values is None or key not in values:
                    raise JitError(f"Map has no key {key!r}")
                return self.prepare_argument(values[key], value_type)

            return callback_type(
                self._guard(get_map_value, self._callback_fallback(value_type))
            )

        raise JitError(f"unsupported collection runtime function '{function.name}'")

    def _make_callback(self, function: IrFunction, kind: str) -> Any:
        if kind.startswith(("list_", "map_")):
            return self._make_collection_callback(function, kind)
        parameter_types = tuple(parameter.type for parameter in function.params)
        if kind in (
            "path_join",
            "path_parent",
            "path_parent_cstr",
            "path_filename",
            "path_module_file",
            "path_exists",
        ):
            expected_parameters = 2 if kind == "path_join" else 1
            expected_return = (
                self._is_named_type(function.return_type, "bool")
                if kind == "path_exists"
                else self._is_string(function.return_type)
            )
            if (
                len(parameter_types) != expected_parameters
                or not all(
                    (
                        self._is_byte_pointer(type_)
                        if kind == "path_parent_cstr"
                        else self._is_string(type_)
                    )
                    for type_ in parameter_types
                )
                or not expected_return
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                ctypes.c_bool if kind == "path_exists" else ctypes.c_void_p,
                *([ctypes.c_void_p] * expected_parameters),
            )

            def path_operation(*raw_values: Any) -> Any:
                if any(not raw_value for raw_value in raw_values):
                    raise ValueError("path arguments must not be null")
                values = [
                    os.fsdecode(ctypes.string_at(raw_value))
                    for raw_value in raw_values
                ]
                if kind == "path_join":
                    result = os.path.join(values[0], values[1])
                elif kind in ("path_parent", "path_parent_cstr"):
                    result = os.path.dirname(values[0]) or "."
                elif kind == "path_filename":
                    result = os.path.basename(values[0])
                elif kind == "path_module_file":
                    parts = values[0].split("::")
                    if any(
                        not part
                        or any(character in part for character in ":/\\.")
                        for part in parts
                    ):
                        raise ValueError("invalid module path")
                    result = os.path.join(*parts) + ".pl"
                else:
                    return Path(values[0]).exists()
                buffer = ctypes.create_string_buffer(os.fsencode(result))
                self.buffers.append(buffer)
                return ctypes.addressof(buffer)

            fallback: Any = False if kind == "path_exists" else self._empty_string_pointer()
            return callback_type(self._guard(path_operation, fallback))

        if kind in ("print", "println", "eprint", "eprintln"):
            if len(parameter_types) != 1 or function.return_type.kind != "void":
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            value_type = parameter_types[0]
            callback_type = ctypes.CFUNCTYPE(None, self._ctype(value_type))

            def write_value(raw_value: Any) -> None:
                value = self._decode_value(raw_value, value_type)
                stream = (
                    sys.stderr
                    if kind in ("eprint", "eprintln")
                    else sys.stdout
                )
                stream.write(self._format_value(value, value_type))
                if kind in ("println", "eprintln"):
                    stream.write("\n")
                stream.flush()

            return callback_type(self._guard(write_value, None))

        if kind == "read_file":
            if (
                len(parameter_types) != 1
                or not self._is_byte_pointer(parameter_types[0])
                or not self._is_string(function.return_type)
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                ctypes.c_void_p,
                ctypes.c_void_p,
            )

            def read_file(raw_path: Any) -> int:
                if not raw_path:
                    raise ValueError("file path must not be null")
                path = os.fsdecode(ctypes.string_at(raw_path))
                contents = Path(path).read_bytes()
                if b"\0" in contents:
                    raise ValueError("file contains an embedded NUL byte")
                buffer = ctypes.create_string_buffer(contents)
                self.buffers.append(buffer)
                return ctypes.addressof(buffer)

            return callback_type(
                self._guard(read_file, self._empty_string_pointer())
            )

        if kind == "read_file_path":
            if (
                len(parameter_types) != 1
                or not self._is_string(parameter_types[0])
                or not self._is_string(function.return_type)
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                ctypes.c_void_p,
                ctypes.c_void_p,
            )

            def read_file_path(raw_path: Any) -> int:
                if not raw_path:
                    raise ValueError("file path must not be null")
                path = os.fsdecode(ctypes.string_at(raw_path))
                contents = Path(path).read_bytes()
                if b"\0" in contents:
                    raise ValueError("file contains an embedded NUL byte")
                buffer = ctypes.create_string_buffer(contents)
                self.buffers.append(buffer)
                return ctypes.addressof(buffer)

            return callback_type(
                self._guard(read_file_path, self._empty_string_pointer())
            )

        if kind == "write_file":
            if (
                len(parameter_types) != 2
                or not self._is_byte_pointer(parameter_types[0])
                or not self._is_string(parameter_types[1])
                or function.return_type.kind != "void"
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                None,
                ctypes.c_void_p,
                ctypes.c_void_p,
            )

            def write_file(raw_path: Any, raw_contents: Any) -> None:
                if not raw_path or not raw_contents:
                    raise ValueError("file path and contents must not be null")
                path = os.fsdecode(ctypes.string_at(raw_path))
                contents = ctypes.string_at(raw_contents)
                Path(path).write_bytes(contents)

            return callback_type(self._guard(write_file, None))

        if kind == "byte_length":
            if (
                len(parameter_types) != 1
                or not self._is_string(parameter_types[0])
                or not self._is_named_type(function.return_type, "usize")
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                ctypes.c_size_t,
                ctypes.c_void_p,
            )

            def byte_length(raw_value: Any) -> int:
                if not raw_value:
                    raise ValueError("string value must not be null")
                return len(ctypes.string_at(raw_value))

            return callback_type(self._guard(byte_length, 0))

        if kind == "string_slice":
            if (
                len(parameter_types) != 3
                or not self._is_string(parameter_types[0])
                or not self._is_named_type(parameter_types[1], "usize")
                or not self._is_named_type(parameter_types[2], "usize")
                or not self._is_string(function.return_type)
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_size_t,
                ctypes.c_size_t,
            )

            def slice_string(
                raw_value: Any,
                raw_start: Any,
                raw_length: Any,
            ) -> int:
                if not raw_value:
                    raise ValueError("string value must not be null")
                value = ctypes.string_at(raw_value)
                start = int(raw_start)
                length = int(raw_length)
                if start > len(value) or length > len(value) - start:
                    raise IndexError("string slice range is out of bounds")
                buffer = ctypes.create_string_buffer(value[start : start + length])
                self.buffers.append(buffer)
                return ctypes.addressof(buffer)

            return callback_type(
                self._guard(
                    slice_string,
                    self._empty_string_pointer(),
                )
            )

        if kind == "string_concat":
            if (
                len(parameter_types) != 2
                or not self._is_string(parameter_types[0])
                or not self._is_string(parameter_types[1])
                or not self._is_string(function.return_type)
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
            )

            def concat_strings(raw_left: Any, raw_right: Any) -> int:
                if not raw_left or not raw_right:
                    raise ValueError("string values must not be null")
                value = (
                    ctypes.string_at(raw_left)
                    + ctypes.string_at(raw_right)
                )
                buffer = ctypes.create_string_buffer(value)
                self.buffers.append(buffer)
                return ctypes.addressof(buffer)

            return callback_type(
                self._guard(
                    concat_strings,
                    self._empty_string_pointer(),
                )
            )

        if kind == "format":
            if (
                len(parameter_types) != 2
                or not self._is_string(parameter_types[0])
                or not self._is_string(function.return_type)
            ):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            value_type = parameter_types[1]
            callback_type = ctypes.CFUNCTYPE(
                ctypes.c_void_p,
                self._ctype(parameter_types[0]),
                self._ctype(value_type),
            )

            def format_value(raw_template: Any, raw_value: Any) -> int:
                template = self._decode_value(raw_template, parameter_types[0])
                value = self._decode_value(raw_value, value_type)
                rendered = self._format_value(value, value_type)
                result = (
                    template.replace("{}", rendered, 1)
                    if "{}" in template
                    else template + rendered
                )
                buffer = ctypes.create_string_buffer(result.encode("utf-8"))
                self.buffers.append(buffer)
                return ctypes.addressof(buffer)

            return callback_type(
                self._guard(
                    format_value,
                    self._empty_string_pointer(),
                )
            )

        if kind == "read_line":
            if parameter_types or not self._is_string(function.return_type):
                raise JitError(
                    f"invalid standard-library signature for '{function.name}'"
                )
            callback_type = ctypes.CFUNCTYPE(ctypes.c_void_p)

            def read_line() -> int:
                line = sys.stdin.readline()
                if line.endswith("\n"):
                    line = line[:-1]
                if line.endswith("\r"):
                    line = line[:-1]
                buffer = ctypes.create_string_buffer(line.encode("utf-8"))
                self.buffers.append(buffer)
                return ctypes.addressof(buffer)

            return callback_type(
                self._guard(read_line, self._empty_string_pointer())
            )

        raise JitError(f"unsupported runtime function '{function.name}'")

    def _guard(
        self,
        callback: Callable[..., Any],
        fallback: Any,
    ) -> Callable[..., Any]:
        def guarded(*args: Any) -> Any:
            try:
                return callback(*args)
            except Exception as error:
                self.errors.append(error)
                return fallback

        return guarded

    def _is_string(self, type_: IrType) -> bool:
        resolved = _resolve_runtime_type(type_, self.module)
        return resolved.kind == "named" and resolved.name == "std::string"

    def _is_byte_pointer(self, type_: IrType) -> bool:
        resolved = _resolve_runtime_type(type_, self.module)
        if resolved.kind != "ptr" or len(resolved.arguments) != 1:
            return False
        pointee = _resolve_runtime_type(resolved.arguments[0], self.module)
        return pointee.kind == "named" and pointee.name == "u8"

    def _ctype(self, type_: IrType) -> Any:
        resolved = _resolve_runtime_type(type_, self.module)
        if resolved.kind == "void" or (
            resolved.kind == "named" and resolved.name == "void"
        ):
            return None
        if resolved.kind == "enum":
            return ctypes.c_int32
        if resolved.kind in ("ptr", "func"):
            return ctypes.c_void_p
        if resolved.kind != "named":
            raise JitError(
                f"host runtime does not support values of type '{type_}'"
            )
        if resolved.arguments:
            return ctypes.c_void_p
        if resolved.name in _INTEGER_CTYPES:
            return _INTEGER_CTYPES[resolved.name]
        if resolved.name == "bool":
            return ctypes.c_bool
        if resolved.name == "char":
            return ctypes.c_int32
        if resolved.name in ("usize", "isize"):
            return ctypes.c_size_t if resolved.name == "usize" else ctypes.c_ssize_t
        if resolved.name in ("std::string", "null"):
            return ctypes.c_void_p
        if resolved.name == "f32":
            return ctypes.c_float
        if resolved.name == "f64":
            return ctypes.c_double
        if resolved.name == "f16":
            raise JitError("host runtime callbacks do not support f16 values")
        raise JitError(
            f"host runtime does not support values of type '{type_}'"
        )

    def _decode_value(self, value: Any, type_: IrType) -> Any:
        resolved = _resolve_runtime_type(type_, self.module)
        if self._is_string(type_):
            return "" if not value else ctypes.string_at(value).decode("utf-8")
        if resolved.kind == "enum":
            return int(value or 0)
        if resolved.kind in ("ptr", "func"):
            return int(value or 0)
        if resolved.kind == "named":
            if resolved.name == "bool":
                return bool(value)
            if resolved.name == "char":
                codepoint = int(value)
                if not 0 <= codepoint <= 0x10FFFF:
                    raise ValueError(f"invalid Unicode code point {codepoint}")
                return chr(codepoint)
            if resolved.arguments or resolved.name == "null":
                return int(value or 0)
        return value

    def _format_value(self, value: Any, type_: IrType) -> str:
        resolved = _resolve_runtime_type(type_, self.module)
        if self._is_string(type_):
            return value
        if resolved.kind == "enum":
            return str(value)
        if resolved.kind in ("ptr", "func"):
            return "null" if not value else f"0x{value:x}"
        if resolved.kind == "named":
            if resolved.name == "bool":
                return "true" if value else "false"
            if resolved.name == "char":
                return value
            if resolved.arguments or resolved.name == "null":
                return "null" if not value else f"0x{value:x}"
            return str(value)
        raise JitError(f"cannot format a runtime value of type '{type_}'")

    def prepare_argument(self, value: Any, type_: IrType) -> Any:
        resolved = _resolve_runtime_type(type_, self.module)
        if self._is_string(type_):
            if not isinstance(value, str):
                raise JitError(f"expected a Python string for argument of type '{type_}'")
            buffer = ctypes.create_string_buffer(value.encode("utf-8"))
            self.buffers.append(buffer)
            return ctypes.addressof(buffer)
        if resolved.kind == "named" and resolved.name == "char":
            if isinstance(value, str):
                if len(value) != 1:
                    raise JitError("char arguments must contain exactly one character")
                return ord(value)
        if resolved.kind in ("ptr", "func") or (
            resolved.kind == "named" and resolved.arguments
        ):
            return None if value is None else int(value)
        return value


def run_module(
    module: IrModule,
    entry_point: str = "main",
    arguments: Sequence[Any] = (),
    *,
    program_arguments: Sequence[str] | None = None,
    libraries: Sequence[str | Path] = (),
    library_paths: Sequence[str | Path] = (),
) -> Any:
    """JIT-run an IR function with host runtime and C ABI library functions.

    ``libraries`` names shared libraries available to unannotated external
    declarations. A declaration's ``@link`` metadata selects its own library.
    Static libraries are only supported by native executable linking.
    ``program_arguments`` supplies a complete ``argv`` sequence, including
    ``argv[0]``, to an entry function with the ``(i32, **u8)`` signature.
    """

    entry = module.functions.get(entry_point)
    if entry is None or not entry.blocks:
        raise JitError(f"entry function '{entry_point}' is not defined")
    call_arguments: Sequence[Any] = arguments
    argument_buffers: list[Any] = []
    argv_array: Any = None
    if program_arguments is not None:
        if arguments:
            raise JitError(
                "cannot combine explicit entry arguments with program_arguments"
            )
        if not entry.params:
            if len(program_arguments) > 1:
                raise JitError(
                    f"entry function '{entry_point}' does not accept program arguments"
                )
            call_arguments = ()
        elif (
            len(entry.params) == 2
            and _is_named_runtime_type(entry.params[0].type, "i32", module)
            and _is_argv_runtime_type(entry.params[1].type, module)
        ):
            try:
                encoded_arguments = [
                    os.fsencode(argument)
                    for argument in program_arguments
                ]
            except (TypeError, UnicodeEncodeError) as error:
                raise JitError(f"invalid program argument: {error}") from error
            if any(b"\0" in argument for argument in encoded_arguments):
                raise JitError("program arguments must not contain NUL bytes")
            argument_buffers = [
                ctypes.create_string_buffer(argument)
                for argument in encoded_arguments
            ]
            argv_array = (ctypes.c_void_p * (len(argument_buffers) + 1))()
            for index, buffer in enumerate(argument_buffers):
                argv_array[index] = ctypes.addressof(buffer)
            argv_array[len(argument_buffers)] = None
            call_arguments = (
                len(argument_buffers),
                ctypes.addressof(argv_array),
            )
        else:
            raise JitError(
                f"entry function '{entry_point}' can receive program arguments "
                "only with the `(i32, **u8)` signature"
            )
    if len(call_arguments) != len(entry.params):
        raise JitError(
            f"entry function '{entry_point}' expects {len(entry.params)} arguments, "
            f"got {len(call_arguments)}"
        )

    try:
        runtime = _HostRuntime(module, library_paths)
    except (ForeignFunctionError, OSError) as error:
        raise JitError(str(error)) from error
    runtime.register_callbacks()
    referenced = referenced_external_functions(module)
    foreign_functions = referenced_foreign_functions(module)
    if "debug::print" in referenced:
        raise JitError(
            "no host runtime implementation for external function(s): debug::print"
        )
    try:
        for _, function in foreign_functions:
            validate_c_abi_function(function, module)
    except ForeignFunctionError as error:
        raise JitError(str(error)) from error
    foreign_symbols = runtime.resolve_foreign_symbols(
        foreign_functions,
        libraries,
    )

    llvm_ir = emit_llvm_ir(module)
    try:
        llvm_module = binding.parse_assembly(llvm_ir)
        llvm_module.verify()
        target_machine = _create_target_machine()
        backing_module = binding.parse_assembly("")
        with _JIT_LOCK:
            _JIT_FOREIGN_LIBRARY_HANDLES.extend(runtime.foreign_handles)
            for name, callback in runtime.callbacks.items():
                binding.add_symbol(
                    name,
                    ctypes.cast(callback, ctypes.c_void_p).value,
                )
            for name, address in foreign_symbols.items():
                binding.add_symbol(name, address)
            engine = binding.create_mcjit_compiler(backing_module, target_machine)
            engine.add_module(llvm_module)
            engine.finalize_object()
            engine.run_static_constructors()
            address = engine.get_function_address(entry_point)
            if not address:
                raise JitError(
                    f"JIT did not produce an address for entry function '{entry_point}'"
                )
            argument_types = [
                runtime._ctype(parameter.type)
                for parameter in entry.params
            ]
            return_type = runtime._ctype(entry.return_type)
            entry_function = ctypes.CFUNCTYPE(
                return_type,
                *argument_types,
            )(address)
            prepared_arguments = [
                runtime.prepare_argument(value, parameter.type)
                for value, parameter in zip(call_arguments, entry.params)
            ]
            try:
                result = entry_function(*prepared_arguments)
            finally:
                engine.run_static_destructors()
    except JitError:
        raise
    except (RuntimeError, ValueError) as error:
        raise JitError(f"JIT execution failed: {error}") from error

    if runtime.errors:
        error = runtime.errors[0]
        raise JitError(f"host runtime callback failed: {error}") from error
    return runtime._decode_value(result, entry.return_type)
