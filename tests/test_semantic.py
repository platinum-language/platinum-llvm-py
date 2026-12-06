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

    def test_class_methods_have_implicit_self_with_generic_type(self):
        result, parser_error = analyze(
            "class Box<T> { priv let value: T; "
            "pub func get() -> T { return self.value; } "
            "pub func keep() -> Box<T> { return self; } } "
            "func f -> i32 { "
            "let box: Box<i32> = null; return box.keep().get(); }"
        )

        self.assertIsNone(parser_error)
        self.assertTrue(result.ok, "\n".join(str(error) for error in result.errors))

    def test_implicit_self_cannot_be_redeclared_as_a_method_parameter(self):
        for parameters in ("value: i32, self: i32", "self: i32 = 1"):
            with self.subTest(parameters=parameters):
                result, parser_error = analyze(
                    f"class C {{ func f({parameters}) -> i32 {{ return 1; }} }}"
                )

                self.assertIsNone(parser_error)
                self.assertFalse(result.ok)
                self.assertTrue(
                    any("duplicate parameter 'self'" in error.message for error in result.errors)
                )

    def test_self_cannot_be_a_class_or_method_type_parameter(self):
        for source in (
            "class C<self> { func f() {} }",
            "class C { func f<self>(value: self) {} }",
        ):
            with self.subTest(source=source):
                result, parser_error = analyze(source)

                self.assertIsNone(parser_error)
                self.assertFalse(result.ok)
                self.assertTrue(
                    any(
                        "type parameter 'self' conflicts with method receiver" in error.message
                        for error in result.errors
                    )
                )

    def test_self_is_not_available_outside_class_methods(self):
        result, parser_error = analyze(
            "class C { func identity() -> C { return self; } } "
            "func f() -> C { return self; }"
        )

        self.assertIsNone(parser_error)
        self.assertFalse(result.ok)
        self.assertTrue(
            any("unknown name 'self'" in error.message for error in result.errors)
        )

    def test_generic_class_method_uses_implicit_receiver(self):
        result, _ = analyze(
            "class Box<T> { "
            "pub func echo(self: Box<T>, value: T) -> T { return value; } } "
            "func f -> i32 { "
            "let box: Box<i32> = null; return box.echo(42); }"
        )

        self.assertTrue(result.ok, "\n".join(str(error) for error in result.errors))

    def test_method_argument_count_excludes_implicit_receiver(self):
        for parameters in ("self: Box, value: i32", "value: i32"):
            with self.subTest(parameters=parameters):
                result, _ = analyze(
                    f"class Box {{ pub func echo({parameters}) -> i32 {{ "
                    "return value; } } "
                    "func f -> i32 { let box: Box = null; return box.echo(); }"
                )

                self.assertFalse(result.ok)
                self.assertTrue(
                    any("expected 1 to 1" in error.message for error in result.errors)
                )

    def test_generic_method_rejects_an_invalid_argument_type(self):
        for parameters in ("self: Box<T>, value: T", "value: T"):
            with self.subTest(parameters=parameters):
                result, _ = analyze(
                    "class Box<T> { "
                    f"pub func echo({parameters}) -> T {{ return value; }} }} "
                    "func f -> i32 { "
                    "let box: Box<i32> = null; return box.echo(true); }"
                )

                self.assertFalse(result.ok)
                self.assertTrue(
                    any("argument 1: expected 'i32', got 'bool'" in error.message
                        for error in result.errors)
                )

    def test_private_method_is_not_callable_from_outside_class(self):
        result, _ = analyze(
            "class Box { priv func secret(self: Box) -> i32 { return 1; } } "
            "func f -> i32 { let box: Box = null; return box.secret(); }"
        )

        self.assertFalse(result.ok)
        self.assertTrue(any("is priv" in error.message for error in result.errors))

    def test_duplicate_class_methods_are_rejected(self):
        result, _ = analyze(
            "class Box { "
            "pub func get(self: Box) -> i32 { return 1; } "
            "pub func get(self: Box) -> i32 { return 2; } }"
        )

        self.assertFalse(result.ok)
        self.assertTrue(
            any("duplicate method 'get'" in error.message for error in result.errors)
        )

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
        source = Source.new("examples/demo.pl")
        parser_result = Parser(source, module=True).parse()
        self.assertIsNone(parser_result.error)
        result = SemanticAnalyzer().analyze(parser_result.node)
        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))

class MutabilityTests(unittest.TestCase):
    def test_mut_variable_can_assign(self):
        result, _ = analyze("func f { mut x:i32=1; x=2; }")
        self.assertTrue(result.ok)

    def test_let_variable_cannot_assign(self):
        result, _ = analyze("func f { let x:i32=1; x=2; }")
        self.assertFalse(result.ok)

    def test_const_variable_cannot_assign(self):
        result, _ = analyze("func f { const x:i32=1; x=2; }")
        self.assertFalse(result.ok)

    def test_mut_member_assignment(self):
        result, _ = analyze("struct S { mut x:i32 } func f { let s:S=null; s.x=2; }")
        self.assertTrue(result.ok)

    def test_const_member_assignment_rejected(self):
        result, _ = analyze("struct S { let x:i32 } func f { let s:S=null; s.x=2; }")
        self.assertFalse(result.ok)


class ImportResolutionTests(unittest.TestCase):
    def test_plain_import_binding(self):
        result, _ = analyze("import lib;")
        self.assertTrue(result.ok)

    def test_from_import_alias_bindings(self):
        result, _ = analyze("from lib import a as A,b as B;")
        self.assertTrue(result.ok)

    def test_duplicate_alias_binding(self):
        result, _ = analyze("from lib1 import a as X; from lib2 import b as X;")
        self.assertFalse(result.ok)

    def test_empty_import_rejected(self):
        result, parser_error = analyze("import ;")
        self.assertIsNone(result)
        self.assertIsNotNone(parser_error)

    def test_unknown_import_name_current_stub(self):
        result, _ = analyze("from lib import missing;")
        self.assertTrue(result.ok)


class InheritanceAndInterfaceTests(unittest.TestCase):
    def test_known_single_base(self):
        result, _ = analyze("class A {} class B:A {}")
        self.assertTrue(result.ok)

    def test_known_multiple_bases(self):
        result, _ = analyze("class A {} class B {} class C:A,B {}")
        self.assertTrue(result.ok)

    def test_unknown_base(self):
        result, _ = analyze("class C:Missing {}")
        self.assertFalse(result.ok)

    def test_duplicate_interface_method(self):
        result, _ = analyze("interface I { func f(); func f(); }")
        self.assertFalse(result.ok)

    def test_interface_is_resolved_as_type(self):
        result, _ = analyze("interface I { func f(); } func g(x:I) {}")
        self.assertTrue(result.ok)

    def test_class_implements_interface_stub(self):
        result, _ = analyze("interface I { func f(); } class C:I { func f() {} }")
        self.assertTrue(result.ok)

    def test_interface_method_has_implicit_self(self):
        result, _ = analyze(
            "interface I { func get() -> i32; } "
            "class C:I { priv let value: i32; "
            "pub func get() -> i32 { return self.value; } }"
        )
        self.assertTrue(result.ok, "\n".join(str(error) for error in result.errors))

    def test_missing_interface_method(self):
        result, _ = analyze("interface I { func f(); } class C:I {}")
        self.assertFalse(result.ok)
        self.assertTrue(any("does not implement interface method 'f'" in d.message for d in result.errors))

    def test_interface_method_signature_mismatch(self):
        result, _ = analyze("interface I { func f(x:i32)->i32; } class C:I { func f(x:i32)->bool { return true; } }")
        self.assertFalse(result.ok)

    def test_inherited_interface_method_satisfies_contract(self):
        result, _ = analyze(
            "interface I { func f()->i32; } class A { func f()->i32 { return 1; } } class C:A,I {}"
        )
        self.assertTrue(result.ok)

    def test_cyclic_inheritance(self):
        result, _ = analyze("class A:B {} class B:A {}")
        self.assertFalse(result.ok)
        self.assertTrue(any("cyclic inheritance" in d.message for d in result.errors))

    def test_duplicate_base(self):
        result, _ = analyze("class A {} class C:A,A {}")
        self.assertFalse(result.ok)

    def test_generic_arity_mismatch(self):
        result, _ = analyze("class Box<T> {} func f { let x:Box<i32,f64>=null; }")
        self.assertFalse(result.ok)

    def test_enum_duplicate_discriminant(self):
        result, _ = analyze("enum E { A=1, B=1 }")
        self.assertFalse(result.ok)

    def test_enum_non_integer_discriminant(self):
        result, _ = analyze("enum E { A=true }")
        self.assertFalse(result.ok)

    def test_private_member_outside_class(self):
        result, _ = analyze("class C { priv let x:i32=1; } func f { let c:C=null; let y:i32=c.x; }")
        self.assertFalse(result.ok)

    def test_private_member_inside_class(self):
        result, _ = analyze("class C { priv let x:i32=1; func get()->i32 { return x; } }")
        self.assertTrue(result.ok)

    def test_non_void_function_without_return(self):
        result, _ = analyze("func f()->i32 { let x:i32=1; }")
        self.assertFalse(result.ok)


class VisibilityTests(unittest.TestCase):
    def test_public_alias_bindings(self):
        for value in ("pub", "public"):
            with self.subTest(value=value):
                result, _ = analyze(f"class C {{ {value} let x:i32=1; }}")
                self.assertTrue(result.ok)

    def test_private_alias_bindings(self):
        for value in ("priv", "private"):
            with self.subTest(value=value):
                result, _ = analyze(f"class C {{ {value} let x:i32=1; }}")
                self.assertTrue(result.ok)

    def test_protected_alias_bindings(self):
        for value in ("prot", "protected"):
            with self.subTest(value=value):
                result, _ = analyze(f"class C {{ {value} let x:i32=1; }}")
                self.assertTrue(result.ok)


class DefiniteAssignmentTests(unittest.TestCase):
    def test_explicit_type_no_initializer_is_declared(self):
        result, _ = analyze("func f { mut x:i32; x=1; }")
        self.assertTrue(result.ok)

    def test_explicit_type_read_before_assignment_is_error(self):
        result, _ = analyze("func f { mut x:i32; let y:i32=x; }")
        self.assertFalse(result.ok)

    def test_initializer_makes_value_defined(self):
        result, _ = analyze("func f { let x:i32=1; let y:i32=x; }")
        self.assertTrue(result.ok)

    def test_mut_uninitialized_reads_error(self):
        result, _ = analyze("func f { mut x:i32; let y:i32=x; }")
        self.assertFalse(result.ok)


class ReachabilityTests(unittest.TestCase):
    def test_code_after_unconditional_return_is_unreachable(self):
        result, _ = analyze("func f()->i32 { return 1; let x:i32=2; }")
        self.assertFalse(result.ok)

    def test_code_after_loop_is_reachable(self):
        result, _ = analyze("func f()->i32 { loop { break; } return 1; }")
        self.assertTrue(result.ok)

    def test_code_after_break_is_unreachable(self):
        result, _ = analyze("func f { loop { break; let x:i32=1; } }")
        self.assertFalse(result.ok)

    def test_code_after_continue_is_unreachable(self):
        result, _ = analyze("func f { loop { continue; let x:i32=1; } }")
        self.assertFalse(result.ok)


class GenericSubstitutionTests(unittest.TestCase):
    def test_generic_type_argument_preserved(self):
        result, _ = analyze("func f { let x:Vec<i32>=null; }")
        self.assertTrue(result.ok)

    def test_nested_generic_type(self):
        result, _ = analyze("func f { let x:Vec<Vec<Vec<i32>>>=null; }")
        self.assertTrue(result.ok)

    def test_generic_function_substitution_stub(self):
        result, _ = analyze("func id<T>(x:T)->T { return x; } func f { let y:i32=id(1); }")
        self.assertTrue(result.ok)


class ArrayBoundCoverageTests(unittest.TestCase):
    def test_fixed_array_valid_literal_index(self):
        result, _ = analyze("func f { let a:[i32;16]=null; let x:i32=a[15]; }")
        self.assertTrue(result.ok)

    def test_fixed_array_out_of_bounds_literal(self):
        result, _ = analyze("func f { let a:[i32;16]=null; let x:i32=a[16]; }")
        self.assertFalse(result.ok)

    def test_fixed_array_negative_index_literal(self):
        result, _ = analyze("func f { let a:[i32;16]=null; let x:i32=a[-1]; }")
        self.assertFalse(result.ok)

    def test_dynamic_array_unknown_index(self):
        result, _ = analyze("func f { let a:[i32]=null; let i:i32=5; let x:i32=a[i]; }")
        self.assertTrue(result.ok)


class NumericCompatibilityCoverageTests(unittest.TestCase):
    def test_same_integer_types(self):
        result, _ = analyze("func f { let x:i32=1; let y:i32=x; }")
        self.assertTrue(result.ok)

    def test_numeric_integer_widening_stub(self):
        result, _ = analyze("func f { let x:i64=1; }")
        self.assertTrue(result.ok)

    def test_integer_float_mismatch(self):
        result, _ = analyze("func f { let x:i32=1.25; }")
        self.assertFalse(result.ok)

    def test_float_types_mismatch_stub(self):
        result, _ = analyze("func f { let x:f32=1.25f64; }")
        self.assertFalse(result.ok)


class DiagnosticCoverageTests(unittest.TestCase):
    def test_unknown_type_diagnostic(self):
        result, _ = analyze("func f { let x:Missing=null; }")
        self.assertFalse(result.ok)
        self.assertTrue(any("unknown type" in d.message for d in result.errors))

    def test_unknown_name_diagnostic(self):
        result, _ = analyze("func f { let x:i32=missing; }")
        self.assertFalse(result.ok)
        self.assertTrue(any("unknown name" in d.message for d in result.errors))

    def test_call_diagnostic(self):
        result, _ = analyze("func f(a:i32){} func g { f(true); }")
        self.assertFalse(result.ok)

    def test_return_diagnostic(self):
        result, _ = analyze("func f()->i32 { return true; }")
        self.assertFalse(result.ok)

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
        source = Source.new("examples/demo.pl")
        parsed = Parser(source, module=True).parse()
        self.assertIsNone(parsed.error)
        result = SemanticAnalyzer().analyze(parsed.node)
        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))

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
        source = Source.new(str(Path("examples") / "demo.pl"))
        parsed = Parser(source, module=True).parse()
        self.assertIsNone(parsed.error)
        result = SemanticAnalyzer().analyze(parsed.node)
        self.assertTrue(result.ok, "\n".join(str(d) for d in result.errors))

if __name__ == "__main__":
    unittest.main()
