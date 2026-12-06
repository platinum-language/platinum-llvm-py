"""LLVM IR and native object emission for Platinum's custom IR."""

from __future__ import annotations

import ast as python_ast
from typing import Any

from llvmlite import binding, ir

from platinum.diagnostics import Diagnostic
from platinum.ir.module import (
    IrBlock,
    IrFunction,
    IrInstruction,
    IrModule,
    IrPhiIncoming,
    IrType,
    IrValue,
)
from platinum.ir.runtime_symbols import debug_print_symbol


_INTEGER_WIDTHS = {
    "i8": 8,
    "i16": 16,
    "i32": 32,
    "i64": 64,
    "u8": 8,
    "u16": 16,
    "u32": 32,
    "u64": 64,
}
_FLOAT_WIDTHS = {"f16": 16, "f32": 32, "f64": 64}
_COMPARISON_OPERATORS = {"==", "!=", "<", "<=", ">", ">="}
_LLVM_INITIALIZED = False


class LLVMBackendError(ValueError):
    """Raised when the custom IR cannot be represented as valid LLVM IR."""

    def __init__(
        self,
        message: str,
        *,
        diagnostic: Diagnostic | None = None,
    ) -> None:
        super().__init__(message)
        self.diagnostic = diagnostic or Diagnostic(message, code="E3000")


def _initialize_llvm() -> None:
    global _LLVM_INITIALIZED
    if _LLVM_INITIALIZED:
        return
    try:
        binding.initialize_native_target()
        binding.initialize_native_asmprinter()
    except RuntimeError as error:
        raise LLVMBackendError(f"failed to initialize the native LLVM target: {error}") from error
    _LLVM_INITIALIZED = True


def _parse_and_verify(llvm_ir: str) -> binding.ModuleRef:
    _initialize_llvm()
    try:
        module_ref = binding.parse_assembly(llvm_ir)
        module_ref.verify()
    except (RuntimeError, ValueError) as error:
        raise LLVMBackendError(f"LLVM IR verification failed: {error}") from error
    return module_ref


def _create_target_machine() -> binding.TargetMachine:
    _initialize_llvm()
    try:
        target = binding.Target.from_triple(binding.get_default_triple())
        return target.create_target_machine(codemodel="default")
    except (RuntimeError, ValueError) as error:
        raise LLVMBackendError(f"failed to create the native LLVM target: {error}") from error


def verify_llvm_ir(llvm_ir: str) -> None:
    """Parse and run LLVM's verifier against textual LLVM IR."""

    _parse_and_verify(llvm_ir)


def emit_llvm_ir(module: IrModule) -> str:
    """Translate a Platinum IR module to verified textual LLVM IR."""

    return _LLVMEmitter(module).emit()


def emit_object(module: IrModule) -> bytes:
    """Compile a Platinum IR module into a native object-file byte string."""

    return _LLVMEmitter(module).emit_object()


class _LLVMEmitter:
    def __init__(self, source_module: IrModule) -> None:
        _initialize_llvm()
        self.source_module = source_module
        self.llvm_module = ir.Module(name=source_module.name)
        self.target_machine = _create_target_machine()
        self.llvm_module.triple = self.target_machine.triple
        self.llvm_module.data_layout = str(self.target_machine.target_data)
        self.llvm_functions: dict[str, ir.Function] = {}
        self.llvm_blocks: dict[str, dict[str, ir.Block]] = {}
        self.string_globals: dict[str, ir.GlobalVariable] = {}
        self.next_string = 0
        self.types_being_defined: set[str] = set()
        self.aliases_being_resolved: list[str] = []
        self.module_ref: binding.ModuleRef | None = None

    def emit(self) -> str:
        if self.source_module.globals:
            names = ", ".join(sorted(self.source_module.globals))
            raise LLVMBackendError(f"global variables are not supported by LLVM emission: {names}")

        self._declare_functions()
        for function in self.source_module.functions.values():
            if function.blocks:
                self._emit_function(function)

        text = str(self.llvm_module)
        self.module_ref = _parse_and_verify(text)
        return text

    def emit_object(self) -> bytes:
        self.emit()
        if self.module_ref is None:
            raise LLVMBackendError("LLVM module was not verified before object emission")
        try:
            return self.target_machine.emit_object(self.module_ref)
        except (RuntimeError, ValueError) as error:
            raise LLVMBackendError(f"native object emission failed: {error}") from error

    def _declare_functions(self) -> None:
        external_declarations: dict[str, tuple[ir.Function, IrFunction]] = {}
        for function in self.source_module.functions.values():
            if function.name == "debug::print":
                raise LLVMBackendError("'debug::print' is reserved for the built-in variadic printer")
            llvm_type = ir.FunctionType(
                self._llvm_type(function.return_type),
                [self._llvm_type(parameter.type) for parameter in function.params],
            )
            llvm_name = function.external_name or function.name
            previous = external_declarations.get(llvm_name)
            if previous is not None:
                previous_function, previous_source = previous
                if str(previous_function.function_type) != str(llvm_type):
                    raise LLVMBackendError(
                        f"C symbol '{llvm_name}' is declared with incompatible signatures"
                    )
                if (
                    previous_source.link_library != function.link_library
                    or previous_source.link_kind != function.link_kind
                ):
                    raise LLVMBackendError(
                        f"C symbol '{llvm_name}' has conflicting library metadata"
                    )
                self.llvm_functions[function.name] = previous_function
                continue
            if llvm_name in self.llvm_module.globals:
                raise LLVMBackendError(
                    f"LLVM symbol '{llvm_name}' is declared more than once"
                )
            llvm_function = ir.Function(
                self.llvm_module,
                llvm_type,
                name=llvm_name,
            )
            parameter_keys: set[str] = set()
            for parameter, argument in zip(function.params, llvm_function.args):
                key = self._value_key(parameter.name)
                if key in parameter_keys:
                    raise LLVMBackendError(
                        f"function '{function.name}' has duplicate parameter value '{parameter.name}'"
                    )
                parameter_keys.add(key)
                argument.name = self._llvm_name(parameter.name)
                if (
                    function.external_name is not None
                    and self._is_boolean_type(parameter.type)
                ):
                    argument.attributes.add("zeroext")
            if (
                function.external_name is not None
                and self._is_boolean_type(function.return_type)
            ):
                llvm_function.return_value.attributes.add("zeroext")
            if function.external_name is not None:
                external_declarations[llvm_name] = (llvm_function, function)
            self.llvm_functions[function.name] = llvm_function

    def _is_boolean_type(self, type_: IrType) -> bool:
        llvm_type = self._llvm_type(type_)
        return isinstance(llvm_type, ir.IntType) and llvm_type.width == 1

    def _emit_function(self, function: IrFunction) -> None:
        llvm_function = self.llvm_functions[function.name]
        self._validate_function(function)
        blocks = {
            block.name: llvm_function.append_basic_block(block.name)
            for block in function.blocks
        }
        self.llvm_blocks[function.name] = blocks
        values: dict[str, ir.Value] = {}
        for parameter, argument in zip(function.params, llvm_function.args):
            self._bind_value(function, None, parameter, argument, values)

        pending_phis: list[tuple[ir.PhiInstr, list[IrPhiIncoming]]] = []
        for source_block in function.blocks:
            builder = ir.IRBuilder(blocks[source_block.name])
            for instruction in source_block.instructions:
                value = self._emit_instruction(
                    function,
                    source_block,
                    instruction,
                    builder,
                    values,
                    pending_phis,
                )
                if instruction.result is not None:
                    if value is None:
                        self._instruction_error(
                            function,
                            source_block,
                            instruction,
                            "instruction declares a result but emitted no value",
                        )
                    self._bind_value(
                        function,
                        source_block,
                        instruction.result,
                        value,
                        values,
                        instruction,
                    )
                elif value is not None:
                    self._instruction_error(
                        function,
                        source_block,
                        instruction,
                        "instruction emitted a result without declaring one",
                    )

        for phi, incoming_values in pending_phis:
            for incoming in incoming_values:
                value = self._lookup_value(function, None, incoming.value, values)
                predecessor = blocks.get(incoming.block_name)
                if predecessor is None:
                    raise LLVMBackendError(
                        f"function '{function.name}' phi refers to unknown block "
                        f"'{incoming.block_name}'"
                    )
                phi.add_incoming(value, predecessor)

    def _validate_function(self, function: IrFunction) -> None:
        block_names = [block.name for block in function.blocks]
        if len(set(block_names)) != len(block_names):
            raise LLVMBackendError(f"function '{function.name}' contains duplicate basic-block names")
        known_blocks = set(block_names)
        value_names = {
            self._value_key(parameter.name)
            for parameter in function.params
        }
        for block in function.blocks:
            if not block.instructions:
                raise LLVMBackendError(
                    f"function '{function.name}' contains empty basic block '{block.name}'"
                )
            terminators = [
                index
                for index, instruction in enumerate(block.instructions)
                if instruction.op in ("ret", "br", "cond_br")
            ]
            if terminators != [len(block.instructions) - 1]:
                raise LLVMBackendError(
                    f"function '{function.name}' block '{block.name}' must have exactly one "
                    "terminator at the end"
                )
            saw_non_phi = False
            for instruction in block.instructions:
                if instruction.op == "phi":
                    if saw_non_phi:
                        raise LLVMBackendError(
                            f"function '{function.name}' block '{block.name}' has a phi "
                            "instruction after a non-phi instruction"
                        )
                else:
                    saw_non_phi = True
                if instruction.result is not None:
                    key = self._value_key(instruction.result.name)
                    if key in value_names:
                        raise LLVMBackendError(
                            f"function '{function.name}' defines value "
                            f"'{instruction.result.name}' more than once"
                        )
                    value_names.add(key)
                if instruction.op == "br":
                    self._validate_branch_target(function, block, instruction, 0, known_blocks)
                elif instruction.op == "cond_br":
                    self._validate_branch_target(function, block, instruction, 1, known_blocks)
                    self._validate_branch_target(function, block, instruction, 2, known_blocks)

    def _validate_branch_target(
        self,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
        index: int,
        known_blocks: set[str],
    ) -> None:
        if index >= len(instruction.operands):
            self._instruction_error(function, block, instruction, "missing branch target")
        target = instruction.operands[index]
        if not isinstance(target, str) or target not in known_blocks:
            self._instruction_error(
                function,
                block,
                instruction,
                f"branch target '{target}' does not name a block in this function",
            )

    def _emit_instruction(
        self,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
        builder: ir.IRBuilder,
        values: dict[str, ir.Value],
        pending_phis: list[tuple[ir.PhiInstr, list[IrPhiIncoming]]],
    ) -> ir.Value | None:
        op = instruction.op
        operands = instruction.operands
        result = instruction.result
        result_name = self._llvm_name(result.name) if result is not None else ""

        if op == "const":
            self._require_arity(function, block, instruction, 1)
            if result is None:
                self._instruction_error(function, block, instruction, "constant requires a result")
            raw = operands[0]
            if not isinstance(raw, str):
                self._instruction_error(function, block, instruction, "constant operand must be text")
            return self._constant(result.type, raw, builder, result_name, function, block, instruction)

        if op == "alloca":
            if result is None or result.type.kind != "ptr" or len(result.type.arguments) != 1:
                self._instruction_error(function, block, instruction, "alloca result must be a typed pointer")
            if operands:
                self._instruction_error(function, block, instruction, "alloca does not accept operands")
            element_type = self._llvm_type(result.type.arguments[0])
            if isinstance(element_type, ir.VoidType):
                self._instruction_error(function, block, instruction, "cannot allocate void")
            return builder.alloca(element_type, name=result_name)

        if op == "load":
            self._require_arity(function, block, instruction, 1)
            if result is None:
                self._instruction_error(function, block, instruction, "load requires a result")
            pointer = self._operand_value(function, block, instruction, operands[0], values)
            return builder.load(
                pointer,
                name=result_name,
                typ=self._llvm_type(result.type),
            )

        if op == "store":
            self._require_arity(function, block, instruction, 2)
            if result is not None:
                self._instruction_error(function, block, instruction, "store cannot have a result")
            value = self._operand_value(function, block, instruction, operands[0], values)
            pointer = self._operand_value(function, block, instruction, operands[1], values)
            builder.store(value, pointer)
            return None

        if op == "zero_init":
            self._require_arity(function, block, instruction, 0)
            if result is None:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "zero initialization requires a result",
                )
            llvm_type = self._llvm_type(result.type)
            if isinstance(llvm_type, ir.VoidType):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "cannot zero-initialize void",
                )
            return ir.Constant(llvm_type, None)

        if op == "make_union":
            self._require_arity(function, block, instruction, 2)
            if (
                result is None
                or result.type.kind != "union"
                or not isinstance(operands[0], str)
                or not isinstance(operands[1], IrValue)
            ):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "union construction requires a union result, alternative index, and value",
                )
            try:
                alternative_index = int(operands[0])
            except ValueError:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"invalid union alternative index '{operands[0]}'",
                )
            if alternative_index < 0 or alternative_index >= len(result.type.arguments):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"union alternative index {alternative_index} is out of range",
                )
            llvm_type = self._llvm_type(result.type)
            if not isinstance(llvm_type, ir.BaseStructType):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "union must be represented by an LLVM struct",
                )
            value = self._operand_value(
                function,
                block,
                instruction,
                operands[1],
                values,
            )
            expected_type = self._llvm_type(
                result.type.arguments[alternative_index]
            )
            if value.type != expected_type:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"union value has type '{operands[1].type}', expected "
                    f"'{result.type.arguments[alternative_index]}'",
                )
            aggregate: ir.Value = ir.Constant(llvm_type, None)
            aggregate = builder.insert_value(
                aggregate,
                ir.Constant(ir.IntType(32), alternative_index),
                0,
            )
            return builder.insert_value(
                aggregate,
                value,
                alternative_index + 1,
                name=result_name,
            )

        if op == "make_struct":
            if result is None:
                self._instruction_error(function, block, instruction, "struct construction requires a result")
            llvm_type = self._llvm_type(result.type)
            if not isinstance(llvm_type, ir.BaseStructType):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"struct construction result has non-struct type '{result.type}'",
                )
            self._require_arity(function, block, instruction, len(llvm_type.elements))
            aggregate: ir.Value = ir.Constant(llvm_type, None)
            for index, operand in enumerate(operands):
                if not isinstance(operand, IrValue):
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "struct fields must be IR values",
                    )
                value = self._operand_value(function, block, instruction, operand, values)
                aggregate = builder.insert_value(
                    aggregate,
                    value,
                    index,
                    name=result_name if index == len(operands) - 1 else "",
                )
            return aggregate

        if op == "make_enum":
            if result is None or len(operands) < 2:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "enum construction requires a result, tag, and variant index",
                )
            if not isinstance(operands[0], str) or not isinstance(operands[1], str):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "enum tag and variant index must be integer text",
                )
            try:
                tag = int(operands[0])
                variant_index = int(operands[1])
            except ValueError:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "enum tag and variant index must be integer text",
                )
            llvm_type = self._llvm_type(result.type)
            if not isinstance(llvm_type, ir.BaseStructType):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"enum construction result has non-struct type '{result.type}'",
                )
            if not llvm_type.elements or not isinstance(llvm_type.elements[0], ir.IntType):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "payload enum layout must start with an integer tag",
                )
            if variant_index < 0 or variant_index + 1 >= len(llvm_type.elements):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"enum variant index {variant_index} is out of range",
                )
            payload_type = llvm_type.elements[variant_index + 1]
            if not isinstance(payload_type, ir.BaseStructType):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "enum variant payload must be a struct",
                )
            payload_operands = operands[2:]
            self._require_arity(
                function,
                block,
                instruction,
                len(payload_type.elements) + 2,
            )
            payload: ir.Value = ir.Constant(payload_type, None)
            for index, operand in enumerate(payload_operands):
                if not isinstance(operand, IrValue):
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "enum payload values must be IR values",
                    )
                value = self._operand_value(function, block, instruction, operand, values)
                payload = builder.insert_value(payload, value, index)
            aggregate: ir.Value = ir.Constant(llvm_type, None)
            aggregate = builder.insert_value(
                aggregate,
                ir.Constant(llvm_type.elements[0], tag),
                0,
            )
            return builder.insert_value(
                aggregate,
                payload,
                variant_index + 1,
                name=result_name,
            )

        if op == "extract_value":
            self._require_arity(function, block, instruction, 2)
            if result is None or not isinstance(operands[1], str):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "aggregate extraction requires a result and integer index",
                )
            try:
                index = int(operands[1])
            except ValueError:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"invalid aggregate index '{operands[1]}'",
                )
            aggregate = self._operand_value(function, block, instruction, operands[0], values)
            if isinstance(aggregate.type, ir.BaseStructType):
                element_count = len(aggregate.type.elements)
            elif isinstance(aggregate.type, ir.ArrayType):
                element_count = aggregate.type.count
            else:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"cannot extract a value from aggregate type '{aggregate.type}'",
                )
            if index < 0 or index >= element_count:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"aggregate index {index} is out of range",
                )
            return builder.extract_value(aggregate, index, name=result_name)

        if op == "index_ptr":
            self._require_arity(function, block, instruction, 2)
            if (
                result is None
                or not isinstance(operands[0], IrValue)
                or not isinstance(operands[1], IrValue)
            ):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "index address requires a collection, integer index, and result",
                )
            collection = self._operand_value(
                function,
                block,
                instruction,
                operands[0],
                values,
            )
            index = self._operand_value(
                function,
                block,
                instruction,
                operands[1],
                values,
            )
            if not isinstance(index.type, ir.IntType):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "array index must be an LLVM integer",
                )
            source_type = operands[0].type
            if source_type.kind == "array":
                if not source_type.arguments:
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "array IR type is missing its element type",
                    )
                if not isinstance(collection.type, ir.ArrayType):
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "array IR value has a non-array LLVM type",
                    )
                element_type = self._llvm_type(source_type.arguments[0])
                if collection.type.element != element_type:
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "array element type does not match the IR element type",
                    )
                entry_block = self.llvm_blocks[function.name][function.blocks[0].name]
                entry_builder = ir.IRBuilder(entry_block)
                entry_builder.position_at_start(entry_block)
                slot = entry_builder.alloca(collection.type)
                builder.store(collection, slot)
                pointer = builder.gep(
                    slot,
                    [ir.Constant(ir.IntType(32), 0), index],
                )
            elif source_type.kind == "ptr":
                if not source_type.arguments:
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "pointer IR type is missing its element type",
                    )
                if not isinstance(collection.type, ir.PointerType):
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "pointer IR value has a non-pointer LLVM type",
                    )
                pointee_type = source_type.arguments[0]
                if pointee_type.kind == "array":
                    if not pointee_type.arguments:
                        self._instruction_error(
                            function,
                            block,
                            instruction,
                            "pointed-to array type is missing its element type",
                        )
                    element_type = self._llvm_type(pointee_type.arguments[0])
                    pointer = builder.gep(
                        collection,
                        [ir.Constant(ir.IntType(32), 0), index],
                    )
                else:
                    element_type = self._llvm_type(pointee_type)
                    pointer = builder.gep(collection, [index])
            elif (
                source_type.kind == "named"
                and source_type.name == "std::string"
            ):
                if not isinstance(collection.type, ir.PointerType):
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "string value has a non-pointer LLVM type",
                    )
                element_type = self._llvm_type(IrType("named", "u8"))
                pointer = builder.gep(collection, [index])
            else:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"IR value of type '{source_type}' is not indexable",
                )
            if (
                result.type.kind != "ptr"
                or len(result.type.arguments) != 1
                or element_type != self._llvm_type(result.type.arguments[0])
            ):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"index address result '{result.type}' does not point to "
                    f"the indexed element type '{element_type}'",
                )
            return pointer

        if op == "cast":
            self._require_arity(function, block, instruction, 1)
            if result is None:
                self._instruction_error(function, block, instruction, "cast requires a result")
            value = self._operand_value(function, block, instruction, operands[0], values)
            source_type = operands[0].type
            return self._cast(value, source_type, result.type, builder, result_name, function, block, instruction)

        if op == "binop":
            self._require_arity(function, block, instruction, 2)
            if result is None:
                self._instruction_error(function, block, instruction, "binary operation requires a result")
            left = self._operand_value(function, block, instruction, operands[0], values)
            right = self._operand_value(function, block, instruction, operands[1], values)
            if not isinstance(operands[0], IrValue):
                self._instruction_error(function, block, instruction, "left operand must be an IR value")
            return self._binary(
                instruction.aux,
                left,
                right,
                operands[0].type,
                builder,
                result_name,
                function,
                block,
                instruction,
            )

        if op == "unary":
            self._require_arity(function, block, instruction, 1)
            if result is None or not isinstance(operands[0], IrValue):
                self._instruction_error(function, block, instruction, "unary operation requires a typed value")
            value = self._operand_value(function, block, instruction, operands[0], values)
            return self._unary(
                instruction.aux,
                value,
                operands[0].type,
                result.type,
                builder,
                result_name,
                function,
                block,
                instruction,
            )

        if op == "function_ref":
            self._require_arity(function, block, instruction, 1)
            if result is None or not isinstance(operands[0], str):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "function reference requires a result and function name",
                )
            llvm_function = self.llvm_functions.get(operands[0])
            if llvm_function is None:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"unknown function '{operands[0]}'",
                )
            if llvm_function.type != self._llvm_type(result.type):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"function reference type '{result.type}' does not match "
                    f"function '{operands[0]}'",
                )
            return llvm_function

        if op == "call_indirect":
            if not operands or not isinstance(operands[0], IrValue):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "indirect call must begin with a function value",
                )
            callee_ir_type = operands[0].type
            if callee_ir_type.kind != "func" or not callee_ir_type.arguments:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"indirect call target has non-function type '{callee_ir_type}'",
                )
            parameter_types = callee_ir_type.arguments[:-1]
            return_type = callee_ir_type.arguments[-1]
            self._require_arity(
                function,
                block,
                instruction,
                len(parameter_types) + 1,
            )
            callee = self._operand_value(
                function,
                block,
                instruction,
                operands[0],
                values,
            )
            if callee.type != self._llvm_type(callee_ir_type):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "indirect call target has an invalid LLVM function-pointer type",
                )
            arguments = []
            for operand, parameter_type in zip(
                operands[1:],
                parameter_types,
            ):
                if not isinstance(operand, IrValue):
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "indirect call arguments must be IR values",
                    )
                argument = self._operand_value(
                    function,
                    block,
                    instruction,
                    operand,
                    values,
                )
                if argument.type != self._llvm_type(parameter_type):
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        f"indirect call argument has type '{operand.type}', "
                        f"expected '{parameter_type}'",
                    )
                arguments.append(argument)
            if isinstance(self._llvm_type(return_type), ir.VoidType):
                if result is not None:
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "void indirect call cannot declare a result",
                    )
                builder.call(callee, arguments)
                return None
            if result is None:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "non-void indirect call requires a result",
                )
            if self._llvm_type(result.type) != self._llvm_type(return_type):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"indirect call result has type '{result.type}', "
                    f"expected '{return_type}'",
                )
            return builder.call(callee, arguments, name=result_name)

        if op == "call":
            if not operands or not isinstance(operands[0], str):
                self._instruction_error(function, block, instruction, "call must begin with a function name")
            name = operands[0]
            llvm_function = self.llvm_functions.get(name)
            if llvm_function is None:
                if name != "debug::print":
                    self._instruction_error(function, block, instruction, f"unknown function '{name}'")
                llvm_function = self._declare_debug_print(function, block, instruction)
            arguments = [
                self._operand_value(function, block, instruction, operand, values)
                for operand in operands[1:]
            ]
            call_value = builder.call(
                llvm_function,
                arguments,
                name=result_name,
            )
            if isinstance(llvm_function.function_type.return_type, ir.VoidType):
                if result is not None:
                    self._instruction_error(
                        function,
                        block,
                        instruction,
                        "void call cannot declare a result",
                    )
                return None
            return call_value

        if op == "debug_print":
            if result is not None or not all(
                isinstance(operand, IrValue) for operand in operands
            ):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "debug_print requires typed arguments and cannot have a result",
                )
            arguments = [
                self._operand_value(
                    function,
                    block,
                    instruction,
                    operand,
                    values,
                )
                for operand in operands
            ]
            llvm_function = self._declare_typed_debug_print(
                function,
                block,
                instruction,
                [operand.type for operand in operands],
            )
            builder.call(llvm_function, arguments)
            return None

        if op == "phi":
            if result is None:
                self._instruction_error(function, block, instruction, "phi requires a result")
            if not all(isinstance(item, IrPhiIncoming) for item in operands):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "phi operands must be IrPhiIncoming values",
                )
            phi = builder.phi(self._llvm_type(result.type), name=result_name)
            pending_phis.append((phi, operands))
            return phi

        if op == "ret":
            if result is not None:
                self._instruction_error(function, block, instruction, "return cannot have a result")
            if not operands:
                builder.ret_void()
                return None
            self._require_arity(function, block, instruction, 1)
            value = self._operand_value(function, block, instruction, operands[0], values)
            builder.ret(value)
            return None

        if op == "br":
            self._require_arity(function, block, instruction, 1)
            if result is not None or not isinstance(operands[0], str):
                self._instruction_error(function, block, instruction, "branch requires one block name")
            target = self.llvm_blocks[function.name][operands[0]]
            builder.branch(target)
            return None

        if op == "cond_br":
            self._require_arity(function, block, instruction, 3)
            if result is not None or not isinstance(operands[1], str) or not isinstance(operands[2], str):
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    "conditional branch requires a condition and two block names",
                )
            condition = self._operand_value(function, block, instruction, operands[0], values)
            if condition.type != ir.IntType(1):
                self._instruction_error(function, block, instruction, "branch condition must be bool/i1")
            true_block = self.llvm_blocks[function.name][operands[1]]
            false_block = self.llvm_blocks[function.name][operands[2]]
            builder.cbranch(condition, true_block, false_block)
            return None

        self._instruction_error(function, block, instruction, f"unsupported IR operation '{op}'")

    def _declare_debug_print(
        self,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
    ) -> ir.Function:
        if "debug::print" in self.llvm_module.globals:
            existing = self.llvm_module.globals["debug::print"]
            if isinstance(existing, ir.Function):
                return existing
            self._instruction_error(function, block, instruction, "'debug::print' symbol is not a function")
        function_type = ir.FunctionType(ir.VoidType(), [], var_arg=True)
        llvm_function = ir.Function(self.llvm_module, function_type, name="debug::print")
        self.llvm_functions["debug::print"] = llvm_function
        return llvm_function

    def _declare_typed_debug_print(
        self,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
        argument_types: list[IrType],
    ) -> ir.Function:
        name = debug_print_symbol(argument_types)
        if name in self.llvm_functions:
            self._instruction_error(
                function,
                block,
                instruction,
                f"'{name}' is reserved for the built-in debug printer",
            )
        function_type = ir.FunctionType(
            ir.VoidType(),
            [self._llvm_type(type_) for type_ in argument_types],
        )
        existing = self.llvm_module.globals.get(name)
        if existing is not None:
            if not isinstance(existing, ir.Function) or existing.function_type != function_type:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"debug printer helper '{name}' has an incompatible declaration",
                )
            return existing
        return ir.Function(self.llvm_module, function_type, name=name)

    def _constant(
        self,
        type_: IrType,
        raw: str,
        builder: ir.IRBuilder,
        name: str,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
    ) -> ir.Value:
        resolved = self._resolve_alias(type_)
        llvm_type = self._llvm_type(type_)
        if resolved.kind == "enum":
            return ir.Constant(
                llvm_type,
                self._parse_integer(raw, function, block, instruction),
            )
        if resolved.kind == "named":
            if resolved.name in _INTEGER_WIDTHS or resolved.name in ("usize", "isize"):
                return ir.Constant(llvm_type, self._parse_integer(raw, function, block, instruction))
            if resolved.name == "bool":
                if raw.lower() not in ("true", "false"):
                    self._instruction_error(function, block, instruction, f"invalid bool constant '{raw}'")
                return ir.Constant(llvm_type, raw.lower() == "true")
            if resolved.name in _FLOAT_WIDTHS:
                try:
                    value = float(raw.replace("_", ""))
                except ValueError:
                    self._instruction_error(function, block, instruction, f"invalid float constant '{raw}'")
                return ir.Constant(llvm_type, value)
            if resolved.name == "char":
                text = self._parse_string_literal(raw, function, block, instruction)
                if len(text) != 1:
                    self._instruction_error(function, block, instruction, "character constant must be one code point")
                return ir.Constant(llvm_type, ord(text))
            if resolved.name == "std::string":
                text = self._parse_string_literal(raw, function, block, instruction)
                return self._string_pointer(text, builder, name)
            if resolved.name == "null":
                if raw != "null":
                    self._instruction_error(function, block, instruction, f"invalid null constant '{raw}'")
                return ir.Constant(llvm_type, None)
        self._instruction_error(
            function,
            block,
            instruction,
            f"constant values of type '{type_}' are not supported",
        )

    def _string_pointer(self, value: str, builder: ir.IRBuilder, name: str) -> ir.Value:
        global_value = self.string_globals.get(value)
        if global_value is None:
            encoded = value.encode("utf-8") + b"\0"
            byte_type = ir.IntType(8)
            array_type = ir.ArrayType(byte_type, len(encoded))
            global_value = ir.GlobalVariable(
                self.llvm_module,
                array_type,
                name=f".str.{self.next_string}",
            )
            self.next_string += 1
            global_value.linkage = "private"
            global_value.global_constant = True
            global_value.unnamed_addr = True
            global_value.align = 1
            global_value.initializer = ir.Constant(
                array_type,
                [ir.Constant(byte_type, byte) for byte in encoded],
            )
            self.string_globals[value] = global_value
        zero = ir.Constant(ir.IntType(32), 0)
        return builder.gep(global_value, [zero, zero], inbounds=True, name=name)

    def _binary(
        self,
        operator: str,
        left: ir.Value,
        right: ir.Value,
        source_type: IrType,
        builder: ir.IRBuilder,
        name: str,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
    ) -> ir.Value:
        resolved = self._resolve_alias(source_type)
        is_float = resolved.kind == "named" and resolved.name in _FLOAT_WIDTHS
        is_integer = self._integer_width(source_type) is not None
        if operator in _COMPARISON_OPERATORS:
            if is_float:
                compare = builder.fcmp_unordered if operator == "!=" else builder.fcmp_ordered
                return compare(operator, left, right, name=name)
            if is_integer or isinstance(left.type, (ir.IntType, ir.PointerType)):
                if resolved.kind == "named" and resolved.name in ("u8", "u16", "u32", "u64", "usize", "bool", "char"):
                    return builder.icmp_unsigned(operator, left, right, name=name)
                if isinstance(left.type, ir.PointerType):
                    return builder.icmp_unsigned(operator, left, right, name=name)
                return builder.icmp_signed(operator, left, right, name=name)
            self._instruction_error(function, block, instruction, f"comparison '{operator}' needs numeric or pointer operands")

        if is_float:
            operations = {
                "+": builder.fadd,
                "-": builder.fsub,
                "*": builder.fmul,
                "/": builder.fdiv,
                "%": builder.frem,
            }
        elif is_integer:
            unsigned = (
                resolved.kind == "named"
                and resolved.name in ("u8", "u16", "u32", "u64", "usize")
            )
            operations = {
                "+": builder.add,
                "-": builder.sub,
                "*": builder.mul,
                "/": builder.udiv if unsigned else builder.sdiv,
                "%": builder.urem if unsigned else builder.srem,
                "&": builder.and_,
                "|": builder.or_,
                "^": builder.xor,
                "<<": builder.shl,
                ">>": builder.lshr if unsigned else builder.ashr,
                ">>>": builder.lshr,
            }
        else:
            self._instruction_error(
                function,
                block,
                instruction,
                f"operator '{operator}' is not supported for type '{source_type}'",
            )
        operation = operations.get(operator)
        if operation is None:
            self._instruction_error(
                function,
                block,
                instruction,
                f"operator '{operator}' is not supported for type '{source_type}'",
            )
        return operation(left, right, name=name)

    def _unary(
        self,
        operator: str,
        value: ir.Value,
        source_type: IrType,
        result_type: IrType,
        builder: ir.IRBuilder,
        name: str,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
    ) -> ir.Value:
        resolved = self._resolve_alias(source_type)
        if operator == "+":
            return value
        if operator == "!":
            if self._llvm_type(result_type) != ir.IntType(1):
                self._instruction_error(function, block, instruction, "logical negation result must be bool")
            return builder.not_(value, name=name)
        if operator == "~":
            if self._integer_width(source_type) is None:
                self._instruction_error(function, block, instruction, "bitwise inversion requires an integer")
            return builder.not_(value, name=name)
        if operator == "-":
            if resolved.kind == "named" and resolved.name in _FLOAT_WIDTHS:
                zero = ir.Constant(value.type, 0.0)
                return builder.fsub(zero, value, name=name)
            if self._integer_width(source_type) is not None:
                zero = ir.Constant(value.type, 0)
                return builder.sub(zero, value, name=name)
            self._instruction_error(function, block, instruction, "negation requires a numeric operand")
        if operator == "*":
            return builder.load(
                value,
                name=name,
                typ=self._llvm_type(result_type),
            )
        if operator == "&":
            self._instruction_error(
                function,
                block,
                instruction,
                "address-of values are not supported by the current AST-to-IR lowering",
            )
        self._instruction_error(function, block, instruction, f"unsupported unary operator '{operator}'")

    def _cast(
        self,
        value: ir.Value,
        source_type: IrType,
        target_type: IrType,
        builder: ir.IRBuilder,
        name: str,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
    ) -> ir.Value:
        source_llvm_type = value.type
        target_llvm_type = self._llvm_type(target_type)
        if source_llvm_type == target_llvm_type:
            return value

        source_width = self._integer_width(source_type)
        target_width = self._integer_width(target_type)
        if source_width is not None and target_width is not None:
            if source_width > target_width:
                return builder.trunc(value, target_llvm_type, name=name)
            if source_width < target_width:
                source_name = self._resolve_alias(source_type).name
                if source_name.startswith("u") or source_name in ("bool", "char"):
                    return builder.zext(value, target_llvm_type, name=name)
                return builder.sext(value, target_llvm_type, name=name)
            return value

        source_float_width = self._float_width(source_type)
        target_float_width = self._float_width(target_type)
        if source_float_width is not None and target_float_width is not None:
            if source_float_width > target_float_width:
                return builder.fptrunc(value, target_llvm_type, name=name)
            return builder.fpext(value, target_llvm_type, name=name)

        if isinstance(source_llvm_type, ir.PointerType) and isinstance(target_llvm_type, ir.PointerType):
            return builder.bitcast(value, target_llvm_type, name=name)

        self._instruction_error(
            function,
            block,
            instruction,
            f"cast from '{source_type}' to '{target_type}' is unsupported",
        )

    def _llvm_type(self, type_: IrType) -> ir.Type:
        if type_.kind == "named" and type_.arguments:
            declaration = self.source_module.types.get(type_.name)
            if declaration is not None and not (
                declaration.kind in ("struct", "enum")
                and declaration.name == type_.name
            ):
                raise LLVMBackendError(
                    f"generic alias '{type_}' is not supported by LLVM emission"
                )
            return self._generic_type_pointer(type_)
        if type_.kind == "named" and type_.name in self.source_module.types:
            declaration = self.source_module.types[type_.name]
            is_nominal_type = (
                declaration.kind in ("struct", "enum")
                and declaration.name == type_.name
            )
            if is_nominal_type:
                type_ = declaration
            else:
                if type_.name in self.aliases_being_resolved:
                    cycle = " -> ".join((*self.aliases_being_resolved, type_.name))
                    raise LLVMBackendError(f"recursive type alias cycle: {cycle}")
                self.aliases_being_resolved.append(type_.name)
                try:
                    return self._llvm_type(declaration)
                finally:
                    self.aliases_being_resolved.pop()
        else:
            type_ = self._resolve_alias(type_)
        if type_.kind == "union":
            if not type_.arguments:
                raise LLVMBackendError("union type must have at least one alternative")
            return ir.LiteralStructType(
                [
                    ir.IntType(32),
                    *(self._llvm_type(alternative) for alternative in type_.arguments),
                ]
            )
        if type_.kind == "void":
            return ir.VoidType()
        if type_.kind == "named":
            if type_.arguments:
                raise LLVMBackendError(f"generic type '{type_}' is not supported by LLVM emission")
            if type_.name == "void":
                return ir.VoidType()
            if type_.name == "bool":
                return ir.IntType(1)
            if type_.name in _INTEGER_WIDTHS:
                return ir.IntType(_INTEGER_WIDTHS[type_.name])
            if type_.name in ("usize", "isize"):
                return ir.IntType(self._pointer_width())
            if type_.name in _FLOAT_WIDTHS:
                if type_.name == "f16":
                    return ir.HalfType()
                if type_.name == "f32":
                    return ir.FloatType()
                return ir.DoubleType()
            if type_.name == "f8":
                raise LLVMBackendError("f8 has no supported LLVM scalar type in this backend")
            if type_.name == "char":
                return ir.IntType(32)
            if type_.name in ("std::string", "null"):
                return ir.PointerType(ir.IntType(8))
            raise LLVMBackendError(f"named type '{type_.name}' has no LLVM representation")
        if type_.kind == "ptr":
            if not type_.arguments:
                return ir.PointerType()
            if len(type_.arguments) != 1:
                raise LLVMBackendError(f"pointer type '{type_}' must have exactly one pointee type")
            pointee = self._llvm_type(type_.arguments[0])
            if isinstance(pointee, ir.VoidType):
                raise LLVMBackendError("pointer-to-void is not supported by typed LLVM emission")
            return ir.PointerType(pointee)
        if type_.kind == "array":
            if not type_.arguments or type_.size is None:
                raise LLVMBackendError(f"unsized array type '{type_}' is not supported by LLVM emission")
            return ir.ArrayType(self._llvm_type(type_.arguments[0]), type_.size)
        if type_.kind == "struct":
            if type_.arguments and (not type_.name or type_.name.startswith("(")):
                return ir.LiteralStructType([self._llvm_type(item) for item in type_.arguments])
            if not type_.name:
                raise LLVMBackendError("unnamed struct type is not supported")
            identified = self.llvm_module.context.get_identified_type(type_.name)
            has_declared_body = type_.name in self.source_module.types
            if (
                (type_.arguments or has_declared_body)
                and identified.is_opaque
                and type_.name not in self.types_being_defined
            ):
                self.types_being_defined.add(type_.name)
                try:
                    identified.set_body(*(self._llvm_type(item) for item in type_.arguments))
                finally:
                    self.types_being_defined.remove(type_.name)
            return identified
        if type_.kind == "enum":
            if type_.arguments:
                raise LLVMBackendError(f"payload enum '{type_.name}' is not supported by LLVM emission")
            return ir.IntType(32)
        if type_.kind == "func":
            if not type_.arguments:
                raise LLVMBackendError("function type must include its return type")
            function_type = ir.FunctionType(
                self._llvm_type(type_.arguments[-1]),
                [self._llvm_type(argument) for argument in type_.arguments[:-1]],
            )
            return ir.PointerType(function_type)
        raise LLVMBackendError(f"IR type '{type_}' has no LLVM representation")

    def _generic_type_pointer(self, type_: IrType) -> ir.PointerType:
        identified = self.llvm_module.context.get_identified_type(str(type_))
        return ir.PointerType(identified)

    def _resolve_alias(self, type_: IrType, resolving: tuple[str, ...] = ()) -> IrType:
        if type_.kind != "named" or type_.name not in self.source_module.types:
            return type_
        declaration = self.source_module.types[type_.name]
        if type_.arguments:
            if (
                declaration.kind in ("struct", "enum")
                and declaration.name == type_.name
            ):
                return type_
            raise LLVMBackendError(f"generic alias '{type_}' is not supported by LLVM emission")
        if type_.name in resolving:
            cycle = " -> ".join((*resolving, type_.name))
            raise LLVMBackendError(f"recursive type alias cycle: {cycle}")
        return self._resolve_alias(
            self.source_module.types[type_.name],
            (*resolving, type_.name),
        )

    def _pointer_width(self) -> int:
        arch = self.target_machine.triple.split("-", 1)[0].lower()
        if arch in {
            "i386",
            "i486",
            "i586",
            "i686",
            "mips",
            "mipsel",
            "powerpc",
        } or arch.startswith(("arm", "thumb", "wasm32", "riscv32")):
            return 32
        return 64

    def _integer_width(self, type_: IrType) -> int | None:
        resolved = self._resolve_alias(type_)
        if resolved.kind != "named":
            return None
        if resolved.name == "bool":
            return 1
        if resolved.name == "char":
            return 32
        if resolved.name in _INTEGER_WIDTHS:
            return _INTEGER_WIDTHS[resolved.name]
        if resolved.name in ("usize", "isize"):
            return self._pointer_width()
        return None

    def _float_width(self, type_: IrType) -> int | None:
        resolved = self._resolve_alias(type_)
        if resolved.kind != "named":
            return None
        return _FLOAT_WIDTHS.get(resolved.name)

    @staticmethod
    def _parse_integer(
        raw: str,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
    ) -> int:
        digits = raw.replace("_", "")
        try:
            return int(digits, 0)
        except ValueError:
            try:
                return int(digits, 10)
            except ValueError:
                _LLVMEmitter._instruction_error(
                    function,
                    block,
                    instruction,
                    f"invalid integer constant '{raw}'",
                )

    @staticmethod
    def _parse_string_literal(
        raw: str,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
    ) -> str:
        try:
            value = python_ast.literal_eval(raw)
        except (SyntaxError, ValueError) as error:
            _LLVMEmitter._instruction_error(
                function,
                block,
                instruction,
                f"invalid string/character constant '{raw}': {error}",
            )
        if not isinstance(value, str):
            _LLVMEmitter._instruction_error(
                function,
                block,
                instruction,
                f"expected string/character constant, got '{raw}'",
            )
        return value

    def _operand_value(
        self,
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
        operand: Any,
        values: dict[str, ir.Value],
    ) -> ir.Value:
        if not isinstance(operand, IrValue):
            self._instruction_error(
                function,
                block,
                instruction,
                f"expected an IR value operand, got '{operand}'",
            )
        return self._lookup_value(function, block, operand, values, instruction)

    def _lookup_value(
        self,
        function: IrFunction,
        block: IrBlock | None,
        value: IrValue,
        values: dict[str, ir.Value],
        instruction: IrInstruction | None = None,
    ) -> ir.Value:
        result = values.get(self._value_key(value.name))
        if result is None:
            if instruction is not None and block is not None:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"value '{value.name}' is used before it is defined",
                )
            raise LLVMBackendError(
                f"function '{function.name}' phi refers to undefined value '{value.name}'"
            )
        return result

    def _bind_value(
        self,
        function: IrFunction,
        block: IrBlock | None,
        value: IrValue,
        llvm_value: ir.Value,
        values: dict[str, ir.Value],
        instruction: IrInstruction | None = None,
    ) -> None:
        expected = self._llvm_type(value.type)
        if llvm_value.type != expected:
            if instruction is not None and block is not None:
                self._instruction_error(
                    function,
                    block,
                    instruction,
                    f"result type mismatch: IR says '{value.type}', LLVM produced '{llvm_value.type}'",
                )
            raise LLVMBackendError(
                f"function '{function.name}' parameter '{value.name}' has mismatched LLVM type"
            )
        key = self._value_key(value.name)
        if key in values:
            raise LLVMBackendError(
                f"function '{function.name}' defines value '{value.name}' more than once"
            )
        values[key] = llvm_value

    @staticmethod
    def _value_key(name: str) -> str:
        return name if name.startswith("%") else f"%{name}"

    @staticmethod
    def _llvm_name(name: str) -> str:
        return name[1:] if name.startswith("%") else name

    @staticmethod
    def _require_arity(
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
        count: int,
    ) -> None:
        if len(instruction.operands) != count:
            _LLVMEmitter._instruction_error(
                function,
                block,
                instruction,
                f"expected {count} operands, got {len(instruction.operands)}",
            )

    @staticmethod
    def _instruction_error(
        function: IrFunction,
        block: IrBlock,
        instruction: IrInstruction,
        message: str,
    ) -> None:
        raise LLVMBackendError(
            f"function '{function.name}', block '{block.name}', "
            f"instruction '{instruction.op}': {message}"
        )
