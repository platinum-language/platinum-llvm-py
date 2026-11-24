import unittest

from platinum.lexer import Source
from platinum.parser import Parser
from platinum.semantic import SemanticAnalyzer


def analyze(source: str):
    parsed = Parser(Source(source_path="<semantic-matrix>", source_code=source), module=True).parse()
    if parsed.error:
        return None, parsed.error
    return SemanticAnalyzer().analyze(parsed.node), None


class LiteralTypeMatrixTests(unittest.TestCase):
    def test_integer_literals(self):
        for literal in ("0", "42", "42u32", "42i64", "42usize", "0xFF", "0b101", "0o17"):
            with self.subTest(literal=literal):
                result, _ = analyze(f"func f {{ let x = {literal}; }}")
                self.assertTrue(result.ok)

    def test_float_literals(self):
        for literal in ("1.", ".5", "1.25", "1e3", "1.25f32", "1.25f64"):
            with self.subTest(literal=literal):
                result, _ = analyze(f"func f {{ let x = {literal}; }}")
                self.assertTrue(result.ok)

    def test_other_literals(self):
        for literal in ('"text"', "'A'", "true", "false", "null"):
            with self.subTest(literal=literal):
                result, _ = analyze(f"func f {{ let x = {literal}; }}")
                self.assertTrue(result.ok)


class VariableTypeMatrixTests(unittest.TestCase):
    def test_builtin_matching_initializers(self):
        cases = (
            ("i32", "42"),
            ("f64", "1.25"),
            ("bool", "true"),
            ("char", "'A'"),
            ("std::string", '"text"'),
            ("null", "null"),
        )
        for type_name, literal in cases:
            with self.subTest(type_name=type_name):
                result, _ = analyze(f"func f {{ let x:{type_name}={literal}; }}")
                self.assertTrue(result.ok)

    def test_builtin_mismatches(self):
        cases = (
            ("i32", "true"),
            ("f64", '"text"'),
            ("bool", "42"),
            ("char", '"text"'),
            ("std::string", "42"),
        )
        for type_name, literal in cases:
            with self.subTest(type_name=type_name):
                result, _ = analyze(f"func f {{ let x:{type_name}={literal}; }}")
                self.assertFalse(result.ok)

    def test_unknown_type(self):
        result, _ = analyze("func f { let x:Missing=null; }")
        self.assertFalse(result.ok)

    def test_no_type_no_initializer(self):
        result, parser_error = analyze("func f { let x; }")
        self.assertIsNone(result)
        self.assertIsNotNone(parser_error)

    def test_duplicate_variables(self):
        result, _ = analyze("func f { let x:i32=1; let x:i32=2; }")
        self.assertFalse(result.ok)


class AssignmentMatrixTests(unittest.TestCase):
    def test_matching_assignments(self):
        cases = (
            ("i32", "1", "2"),
            ("f64", "1.0", "2.0"),
            ("bool", "true", "false"),
        )
        for type_name, initial, value in cases:
            with self.subTest(type_name=type_name):
                result, _ = analyze(f"func f {{ mut x:{type_name}={initial}; x={value}; }}")
                self.assertTrue(result.ok)

    def test_mismatching_assignments(self):
        cases = (
            ("i32", "1", "true"),
            ("f64", "1.0", '"text"'),
            ("bool", "true", "1"),
        )
        for type_name, initial, value in cases:
            with self.subTest(type_name=type_name):
                result, _ = analyze(f"func f {{ mut x:{type_name}={initial}; x={value}; }}")
                self.assertFalse(result.ok)

    def test_literal_assignment_target_rejected(self):
        result, parser_error = analyze("func f { 1=2; }")
        self.assertIsNone(result)
        self.assertIsNotNone(parser_error)

    def test_member_assignment(self):
        result, _ = analyze("struct S { mut x:i32 } func f { let s:S=null; s.x=2; }")
        self.assertTrue(result.ok)

    def test_index_assignment(self):
        result, _ = analyze("func f { let a:[i32]=null; a[0]=2; }")
        self.assertTrue(result.ok)


class ExpressionOperatorMatrixTests(unittest.TestCase):
    def test_arithmetic_binary_types(self):
        for expression in ("1+2", "1-2", "2*3", "6/3", "7%4", "1<<2", "8>>2", "8>>>2"):
            with self.subTest(expression=expression):
                result, _ = analyze(f"func f {{ let x=i32= {expression}; }}")
                self.assertTrue(result.ok)

    def test_comparison_returns_bool(self):
        for expression in ("1<2", "1<=2", "1>2", "1>=2", "1==2", "1!=2"):
            with self.subTest(expression=expression):
                result, _ = analyze(f"func f {{ let x:bool={expression}; }}")
                self.assertTrue(result.ok)

    def test_logic_requires_bool(self):
        for expression in ("true&&false", "true||false"):
            with self.subTest(expression=expression):
                result, _ = analyze(f"func f {{ let x:bool={expression}; }}")
                self.assertTrue(result.ok)
        result, _ = analyze("func f { let x:bool=1&&true; }")
        self.assertFalse(result.ok)

    def test_unary_operators(self):
        cases = ("-1", "+1", "!true", "~1")
        for expression in cases:
            with self.subTest(expression=expression):
                result, _ = analyze(f"func f {{ let x={expression}; }}")
                self.assertTrue(result.ok)

    def test_pointer_address_dereference(self):
        result, _ = analyze("func f { let x:i32=1; let p:*i32=&x; let y:i32=*p; }")
        self.assertTrue(result.ok)

    def test_dereference_scalar_rejected(self):
        result, _ = analyze("func f { let x:i32=1; let y:i32=*x; }")
        self.assertFalse(result.ok)

    def test_ternary_matching_branches(self):
        result, _ = analyze("func f { let x:i32=true?1:0; }")
        self.assertTrue(result.ok)

    def test_ternary_mismatched_branches(self):
        result, _ = analyze("func f { let x=true?1:true; }")
        self.assertFalse(result.ok)

    def test_ternary_non_bool_condition(self):
        result, _ = analyze("func f { let x:i32=1?1:0; }")
        self.assertFalse(result.ok)


class CallMatrixTests(unittest.TestCase):
    def test_matching_named_call(self):
        result, _ = analyze("func add(a:i32,b:i32)->i32 { return a+b; } func f { let x:i32=add(1,2); }")
        self.assertTrue(result.ok)

    def test_named_call_too_few_arguments(self):
        result, _ = analyze("func add(a:i32,b:i32)->i32 { return a+b; } func f { let x:i32=add(1); }")
        self.assertFalse(result.ok)

    def test_named_call_too_many_arguments(self):
        result, _ = analyze("func add(a:i32)->i32 { return a; } func f { let x:i32=add(1,2); }")
        self.assertFalse(result.ok)

    def test_named_call_argument_mismatch(self):
        result, _ = analyze("func add(a:i32)->i32 { return a; } func f { let x:i32=add(true); }")
        self.assertFalse(result.ok)

    def test_unknown_named_call(self):
        result, _ = analyze("func f { missing(1); }")
        self.assertFalse(result.ok)

    def test_lambda_assignment_and_call(self):
        result, _ = analyze(
            "func f { let cb:func(i32)->i32=func(x:i32)->i32 { return x; }; let y:i32=cb(1); }"
        )
        self.assertTrue(result.ok)

    def test_lambda_argument_mismatch(self):
        result, _ = analyze(
            "func f { let cb:func(i32)->i32=func(x:i32)->i32 { return x; }; let y:i32=cb(true); }"
        )
        self.assertFalse(result.ok)

    def test_member_call(self):
        result, _ = analyze("struct S { x:i32 } func f { let s:S=null; s.method(); }")
        self.assertFalse(result.ok)

    def test_index_call(self):
        result, _ = analyze("func f { let cb:[func(i32)->i32]=null; cb[0](1); }")
        self.assertTrue(result.ok)


class TypeMatrixTests(unittest.TestCase):
    def test_pointer_type_assignment(self):
        result, _ = analyze("func f { let p:*i32=null; }")
        self.assertTrue(result.ok)

    def test_reference_type_assignment(self):
        result, _ = analyze("func f { let p:&i32=null; }")
        self.assertTrue(result.ok)

    def test_array_type_assignment(self):
        result, _ = analyze("func f { let a:[i32]=null; }")
        self.assertTrue(result.ok)

    def test_fixed_array_type_assignment(self):
        result, _ = analyze("func f { let a:[i32;16]=null; }")
        self.assertTrue(result.ok)

    def test_tuple_type_assignment(self):
        result, _ = analyze("func f { let t:(i32,f64)=null; }")
        self.assertTrue(result.ok)

    def test_union_type_assignment(self):
        result, _ = analyze("func f { let x:i32|f64=null; }")
        self.assertTrue(result.ok)

    def test_generic_type_assignment(self):
        result, _ = analyze("func f { let x:Vec<i32>=null; }")
        self.assertTrue(result.ok)

    def test_function_type_assignment(self):
        result, _ = analyze("func f { let cb:func(i32)->i32=null; }")
        self.assertTrue(result.ok)

    def test_enum_subset_type_assignment(self):
        result, _ = analyze("enum C { A, B } func f { let x:C::{A}=null; }")
        self.assertTrue(result.ok)

    def test_unknown_enum_variant_subset(self):
        result, _ = analyze("enum C { A, B } func f { let x:C::{Z}=null; }")
        self.assertFalse(result.ok)


class ReturnMatrixTests(unittest.TestCase):
    def test_i32_return(self):
        result, _ = analyze("func f()->i32 { return 1; }")
        self.assertTrue(result.ok)

    def test_i32_return_mismatch(self):
        result, _ = analyze("func f()->i32 { return true; }")
        self.assertFalse(result.ok)

    def test_i32_missing_return_value(self):
        result, _ = analyze("func f()->i32 { return; }")
        self.assertFalse(result.ok)

    def test_void_return(self):
        result, _ = analyze("func f() { return; }")
        self.assertTrue(result.ok)

    def test_void_value_return_rejected(self):
        result, _ = analyze("func f() { return 1; }")
        self.assertFalse(result.ok)

    def test_return_outside_function(self):
        result, _ = analyze("return 1;")
        self.assertFalse(result.ok)


class GenericDeclarationMatrixTests(unittest.TestCase):
    def test_generic_function(self):
        result, _ = analyze("func id<T>(x:T)->T { return x; }")
        self.assertTrue(result.ok)

    def test_generic_class(self):
        result, _ = analyze("class Box<T> { pub let value:T; }")
        self.assertTrue(result.ok)

    def test_generic_enum(self):
        result, _ = analyze("enum Option<T> { Some(T), None }")
        self.assertTrue(result.ok)

    def test_generic_unknown_parameter_usage(self):
        result, _ = analyze("func f(x:T)->T { return x; }")
        self.assertFalse(result.ok)


class ScopeAndDeclarationMatrixTests(unittest.TestCase):
    def test_unknown_name(self):
        result, _ = analyze("func f { let x:i32=missing; }")
        self.assertFalse(result.ok)

    def test_scope_shadowing(self):
        result, _ = analyze("func f { let x:i32=1; if true { let x:i32=2; } }")
        self.assertTrue(result.ok)

    def test_duplicate_function(self):
        result, _ = analyze("func f(){} func f(){}")
        self.assertFalse(result.ok)

    def test_duplicate_struct_field(self):
        result, _ = analyze("struct S { x:i32, x:f64 }")
        self.assertFalse(result.ok)

    def test_duplicate_enum_variant(self):
        result, _ = analyze("enum E { A, A }")
        self.assertFalse(result.ok)

    def test_duplicate_interface_method(self):
        result, _ = analyze("interface I { func f(); func f(); }")
        self.assertFalse(result.ok)

    def test_import_alias_binding(self):
        result, _ = analyze("from lib import a as A, b as B;")
        self.assertTrue(result.ok)

    def test_duplicate_alias_binding(self):
        result, _ = analyze("from lib1 import a as X; from lib2 import b as X;")
        self.assertFalse(result.ok)


class DemoAndDebugIntegrationTests(unittest.TestCase):
    def test_demo_semantic(self):
        from pathlib import Path
        source = Source.new(str(Path("examples") / "demo.platinum"))
        parsed = Parser(source, module=True).parse()
        self.assertIsNone(parsed.error)
        result = SemanticAnalyzer().analyze(parsed.node)
        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))


if __name__ == "__main__":
    unittest.main()
