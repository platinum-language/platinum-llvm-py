@link("platinum_math")
@link_name("platinum_add")
pub func add(left: i32, right: i32) -> i32;

@link("platinum_math")
pub func platinum_is_null(value: *u8) -> i32;

@link("platinum_math")
pub func platinum_invert(value: bool) -> bool;

func main -> i32 {
    if !platinum_invert(false) return 1;
    return add(19, 22) + platinum_is_null(null);
}
