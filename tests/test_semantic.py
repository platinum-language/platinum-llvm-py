import unittest

from platinum.lexer import Source
from platinum.parser import Parser
from platinum.semantic import SemanticAnalyzer


def analyze(source: str):
    parser_result = Parser(Source(source_path="<semantic>", source_code=source), module=True).parse()
    if parser_result.error:
        return None, parser_result.error
    return SemanticAnalyzer().analyze(parser_result.node), None


class SemanticScopeTests(unittest.TestCase):
    def test_alias_import_is_visible_by_alias(self):
        result, _ = analyze("from lib import a as A, b as B;")
        self.assertTrue(result.ok)

    def test_duplicate_alias_import_binding(self):
        result, _ = analyze("from lib1 import a as X; from lib2 import b as X;")
        self.assertFalse(result.ok)
    def test_valid_empty_module(self):
        result, parser_error = analyze("")
        self.assertIsNone(parser_error)
        self.assertTrue(result.ok)

    def test_duplicate_functions(self):
        result, _ = analyze("func f() {} func f() {}")
        self.assertFalse(result.ok)
        self.assertTrue(any("duplicate declaration 'f'" in d.message for d in result.errors))

    def test_duplicate_classes(self):
        result, _ = analyze("class C {} class C {}")
        self.assertFalse(result.ok)

    def test_duplicate_enum_variant(self):
        result, _ = analyze("enum E { A, A }")
        self.assertFalse(result.ok)
        self.assertTrue(any("duplicate enum variant 'A'" in d.message for d in result.errors))

    def test_duplicate_interface_method(self):
        result, _ = analyze("interface I { func f(); func f(); }")
        self.assertFalse(result.ok)

    def test_duplicate_variable_in_same_function(self):
        result, _ = analyze("func f { let x:i32=1; let x:i32=2; }")
        self.assertFalse(result.ok)

    def test_variable_visible_in_function_scope(self):
        result, _ = analyze("func f { let x:i32=1; let y:i32=x; }")
        self.assertTrue(result.ok)

    def test_variable_in_other_scope_does_not_leak(self):
        result, _ = analyze("func f { if true { let x:i32=1; } let y:i32=x; }")
        self.assertFalse(result.ok)


class SemanticLabelTests(unittest.TestCase):
    def test_break_without_loop(self):
        result, _ = analyze("func f { break; }")
        self.assertFalse(result.ok)
        self.assertTrue(any("break outside loop" in d.message for d in result.errors))

    def test_continue_without_loop(self):
        result, _ = analyze("func f { continue; }")
        self.assertFalse(result.ok)
        self.assertTrue(any("continue outside loop" in d.message for d in result.errors))

    def test_break_nearest_loop(self):
        result, _ = analyze("func f { loop { break; } }")
        self.assertTrue(result.ok)

    def test_continue_nearest_loop(self):
        result, _ = analyze("func f { loop { continue; } }")
        self.assertTrue(result.ok)

    def test_labeled_break_valid(self):
        result, _ = analyze("func f { 'outer loop { break 'outer; } }")
        self.assertTrue(result.ok)

    def test_labeled_continue_valid(self):
        result, _ = analyze("func f { 'outer loop { continue 'outer; } }")
        self.assertTrue(result.ok)

    def test_labeled_break_unknown(self):
        result, _ = analyze("func f { loop { break 'missing; } }")
        self.assertFalse(result.ok)
        self.assertTrue(any("unknown loop label 'missing'" in d.message for d in result.errors))

    def test_labeled_continue_unknown(self):
        result, _ = analyze("func f { loop { continue 'missing; } }")
        self.assertFalse(result.ok)

    def test_nested_shadowed_label_valid(self):
        result, _ = analyze("func f { 'outer loop { 'outer loop { break 'outer; } } }")
        self.assertTrue(result.ok)

    def test_outer_label_visible_after_nested_loop(self):
        result, _ = analyze("func f { 'outer loop { loop { break 'outer; } } }")
        self.assertTrue(result.ok)


class SemanticExpressionTests(unittest.TestCase):
    def test_unknown_name_is_error(self):
        result, _ = analyze("func f { let x:i32 = missing; }")
        self.assertFalse(result.ok)
        self.assertTrue(any("unknown name 'missing'" in d.message for d in result.errors))

    def test_variable_initializer_type_mismatch(self):
        result, _ = analyze("func f { let x:i32 = true; }")
        self.assertFalse(result.ok)
        self.assertTrue(any("initializer has type" in d.message for d in result.errors))

    def test_variable_initializer_matches(self):
        result, _ = analyze("func f { let x:i32 = 42; }")
        self.assertTrue(result.ok)

    def test_assignment_name_mismatch(self):
        result, _ = analyze("func f { mut x:i32 = 1; x = true; }")
        self.assertFalse(result.ok)

    def test_assignment_name_matches(self):
        result, _ = analyze("func f { mut x:i32 = 1; x = 2; }")
        self.assertTrue(result.ok)

    def test_binary_type_mismatch(self):
        result, _ = analyze("func f { let x:i32 = 1 + true; }")
        self.assertFalse(result.ok)

    def test_logical_requires_bool(self):
        result, _ = analyze("func f { let x:bool = 1 && true; }")
        self.assertFalse(result.ok)

    def test_ternary_mismatch(self):
        result, _ = analyze("func f { let x:i32 = true ? 1 : true; }")
        self.assertFalse(result.ok)

    def test_if_condition_requires_bool(self):
        result, _ = analyze("func f { if 1 return 1; }")
        self.assertFalse(result.ok)

    def test_while_condition_requires_bool(self):
        result, _ = analyze("func f { while 1 break; }")
        self.assertFalse(result.ok)

    def test_call_argument_count(self):
        result, _ = analyze("func f(a:i32,b:i32) { } func g { f(1); }")
        self.assertFalse(result.ok)
        self.assertTrue(any("arguments" in d.message for d in result.errors))

    def test_call_argument_type_mismatch(self):
        result, _ = analyze("func f(a:i32) { } func g { f(true); }")
        self.assertFalse(result.ok)

    def test_call_matching_arguments(self):
        result, _ = analyze("func f(a:i32,b:i32) { } func g { f(1,2); }")
        self.assertTrue(result.ok)

    def test_unknown_call_is_error(self):
        result, _ = analyze("func f { missing(1); }")
        self.assertFalse(result.ok)

    def test_lambda_type_assignment(self):
        result, _ = analyze("func f { let cb:func(i32)->i32 = func(x:i32)->i32 { return x; }; }")
        self.assertTrue(result.ok)

    def test_member_struct_field(self):
        result, _ = analyze("struct S { x:i32 } func f { let s:S = null; let y:i32=s.x; }")
        self.assertTrue(result.ok)

    def test_array_index_type(self):
        result, _ = analyze("func f { let a:[i32]=null; let x:i32=a[0]; }")
        self.assertTrue(result.ok)

    def test_array_index_must_be_integer(self):
        result, _ = analyze("func f { let a:[i32]=null; let x:i32=a[true]; }")
        self.assertFalse(result.ok)

    def test_function_return_type_match(self):
        result, _ = analyze("func f()->i32 { return 1; }")
        self.assertTrue(result.ok)

    def test_function_return_type_mismatch(self):
        result, _ = analyze("func f()->i32 { return true; }")
        self.assertFalse(result.ok)

    def test_void_function_cannot_return_value(self):
        result, _ = analyze("func f() { return 1; }")
        self.assertFalse(result.ok)

    def test_non_void_function_missing_value(self):
        result, _ = analyze("func f()->i32 { return; }")
        self.assertFalse(result.ok)

    def test_unknown_type(self):
        result, _ = analyze("func f { let x:Missing = null; }")
        self.assertFalse(result.ok)

    def test_generic_function_type_parameter(self):
        result, _ = analyze("func id<T>(x:T)->T { return x; }")
        self.assertTrue(result.ok)

    def test_pointer_dereference_valid(self):
        result, _ = analyze("func f { let p:*i32=null; let x:i32=*p; }")
        self.assertTrue(result.ok)

    def test_pointer_dereference_invalid(self):
        result, _ = analyze("func f { let x:i32=1; let y:i32=*x; }")
        self.assertFalse(result.ok)


class SemanticControlFlowTests(unittest.TestCase):
    def test_return_outside_function(self):
        result, _ = analyze("return 1;")
        self.assertFalse(result.ok)
        self.assertTrue(any("return outside function" in d.message for d in result.errors))

    def test_return_inside_function(self):
        result, _ = analyze("func f() -> i32 { return 1; }")
        self.assertTrue(result.ok)

    def test_return_in_if_inside_function(self):
        result, _ = analyze("func f() -> i32 { if true return 1; return 0; }")
        self.assertTrue(result.ok)

    def test_return_in_lambda_body_outside_named_function(self):
        result, _ = analyze("func f { let cb=func() -> i32 { return 1; }; }")
        self.assertTrue(result.ok)


class SemanticDemoTests(unittest.TestCase):
    def test_demo_module(self):
        source = Source.new("examples/demo.platinum")
        parser_result = Parser(source, module=True).parse()
        self.assertIsNone(parser_result.error)
        result = SemanticAnalyzer().analyze(parser_result.node)
        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))


if __name__ == "__main__":
    unittest.main()
