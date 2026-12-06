import std::io as io;
from stage1::lexer import tokenize;
from stage1::parser import parse;
from std::collections import List;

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

func main(argc: i32, argv: **u8) -> i32 {
    let parse_mode: bool = argc == 3 && is_parse_flag(argv[1]);
    if argc != 2 && !parse_mode {
        io::eprintln("usage: platinum-stage1-lex <source>");
        io::eprintln("       platinum-stage1 --parse <source>");
        return 2;
    }

    mut source_path: *u8 = argv[1];
    if parse_mode {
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

    mut index: usize = 0;
    while index < tokens.len() {
        io::println(tokens.get(index));
        index += 1;
    }
    return 0;
}
