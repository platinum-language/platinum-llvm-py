"""Runtime symbols and references shared by the LLVM backend and runtimes."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from platinum.ir.module import IrModule, IrType, IrValue


def debug_print_symbol(argument_types: Sequence[IrType]) -> str:
    signature = "\0".join(str(type_) for type_ in argument_types)
    digest = hashlib.sha256(
        f"platinum-debug-print\0{signature}".encode("utf-8")
    ).hexdigest()[:24]
    return f"__platinum_debug_print_{digest}"


def runtime_function_kind(name: str) -> str | None:
    if name == "std::path::__runtime_join":
        return "path_join"
    if name == "std::path::__runtime_parent":
        return "path_parent"
    if name == "std::path::__runtime_parent_cstr":
        return "path_parent_cstr"
    if name == "std::path::__runtime_filename":
        return "path_filename"
    if name == "std::path::__runtime_module_file":
        return "path_module_file"
    if name == "std::path::__runtime_exists":
        return "path_exists"
    if name == "std::io::__runtime_read_line":
        return "read_line"
    if name == "std::io::__runtime_read_file":
        return "read_file"
    if name == "std::io::__runtime_read_file_path":
        return "read_file_path"
    if name == "std::io::__runtime_write_file":
        return "write_file"
    if name == "std::io::__runtime_byte_length":
        return "byte_length"
    if name == "std::io::__runtime_slice":
        return "string_slice"
    if name == "std::io::__runtime_concat":
        return "string_concat"
    if name.startswith("std::io::__runtime_print__"):
        return "print"
    if name.startswith("std::io::__runtime_println__"):
        return "println"
    if name.startswith("std::io::__runtime_eprint__"):
        return "eprint"
    if name.startswith("std::io::__runtime_eprintln__"):
        return "eprintln"
    if name.startswith("std::io::__runtime_format__"):
        return "format"
    for collection_function in (
        "list_push",
        "list_len",
        "list_get",
        "list_set",
        "list_pop",
        "map_put",
        "map_len",
        "map_contains",
        "map_get",
        "map_remove",
    ):
        if name.startswith(
            f"std::collections::__runtime_{collection_function}__"
        ):
            return collection_function
    return None


def referenced_external_functions(module: IrModule) -> set[str]:
    referenced: set[str] = set()
    for function in module.functions.values():
        for block in function.blocks:
            for instruction in block.instructions:
                if instruction.op in ("call", "function_ref") and instruction.operands:
                    callee = instruction.operands[0]
                    if isinstance(callee, str):
                        referenced.add(callee)
                elif instruction.op == "debug_print":
                    argument_types = [
                        operand.type
                        for operand in instruction.operands
                        if isinstance(operand, IrValue)
                    ]
                    referenced.add(debug_print_symbol(argument_types))
    return referenced
