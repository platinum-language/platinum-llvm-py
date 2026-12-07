# Язык Platinum: практическое руководство

Это вводное руководство по написанию программ на Platinum: базовый синтаксис,
типы, функции, управляющие конструкции, модули, стандартная библиотека и
запуск. Полная грамматика находится в [syntax.ebnf](./syntax.ebnf), примеры —
в [examples/](../examples/), а ограничения компиляции перечислены ниже и в
[README](../README.md).

> **Важно о поддержке.** Некоторые конструкции уже распознаются парсером и
> проверяются семантическим анализатором, но пока не поддерживаются LLVM
> backend. В этом руководстве такие места явно отмечены. Наличие синтаксиса в
> грамматике или примере само по себе не означает, что программу можно собрать.
> Многие блоки ниже показывают отдельные функции или объявления, а не
> самостоятельную программу; чтобы запустить их, соберите нужные фрагменты в
> один `.pl`-файл с `main`.

## 1. Установка и первый запуск

Для разработки из checkout репозитория используются команды `uv`. Для native
компиляции исполняемого файла дополнительно нужен `clang`.

Создайте `hello.pl`:

```platinum
import std::io as io;

func main() -> i32 {
    io::println("Привет, Platinum!");
    return 0;
}
```

Запустить через host JIT:

```powershell
uv run platinum run hello.pl
```

Собрать native executable:

```powershell
uv run platinum compile hello.pl
```

Выбрать формат вывода:

```powershell
uv run platinum compile hello.pl --emit llvm-ir -o hello.ll
uv run platinum compile hello.pl --emit object -o hello.obj
uv run platinum compile hello.pl --emit exe -o hello.exe
```

Формат `exe` требует `clang`. `llvm-ir` и `object` сами по себе не выполняют
компоновку runtime и внешних библиотек. Для полного списка опций и C ABI см.
[README](../README.md) и [ffi.md](./ffi.md).

`main() -> i32` возвращает код завершения программы. Для native-программ также
поддерживается входная точка `main(argc: i32, argv: **u8) -> i32`; `argv[0]`
содержит путь к программе.

## 2. Основные правила записи

- Исходные файлы имеют расширение `.pl`.
- Пробелы и переводы строк разделяют токены, но не заменяют обязательные `;`.
- Объявления переменных, выражения как statements, `return`, `break` и
  `continue` заканчиваются точкой с запятой.
- Вызовы функций используют круглые скобки; аргументы разделяются запятыми.
- Блоки заключаются в `{}`. Для `if`/`else` и циклов можно использовать блок
  или один statement.
- Имена модулей в импортах состоят из identifier-сегментов, разделённых
  `::`, например `std::io`.
- Platinum чувствителен к области видимости: импортируемые top-level
  объявления должны быть помечены `pub`.

Комментарии:

```platinum
# Однострочный комментарий

#* Многострочный
   комментарий *#
```

## 3. Переменные, константы и типы

```platinum
func variables_example() {
    let name: std::string = "Ada";  # неизменяемая привязка
    const limit: i32 = 100;         # неизменяемая привязка-константа
    mut count: i32 = 0;             # изменяемая привязка

    count += 1;
}
```

В отличие от Rust, здесь пишется `mut count`, а не `let mut count`:
`let` объявляет неизменяемую привязку, `mut` — изменяемую.

Тип можно указать явно или вывести из инициализатора:

```platinum
func inference_example() {
    let explicit: i32 = 42;
    let inferred = 42;
}
```

Для числовых литералов используйте явный тип или суффикс, когда возможна
неоднозначность:

```platinum
func numeric_example() {
    let small: u8 = 255u8;
    let signed: i64 = 1_000_000;
    let hex: u32 = 0xFFu32;
    let fraction: f64 = 3.14f64;
}
```

Основные семейства типов:

| Семейство | Примеры | Примечания |
|---|---|---|
| Знаковые целые | `i8`, `i16`, `i32`, `i64`, `isize` | `isize` зависит от target pointer width |
| Беззнаковые целые | `u8`, `u16`, `u32`, `u64`, `usize` | `usize` зависит от target pointer width |
| Вещественные | `f8`, `f16`, `f32`, `f64` | `f8` пока не поддержан LLVM backend |
| Логический/текстовый | `bool`, `char`, `std::string` | Строковые операции стандартной библиотеки считают байты |
| Составные | struct, enum, class, массивы, slices | Часть сложных значений пока не поддерживается LLVM backend |
| Ссылочные/функциональные | `*T`, `&T`, `func(...) -> T` | Проверяйте поддержку конкретной операции backend'ом |

`null` — специальное значение для совместимых nullable/handle-значений, в том
числе пустых `List`/`Map`. Оно не заменяет значение произвольного типа.

Псевдонимы типов прозрачны:

```platinum
type UserId = u64;
```

`UserId` означает `u64`; это не новый номинальный тип и не способ запретить
смешивание двух идентификаторов одного базового типа.

## 4. Функции и вызовы

```platinum
func add(left: i32, right: i32) -> i32 {
    return left + right;
}

func add_default(left: i32, right: i32 = 10) -> i32 {
    return left + right;
}

func main() -> i32 {
    let a = add(20, 22);
    let b = add_default(32);
    return a - b;
}
```

Параметры имеют вид `name: Type`; аргументы по умолчанию можно пропустить при
вызове. Возвращаемый тип задаётся через `-> Type`. Для функции без возвращаемого
значения тип можно опустить:

```platinum
import std::io as io;

func greet(name: std::string) {
    io::println(name);
}
```

Методы класса автоматически получают receiver `self`; передавать его в месте
вызова не нужно:

```platinum
class Counter {
    pub let value: i32;

    pub func plus(amount: i32) -> i32 {
        return self.value + amount;
    }
}
```

Функции являются значениями: их можно сохранить, передать или вернуть.
Не захватывающие function values и indirect calls поддерживаются LLVM backend;
захватывающие переменные lambda пока не поддерживаются backend'ом.

```platinum
func lambda_example() -> i32 {
    let double = func(value: i32) -> i32 {
        return value * 2;
    };
    return double(21);
}
```

## 5. Выражения и операторы

Поддерживаются арифметические, сравнения, логические, битовые, сдвиги,
присваивания и тернарный оператор:

```platinum
func operator_example() {
    let arithmetic = 1 + 2 * 3;
    let shifted = 8 << 2;
    let is_valid = arithmetic > 0 && shifted == 32;
    let message = is_valid ? "ok" : "error";

    mut value: i32 = 4;
    value *= 3;
    value = value + 1;
}
```

Приоритет от низшего к высшему:

1. присваивание и compound assignment;
2. тернарный `?:`;
3. `||`, затем `&&`;
4. побитовые `|`, `^`, `&`;
5. `==`, `!=`;
6. `<`, `<=`, `>`, `>=`;
7. сдвиги `<<`, `>>`, `>>>`;
8. `+`, `-`;
9. `*`, `/`, `%`;
10. унарные `-`, `+`, `!`, `~`, `*`, `&`.

Используйте скобки, когда приоритет не очевиден. `&&` и `||` предназначены
для логических выражений; типы операндов проверяются semantic analyzer.

## 6. Условия и циклы

`if` и `else` принимают блок либо один statement:

```platinum
import std::io as io;

func branch_example(value: i32) -> i32 {
    if value > 0 {
        io::println("positive");
    } else if value == 0 {
        io::println("zero");
    } else {
        io::println("negative");
    }

    if value < 0 return 1;
    return 0;
}
```

Второй пример показывает допустимую краткую форму; для вложенных условий и
нескольких действий предпочтительны блоки.

Формы циклов:

```platinum
import std::io as io;

func loop_example() {
    mut count: i32 = 0;

    while count < 10 {
        count += 1;
    }

    for (mut index: i32 = 0; index < 3; index += 1) {
        io::println(index);
    }

    loop {
        break;
    }

    do {
        count -= 1;
    } while count > 0;
}
```

`break` и `continue` могут адресовать внешний цикл по label:

```platinum
func should_stop(index: i32) -> bool {
    return index == 5;
}

func should_skip(index: i32) -> bool {
    return index == 2;
}

func labeled_loop_example() {
    mut running: bool = true;
    'outer while running {
        for (mut i: i32 = 0; i < 10; i += 1) {
            if should_stop(i) break 'outer;
            if should_skip(i) continue;
        }
    }
}
```

Label пишется перед циклом как `'name`; в `break`/`continue` label указывается
после ключевого слова. Независимо от формы цикла, условия должны иметь тип
`bool`.

## 7. Структуры, классы и перечисления

### Структуры

```platinum
struct Point {
    x: f64,
    y: f64,
}

func point_example() -> f64 {
    let origin: Point = Point(0.0f64, 0.0f64);
    return origin.x;
}
```

Struct construction и field access поддерживаются базовым LLVM backend для
нерекурсивных nongeneric структур. Generic composite layouts пока имеют
ограничения.

### Классы, методы и видимость

```platinum
class Box {
    priv let value: i32;

    pub func get() -> i32 {
        return self.value;
    }
}
```

Для членов поддерживаются `pub`/`public`, `priv`/`private` и
`prot`/`protected`. Методы класса получают `self` автоматически. Semantic
analyzer проверяет видимость и наследование; динамическая диспетчеризация и
общая модель наследования пока не поддерживаются LLVM backend.

### Enum

```platinum
enum Color {
    Red,
    Green,
    Blue,
}

enum Port {
    Http = 80,
    Https = 443,
}

func selected_color() -> Color {
    return Color::Green;
}
```

Payload-варианты допустимы в синтаксисе:

```platinum
enum Shape {
    Circle(f64),
    Rectangle(f64, f64),
}
```

Unit enum и явные discriminants поддерживаются лучше, чем payload enum.
Извлечение payload и pattern matching пока не поддерживаются LLVM backend.

## 8. Generics, tuples и составные типы

Generic-функции можно специализировать по типам аргументов:

```platinum
func identity<T>(value: T) -> T {
    return value;
}

func use_identity() -> i32 {
    return identity(42);
}
```

Generic functions поддерживаются через monomorphization. Это не означает, что
любой generic struct/class имеет готовый LLVM layout: generic composite
layouts пока являются ограничением.

Tuple type записывается так:

```platinum
func tuple_type_example() {
    let pair: (i32, std::string) = null;
}
```

Это пример объявления типа, а не создания tuple value. Tuple literal в языке
пока отсутствует.

Также существуют:

```platinum
func type_examples() {
    let values: [u8; 16] = null;         # фиксированный массив
    let view: [u8] = null;               # slice
    let maybe_value: i32 | null = null;   # union type
    let pointer: *i32 = null;            # raw pointer
    let reference: &i32 = null;          # reference type
}
```

Parser и semantic analyzer знают эти формы, но backend поддерживает не все
комбинации. Например, tuple reads реализованы, а tuple construction пока нет.
Проверяйте ограничения для нужной операции в [README](../README.md).

## 9. Импорты и visibility

```platinum
import std::io as io;
from std::collections import List, Map;

import app::math as math;
from app::users import UserId as Id;
```

`import path::module as alias;` импортирует модуль под alias; вызывать его
функции можно как `alias::function(...)`. `from ... import ...` импортирует
выбранные public declarations; `as` переименовывает выбранное имя.

Пример локального модуля:

```platinum
# app/math.pl
pub func twice(value: i32) -> i32 {
    return value * 2;
}

priv func helper() -> i32 {
    return 1;
}
```

Только `pub` top-level declarations экспортируются в другие модули. Путь
`app::math` обычно соответствует `app/math.pl` под project root. Проектные
модули имеют приоритет над bundled standard library с таким же именем.

## 10. Стандартная библиотека

### I/O и строки

`std::io` предоставляет:

- `print` и `println` для stdout;
- `eprint` и `eprintln` для stderr;
- `format(template, value)`, заменяющий первый `{}` или добавляющий значение
  в конец, если placeholder отсутствует;
- `read_line`, `read_file`, `read_file_path`, `write_file`;
- `byte_length`, `slice` и `concat`.

Строка индексируется по UTF-8 bytes, не по Unicode code points. `slice` также
использует байтовые offsets. Файловые строки NUL-terminated; `read_file`
сообщает об ошибке, если содержимое файла содержит embedded NUL.

### Списки и словари

```platinum
import std::io as io;
from std::collections import List, Map;

func example() {
    mut numbers: List<i32> = null;
    numbers = numbers.push(40);
    numbers = numbers.push(2);
    io::println(numbers.get(1));

    mut scores: Map<std::string, i32> = null;
    scores = scores.put("Ada", 42);
    io::println(scores.get("Ada"));
}
```

`null` обозначает пустой handle. Первое `push`/`put` может создать коллекцию,
поэтому возвращённый handle нужно присвоить обратно. `List` предоставляет
`len`, `get`, `set`, `pop`; `Map` — `len`, `get`, `contains`, `remove`.
Недопустимый list index и отсутствующий ключ в `Map.get` дают runtime error.
Native storage имеет ограничения по типам элементов; см. README.

`std::path` предоставляет platform-native `join`, `parent`, `filename`,
`exists` и `module_file`.

## 11. Макросы и attributes

Attributes начинаются с `@`:

```platinum
@cfg(all(windows, feature = "native"))
func platform_value() -> i32 {
    return 1;
}
```

`@cfg(...)` удаляет неактивные объявления и импорты до module loading и
semantic analysis. Дополнительные flags передаются через repeatable `--cfg`.

Macro invocation использует `$`:

```platinum
func macro_call_example() {
    $print("value", 42);
}
```

Существуют built-in `$print(...)` и user-defined macros с fixed/variadic
captures. Пример определения:

```platinum
macro pair($left:expr, $right:expr) {
    $print($left, $right);
}

func main() -> i32 {
    $pair("answer", 42);
    return 0;
}
```

`@test` и `platinum test` пока являются предложением в roadmap, а не
поддерживаемой функцией языка. Аналогично, builder-библиотека LLVM находится
в плане; существующая `platinum.ir` — промежуточный compiler IR, а не обещание
готового публичного Platinum API для генерации LLVM.

## 12. C ABI и native библиотеки

Внешняя функция объявляется с `;` и может получить link metadata:

```platinum
@link("platinum_math")
@link_name("platinum_add")
pub func add(left: i32, right: i32) -> i32;
```

Поддерживаемый C ABI subset включает scalar integer types, `bool`, `f32`,
`f64`, opaque pointers и `void` return. Строки, struct/enum by-value,
generic foreign functions и callbacks не входят в текущий ABI subset.
Подробности и Windows/Linux команды находятся в [ffi.md](./ffi.md).

## 13. Ошибки и диагностика

Компилятор разделяет ошибки lexer, parser, project loading, semantic analysis,
IR lowering, LLVM backend, linker и JIT. При наличии source span сообщение
может включать файл, строку, колонку и caret:

```powershell
uv run platinum run examples/diagnostics_error.pl --color never
```

Ошибки языка и неподдерживаемые backend-типы должны завершать компиляцию с
ненулевым кодом, а не приводить к молчаливому пропуску кода.

## 14. Что поддерживается end-to-end

Поддержка зависит от пути выполнения:

| Возможность | Frontend | LLVM/JIT/native | Примечание |
|---|---|---|---|
| Функции, локальные значения, арифметика, условия и циклы | Да | Основная часть поддерживается | Проверяйте конкретные числовые типы и target |
| Generic functions | Да | Поддерживаются monomorphized вызовы | Generic composite layouts ограничены |
| Structs и unit enums | Да | Базовая поддержка есть | Enum payload matching отсутствует |
| Arrays/slices | Да | Поддерживаются многие операции | Ограничения зависят от типа и операции |
| Не захватывающие function values | Да | Поддерживаются | Capturing lambdas не поддерживаются backend |
| Tuple types | Да | Частичная поддержка | Tuple literal отсутствует |
| Наследование/dynamic dispatch | Frontend/semantic support есть | Backend gap | Не считать runnable feature |
| `f8` | Frontend принимает | Backend отвергает | Используйте `f16`, `f32` или `f64` для LLVM |
| `@test`, `std::test`, `platinum test` | План | Не реализовано | См. roadmap |
| Публичная LLVM builder library | Есть internal typed IR foundation | План стабилизации API | См. roadmap |

Статус меняется вместе с реализацией; перед использованием сверяйтесь с
[README](../README.md), тестами соответствующего слоя и
[roadmap.md](./roadmap.md).

## 15. Где читать дальше

- [Полная грамматика](./syntax.ebnf)
- [README и команды CLI](../README.md)
- [Запускаемый простой пример](../examples/hello.pl)
- [Feature showcase](../examples/demo.pl) — включает синтаксис, не весь из
  которого уже поддерживает LLVM backend.
- [C ABI и linking](./ffi.md)
- [План развития проекта](./roadmap.md)
