"""Internal representation (IR) for Platinum.

The IR sits between the semantic AST and the LLVM backend. It is
intentionally small at first: types, values, instructions, blocks,
functions, and modules, plus a stable textual printer for debugging. AST
lowering supports local values, arithmetic, direct calls, default arguments,
returns, conditional branches, short-circuit logic, ternary expressions, and
the current loop statements.
"""

from platinum.ir.module import (
    IrType,
    IrValue,
    IrInstruction,
    IrBlock,
    IrFunction,
    IrModule,
    IrPhiIncoming,
    print_ir,
)
from platinum.ir.lower import IrLoweringError, lower_module, lower_project
from platinum.ir.llvm_backend import (
    LLVMBackendError,
    emit_llvm_ir,
    emit_object,
    verify_llvm_ir,
)
from platinum.ir.jit import JitError, run_module
from platinum.ir.native_runtime import NativeLinkError, link_executable

__all__ = [
    "IrType",
    "IrValue",
    "IrInstruction",
    "IrBlock",
    "IrFunction",
    "IrModule",
    "IrPhiIncoming",
    "print_ir",
    "IrLoweringError",
    "lower_module",
    "lower_project",
    "LLVMBackendError",
    "emit_llvm_ir",
    "emit_object",
    "verify_llvm_ir",
    "JitError",
    "run_module",
    "NativeLinkError",
    "link_executable",
]
