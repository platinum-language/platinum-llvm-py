from dataclasses import dataclass, field


@dataclass(frozen=True)
class SemanticType:
    """Normalized semantic type."""

    kind: str
    name: str = ""
    arguments: tuple["SemanticType", ...] = ()
    declaration: object | None = field(default=None, compare=False, repr=False)

    def __str__(self) -> str:
        if self.kind == "named":
            text = self.name
            if self.arguments:
                text += "<" + ", ".join(str(arg) for arg in self.arguments) + ">"
            return text
        if self.kind == "tuple":
            return "(" + ", ".join(str(arg) for arg in self.arguments) + ")"
        if self.kind == "pointer":
            return "*" + str(self.arguments[0])
        if self.kind == "reference":
            return "&" + str(self.arguments[0])
        if self.kind == "array":
            return "[" + str(self.arguments[0]) + "]"
        if self.kind == "union":
            return " | ".join(str(arg) for arg in self.arguments)
        if self.kind == "function":
            params = ", ".join(str(arg) for arg in self.arguments[:-1])
            return f"func({params}) -> {self.arguments[-1]}"
        if self.kind == "enum-subset":
            return self.name
        if self.kind == "unknown":
            return "unknown"
        if self.kind == "error":
            return "error"
        return self.name or self.kind


UNKNOWN = SemanticType("unknown", "unknown")
ERROR = SemanticType("error", "error")


def named(
    name: str,
    arguments: tuple[SemanticType, ...] = (),
    *,
    declaration: object | None = None,
) -> SemanticType:
    return SemanticType("named", name, arguments, declaration)


def _is_map_type_alias_pair(left: str, right: str) -> bool:
    return {left, right} == {
        "Map",
        "std::collections::Map",
    }


def _same_semantic_type(left: SemanticType, right: SemanticType) -> bool:
    if left.kind != right.kind or len(left.arguments) != len(right.arguments):
        return False
    if (
        left.declaration is not None
        and right.declaration is not None
        and left.declaration is not right.declaration
    ):
        return False
    if left.kind == "named":
        if left.name != right.name and not _is_map_type_alias_pair(
            left.name,
            right.name,
        ):
            return False
    elif left.name != right.name:
        return False
    return all(
        _same_semantic_type(left_argument, right_argument)
        for left_argument, right_argument in zip(
            left.arguments,
            right.arguments,
        )
    )


def are_compatible(left: SemanticType, right: SemanticType) -> bool:
    """Check simple assignability."""
    if left.kind == "error" or right.kind == "error":
        return True
    if left == right:
        return _same_semantic_type(left, right)
    if left.kind == "unknown" or right.kind == "unknown":
        return True
    if left.kind == "enum-subset" and right.kind == "named" and right.name == "null":
        return True
    if right.kind == "enum-subset" and left.kind == "named" and left.name == "null":
        return True
    if left.kind == "enum-subset" and right.kind == "named":
        return left.name == right.name
    if right.kind == "enum-subset" and left.kind == "named":
        return right.name == left.name
    if left.kind == "union":
        return any(are_compatible(item, right) for item in left.arguments)
    if right.kind == "union":
        return are_compatible(left, right.arguments[0]) or any(
            are_compatible(left, item) for item in right.arguments
        )
    if left.kind == "named" and right.kind == "named":
        if _is_map_type_alias_pair(left.name, right.name):
            return _same_semantic_type(left, right)
        if left.name in ("i32", "i64", "u32", "u64", "usize", "isize") and right.name in (
            "i32", "i64", "u32", "u64", "usize", "isize"
        ):
            return True
        if left.name in ("f8", "f16", "f32", "f64") and right.name in ("f8", "f16", "f32", "f64"):
            if left.name != right.name:
                return False
            return True
    if left.kind == "pointer" and right.kind == "named" and right.name == "null":
        return True
    if left.kind == "reference" and right.kind == "named" and right.name == "null":
        return True
    if left.kind == "array" and right.kind == "named" and right.name == "null":
        return True
    if left.kind == "named" and left.name == "null":
        return True
    if right.kind == "named" and right.name == "null":
        return True
    if left.kind == "function" and right.kind == "function":
        if len(left.arguments) != len(right.arguments):
            return False
        return all(are_compatible(a, b) for a, b in zip(left.arguments, right.arguments))
    if left.kind == "tuple" and right.kind == "tuple":
        if len(left.arguments) != len(right.arguments):
            return False
        return all(are_compatible(a, b) for a, b in zip(left.arguments, right.arguments))
    if left.kind == "pointer" and right.kind == "pointer":
        return are_compatible(left.arguments[0], right.arguments[0])
    if left.kind == "reference" and right.kind == "reference":
        return are_compatible(left.arguments[0], right.arguments[0])
    return False


BUILTIN_TYPES = {
    "i8": named("i8"),
    "i16": named("i16"),
    "i32": named("i32"),
    "i64": named("i64"),
    "u8": named("u8"),
    "u16": named("u16"),
    "u32": named("u32"),
    "u64": named("u64"),
    "usize": named("usize"),
    "isize": named("isize"),
    "f8": named("f8"),
    "f16": named("f16"),
    "f32": named("f32"),
    "f64": named("f64"),
    "bool": named("bool"),
    "char": named("char"),
    "void": named("void"),
    "null": named("null"),
    "std::string": named("std::string"),
    "Vec": named("Vec"),
    "std::collections::Map": named("std::collections::Map"),
    "std::option::Option": named("std::option::Option"),
}
