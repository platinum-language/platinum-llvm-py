from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import ctypes
import json
import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from platinum.ir import (
    IrBlock,
    IrFunction,
    IrInstruction,
    IrLoweringError,
    IrModule,
    IrType,
    IrValue,
    JitError,
    LLVMBackendError,
    emit_llvm_ir,
    emit_object,
    lower_module,
    lower_project,
    print_ir,
    run_module,
    verify_llvm_ir,
)
from platinum.lexer import Source
from platinum.parser import Parser
from platinum.project import ProjectLoader


class IrPrinterTests(unittest.TestCase):
    def test_minimal_module_prints_stable_ir(self):
        module = IrModule("demo", "<test>")
        entry = IrBlock("entry")
        result = IrValue(IrType("named", "i32"), "%r")
        entry.instructions.append(IrInstruction("const", ["42"], result))
        entry.instructions.append(IrInstruction("ret", [result]))
        function = IrFunction("main", [], IrType("named", "i32"), [entry])
        module.add_function(function)
        text = print_ir(module)
        self.assertIn("module demo (<test>)", text)
        self.assertIn("func main() -> i32", text)
        self.assertIn("entry:", text)
        self.assertIn("const 42 => i32 %r", text)
        self.assertIn("ret i32 %r", text)


class IrLoweringTests(unittest.TestCase):
    def parse(self, source: str):
        result = Parser(Source("<lower-test>", source), module=True).parse()
        self.assertIsNone(result.error, result.error)
        return result.node

    def assert_cfg_is_terminated(self, function):
        block_names = {block.name for block in function.blocks}
        terminators = {"ret", "br", "cond_br"}
        predecessors = {name: set() for name in block_names}

        for block in function.blocks:
            self.assertTrue(block.instructions, f"empty block: {block.name}")
            self.assertIn(block.instructions[-1].op, terminators, block.name)
            self.assertFalse(
                any(instruction.op in terminators for instruction in block.instructions[:-1]),
                block.name,
            )
            for instruction in block.instructions:
                if instruction.op == "br":
                    self.assertIn(instruction.operands[0], block_names)
                    predecessors[instruction.operands[0]].add(block.name)
                elif instruction.op == "cond_br":
                    self.assertIn(instruction.operands[1], block_names)
                    self.assertIn(instruction.operands[2], block_names)
                    predecessors[instruction.operands[1]].add(block.name)
                    predecessors[instruction.operands[2]].add(block.name)

        for block in function.blocks:
            for instruction in block.instructions:
                if instruction.op != "phi":
                    continue
                incoming_blocks = set()
                for operand in instruction.operands:
                    match = re.search(r", %([A-Za-z0-9._]+)\]$", str(operand))
                    self.assertIsNotNone(match, f"malformed phi operand: {operand}")
                    incoming_blocks.add(match.group(1))
                self.assertEqual(incoming_blocks, predecessors[block.name], block.name)

    def test_lowers_locals_arithmetic_and_direct_calls(self):
        module = self.parse(
            "func add(a: i32, b: i32) -> i32 { "
            "let sum: i32 = a + b; return sum; } "
            "func main -> i32 { return add(20, 22); }"
        )

        ir = lower_module(module, "lower_test")
        text = print_ir(ir)

        self.assertIn("binop + i32 %a i32 %b => i32 %v0", text)
        self.assertIn("call add i32 %v0 i32 %v1 => i32 %v2", text)
        self.assertIn("ret i32 %v2", text)

    def test_rejects_implicit_self_name_conflicts_without_semantic_analysis(self):
        cases = (
            ("class C { func f(value: i32, self: i32) {} }", "duplicate parameter 'self'"),
            ("class C { func f<self>(value: self) {} }", "type parameter 'self' conflicts"),
        )
        for source, message in cases:
            with self.subTest(source=source):
                with self.assertRaisesRegex(IrLoweringError, message):
                    lower_module(self.parse(source))

    def test_monomorphizes_generic_functions_for_each_argument_type(self):
        module = self.parse(
            "func identity<T>(value: T) -> T { "
            "let copy: T = value; return copy; } "
            "func main -> i32 { "
            "let number: i32 = identity(42); "
            "let condition: bool = identity(true); return number; }"
        )

        ir = lower_module(module, "generic_identity")
        specializations = [
            function
            for name, function in ir.functions.items()
            if name.startswith("identity__")
        ]

        self.assertEqual(len(specializations), 2)
        self.assertEqual(
            {
                (function.params[0].type, function.return_type)
                for function in specializations
            },
            {
                (IrType("named", "i32"), IrType("named", "i32")),
                (IrType("named", "bool"), IrType("named", "bool")),
            },
        )
        self.assertNotIn(" T ", print_ir(ir))

    def test_lowers_struct_construction_and_field_access(self):
        module = self.parse(
            "struct Point { x: i32, y: i32 } "
            "func main -> i32 { let point = Point(20, 22); return point.x; }"
        )

        ir = lower_module(module, "struct_values")
        text = print_ir(ir)
        llvm_ir = emit_llvm_ir(ir)

        self.assertIn("make_struct i32 %v0 i32 %v1 => Point %v2", text)
        self.assertIn("extract_value Point %v2 0 => i32 %v3", text)
        self.assertIn("insertvalue", llvm_ir)
        self.assertIn("extractvalue", llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_lowers_unit_enum_variants_and_explicit_discriminants(self):
        module = self.parse(
            "enum Port { Http = 80, Https = 443 } "
            "func main -> Port { return Port::Https; }"
        )

        ir = lower_module(module, "unit_enum")
        llvm_ir = emit_llvm_ir(ir)

        self.assertIn("const 443 => Port", print_ir(ir))
        self.assertIn("ret i32", llvm_ir)

    def test_lowers_payload_enum_variants(self):
        module = self.parse(
            "enum Figure { Circle(f64), Rect(f64, f64), Unit } "
            "func circle -> Figure { return Figure::Circle(1.0f64); } "
            "func unit -> Figure { return Figure::Unit; }"
        )

        ir = lower_module(module, "payload_enum")
        text = print_ir(ir)
        llvm_ir = emit_llvm_ir(ir)

        self.assertIn("make_enum 0 0 f64 %v0 => Figure %v1", text)
        self.assertIn("make_enum 2 2 => Figure %v0", text)
        self.assertIn("insertvalue", llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_lowers_lambdas_and_indirect_function_calls(self):
        module = self.parse(
            "func increment(value: i32) -> i32 { return value + 1; } "
            "func apply(callback: func(i32) -> i32, value: i32) -> i32 { "
            "return callback(value); } "
            "func main -> i32 { "
            "let doubler = func(value: i32) -> i32 { return value * 2; }; "
            "let named = increment; return apply(doubler, apply(named, 20)); }"
        )

        ir = lower_module(module, "function_values")
        text = print_ir(ir)
        llvm_ir = emit_llvm_ir(ir)

        self.assertIn("function_ref", text)
        self.assertIn("call_indirect", text)
        self.assertIn("main$lambda.0", ir.functions)
        self.assertIn("call i32", llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_lowers_null_to_function_pointer_conversion(self):
        module = self.parse(
            "func main -> i32 { "
            "let callback: func(i32) -> i32 = null; return 0; }"
        )

        ir = lower_module(module, "null_function_pointer")
        llvm_ir = emit_llvm_ir(ir)

        self.assertIn("cast null", print_ir(ir))
        self.assertIn("bitcast", llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_lowers_null_to_generic_opaque_type_pointer(self):
        module = self.parse(
            "func main -> i32 { "
            "let values: Vec<i32> = null; "
            "let lookup: Map<std::string, i32> = null; return 0; }"
        )

        llvm_ir = emit_llvm_ir(lower_module(module, "generic_opaque_values"))

        self.assertIn('%"Vec<i32>"*', llvm_ir)
        self.assertIn('%"Map<std::string, i32>"*', llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_lowers_tuple_array_slice_and_union_null_values(self):
        module = self.parse(
            "func main -> i32 { "
            "let pair: (i32, std::string) = null; "
            "let buffer: [u8; 4] = null; "
            "let slice: [u8] = null; "
            "let empty: i32 | f64 | null = null; "
            "let number: i32 | f64 | null = 42; return 0; }"
        )

        ir = lower_module(module, "composite_null_values")
        text = print_ir(ir)
        llvm_ir = emit_llvm_ir(ir)

        self.assertIn("zero_init => (i32, std::string)", text)
        self.assertIn("make_union", text)
        self.assertIn("insertvalue", llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_lowers_array_slice_and_tuple_index_reads(self):
        module = self.parse(
            "func array_item(values: [i32; 4], index: i32) -> i32 { "
            "return values[index]; } "
            "func slice_item(values: [i32], index: i32) -> i32 { "
            "return values[index]; } "
            "func tuple_item -> bool { "
            "let pair: (i32, bool) = null; return pair[1]; }"
        )

        ir = lower_module(module, "indexed_values")
        text = print_ir(ir)
        llvm_ir = emit_llvm_ir(ir)

        self.assertIn("index_ptr *[i32; 4]", text)
        self.assertIn("index_ptr *i32 %values i32 %index => *i32", text)
        self.assertIn("extract_value (i32, bool)", text)
        self.assertIn("getelementptr", llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_lowers_fixed_array_and_slice_index_assignments(self):
        module = self.parse(
            "func array_item -> i32 { "
            "let values: [i32; 2] = null; "
            "values[0] = 40; values[1] += 2; return values[1]; } "
            "func slice_item(values: [i32]) -> i32 { "
            "values[0] = 42; return values[0]; }"
        )

        ir = lower_module(module, "indexed_assignment")
        text = print_ir(ir)
        llvm_ir = emit_llvm_ir(ir)

        self.assertIn("index_ptr *[i32; 2]", text)
        self.assertIn("index_ptr *i32 %values", text)
        self.assertGreaterEqual(text.count("store i32"), 3)
        verify_llvm_ir(llvm_ir)

    def test_rejects_out_of_range_array_and_tuple_indexes(self):
        array_module = self.parse(
            "func main(values: [i32; 2]) -> i32 { return values[2]; }"
        )
        tuple_module = self.parse(
            "func main -> i32 { "
            "let pair: (i32, bool) = null; return pair[2]; }"
        )

        with self.assertRaisesRegex(IrLoweringError, "array index 2 is out of range"):
            lower_module(array_module, "array_index_bounds")
        with self.assertRaisesRegex(IrLoweringError, "tuple index 2 is out of range"):
            lower_module(tuple_module, "tuple_index_bounds")

    def test_rejects_struct_constructor_with_wrong_arity(self):
        module = self.parse(
            "struct Point { x: i32, y: i32 } "
            "func main -> i32 { let point = Point(20); return 0; }"
        )

        with self.assertRaisesRegex(IrLoweringError, "expects 2 fields, got 1"):
            lower_module(module)

    def test_specializes_nested_generic_calls_from_generic_function_bodies(self):
        module = self.parse(
            "func identity<T>(value: T) -> T { return value; } "
            "func relay<T>(value: T) -> T { return identity(value); } "
            "func main -> i32 { return relay(42); }"
        )

        ir = lower_module(module, "nested_generics")

        self.assertIn("identity__3_693332", ir.functions)
        self.assertIn("relay__3_693332", ir.functions)
        self.assertIn("call identity__3_693332", print_ir(ir))

    def test_rejects_conflicting_inferences_for_generic_type_parameter(self):
        module = self.parse(
            "func same<T>(left: T, right: T) -> T { return left; } "
            "func main -> i32 { return same(1, true); }"
        )

        with self.assertRaisesRegex(
            IrLoweringError,
            "inferred as both 'i32' and 'bool'",
        ):
            lower_module(module)

    def test_lowers_default_arguments_at_the_call_site(self):
        module = self.parse(
            "func add(a: i32, b: i32 = 2) -> i32 { return a + b; } "
            "func main -> i32 { return add(40); }"
        )

        text = print_ir(lower_module(module, "defaults"))

        self.assertIn("const 2 => i32 %v1", text)
        self.assertIn("call add i32 %v0 i32 %v1 => i32 %v2", text)

    def test_lowers_integer_type_conversion(self):
        module = self.parse(
            "func main -> i64 { let value: i64 = 42; return value; }"
        )

        text = print_ir(lower_module(module, "integer_cast"))

        self.assertIn("cast i32 %v0 => i64 %v1", text)
        self.assertIn("ret i64 %v1", text)

    def test_lowers_builtin_print_macro_as_void_call(self):
        module = self.parse('func main { $print("hello"); }')

        text = print_ir(lower_module(module, "print_macro"))

        self.assertIn("debug_print std::string %v0", text)
        self.assertIn("\n  ret\n}", text)

    def test_lowers_if_else_with_both_arms_returning(self):
        module = self.parse(
            "func choose(flag: bool) -> i32 { "
            "if flag { return 1; } else { return 2; } }"
        )

        ir = lower_module(module, "if_else")
        text = print_ir(ir)

        self.assertIn("cond_br bool %flag if.then.0 if.else.1", text)
        self.assertIn("if.then.0:\n  const 1 => i32 %v0\n  ret i32 %v0", text)
        self.assertIn("if.else.1:\n  const 2 => i32 %v1\n  ret i32 %v1", text)
        self.assertNotIn("if.end.", text)
        self.assert_cfg_is_terminated(ir.functions["choose"])

    def test_lowers_if_without_else_to_a_join_block(self):
        module = self.parse(
            "func choose(flag: bool) -> i32 { "
            "if flag return 1; return 0; }"
        )

        text = print_ir(lower_module(module, "if_join"))

        self.assertIn("cond_br bool %flag if.then.0 if.end.1", text)
        self.assertIn("if.end.1:", text)
        self.assertIn("ret i32 %v", text)

    def test_lowers_while_loop_with_mutable_local_storage(self):
        module = self.parse(
            "func count -> i32 { mut i: i32 = 0; "
            "while i < 3 { i += 1; } return i; }"
        )

        ir = lower_module(module, "while_loop")
        text = print_ir(ir)

        self.assertIn("alloca => *i32 %v1", text)
        self.assertIn("cond_br bool %v", text)
        self.assertIn("while.cond.0:", text)
        self.assertIn("br while.cond.0", text)
        self.assertIn("load *i32 %v1 => i32", text)
        self.assertIn("store i32", text)
        self.assert_cfg_is_terminated(ir.functions["count"])

    def test_lowers_mutable_local_initialized_after_declaration(self):
        module = self.parse(
            "func value -> i32 { mut result: i32; "
            "result = 42; return result; }"
        )

        ir = lower_module(module, "late_initialized_local")
        text = print_ir(ir)

        self.assertIn("alloca => *i32", text)
        self.assertIn("const 42 => i32", text)
        self.assertIn("store i32 %v", text)
        self.assertIn("load *i32", text)
        self.assert_cfg_is_terminated(ir.functions["value"])

    def test_lowers_labeled_for_break_and_continue_targets(self):
        module = self.parse(
            "func sum -> i32 { mut total: i32 = 0; "
            "'outer for (mut i: i32 = 0; i < 8; i += 1) { "
            "if i == 2 { continue 'outer; } "
            "if i == 5 { break 'outer; } total += i; } "
            "return total; }"
        )

        ir = lower_module(module, "labeled_for")
        text = print_ir(ir)

        self.assertIn("for.step.", text)
        self.assertIn("for.end.", text)
        self.assertRegex(text, r"br for\.step\.\d+")
        self.assertRegex(text, r"br for\.end\.\d+")
        self.assert_cfg_is_terminated(ir.functions["sum"])

    def test_lowers_short_circuit_and_ternary_values(self):
        module = self.parse(
            "func choose(flag: bool, left: bool, right: bool) -> i32 { "
            "let result: bool = left && right; "
            "return result ? 1 : 2; }"
        )

        ir = lower_module(module, "logical_and_ternary")
        text = print_ir(ir)

        self.assertIn("logic.rhs.", text)
        self.assertIn("logic.short.", text)
        self.assertIn("const false => bool", text)
        self.assertIn("phi [bool %v", text)
        self.assertIn("ternary.true.", text)
        self.assertIn("ternary.false.", text)
        self.assertIn("phi [i32", text)
        self.assert_cfg_is_terminated(ir.functions["choose"])

    def test_short_circuit_or_branches_to_rhs_only_when_left_is_false(self):
        module = self.parse(
            "func either(left: bool, right: bool) -> bool { return left || right; }"
        )

        ir = lower_module(module, "logical_or")
        text = print_ir(ir)

        self.assertIn("cond_br bool %left logic.short.1 logic.rhs.0", text)
        self.assertIn("const true => bool", text)
        self.assert_cfg_is_terminated(ir.functions["either"])

    def test_lowers_do_while_and_infinite_loop_with_break(self):
        module = self.parse(
            "func count -> i32 { mut i: i32 = 0; "
            "do { i += 1; } while i < 2; "
            "'done loop { break 'done; } return i; }"
        )

        ir = lower_module(module, "do_and_loop")
        text = print_ir(ir)

        self.assertIn("do.body.", text)
        self.assertIn("do.cond.", text)
        self.assertIn("loop.body.", text)
        self.assertIn("loop.end.", text)
        self.assertRegex(text, r"br loop\.end\.\d+")
        self.assert_cfg_is_terminated(ir.functions["count"])

    def test_infinite_loop_with_continue_has_no_fallthrough_block(self):
        module = self.parse("func spin { loop { continue; } }")

        ir = lower_module(module, "infinite_continue")
        function = ir.functions["spin"]

        self.assertEqual([block.name for block in function.blocks], ["entry", "loop.body.0"])
        self.assertIn("br loop.body.0", print_ir(ir))
        self.assert_cfg_is_terminated(function)

    def test_labeled_continue_targets_an_outer_loop(self):
        module = self.parse(
            "func spin { 'outer loop { loop { continue 'outer; } } }"
        )

        ir = lower_module(module, "outer_continue")
        text = print_ir(ir)

        self.assertRegex(text, r"loop\.body\.\d+:\n  br loop\.body\.0")
        self.assert_cfg_is_terminated(ir.functions["spin"])

    def test_do_while_with_unconditional_return_does_not_fall_through(self):
        module = self.parse("func constant -> i32 { do { return 7; } while true; }")

        ir = lower_module(module, "do_return")

        self.assertIn("ret i32", print_ir(ir))
        self.assertNotIn("do.cond.", print_ir(ir))

    def test_rejects_non_void_fallthrough(self):
        module = self.parse("func main -> i32 { let value: i32 = 1; }")

        with self.assertRaisesRegex(IrLoweringError, "can fall through without returning"):
            lower_module(module)


class ProjectIrLoweringTests(unittest.TestCase):
    def _write(self, root: Path, name: str, text: str) -> Path:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_methods_resolve_classes_with_same_name_in_different_modules(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name, value in (("first", 11), ("second", 31)):
                self._write(
                    root,
                    f"{name}.pl",
                    "pub class Box<T> { "
                    "pub func keep() -> Box<T> { return self; } "
                    f"pub func tag() -> i32 {{ return {value}; }} "
                    "}",
                )
            self._write(
                root,
                "main.pl",
                "import first as a; import second as b; "
                "func main -> i32 { "
                "let x: a::Box<i32> = null; let y: b::Box<i32> = null; "
                "return x.keep().tag() + y.keep().tag(); }",
            )
            project = ProjectLoader(root).load("main.pl")

            self.assertTrue(project.ok, "\n".join(str(d) for d in project.errors))
            self.assertEqual(run_module(lower_project(project)), 42)

    def test_importing_class_with_implicit_self_without_calling_its_methods(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "library.pl",
                "pub class Widget { pub func answer() -> i32 { return 42; } }",
            )
            self._write(
                root,
                "main.pl",
                "import library; func main -> i32 { return 0; }",
            )
            project = ProjectLoader(root).load("main.pl")

            self.assertTrue(project.ok, "\n".join(str(d) for d in project.errors))
            self.assertEqual(run_module(lower_project(project)), 0)

    def test_imported_classes_with_same_name_bind_their_own_receiver(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "first.pl",
                "pub class Box { priv let value: i32; "
                "pub func keep() -> Box { let copy: Box = self; return copy; } "
                "pub func get() -> i32 { return self.value; } } "
                "pub func make(value: i32) -> Box { return Box(value); } "
                "pub func forward<T>(value: T) -> T { return value; }",
            )
            self._write(
                root,
                "second.pl",
                "pub class Box { priv let ignored: i64; priv let value: i32; "
                "pub func keep() -> Box { return self; } "
                "pub func get() -> i32 { return self.value; } }",
            )
            self._write(
                root,
                "main.pl",
                "import first as a; from first import make, forward; "
                "from second import Box as Other; "
                "type First = a::Box; "
                "func main -> i32 { "
                "let x: First = forward(a::Box(11)); "
                "let y: Other = Other(1i64, 31); "
                "if make(11).get() != 11 return 1; "
                "return x.keep().get() + y.keep().get(); }",
            )
            project = ProjectLoader(root).load("main.pl")

            self.assertTrue(project.ok, "\n".join(str(d) for d in project.errors))
            self.assertEqual(run_module(lower_project(project)), 42)

    def test_rejects_assignment_between_same_named_imported_classes(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("first", "second"):
                self._write(root, f"{name}.pl", "pub class Box<T> {}")
            self._write(
                root,
                "main.pl",
                "import first as a; import second as b; "
                "func main -> i32 { "
                "mut x: a::Box<i32> = null; "
                "let y: b::Box<i32> = null; x = y; return 0; }",
            )
            project = ProjectLoader(root).load("main.pl")

            self.assertFalse(project.ok)
            self.assertTrue(
                any("cannot assign" in error.message for error in project.errors)
            )

    def test_lowers_imported_functions_and_external_declarations(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "math/ops.pl",
                "pub func increment(value: i32) -> i32 { return value + 1; } "
                "pub func native_value() -> i32;",
            )
            self._write(
                root,
                "main.pl",
                "import math::ops as ops; "
                "func main -> i32 { return ops::increment(41) + ops::native_value(); }",
            )
            project = ProjectLoader(root).load("main.pl")

            self.assertTrue(project.ok, "\n".join(str(d) for d in project.errors))
            ir_module = lower_project(project)
            llvm_ir = emit_llvm_ir(ir_module)

            self.assertIn('define i32 @"math::ops::increment"', llvm_ir)
            self.assertIn('declare i32 @"native_value"', llvm_ir)
            self.assertIn('call i32 @"math::ops::increment"', llvm_ir)
            self.assertIn('call i32 @"native_value"', llvm_ir)
            verify_llvm_ir(llvm_ir)

    def test_lowers_link_metadata_to_external_c_symbols(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "math/ops.pl",
                '@link("native_math") @link_name("c_add") '
                "pub func add(left: i32, right: i32) -> i32;",
            )
            self._write(
                root,
                "main.pl",
                "import math::ops as ops; "
                "func main -> i32 { return ops::add(20, 22); }",
            )
            project = ProjectLoader(root).load("main.pl")

            self.assertTrue(project.ok, "\n".join(str(d) for d in project.errors))
            module = lower_project(project)
            function = module.functions["math::ops::add"]
            llvm_ir = emit_llvm_ir(module)

        self.assertEqual(function.external_name, "c_add")
        self.assertEqual(function.link_library, "native_math")
        self.assertEqual(function.link_kind, "shared")
        self.assertIn('declare i32 @"c_add"', llvm_ir)
        self.assertIn('call i32 @"c_add"', llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_rejects_invalid_link_attribute_kind(self):
        parsed = Parser(
            Source(
                "<link-attribute-test>",
                '@link("native_math", "archive") '
                "pub func native_value() -> i32;",
            ),
            module=True,
        ).parse()
        self.assertIsNone(parsed.error, parsed.error)
        with self.assertRaisesRegex(IrLoweringError, "must be 'shared' or 'static'"):
            lower_module(parsed.node)

    def test_monomorphizes_imported_generic_functions_and_external_declarations(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self._write(
                root,
                "lib.pl",
                "pub func identity<T>(value: T) -> T { return value; } "
                "pub func native_identity<T>(value: T) -> T;",
            )
            self._write(
                root,
                "main.pl",
                "import lib as l; func main -> i32 { "
                "return l::identity(42) + l::native_identity(0); }",
            )
            project = ProjectLoader(root).load("main.pl")

            self.assertTrue(project.ok, "\n".join(str(d) for d in project.errors))
            ir_module = lower_project(project)
            llvm_ir = emit_llvm_ir(ir_module)

            self.assertIn('define i32 @"lib::identity__3_693332"', llvm_ir)
            self.assertIn('declare i32 @"lib::native_identity__3_693332"', llvm_ir)
            self.assertIn('call i32 @"lib::identity__3_693332"', llvm_ir)
            self.assertIn('call i32 @"lib::native_identity__3_693332"', llvm_ir)
            verify_llvm_ir(llvm_ir)


class LLVMBackendTests(unittest.TestCase):
    def parse(self, source: str):
        result = Parser(Source("<llvm-test>", source), module=True).parse()
        self.assertIsNone(result.error, result.error)
        return result.node

    def test_emits_and_verifies_arithmetic_and_direct_calls(self):
        source = self.parse(
            "func add(a: i32, b: i32) -> i32 { return a + b; } "
            "func main -> i32 { return add(20, 22); }"
        )

        llvm_ir = emit_llvm_ir(lower_module(source, "arithmetic_call"))

        self.assertIn('define i32 @"add"(i32 %"a", i32 %"b")', llvm_ir)
        self.assertIn('call i32 @"add"(i32', llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_emits_external_function_declarations_from_ir(self):
        i32 = IrType("named", "i32")
        module = IrModule("external_declaration")
        module.add_function(
            IrFunction(
                "external_add",
                [IrValue(i32, "%a"), IrValue(i32, "%b")],
                i32,
            )
        )
        left = IrValue(i32, "%left")
        right = IrValue(i32, "%right")
        result = IrValue(i32, "%result")
        entry = IrBlock(
            "entry",
            [
                IrInstruction("const", ["20"], left),
                IrInstruction("const", ["22"], right),
                IrInstruction("call", ["external_add", left, right], result),
                IrInstruction("ret", [result]),
            ],
        )
        module.add_function(IrFunction("main", [], i32, [entry]))

        llvm_ir = emit_llvm_ir(module)

        self.assertIn('declare i32 @"external_add"(i32 %"a", i32 %"b")', llvm_ir)
        self.assertIn('call i32 @"external_add"(i32 20, i32 22)', llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_emits_mutable_storage_and_control_flow_phi_nodes(self):
        source = self.parse(
            "func choose(left: bool, right: bool) -> i32 { "
            "mut value: i32 = 0; while value < 2 { value += 1; } "
            "let both: bool = left && right; return both ? value : 0; }"
        )

        llvm_ir = emit_llvm_ir(lower_module(source, "control_flow"))

        self.assertIn("alloca i32", llvm_ir)
        self.assertIn("br i1", llvm_ir)
        self.assertRegex(llvm_ir, r"phi\s+i1")
        self.assertRegex(llvm_ir, r"phi\s+i32")
        verify_llvm_ir(llvm_ir)

    def test_emits_float16_and_signed_or_unsigned_integer_extensions(self):
        source = self.parse(
            "func echo(value: f16) -> f16 { return value; } "
            "func widen_signed(value: i8) -> i32 { return value; } "
            "func widen_unsigned(value: u8) -> u32 { return value; } "
            "func different(a: f32, b: f32) -> bool { return a != b; } "
            "func one_half -> f16 { return 1.0f16; }"
        )

        llvm_ir = emit_llvm_ir(lower_module(source, "numeric_types"))

        self.assertIn("half", llvm_ir)
        self.assertIn('sext i8 %"value" to i32', llvm_ir)
        self.assertIn('zext i8 %"value" to i32', llvm_ir)
        self.assertIn("fcmp une float", llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_emits_builtin_print_with_utf8_string_global(self):
        source = self.parse('func main { $print("hello, 世界"); }')

        llvm_ir = emit_llvm_ir(lower_module(source, "debug_print"))

        self.assertIn('declare void @"__platinum_debug_print_', llvm_ir)
        self.assertIn('call void @"__platinum_debug_print_', llvm_ir)
        self.assertIn("private unnamed_addr constant", llvm_ir)
        verify_llvm_ir(llvm_ir)

    def test_emits_native_object(self):
        source = self.parse("func main -> i32 { return 0; }")

        object_code = emit_object(lower_module(source, "object_test"))

        self.assertIsInstance(object_code, bytes)
        self.assertTrue(object_code)
        if os.name == "nt":
            self.assertEqual(object_code[:2], b"\x64\x86")

    def test_rejects_f8_instead_of_substituting_another_float_type(self):
        source = self.parse("func main -> f8 { return 1f8; }")

        with self.assertRaisesRegex(LLVMBackendError, "f8 has no supported LLVM scalar type"):
            emit_llvm_ir(lower_module(source, "unsupported_f8"))

    def test_rejects_recursive_type_aliases_without_recursing_forever(self):
        module = IrModule("alias_cycle")
        module.types["Loop"] = IrType("ptr", arguments=(IrType("named", "Loop"),))
        module.add_function(IrFunction("main", [], IrType("named", "Loop")))

        with self.assertRaisesRegex(LLVMBackendError, "recursive type alias cycle: Loop -> Loop"):
            emit_llvm_ir(module)

    def test_rejects_logical_binops_that_were_not_lowered_to_short_circuit_cfg(self):
        boolean = IrType("named", "bool")
        left = IrValue(boolean, "%left")
        right = IrValue(boolean, "%right")
        result = IrValue(boolean, "%result")
        entry = IrBlock(
            "entry",
            [
                IrInstruction("const", ["true"], left),
                IrInstruction("const", ["false"], right),
                IrInstruction("binop", [left, right], result, "&&"),
                IrInstruction("ret", [result]),
            ],
        )
        module = IrModule("logical_binop")
        module.add_function(IrFunction("main", [], boolean, [entry]))

        with self.assertRaisesRegex(LLVMBackendError, "operator '&&' is not supported"):
            emit_llvm_ir(module)

    def test_verifier_reports_invalid_llvm_ir(self):
        with self.assertRaisesRegex(LLVMBackendError, "LLVM IR verification failed"):
            verify_llvm_ir("this is not LLVM IR")


class JitRuntimeTests(unittest.TestCase):
    def _lower_project(self, source: str):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "main.pl").write_text(source, encoding="utf-8")
            project = ProjectLoader(root).load("main.pl")
            self.assertTrue(project.ok, "\n".join(str(d) for d in project.errors))
            return lower_project(project)

    def test_runs_imported_structs_and_enum_variants(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "types.pl").write_text(
                "pub struct BoxValue { value: i32 } "
                "pub enum Status { Ready, Failed }",
                encoding="utf-8",
            )
            (root / "main.pl").write_text(
                "from types import BoxValue, Status; "
                "func main -> i32 { "
                "if Status::Ready != Status::Ready return 1; "
                "return BoxValue(41).value + 1; }",
                encoding="utf-8",
            )
            project = ProjectLoader(root).load("main.pl")
            self.assertTrue(project.ok, "\n".join(str(d) for d in project.errors))

            module = lower_project(project)

        self.assertEqual(run_module(module), 42)

    def test_runs_standard_print_and_println_callbacks(self):
        module = self._lower_project(
            "import std; import std::io as io; "
            "func main -> i32 { "
            "std::print(\"hello \"); io::print(\"world \"); io::println(42); "
            "std::print(true); std::print(3.5f64); return 0; }"
        )
        output = StringIO()

        with redirect_stdout(output):
            result = run_module(module)

        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), "hello world 42\ntrue3.5")

    def test_runs_class_methods_with_implicit_self_and_defaults(self):
        module = self._lower_project(
            "import std; class Counter { priv let value: i32; "
            "priv func current() -> i32 { return self.value; } "
            "pub func keep() -> Counter { return self; } "
            "pub func add(amount: i32 = self.current()) -> i32 { "
            "return self.current() + amount; } } "
            "func make() -> Counter { std::print(\"made\"); return Counter(21); } "
            "func main -> i32 { return make().keep().add(); }"
        )
        output = StringIO()

        with redirect_stdout(output):
            self.assertEqual(run_module(module), 42)
        self.assertEqual(output.getvalue(), "made")

    def test_runs_generic_methods_with_implicit_self(self):
        module = self._lower_project(
            "class Box<T> { "
            "pub func keep() -> Box<T> { return self; } "
            "pub func echo(value: T) -> T { return value; } "
            "pub func other<U>(value: U) -> U { return value; } } "
            "type Numbers = Box<i64>; "
            "func main -> i32 { "
            "let box: Numbers = null; "
            "if box.keep().echo(42) != 42 return 1; "
            "return box.other(41) + 1; }"
        )

        self.assertEqual(run_module(module), 42)

    def test_runs_generic_class_methods_with_implicit_receiver(self):
        module = self._lower_project(
            "class Box<T> { "
            "pub func echo(self: Box<T>, value: T) -> T { return value; } } "
            "func main -> i32 { "
            "let box: Box<i32> = null; return box.echo(42); }"
        )

        self.assertEqual(run_module(module), 42)

    def test_runs_generic_class_methods_when_lowering_a_module(self):
        parsed = Parser(
            Source(
                "<method-test>",
                "class Box<T> { "
                "pub func keep() -> Box<T> { return self; } "
                "pub func echo(value: T) -> T { "
                "return value; } } "
                "type IntBox = Box<i32>; "
                "func main -> i32 { "
                "let box: IntBox = null; return box.keep().echo(42); }",
            ),
            module=True,
        ).parse()
        self.assertIsNone(parsed.error, parsed.error)

        self.assertEqual(run_module(lower_module(parsed.node)), 42)

    def test_runs_class_method_with_receiver_fields_and_default_argument(self):
        module = self._lower_project(
            "class Counter { pub let value: i32; "
            "priv func current(self: Counter) -> i32 { return self.value; } "
            "pub func add(self: Counter, amount: i32 = 32) -> i32 { "
            "return self.current() + amount; } } "
            "func main -> i32 { "
            "let counter: Counter = Counter(10); return counter.add(); }"
        )

        self.assertEqual(run_module(module), 42)

    def test_method_receiver_is_evaluated_once_for_function_fields(self):
        module = self._lower_project(
            "import std; "
            "class Handler { pub let callback: func(i32) -> i32; } "
            "func make() -> Handler { std::print(\"made\"); "
            "return Handler(func(value: i32) -> i32 { return value + 1; }); } "
            "func main -> i32 { return make().callback(41); }"
        )
        output = StringIO()

        with redirect_stdout(output):
            self.assertEqual(run_module(module), 42)
        self.assertEqual(output.getvalue(), "made")

    def test_generic_method_infers_its_own_type_parameters(self):
        module = self._lower_project(
            "class Box<T> { "
            "pub func echo<U>(self: Box<T>, value: U) -> U { return value; } } "
            "func main -> i32 { "
            "let box: Box<i64> = null; return box.echo(42); }"
        )

        self.assertEqual(run_module(module), 42)

    def test_imported_std_string_alias_uses_builtin_representation(self):
        module = self._lower_project(
            "from std import string; import std::io as io; "
            "func main -> i32 { "
            "let value: string = \"hello\"; "
            "if io::byte_length(value) != 5 return 1; "
            "if value[1] != 101u8 return 2; "
            "return 0; }"
        )

        self.assertEqual(run_module(module), 0)

    def test_renamed_std_string_alias_is_printable(self):
        module = self._lower_project(
            "from std import string as Text; import std::io as io; "
            "from std::collections import List; "
            "func main -> i32 { "
            "mut values: List<Text> = null; values = values.push(\"hello\"); "
            "let value: Text = values.get(0); io::println(value); return 0; }"
        )
        output = StringIO()

        with redirect_stdout(output):
            self.assertEqual(run_module(module), 0)
        self.assertEqual(output.getvalue(), "hello\n")

    def test_collection_methods_support_type_aliases(self):
        module = self._lower_project(
            "from std::collections import List; type Numbers = List<i32>; "
            "func main -> i32 { "
            "mut values: Numbers = null; values = values.push(42); "
            "return values.get(0); }"
        )

        self.assertEqual(run_module(module), 42)

    def test_collection_methods_support_module_qualified_types(self):
        module = self._lower_project(
            "import std::collections as collections; "
            "func main -> i32 { "
            "mut values: collections::List<i64> = null; "
            "values = values.push(41); values = values.push(1); "
            "if values.len() != 2 return 1; "
            "if values.get(0) != 41i64 return 2; "
            "mut scores: collections::Map<std::string, i64> = null; "
            "scores = scores.put(\"answer\", values.get(0)); "
            "if scores.get(\"answer\") != 41i64 return 3; "
            "return 0; }"
        )

        self.assertEqual(run_module(module), 0)

    def test_collection_methods_support_named_import_aliases(self):
        module = self._lower_project(
            "from std::collections import List as Seq, Map as Mapping; "
            "func main -> i32 { "
            "mut values: Seq<i32> = null; "
            "values = values.push(42); "
            "mut scores: Mapping<i32, i32> = null; "
            "scores = scores.put(1, values.get(0)); "
            "return scores.get(1); }"
        )

        self.assertEqual(run_module(module), 42)

    def test_writes_diagnostics_to_stderr(self):
        module = self._lower_project(
            "import std::io as io; "
            "func main -> i32 { "
            "io::eprint(\"diagnostic \"); "
            "io::eprintln(42); return 0; }"
        )
        output = StringIO()
        errors = StringIO()

        with redirect_stdout(output), redirect_stderr(errors):
            run_module(module)

        self.assertEqual(output.getvalue(), "")
        self.assertEqual(errors.getvalue(), "diagnostic 42\n")

    def test_runs_format_and_read_line_callbacks(self):
        module = self._lower_project(
            "import std; import std::io as io; "
            "func main -> i32 { "
            "io::println(io::format(\"value: {}\", 42)); "
            "io::println(io::format(\"counter = \", 7)); "
            "std::print(io::read_line()); return 0; }"
        )
        output = StringIO()

        with redirect_stdout(output), patch("sys.stdin", StringIO("input text\r\n")):
            run_module(module)

        self.assertEqual(output.getvalue(), "value: 42\ncounter = 7\ninput text")

    def test_runs_file_io_callbacks(self):
        module = self._lower_project(
            "import std::io as io; "
            "func copy_file(source: *u8, destination: *u8) { "
            "let contents: std::string = io::read_file(source); "
            "io::write_file(destination, contents); } "
            "func main -> i32 { return 0; }"
        )
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.txt"
            destination = root / "destination.txt"
            expected = "Platinum file I/O: 世界\n".encode("utf-8")
            source.write_bytes(expected)
            source_argument = ctypes.create_string_buffer(os.fsencode(source))
            destination_argument = ctypes.create_string_buffer(
                os.fsencode(destination)
            )

            result = run_module(
                module,
                entry_point="copy_file",
                arguments=(
                    ctypes.addressof(source_argument),
                    ctypes.addressof(destination_argument),
                ),
            )

            self.assertIsNone(result)
            self.assertEqual(destination.read_bytes(), expected)

    def test_runs_file_read_callback_with_string_path(self):
        module = self._lower_project(
            "import std::io as io; "
            "func read_file(path: std::string) -> std::string { "
            "return io::read_file_path(path); } "
            "func main -> i32 { return 0; }"
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "source.txt"
            expected = "Platinum file I/O: 世界\n".encode("utf-8")
            path.write_bytes(expected)

            result = run_module(
                module,
                entry_point="read_file",
                arguments=(str(path),),
            )

            self.assertEqual(result, expected.decode("utf-8"))

    def test_file_read_rejects_embedded_nul_bytes(self):
        module = self._lower_project(
            "import std::io as io; "
            "func load_file(path: *u8) -> std::string { "
            "return io::read_file(path); } "
            "func main -> i32 { return 0; }"
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "binary.dat"
            path.write_bytes(b"before\0after")
            path_argument = ctypes.create_string_buffer(os.fsencode(path))

            with self.assertRaisesRegex(JitError, "embedded NUL byte"):
                run_module(
                    module,
                    entry_point="load_file",
                    arguments=(ctypes.addressof(path_argument),),
                )

    def test_file_read_failure_remains_safe_if_result_is_used(self):
        module = self._lower_project(
            "import std::io as io; "
            "func read_first_byte(path: *u8) -> i32 { "
            "let contents: std::string = io::read_file(path); "
            "if contents[0] != 0u8 return 1; "
            "return 0; } "
            "func main -> i32 { return 0; }"
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "missing.txt"
            path_argument = ctypes.create_string_buffer(os.fsencode(path))

            with self.assertRaisesRegex(
                JitError,
                "host runtime callback failed:",
            ):
                run_module(
                    module,
                    entry_point="read_first_byte",
                    arguments=(ctypes.addressof(path_argument),),
                )

    def test_runs_string_byte_helpers_and_indexing(self):
        module = self._lower_project(
            "import std::io as io; "
            "func main -> i32 { "
            "let text: std::string = \"h世界!\"; "
            "if io::byte_length(text) != 8 return 1; "
            "if text[1] != 228u8 return 2; "
            "let sliced: std::string = io::slice(text, 1, 6); "
            "if io::byte_length(sliced) != 6 return 3; "
            "let joined: std::string = io::concat(sliced, \"!\"); "
            "if io::byte_length(joined) != 7 return 4; "
            "if joined[0] != 228u8 return 5; "
            "if joined[6] != 33u8 return 6; "
            "return 0; }"
        )

        self.assertEqual(run_module(module), 0)

    def test_runs_portable_path_runtime_helpers(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "src" / "main.pl"
            path.parent.mkdir()
            path.write_text("", encoding="utf-8")
            quoted_path = json.dumps(str(path))
            source = (
                "import std::path as path; import std::io as io; "
                "func main -> i32 { "
                "let module_file: std::string = path::module_file(\"std::io\"); "
                "if io::byte_length(path::filename(module_file)) != 5 "
                "return 1; "
                "if path::filename(module_file)[0] != 105u8 return 2; "
                "if io::byte_length(path::parent(module_file)) != 3 return 3; "
                f"if !path::exists({quoted_path}) return 4; "
                f"if io::byte_length(path::filename({quoted_path})) != 7 "
                "return 5; "
                f"if io::byte_length(path::parent({quoted_path})) != "
                f"{len(str(path.parent).encode('utf-8'))} return 6; "
                "if io::byte_length(path::parent(\"folder/\")) != 6 "
                "return 7; "
                f"let joined: std::string = path::join("
                f"path::parent({quoted_path}), path::filename({quoted_path})); "
                f"if io::byte_length(joined) != "
                f"{len(str(path).encode('utf-8'))} return 8; "
                "return 0; }"
            )
            module = self._lower_project(source)
            self.assertEqual(run_module(module), 0)

    def test_path_parent_cstr_accepts_pointer_arguments(self):
        module = self._lower_project(
            "import std::path as path; "
            "func get_parent(value: *u8) -> std::string { "
            "return path::parent_cstr(value); } "
            "func main -> i32 { return 0; }"
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "src" / "main.pl"
            path.parent.mkdir()
            path.write_text("", encoding="utf-8")
            path_argument = ctypes.create_string_buffer(os.fsencode(path))

            result = run_module(
                module,
                entry_point="get_parent",
                arguments=(ctypes.addressof(path_argument),),
            )

        self.assertEqual(result, str(path.parent))

    def test_byte_literal_compares_with_string_index(self):
        module = self._lower_project(
            "func main -> i32 { "
            "let letter: std::string = \"A\"; "
            "let slash: std::string = \"\\\\\"; "
            "if letter[0] != b'A' return 1; "
            "if slash[0] != b'\\\\' return 2; "
            "return 0; }"
        )

        ir_text = print_ir(module)
        llvm_ir = emit_llvm_ir(module)
        verify_llvm_ir(llvm_ir)

        self.assertIn("const 65 => u8", ir_text)
        self.assertIn("const 92 => u8", ir_text)
        self.assertIn("icmp ne i8", llvm_ir)

    def test_rejects_invalid_module_path(self):
        module = self._lower_project(
            "import std::path as path; "
            "func main -> i32 { "
            "path::module_file(\"std::::io\"); return 0; }"
        )

        with self.assertRaisesRegex(JitError, "invalid module path"):
            run_module(module)

    def test_reports_out_of_range_string_slice(self):
        module = self._lower_project(
            "import std::io as io; "
            "func main -> i32 { "
            "let ignored: std::string = io::slice(\"abc\", 2, 2); "
            "if ignored[0] != 0u8 return 1; "
            "return 0; }"
        )

        with self.assertRaisesRegex(
            JitError,
            "string slice range is out of bounds",
        ):
            run_module(module)

    def test_runs_generic_list_and_map_callbacks(self):
        module = self._lower_project(
            "from std::collections import List, Map; "
            "func main -> i32 { "
            "mut values: List<i32> = null; "
            "if values.len() != 0 return 1; "
            "values = values.push(10); "
            "values = values.push(32); "
            "values.set(0, 11); "
            "if values.len() != 2 return 2; "
            "let last: i32 = values.pop(); "
            "if last != 32 return 3; "
            "if values.get(0) != 11 return 4; "
            "mut nested: List<List<i32>> = null; "
            "nested = nested.push(values); "
            "let first: List<i32> = nested.get(0); "
            "if first.get(0) != 11 return 11; "
            "mut scores: Map<std::string, i32> = null; "
            "if scores.len() != 0 return 5; "
            "scores = scores.put(\"answer\", 42); "
            "if scores.len() != 1 return 6; "
            "if !scores.contains(\"answer\") return 7; "
            "if scores.get(\"answer\") != 42 return 8; "
            "if !scores.remove(\"answer\") return 9; "
            "if scores.contains(\"answer\") return 10; "
            "return last; }"
        )

        self.assertEqual(run_module(module), 32)

    def test_collection_callbacks_round_trip_strings(self):
        module = self._lower_project(
            "import std; from std::collections import List; "
            "func main -> i32 { "
            "mut words: List<std::string> = null; "
            "words = words.push(\"hello\"); "
            "std::print(words.get(0)); return 0; }"
        )
        output = StringIO()

        with redirect_stdout(output):
            self.assertEqual(run_module(module), 0)

        self.assertEqual(output.getvalue(), "hello")

    def test_collection_callback_errors_are_reported(self):
        sources = (
            (
                "from std::collections import List; "
                "func main -> i32 { "
                "let values: List<i32> = null; return values.get(0); }",
                "list index out of range",
            ),
            (
                "from std::collections import Map; "
                "func main -> i32 { "
                "let values: Map<std::string, i32> = null; "
                "return values.get(\"missing\"); }",
                "Map has no key",
            ),
        )
        for source, error in sources:
            with self.subTest(error=error):
                with self.assertRaisesRegex(
                    JitError,
                    f"host runtime callback failed: .*{error}",
                ):
                    run_module(self._lower_project(source))

    def test_rejects_unimplemented_external_functions_before_execution(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "lib.pl").write_text(
                "pub func native_value() -> i32;",
                encoding="utf-8",
            )
            (root / "main.pl").write_text(
                "import lib; func main -> i32 { return lib::native_value(); }",
                encoding="utf-8",
            )
            project = ProjectLoader(root).load("main.pl")
            self.assertTrue(project.ok, "\n".join(str(d) for d in project.errors))
            module = lower_project(project)

        with self.assertRaisesRegex(
            JitError,
            "no shared library configured.*@link.*--link-lib",
        ):
            run_module(module)

    def test_rejects_generic_external_functions_before_execution(self):
        module = self._lower_project(
            "pub func native_identity<T>(value: T) -> T; "
            "func main -> i32 { return native_identity(0); }"
        )

        with self.assertRaisesRegex(
            JitError,
            "generic external function.*cannot use the C ABI",
        ):
            run_module(module)

    def test_runs_builtin_debug_print(self):
        parsed = Parser(
            Source("<jit-test>", 'func main { $print("hello", 42, true); }'),
            module=True,
        ).parse()
        if parsed.error is not None or parsed.node is None:
            self.fail(f"failed to parse JIT test source: {parsed.error}")
        module = lower_module(parsed.node, "jit_debug_print")
        output = StringIO()

        with redirect_stdout(output):
            run_module(module)

        self.assertEqual(output.getvalue(), "hello 42 True\n")


if __name__ == "__main__":
    unittest.main()
