# Intentionally invalid: demonstrates multiple semantic diagnostics.
func main -> i32 {
    let count: i32 = "three";
    return missing_value;
}
