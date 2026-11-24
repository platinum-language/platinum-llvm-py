from abc import ABC, abstractmethod


class Node(ABC):
    """Base class of every AST node.

    Example:
        Every concrete node (``IfStatement``, ``BinaryExpression``, ...) is a
        ``Node``; ``str(node)`` renders it back to source-like text, e.g.
        ``str(BinaryExpression(...))`` gives ``(1 + 2)``.

    Parser fills ``line``/``column`` and ``end_line``/``end_column`` with a
    1-based source span when available.
    """

    line: int = 0
    column: int = 0
    end_line: int = 0
    end_column: int = 0

    @abstractmethod
    def __init__(self):
        pass

    @abstractmethod
    def __str__(self) -> str:
        pass