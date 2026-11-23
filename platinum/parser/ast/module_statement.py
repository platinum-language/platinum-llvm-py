from platinum.parser.ast.statement import Statement
from platinum.parser.ast.block_statement import BlockStatement
from platinum.parser.ast.import_statement import ImportStatement

class ModuleStatement(Statement):
    """Root of a parsed file: source path, imports, and top-level statements.

    Example:
        Parsing ``import std; func main -> i32 { return 0; }`` yields a
        ``ModuleStatement`` with one import and one ``DeclareFunctionStatement``.
    """

    imports: list[ImportStatement]
    source_path: str
    statements: BlockStatement
    start_func: str | None = None
    
    def __init__(self, source_path: str, statements: BlockStatement, start_func: str | None = None) -> None:
        self.imports = []
        self.source_path = source_path
        self.statements = statements
        self.start_func = start_func
        
    def __str__(self) -> str:
        return f"ModuleStatement(source_path={self.source_path}, imports={self.imports}, statements={self.statements}, start_func={self.start_func})"
