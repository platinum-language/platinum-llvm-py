import unittest

from platinum.lexer import Lexer, Source, TokenKind
from platinum.parser import Parser


def lex(source: str):
    return list(Lexer(Source(source_path="<deep>", source_code=source)))


def parse(source: str):
    return Parser(Source(source_path="<deep>", source_code=source), module=True).parse()


class LongSourceStressTests(unittest.TestCase):
    def test_many_identifiers_in_source(self):
        source = " ".join("identifier" + str(i) for i in range(500))
        results = lex(source)
        identifiers = [r.token.value for r in results if r.token and r.token.kind is TokenKind.IDENTIFIER]
        self.assertEqual(len(identifiers), 500)

    def test_many_comments(self):
        source = "\n".join("# comment " + str(i) for i in range(300))
        results = lex(source)
        comments = [r for r in results if r.token and r.token.kind is TokenKind.COMMENT]
        self.assertEqual(len(comments), 300)

    def test_many_numbers(self):
        source = " ".join(str(i) for i in range(1000))
        results = lex(source)
        integers = [r for r in results if r.token and r.token.kind is TokenKind.INTEGER]
        self.assertEqual(len(integers), 1000)

    def test_many_strings(self):
        source = " ".join('"item{}"'.format(i) for i in range(500))
        results = lex(source)
        strings = [r for r in results if r.token and r.token.kind is TokenKind.STRING]
        self.assertEqual(len(strings), 500)

    def test_many_punctuations(self):
        source = "()" * 1000
        results = lex(source)
        punct = [r for r in results if r.token and r.token.kind is TokenKind.PUNCTUATION]
        self.assertEqual(len(punct), 2000)

    def test_many_imports(self):
        source = " ".join(f"import module{i};" for i in range(300))
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.imports), 300)

    def test_many_from_imports(self):
        source = " ".join(f"from mod{i} import item{i};" for i in range(200))
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.imports), 200)

    def test_many_functions(self):
        source = " ".join(f"func f{i}(x:i32)->i32 {{ return x; }}" for i in range(200))
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements), 200)

    def test_many_variables_in_one_function(self):
        statements = " ".join(f"let x{i}:i32={i};" for i in range(500))
        r = parse(f"func f {{ {statements} }}")
        self.assertIsNone(r.error)
        body = r.node.statements.statements[0].body
        self.assertEqual(len(body.statements), 500)

    def test_many_top_level_types(self):
        source = " ".join(f"struct S{i} {{ x:i32 }}" for i in range(150))
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements), 150)

    def test_many_enum_variants(self):
        variants = ", ".join(f"V{i}" for i in range(300))
        r = parse(f"enum E {{ {variants} }}")
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements[0].variants), 300)

    def test_many_struct_fields(self):
        fields = ", ".join(f"x{i}:i32" for i in range(300))
        r = parse(f"struct S {{ {fields} }}")
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements[0].fields), 300)

    def test_many_assignment_statements(self):
        declarations = "let x:i32=0;"
        assignments = " ".join("x+=1;" for _ in range(300))
        r = parse(f"func f {{ {declarations} {assignments} }}")
        self.assertIsNone(r.error)
        body = r.node.statements.statements[0].body
        self.assertEqual(len(body.statements), 301)

    def test_large_expression(self):
        expression = "+".join(str(i) for i in range(1, 301))
        r = parse(f"func f {{ return {expression}; }}")
        self.assertIsNone(r.error)

    def test_deep_parenthesized_expression(self):
        expression = "(" * 40 + "1" + ")" * 40
        r = parse(f"func f {{ return {expression}; }}")
        self.assertIsNone(r.error)

    def test_deep_binary_expression(self):
        expression = "1" + "||true" * 100
        r = parse(f"func f {{ return {expression}; }}")
        self.assertIsNone(r.error)


class DeepNestingTests(unittest.TestCase):
    def test_deep_if_nesting(self):
        source = "if true {" * 40 + "return 1;" + "}" * 40
        r = parse(f"func f {{ {source} }}")
        self.assertIsNone(r.error)

    def test_deep_while_nesting(self):
        source = "while true {" * 40 + "break;" + "}" * 40
        r = parse(f"func f {{ {source} }}")
        self.assertIsNone(r.error)

    def test_deep_for_nesting(self):
        source = "for (;;) {" * 30 + "break;" + "}" * 30
        r = parse(f"func f {{ {source} }}")
        self.assertIsNone(r.error)

    def test_deep_loop_nesting(self):
        source = "loop {" * 30 + "break;" + "}" * 30
        r = parse(f"func f {{ {source} }}")
        self.assertIsNone(r.error)

    def test_deep_mixed_loop_nesting(self):
        source = "if true {" * 20 + "while true { loop { break; } }" + "}" * 20
        r = parse(f"func f {{ {source} }}")
        self.assertIsNone(r.error)

    def test_deep_nested_calls(self):
        expression = "f(" * 40 + "1" + ")" * 40
        r = parse(f"func f {{ return {expression}; }}")
        self.assertIsNone(r.error)

    def test_deep_nested_lambdas(self):
        expression = " ".join("func() -> i32 {" for _ in range(20))
        expression += "return 1;"
        expression += " }" * 20
        r = parse(f"func f {{ let cb={expression}; }}")
        self.assertIsNone(r.error)

    def test_deep_nested_arrays(self):
        type_name = "[i32]" * 1
        for _ in range(19):
            type_name = "[" + type_name + "]"
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)

    def test_deep_nested_pointers(self):
        type_name = "*" * 30 + "i32"
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)

    def test_deep_nested_tuples(self):
        type_name = "(i32," * 25 + "i32" + ")" * 25
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)

    def test_deep_nested_generics(self):
        type_name = "A" + "<B" * 20 + "<i32" + ">" * 21
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)

    def test_deep_nested_union(self):
        type_name = "|".join(("i32" for _ in range(100)))
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)

    def test_deep_nested_enum_subset_union(self):
        type_name = "|".join(("C::{A}" for _ in range(40)))
        r = parse(f"enum C {{ A, B }} func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)


class ModifierAndAttributeStressTests(unittest.TestCase):
    def test_visibility_variants_matrix(self):
        variants = ("pub", "public", "priv", "private", "prot", "protected")
        for visibility in variants:
            r = parse(f"pub class C {{ {visibility} let x:i32=1; {visibility} func f() {{}} }}")
            self.assertIsNone(r.error)

    def test_attribute_matrix(self):
        for i in range(30):
            source = f"@tag(D{i},C{i}) @inline @std::attr::tag({i}) func f{i}() {{}}"
            r = parse(source)
            self.assertIsNone(r.error)

    def test_many_attributes_on_one_item(self):
        attributes = " ".join(f"@a{i}" for i in range(100))
        r = parse(f"{attributes} func f() {{}}")
        self.assertIsNone(r.error)
        fn = r.node.statements.statements[0]
        self.assertEqual(len(fn.attributes), 100)

    def test_many_attributes_on_class(self):
        attributes = " ".join("@tag" for _ in range(40))
        r = parse(f"{attributes} class C {{}}")
        self.assertIsNone(r.error)
        cls = r.node.statements.statements[0]
        self.assertEqual(len(cls.attributes), 40)

    def test_generic_class_matrix(self):
        for count in range(1, 16):
            params = ",".join(chr(ord("A") + i) for i in range(count))
            r = parse(f"class C<{params}> {{}}")
            self.assertIsNone(r.error)

    def test_generic_function_matrix(self):
        for count in range(1, 16):
            params = ",".join(chr(ord("A") + i) for i in range(count))
            r = parse(f"func f<{params}>() {{}}")
            self.assertIsNone(r.error)

    def test_generic_enum_matrix(self):
        for count in range(1, 16):
            params = ",".join(chr(ord("A") + i) for i in range(count))
            r = parse(f"enum E<{params}> {{ A }}")
            self.assertIsNone(r.error)

    def test_multiple_inheritance_is_rejected(self):
        r = parse("class C : A : B {}")
        self.assertIsNotNone(r.error)


class DeclarationStressTests(unittest.TestCase):
    def test_many_classes(self):
        source = " ".join(f"class C{i} {{}} " for i in range(150))
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements), 150)

    def test_many_enums(self):
        source = " ".join(f"enum E{i} {{ A, B }} " for i in range(150))
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements), 150)

    def test_many_interfaces(self):
        source = " ".join(f"interface I{i} {{ func f(); }} " for i in range(100))
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements), 100)

    def test_many_structs(self):
        source = " ".join(f"struct S{i} {{ x:i32, y:f64 }} " for i in range(150))
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements), 150)

    def test_many_type_aliases(self):
        source = " ".join(f"type T{i}=i32;" for i in range(200))
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements), 200)

    def test_many_mixed_declarations(self):
        source = " ".join(
            f"type T{i}=i32;" +
            f"struct S{i} {{ x:i32 }}" +
            f"enum E{i} {{ A, B }}" +
            f"func f{i}() {{}}"
            for i in range(50)
        )
        r = parse(source)
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements), 200)

    def test_many_interface_methods(self):
        methods = " ".join(f"func f{i}(x:i32)->i32;" for i in range(200))
        r = parse(f"interface I {{ {methods} }}")
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements[0].methods), 200)

    def test_many_enum_payload_variants(self):
        variants = ", ".join(f"V{i}(i32,f64)" for i in range(200))
        r = parse(f"enum E {{ {variants} }}")
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements[0].variants), 200)

    def test_many_discriminants(self):
        variants = ", ".join(f"V{i}={i}" for i in range(200))
        r = parse(f"enum E {{ {variants} }}")
        self.assertIsNone(r.error)
        self.assertEqual(len(r.node.statements.statements[0].variants), 200)


class TypeStressTests(unittest.TestCase):
    def test_many_union_alternatives(self):
        type_name = "|".join(f"T{i}" for i in range(200))
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)

    def test_many_generic_arguments(self):
        args = ",".join(f"T{i}" for i in range(200))
        r = parse(f"func f {{ let x:Map<{args}>=null; }}")
        self.assertIsNone(r.error)

    def test_many_tuple_elements(self):
        elements = ",".join(f"T{i}" for i in range(200))
        r = parse(f"func f {{ let x:({elements})=null; }}")
        self.assertIsNone(r.error)

    def test_many_enum_subset_variants(self):
        variants = ",".join(f"V{i}" for i in range(200))
        r = parse(f"enum E {{ {variants} }} func f {{ let x:E::{{{variants}}}=null; }}")
        self.assertIsNone(r.error)

    def test_many_nested_generics(self):
        type_name = "A" + "<B" * 50 + "<i32" + ">" * 51
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)

    def test_many_array_nesting(self):
        type_name = "[i32]"
        for _ in range(39):
            type_name = "[" + type_name + "]"
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)

    def test_many_pointer_nesting(self):
        type_name = "*" * 100 + "i32"
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)

    def test_many_reference_nesting(self):
        type_name = "&i32"
        r = parse(f"func f {{ let x:{type_name}=null; }}")
        self.assertIsNone(r.error)


class ExpressionStressTests(unittest.TestCase):
    def test_many_call_arguments(self):
        args = ",".join(str(i) for i in range(300))
        r = parse(f"func f {{ g({args}); }}")
        self.assertIsNone(r.error)

    def test_many_binary_terms(self):
        expression = "+".join(str(i) for i in range(500))
        r = parse(f"func f {{ return {expression}; }}")
        self.assertIsNone(r.error)

    def test_many_logical_terms(self):
        expression = "||".join("true" for _ in range(300))
        r = parse(f"func f {{ return {expression}; }}")
        self.assertIsNone(r.error)

    def test_many_ternary_chains(self):
        expression = "?".join("true" for _ in range(30))
        r = parse(f"func f {{ return {expression}:0; }}")
        self.assertIsNotNone(r.error)

    def test_many_assignments_chained(self):
        chain = "=".join(f"x{i}" for i in range(100))
        r = parse(f"func f {{ let x0:i32=0; let x1:i32=0; {chain}=1; }}")
        self.assertIsNone(r.error)

    def test_large_lambda_parameter_list(self):
        params = ",".join(f"x{i}:i32" for i in range(200))
        r = parse(f"func f {{ let cb=func({params}){{}}; }}")
        self.assertIsNone(r.error)

    def test_many_tuple_call_arguments(self):
        args = ",".join(str(i) for i in range(200))
        r = parse(f"func f {{ g({args}); }}")
        self.assertIsNone(r.error)


class ErrorRecoveryStressTests(unittest.TestCase):
    def test_many_unexpected_characters(self):
        source = " ".join("`" for _ in range(500))
        r = parse(source)
        self.assertIsNotNone(r.error)

    def test_many_unterminated_strings(self):
        source = '" ' * 300
        r = parse(source)
        self.assertIsNotNone(r.error)

    def test_many_unclosed_blocks(self):
        r = parse("func f {" * 100)
        self.assertIsNotNone(r.error)

    def test_many_unclosed_parens(self):
        r = parse("func f { g(" + "1," * 20 + "1")
        self.assertIsNotNone(r.error)

    def test_many_unclosed_generics(self):
        r = parse("func f { let x:A" + "<B" * 100)
        self.assertIsNotNone(r.error)

    def test_many_missing_semicolons(self):
        source = " ".join("let x:i32=1" for _ in range(100))
        r = parse(f"func f {{ {source} }}")
        self.assertIsNotNone(r.error)

    def test_many_invalid_union_alternatives(self):
        source = "let x:" + "|".join("" for _ in range(100))
        r = parse(f"func f {{ {source}=null; }}")
        self.assertIsNotNone(r.error)

    def test_many_empty_subsets(self):
        r = parse("enum E { A } " + " ".join("func f{x:E::{}=null;}" for _ in range(100)))
        self.assertIsNotNone(r.error)


class IntegrationStressTests(unittest.TestCase):
    def test_repeat_demo_parse_100_times(self):
        source = Source.new("examples/demo.platinum")
        for _ in range(100):
            r = Parser(source, module=True).parse()
            self.assertIsNone(r.error)

    def test_repeat_lexer_demo_100_times(self):
        source = Source.new("examples/demo.platinum")
        for _ in range(100):
            results = lex(source.source_code)
            self.assertTrue(results)

    def test_large_mixed_module(self):
        source = [
            "import std;",
            "from std::io import print;",
            "type Id=u64;",
            "enum Color { Red, Green, Blue }",
            "struct Point { x:f64, y:f64 }",
            "interface Shape { func area()->f64; }",
            "func f<T>(x:T)->T { let y:T=x; return y; }",
            "func main()->i32 { 'outer loop { break 'outer; } return 0; }",
        ]
        r = parse(" ".join(source))
        self.assertIsNone(r.error)

    def test_large_realistic_module(self):
        declarations = []
        for i in range(100):
            declarations.append(f"struct Point{i} {{ x:f64, y:f64 }}")
            declarations.append(f"enum State{i} {{ Idle, Running, Done }}")
            declarations.append(f"func work{i}(p:Point{i}, s:State{i})->i32 {{ return {i}; }}")
        r = parse(" ".join(declarations))
        self.assertIsNone(r.error)


if __name__ == "__main__":
    unittest.main()
