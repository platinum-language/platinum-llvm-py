import std::io as io;
from std::collections import List;
from std::path import join, exists, module_file, parent, parent_cstr;
from stage1::lexer import tokenize;
from stage1::parser import parse;
from stage1::llvm_parser import llvm_parse_ast;
from stage1::semantic import semantic_analyze, semantic_error_message;
from stage1::semantic import SemanticModel, semantic_has_error;
from stage1::emitter import emitter_emit_program;
from stage1::ast import Ast, ast_parse_valid, ast_parse_error_token;

struct ModuleTokenState {
    tokens: List<std::string>,
    paths: List<std::string>,
    errors: List<std::string>,
}

priv func module_token_is(
    value: std::string,
    expected: std::string,
) -> bool {
    let length: usize = io::byte_length(value);
    if length != io::byte_length(expected) {
        return false;
    }
    mut index: usize = 0;
    while index < length {
        if value[index] != expected[index] {
            return false;
        }
        index += 1;
    }
    return true;
}

priv func module_is_identifier(value: std::string) -> bool {
    let length: usize = io::byte_length(value);
    if length == 0 {
        return false;
    }
    let first: u8 = value[0];
    if !(
        (first >= b'A' && first <= b'Z')
        || (first >= b'a' && first <= b'z')
        || first == b'_'
    ) {
        return false;
    }
    mut index: usize = 1;
    while index < length {
        let byte: u8 = value[index];
        if !(
            (byte >= b'A' && byte <= b'Z')
            || (byte >= b'a' && byte <= b'z')
            || (byte >= b'0' && byte <= b'9')
            || byte == b'_'
        ) {
            return false;
        }
        index += 1;
    }
    return true;
}

priv func module_token_state_new() -> ModuleTokenState {
    mut tokens: List<std::string> = null;
    mut paths: List<std::string> = null;
    mut errors: List<std::string> = null;
    tokens = tokens.push("");
    paths = paths.push("");
    errors = errors.push("");
    return ModuleTokenState(tokens, paths, errors);
}

priv func module_names_new() -> List<std::string> {
    mut names: List<std::string> = null;
    return names.push("");
}

priv func module_names_add(
    names: List<std::string>,
    name: std::string,
) {
    if names.len() == 1 && module_token_is(names.get(0), "") {
        names.set(0, name);
    } else {
        names.push(name);
    }
}

priv func module_names_contains(
    names: List<std::string>,
    name: std::string,
) -> bool {
    mut index: usize = 0;
    while index < names.len() {
        if module_token_is(names.get(index), name) {
            return true;
        }
        index += 1;
    }
    return false;
}

priv func module_mapped_name(
    source_names: List<std::string>,
    target_names: List<std::string>,
    source_name: std::string,
) -> std::string {
    mut index: usize = 0;
    while index < source_names.len() && index < target_names.len() {
        if module_token_is(source_names.get(index), source_name) {
            return target_names.get(index);
        }
        index += 1;
    }
    return "";
}

priv func module_mangle_function(
    module_id: usize,
    function_name: std::string,
) -> std::string {
    return io::concat(
        io::concat(
            io::concat("__platinum_module_", io::format("{}", module_id)),
            "__"
        ),
        function_name
    );
}

priv func module_rewrite_function_names(
    tokens: List<std::string>,
    source_names: List<std::string>,
    target_names: List<std::string>,
) {
    mut index: usize = 0;
    while index + 1 < tokens.len() {
        let name: std::string = tokens.get(index);
        if module_is_identifier(name)
            && module_token_is(tokens.get(index + 1), "(")
        {
            let mapped: std::string = module_mapped_name(
                source_names,
                target_names,
                name
            );
            if !module_token_is(mapped, "") {
                tokens.set(index, mapped);
            }
        }
        index += 1;
    }
}

priv func module_rewrite_qualified_calls(
    state: ModuleTokenState,
    tokens: List<std::string>,
    qualified_names: List<std::string>,
    target_names: List<std::string>,
) -> List<std::string> {
    mut rewritten: List<std::string> = module_names_new();
    mut index: usize = 0;
    while index < tokens.len()
        && module_token_is(state.errors.get(0), "")
    {
        if index + 3 < tokens.len()
            && module_token_is(tokens.get(index + 1), "::")
            && module_token_is(tokens.get(index + 3), "(")
        {
            let qualified_name: std::string = io::concat(
                io::concat(tokens.get(index), "::"),
                tokens.get(index + 2)
            );
            let target_name: std::string = module_mapped_name(
                qualified_names,
                target_names,
                qualified_name
            );
            if module_token_is(target_name, "") {
                module_set_error(
                    state,
                    io::format(
                        "unresolved module-qualified function '{}'",
                        qualified_name
                    )
                );
                return rewritten;
            }
            module_names_add(rewritten, target_name);
            index += 3;
        } else {
            module_names_add(rewritten, tokens.get(index));
            index += 1;
        }
    }
    return rewritten;
}

priv func module_append_tokens(
    destination: List<std::string>,
    source: List<std::string>,
) {
    if source.len() == 1 && module_token_is(source.get(0), "") {
        return;
    }
    mut index: usize = 0;
    while index < source.len() {
        let token: std::string = source.get(index);
        if destination.len() == 1
            && module_token_is(destination.get(0), "")
        {
            destination.set(0, token);
        } else {
            destination.push(token);
        }
        index += 1;
    }
}

priv func module_id_for_path(
    state: ModuleTokenState,
    source_path: std::string,
) -> usize {
    mut index: usize = 0;
    while index < state.paths.len() {
        if module_token_is(state.paths.get(index), source_path) {
            return index;
        }
        index += 1;
    }
    return 0;
}

priv func module_collect_function_names(
    tokens: List<std::string>,
    names: List<std::string>,
) {
    mut index: usize = 0;
    mut brace_depth: usize = 0;
    while index < tokens.len() {
        let token: std::string = tokens.get(index);
        if brace_depth == 0
            && (
                module_token_is(token, "func")
                || (
                    (
                        module_token_is(token, "pub")
                        || module_token_is(token, "priv")
                        || module_token_is(token, "prot")
                    )
                    && index + 1 < tokens.len()
                    && module_token_is(tokens.get(index + 1), "func")
                )
            )
        {
            mut name_index: usize = index + 2;
            if module_token_is(token, "func") {
                name_index = index + 1;
            }
            if name_index < tokens.len() {
                module_names_add(names, tokens.get(name_index));
            }
        }
        if module_token_is(token, "{") {
            brace_depth += 1;
        } else if module_token_is(token, "}") && brace_depth > 0 {
            brace_depth -= 1;
        }
        index += 1;
    }
}

priv func module_collect_public_functions(
    tokens: List<std::string>,
    names: List<std::string>,
) {
    mut index: usize = 0;
    mut brace_depth: usize = 0;
    while index < tokens.len() {
        if brace_depth == 0
            && module_token_is(tokens.get(index), "pub")
            && index + 2 < tokens.len()
            && module_token_is(tokens.get(index + 1), "func")
        {
            module_names_add(names, tokens.get(index + 2));
        }
        let token: std::string = tokens.get(index);
        if module_token_is(token, "{") {
            brace_depth += 1;
        } else if module_token_is(token, "}") && brace_depth > 0 {
            brace_depth -= 1;
        }
        index += 1;
    }
}

priv func module_validate_function_calls(
    state: ModuleTokenState,
    tokens: List<std::string>,
    available_names: List<std::string>,
) {
    mut index: usize = 0;
    while index + 1 < tokens.len()
        && module_token_is(state.errors.get(0), "")
    {
        let name: std::string = tokens.get(index);
        if module_is_identifier(name)
            && module_token_is(tokens.get(index + 1), "(")
            && !module_token_is(name, "if")
            && !module_token_is(name, "while")
            && !module_token_is(name, "for")
            && !module_token_is(name, "return")
            && !module_token_is(name, "break")
            && !module_token_is(name, "continue")
            && !module_token_is(name, "loop")
            && !module_names_contains(available_names, name)
        {
            module_set_error(
                state,
                io::format("unresolved function '{}'", name)
            );
            return;
        }
        index += 1;
    }
}

priv func module_path_was_loaded(
    state: ModuleTokenState,
    source_path: std::string,
) -> bool {
    mut index: usize = 0;
    while index < state.paths.len() {
        if module_token_is(state.paths.get(index), source_path) {
            return true;
        }
        index += 1;
    }
    return false;
}

priv func module_parse_import(
    state: ModuleTokenState,
    tokens: List<std::string>,
    position: List<usize>,
    imported_names: List<std::string>,
    imported_aliases: List<std::string>,
) -> std::string {
    let kind: std::string = tokens.get(position.get(0));
    mut module_name: std::string = "";
    position.set(0, position.get(0) + 1);
    if module_token_is(kind, "from") {
        while position.get(0) < tokens.len()
            && !module_token_is(tokens.get(position.get(0)), "import")
        {
            module_name = io::concat(
                module_name,
                tokens.get(position.get(0))
            );
            position.set(0, position.get(0) + 1);
        }
        if position.get(0) >= tokens.len() {
            return "";
        }
        position.set(0, position.get(0) + 1);
        mut expecting_name: bool = true;
        while position.get(0) < tokens.len()
            && !module_token_is(tokens.get(position.get(0)), ";")
        {
            let imported_name: std::string = tokens.get(position.get(0));
            if expecting_name {
                if module_token_is(imported_name, ",")
                    || module_token_is(imported_name, "as")
                {
                    module_set_error(state, "malformed import name list");
                    return "";
                }
                module_names_add(imported_names, imported_name);
                mut local_name: std::string = imported_name;
                position.set(0, position.get(0) + 1);
                if position.get(0) < tokens.len()
                    && module_token_is(tokens.get(position.get(0)), "as")
                {
                    position.set(0, position.get(0) + 1);
                    if position.get(0) >= tokens.len()
                        || module_token_is(tokens.get(position.get(0)), ";")
                        || module_token_is(tokens.get(position.get(0)), ",")
                    {
                        module_set_error(state, "malformed import alias");
                        return "";
                    }
                    local_name = tokens.get(position.get(0));
                    if !module_is_identifier(local_name) {
                        module_set_error(state, "malformed import alias");
                        return "";
                    }
                    position.set(0, position.get(0) + 1);
                }
                module_names_add(imported_aliases, local_name);
                expecting_name = false;
            } else if module_token_is(imported_name, ",") {
                expecting_name = true;
                position.set(0, position.get(0) + 1);
            } else {
                module_set_error(state, "malformed import name list");
                return "";
            }
        }
        if expecting_name
            && !(
                imported_names.len() == 1
                && module_token_is(imported_names.get(0), "")
            )
        {
            module_set_error(state, "malformed import name list");
            return "";
        }
    } else {
        while position.get(0) < tokens.len()
            && !module_token_is(tokens.get(position.get(0)), "as")
            && !module_token_is(tokens.get(position.get(0)), ";")
        {
            module_name = io::concat(
                module_name,
                tokens.get(position.get(0))
            );
            position.set(0, position.get(0) + 1);
        }
        if position.get(0) >= tokens.len()
            || !module_token_is(tokens.get(position.get(0)), "as")
        {
            module_set_error(
                state,
                "Stage1 requires an alias for module imports"
            );
            return "";
        }
        position.set(0, position.get(0) + 1);
        if position.get(0) >= tokens.len()
            || module_token_is(tokens.get(position.get(0)), ";")
        {
            module_set_error(state, "malformed module import alias");
            return "";
        }
        let module_alias: std::string = tokens.get(position.get(0));
        if !module_is_identifier(module_alias) {
            module_set_error(state, "malformed module import alias");
            return "";
        }
        module_names_add(imported_aliases, module_alias);
        position.set(0, position.get(0) + 1);
    }
    if !module_token_is(kind, "from") {
        while position.get(0) < tokens.len()
            && !module_token_is(tokens.get(position.get(0)), ";")
        {
            position.set(0, position.get(0) + 1);
        }
    }
    if position.get(0) >= tokens.len()
        || module_token_is(module_name, "")
        || (
            module_token_is(kind, "from")
            && imported_names.len() == 1
            && module_token_is(imported_names.get(0), "")
        )
        || (
            module_token_is(kind, "import")
            && imported_aliases.len() == 1
            && module_token_is(imported_aliases.get(0), "")
        )
    {
        return "";
    }
    position.set(0, position.get(0) + 1);
    return module_name;
}

priv func module_has_public_function(
    tokens: List<std::string>,
    function_name: std::string,
) -> bool {
    mut index: usize = 0;
    mut brace_depth: usize = 0;
    while index < tokens.len() {
        if brace_depth == 0
            && module_token_is(tokens.get(index), "pub")
            && index + 2 < tokens.len()
            && module_token_is(tokens.get(index + 1), "func")
            && module_token_is(tokens.get(index + 2), function_name)
        {
            return true;
        }
        let token: std::string = tokens.get(index);
        if module_token_is(token, "{") {
            brace_depth += 1;
        } else if module_token_is(token, "}") && brace_depth > 0 {
            brace_depth -= 1;
        }
        index += 1;
    }
    return false;
}

priv func module_is_scalar_type(type_name: std::string) -> bool {
    return module_token_is(type_name, "i32")
        || module_token_is(type_name, "i64")
        || module_token_is(type_name, "u32")
        || module_token_is(type_name, "u8")
        || module_token_is(type_name, "usize")
        || module_token_is(type_name, "isize")
        || module_token_is(type_name, "bool");
}

priv func module_find_type_alias_target(
    tokens: List<std::string>,
    alias_name: std::string,
    require_public: bool,
) -> std::string {
    mut index: usize = 0;
    mut brace_depth: usize = 0;
    while index < tokens.len() {
        let token: std::string = tokens.get(index);
        mut type_index: usize = index;
        mut is_public: bool = false;
        if module_token_is(token, "pub")
            && index + 1 < tokens.len()
            && module_token_is(tokens.get(index + 1), "type")
        {
            type_index = index + 1;
            is_public = true;
        }
        if brace_depth == 0
            && (!require_public || is_public)
            && (
                module_token_is(token, "type")
                || type_index != index
            )
            && type_index + 3 < tokens.len()
            && module_token_is(tokens.get(type_index + 1), alias_name)
            && module_token_is(tokens.get(type_index + 2), "=")
        {
            mut target_index: usize = type_index + 3;
            mut pointer_prefix: std::string = "";
            while target_index < tokens.len()
                && module_token_is(tokens.get(target_index), "*")
            {
                pointer_prefix = io::concat(pointer_prefix, "*");
                target_index += 1;
            }
            if target_index + 1 < tokens.len()
                && module_token_is(tokens.get(target_index + 1), ";")
            {
                return io::concat(
                    pointer_prefix,
                    tokens.get(target_index)
                );
            }
        }
        if module_token_is(token, "{") {
            brace_depth += 1;
        } else if module_token_is(token, "}") && brace_depth > 0 {
            brace_depth -= 1;
        }
        index += 1;
    }
    return "";
}

priv func module_find_supported_type_alias(
    tokens: List<std::string>,
    alias_name: std::string,
    require_public: bool,
) -> std::string {
    mut current_name: std::string = alias_name;
    mut require_current_public: bool = require_public;
    mut pointer_prefix: std::string = "";
    mut visited_names: List<std::string> = module_names_new();
    while !module_names_contains(visited_names, current_name) {
        module_names_add(visited_names, current_name);
        let target: std::string = module_find_type_alias_target(
            tokens,
            current_name,
            require_current_public
        );
        if module_token_is(target, "") {
            return "";
        }
        let target_length: usize = io::byte_length(target);
        mut base_index: usize = 0;
        while base_index < target_length
            && target[base_index] == b'*'
        {
            pointer_prefix = io::concat(pointer_prefix, "*");
            base_index += 1;
        }
        let base_name: std::string = io::slice(
            target,
            base_index,
            target_length - base_index
        );
        if module_is_scalar_type(base_name) {
            return io::concat(pointer_prefix, base_name);
        }
        current_name = base_name;
        require_current_public = false;
    }
    return "";
}

priv func module_type_alias_semicolon(
    tokens: List<std::string>,
    type_index: usize,
) -> usize {
    mut index: usize = type_index + 3;
    while index < tokens.len()
        && !module_token_is(tokens.get(index), ";")
    {
        index += 1;
    }
    return index;
}

priv func module_collect_supported_type_aliases(
    state: ModuleTokenState,
    tokens: List<std::string>,
    names: List<std::string>,
    targets: List<std::string>,
) {
    mut index: usize = 0;
    mut brace_depth: usize = 0;
    while index < tokens.len() {
        let token: std::string = tokens.get(index);
        mut type_index: usize = index;
        if (
            module_token_is(token, "pub")
            || module_token_is(token, "priv")
            || module_token_is(token, "prot")
        ) && index + 1 < tokens.len()
            && module_token_is(tokens.get(index + 1), "type")
        {
            type_index = index + 1;
        }
        if brace_depth == 0
            && (
                module_token_is(token, "type")
                || type_index != index
            )
            && type_index + 3 < tokens.len()
            && module_token_is(tokens.get(type_index + 2), "=")
        {
            let alias_name: std::string = tokens.get(type_index + 1);
            let target: std::string = module_find_supported_type_alias(
                tokens,
                alias_name,
                false
            );
            if !module_token_is(target, "") {
                if module_names_contains(names, alias_name) {
                    module_set_error(
                        state,
                        io::format("duplicate type alias '{}'", alias_name)
                    );
                } else {
                    module_names_add(names, alias_name);
                    module_names_add(targets, target);
                }
                index = module_type_alias_semicolon(tokens, type_index);
            }
        }
        if module_token_is(token, "{") {
            brace_depth += 1;
        } else if module_token_is(token, "}") && brace_depth > 0 {
            brace_depth -= 1;
        }
        index += 1;
    }
}

priv func module_rewrite_type_aliases(
    tokens: List<std::string>,
    names: List<std::string>,
    targets: List<std::string>,
) -> List<std::string> {
    mut rewritten: List<std::string> = module_names_new();
    mut index: usize = 0;
    while index < tokens.len() {
        let target: std::string = module_mapped_name(
            names,
            targets,
            tokens.get(index)
        );
        mut is_type_position: bool = false;
        if !module_token_is(target, "") && index > 0 {
            mut type_index: usize = index;
            while type_index > 0
                && module_token_is(tokens.get(type_index - 1), "*")
            {
                type_index -= 1;
            }
            if type_index > 0
                && (
                    module_token_is(tokens.get(type_index - 1), ":")
                    || module_token_is(tokens.get(type_index - 1), "->")
                )
            {
                is_type_position = true;
            }
        }
        if is_type_position {
            let target_length: usize = io::byte_length(target);
            mut base_index: usize = 0;
            while base_index < target_length
                && target[base_index] == b'*'
            {
                module_names_add(rewritten, "*");
                base_index += 1;
            }
            module_names_add(
                rewritten,
                io::slice(
                    target,
                    base_index,
                    target_length - base_index
                )
            );
        } else {
            module_names_add(rewritten, tokens.get(index));
        }
        index += 1;
    }
    return rewritten;
}

priv func module_set_error(state: ModuleTokenState, message: std::string) {
    if module_token_is(state.errors.get(0), "") {
        state.errors.set(0, message);
    }
}

priv func module_find_stdlib_root(source_path: *u8) -> std::string {
    mut candidate: std::string = parent_cstr(source_path);
    mut depth: usize = 0;
    while depth < 32 && !module_token_is(candidate, "") {
        let stdlib_root: std::string = join(
            join(candidate, "platinum"),
            "stdlib"
        );
        if exists(stdlib_root) {
            return stdlib_root;
        }
        let parent_path: std::string = parent(candidate);
        if module_token_is(parent_path, candidate) {
            return "";
        }
        candidate = parent_path;
        depth += 1;
    }
    return "";
}

priv func module_is_standard_library(module_name: std::string) -> bool {
    return io::byte_length(module_name) >= 5
        && module_token_is(io::slice(module_name, 0, 5), "std::");
}

priv func module_load_import(
    state: ModuleTokenState,
    source_path: std::string,
    module_name: std::string,
    imported_names: List<std::string>,
    project_root: std::string,
    stdlib_root: std::string,
) -> usize {
    let source: std::string = io::read_file_path(source_path);
    let tokens: List<std::string> = tokenize(source);
    mut name_index: usize = 0;
    while name_index < imported_names.len()
        && !module_token_is(imported_names.get(name_index), "")
        && module_token_is(state.errors.get(0), "")
    {
        let imported_name: std::string = imported_names.get(name_index);
        if !module_has_public_function(tokens, imported_name)
            && module_token_is(
                module_find_supported_type_alias(
                    tokens,
                    imported_name,
                    true
                ),
                ""
            )
        {
            let message: std::string = io::concat(
                io::concat(
                    io::concat(
                        "module '",
                        module_name
                    ),
                    "' does not export import '"
                ),
                io::concat(imported_name, "'")
            );
            module_set_error(
                state,
                message
            );
            return 0;
        }
        name_index += 1;
    }
    if module_path_was_loaded(state, source_path) {
        return module_id_for_path(state, source_path);
    }
    state.paths.push(source_path);
    let module_id: usize = state.paths.len() - 1;
    module_process_tokens(
        state,
        tokens,
        project_root,
        stdlib_root,
        module_id,
        false
    );
    return module_id;
}

priv func module_process_tokens(
    state: ModuleTokenState,
    tokens: List<std::string>,
    project_root: std::string,
    stdlib_root: std::string,
    module_id: usize,
    is_entry: bool,
) {
    mut local_names: List<std::string> = module_names_new();
    mut available_names: List<std::string> = module_names_new();
    mut replacement_names: List<std::string> = module_names_new();
    mut replacement_targets: List<std::string> = module_names_new();
    mut qualified_names: List<std::string> = module_names_new();
    mut qualified_targets: List<std::string> = module_names_new();
    mut type_alias_names: List<std::string> = module_names_new();
    mut type_alias_targets: List<std::string> = module_names_new();
    mut namespace_aliases: List<std::string> = module_names_new();
    mut module_code: List<std::string> = module_names_new();
    module_collect_function_names(tokens, local_names);
    module_collect_supported_type_aliases(
        state,
        tokens,
        type_alias_names,
        type_alias_targets
    );
    mut local_index: usize = 0;
    while local_index < local_names.len()
        && !module_token_is(local_names.get(local_index), "")
    {
        let local_name: std::string = local_names.get(local_index);
        module_names_add(available_names, local_name);
        module_names_add(replacement_names, local_name);
        if is_entry {
            module_names_add(replacement_targets, local_name);
        } else {
            module_names_add(
                replacement_targets,
                module_mangle_function(module_id, local_name)
            );
        }
        local_index += 1;
    }
    mut index: usize = 0;
    while index < tokens.len()
        && module_token_is(state.errors.get(0), "")
    {
        let token: std::string = tokens.get(index);
        if module_token_is(token, "from")
            || module_token_is(token, "import")
        {
            mut position: List<usize> = null;
            position = position.push(index);
            mut imported_names: List<std::string> = module_names_new();
            mut imported_aliases: List<std::string> = module_names_new();
            let module_name: std::string = module_parse_import(
                state,
                tokens,
                position,
                imported_names,
                imported_aliases
            );
            if module_token_is(module_name, "") {
                if module_token_is(state.errors.get(0), "") {
                    module_set_error(state, "malformed import declaration");
                }
                return;
            }
            mut imported_path: std::string = "";
            if module_is_standard_library(module_name) {
                if !module_token_is(stdlib_root, "") {
                    imported_path = join(
                        stdlib_root,
                        module_file(module_name)
                    );
                }
            } else {
                imported_path = join(
                    project_root,
                    module_file(module_name)
                );
                if module_token_is(imported_path, "") || !exists(imported_path) {
                    imported_path = join(
                        parent(project_root),
                        module_file(module_name)
                    );
                }
            }
            if !exists(imported_path) {
                module_set_error(
                    state,
                    io::format("unknown module '{}'", module_name)
                );
                return;
            }
            let imported_module_id: usize = module_load_import(
                state,
                imported_path,
                module_name,
                imported_names,
                project_root,
                stdlib_root
            );
            let imported_source: std::string = io::read_file_path(
                imported_path
            );
            let imported_tokens: List<std::string> = tokenize(
                imported_source
            );
            if module_token_is(token, "import") {
                let namespace_alias: std::string = imported_aliases.get(0);
                if module_names_contains(namespace_aliases, namespace_alias) {
                    module_set_error(
                        state,
                        io::format(
                            "duplicate module alias '{}'",
                            namespace_alias
                        )
                    );
                    return;
                }
                module_names_add(namespace_aliases, namespace_alias);
                mut public_names: List<std::string> = module_names_new();
                module_collect_public_functions(
                    imported_tokens,
                    public_names
                );
                mut public_index: usize = 0;
                while public_index < public_names.len()
                    && !module_token_is(public_names.get(public_index), "")
                {
                    let public_name: std::string = public_names.get(
                        public_index
                    );
                    module_names_add(
                        qualified_names,
                        io::concat(
                            io::concat(namespace_alias, "::"),
                            public_name
                        )
                    );
                    let target_name: std::string = module_mangle_function(
                        imported_module_id,
                        public_name
                    );
                    module_names_add(qualified_targets, target_name);
                    module_names_add(available_names, target_name);
                    public_index += 1;
                }
            }
            mut imported_name_index: usize = 0;
            while imported_name_index < imported_names.len()
                && !module_token_is(
                    imported_names.get(imported_name_index),
                    ""
                )
            {
                let imported_name: std::string = imported_names.get(
                    imported_name_index
                );
                let local_name: std::string = imported_aliases.get(
                    imported_name_index
                );
                if module_has_public_function(
                    imported_tokens,
                    imported_name
                ) {
                    if module_names_contains(available_names, local_name) {
                        module_set_error(
                            state,
                            io::format(
                                "duplicate imported function '{}'",
                                local_name
                            )
                        );
                        return;
                    }
                    module_names_add(available_names, local_name);
                    module_names_add(replacement_names, local_name);
                    module_names_add(
                        replacement_targets,
                        module_mangle_function(
                            imported_module_id,
                            imported_name
                        )
                    );
                } else {
                    let type_alias_target: std::string =
                        module_find_supported_type_alias(
                            imported_tokens,
                            imported_name,
                            true
                        );
                    if module_token_is(type_alias_target, "") {
                        module_set_error(
                            state,
                            io::concat(
                                io::concat(
                                    io::concat(
                                        "module '",
                                        module_name
                                    ),
                                    "' does not export import '"
                                ),
                                io::concat(imported_name, "'")
                            )
                        );
                        return;
                    }
                    if module_names_contains(type_alias_names, local_name) {
                        module_set_error(
                            state,
                            io::format(
                                "duplicate imported type alias '{}'",
                                local_name
                            )
                        );
                        return;
                    }
                    module_names_add(type_alias_names, local_name);
                    module_names_add(
                        type_alias_targets,
                        type_alias_target
                    );
                }
                imported_name_index += 1;
            }
            index = position.get(0);
        } else {
            mut type_index: usize = index;
            if (
                module_token_is(token, "pub")
                || module_token_is(token, "priv")
                || module_token_is(token, "prot")
            ) && index + 1 < tokens.len()
                && module_token_is(tokens.get(index + 1), "type")
            {
                type_index = index + 1;
            }
            mut alias_target: std::string = "";
            if (
                module_token_is(token, "type")
                || type_index != index
            ) && type_index + 3 < tokens.len()
                && module_token_is(tokens.get(type_index + 2), "=")
            {
                alias_target = module_find_supported_type_alias(
                    tokens,
                    tokens.get(type_index + 1),
                    false
                );
            }
            if (
                module_token_is(token, "type")
                || type_index != index
            )
                && !module_token_is(alias_target, "")
                && module_names_contains(
                    type_alias_names,
                    tokens.get(type_index + 1)
                )
            {
                index = module_type_alias_semicolon(
                    tokens,
                    type_index
                ) + 1;
            } else {
                if module_code.len() == 1
                    && module_token_is(module_code.get(0), "")
                {
                    module_code.set(0, token);
                } else {
                    module_code.push(token);
                }
                index += 1;
            }
        }
    }
    module_code = module_rewrite_type_aliases(
        module_code,
        type_alias_names,
        type_alias_targets
    );
    module_code = module_rewrite_qualified_calls(
        state,
        module_code,
        qualified_names,
        qualified_targets
    );
    module_validate_function_calls(state, module_code, available_names);
    if !module_token_is(state.errors.get(0), "") {
        return;
    }
    module_rewrite_function_names(
        module_code,
        replacement_names,
        replacement_targets
    );
    module_append_tokens(state.tokens, module_code);
}

pub func compile_and_emit(tokens: List<std::string>) -> i32 {
    let ast: Ast = llvm_parse_ast(tokens);
    if !ast_parse_valid(ast) {
        io::eprintln(
            io::format("syntax error at token {}", ast_parse_error_token(ast))
        );
        return 1;
    }

    let model: SemanticModel = semantic_analyze(ast);
    if semantic_has_error(model) {
        io::eprintln(semantic_error_message(model));
        return 1;
    }

    emitter_emit_program(ast, model);
    return 0;
}

priv func is_parse_flag(value: *u8) -> bool {
    let expected: std::string = "--parse";
    let length: usize = io::byte_length(expected);
    mut index: usize = 0;
    while index < length {
        if value[index] != expected[index] {
            return false;
        }
        index += 1;
    }
    return value[index] == 0u8;
}

priv func is_emit_llvm_flag(value: *u8) -> bool {
    let expected: std::string = "--emit-llvm";
    let length: usize = io::byte_length(expected);
    mut index: usize = 0;
    while index < length {
        if value[index] != expected[index] {
            return false;
        }
        index += 1;
    }
    return value[index] == 0u8;
}

func main(argc: i32, argv: **u8) -> i32 {
    let parse_mode: bool = argc == 3 && is_parse_flag(argv[1]);
    let emit_llvm_mode: bool = argc == 3 && is_emit_llvm_flag(argv[1]);
    if argc != 2 && !parse_mode && !emit_llvm_mode {
        io::eprintln("usage: platinum-stage1 <source>");
        io::eprintln("       platinum-stage1 --parse <source>");
        io::eprintln("       platinum-stage1 --emit-llvm <source>");
        return 2;
    }

    mut source_path: *u8 = argv[1];
    if parse_mode || emit_llvm_mode {
        source_path = argv[2];
    }
    let source: std::string = io::read_file(source_path);
    let tokens: List<std::string> = tokenize(source);

    if parse_mode {
        let result: List<usize> = parse(tokens);
        if result.get(0) == 1 {
            io::println("syntax ok");
            return 0;
        }
        io::eprintln(io::format("syntax error at token {}", result.get(1)));
        return 1;
    }
    if emit_llvm_mode {
        let module_state: ModuleTokenState = module_token_state_new();
        module_process_tokens(
            module_state,
            tokens,
            parent_cstr(source_path),
            module_find_stdlib_root(source_path),
            0,
            true
        );
        if !module_token_is(module_state.errors.get(0), "") {
            io::eprintln(module_state.errors.get(0));
            return 1;
        }
        return compile_and_emit(module_state.tokens);
    }

    mut index: usize = 0;
    while index < tokens.len() {
        io::println(tokens.get(index));
        index += 1;
    }
    return 0;
}
