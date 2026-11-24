import unittest

from platinum.lexer import Source
from platinum.parser import Parser
from platinum.semantic import SemanticAnalyzer


def analyze(source: str):
    parsed = Parser(Source(source_path="<semantic-coverage>", source_code=source), module=True).parse()
    if parsed.error:
        return None, parsed.error
    return SemanticAnalyzer().analyze(parsed.node), None


class InferenceCoverageTests(unittest.TestCase):
    def test_mut_inferred_integer(self):
        result, _ = analyze("func f { mut x = 1; x = 2; }")
        self.assertTrue(result.ok)

    def test_mut_inferred_mismatch(self):
        result, _ = analyze("func f { mut x = 1; x = true; }")
        self.assertFalse(result.ok)

    def test_const_inferred_bool(self):
        result, _ = analyze("func f { const x = true; }")
        self.assertTrue(result.ok)

    def test_inferred_value_used_by_initializer(self):
        result, _ = analyze("func f { let x = 1; let y:i32 = x; }")
        self.assertTrue(result.ok)

    def test_inferred_member_initialier(self):
        result, _ = analyze("struct S { x:i32 } func f { let s:S=null; let y:i32=s.x; }")
        self.assertTrue(result.ok)

    def test_inferred_array_element(self):
        result, _ = analyze("func f { let a:[i32]=null; let x:i32=a[0]; }")
        self.assertTrue(result.ok)

    def test_inferred_call_return(self):
        result, _ = analyze("func add()->i32 { return 1; } func f { let x:i32=add(); }")
        self.assertTrue(result.ok)

    def test_inferred_lambda_call(self):
        result, _ = analyze("func f { let cb=func(x:i32)->i32 { return x; }; let y:i32=cb(1); }")
        self.assertTrue(result.ok)

    def test_inferred_function_variable_assignment(self):
        result, _ = analyze("func add(x:i32)->i32 { return x; } func f { let cb=add; let y:i32=cb(1); }")
        self.assertTrue(result.ok)

    def test_lambda_as_argument(self):
        result, _ = analyze("func apply(cb:func(i32)->i32,x:i32)->i32 { return cb(x); } func f { let y:i32=apply(func(x:i32)->i32 { return x; },1); }")
        self.assertTrue(result.ok)

    def test_lambda_returned_by_function(self):
        result, _ = analyze("func make()->func(i32)->i32 { return func(x:i32)->i32 { return x; }; }")
        self.assertTrue(result.ok)


class AssignmentCoverageTests(unittest.TestCase):
    def test_name_assignment(self):
        result, _ = analyze("func f { mut x:i32=1; x=2; }")
        self.assertTrue(result.ok)

    def test_compound_assignment(self):
        result, _ = analyze("func f { mut x:i32=1; x+=2; x-=1; x*=2; x/=1; x%=2; }")
        self.assertTrue(result.ok)

    def test_member_assignment_matching(self):
        result, _ = analyze("struct S { mut x:i32 } func f { let s:S=null; s.x=2; }")
        self.assertTrue(result.ok)

    def test_member_assignment_mismatch(self):
        result, _ = analyze("struct S { x:i32 } func f { let s:S=null; s.x=true; }")
        self.assertFalse(result.ok)

    def test_index_assignment_matching(self):
        result, _ = analyze("func f { let a:[i32]=null; a[0]=2; }")
        self.assertTrue(result.ok)

    def test_index_assignment_mismatch(self):
        result, _ = analyze("func f { let a:[i32]=null; a[0]=true; }")
        self.assertFalse(result.ok)

    def test_index_requires_integer(self):
        result, _ = analyze("func f { let a:[i32]=null; let x:i32=a[true]; }")
        self.assertFalse(result.ok)

    def test_literal_assignment_target_parser_error(self):
        result, parser_error = analyze("func f { 1=2; }")
        self.assertIsNotNone(parser_error)
        self.assertIsNone(result)

    def test_dereference_assignment(self):
        result, _ = analyze("func f { let p:*i32=null; *p=2; }")
        self.assertTrue(result.ok)

    def test_scalar_dereference_assignment_rejected(self):
        result, _ = analyze("func f { let x:i32=1; *x=2; }")
        self.assertFalse(result.ok)


class MemberAndIndexCoverageTests(unittest.TestCase):
    def test_struct_member_read(self):
        result, _ = analyze("struct S { x:i32 } func f { let s:S=null; let y:i32=s.x; }")
        self.assertTrue(result.ok)

    def test_unknown_struct_member(self):
        result, _ = analyze("struct S { x:i32 } func f { let s:S=null; let y=s.missing; }")
        self.assertFalse(result.ok)

    def test_nested_member_read(self):
        result, _ = analyze("struct A { s:S } struct S { x:i32 } func f { let a:A=null; let y:i32=a.s.x; }")
        self.assertTrue(result.ok)

    def test_array_index_read(self):
        result, _ = analyze("func f { let a:[i32]=null; let y:i32=a[0]; }")
        self.assertTrue(result.ok)

    def test_tuple_index_read(self):
        result, _ = analyze("func f { let t:(i32,f64)=null; let y:i32=t[0]; }")
        self.assertTrue(result.ok)

    def test_member_call_unknown(self):
        result, _ = analyze("struct S { x:i32 } func f { let s:S=null; s.missing(); }")
        self.assertFalse(result.ok)

    def test_index_call_with_function_array(self):
        result, _ = analyze("func f { let callbacks:[func(i32)->i32]=null; callbacks[0](1); }")
        self.assertTrue(result.ok)


class CallCoverageTests(unittest.TestCase):
    def test_matching_call(self):
        result, _ = analyze("func add(a:i32,b:i32)->i32 { return a+b; } func f { let x:i32=add(1,2); }")
        self.assertTrue(result.ok)

    def test_too_few_arguments(self):
        result, _ = analyze("func add(a:i32,b:i32)->i32 { return a+b; } func f { add(1); }")
        self.assertFalse(result.ok)

    def test_too_many_arguments(self):
        result, _ = analyze("func add(a:i32)->i32 { return a; } func f { add(1,2); }")
        self.assertFalse(result.ok)

    def test_argument_type_mismatch(self):
        result, _ = analyze("func add(a:i32)->i32 { return a; } func f { add(true); }")
        self.assertFalse(result.ok)

    def test_default_parameter_type_valid(self):
        result, _ = analyze("func add(a:i32,b:i32=10)->i32 { return a+b; } func f { add(1); }")
        self.assertTrue(result.ok)

    def test_default_parameter_type_mismatch(self):
        result, _ = analyze("func add(a:i32,b:i32=true)->i32 { return a+b; }")
        self.assertFalse(result.ok)

    def test_unknown_call(self):
        result, _ = analyze("func f { missing(); }")
        self.assertFalse(result.ok)

    def test_named_function_as_value(self):
        result, _ = analyze("func add(a:i32)->i32 { return a; } func f { let cb:func(i32)->i32=add; let y:i32=cb(1); }")
        self.assertTrue(result.ok)

    def test_lambda_as_value(self):
        result, _ = analyze("func f { let cb:func(i32)->i32=func(x:i32)->i32 { return x; }; }")
        self.assertTrue(result.ok)

    def test_lambda_as_argument(self):
        result, _ = analyze("func apply(cb:func(i32)->i32,x:i32)->i32 { return cb(x); } func f { apply(func(x:i32)->i32 { return x; },1); }")
        self.assertTrue(result.ok)


class GenericCoverageTests(unittest.TestCase):
    def test_generic_function(self):
        result, _ = analyze("func id<T>(x:T)->T { return x; }")
        self.assertTrue(result.ok)

    def test_generic_unknown_parameter(self):
        result, _ = analyze("func f(x:T)->T { return x; }")
        self.assertFalse(result.ok)

    def test_generic_class(self):
        result, _ = analyze("class Box<T> { pub let value:T; }")
        self.assertTrue(result.ok)

    def test_generic_enum(self):
        result, _ = analyze("enum Option<T> { Some(T), None }")
        self.assertTrue(result.ok)

    def test_generic_type_usage(self):
        result, _ = analyze("func f { let x:Vec<i32>=null; }")
        self.assertTrue(result.ok)

    def test_nested_generic_type(self):
        result, _ = analyze("func f { let x:Vec<Vec<i32>>=null; }")
        self.assertTrue(result.ok)

    def test_unclosed_generic_parser_error(self):
        result, parser_error = analyze("func f { let x:Vec<i32=null; }")
        self.assertIsNotNone(parser_error)
        self.assertIsNone(result)


class CompositeTypeCoverageTests(unittest.TestCase):
    def test_union_assignment_null(self):
        result, _ = analyze("func f { let x:i32|f64|null=null; }")
        self.assertTrue(result.ok)

    def test_union_assignment_matches_one(self):
        result, _ = analyze("func f { let x:i32|f64=1; }")
        self.assertTrue(result.ok)

    def test_tuple_assignment(self):
        result, _ = analyze("func f { let x:(i32,f64)=null; }")
        self.assertTrue(result.ok)

    def test_function_type_assignment(self):
        result, _ = analyze("func f { let cb:func(i32)->i32=null; }")
        self.assertTrue(result.ok)

    def test_pointer_assignment(self):
        result, _ = analyze("func f { let p:*i32=null; }")
        self.assertTrue(result.ok)

    def test_reference_assignment(self):
        result, _ = analyze("func f { let p:&i32=null; }")
        self.assertTrue(result.ok)

    def test_array_assignment(self):
        result, _ = analyze("func f { let a:[i32]=null; }")
        self.assertTrue(result.ok)

    def test_fixed_array_assignment(self):
        result, _ = analyze("func f { let a:[i32;16]=null; }")
        self.assertTrue(result.ok)

    def test_enum_subset_assignment(self):
        result, _ = analyze("enum C { A, B } func f { let x:C::{A}=null; }")
        self.assertTrue(result.ok)

    def test_unknown_enum_subset_variant(self):
        result, _ = analyze("enum C { A, B } func f { let x:C::{Z}=null; }")
        self.assertFalse(result.ok)


class EnumStructInterfaceCoverageTests(unittest.TestCase):
    def test_duplicate_enum_variant(self):
        result, _ = analyze("enum E { A, A }")
        self.assertFalse(result.ok)

    def test_duplicate_struct_field(self):
        result, _ = analyze("struct S { x:i32, x:f64 }")
        self.assertFalse(result.ok)

    def test_duplicate_interface_method(self):
        result, _ = analyze("interface I { func f(); func f(); }")
        self.assertFalse(result.ok)

    def test_enum_payload_types(self):
        result, _ = analyze("enum E { A(i32), B(f64,bool), Unit }")
        self.assertTrue(result.ok)

    def test_enum_discriminants(self):
        result, _ = analyze("enum E { A=1, B=2 }")
        self.assertTrue(result.ok)

    def test_class_multiple_bases(self):
        result, _ = analyze("class A {} class B {} class C:A,B {}")
        self.assertTrue(result.ok)

    def test_class_unknown_base(self):
        result, _ = analyze("class C:Missing {}")
        self.assertFalse(result.ok)

    def test_visibility_aliases(self):
        for visibility in ("pub", "public", "priv", "private", "prot", "protected"):
            with self.subTest(visibility=visibility):
                result, _ = analyze(f"class C {{ {visibility} let x:i32=1; }}")
                self.assertTrue(result.ok)


class ImportAndNamespaceCoverageTests(unittest.TestCase):
    def test_plain_import(self):
        result, _ = analyze("import lib;")
        self.assertTrue(result.ok)

    def test_aliased_module_import(self):
        result, _ = analyze("import lib::core as core;")
        self.assertTrue(result.ok)

    def test_from_import_names(self):
        result, _ = analyze("from lib import a,b,c;")
        self.assertTrue(result.ok)

    def test_from_import_aliases(self):
        result, _ = analyze("from lib import a as A,b as B;")
        self.assertTrue(result.ok)

    def test_duplicate_alias_binding(self):
        result, _ = analyze("from lib1 import a as X; from lib2 import b as X;")
        self.assertFalse(result.ok)


class ControlFlowCoverageTests(unittest.TestCase):
    def test_break_nearest_loop(self):
        result, _ = analyze("func f { loop { break; } }")
        self.assertTrue(result.ok)

    def test_break_outside_loop(self):
        result, _ = analyze("func f { break; }")
        self.assertFalse(result.ok)

    def test_continue_nearest_loop(self):
        result, _ = analyze("func f { loop { continue; } }")
        self.assertTrue(result.ok)

    def test_continue_outside_loop(self):
        result, _ = analyze("func f { continue; }")
        self.assertFalse(result.ok)

    def test_labeled_break_valid(self):
        result, _ = analyze("func f { 'outer loop { break 'outer; } }")
        self.assertTrue(result.ok)

    def test_labeled_break_unknown(self):
        result, _ = analyze("func f { loop { break 'missing; } }")
        self.assertFalse(result.ok)

    def test_return_match(self):
        result, _ = analyze("func f()->i32 { return 1; }")
        self.assertTrue(result.ok)

    def test_return_mismatch(self):
        result, _ = analyze("func f()->i32 { return true; }")
        self.assertFalse(result.ok)

    def test_void_return_value(self):
        result, _ = analyze("func f() { return 1; }")
        self.assertFalse(result.ok)

    def test_return_outside_function(self):
        result, _ = analyze("return 1;")
        self.assertFalse(result.ok)

    def _lambda_return_test(self):
        return analyze("func f { let cb=func()->i32 { return 1; }; }")

    def test_lambda_return_valid(self):
        result, _ = self._lambda_return_test()
        self.assertTrue(result.ok)


class AttributeCoverageTests(unittest.TestCase):
    def test_inline_attribute(self):
        result, _ = analyze("@inline func f() {}")
        self.assertTrue(result.ok)

    def test_tag_attribute_with_arguments(self):
        result, _ = analyze("@tag(test) func f() {}")
        self.assertTrue(result.ok)

    def test_multiple_attributes(self):
        result, _ = analyze("@tag(test) @inline func f() {}")
        self.assertTrue(result.ok)

    def test_attribute_on_class(self):
        result, _ = analyze("@tag(Circle) class C {}")
        self.assertTrue(result.ok)


class ReturnAndDemoCoverageTests(unittest.TestCase):
    def test_demo_module(self):
        source = Source.new("examples/demo.platinum")
        parsed = Parser(source, module=True).parse()
        self.assertIsNone(parsed.error)
        result = SemanticAnalyzer().analyze(parsed.node)
        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))


if __name__ == "__main__":
    unittest.main()
