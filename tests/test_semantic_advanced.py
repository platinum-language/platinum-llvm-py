import unittest

from platinum.lexer import Source
from platinum.parser import Parser
from platinum.semantic import SemanticAnalyzer


def analyze(source: str):
    parsed = Parser(Source(source_path="<semantic-advanced>", source_code=source), module=True).parse()
    if parsed.error:
        return None, parsed.error
    return SemanticAnalyzer().analyze(parsed.node), None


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


if __name__ == "__main__":
    unittest.main()
