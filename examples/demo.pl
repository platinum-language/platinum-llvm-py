# ============================================================
#  Platinum language feature showcase
#  Covers front-end syntax and semantics; not every feature lowers to LLVM.
# ============================================================

#* Block comments
   can span multiple lines *#

import std;
import std::io as io;
from std::collections import List, Map;

# --- Type declarations ---

type UserId = u64;

# Rust/Java-style enums: plain variants, payloads, discriminants, generics
enum Color {
    Red,
    Green,
    Blue,
}

enum Figure {
    Circle(f64),
    Rect(f64, f64),
    Unit,
}

enum Port {
    Http = 80,
    Https = 443,
}

enum Option<T> {
    Some(T),
    None,
}

struct Point {
    x: f64,
    y: f64,
}

interface ShapeContract {
    func area() -> f64;
    func describe() -> std::string;
}

# Classes support inheritance, generics, visibility and attributes
class Shape {
    pub func describe() -> std::string { return "shape"; }
}

@tag(Circle)
pub class Circle : Shape, ShapeContract {
    priv let radius: f64;
    prot let scale: f64;

    pub func new(r: f64) -> Circle {
        let c: Circle = null;
        return c;
    }

    pub func area() -> f64 {
        return 3.14f64 * self.radius * self.radius;
    }
}

# Generic class
class Box<T> {
    pub let value: T;
}

# --- Functions ---

func add(a: i32, b: i32 = 10) -> i32 {
    return a + b;
}

func main -> i32 {
    # Literals: decimal/hex/binary/octal integers, floats, string, char, bool, null
    let dec: i32 = 42;
    let big: i64 = 1_000_000;
    let hex: u32 = 0xFFu32;
    let bin: u8 = 0b1010u8;
    let oct: u8 = 0o17u8;
    let flt: f64 = 3.14f64;
    let sci: f64 = 1e-3;
    let str: std::string = "Hello, \"Platinum\"\n\t😀";
    let chr: char = '\x41';
    let flag: bool = true;
    let nothing = null;

    const PI: f64 = 3.14f64;
    let half: f16 = 1.0f16;
    let tiny: f8 = 0.5f8;
    mut counter: i32 = 0;
    $print("debug printer", 42);

    # Arithmetic, bitwise, shift operators and precedence
    let arith: i32 = 1 + 2 * 3 - 4 / 2 % 3;
    let bits: i32 = (1 << 4) | (0x0F & 0xFF) ^ 0xAA;
    let sh: i32 = 256 >> 2 >>> 1;

    # Comparison, equality and logic — branches can be blocks OR single statements
    if dec > 0 && dec < 100 || flag == true {
        std::print(str);
    } else if dec == 42 {
        io::println("the answer");
    } else {
        io::println("something else");
    }
    if dec > 100 return 1;
    if flag std::print("flag set"); else io::println("no flag");

    # Ternary (right-associative)
    let label: std::string = dec == 42 ? "answer" : flag ? "flag" : "other";

    # Unary operators
    let neg: i32 = -dec;
    let pos: i32 = +dec;
    let not_flag: bool = !flag;
    let inv: i32 = ~dec;

    # Assignments: simple, compound and chained
    counter = add(1, 2);
    counter += 1;
    counter -= 1;
    counter *= 2;
    counter /= 2;
    counter %= 7;
    counter <<= 1;
    counter >>= 1;
    counter >>>= 1;
    counter &= 0xFF;
    counter |= 0x10;
    counter ^= 0x01;
    mut a: i32 = 0;
    mut b: i32 = 0;
    a = b = 5;

    # Constructor-like call and enum path
    let p = Point(1.0f64, 2.0f64);
    let color = Color::Red;
    let fig = Figure::Circle(1.0f64);

    # Functions are first-class values: store, pass, and return lambdas
    let doubler = func(x: i32) -> i32 { return x * 2; };
    let apply_fn: func(func(i32) -> i32, i32) -> i32 = null;
    let result: i32 = doubler(add(1, 2));

    # Generic and tuple types (not Python-style tuples)
    let list: Vec<i32> = null;
    let map: Map<std::string, Vec<i32>> = null;
    let pair: (i32, std::string) = null;

    # Union types: A | B | C (null and bool literals can be members too)
    let maybe_num: i32 | f64 | null = null;
    let any_color: Color | null = Color::Red;

    # Enum subset types: only some variants of an enum, combinable with |
    let warm: Color::{Red, Green} = Color::Red;
    let warm_or_unit: Color::{Red, Green} | Figure::Unit = null;

    # Built-in pointer and reference types
    let ptr: *i32 = null;
    let reff: &i32 = null;
    let opt_ptr: *i32 | null = null;

    # Array and slice types
    let slice: [u8] = null;
    let buf: [u8; 256] = null;

    # while with break/continue
    while counter < 10 {
        counter = counter + 1;
        if counter == 5 { continue; }
        if counter == 8 { break; }
    }

    # Labeled loops: 'name before the loop keyword, break/continue 'name to target it
    'outer while counter < 100 {
        'inner for (mut i: i32 = 0; i < 5; i = i + 1) {
            if i == 2 { continue 'inner; }
            if counter == 42 { break 'outer; }
        }
        counter = counter + 1;
    }

    # do-while
    do {
        counter = counter - 1;
    } while counter > 0;

    # C-style for
    for (mut i: i32 = 0; i < 5; i = i + 1) {
        io::println(i);
    }

    # Infinite loop
    loop {
        break;
    }

    # Nested call with path callee
    std::print(io::format("counter = ", counter));

    return 0;
}
