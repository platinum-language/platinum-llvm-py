# Руководство: расширение VS Code для Platinum

Расширение находится в отдельном репозитории
[platinum-language/vscode-platinum](https://github.com/platinum-language/vscode-platinum),
подключённом в `editors/vscode-platinum` как Git submodule. Оно уже содержит
декларативную поддержку `.pl`:
подсветку синтаксиса,
комментарии, скобки и snippets. Language Server пока отсутствует, поэтому
диагностики, completion, hover и переход к определению можно добавить позже
через Language Server Protocol (LSP).

## 1. Создать проект расширения

Чтобы получить submodule после клонирования основного репозитория, выполни
`git submodule update --init editors/vscode-platinum`. Затем открой эту папку в
VS Code и нажми `F5`. Генератор не нужен.

Если создаёшь отдельный проект с нуля, понадобятся VS Code, Node.js с npm и
генератор расширений Yeoman. В PowerShell или терминале создай папку и запусти
официальный генератор:

```powershell
mkdir platinum-vscode
cd platinum-vscode
npx --package yo --package generator-code -- yo code
```

Выбери шаблон **New Language**. Укажи примерно такие значения:

- Language name: `Platinum`
- Language identifier: `platinum`
- File extension: `.pl`
- TextMate scope: `source.platinum`

Генератор создаст начальную структуру и `package.json`. Если проект уже создан
как обычное расширение, нужные файлы можно добавить вручную.

## 2. Связать язык и файлы в `package.json`

В `contributes.languages` объявляются ID языка, расширение файлов и конфигурация
редактора. В `contributes.grammars` подключается TextMate-грамматика, а в
`contributes.snippets` — snippets.

```json
{
  "name": "platinum-language-support",
  "displayName": "Platinum Language Support",
  "description": "Language support for Platinum",
  "version": "0.1.0",
  "publisher": "your-publisher-id",
  "engines": {
    "vscode": "^1.80.0"
  },
  "categories": ["Programming Languages"],
  "contributes": {
    "languages": [
      {
        "id": "platinum",
        "aliases": ["Platinum", "platinum"],
        "extensions": [".pl"],
        "configuration": "./language-configuration.json"
      }
    ],
    "grammars": [
      {
        "language": "platinum",
        "scopeName": "source.platinum",
        "path": "./syntaxes/platinum.tmLanguage.json"
      }
    ],
    "snippets": [
      {
        "language": "platinum",
        "path": "./snippets/platinum.json"
      }
    ]
  }
}
```

Не добавляй второй ключ `engines`: версия VS Code задаётся через
`engines.vscode`. Для расширения, состоящего только из grammar, language
configuration и snippets, `extension.ts` и `activationEvents` не нужны.
Программные функции и LSP добавляют отдельно.

## 3. Настроить комментарии и скобки

Создай `language-configuration.json`. Синтаксис Platinum использует `#` для
строчного комментария и `#* ... *#` для блочного. Одинарные кавычки намеренно
не включены в автозакрытие: они используются и для символьных литералов, и для
меток циклов вроде `'outer`.

```json
{
  "comments": {
    "lineComment": "#",
    "blockComment": ["#*", "*#"]
  },
  "brackets": [
    ["{", "}"],
    ["[", "]"],
    ["(", ")"]
  ],
  "autoClosingPairs": [
    ["{", "}"],
    ["[", "]"],
    ["(", ")"],
    {
      "open": "\"",
      "close": "\"",
      "notIn": ["string"]
    }
  ],
  "surroundingPairs": [
    ["{", "}"],
    ["[", "]"],
    ["(", ")"],
    ["\"", "\""]
  ]
}
```

## 4. Добавить TextMate-грамматику

Создай `syntaxes/platinum.tmLanguage.json`. VS Code использует TextMate
грамматику для подсветки; это регулярные выражения и scopes, а не полноценный
парсер. Пример ниже покрывает основные элементы языка и является обычным JSON:

```json
{
  "scopeName": "source.platinum",
  "fileTypes": ["pl"],
  "patterns": [
    { "include": "#comments" },
    { "include": "#byte-characters" },
    { "include": "#strings" },
    { "include": "#characters" },
    { "include": "#labels" },
    { "include": "#numbers" },
    { "include": "#attributes" },
    { "include": "#macros" },
    { "include": "#keywords" },
    { "include": "#constants" },
    { "include": "#types" },
    { "include": "#operators" },
    { "include": "#identifiers" }
  ],
  "repository": {
    "comments": {
      "patterns": [
        {
          "name": "comment.block.platinum",
          "begin": "#\\*",
          "end": "\\*#"
        },
        {
          "name": "comment.line.number-sign.platinum",
          "match": "#.*$"
        }
      ]
    },
    "strings": {
      "name": "string.quoted.double.platinum",
      "begin": "\"",
      "end": "\"",
      "patterns": [
        {
          "name": "constant.character.escape.platinum",
          "match": "\\\\(?:[\\\\\"'nrt0]|x[0-9A-Fa-f]{2}|u\\{[0-9A-Fa-f]+\\})"
        }
      ]
    },
    "byte-characters": {
      "name": "constant.character.byte.platinum",
      "match": "b'(?:[^'\\\\\\r\\n]|\\\\(?:[\\\\\"'nrt0]|x[0-9A-Fa-f]{2}|u\\{[0-9A-Fa-f]+\\}))'"
    },
    "characters": {
      "name": "constant.character.platinum",
      "match": "'(?:[^'\\\\\\r\\n]|\\\\.)'"
    },
    "labels": {
      "name": "entity.name.label.platinum",
      "match": "'(?:\\p{L}|_)(?:\\p{L}|\\p{N}|_)*"
    },
    "numbers": {
      "name": "constant.numeric.platinum",
      "match": "\\b(?:0[xX][0-9A-Fa-f](?:_?[0-9A-Fa-f])*|0[bB][01](?:_?[01])*|0[oO][0-7](?:_?[0-7])*|[0-9](?:_?[0-9])*(?:\\.[0-9](?:_?[0-9])*)?(?:[eE][+-]?[0-9](?:_?[0-9])*)?)(?:[iu](?:8|16|32|64|size)|f(?:8|16|32|64))?\\b"
    },
    "attributes": {
      "name": "storage.modifier.attribute.platinum",
      "match": "@(?:\\p{L}|_)(?:\\p{L}|\\p{N}|_)*"
    },
    "macros": {
      "name": "entity.name.function.macro.platinum",
      "match": "\\$(?:\\p{L}|_)(?:\\p{L}|\\p{N}|_)*"
    },
    "keywords": {
      "name": "keyword.control.platinum",
      "match": "\\b(?:if|else|while|for|loop|do|return|break|continue|func|class|enum|interface|struct|type|let|const|mut|macro|import|from|as|pub|priv|prot|public|private|protected)\\b"
    },
    "constants": {
      "name": "constant.language.platinum",
      "match": "\\b(?:true|false|null)\\b"
    },
    "types": {
      "name": "storage.type.platinum",
      "match": "\\b(?:i8|i16|i32|i64|u8|u16|u32|u64|isize|usize|f8|f16|f32|f64|bool|char|void)\\b"
    },
    "operators": {
      "name": "keyword.operator.platinum",
      "match": "(?:>>>=|>>>|<<=|>>=|<<|>>|==|!=|<=|>=|&&|\\|\\||\\+=|-=|\\*=|/=|%=|&=|\\|=|\\^=|->|::|[+*/%&|^~!<>=?:])"
    },
    "identifiers": {
      "name": "variable.other.platinum",
      "match": "(?:\\p{L}|_)(?:\\p{L}|\\p{N}|_)*"
    }
  }
}
```

Порядок правил важен: комментарии и строки обрабатываются раньше операторов и
идентификаторов, а символьные литералы — раньше меток. Иначе часть текста
получит неправильную подсветку. Сверяй списки ключевых слов, числовые
суффиксы и операторы с [лексером](../platinum/lexer/tokens.py) и
[грамматикой языка](syntax.ebnf), когда язык меняется.

## 5. Добавить snippets

Создай `snippets/platinum.json`. Формат — объект, где каждый ключ описывает
snippet; `$1`, `${1:текст}` и `$0` задают позиции перехода курсора.

```json
{
  "main function": {
    "prefix": "main",
    "body": [
      "func main -> i32 {",
      "    $0",
      "    return 0;",
      "}"
    ],
    "description": "Entry point returning an exit code"
  },
  "if else": {
    "prefix": "ifelse",
    "body": [
      "if ${1:condition} {",
      "    $2",
      "} else {",
      "    $0",
      "}"
    ],
    "description": "Conditional with two blocks"
  },
  "debug print": {
    "prefix": "dprint",
    "body": ["$print(${1:value});$0"],
    "description": "Print values with the built-in debug macro"
  }
}
```

Синтаксис в snippets должен совпадать с Platinum: например, объявления
`macro` записываются с параметрами в скобках, а вызов встроенного debug-макроса
пишется как `$print(...)`.

## 6. Запустить и проверить

Открой папку расширения в VS Code и нажми `F5`. Для declarative-шаблона
`New Language` отдельная сборка обычно не нужна. Если добавишь TypeScript-код
или зависимости, установи их и выполни команды, заданные в `package.json`,
например:

```powershell
npm install
npm run compile
```

Откроется окно **Extension Development Host** с тестируемым расширением.
Добавь в его workspace корень репозитория Platinum, затем открой
`examples/hello.pl` и проверь:

- VS Code выбрал язык Platinum для `.pl`;
- работает **Toggle Line Comment** и **Toggle Block Comment**;
- скобки подсвечиваются и автоматически закрываются;
- snippets появляются по префиксу;
- в **Developer: Inspect Editor Tokens and Scopes** видны scopes из grammar.

Чтобы собрать установочный файл, выполни `npx @vscode/vsce package` в каталоге
расширения; команда создаст `.vsix`. Для публикации следуй актуальному
[официальному руководству Marketplace](https://code.visualstudio.com/api/working-with-extensions/publishing-extension).

## 7. Позже добавить диагностики и IntelliSense через LSP

Подсветка TextMate не знает, объявлена ли переменная, какой у неё тип и
существует ли импорт. Для таких возможностей расширение запускает отдельный
Language Server и связывается с ним через `vscode-languageclient`. Посмотри
[официальное руководство по Language Server](https://code.visualstudio.com/api/language-extensions/language-server-extension-guide).

Для Platinum сервер можно написать на Python и переиспользовать API проекта,
например `ProjectLoader` и его результаты диагностики. Но в текущем репозитории
LSP-сервера ещё нет: stage1 пока только токенизирует и проверяет ограниченное
подмножество синтаксиса. Python-компилятор требует Python 3.15+ и `llvmlite`,
поэтому расширению нужно будет явно находить подходящий runtime или поставлять
сервер отдельно.

В LSP stdout зарезервирован для сообщений протокола. Логи и отладочную
информацию отправляй в stderr. Начни с запуска сервера как отдельного процесса
и диагностики, а completion, hover и переход к определению добавляй после
проверки соответствующих compiler API.

## Официальные материалы VS Code

- [Your First Extension](https://code.visualstudio.com/api/get-started/your-first-extension)
- [Language Extensions Overview](https://code.visualstudio.com/api/language-extensions/overview)
- [Syntax Highlight Guide](https://code.visualstudio.com/api/language-extensions/syntax-highlight-guide)
- [Language Configuration Guide](https://code.visualstudio.com/api/language-extensions/language-configuration-guide)
- [Snippet Guide](https://code.visualstudio.com/api/language-extensions/snippet-guide)
